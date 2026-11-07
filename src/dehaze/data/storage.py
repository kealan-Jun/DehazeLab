"""Fail-closed NAS and bounded local cache checks."""

from pathlib import Path

from dehaze.common.storage import guard_cache
from dehaze.common.storage import verify_nas as shared_verify_nas

NAS_ROOT = Path("/mnt/realityloop-backup-data/LocalSSDOffload/x1/DehazeLab")
HOST_ROOT = NAS_ROOT.parent
LOCAL_ROOT = Path("/srv/sentinel-data/LocalWorkspaces/DehazeLab")
CACHE_ROOT = LOCAL_ROOT / "cache"
GIB = 1024**3
CACHE_LIMIT = 40 * GIB


def verify_nas(path: Path = NAS_ROOT) -> None:
    path = path.absolute()
    if not path.is_relative_to(HOST_ROOT):
        raise ValueError("Bulk data destination must be beneath project NAS root")
    shared_verify_nas(path)
    if not path.resolve().is_relative_to(NAS_ROOT.resolve()):
        raise ValueError("Bulk data path escapes this project's NAS ownership boundary")


def check_local_space(additional_bytes: int = 0) -> None:
    guard_cache(additional_bytes)
