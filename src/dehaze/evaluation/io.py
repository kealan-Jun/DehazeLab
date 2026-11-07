"""Fail closed for evaluation files routed onto the project NAS, including symlinks."""

from pathlib import Path

from dehaze.common.storage import HOST_ROOT, NAS_MOUNT, verify_nas


def guard_artifact_path(path: str | Path) -> Path:
    absolute = Path(path).absolute()
    if absolute.is_relative_to(NAS_MOUNT):
        verify_nas(absolute)
    resolved = absolute.resolve()
    if resolved.is_relative_to(NAS_MOUNT):
        verify_nas(resolved)
        if not resolved.is_relative_to(HOST_ROOT / "DehazeLab"):
            raise ValueError("Evaluation artifacts must use the owned DehazeLab NAS root")
    elif resolved.is_relative_to(Path("/mnt")):
        raise ValueError("Unrecognized mounted output location; no local fallback is allowed")
    return resolved
