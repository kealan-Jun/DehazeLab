"""Isolated synthetic fixtures validate Web failure risks, not research performance."""

from __future__ import annotations

import io
import threading
import time
import zipfile
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from dehaze.api import ServingConfig, create_app
from dehaze.jobs import JobStore, QueueFullError


class TestRegistry:
    __test__ = False

    def list_models(self) -> list[dict[str, Any]]:
        return [
            {
                "model_id": name,
                "name": name,
                "architecture": name,
                "available": available,
                "reason": None if available else "TEST unavailable",
                "run_id": "TEST-FIXTURE",
                "checkpoint": "/private/path",
            }
            for name, available in (
                ("test_ok", True),
                ("test_second", True),
                ("test_absent", False),
            )
        ]


class TestPipeline:
    __test__ = False

    def infer_image(self, model_id: str, input_path: Path, output_path: Path) -> dict[str, Any]:
        with Image.open(input_path) as image:
            image.save(output_path)
            width, height = image.size
        return {
            "model_id": model_id,
            "width": width,
            "height": height,
            "elapsed_seconds": 0.01,
            "device": "cpu",
            "run_id": "TEST-FIXTURE",
        }


def png(width: int = 24, height: int = 20) -> bytes:
    result = io.BytesIO()
    Image.new("RGB", (width, height), (100, 140, 160)).save(result, format="PNG")
    return result.getvalue()


def setup_app(tmp_path: Path, **overrides: Any) -> Any:
    config = ServingConfig(storage_root=tmp_path, min_free_bytes=0, **overrides)
    return create_app(config, registry=TestRegistry(), pipeline=TestPipeline(), start_worker=False)


def submit(
    client: TestClient, files: list[tuple[str, bytes]], models: tuple[str, ...] = ("test_ok",)
) -> Any:
    return client.post(
        "/api/jobs",
        files=[("files", (name, payload, "image/png")) for name, payload in files],
        data={"model_ids": list(models)},
    )


def drain(app: Any) -> None:
    while item := app.state.store.next_item():
        app.state.worker.process(item)


def test_complete_and_partial_batch_model_compare_download(tmp_path: Path) -> None:
    app = setup_app(tmp_path)
    with TestClient(app) as client:
        assert "checkpoint" not in client.get("/api/models").json()[0]
        response = submit(
            client,
            [("../same.png", png()), ("bad.png", b"not an image")],
            ("test_ok", "test_second"),
        )
        assert response.status_code == 202
        batch = response.json()
        assert batch["total"] == 4 and batch["failed"] == 2
        drain(app)
        result = client.get(f"/api/jobs/{batch['id']}").json()
        assert result["partial_failure"] and result["completed"] == 4
        good = [item for item in result["items"] if item["status"] == "succeeded"]
        assert len({item["source_id"] for item in good}) == 1
        assert good[0]["filename"] == "same.png"
        assert good[0]["width"] == 24 and good[0]["height"] == 20
        assert "input_path" not in good[0]
        assert client.get(good[0]["download_url"]).content == png()
        archive = client.get(f"/api/jobs/{batch['id']}/download")
        with zipfile.ZipFile(io.BytesIO(archive.content)) as handle:
            assert len([name for name in handle.namelist() if name.endswith(".png")]) == 2
            assert "说明.json" in handle.namelist()
        retry = client.post(f"/api/jobs/{batch['id']}/retry")
        assert retry.status_code == 202 and retry.json()["total"] == 2
        drain(app)
        retry_result = client.get(f"/api/jobs/{retry.json()['id']}").json()
        assert retry_result["failed"] == 2 and retry_result["attempt"] == 1
        assert client.get("/api/jobs").json()[0]["id"] == retry_result["id"]
        assert client.get("/api/items/arbitrary-server-path/output").status_code == 404


def test_upload_and_readiness_guards(tmp_path: Path) -> None:
    app = setup_app(tmp_path, max_file_bytes=1024, max_pixels=1024, max_batch_files=2)
    with TestClient(app) as client:
        assert submit(client, [("x.png", png())], ("test_absent",)).status_code == 409
        assert submit(client, [("x.png", b"x" * 1025)]).status_code == 413
        oversized_pixels = submit(client, [("big.png", png(40, 40))]).json()
        assert oversized_pixels["items"][0]["error_code"] == "INVALID_IMAGE"
        assert submit(client, [("x.png", png())] * 3).status_code == 422
        assert list((tmp_path / "files").iterdir()) == [tmp_path / "files" / oversized_pixels["id"]]


