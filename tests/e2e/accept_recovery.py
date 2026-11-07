"""Real isolated CPU service recovery QA. Only processes started here are terminated."""

from __future__ import annotations

import io
import json
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import httpx
from PIL import Image

ROOT = Path("/srv/sentinel-data/LocalWorkspaces/DehazeLab/cache/web_qa/recovery_service")
ROOT.mkdir(parents=True, exist_ok=True)
CONFIG = ROOT / "serving.yaml"
CONFIG.write_text(
    "host: 127.0.0.1\nport: 8011\nstorage_root: "
    + str(ROOT / "storage")
    + "\nqueue_limit: 1\nmin_free_bytes: 0\nretention_days: 7\n",
    encoding="utf-8",
)
LOG = Path("reports/web_recovery_service.log")
client = httpx.Client(base_url="http://127.0.0.1:8011", timeout=60)
evidence: dict[str, Any] = {
    "scope": "Isolated real CPU DCP process; QA-only public synthetic-haze fixture; own child PID only",
    "cases": [],
}


def launch() -> subprocess.Popen[bytes]:
    with LOG.open("ab") as log:
        process = subprocess.Popen(
            [sys.executable, "scripts/serve.py", "--config", str(CONFIG)], stdout=log, stderr=log
        )
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError("QA server exited; see recovery log")
        try:
            if client.get("/api/health").status_code == 200:
                return process
        except httpx.RequestError:
            pass
        time.sleep(0.1)
    process.terminate()
    process.wait(timeout=5)
    raise TimeoutError("QA server startup timeout")


def wait(batch_id: str, states: set[str]) -> dict[str, Any]:
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        result = client.get("/api/jobs/" + batch_id).json()
        if result["status"] in states:
            return result
        time.sleep(0.01)
    raise TimeoutError("QA status wait timeout")


with Image.open(
    "/srv/sentinel-data/LocalWorkspaces/DehazeLab/cache/web_qa/qa_only_astronaut_synthetic_haze.png"
) as image:
    large = image.resize((3000, 3000))
    payload = io.BytesIO()
    large.save(payload, format="JPEG", quality=90)


def submit() -> httpx.Response:
    return client.post(
        "/api/jobs",
        files=[("files", ("qa_only_large.jpg", payload.getvalue(), "image/jpeg"))],
        data={"model_ids": ["dcp_guided"]},
    )


process = launch()
try:
    first = submit()
    first.raise_for_status()
    first_id = first.json()["id"]
    running = wait(first_id, {"running"})
    cancelled_request = client.post("/api/jobs/" + first_id + "/cancel").json()
    cancellation = wait(first_id, {"cancelled", "failed", "succeeded"})
    evidence["cases"].append(
        {
            "case": "actual_inflight_cancel",
            "job_id": first_id,
            "request_state": cancelled_request["status"],
            "cancel_requested": cancelled_request["items"][0]["cancel_requested"],
            "final_state": cancellation["status"],
            "output_url": cancellation["items"][0]["output_url"],
        }
    )
    second = submit()
    second.raise_for_status()
    second_id = second.json()["id"]
    wait(second_id, {"running"})
    full = client.post(
        "/api/jobs",
        files=[
            (
                "files",
                (
                    "qa_only_small.png",
                    Path(
                        "/srv/sentinel-data/LocalWorkspaces/DehazeLab/cache/web_qa/qa_only_astronaut_synthetic_haze.png"
                    ).read_bytes(),
                    "image/png",
                ),
            )
        ],
        data={"model_ids": ["dcp_guided"]},
    )
    evidence["cases"].append(
        {"case": "actual_queue_full", "http_status": full.status_code, "response": full.json()}
    )
    # Kill only this isolated child after confirmed running state, simulating abrupt restart.
    process.send_signal(signal.SIGKILL)
    process.wait(timeout=5)
    process = launch()
    restored = client.get("/api/jobs/" + second_id).json()
    evidence["cases"].append(
        {
            "case": "actual_process_restart",
            "job_id": second_id,
            "status": restored["status"],
            "error_code": restored["items"][0]["error_code"],
            "policy": "running -> failed, no silent rerun",
        }
    )
    # Change only disposable QA metadata to force expiration without waiting seven days.
    import sqlite3

    with sqlite3.connect(ROOT / "storage/jobs.sqlite3") as con:
        con.execute("UPDATE batches SET expires=?", (time.time() - 1,))
    process.terminate()
    process.wait(timeout=8)
    process = launch()
    expired = client.get("/api/jobs/" + first_id).json()
    gone = not (ROOT / "storage/files" / first_id).exists()
    url = "/api/items/" + expired["items"][0]["id"] + "/input"
    evidence["cases"].append(
        {
            "case": "actual_worker_expiry_cleanup",
            "job_id": first_id,
            "expired": expired["expired"],
            "directory_removed": gone,
            "file_http_status": client.get(url).status_code,
            "time_policy": "QA-only expires forced into past, real worker startup cleanup",
        }
    )
finally:
    if process.poll() is None:
        process.terminate()
        process.wait(timeout=8)
    client.close()
evidence["generated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
Path("reports/web_recovery_acceptance.json").write_text(
    json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8"
)
print(json.dumps(evidence, ensure_ascii=False, indent=2))
