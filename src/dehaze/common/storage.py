"""Fail-closed NAS identity checks and explicit SSD space bounds."""

import json
import shutil
import subprocess
from pathlib import Path

NAS_SHARE = "//RealityLoop.local/backup_data"
NAS_MOUNT = Path("/mnt/realityloop-backup-data")
HOST_ROOT = NAS_MOUNT / "LocalSSDOffload/x1"
LOCAL_ROOT = Path("/srv/sentinel-data/LocalWorkspaces/DehazeLab")
CACHE_LIMIT = 40 * 1024**3


def verify_nas(path: Path | None = None) -> Path:
    """Require actual CIFS source and volume identity before any project NAS I/O."""
    result = subprocess.run(
        ["findmnt", "-J", "-T", str(NAS_MOUNT), "-o", "SOURCE,FSTYPE,TARGET"],
        check=True,
        capture_output=True,
        text=True,
    )
    mount = json.loads(result.stdout)["filesystems"][0]
    if mount["source"] != NAS_SHARE or mount["fstype"] != "cifs":
        raise RuntimeError("NAS is absent or has the wrong CIFS identity; refusing local fallback")
    identity = json.loads((HOST_ROOT / ".storage-volume.json").read_text(encoding="utf-8"))
    if identity.get("share") != NAS_SHARE or identity.get("host") != "x1":
        raise RuntimeError("NAS sentinel does not match host/share")
    if path is not None and not path.resolve().is_relative_to(HOST_ROOT.resolve()):
        raise ValueError("NAS project path must be inside the verified host root")
    return HOST_ROOT / "DehazeLab"


def guard_local_space(additional_bytes: int = 0) -> None:
    """Do not consume user-reserved system/data space."""
    for path, reserve in [(Path("/"), 50 * 1024**3), (LOCAL_ROOT, 80 * 1024**3)]:
        if shutil.disk_usage(path).free - additional_bytes < reserve:
            raise RuntimeError(f"Insufficient free space after reserved budget on {path}")


def cache_size() -> int:
    return sum(p.stat().st_size for p in (LOCAL_ROOT / "cache").rglob("*") if p.is_file())


def guard_cache(additional_bytes: int = 0) -> None:
    guard_local_space(additional_bytes)
    if cache_size() + additional_bytes > CACHE_LIMIT:
        raise RuntimeError("40 GiB working-cache budget exhausted; stop before bulk copy")
