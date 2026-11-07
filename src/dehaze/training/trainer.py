"""MSE/Adam training with validation-only selection and exact epoch-boundary resume."""

import json
import math
import time
import uuid
from collections.abc import Callable
from contextlib import nullcontext
from pathlib import Path
from typing import Any

import numpy as np
import torch
from torch import nn
from torch.utils.data import DataLoader, Subset

from dehaze.data import PairedDehazeDataset
from dehaze.data.dataset import load_manifest
from dehaze.inference.pipeline import OUTPUT_PROCESSING, PREPROCESSING
from dehaze.inference.registry import ModelRegistry, sha256_file
from dehaze.inference.resources import DEFAULT_GPU_LOCK, gpu_lease
from dehaze.metrics import image_metrics
from dehaze.models import create_model

from .runtime import (
    atomic_json,
    code_provenance,
    json_hash,
    restore_rng,
    rng_state,
    save_checkpoint,
    seed_everything,
    seed_worker,
    utc_now,
)


def verify_training_protocol(config: dict[str, Any]) -> None:
    train = config["training"]
    for key in ("epochs", "batch_size", "patch_size", "accumulation_steps", "validation_every"):
        if int(train.get(key, 1)) < 1:
            raise ValueError(f"training.{key} must be positive")
    if float(train["lr"]) <= 0:
        raise ValueError("training.lr must be positive")
    if config["protocol"].get("validation_selection") != "mean_per_image_psnr":
        raise ValueError("Selection must use validation mean per-image PSNR")
    rows = load_manifest(config["data"]["manifest"])
    relevant = [r for r in rows if r["split"] in ("train", "val")]
    if not relevant or {r["split"] for r in relevant} != {"train", "val"}:
        raise ValueError("Nonempty train and val splits are required")
    if any("sots" in str(r["source_subset"]).lower() for r in relevant):
        raise ValueError("SOTS cannot participate in training or checkpoint selection")
    if config["protocol"].get("formal"):
        if train.get("limit_samples") or train.get("max_batches"):
            raise ValueError("Formal runs cannot use smoke-only sample/batch limits")
        if any(str(r["source_subset"]).lower() != "its" for r in relevant):
            raise ValueError("Formal runs require audited real ITS data")
        report_path = Path(config["data"].get("validation_report", "reports/data_validation.json"))
        report = json.loads(report_path.read_text(encoding="utf-8"))
        if not report.get("verified_real") or not report.get("formal_allowed"):
            raise ValueError("Data audit has not authorized formal real-data training")
        if report.get("provenance_status") not in ("official_verified", "vetted_mirror_verified"):
            raise ValueError("Formal dataset provenance is unverified")
        if report.get("manifest_sha256") != sha256_file(config["data"]["manifest"]):
            raise ValueError("Manifest changed since audited data report")
        if config["data"].get("manifest_sha256") != report["manifest_sha256"]:
            raise ValueError("Formal configuration must pin the audited manifest SHA")
        if not config["protocol"].get("budget_approved"):
            raise ValueError("Common formal training budget must be approved after real-data smoke")
        budget_path = config["protocol"].get("budget_record")
        if not budget_path:
            raise ValueError("Formal runs require a frozen common training budget record")
        budget = json.loads(Path(budget_path).read_text(encoding="utf-8"))
        if config["protocol"].get("budget_record_sha256") != sha256_file(budget_path):
            raise ValueError("Frozen training budget record SHA differs from configuration")
        if budget.get("status") != "training_budget_frozen" or budget.get("freeze_id") != config[
            "protocol"
        ].get("freeze_id"):
            raise ValueError("Formal training budget is not frozen or has a different identity")
        if budget.get("manifest_sha256") != report["manifest_sha256"]:
            raise ValueError("Frozen training budget refers to a different manifest")
        if budget.get("data_validation_report_sha256") != sha256_file(report_path):
            raise ValueError("Data audit report changed after training budget freeze")
        if config["model"]["name"] not in budget.get("architectures", []) or train[
            "seed"
        ] not in budget.get("seeds", []):
            raise ValueError("Architecture or seed was not declared before formal training")
        for key, value in budget["common_training"].items():
            if train.get(key) != value:
                raise ValueError(f"Formal training.{key} differs from frozen common budget")


