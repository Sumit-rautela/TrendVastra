from __future__ import annotations

import argparse
import hashlib
import json
import os
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import torch
from torch import nn
from torch.utils.data import DataLoader

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.models.mobilenet import build_multitask_model
from app.services.datasets import ManifestDataset
from scripts.train_classifier import (
    attribute_pos_weight_from_counts,
    category_class_weights_from_counts,
    create_grad_scaler,
    ensure_finite_gradients,
    gradients_are_finite,
    masked_attribute_loss,
    mixed_precision_enabled,
    multitask_loss,
    set_reproducible_seed,
    set_training_mode,
    training_transform,
    validate_training_batch,
)


DEFAULT_BATCH_SIZES = (4, 8, 16)
INPUT_FILES = (
    "data/processed/deepfashion/train.json",
    "data/processed/deepfashion/val.json",
    "data/processed/deepfashion/test.json",
    "data/processed/deepfashion/category_labels.json",
    "data/processed/deepfashion/attribute_labels.json",
    "data/raw/deepfashion/Anno_coarse/list_category_cloth.txt",
    "data/raw/deepfashion/Anno_coarse/list_category_img.txt",
    "data/raw/deepfashion/Anno_coarse/list_attr_cloth.txt",
    "data/raw/deepfashion/Anno_coarse/list_attr_img.txt",
    "data/raw/deepfashion/Eval/list_eval_partition.txt",
)


