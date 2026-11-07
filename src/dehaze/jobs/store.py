"""Persistent, isolated single-machine task metadata. File paths stay private."""

from __future__ import annotations

import json
import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

TERMINAL = {"succeeded", "failed", "cancelled"}


class QueueFullError(RuntimeError):
    """The bounded queue cannot admit this complete request."""


class JobStore:
    def __init__(self, root: Path, queue_limit: int = 32) -> None:
        self.root = root
        self.queue_limit = queue_limit
        root.mkdir(parents=True, exist_ok=True)
        self.db = root / "jobs.sqlite3"
        with self.connection() as con:
            schema_version = con.execute("PRAGMA user_version").fetchone()[0]
            if schema_version not in {0, 1, 2}:
                raise RuntimeError("Unsupported task database schema; migration is required")
            con.executescript("""
                CREATE TABLE IF NOT EXISTS batches (
                  id TEXT PRIMARY KEY, created REAL NOT NULL, expires REAL NOT NULL,
                  retry_of TEXT, attempt INTEGER NOT NULL, expired INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS items (
                  id TEXT PRIMARY KEY, batch_id TEXT NOT NULL REFERENCES batches(id),
                  filename TEXT NOT NULL, model_id TEXT NOT NULL, status TEXT NOT NULL,
                  input_path TEXT, output_path TEXT, width INTEGER, height INTEGER, source_id TEXT,
                  created REAL NOT NULL, started REAL, finished REAL,
                  cancel_requested INTEGER NOT NULL DEFAULT 0,
                  error_code TEXT, error_message TEXT, metadata TEXT,
                  queue_seconds REAL, decode_seconds REAL, write_seconds REAL
                );
                CREATE INDEX IF NOT EXISTS items_queue ON items(status, created);
                CREATE INDEX IF NOT EXISTS items_batch ON items(batch_id);
            """)
            columns = {row[1] for row in con.execute("PRAGMA table_info(items)")}
            if "source_id" not in columns:
                # Snapshot the live SQLite consistently before this additive migration.
                backup_root = root / "migration_backups"
                backup_root.mkdir(exist_ok=True)
                with sqlite3.connect(
                    backup_root / f"jobs-before-source-id-{time.time_ns()}.sqlite3"
                ) as backup:
                    con.backup(backup)
                con.execute("BEGIN IMMEDIATE")
                con.execute("ALTER TABLE items ADD COLUMN source_id TEXT")
            for row in con.execute(
                "SELECT id,input_path FROM items WHERE source_id IS NULL"
            ).fetchall():
                source_id = (
                    Path(row["input_path"]).name.split(".")[0] if row["input_path"] else row["id"]
                )
                con.execute("UPDATE items SET source_id=? WHERE id=?", (source_id, row["id"]))
            con.execute("PRAGMA user_version=2")

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        con = sqlite3.connect(self.db, timeout=10)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys=ON")
        con.execute("PRAGMA journal_mode=WAL")
        try:
            yield con
            con.commit()
        except BaseException:
            con.rollback()
            raise
        finally:
            con.close()

    def recover(self) -> int:
        """Queued tasks resume; interrupted inference is never silently rerun."""
        with self.connection() as con:
            cursor = con.execute(
                "UPDATE items SET status=CASE WHEN cancel_requested=1 THEN 'cancelled' "
                "ELSE 'failed' END, finished=?, error_code='SERVICE_RESTARTED', "
                "error_message='服务重启中断了处理，可手动重试。' WHERE status='running'",
                (time.time(),),
            )
            return cursor.rowcount

    def add_batch(self, batch: dict[str, Any], items: list[dict[str, Any]]) -> None:
        with self.connection() as con:
            con.execute("BEGIN IMMEDIATE")
            count = con.execute(
                "SELECT COUNT(*) FROM items WHERE status IN ('queued','running')"
            ).fetchone()[0]
            incoming = sum(item["status"] == "queued" for item in items)
            if count + incoming > self.queue_limit:
                raise QueueFullError("队列已满，请等待任务完成后再提交。")
            con.execute(
                "INSERT INTO batches(id,created,expires,retry_of,attempt) VALUES (?,?,?,?,?)",
                (
                    batch["id"],
                    batch["created"],
                    batch["expires"],
                    batch.get("retry_of"),
                    batch["attempt"],
                ),
            )
            for item in items:
                item.setdefault(
                    "source_id",
                    Path(item["input_path"]).name.split(".")[0]
                    if item.get("input_path")
                    else item["id"],
                )
            fields = [
                "source_id",
                "id",
                "batch_id",
                "filename",
                "model_id",
                "status",
                "input_path",
                "width",
                "height",
                "created",
                "finished",
                "error_code",
                "error_message",
                "decode_seconds",
            ]
            statement = (
                f"INSERT INTO items({','.join(fields)}) VALUES ({','.join('?' for _ in fields)})"
            )
            con.executemany(
                statement, [tuple(item.get(field) for field in fields) for item in items]
            )

    def next_item(self) -> dict[str, Any] | None:
        with self.connection() as con:
            con.execute("BEGIN IMMEDIATE")
            row = con.execute(
                "SELECT * FROM items WHERE status='queued' ORDER BY created,id LIMIT 1"
            ).fetchone()
            if row is None:
                return None
            now = time.time()
            con.execute(
                "UPDATE items SET status='running',started=?,queue_seconds=? WHERE id=?",
                (now, now - row["created"], row["id"]),
            )
            result = dict(row)
            result.update(status="running", started=now)
            return result

    def item(self, item_id: str) -> dict[str, Any] | None:
        with self.connection() as con:
            row = con.execute("SELECT * FROM items WHERE id=?", (item_id,)).fetchone()
            return dict(row) if row else None

    def finish(self, item_id: str, status: str, **fields: Any) -> None:
        if status not in TERMINAL:
            raise ValueError("finish requires a terminal state")
        allowed = {"output_path", "metadata", "error_code", "error_message", "write_seconds"}
        if not fields.keys() <= allowed:
            raise ValueError("Unsupported task metadata")
        fields.update(status=status, finished=time.time())
        if "metadata" in fields:
            fields["metadata"] = json.dumps(fields["metadata"], ensure_ascii=False)
        with self.connection() as con:
            con.execute(
                f"UPDATE items SET {','.join(key + '=?' for key in fields)} WHERE id=?",
                (*fields.values(), item_id),
            )

    def cancel(self, batch_id: str) -> None:
        with self.connection() as con:
            con.execute(
                "UPDATE items SET cancel_requested=1 WHERE batch_id=? AND status IN ('queued','running')",
                (batch_id,),
            )
            con.execute(
                "UPDATE items SET status='cancelled',finished=? WHERE batch_id=? AND status='queued'",
                (time.time(), batch_id),
            )

    def batch(self, batch_id: str) -> dict[str, Any] | None:
        with self.connection() as con:
            row = con.execute("SELECT * FROM batches WHERE id=?", (batch_id,)).fetchone()
            if row is None:
                return None
            result = dict(row)
            result["items"] = [
                dict(item)
                for item in con.execute(
                    "SELECT * FROM items WHERE batch_id=? ORDER BY created,id", (batch_id,)
                )
            ]
            return result

    def history(self, limit: int = 100) -> list[dict[str, Any]]:
        with self.connection() as con:
            ids = [
                row[0]
                for row in con.execute(
                    "SELECT id FROM batches ORDER BY created DESC LIMIT ?", (limit,)
                )
            ]
        return [batch for batch_id in ids if (batch := self.batch(batch_id)) is not None]

    def expired_batches(self, now: float | None = None) -> list[dict[str, Any]]:
        now = time.time() if now is None else now
        with self.connection() as con:
            rows = con.execute(
                "SELECT b.id FROM batches b WHERE expired=0 AND expires<? AND NOT EXISTS "
                "(SELECT 1 FROM items i WHERE i.batch_id=b.id AND status IN ('queued','running'))",
                (now,),
            ).fetchall()
        return [batch for row in rows if (batch := self.batch(row[0])) is not None]

    def mark_expired(self, batch_id: str) -> None:
        with self.connection() as con:
            con.execute("UPDATE batches SET expired=1 WHERE id=?", (batch_id,))
            con.execute(
                "UPDATE items SET input_path=NULL,output_path=NULL WHERE batch_id=?", (batch_id,)
            )
