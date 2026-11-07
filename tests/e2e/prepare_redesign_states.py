"""Leave a real isolated DCP service alive for browser state acceptance.

QA inputs are public synthetic-haze functionality fixtures. Expiry injects a
past expiry timestamp ONLY into this isolated disposable SQLite, then waits for
actual worker cleanup. Production port 8000 and training are never modified.
"""

from __future__ import annotations

import io
import json
import socket
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
from PIL import Image

WORKSPACE = Path(__file__).resolve().parents[2]
QA_ROOT = Path("/srv/sentinel-data/LocalWorkspaces/DehazeLab/cache/web_qa/redesign_states")
FIXTURE = QA_ROOT.parent / "qa_only_astronaut_synthetic_haze.png"
URL = "http://127.0.0.1:8012"
REPORT = WORKSPACE / "reports/frontend_redesign_states.json"


def main() -> None:
    # Never mistake an already-running instance for the child started below.
    with socket.socket() as probe:
        try:
            probe.bind(("127.0.0.1", 8012))
        except OSError as exc:
            raise RuntimeError(
                "QA port 8012 is already in use; existing records remain untouched"
            ) from exc
    QA_ROOT.mkdir(parents=True, exist_ok=True)
    config = QA_ROOT / "serving.yaml"
    config.write_text(
        "host: 127.0.0.1\nport: 8012\nstorage_root: "
        + str(QA_ROOT / "storage")
        + "\nregistry_path: "
        + str(WORKSPACE / "reports/model_registry.json")
        + "\nreports_root: "
        + str(WORKSPACE / "reports")
        + "\nfrontend_dist: "
        + str(WORKSPACE / "frontend/dist")
        + "\ndevice: cpu\nqueue_limit: 32\nretention_days: 7\n",
        encoding="utf-8",
    )
    log_path = QA_ROOT / "service.log"
    command = [sys.executable, str(WORKSPACE / "scripts/serve.py"), "--config", str(config)]
    with log_path.open("ab") as log:
        process = subprocess.Popen(
            command, cwd=WORKSPACE, stdout=log, stderr=log, start_new_session=True
        )
    evidence: dict[str, Any] = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "scope": "isolated actual CPU DCP browser state acceptance; no quality metrics; no test substitutes",
        "base_url": URL,
        "qa_root": str(QA_ROOT),
        "storage_root": str(QA_ROOT / "storage"),
        "service_pid": process.pid,
        "start_command": command,
        "cwd": str(WORKSPACE),
        "config": str(config),
        "log": str(log_path),
        "production_untouched": "Port 8000 jobs/database, training, raw sources unchanged",
        "fixture": str(FIXTURE),
        "cases": [],
        "service_left_running": True,
    }

    def save() -> None:
        REPORT.write_text(json.dumps(evidence, ensure_ascii=False, indent=2))
        (QA_ROOT / "acceptance.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2))

    save()
    print(
        json.dumps({"service_pid": process.pid, "base_url": URL, "report": str(REPORT)}), flush=True
    )
    with httpx.Client(base_url=URL, timeout=60) as client:
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise RuntimeError("Isolated service exited; see recorded log")
            try:
                health = client.get("/api/health")
                if health.is_success:
                    evidence["health"] = health.json()
                    break
            except httpx.RequestError:
                pass
            time.sleep(0.1)
        else:
            raise TimeoutError("Isolated service startup timeout")

        def wait(job_id: str, states: set[str], seconds: float = 40) -> dict[str, Any]:
            deadline = time.monotonic() + seconds
            while time.monotonic() < deadline:
                response = client.get("/api/jobs/" + job_id)
                response.raise_for_status()
                job = response.json()
                if job["status"] in states:
                    return job
                time.sleep(0.02)
            raise TimeoutError("Requested actual state not reached")

        def submit(name: str, data: bytes, media: str = "image/png") -> str:
            response = client.post(
                "/api/jobs",
                files=[("files", (name, data, media))],
                data={"model_ids": ["dcp_guided"]},
            )
            response.raise_for_status()
            return str(response.json()["id"])

        small = FIXTURE.read_bytes()
        completed_id = submit("QA_only_completed.png", small)
        completed = wait(completed_id, {"succeeded", "failed"})
        if completed["status"] != "succeeded":
            raise RuntimeError("Actual DCP must succeed")
        evidence["cases"].append({"case": "completed", "job_id": completed_id, "state": completed})
        save()
        print("completed: " + completed_id, flush=True)
        with Image.open(FIXTURE) as image:
            large = image.convert("RGB").resize((3000, 3000))
            payload = io.BytesIO()
            large.save(payload, format="JPEG", quality=90)
        cancelled_id = submit("QA_only_large_cancel.jpg", payload.getvalue(), "image/jpeg")
        wait(cancelled_id, {"running"})
        response = client.post("/api/jobs/" + cancelled_id + "/cancel")
        response.raise_for_status()
        request = response.json()
        cancelled = wait(cancelled_id, {"cancelled", "failed", "succeeded"})
        if cancelled["status"] != "cancelled" or cancelled["items"][0]["output_url"]:
            raise RuntimeError("Expected actual cancellation without published output")
        evidence["cases"].append(
            {
                "case": "cancelled",
                "job_id": cancelled_id,
                "cancel_request": request,
                "state": cancelled,
            }
        )
        save()
        print("cancelled: " + cancelled_id, flush=True)
        expired_id = submit("QA_only_expire.png", small)
        expired = wait(expired_id, {"succeeded", "failed"})
        if expired["status"] != "succeeded":
            raise RuntimeError("Expiry case requires actual completed result first")
        # Time injection is scoped to one QA batch; worker performs deletion.
        forced_expiry = time.time() - 1
        with sqlite3.connect(QA_ROOT / "storage/jobs.sqlite3") as con:
            con.execute("UPDATE batches SET expires=? WHERE id=?", (forced_expiry, expired_id))
        expiry_case: dict[str, Any] = {
            "case": "expired",
            "job_id": expired_id,
            "before": expired,
            "injection": "Only this QA batch expires set into past to avoid seven-day wait; no status/path rewrite",
            "forced_expires": forced_expiry,
            "cleanup": "pending actual periodic worker",
        }
        evidence["cases"].append(expiry_case)
        save()
        print("expiry injected; actual worker pending: " + expired_id, flush=True)
        deadline = time.monotonic() + 80
        while time.monotonic() < deadline:
            expired = client.get("/api/jobs/" + expired_id).json()
            if expired["expired"]:
                break
            time.sleep(0.25)
        else:
            raise TimeoutError("Actual periodic cleanup did not run")
        item_id = expired["items"][0]["id"]
        gone = not (QA_ROOT / "storage/files" / expired_id).exists()
        http_status = client.get("/api/items/" + item_id + "/input").status_code
        if not gone or http_status != 410:
            raise RuntimeError("Expiry cleanup incomplete")
        expiry_case.update(
            {
                "cleanup": "actual periodic worker succeeded",
                "state": expired,
                "directory_removed": gone,
                "file_http_status": http_status,
            }
        )
        evidence["completed_at"] = datetime.now(timezone.utc).isoformat()
        save()
        print(
            "expired: " + expired_id + "; service remains running PID " + str(process.pid),
            flush=True,
        )


if __name__ == "__main__":
    main()