def _nvidia_smi_path() -> str | None:
    try:
        result = subprocess.run(
            ["nvidia-smi", "-L"],
            check=True,
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return "nvidia-smi" if result.stdout.strip() else None


def query_gpu_status() -> dict[str, Any] | None:
    executable = _nvidia_smi_path()
    if executable is None:
        return None
    try:
        result = subprocess.run(
            [
                executable,
                "--query-gpu=name,memory.total,memory.used,utilization.gpu,temperature.gpu",
                "--format=csv,noheader,nounits",
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=10,
        )
        values = [value.strip() for value in result.stdout.splitlines()[0].split(",")]
        return {
            "name": values[0],
            "memory_total_mib": int(values[1]),
            "memory_used_mib": int(values[2]),
            "utilization_percent": int(values[3]),
            "temperature_c": int(values[4]),
        }
    except (OSError, IndexError, ValueError, subprocess.SubprocessError):
        return None


def sha256_file(path: Path) -> dict[str, Any]:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return {"size_bytes": path.stat().st_size, "sha256": digest.hexdigest()}


def hash_input_files(project_root: Path) -> dict[str, dict[str, Any]]:
    results = {}
    for relative_path in INPUT_FILES:
        path = project_root / relative_path
        if not path.is_file():
            raise FileNotFoundError(f"Benchmark input is unavailable: {path}")
        results[relative_path] = sha256_file(path)
    return results


def load_training_weights(
    analysis_path: Path,
    supported_labels: list[str],
    attribute_labels: list[str],
    category_cap: float,
    attribute_cap: float,
) -> tuple[torch.Tensor, torch.Tensor]:
    analysis = json.loads(analysis_path.read_text(encoding="utf-8"))
    if analysis["label_mapping"]["category_label_mapping_matches_official"] is not True:
        raise ValueError("Dataset analysis does not verify the official category mapping")
    category_rows = analysis["category_distribution"]
    attribute_rows = analysis["attribute_distribution"]
    categories = {row["category"]: row for row in category_rows}
    if [row["category"] for row in category_rows] != analysis["label_mapping"].get(
        "category_labels", [row["category"] for row in category_rows]
    ):
        raise ValueError("Category analysis rows are not in canonical category order")
    category_counts = torch.tensor(
        [categories[label]["train_count"] for label in supported_labels],
        dtype=torch.float64,
    )
    attributes = {row["attribute"]: row for row in attribute_rows}
    if set(attributes) != set(attribute_labels):
        raise ValueError("Attribute distribution does not match attribute_labels.json")
    positive_counts = torch.tensor(
        [attributes[label]["train_positive"] for label in attribute_labels],
        dtype=torch.float64,
    )
    negative_counts = torch.tensor(
        [attributes[label]["train_negative"] for label in attribute_labels],
        dtype=torch.float64,
    )
    return (
        category_class_weights_from_counts(category_counts, category_cap),
        attribute_pos_weight_from_counts(
            positive_counts,
            negative_counts,
            attribute_cap,
        ),
    )


class GpuSampler:
    def __init__(self, interval_seconds: float = 0.5) -> None:
        self.interval_seconds = interval_seconds
        self.samples: list[dict[str, int]] = []
        self.stop_event = threading.Event()
        self.thread = threading.Thread(target=self._sample, daemon=True)

    def _sample(self) -> None:
        executable = _nvidia_smi_path()
        if executable is None:
            return
        while not self.stop_event.is_set():
            try:
                result = subprocess.run(
                    [
                        executable,
                        "--query-gpu=utilization.gpu,memory.used",
                        "--format=csv,noheader,nounits",
                    ],
                    check=True,
                    capture_output=True,
                    text=True,
                    timeout=5,
                )
                values = [
                    int(value.strip())
                    for value in result.stdout.splitlines()[0].split(",")
                ]
                self.samples.append(
                    {"utilization_percent": values[0], "memory_used_mib": values[1]}
                )
            except (OSError, IndexError, ValueError, subprocess.SubprocessError):
                pass
            self.stop_event.wait(self.interval_seconds)

    def start(self) -> None:
        self.thread.start()

    def stop(self) -> dict[str, Any]:
        self.stop_event.set()
        self.thread.join(timeout=10)
        if not self.samples:
            return {
                "available": False,
                "sample_count": 0,
                "average_utilization_percent": None,
                "max_utilization_percent": None,
                "max_memory_used_mib": None,
            }
        utilizations = [sample["utilization_percent"] for sample in self.samples]
        return {
            "available": True,
            "sample_count": len(self.samples),
            "average_utilization_percent": statistics.mean(utilizations),
            "max_utilization_percent": max(utilizations),
            "max_memory_used_mib": max(
                sample["memory_used_mib"] for sample in self.samples
            ),
        }


def benchmark_one_batch_size(
    config_path: Path,
    batch_size: int,
    result_path: Path,
    iterations: int,
    warmup_iterations: int,
    sample_count: int,
) -> dict[str, Any]:
    config = json.loads(config_path.read_text(encoding="utf-8"))
    seed = int(config.get("seed", 42))
    set_reproducible_seed(seed)
    if not torch.cuda.is_available():
        raise RuntimeError("CUDA is not available; GPU benchmark cannot run")
    device = torch.device("cuda")

    splits_dir = Path(config["splits_dir"])
    category_labels = json.loads(
        (splits_dir / "category_labels.json").read_text(encoding="utf-8")
    )
    attribute_labels = json.loads(
        (splits_dir / "attribute_labels.json").read_text(encoding="utf-8")
    )
    scope_path = Path(
        config.get(
            "category_scope_path",
            splits_dir / "analysis" / "category_training_scope.json",
        )
    )
    scope = json.loads(scope_path.read_text(encoding="utf-8"))
    if [item["name"] for item in scope["categories"]] != category_labels:
        raise ValueError("Category scope does not match canonical category labels")
    supported_labels = [item["name"] for item in scope["supported_categories"]]
    manifest_to_model = {
        int(key): int(value)
        for key, value in scope["manifest_category_id_to_model_index"].items()
    }
    if sorted(manifest_to_model.values()) != list(range(len(supported_labels))):
        raise ValueError("Category model indices are not contiguous")
    image_size = int(config.get("image_size", 224))
    dataset = ManifestDataset(
        str(splits_dir / "train.json"),
        len(supported_labels),
        len(attribute_labels),
        training_transform(image_size),
        use_bbox=bool(config.get("use_bbox_cropping", False)),
        category_index_mapping=manifest_to_model,
        max_records=sample_count,
    )
    if len(dataset) < batch_size * (iterations + warmup_iterations):
        raise ValueError(
            "Representative subset is too small for the requested benchmark iterations"
        )
    loader = DataLoader(
        dataset,
        batch_size=batch_size,
        shuffle=True,
        num_workers=int(config.get("num_workers", 0)),
        pin_memory=True,
        worker_init_fn=None,
        generator=torch.Generator().manual_seed(seed),
        drop_last=True,
    )
    validate_weights = load_training_weights(
        splits_dir / "analysis" / "dataset_analysis.json",
        supported_labels,
        attribute_labels,
        float(config.get("category_class_weight_cap", 5.0)),
        float(config.get("attribute_pos_weight_cap", 20.0)),
    )
    category_weights, attribute_pos_weight = (
        weights.to(device) for weights in validate_weights
    )
    model = build_multitask_model(
        config.get("architecture", "mobilenet_v3_large"),
        len(supported_labels),
        len(attribute_labels),
        pretrained=bool(config.get("pretrained", True)),
    ).to(device)
    fine_tune_blocks = int(config.get("fine_tune_last_backbone_blocks", 0))
    if fine_tune_blocks:
        from scripts.train_classifier import backbone_blocks

        for block in backbone_blocks(model.backbone)[-fine_tune_blocks:]:
            for parameter in block.parameters():
                parameter.requires_grad = True
    parameters = [parameter for parameter in model.parameters() if parameter.requires_grad]
    optimizer = torch.optim.AdamW(
        parameters,
        lr=float(config.get("learning_rate", 1e-3)),
        weight_decay=float(config.get("weight_decay", 1e-4)),
    )
    category_loss_function = nn.CrossEntropyLoss(weight=category_weights)
    attribute_loss_function = nn.BCEWithLogitsLoss(
        reduction="none",
        pos_weight=attribute_pos_weight,
    )
    mixed_precision = mixed_precision_enabled(
        bool(config.get("mixed_precision", True)),
        device,
    )
    scaler = create_grad_scaler(mixed_precision)
    category_loss_weight = float(config.get("category_loss_weight", 1.0))
    attribute_loss_weight = float(config.get("attribute_loss_weight", 1.0))
    max_gradient_norm = float(config.get("gradient_clip_norm", 1.0))

    torch.cuda.synchronize(device)
    torch.cuda.reset_peak_memory_stats(device)
    sampler = GpuSampler()
    sampler.start()
    times: list[float] = []
    category_losses: list[float] = []
    attribute_losses: list[float] = []
    combined_losses: list[float] = []
    completed_warmups = 0
    completed_iterations = 0
    failure: dict[str, str] | None = None
    try:
        set_training_mode(model, fine_tune_blocks)
        batches = iter(loader)
        total_steps = warmup_iterations + iterations
        for step in range(total_steps):
            torch.cuda.synchronize(device)
            started = time.perf_counter()
            batch = next(batches)
            images, categories, (attribute_targets, validity_mask) = batch
            images = images.to(device, non_blocking=True)
            categories = categories.to(device, non_blocking=True)
            validate_training_batch(
                images,
                categories,
                attribute_targets,
                validity_mask,
                len(supported_labels),
                category_weights,
                attribute_pos_weight,
            )
            optimizer.zero_grad(set_to_none=True)
            with torch.amp.autocast(device_type="cuda", enabled=mixed_precision):
                category_logits, attribute_logits = model(images)
            combined_loss, category_loss, attribute_loss = multitask_loss(
                category_loss_function,
                attribute_loss_function,
                category_logits,
                categories,
                attribute_logits,
                attribute_targets,
                validity_mask,
                category_loss_weight,
                attribute_loss_weight,
            )
            if not all(
                torch.isfinite(value).all()
                for value in (category_loss, attribute_loss, combined_loss)
            ):
                raise FloatingPointError("Benchmark encountered a non-finite loss")
            scaler.scale(combined_loss).backward()
            scaler.unscale_(optimizer)
            ensure_finite_gradients(model)
            torch.nn.utils.clip_grad_norm_(
                parameters,
                max_gradient_norm,
                error_if_nonfinite=True,
            )
            ensure_finite_gradients(model)
            scaler.step(optimizer)
            scaler.update()
            torch.cuda.synchronize(device)
            elapsed = time.perf_counter() - started
            if step < warmup_iterations:
                completed_warmups += 1
                continue
            times.append(elapsed)
            category_losses.append(float(category_loss.detach().float().item()))
            attribute_losses.append(float(attribute_loss.detach().float().item()))
            combined_losses.append(float(combined_loss.detach().float().item()))
            completed_iterations += 1
    except torch.cuda.OutOfMemoryError as exc:
        failure = {"type": "cuda_out_of_memory", "message": str(exc).splitlines()[0]}
    except (FloatingPointError, RuntimeError, ValueError) as exc:
        is_oom = "out of memory" in str(exc).lower()
        failure = {
            "type": "cuda_out_of_memory" if is_oom else type(exc).__name__,
            "message": str(exc).splitlines()[0],
        }
    finally:
        try:
            torch.cuda.synchronize(device)
        except torch.cuda.OutOfMemoryError:
            pass
        gpu_monitor = sampler.stop()
        peak_allocated = torch.cuda.max_memory_allocated(device)
        peak_reserved = torch.cuda.max_memory_reserved(device)
        del loader, dataset, model, optimizer
        torch.cuda.empty_cache()

    result = {
        "batch_size": batch_size,
        "status": "failed" if failure else "completed",
        "device": torch.cuda.get_device_name(device),
        "mixed_precision": mixed_precision,
        "image_size": image_size,
        "architecture": config.get("architecture", "mobilenet_v3_large"),
        "representative_subset_records": sample_count,
        "warmup_iterations_requested": warmup_iterations,
        "warmup_iterations_completed": completed_warmups,
        "measured_iterations_requested": iterations,
        "measured_iterations_completed": completed_iterations,
        "measured_images_completed": completed_iterations * batch_size,
        "average_batch_time_seconds": statistics.mean(times) if times else None,
        "median_batch_time_seconds": statistics.median(times) if times else None,
        "images_per_second": (
            batch_size / statistics.mean(times) if times else None
        ),
        "peak_allocated_mib": peak_allocated / (1024**2),
        "peak_reserved_mib": peak_reserved / (1024**2),
        "category_loss_mean": statistics.mean(category_losses) if category_losses else None,
        "attribute_loss_mean": statistics.mean(attribute_losses) if attribute_losses else None,
        "combined_loss_mean": statistics.mean(combined_losses) if combined_losses else None,
        "gpu_monitor": gpu_monitor,
        "oom_or_non_finite_error": failure,
    }
    result_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def recommend_batch_size(
    results: list[dict[str, Any]],
    total_vram_mib: float | None,
    minimum_headroom_percent: float = 20.0,
    baseline_memory_mib: float = 0.0,
) -> tuple[int | None, str]:
    successful = [
        result
        for result in results
        if result["status"] == "completed"
        and result["measured_iterations_completed"]
        >= result["measured_iterations_requested"]
        and result["oom_or_non_finite_error"] is None
    ]
    if total_vram_mib is None:
        return None, "GPU memory capacity was unavailable; do not infer a safe batch size."
    safe = [
        result
        for result in successful
        if result.get(
            "estimated_peak_device_memory_mib",
            max(
                result["peak_reserved_mib"] + baseline_memory_mib,
                result["gpu_monitor"].get("max_memory_used_mib") or 0,
            ),
        )
        <= total_vram_mib * (1 - minimum_headroom_percent / 100)
    ]
    if not safe:
        return None, (
            "No tested batch size completed with the required "
            f"{minimum_headroom_percent:.0f}% VRAM headroom."
        )
    best_throughput = max(result["images_per_second"] for result in safe)
    near_best = [
        result
        for result in safe
        if result["images_per_second"] >= best_throughput * 0.9
    ]
    selected = max(near_best, key=lambda result: result["batch_size"])
    return selected["batch_size"], (
        f"Batch {selected['batch_size']} is the largest configuration within 10% of "
        f"the best throughput that completed with at least "
        f"{minimum_headroom_percent:.0f}% measured VRAM headroom."
    )


def render_report(report: dict[str, Any]) -> str:
    rows = [
        "| Batch | Status | Measured steps | Avg batch (s) | Images/s | "
        "Peak allocated (MiB) | Peak reserved (MiB) | VRAM headroom | Category loss | "
        "Attribute loss | Combined loss | GPU util avg/max | Errors |",
        "|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for result in report["results"]:
        gpu = result["gpu_monitor"]
        total_vram_mib = (
            report["gpu_baseline"].get("memory_total_mib")
            if report["gpu_baseline"]
            else None
        )
        estimated_peak = result.get("estimated_peak_device_memory_mib")
        headroom = (
            f"{100 * (1 - estimated_peak / total_vram_mib):.1f}%"
            if total_vram_mib and estimated_peak is not None
            else "unknown"
        )
        utilization = (
            f"{gpu['average_utilization_percent']:.1f}%/"
            f"{gpu['max_utilization_percent']}%"
            if gpu["available"]
            else "unavailable"
        )
        error = result["oom_or_non_finite_error"]
        rows.append(
            "| {batch_size} | {status} | {measured_iterations_completed}/"
            "{measured_iterations_requested} | {avg} | {throughput} | "
            "{allocated} | {reserved} | {headroom} | {category} | {attribute} | {combined} | "
            "{utilization} | {error} |".format(
                **result,
                avg=(
                    f"{result['average_batch_time_seconds']:.4f}"
                    if result["average_batch_time_seconds"] is not None
                    else "—"
                ),
                throughput=(
                    f"{result['images_per_second']:.2f}"
                    if result["images_per_second"] is not None
                    else "—"
                ),
                allocated=f"{result['peak_allocated_mib']:.1f}",
                reserved=f"{result['peak_reserved_mib']:.1f}",
                headroom=headroom,
                category=(
                    f"{result['category_loss_mean']:.5f}"
                    if result["category_loss_mean"] is not None
                    else "—"
                ),
                attribute=(
                    f"{result['attribute_loss_mean']:.5f}"
                    if result["attribute_loss_mean"] is not None
                    else "—"
                ),
                combined=(
                    f"{result['combined_loss_mean']:.5f}"
                    if result["combined_loss_mean"] is not None
                    else "—"
                ),
                utilization=utilization,
                error=(
                    f"{error['type']}: {error['message']}"
                    if error
                    else "none"
                ),
            )
        )
    recommendation = report["recommendation"]
    return "\n".join(
        [
            "# TrendVastra GPU Training Benchmark",
            "",
            f"- Generated: {report['generated_at']}",
            f"- GPU: {report['gpu_baseline']['name'] if report['gpu_baseline'] else 'unavailable'}",
            f"- Baseline utilization/memory: "
            f"{report['gpu_baseline']['utilization_percent'] if report['gpu_baseline'] else 'unknown'}% / "
            f"{report['gpu_baseline']['memory_used_mib'] if report['gpu_baseline'] else 'unknown'} MiB",
            f"- Architecture/input: {report['benchmark_config']['architecture']} / "
            f"{report['benchmark_config']['image_size']} × {report['benchmark_config']['image_size']}",
            f"- AMP: {report['benchmark_config']['mixed_precision']}; FP32 prediction heads; "
            f"AdamW lr={report['benchmark_config'].get('learning_rate', 'unknown')}; "
            f"weight decay={report['benchmark_config'].get('weight_decay', 'unknown')}; "
            f"fine-tuned backbone blocks="
            f"{report['benchmark_config'].get('fine_tune_last_backbone_blocks', 'unknown')}; "
            "actual training preprocessing and losses.",
            f"- Subset/steps: {report['benchmark_config']['subset_records']} training records; "
            f"{report['benchmark_config']['warmup_iterations']} warm-ups + "
            f"{report['benchmark_config']['measured_iterations']} measured updates per batch size.",
            f"- Dataset/source weights: training-only counts from "
            f"`{report['benchmark_config']['analysis_path']}`; no test/validation-derived weights.",
            "",
            "## Results",
            "",
            *rows,
            "",
            "GPU utilization and memory-use columns are sampled with `nvidia-smi`; peak "
            "allocated/reserved values are measured by PyTorch CUDA allocator. Timings "
            "include batch retrieval, forward, loss, backward, unscale, gradient checks, "
            "clipping, optimizer update, and CUDA synchronization. Warm-up steps are excluded.",
            "",
            "The tested configuration keeps the backbone frozen, matching "
            "`fine_tune_last_backbone_blocks=0` in the supplied training config. "
            "Fine-tuning backbone blocks will increase activation and gradient memory; "
            "these measurements do not certify that setting.",
            "",
            "Low sampled GPU utilization alongside improving throughput indicates this "
            "configuration is not GPU-saturated in this short run; data loading and "
            "preprocessing are included in wall time. Treat throughput as a representative "
            "measurement, not a guaranteed full-epoch rate.",
            "",
            "## Recommendation",
            "",
            (
                f"Recommended batch size: **{recommendation['batch_size']}**."
                if recommendation["batch_size"] is not None
                else "**No safe recommendation from this run.**"
            ),
            recommendation["reason"],
            "",
            f"Minimum required VRAM headroom: "
            f"{recommendation['minimum_headroom_percent']:.0f}%.",
            (
                "Benchmark was not run because baseline GPU load exceeded the configured "
                "safety threshold."
                if report["benchmark_config"]["skipped_for_gpu_load"]
                else ""
            ),
            "",
            "## Integrity and safety",
            "",
            f"- Full training was not started; measured work used only "
            f"{report['benchmark_config']['subset_records']} training records.",
            "- No production checkpoint was created.",
            f"- Existing production checkpoint files unchanged: "
            f"{report['production_checkpoint_files_unchanged']}.",
            f"- Manifests and original annotations unchanged: "
            f"{report['input_files_unchanged']}.",
            f"- Input file hashes (before run): `{json.dumps(report['input_hashes_before'], sort_keys=True)}`",
            "",
        ]
    )


def _run_child(
    config_path: Path,
    batch_size: int,
    iterations: int,
    warmups: int,
    subset_records: int,
) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="trendvastra-benchmark-") as temp_dir:
        result_path = Path(temp_dir) / "result.json"
        command = [
            sys.executable,
            str(Path(__file__).resolve()),
            "--child",
            "--config",
            str(config_path),
            "--batch-size",
            str(batch_size),
            "--iterations",
            str(iterations),
            "--warmup-iterations",
            str(warmups),
            "--subset-records",
            str(subset_records),
            "--result-file",
            str(result_path),
        ]
        subprocess.run(command, check=False)
        if not result_path.is_file():
            return {
                "batch_size": batch_size,
                "status": "failed",
                "warmup_iterations_requested": warmups,
                "measured_iterations_requested": iterations,
                "measured_iterations_completed": 0,
                "peak_allocated_mib": 0.0,
                "peak_reserved_mib": 0.0,
                "images_per_second": None,
                "average_batch_time_seconds": None,
                "category_loss_mean": None,
                "attribute_loss_mean": None,
                "combined_loss_mean": None,
                "gpu_monitor": {
                    "available": False,
                    "sample_count": 0,
                    "average_utilization_percent": None,
                    "max_utilization_percent": None,
                    "max_memory_used_mib": None,
                },
                "oom_or_non_finite_error": {
                    "type": "child_process_failed",
                    "message": "Benchmark worker exited without writing result JSON",
                },
            }
        return json.loads(result_path.read_text(encoding="utf-8"))


def run_benchmark(
    config_path: Path,
    output_dir: Path,
    batch_sizes: tuple[int, ...] = DEFAULT_BATCH_SIZES,
    iterations: int = 30,
    warmup_iterations: int = 5,
    max_start_utilization_percent: int = 20,
    minimum_headroom_percent: float = 20.0,
) -> dict[str, Any]:
    if iterations < 30:
        raise ValueError("At least 30 measured iterations are required")
    if warmup_iterations < 1:
        raise ValueError("At least one warm-up iteration is required")
    if not batch_sizes or any(size <= 0 for size in batch_sizes):
        raise ValueError("Batch sizes must be positive integers")
    config_path = config_path.resolve()
    config = json.loads(config_path.read_text(encoding="utf-8"))
    project_root = Path(__file__).resolve().parents[1]
    input_hashes_before = hash_input_files(project_root)
    checkpoint_dir = Path(config["checkpoint_dir"])
    checkpoint_snapshot_before = (
        {
            str(path.resolve()): sha256_file(path)
            for path in checkpoint_dir.rglob("*")
            if path.is_file()
        }
        if checkpoint_dir.exists()
        else {}
    )
    baseline = query_gpu_status()
    skipped_for_gpu_load = bool(
        baseline
        and baseline["utilization_percent"] > max_start_utilization_percent
    )
    subset_records = max(batch_sizes) * (iterations + warmup_iterations)
    analysis_path = Path(config["splits_dir"]) / "analysis" / "dataset_analysis.json"
    if not analysis_path.is_file():
        raise FileNotFoundError(f"Training distribution analysis is unavailable: {analysis_path}")
    output_dir.mkdir(parents=True, exist_ok=True)

    results: list[dict[str, Any]] = []
    worker_commands = []
    if not skipped_for_gpu_load:
        for batch_size in batch_sizes:
            worker_commands.append(
                {
                    "batch_size": batch_size,
                    "command": [
                        sys.executable,
                        str(Path(__file__).resolve()),
                        "--child",
                        "--config",
                        str(config_path),
                        "--batch-size",
                        str(batch_size),
                        "--iterations",
                        str(iterations),
                        "--warmup-iterations",
                        str(warmup_iterations),
                        "--subset-records",
                        str(subset_records),
                    ],
                }
            )
            results.append(
                _run_child(
                    config_path,
                    batch_size,
                    iterations,
                    warmup_iterations,
                    subset_records,
                )
            )
            if torch.cuda.is_available():
                torch.cuda.empty_cache()

    input_hashes_after = hash_input_files(project_root)
    checkpoint_snapshot_after = (
        {
            str(path.resolve()): sha256_file(path)
            for path in checkpoint_dir.rglob("*")
            if path.is_file()
        }
        if checkpoint_dir.exists()
        else {}
    )
    total_vram_mib = baseline["memory_total_mib"] if baseline else None
    for result in results:
        monitor_peak = result["gpu_monitor"].get("max_memory_used_mib")
        observed_device_memory = max(
            result["peak_reserved_mib"] + (baseline["memory_used_mib"] if baseline else 0),
            monitor_peak or 0,
        )
        result["estimated_peak_device_memory_mib"] = observed_device_memory
        result["vram_headroom_percent"] = (
            100 * (1 - observed_device_memory / total_vram_mib)
            if total_vram_mib
            else None
        )
    recommended, reason = recommend_batch_size(
        results,
        total_vram_mib,
        minimum_headroom_percent,
        baseline["memory_used_mib"] if baseline else 0.0,
    )
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "gpu_baseline": baseline,
        "benchmark_config": {
            "architecture": config.get("architecture", "mobilenet_v3_large"),
            "image_size": int(config.get("image_size", 224)),
            "mixed_precision": bool(config.get("mixed_precision", True)),
            "learning_rate": float(config.get("learning_rate", 1e-3)),
            "weight_decay": float(config.get("weight_decay", 1e-4)),
            "fine_tune_last_backbone_blocks": int(
                config.get("fine_tune_last_backbone_blocks", 0)
            ),
            "optimizer": "AdamW",
            "category_loss_weight": float(config.get("category_loss_weight", 1.0)),
            "attribute_loss_weight": float(config.get("attribute_loss_weight", 1.0)),
            "batch_sizes": list(batch_sizes),
            "warmup_iterations": warmup_iterations,
            "measured_iterations": iterations,
            "subset_records": subset_records,
            "max_start_utilization_percent": max_start_utilization_percent,
            "skipped_for_gpu_load": skipped_for_gpu_load,
            "analysis_path": str(analysis_path),
            "worker_commands": worker_commands,
        },
        "input_hashes_before": input_hashes_before,
        "input_hashes_after": input_hashes_after,
        "input_files_unchanged": input_hashes_before == input_hashes_after,
        "production_checkpoint_files_before": checkpoint_snapshot_before,
        "production_checkpoint_files_after": checkpoint_snapshot_after,
        "production_checkpoint_files_unchanged": (
            checkpoint_snapshot_before == checkpoint_snapshot_after
        ),
        "results": results,
        "recommendation": {
            "batch_size": recommended,
            "reason": (
                "Baseline GPU utilization exceeded the configured threshold; "
                "benchmark skipped to avoid misleading measurements."
                if skipped_for_gpu_load
                else reason
            ),
            "minimum_headroom_percent": minimum_headroom_percent,
        },
        "production_checkpoints_created": False,
        "full_training_started": False,
    }
    (output_dir / "gpu_benchmark.json").write_text(
        json.dumps(report, indent=2),
        encoding="utf-8",
    )
    (output_dir / "gpu_benchmark_report.md").write_text(
        render_report(report),
        encoding="utf-8",
    )
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark classification training batches on CUDA")
    parser.add_argument("--config", default="./configs/training_example.json")
    parser.add_argument("--output-dir", default="./data/processed/deepfashion/benchmark")
    parser.add_argument("--batches", nargs="+", type=int, default=list(DEFAULT_BATCH_SIZES))
    parser.add_argument("--iterations", type=int, default=30)
    parser.add_argument("--warmup-iterations", type=int, default=5)
    parser.add_argument("--max-start-utilization-percent", type=int, default=20)
    parser.add_argument("--minimum-headroom-percent", type=float, default=20.0)
    parser.add_argument("--child", action="store_true")
    parser.add_argument("--batch-size", type=int)
    parser.add_argument("--subset-records", type=int)
    parser.add_argument("--result-file")
    args = parser.parse_args()
    config_path = Path(args.config).resolve()
    if args.child:
        if args.batch_size is None or args.subset_records is None or not args.result_file:
            parser.error("Child mode requires batch size, subset records, and result file")
        try:
            result = benchmark_one_batch_size(
                config_path,
                args.batch_size,
                Path(args.result_file),
                args.iterations,
                args.warmup_iterations,
                args.subset_records,
            )
        except Exception as exc:
            result = {
                "batch_size": args.batch_size,
                "status": "failed",
                "warmup_iterations_requested": args.warmup_iterations,
                "warmup_iterations_completed": 0,
                "measured_iterations_requested": args.iterations,
                "measured_iterations_completed": 0,
                "measured_images_completed": 0,
                "average_batch_time_seconds": None,
                "images_per_second": None,
                "peak_allocated_mib": (
                    torch.cuda.max_memory_allocated() / (1024**2)
                    if torch.cuda.is_available()
                    else 0.0
                ),
                "peak_reserved_mib": (
                    torch.cuda.max_memory_reserved() / (1024**2)
                    if torch.cuda.is_available()
                    else 0.0
                ),
                "category_loss_mean": None,
                "attribute_loss_mean": None,
                "combined_loss_mean": None,
                "gpu_monitor": {
                    "available": False,
                    "sample_count": 0,
                    "average_utilization_percent": None,
                    "max_utilization_percent": None,
                    "max_memory_used_mib": None,
                },
                "oom_or_non_finite_error": {
                    "type": (
                        "cuda_out_of_memory"
                        if isinstance(exc, torch.cuda.OutOfMemoryError)
                        or "out of memory" in str(exc).lower()
                        else type(exc).__name__
                    ),
                    "message": str(exc).splitlines()[0],
                },
            }
            Path(args.result_file).write_text(
                json.dumps(result, indent=2),
                encoding="utf-8",
            )
        print(json.dumps(result, indent=2))
        return

    report = run_benchmark(
        config_path,
        Path(args.output_dir),
        tuple(args.batches),
        args.iterations,
        args.warmup_iterations,
        args.max_start_utilization_percent,
        args.minimum_headroom_percent,
    )
    print(
        json.dumps(
            {
                "recommended_batch_size": report["recommendation"]["batch_size"],
                "input_files_unchanged": report["input_files_unchanged"],
                "results": report["results"],
                "output_dir": str(Path(args.output_dir).resolve()),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
