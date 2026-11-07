import hashlib
import io
import json
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import httpx
import numpy as np
from PIL import Image
from skimage.data import astronaut

root = Path("/srv/sentinel-data/LocalWorkspaces/DehazeLab/cache/web_qa")
root.mkdir(parents=True, exist_ok=True)
clear = astronaut()
hazy = np.uint8(np.round(clear.astype(float) * 0.6 + 255 * 0.4))
fixture = root / "qa_only_astronaut_synthetic_haze.png"
Image.fromarray(hazy).save(fixture)
client = httpx.Client(base_url="http://127.0.0.1:8000", timeout=30)


def wait(job: str) -> dict:
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        value = client.get("/api/jobs/" + job).json()
        if value["status"] not in ("running", "queued"):
            return value
        time.sleep(0.05)
    raise TimeoutError("Acceptance job did not terminate within 60 seconds")


evidence = {
    "fixture": str(fixture),
    "fixture_sha256": hashlib.sha256(fixture.read_bytes()).hexdigest(),
    "scope": "Public bundled natural image with explicitly synthetic haze; functional QA only, not RESIDE research evidence",
    "health": client.get("/api/health").json(),
    "cases": [],
}
t = time.perf_counter()
single = client.post(
    "/api/jobs",
    files=[("files", (fixture.name, fixture.read_bytes(), "image/png"))],
    data={"model_ids": ["dcp_guided"]},
)
result = wait(single.json()["id"])
latency = time.perf_counter() - t
item = result["items"][0]
data = client.get(item["output_url"]).content
cli = root / "qa_only_cli_dcp.png"
cli_run = subprocess.run(
    [
        sys.executable,
        "scripts/infer.py",
        "--model",
        "dcp_guided",
        "--input",
        str(fixture),
        "--output",
        str(cli),
        "--device",
        "cpu",
    ],
    check=True,
    capture_output=True,
    text=True,
)
cli_metadata = json.loads(cli_run.stdout)
evidence["cases"].append(
    {
        "case": "single_real_DCP_shared_inference",
        "status": result["status"],
        "job_id": result["id"],
        "dimensions": [item["width"], item["height"]],
        "request_to_result_seconds": latency,
        "metadata": item["metadata"],
        "output_sha256": hashlib.sha256(data).hexdigest(),
        "actual_cli_command": "python scripts/infer.py --model dcp_guided --input <QA fixture> --output <QA output> --device cpu",
        "actual_cli_metadata": cli_metadata,
        "actual_cli_byte_equal": data == cli.read_bytes(),
    }
)
batch = client.post(
    "/api/jobs",
    files=[
        ("files", (fixture.name, fixture.read_bytes(), "image/png")),
        ("files", ("corrupt.png", b"invalid", "image/png")),
    ],
    data={"model_ids": ["dcp_guided"]},
)
partial = wait(batch.json()["id"])
archive = client.get("/api/jobs/" + partial["id"] + "/download")
with zipfile.ZipFile(io.BytesIO(archive.content)) as z:
    names = z.namelist()
evidence["cases"].append(
    {
        "case": "batch_partial_failure_ZIP",
        "job_id": partial["id"],
        "succeeded": partial["succeeded"],
        "failed": partial["failed"],
        "partial_failure": partial["partial_failure"],
        "ZIP_names": names,
    }
)
retry = client.post("/api/jobs/" + partial["id"] + "/retry")
retried = wait(retry.json()["id"])
evidence["cases"].append(
    {
        "case": "retry_failed_item",
        "job_id": retried["id"],
        "retry_of": retried["retry_of"],
        "attempt": retried["attempt"],
        "status": retried["status"],
    }
)
unavailable = client.post(
    "/api/jobs",
    files=[("files", (fixture.name, fixture.read_bytes(), "image/png"))],
    data={"model_ids": ["full"]},
)
evidence["cases"].append(
    {
        "case": "untrained_full_rejected",
        "http_status": unavailable.status_code,
        "error": unavailable.json(),
    }
)
limits = client.post(
    "/api/jobs",
    files=[("files", ("too-large.png", b"0" * (12582912 + 1), "image/png"))],
    data={"model_ids": ["dcp_guided"]},
)
evidence["cases"].append(
    {"case": "file_limit", "http_status": limits.status_code, "error": limits.json()}
)
evidence["history_count"] = len(client.get("/api/jobs").json())
evidence["api_spec_routes"] = list(client.get("/openapi.json").json()["paths"])
evidence["generated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
Path("reports/web_acceptance.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2))
print(json.dumps(evidence, ensure_ascii=False, indent=2))