def gradient_audit(model: nn.Module) -> dict[str, float]:
    norms: dict[str, float] = {}
    for name, parameter in model.named_parameters():
        if parameter.grad is None:
            raise RuntimeError(f"Enabled parameter is detached from loss: {name}")
        if not torch.isfinite(parameter.grad).all():
            raise RuntimeError(f"Nonfinite gradient: {name}")
        group = name.split(".")[0]
        norms[group] = norms.get(group, 0.0) + float(parameter.grad.detach().float().square().sum())
    norms = {key: math.sqrt(value) for key, value in norms.items()}
    if any(value <= 0 for value in norms.values()):
        raise RuntimeError(f"An enabled model component has no gradient: {norms}")
    return norms


def validate(
    model: nn.Module, loader: DataLoader, device: torch.device, compute_ssim: bool = True
) -> dict[str, Any]:
    model.eval()
    values: list[dict[str, float]] = []
    with torch.inference_mode():
        for batch in loader:
            restored = model(batch["hazy"].to(device)).float().cpu().numpy()
            references = batch["clear"].numpy()
            for output, reference in zip(restored, references, strict=True):
                values.append(
                    image_metrics(
                        output.transpose(1, 2, 0),
                        reference.transpose(1, 2, 0),
                        compute_ssim=compute_ssim,
                    )
                )
    if not values:
        raise RuntimeError("Validation produced zero samples")
    return {
        "psnr": float(np.mean([r["psnr"] for r in values])),
        "ssim": float(np.mean([r["ssim"] for r in values])) if compute_ssim else None,
        "metric_scope": "PSNR+SSIM" if compute_ssim else "PSNR only; SSIM explicitly not measured",
        "count": len(values),
    }