def test_cancel_queue_overload_restart_expiry_and_retry_limit(tmp_path: Path) -> None:
    app = setup_app(tmp_path, queue_limit=1, retry_limit=0)
    with TestClient(app) as client:
        first = submit(client, [("first.png", png())]).json()
        assert submit(client, [("second.png", png())]).status_code == 429
        cancelled = client.post(f"/api/jobs/{first['id']}/cancel").json()
        assert cancelled["items"][0]["status"] == "cancelled"
        next_batch = submit(client, [("restart.png", png())]).json()
        app.state.store.next_item()
        assert app.state.store.recover() == 1
        recovered = client.get(f"/api/jobs/{next_batch['id']}").json()
        assert (
            recovered["status"] == "failed"
            and recovered["items"][0]["error_code"] == "SERVICE_RESTARTED"
        )
        assert client.post(f"/api/jobs/{next_batch['id']}/retry").status_code == 409
        with app.state.store.connection() as con:
            con.execute("UPDATE batches SET expires=?", (time.time() - 1,))
        assert app.state.worker.cleanup() == 2
        expired = client.get(f"/api/jobs/{first['id']}").json()
        assert expired["expired"] and expired["items"][0]["input_url"] is None
        assert client.get(f"/api/items/{first['items'][0]['id']}/input").status_code == 410
        assert not (tmp_path / "files" / first["id"]).exists()


