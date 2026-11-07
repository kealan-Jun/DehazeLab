"""Record measured environment without reading credentials or changing live services."""

import json
import platform
import shutil
import subprocess
import sys
from datetime import datetime
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from zoneinfo import ZoneInfo

from dehaze.common.storage import LOCAL_ROOT, verify_nas


def main() -> None:
    import torch

    packages: dict[str, str | None] = {}
    for name in [
        "torch",
        "numpy",
        "Pillow",
        "opencv-python-headless",
        "scikit-image",
        "fastapi",
        "uvicorn",
    ]:
        try:
            packages[name] = version(name)
        except PackageNotFoundError:
            packages[name] = None
    disks = {str(p): shutil.disk_usage(p)._asdict() for p in [Path("/"), LOCAL_ROOT]}
    nas = verify_nas()
    gpu = subprocess.run(["nvidia-smi"], capture_output=True, text=True, check=True).stdout
    node = subprocess.run(
        ["node", "--version"], capture_output=True, text=True, check=True
    ).stdout.strip()
    record = {
        "timestamp": datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(),
        "python": sys.version,
        "interpreter": sys.executable,
        "os": platform.platform(),
        "node": node,
        "packages": packages,
        "torch_cuda_runtime": torch.version.cuda,
        "cuda_available": torch.cuda.is_available(),
        "device": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,
        "nas_verified": str(nas),
        "disks": disks,
        "cache_limit_gib": 40,
        "reserve_system_gib": 50,
        "reserve_data_gib": 80,
        "nvidia_smi": gpu,
    }
    output = Path("reports")
    output.mkdir(exist_ok=True)
    (output / "environment.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    text = "# 实测环境\n\n" + "\n".join(
        f"- {k}: {v}" for k, v in record.items() if k not in {"disks", "nvidia_smi"}
    )
    text += "\n\n## 磁盘余量\n\n" + "\n".join(
        f"- {p}：可用 {d['free'] / 1024**3:.2f} GiB" for p, d in disks.items()
    )
    text += (
        "\n\n## GPU 快照\n\n```text\n"
        + gpu
        + "```\n\n机器已有其他项目GPU服务；本项目不停止这些服务。NVIDIA驱动支持版本与PyTorch运行时版本分别记录。环境检查通过不等于正式训练完成。\n"
    )
    (output / "environment.md").write_text(text, encoding="utf-8")
    print(record["device"], packages)


if __name__ == "__main__":
    main()
