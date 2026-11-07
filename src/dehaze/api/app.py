"""FastAPI boundary: identifiers only, validated image uploads and honest readiness."""

from __future__ import annotations

import fcntl
import json
import logging
import shutil
import time
import uuid
import zipfile
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import BaseModel
from starlette.background import BackgroundTask

from dehaze.jobs import JobStore, QueueFullError, Worker

from .config import ServingConfig

LOGGER = logging.getLogger("dehaze.api")


class ItemResponse(BaseModel):
    id: str
    filename: str
    source_id: str
    model_id: str
    status: str
    width: int | None
    height: int | None
    created: float
    started: float | None
    finished: float | None
    cancel_requested: bool
    error_code: str | None
    error_message: str | None
    metadata: dict[str, Any] | None
    queue_seconds: float | None
    decode_seconds: float | None
    write_seconds: float | None
    input_url: str | None
    output_url: str | None
    download_url: str | None


class BatchResponse(BaseModel):
    id: str
    created: float
    expires: float
    expired: bool
    attempt: int
    retry_of: str | None
    status: str
    total: int
    completed: int
    succeeded: int
    failed: int
    cancelled: int
    partial_failure: bool
    items: list[ItemResponse]


def public_batch(batch: dict[str, Any]) -> BatchResponse:
    items = batch["items"]
    counts = {
        state: sum(item["status"] == state for item in items)
        for state in ("queued", "running", "succeeded", "failed", "cancelled")
    }
    status = (
        "running"
        if counts["running"]
        else "queued"
        if counts["queued"]
        else "failed"
        if counts["failed"]
        else "cancelled"
        if counts["cancelled"]
        else "succeeded"
    )
    public_items = []
    for item in items:
        value = {
            key: item[key]
            for key in ItemResponse.model_fields
            if key in item and key not in {"metadata", "cancel_requested"}
        }
        value["source_id"] = item.get("source_id") or (
            Path(item["input_path"]).name.split(".")[0] if item["input_path"] else item["id"]
        )
        metadata = json.loads(item["metadata"]) if item["metadata"] else None
        public_fields = {
            "width",
            "height",
            "elapsed_seconds",
            "preprocessing_seconds",
            "inference_seconds",
            "write_seconds",
            "device",
            "model_id",
            "architecture",
            "run_id",
            "weight_sha256",
            "preprocessing",
            "output_processing",
        }
        value["metadata"] = (
            {key: val for key, val in metadata.items() if key in public_fields}
            if metadata
            else None
        )
        value["cancel_requested"] = bool(item["cancel_requested"])
        available = not batch["expired"]
        value["input_url"] = (
            f"/api/items/{item['id']}/input" if available and item["width"] else None
        )
        value["output_url"] = (
            f"/api/items/{item['id']}/output"
            if available and item["status"] == "succeeded"
            else None
        )
        value["download_url"] = f"/api/items/{item['id']}/download" if value["output_url"] else None
        public_items.append(ItemResponse(**value))
    return BatchResponse(
        id=batch["id"],
        created=batch["created"],
        expires=batch["expires"],
        expired=bool(batch["expired"]),
        attempt=batch["attempt"],
        retry_of=batch["retry_of"],
        status=status,
        total=len(items),
        completed=counts["succeeded"] + counts["failed"] + counts["cancelled"],
        succeeded=counts["succeeded"],
        failed=counts["failed"],
        cancelled=counts["cancelled"],
        partial_failure=bool(counts["failed"] and counts["succeeded"]),
        items=public_items,
    )