def test_transactional_queue_two_simultaneous_requests(tmp_path: Path) -> None:
    store = JobStore(tmp_path, queue_limit=1)
    barrier = threading.Barrier(2)
    statuses: list[str] = []

    def attempt(identifier: str) -> None:
        barrier.wait()
        try:
            store.add_batch(
                {
                    "id": identifier,
                    "created": time.time(),
                    "expires": time.time() + 100,
                    "attempt": 0,
                },
                [
                    {
                        "id": identifier,
                        "batch_id": identifier,
                        "filename": "x",
                        "model_id": "test",
                        "created": time.time(),
                        "status": "queued",
                    }
                ],
            )
            statuses.append("accepted")
        except QueueFullError:
            statuses.append("full")

    threads = [threading.Thread(target=attempt, args=(identifier,)) for identifier in ("a", "b")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(statuses) == ["accepted", "full"]


def test_inflight_cancellation_and_timeout_atomic_result(tmp_path: Path) -> None:
    from dehaze.jobs import Worker

    store = JobStore(tmp_path)
    source = tmp_path / "source.png"
    source.write_bytes(png())
    store.add_batch(
        {"id": "batch", "created": time.time(), "expires": time.time() + 100, "attempt": 0},
        [
            {
                "id": "item",
                "batch_id": "batch",
                "filename": "x",
                "model_id": "test",
                "created": time.time(),
                "status": "queued",
                "input_path": str(source),
            }
        ],
    )
    item = store.next_item()
    assert item is not None
    store.cancel("batch")
    Worker(store, TestPipeline()).process(item)
    assert store.item("item")["status"] == "cancelled"
    assert not list(tmp_path.glob("*.output.png"))
    store.add_batch(
        {"id": "batch2", "created": time.time(), "expires": time.time() + 100, "attempt": 0},
        [
            {
                "id": "item2",
                "batch_id": "batch2",
                "filename": "x",
                "model_id": "test",
                "created": time.time(),
                "status": "queued",
                "input_path": str(source),
            }
        ],
    )
    item2 = store.next_item()
    assert item2 is not None
    Worker(store, TestPipeline(), timeout_seconds=0.000001).process(item2)
    assert store.item("item2")["error_code"] == "INFERENCE_TIMEOUT"
    assert not list(tmp_path.glob("*.output.png"))


def test_real_dcp_cli_shared_pipeline_pixels(tmp_path: Path) -> None:
    """Algorithm integration on labelled synthetic fixture, not quality evidence."""
    from dehaze.inference import InferencePipeline, ModelRegistry

    config = ServingConfig(storage_root=tmp_path / "service", min_free_bytes=0)
    registry = ModelRegistry(tmp_path / "absent-registry.json")
    pipeline = InferencePipeline(registry, device="cpu")
    app = create_app(config, registry=registry, pipeline=pipeline, start_worker=False)
    source = tmp_path / "source.png"
    source.write_bytes(png(31, 27))
    expected = tmp_path / "expected.png"
    pipeline.infer_image("dcp_guided", source, expected)
    with TestClient(app) as client:
        batch = submit(client, [("fixture.png", source.read_bytes())], ("dcp_guided",)).json()
        drain(app)
        detail = client.get(f"/api/jobs/{batch['id']}").json()
        item = detail["items"][0]
        assert item["status"] == "succeeded", item
        assert client.get(item["output_url"]).content == expected.read_bytes()
        assert not client.get("/api/health").json()["neural_model_ready"]
        assert submit(client, [("fixture.png", png())], ("full",)).status_code == 409


def test_exif_orientation_matches_shared_input_protocol(tmp_path: Path) -> None:
    """EXIF rotation must survive upload normalization, matching the CLI contract."""
    app = setup_app(tmp_path)
    image = Image.new("RGB", (25, 19), (70, 120, 180))
    exif = image.getexif()
    exif[274] = 6
    raw = io.BytesIO()
    image.save(raw, format="JPEG", exif=exif)
    with TestClient(app) as client:
        response = submit(client, [("oriented.jpg", raw.getvalue())])
        assert response.status_code == 202
        batch = response.json()
        drain(app)
        result = client.get(f"/api/jobs/{batch['id']}").json()["items"][0]
        assert (result["width"], result["height"]) == (19, 25)
        with Image.open(io.BytesIO(client.get(result["output_url"]).content)) as restored:
            assert restored.size == (19, 25)


def test_cleanup_failure_remains_retryable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A failed filesystem cleanup cannot falsely claim files expired/deleted."""
    app = setup_app(tmp_path)
    with TestClient(app) as client:
        batch = submit(client, [("valid.png", png())]).json()
        drain(app)
        with app.state.store.connection() as con:
            con.execute("UPDATE batches SET expires=?", (time.time() - 1,))

        def refuse(_path: Path) -> None:
            raise PermissionError("TEST cleanup refusal")

        monkeypatch.setattr("dehaze.jobs.worker.shutil.rmtree", refuse)
        assert app.state.worker.cleanup() == 0
        assert not app.state.store.batch(batch["id"])["expired"]
        assert app.state.store.expired_batches()


def test_retry_and_expiry_preserve_input_identity(tmp_path: Path) -> None:
    app = setup_app(tmp_path)
    with TestClient(app) as client:
        batch = submit(client, [("same.png", png())], ("test_ok", "test_second")).json()
        source_id = batch["items"][0]["source_id"]
        for item in batch["items"]:
            app.state.store.finish(
                item["id"], "failed", error_code="TEST_RETRY", error_message="TEST only"
            )
        retry = client.post(f"/api/jobs/{batch['id']}/retry").json()
        drain(app)
        result = client.get(f"/api/jobs/{retry['id']}").json()
        assert result["succeeded"] == 2
        assert {item["source_id"] for item in result["items"]} == {source_id}
        with app.state.store.connection() as con:
            con.execute("UPDATE batches SET expires=?", (time.time() - 1,))
        app.state.worker.cleanup()
        expired = client.get(f"/api/jobs/{retry['id']}").json()
        assert {item["source_id"] for item in expired["items"]} == {source_id}


def test_source_identity_schema_migration_preserves_existing_records(tmp_path: Path) -> None:
    store = JobStore(tmp_path)
    source = tmp_path / "original.input.png"
    source.write_bytes(png())
    store.add_batch(
        {"id": "legacy", "created": time.time(), "expires": time.time() + 100, "attempt": 0},
        [
            {
                "id": "item",
                "batch_id": "legacy",
                "filename": "same.png",
                "model_id": "test",
                "created": time.time(),
                "status": "queued",
                "input_path": str(source),
            }
        ],
    )
    with store.connection() as con:
        con.execute("ALTER TABLE items DROP COLUMN source_id")
        con.execute("PRAGMA user_version=1")
    restored = JobStore(tmp_path)
    item = restored.item("item")
    assert item["source_id"] == "original"
    assert item["status"] == "queued" and item["input_path"] == str(source)
    assert source.read_bytes() == png()
    assert len(list((tmp_path / "migration_backups").glob("*.sqlite3"))) == 1
