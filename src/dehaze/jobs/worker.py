"""One bounded inference worker, atomic publication and cooperative cancellation."""

from __future__ import annotations

import json
import logging
import shutil
import threading
import time
from pathlib import Path
from typing import Any, Protocol

from .store import JobStore

LOGGER = logging.getLogger("dehaze.jobs")


class Pipeline(Protocol):
    def infer_image(self, model_id: str, input_path: Path, output_path: Path) -> dict[str, Any]: ...


class Worker:
    def __init__(self, store: JobStore, pipeline: Pipeline, timeout_seconds: float = 300) -> None:
        self.store = store
        self.pipeline = pipeline
        self.timeout = timeout_seconds
        self.stop_event = threading.Event()
        self.thread = threading.Thread(target=self.run, name="dehaze-worker", daemon=True)

    def start(self) -> None:
        recovered = self.store.recover()
        LOGGER.info(json.dumps({"event": "startup_recovery", "interrupted": recovered}))
        self.cleanup()
        self.thread.start()

    def stop(self) -> None:
        self.stop_event.set()
        self.thread.join(timeout=3)

    def cleanup(self) -> int:
        batches = self.store.expired_batches()
        cleaned = 0
        for batch in batches:
            directory = self.store.root / "files" / batch["id"]
            try:
                if directory.exists():
                    shutil.rmtree(directory)
            except OSError:
                LOGGER.exception("expiry_cleanup_failed batch_id=%s", batch["id"])
                continue
            self.store.mark_expired(batch["id"])
            cleaned += 1
        return cleaned

    def run(self) -> None:
        last_cleanup = 0.0
        while not self.stop_event.is_set():
            if time.monotonic() - last_cleanup > 60:
                self.cleanup()
                last_cleanup = time.monotonic()
            item = self.store.next_item()
            if item is None:
                self.stop_event.wait(0.2)
                continue
            self.process(item)

    def process(self, item: dict[str, Any]) -> None:
        started = time.perf_counter()
        output = Path(item["input_path"]).parent / f"{item['id']}.output.png"
        temporary = output.with_suffix(".pending.png")
        LOGGER.info(
            json.dumps(
                {"event": "inference_started", "task_id": item["id"], "model_id": item["model_id"]}
            )
        )
        try:
            metadata = self.pipeline.infer_image(
                item["model_id"], Path(item["input_path"]), temporary
            )
            current = self.store.item(item["id"])
            if current and current["cancel_requested"]:
                temporary.unlink(missing_ok=True)
                self.store.finish(item["id"], "cancelled", metadata=metadata)
            elif time.perf_counter() - started > self.timeout:
                temporary.unlink(missing_ok=True)
                self.store.finish(
                    item["id"],
                    "failed",
                    error_code="INFERENCE_TIMEOUT",
                    error_message="处理超过时间限制，结果未发布。",
                    metadata=metadata,
                )
            else:
                publication = time.perf_counter()
                temporary.replace(output)
                self.store.finish(
                    item["id"],
                    "succeeded",
                    output_path=str(output),
                    metadata=metadata,
                    write_seconds=time.perf_counter() - publication,
                )
        except Exception as exc:  # Worker boundary: preserve per-item failure and continue batch.
            temporary.unlink(missing_ok=True)
            LOGGER.exception("inference_failed task_id=%s", item["id"])
            messages = {
                "UnidentifiedImageError": "图片内容损坏或不支持，请重新上传有效图片。",
                "ModelUnavailableError": "所选模型当前不可用，请检查模型登记与训练状态。",
                "TimeoutError": "计算资源等待超时，请稍后重试。",
                "MemoryError": "当前图片处理所需内存不足，请缩小图片后重试。",
            }
            self.store.finish(
                item["id"],
                "failed",
                error_code=type(exc).__name__,
                error_message=messages.get(
                    type(exc).__name__, "处理失败，请按任务编号检查服务日志。"
                ),
            )
        LOGGER.info(
            json.dumps(
                {
                    "event": "inference_finished",
                    "task_id": item["id"],
                    "wall_seconds": time.perf_counter() - started,
                }
            )
        )
