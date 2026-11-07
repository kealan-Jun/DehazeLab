"""Export mount checks fail closed; fixtures never access the real NAS."""

import importlib.util
import json
from pathlib import Path

import pytest


@pytest.fixture
def guard(tmp_path, monkeypatch):
    path = Path(__file__).parents[1] / "tools/archive_final_results.py"
    spec = importlib.util.spec_from_file_location("delivery_export_guard", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "HOST_ROOT", tmp_path)
    (tmp_path / ".storage-volume.json").write_text(
        json.dumps({"share": module.NAS_SHARE, "host": "x1"})
    )
    return module


def mounts(guard, monkeypatch, records):
    monkeypatch.setattr(
        guard.subprocess, "check_output", lambda *a, **k: json.dumps({"filesystems": records})
    )


def cifs(guard):
    return {"source": guard.NAS_SHARE, "fstype": "cifs", "target": "/mnt/realityloop-backup-data"}


@pytest.mark.parametrize("autofs", [False, True])
def test_authorized_cifs_with_optional_exact_trigger(guard, monkeypatch, autofs):
    records = [cifs(guard)]
    if autofs:
        records.insert(
            0, {"source": "systemd-1", "fstype": "autofs", "target": "/mnt/realityloop-backup-data"}
        )
    mounts(guard, monkeypatch, records)
    assert guard.verify_export_nas(guard.HOST_ROOT / "DehazeLab") == guard.HOST_ROOT / "DehazeLab"


@pytest.mark.parametrize("kind", ["unmounted", "wrong_share", "wrong_layer", "wrong_target"])
def test_untrusted_mount_rejected(guard, monkeypatch, kind):
    record = cifs(guard)
    if kind == "unmounted":
        record.update(source="/dev/test", fstype="ext4")
    elif kind == "wrong_share":
        record["source"] = "//other/share"
    elif kind == "wrong_target":
        record["target"] = "/mnt/other"
    records = [record]
    if kind == "wrong_layer":
        records.insert(
            0, {"source": "unknown", "fstype": "autofs", "target": "/mnt/realityloop-backup-data"}
        )
    mounts(guard, monkeypatch, records)
    with pytest.raises(RuntimeError, match="authorized CIFS"):
        guard.verify_export_nas()


def test_host_sentinel_and_owned_path_required(guard, monkeypatch):
    mounts(guard, monkeypatch, [cifs(guard)])
    with pytest.raises(RuntimeError, match="escaped"):
        guard.verify_export_nas(guard.HOST_ROOT.parent)
    (guard.HOST_ROOT / ".storage-volume.json").write_text(
        json.dumps({"share": guard.NAS_SHARE, "host": "other"})
    )
    with pytest.raises(RuntimeError, match="sentinel"):
        guard.verify_export_nas()