def create_app(
    config: ServingConfig | None = None,
    *,
    registry: Any = None,
    pipeline: Any = None,
    start_worker: bool = True,
) -> FastAPI:
    """Dependency injection exists for isolated tests only; real startup uses strict registry."""
    config = config or ServingConfig()
    if registry is None or pipeline is None:
        from dehaze.inference import InferencePipeline, ModelRegistry

        registry = registry or ModelRegistry(config.registry_path)
        pipeline = pipeline or InferencePipeline(
            registry, device=config.device, max_cached_models=1
        )
    store = JobStore(config.storage_root, config.queue_limit)
    worker = Worker(store, pipeline, config.timeout_seconds)

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        # A second uvicorn process must not start a competing worker/model cache.
        lock = (config.storage_root / "service.lock").open("a+")
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            lock.close()
            raise RuntimeError("本项目服务已有实例运行；只允许一个 API 进程。") from None
        if start_worker:
            worker.start()
        try:
            yield
        finally:
            if start_worker:
                worker.stop()
            fcntl.flock(lock, fcntl.LOCK_UN)
            lock.close()

    app = FastAPI(title="DehazeLab 图像去雾", version="1.0.0", lifespan=lifespan)
    app.state.store = store
    app.state.worker = worker
    app.state.config = config

    @app.exception_handler(HTTPException)
    async def http_error(_request: Any, exc: HTTPException) -> JSONResponse:
        detail = (
            exc.detail
            if isinstance(exc.detail, dict)
            else {"code": "REQUEST_ERROR", "message": str(exc.detail)}
        )
        return JSONResponse({"error": detail}, status_code=exc.status_code, headers=exc.headers)

    def error(status: int, code: str, message: str) -> HTTPException:
        return HTTPException(status, {"code": code, "message": message})

    def get_batch(batch_id: str) -> dict[str, Any]:
        value = store.batch(batch_id)
        if value is None:
            raise error(404, "JOB_NOT_FOUND", "任务不存在。")
        return value

    def check_models(model_ids: list[str]) -> None:
        models = {entry["model_id"]: entry for entry in registry.list_models()}
        for model_id in model_ids:
            entry = models.get(model_id)
            if not entry or not entry["available"]:
                reason = entry.get("reason", "缺少已验证的训练权重。") if entry else "模型未登记。"
                raise error(409, "MODEL_UNAVAILABLE", f"{model_id} 不可用：{reason}")

    def check_space() -> None:
        if shutil.disk_usage(config.storage_root).free < config.min_free_bytes:
            raise error(507, "STORAGE_LOW", "本地数据盘可用空间不足，暂停接收新任务。")

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        models = registry.list_models()
        return {
            "service": "healthy",
            "worker_alive": worker.thread.is_alive() if start_worker else False,
            "model_ready": any(item["available"] for item in models),
            "neural_model_ready": any(
                item["available"] and item["model_id"] != "dcp_guided" for item in models
            ),
            "device": config.device,
            "retention_days": config.retention_days,
            "retry_limit": config.retry_limit,
            "limits": {
                "max_batch_files": config.max_batch_files,
                "max_models": config.max_models_per_request,
                "max_file_bytes": config.max_file_bytes,
                "max_pixels": config.max_pixels,
                "queue_limit": config.queue_limit,
            },
        }

    @app.get("/api/models")
    def models() -> list[dict[str, Any]]:
        # Only public registry metadata; no arbitrary server paths leak into the API.
        hidden = {"checkpoint", "checkpoint_path", "weight_path", "weights_path"}
        return [
            {key: value for key, value in entry.items() if key not in hidden}
            for entry in registry.list_models()
        ]

    @app.get("/api/reports")
    def reports() -> dict[str, Any]:
        result: dict[str, Any] = {
            "status": "pending",
            "message": "正式实验报告尚未生成，当前界面不显示示例指标。",
            "reports": [],
        }
        for filename in (
            "evaluation_summary.json",
            "benchmark_summary.json",
            "experiment_summary.json",
        ):
            path = config.reports_root / filename
            if path.is_file():
                with path.open(encoding="utf-8") as handle:
                    result["reports"].append({"name": filename, "data": json.load(handle)})
        if result["reports"]:
            result.update(
                status="available",
                message="以下内容来自实际报告文件，请结合报告中的完整性与设备说明。",
            )
        return result

    @app.get("/api/jobs", response_model=list[BatchResponse])
    def history() -> list[BatchResponse]:
        return [public_batch(batch) for batch in store.history()]

    @app.get("/api/jobs/{batch_id}", response_model=BatchResponse)
    def detail(batch_id: str) -> BatchResponse:
        return public_batch(get_batch(batch_id))

    @app.post("/api/jobs", response_model=BatchResponse, status_code=202)
    async def submit(
        files: Annotated[list[UploadFile], File()], model_ids: Annotated[list[str], Form()]
    ) -> BatchResponse:
        model_ids = list(dict.fromkeys(model_ids))
        if not files or len(files) > config.max_batch_files:
            raise error(422, "BATCH_LIMIT", f"每批支持 1—{config.max_batch_files} 张图片。")
        if not model_ids or len(model_ids) > config.max_models_per_request:
            raise error(422, "MODEL_LIMIT", "请选择允许数量内的模型。")
        check_models(model_ids)
        check_space()
        batch_id = uuid.uuid4().hex
        directory = config.storage_root / "files" / batch_id
        directory.mkdir(parents=True)
        now = time.time()
        entries: list[dict[str, Any]] = []
        try:
            for upload in files:
                source_id = uuid.uuid4().hex
                raw_path = directory / f"{source_id}.upload"
                written = 0
                with raw_path.open("wb") as handle:
                    while chunk := await upload.read(1024 * 1024):
                        written += len(chunk)
                        if written > config.max_file_bytes:
                            raise error(413, "FILE_TOO_LARGE", "图片超过单文件大小限制。")
                        handle.write(chunk)
                started_decode = time.perf_counter()
                width = height = None
                input_path = raw_path
                failure: tuple[str, str] | None = None
                try:
                    with Image.open(raw_path) as image:
                        if image.format not in {"PNG", "JPEG", "WEBP"}:
                            raise ValueError("仅支持 PNG、JPEG 与 WebP。")
                        width, height = image.size
                        if width * height > config.max_pixels:
                            raise ValueError("图片像素数量超过限制。")
                        image.verify()
                    input_path = directory / f"{source_id}.input.png"
                    with Image.open(raw_path) as image:
                        normalized = ImageOps.exif_transpose(image).convert("RGB")
                        width, height = normalized.size
                        normalized.save(input_path)
                    raw_path.unlink()
                except (
                    UnidentifiedImageError,
                    OSError,
                    ValueError,
                    Image.DecompressionBombError,
                ) as exc:
                    width = height = None
                    reason = (
                        str(exc)
                        if isinstance(exc, ValueError)
                        else "文件损坏、无法解码或不是支持的图片。"
                    )
                    failure = ("INVALID_IMAGE", f"图片无法处理：{reason}")
                decode_seconds = time.perf_counter() - started_decode
                filename = (upload.filename or "image").replace("\\", "/").split("/")[-1][:160]
                for model_id in model_ids:
                    entries.append(
                        {
                            "id": uuid.uuid4().hex,
                            "batch_id": batch_id,
                            "source_id": source_id,
                            "filename": filename,
                            "model_id": model_id,
                            "status": "failed" if failure else "queued",
                            "input_path": str(input_path),
                            "width": width,
                            "height": height,
                            "created": now,
                            "finished": now if failure else None,
                            "error_code": failure[0] if failure else None,
                            "error_message": failure[1] if failure else None,
                            "decode_seconds": decode_seconds,
                        }
                    )
            store.add_batch(
                {
                    "id": batch_id,
                    "created": now,
                    "expires": now + config.retention_days * 86400,
                    "attempt": 0,
                },
                entries,
            )
        except BaseException:
            shutil.rmtree(directory, ignore_errors=True)
            raise
        finally:
            for upload in files:
                await upload.close()
        LOGGER.info(
            json.dumps({"event": "batch_accepted", "batch_id": batch_id, "items": len(entries)})
        )
        return public_batch(get_batch(batch_id))

    @app.exception_handler(QueueFullError)
    async def queue_full(_request: Any, _exc: QueueFullError) -> JSONResponse:
        return JSONResponse(
            {"error": {"code": "QUEUE_FULL", "message": "队列已满，请等待后重试。"}},
            status_code=429,
        )

    @app.post("/api/jobs/{batch_id}/cancel", response_model=BatchResponse)
    def cancel(batch_id: str) -> BatchResponse:
        get_batch(batch_id)
        store.cancel(batch_id)
        return public_batch(get_batch(batch_id))

    @app.post("/api/jobs/{batch_id}/retry", response_model=BatchResponse, status_code=202)
    def retry(batch_id: str) -> BatchResponse:
        previous = get_batch(batch_id)
        if previous["expired"]:
            raise error(410, "RESULT_EXPIRED", "输入已过期，请重新上传。")
        if previous["attempt"] >= config.retry_limit:
            raise error(409, "RETRY_LIMIT", "已达到重试次数上限，请检查失败原因后重新上传。")
        failed = [item for item in previous["items"] if item["status"] == "failed"]
        if not failed:
            raise error(409, "NO_FAILED_ITEMS", "当前没有可重试的失败项。")
        check_models(list({item["model_id"] for item in failed}))
        check_space()
        new_id = uuid.uuid4().hex
        directory = config.storage_root / "files" / new_id
        directory.mkdir(parents=True)
        now = time.time()
        try:
            entries = []
            for item in failed:
                item_id = uuid.uuid4().hex
                source = Path(item["input_path"])
                target = directory / f"{item_id}.input{source.suffix}"
                shutil.copyfile(source, target)
                entries.append(
                    {
                        "id": item_id,
                        "batch_id": new_id,
                        "source_id": item["source_id"],
                        "filename": item["filename"],
                        "model_id": item["model_id"],
                        "status": "queued",
                        "input_path": str(target),
                        "width": item["width"],
                        "height": item["height"],
                        "created": now,
                    }
                )
            store.add_batch(
                {
                    "id": new_id,
                    "created": now,
                    "expires": now + config.retention_days * 86400,
                    "attempt": previous["attempt"] + 1,
                    "retry_of": batch_id,
                },
                entries,
            )
        except BaseException:
            shutil.rmtree(directory, ignore_errors=True)
            raise
        return public_batch(get_batch(new_id))

    def file_for(item_id: str, kind: str) -> tuple[Path, dict[str, Any]]:
        item = store.item(item_id)
        if item is None:
            raise error(404, "ITEM_NOT_FOUND", "图片任务不存在。")
        batch = get_batch(item["batch_id"])
        if batch["expired"]:
            raise error(410, "RESULT_EXPIRED", "文件保留期已结束。")
        field = "input_path" if kind == "input" else "output_path"
        if kind != "input" and item["status"] != "succeeded":
            raise error(409, "RESULT_NOT_READY", "该结果尚未成功生成。")
        path = Path(item[field]) if item[field] else None
        if path is None or not path.is_file():
            raise error(404, "FILE_NOT_FOUND", "文件不存在。")
        return path, item

    @app.get("/api/items/{item_id}/input")
    def input_image(item_id: str) -> FileResponse:
        path, item = file_for(item_id, "input")
        if item["width"] is None:
            raise error(409, "INVALID_IMAGE", "此上传未通过图像解码检查。")
        return FileResponse(path, media_type="image/png")

    @app.get("/api/items/{item_id}/output")
    def output_image(item_id: str) -> FileResponse:
        path, _ = file_for(item_id, "output")
        return FileResponse(path, media_type="image/png")

    @app.get("/api/items/{item_id}/download")
    def download(item_id: str) -> FileResponse:
        path, item = file_for(item_id, "output")
        return FileResponse(
            path,
            media_type="image/png",
            filename=f"{Path(item['filename']).stem}_{item['model_id']}.png",
        )

    @app.get("/api/jobs/{batch_id}/download")
    def download_zip(batch_id: str) -> FileResponse:
        batch = get_batch(batch_id)
        if batch["expired"]:
            raise error(410, "RESULT_EXPIRED", "结果已过期。")
        succeeded = [item for item in batch["items"] if item["status"] == "succeeded"]
        if not succeeded:
            raise error(409, "RESULT_NOT_READY", "没有可下载的成功结果。")
        archive = config.storage_root / f"download-{uuid.uuid4().hex}.zip"
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as handle:
            for item in succeeded:
                path, _ = file_for(item["id"], "output")
                handle.write(
                    path, f"{item['id'][:8]}_{Path(item['filename']).stem}_{item['model_id']}.png"
                )
            handle.writestr(
                "说明.json",
                json.dumps(
                    {
                        "batch_id": batch_id,
                        "included": len(succeeded),
                        "total": len(batch["items"]),
                        "failed": sum(item["status"] == "failed" for item in batch["items"]),
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
            )
        return FileResponse(
            archive,
            media_type="application/zip",
            filename=f"dehaze-{batch_id[:8]}.zip",
            background=BackgroundTask(archive.unlink, missing_ok=True),
        )

    @app.get("/{frontend_path:path}", include_in_schema=False)
    def frontend(frontend_path: str) -> FileResponse:
        if frontend_path.startswith("api/"):
            raise error(404, "ENDPOINT_NOT_FOUND", "接口不存在。")
        root = config.frontend_dist.resolve()
        candidate = (root / frontend_path).resolve()
        if candidate.is_relative_to(root) and candidate.is_file():
            return FileResponse(candidate)
        index = root / "index.html"
        if not index.is_file():
            raise error(503, "FRONTEND_NOT_BUILT", "请先运行 npm --prefix frontend run build。")
        return FileResponse(index)

    return app
