import json

import pytest
import torch

from scripts.benchmark_training import (
    load_training_weights,
    recommend_batch_size,
    render_report,
)


def benchmark_result(batch_size: int, throughput: float, reserved_mib: float) -> dict:
    return {
        "batch_size": batch_size,
        "status": "completed",
        "measured_iterations_completed": 30,
        "measured_iterations_requested": 30,
        "peak_reserved_mib": reserved_mib,
        "images_per_second": throughput,
        "average_batch_time_seconds": batch_size / throughput,
        "peak_allocated_mib": reserved_mib - 50,
        "category_loss_mean": 1.0,
        "attribute_loss_mean": 0.5,
        "combined_loss_mean": 1.5,
        "gpu_monitor": {
            "available": True,
            "sample_count": 3,
            "average_utilization_percent": 80.0,
            "max_utilization_percent": 99,
            "max_memory_used_mib": 1000,
        },
        "oom_or_non_finite_error": None,
    }


def test_batch_size_recommendation_requires_success_and_memory_headroom() -> None:
    results = [
        benchmark_result(4, throughput=100, reserved_mib=1000),
        benchmark_result(8, throughput=170, reserved_mib=2000),
        benchmark_result(16, throughput=190, reserved_mib=5000),
    ]

    recommended, reason = recommend_batch_size(
        results,
        total_vram_mib=6000,
        minimum_headroom_percent=20,
    )

    assert recommended == 8
    assert "within 10%" in reason


def test_batch_size_recommendation_excludes_failed_and_incomplete_runs() -> None:
    failed = benchmark_result(16, throughput=300, reserved_mib=1000)
    failed["status"] = "failed"
    incomplete = benchmark_result(8, throughput=200, reserved_mib=1000)
    incomplete["measured_iterations_completed"] = 20

    recommended, _ = recommend_batch_size(
        [failed, incomplete, benchmark_result(4, throughput=100, reserved_mib=1000)],
        total_vram_mib=6000,
    )

    assert recommended == 4


def test_batch_size_recommendation_uses_sampled_device_memory() -> None:
    result = benchmark_result(16, throughput=250, reserved_mib=1000)
    result["gpu_monitor"]["max_memory_used_mib"] = 5000

    recommended, _ = recommend_batch_size(
        [result, benchmark_result(8, throughput=200, reserved_mib=1000)],
        total_vram_mib=6000,
        minimum_headroom_percent=20,
    )

    assert recommended == 8


def test_load_training_weights_uses_train_counts_and_preserves_caps(tmp_path) -> None:
    analysis_path = tmp_path / "analysis.json"
    analysis_path.write_text(
        json.dumps(
            {
                "label_mapping": {
                    "category_label_mapping_matches_official": True,
                },
                "category_distribution": [
                    {"category": "Top", "train_count": 4},
                    {"category": "Cape", "train_count": 0},
                    {"category": "Dress", "train_count": 1},
                ],
                "attribute_distribution": [
                    {
                        "attribute": "sleeveless",
                        "train_positive": 1,
                        "train_negative": 99,
                    },
                    {
                        "attribute": "striped",
                        "train_positive": 0,
                        "train_negative": 10,
                    },
                ],
            }
        ),
        encoding="utf-8",
    )

    category_weights, attribute_weights = load_training_weights(
        analysis_path,
        ["Top", "Dress"],
        ["sleeveless", "striped"],
        category_cap=5,
        attribute_cap=20,
    )

    assert torch.isfinite(category_weights).all()
    assert category_weights.shape == (2,)
    assert attribute_weights.tolist() == [20.0, 1.0]


def test_report_includes_failures_and_recommendation() -> None:
    report = {
        "generated_at": "2026-01-01T00:00:00Z",
        "gpu_baseline": {
            "name": "Test GPU",
            "utilization_percent": 0,
            "memory_used_mib": 100,
            "memory_total_mib": 6000,
        },
        "benchmark_config": {
            "architecture": "mobilenet_v3_large",
            "image_size": 224,
            "mixed_precision": True,
            "learning_rate": 0.001,
            "weight_decay": 0.0001,
            "fine_tune_last_backbone_blocks": 0,
            "subset_records": 560,
            "warmup_iterations": 5,
            "measured_iterations": 30,
            "analysis_path": "analysis.json",
            "skipped_for_gpu_load": False,
        },
        "results": [
            {
                **benchmark_result(4, throughput=100, reserved_mib=1000),
                "estimated_peak_device_memory_mib": 1000,
                "oom_or_non_finite_error": {
                    "type": "cuda_out_of_memory",
                    "message": "out of memory",
                },
                "status": "failed",
                "measured_iterations_completed": 0,
                "images_per_second": None,
                "average_batch_time_seconds": None,
                "category_loss_mean": None,
                "attribute_loss_mean": None,
                "combined_loss_mean": None,
            }
        ],
        "recommendation": {
            "batch_size": None,
            "reason": "No safe batch size",
            "minimum_headroom_percent": 20,
        },
        "input_files_unchanged": True,
        "input_hashes_before": {},
        "production_checkpoint_files_unchanged": True,
        "benchmark_started": False,
    }

    rendered = render_report(report)

    assert "cuda_out_of_memory: out of memory" in rendered
    assert "No safe recommendation from this run." in rendered