def _train_model(
    config: dict[str, Any],
    resume: str | Path | None = None,
    on_run_created: Callable[[Path], None] | None = None,
) -> Path:
    t = config["training"]
    device = torch.device(t.get("device", "cpu"))
    if device.type == "cuda" and not torch.cuda.is_available():
        raise RuntimeError("CUDA requested but unavailable")
    seed = int(t["seed"])
    seed_everything(seed)
    generator = torch.Generator().manual_seed(seed)
    manifest_sha = sha256_file(config["data"]["manifest"])
    config_sha = json_hash(config)
    formal = bool(config["protocol"].get("formal"))
    training_kind = "formal_real" if formal else "smoke_only"
    payload = None
    if resume:
        payload = torch.load(resume, map_location="cpu", weights_only=True)
        if (
            payload.get("config_sha256") != config_sha
            or payload.get("manifest_sha256") != manifest_sha
        ):
            raise ValueError("Resume configuration or manifest differs from checkpoint")
        if payload.get("architecture") != config["model"]["name"] or not payload.get(
            "epoch_boundary"
        ):
            raise ValueError("Resume needs matching architecture and an epoch-boundary checkpoint")
        run_id = payload["run_id"]
        run_dir = Path(resume).resolve().parent
    else:
        run_id = f"{config['model']['name']}-s{seed}-{time.strftime('%Y%m%dT%H%M%S', time.gmtime())}-{uuid.uuid4().hex[:8]}"
        run_dir = Path(config["paths"]["run_root"]) / run_id
        run_dir.mkdir(parents=True, exist_ok=False)
        atomic_json(run_dir / "config.json", config)
        atomic_json(
            run_dir / "provenance.json",
            {
                "run_id": run_id,
                "training_kind": training_kind,
                "seed": seed,
                "manifest_sha256": manifest_sha,
                "config_sha256": config_sha,
                "resume_accuracy": "epoch_boundary_only",
                "code": code_provenance(),
                "torch": torch.__version__,
                "numpy": np.__version__,
                "cuda": torch.version.cuda,
            },
        )
    if on_run_created is not None:
        on_run_created(run_dir)
    model = create_model(config["model"]["name"]).to(device)
    optimizer = torch.optim.Adam(model.parameters(), lr=float(t["lr"]))
    epochs = int(t["epochs"])
    schedule = t.get("lr_schedule", "constant")
    if schedule not in ("constant", "cosine"):
        raise ValueError("Supported lr_schedule values are constant/cosine")
    scheduler = (
        torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=epochs)
        if schedule == "cosine"
        else torch.optim.lr_scheduler.LambdaLR(optimizer, lambda _: 1.0)
    )
    amp = bool(t.get("amp", False)) and device.type == "cuda"
    scaler = torch.amp.GradScaler("cuda", enabled=amp)
    train_data: Any = PairedDehazeDataset(
        config["data"]["manifest"], "train", int(t["patch_size"]), augment=True
    )
    val_data: Any = PairedDehazeDataset(
        config["data"]["manifest"], "val", patch_size=None, augment=False
    )
    if t.get("limit_samples"):
        train_data = Subset(train_data, range(min(int(t["limit_samples"]), len(train_data))))
        val_data = Subset(val_data, range(min(int(t["limit_samples"]), len(val_data))))
    workers = int(t.get("num_workers", 0))
    train_loader = DataLoader(
        train_data,
        batch_size=int(t["batch_size"]),
        shuffle=True,
        num_workers=workers,
        pin_memory=device.type == "cuda",
        generator=generator,
        worker_init_fn=seed_worker,
        persistent_workers=False,
        drop_last=bool(t.get("drop_last", formal)),
    )
    val_loader = DataLoader(
        val_data,
        batch_size=1,
        shuffle=False,
        num_workers=workers,
        pin_memory=device.type == "cuda",
        generator=generator,
        worker_init_fn=seed_worker,
        persistent_workers=False,
    )
    if not len(train_loader):
        raise ValueError("Training dataset is smaller than a formal batch")
    start_epoch = 0
    updates = 0
    skipped_amp_updates = 0
    best_psnr = -math.inf
    elapsed_before = 0.0
    history_records: list[dict[str, Any]] = []
    if payload:
        model.load_state_dict(payload["model"], strict=True)
        optimizer.load_state_dict(payload["optimizer"])
        scheduler.load_state_dict(payload["scheduler"])
        scaler.load_state_dict(payload["scaler"])
        start_epoch, updates, best_psnr = (
            payload["epoch"],
            payload["completed_updates"],
            payload["best_validation_psnr"],
        )
        elapsed_before = payload["training_seconds"]
        skipped_amp_updates = payload.get("skipped_amp_updates", 0)
        history_records = payload.get("history", [])
        # The checkpoint is authoritative; completed-epoch logs survive a crash
        # between atomic checkpoint publication and history publication.
        history_path = run_dir / "history.jsonl"
        history_path.write_text(
            "".join(json.dumps(record, allow_nan=False) + "\n" for record in history_records),
            encoding="utf-8",
        )
        restore_rng(payload["rng"], generator)

    def checkpoint_payload(epoch: int, training_seconds: float) -> dict[str, Any]:
        return {
            "schema_version": 1,
            "run_id": run_id,
            "architecture": config["model"]["name"],
            "training_kind": training_kind,
            "config_sha256": config_sha,
            "manifest_sha256": manifest_sha,
            "model": model.state_dict(),
            "optimizer": optimizer.state_dict(),
            "scheduler": scheduler.state_dict(),
            "scaler": scaler.state_dict(),
            "epoch": epoch,
            "epoch_boundary": True,
            "completed_updates": updates,
            "best_validation_psnr": best_psnr,
            "rng": rng_state(generator, include_cuda=device.type == "cuda"),
            "skipped_amp_updates": skipped_amp_updates,
            "training_seconds": training_seconds,
            "history": history_records,
        }

    if payload is None:
        # Epoch zero is a valid restore point if a process dies in its first epoch.
        save_checkpoint(run_dir / "last.pt", checkpoint_payload(0, 0.0))
    status = {
        "run_id": run_id,
        "status": "running",
        "training_kind": training_kind,
        "started_at": utc_now(),
        "epoch": start_epoch,
        "planned_epochs": epochs,
        "completed_updates": updates,
    }
    atomic_json(run_dir / "status.json", status)
    started = time.perf_counter()
    try:
        for epoch in range(start_epoch, epochs):
            epoch_started = time.perf_counter()
            model.train()
            optimizer.zero_grad(set_to_none=True)
            total_loss, total_samples = 0.0, 0
            accumulation = int(t.get("accumulation_steps", 1))
            batch_count = min(len(train_loader), int(t.get("max_batches", len(train_loader))))
            first_audit = None
            for index, batch in enumerate(train_loader):
                if index >= batch_count:
                    break
                hazy, clear = batch["hazy"].to(device), batch["clear"].to(device)
                group_start = (index // accumulation) * accumulation
                group_count = min(accumulation, batch_count - group_start)
                with torch.autocast(device_type=device.type, enabled=amp):
                    output = model(hazy)
                    loss = nn.functional.mse_loss(output, clear)
                if not torch.isfinite(loss):
                    raise RuntimeError(f"Nonfinite training loss at epoch{epoch + 1} batch{index}")
                scaler.scale(loss / group_count).backward()
                total_loss += float(loss.detach()) * hazy.shape[0]
                total_samples += hazy.shape[0]
                if (index + 1) % accumulation == 0 or index + 1 == batch_count:
                    scaler.unscale_(optimizer)
                    if epoch == start_epoch and first_audit is None:
                        first_audit = gradient_audit(model)
                        atomic_json(run_dir / f"gradient_audit_epoch{epoch + 1}.json", first_audit)
                    scale_before = scaler.get_scale()
                    scaler.step(optimizer)
                    scaler.update()
                    optimizer.zero_grad(set_to_none=True)
                    if amp and scaler.get_scale() < scale_before:
                        skipped_amp_updates += 1
                    else:
                        updates += 1
            if device.type == "cuda":
                torch.cuda.synchronize(device)
            train_epoch_seconds = time.perf_counter() - epoch_started
            validation_started = time.perf_counter()
            validation = None
            if (
                epoch == 0
                or (epoch + 1) % int(t.get("validation_every", 1)) == 0
                or epoch + 1 == epochs
            ):
                validation = validate(
                    model, val_loader, device, compute_ssim=bool(t.get("validation_ssim", True))
                )
                if not math.isfinite(float(validation["psnr"])):
                    raise RuntimeError("Validation PSNR nonfinite: inspect data/reference identity")
            validation_seconds = time.perf_counter() - validation_started
            previous_best = best_psnr
            if validation:
                best_psnr = max(best_psnr, float(validation["psnr"]))
            scheduler.step()
            training_seconds = elapsed_before + time.perf_counter() - started
            record = {
                "epoch": epoch + 1,
                "completed_updates": updates,
                "skipped_amp_updates": skipped_amp_updates,
                "train_mse": total_loss / total_samples,
                "train_samples": total_samples,
                "train_epoch_seconds": train_epoch_seconds,
                "validation_seconds": validation_seconds,
                "effective_batch_size": int(t["batch_size"]) * accumulation,
                "learning_rate_next": optimizer.param_groups[0]["lr"],
                "validation": validation,
                "training_seconds": training_seconds,
                "training_kind": training_kind,
            }
            history_records.append(record)
            state = checkpoint_payload(epoch + 1, training_seconds)
            if validation and float(validation["psnr"]) > previous_best:
                save_checkpoint(run_dir / "best.pt", state)
            save_checkpoint(run_dir / "last.pt", state)
            temporary_history = run_dir / "history.jsonl.tmp"
            with temporary_history.open("w", encoding="utf-8") as handle:
                handle.write(
                    "".join(json.dumps(row, allow_nan=False) + "\n" for row in history_records)
                )
                handle.flush()
            temporary_history.replace(run_dir / "history.jsonl")
            status.update(
                epoch=epoch + 1, completed_updates=updates, training_seconds=training_seconds
            )
            atomic_json(run_dir / "status.json", status)
            print(json.dumps({"run_id": run_id, **record}, ensure_ascii=False), flush=True)
        status.update(status="succeeded", finished_at=utc_now())
        atomic_json(run_dir / "status.json", status)
        if formal:
            best = run_dir / "best.pt"
            ModelRegistry(config["paths"]["registry"]).register(
                {
                    "model_id": config["model"]["name"],
                    "name": config["model"]["name"],
                    "architecture": config["model"]["name"],
                    "run_id": run_id,
                    "checkpoint": str(best.resolve()),
                    "checkpoint_sha256": sha256_file(best),
                    "config_sha256": config_sha,
                    "manifest_sha256": manifest_sha,
                    "training_kind": training_kind,
                    "seed": seed,
                    "status": "succeeded",
                    "selection": "best validation mean per-image PSNR",
                    "preprocessing": PREPROCESSING,
                    "output_processing": OUTPUT_PROCESSING,
                }
            )
        return run_dir
    except BaseException as exc:
        status.update(
            status="interrupted" if isinstance(exc, KeyboardInterrupt) else "failed",
            finished_at=utc_now(),
            error_type=type(exc).__name__,
            error=str(exc),
            recovery="Resume last.pt at completed epoch boundary; partial epoch is replayed",
        )
        atomic_json(run_dir / "status.json", status)
        raise


def train_model(
    config: dict[str, Any],
    resume: str | Path | None = None,
    on_run_created: Callable[[Path], None] | None = None,
) -> Path:
    verify_training_protocol(config)
    device = torch.device(config["training"].get("device", "cpu"))
    lease = (
        gpu_lease(config["paths"].get("gpu_lock", DEFAULT_GPU_LOCK), timeout=5)
        if device.type == "cuda"
        else nullcontext()
    )
    with lease:
        return _train_model(config, resume, on_run_created)
