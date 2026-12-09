from __future__ import annotations

import argparse
import json
import os
import pickle
import random
import tempfile
import warnings
from pathlib import Path

import numpy as np
import torch
from torch import nn
from torch.utils.data import DataLoader, WeightedRandomSampler
from torchvision import transforms
from tqdm import tqdm

from app.models.mobilenet import build_multitask_model
from app.services.datasets import ManifestDataset


ATTRIBUTE_POS_WEIGHT_CAP = 20.0


def set_reproducible_seed(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)
    torch.backends.cudnn.deterministic = True
    torch.backends.cudnn.benchmark = False


def seed_data_loader_worker(worker_id: int) -> None:
    del worker_id
    worker_seed = torch.initial_seed() % (2**32)
    random.seed(worker_seed)
    np.random.seed(worker_seed)


def compute_attribute_pos_weight(
    training_dataset: ManifestDataset,
    attribute_count: int,
    cap: float = ATTRIBUTE_POS_WEIGHT_CAP,
) -> torch.Tensor:
    positives = torch.zeros(attribute_count, dtype=torch.float64)
    negatives = torch.zeros(attribute_count, dtype=torch.float64)
    for record in training_dataset.records:
        values = torch.as_tensor(record["attributes"], dtype=torch.int8)
        if values.numel() != attribute_count:
            raise ValueError("Training record has an incorrect attribute vector length")
        positives += values.eq(1)
        negatives += values.eq(-1)
    return attribute_pos_weight_from_counts(positives, negatives, cap)


def attribute_pos_weight_from_counts(
    positives: torch.Tensor,
    negatives: torch.Tensor,
    cap: float = ATTRIBUTE_POS_WEIGHT_CAP,
) -> torch.Tensor:
    if cap < 1:
        raise ValueError("Positive-weight cap must be at least 1")
    if positives.shape != negatives.shape:
        raise ValueError("Positive and negative attribute counts must have equal shapes")
    weights = torch.ones_like(positives, dtype=torch.float32)
    has_positives = positives > 0
    weights[has_positives] = (
        negatives[has_positives] / positives[has_positives]
    ).to(torch.float32)
    return weights.clamp_(min=1.0 / cap, max=cap)


def mapped_training_category_indices(
    training_dataset: ManifestDataset,
    category_count: int,
) -> torch.Tensor:
    mapping = getattr(training_dataset, "category_index_mapping", None)
    indices = []
    for record in training_dataset.records:
        category_id = int(record["category"])
        if mapping is not None:
            if category_id not in mapping:
                raise ValueError(
                    f"Manifest category ID {category_id} is unsupported by the training scope"
                )
            category_id = mapping[category_id]
        if not 0 <= category_id < category_count:
            raise ValueError(f"Training category ID is out of range: {category_id}")
        indices.append(category_id)
    return torch.tensor(indices, dtype=torch.long)


def compute_category_sampling_weights(
    training_dataset: ManifestDataset,
    category_count: int,
) -> torch.Tensor:
    category_indices = mapped_training_category_indices(
        training_dataset,
        category_count,
    )
    if category_indices.numel() == 0:
        raise ValueError("Cannot balance an empty training dataset.")
    counts = torch.bincount(category_indices, minlength=category_count)
    return counts[category_indices].to(torch.float64).reciprocal()


def compute_category_class_weights(
    training_dataset: ManifestDataset,
    category_count: int,
    cap: float = 5.0,
    weight_mode: str = "inverse_sqrt",
    effective_number_beta: float = 0.9999,
) -> torch.Tensor:
    category_indices = mapped_training_category_indices(
        training_dataset,
        category_count,
    )
    counts = torch.bincount(category_indices, minlength=category_count).to(
        torch.float64
    )
    return category_class_weights_from_counts(
        counts,
        cap=cap,
        weight_mode=weight_mode,
        effective_number_beta=effective_number_beta,
    )


def category_class_weights_from_counts(
    counts: torch.Tensor,
    cap: float = 5.0,
    weight_mode: str = "inverse_sqrt",
    effective_number_beta: float = 0.9999,
) -> torch.Tensor:
    if cap < 1:
        raise ValueError("Category class-weight cap must be at least 1")
    if counts.ndim != 1 or not torch.isfinite(counts).all() or (counts < 0).any():
        raise ValueError("Category counts must be a non-negative one-dimensional tensor")
    if weight_mode not in ("inverse_sqrt", "effective_number", "none"):
        raise ValueError(
            "category_class_weight_mode must be 'inverse_sqrt', "
            "'effective_number', or 'none'."
        )
    if (
        isinstance(effective_number_beta, bool)
        or not isinstance(effective_number_beta, (int, float))
        or not np.isfinite(effective_number_beta)
        or not 0 <= effective_number_beta < 1
    ):
        raise ValueError("category_class_weight_beta must be in [0, 1).")
    weights = torch.ones_like(counts, dtype=torch.float32)
    present = counts > 0
    if present.any() and weight_mode == "inverse_sqrt":
        weights[present] = counts[present].rsqrt().to(torch.float32)
        weights[present] /= weights[present].mean()
    elif present.any() and weight_mode == "effective_number":
        beta = float(effective_number_beta)
        weights[present] = (
            (1.0 - beta) / (1.0 - torch.pow(beta, counts[present]))
        ).to(torch.float32)
        weights[present] /= weights[present].mean()
    return weights.clamp_(min=1.0 / cap, max=cap)


class AsymmetricMultilabelLoss(nn.Module):
    def __init__(
        self,
        pos_weight: torch.Tensor,
        gamma_positive: float = 0.0,
        gamma_negative: float = 2.0,
        negative_clip: float = 0.05,
    ) -> None:
        super().__init__()
        self.register_buffer("pos_weight", pos_weight.detach().float().clone())
        self.gamma_positive = float(gamma_positive)
        self.gamma_negative = float(gamma_negative)
        self.negative_clip = float(negative_clip)

    def forward(self, logits: torch.Tensor, targets: torch.Tensor) -> torch.Tensor:
        logits = logits.float()
        targets = targets.to(device=logits.device, dtype=logits.dtype)
        probabilities = torch.sigmoid(logits)
        negative_probabilities = (
            1.0 - probabilities + self.negative_clip
        ).clamp(max=1.0)
        log_probabilities = (
            targets * torch.log(probabilities.clamp_min(1e-8))
            + (1.0 - targets)
            * torch.log(negative_probabilities.clamp_min(1e-8))
        )
        log_probabilities = log_probabilities * (
            targets * self.pos_weight + (1.0 - targets)
        )
        probability_of_target = (
            targets * probabilities
            + (1.0 - targets) * negative_probabilities
        )
        gamma = (
            targets * self.gamma_positive
            + (1.0 - targets) * self.gamma_negative
        )
        return -log_probabilities * (1.0 - probability_of_target).clamp_min(0).pow(
            gamma
        )


def ensure_finite_gradients(model: torch.nn.Module) -> None:
    for name, parameter in model.named_parameters():
        if parameter.grad is not None and not torch.isfinite(parameter.grad).all():
            raise FloatingPointError(f"Non-finite gradient detected for {name}")


def gradients_are_finite(model: torch.nn.Module) -> bool:
    return all(
        torch.isfinite(parameter.grad).all().item()
        for parameter in model.parameters()
        if parameter.grad is not None
    )


def module_gradient_norm(module: torch.nn.Module) -> float:
    squared_norms = [
        parameter.grad.detach().float().square().sum()
        for parameter in module.parameters()
        if parameter.grad is not None
    ]
    if not squared_norms:
        return 0.0
    return float(torch.stack(squared_norms).sum().sqrt().item())


def validate_training_batch(
    images: torch.Tensor,
    categories: torch.Tensor,
    attribute_targets: torch.Tensor,
    validity_mask: torch.Tensor,
    category_count: int,
    category_weights: torch.Tensor | None,
    attribute_pos_weight: torch.Tensor | None,
) -> None:
    if not torch.isfinite(images).all():
        raise ValueError("Image batch contains NaN or infinite values")
    if categories.dtype != torch.long or categories.ndim != 1:
        raise ValueError("Category targets must be a one-dimensional int64 tensor")
    if categories.numel() and (
        categories.min().item() < 0 or categories.max().item() >= category_count
    ):
        raise ValueError("Category target is outside the configured model output range")
    if attribute_targets.shape != validity_mask.shape:
        raise ValueError("Attribute targets and validity mask shapes do not match")
    if not torch.isfinite(attribute_targets).all():
        raise ValueError("Attribute targets contain NaN or infinite values")
    valid_values = (
        attribute_targets.eq(1)
        | attribute_targets.eq(-1)
        | attribute_targets.eq(0)
    )
    if not valid_values.all():
        raise ValueError("Attribute targets must contain only -1, 0, or 1")
    if not torch.isfinite(validity_mask).all() or not torch.equal(
        validity_mask,
        attribute_targets.ne(0).to(validity_mask.dtype),
    ):
        raise ValueError("Attribute validity mask does not match known targets")
    for name, weights in (
        ("category sample weights", category_weights),
        ("attribute positive weights", attribute_pos_weight),
    ):
        if weights is not None and (
            not torch.isfinite(weights).all() or (weights <= 0).any()
        ):
            raise ValueError(f"{name} must be finite and positive")


def mixed_precision_enabled(requested: bool, device: torch.device) -> bool:
    return requested and device.type == "cuda"


def create_grad_scaler(enabled: bool) -> torch.amp.GradScaler:
    if hasattr(torch.amp, "GradScaler"):
        return torch.amp.GradScaler("cuda", enabled=enabled)
    return torch.cuda.amp.GradScaler(enabled=enabled)


def resolve_device(device_name: str) -> torch.device:
    if device_name == "auto":
        if torch.cuda.is_available():
            return torch.device("cuda")
        warnings.warn(
            "CUDA is unavailable; using CPU.",
            RuntimeWarning,
            stacklevel=2,
        )
        return torch.device("cpu")
    if device_name == "cuda" and not torch.cuda.is_available():
        warnings.warn(
            "CUDA was requested but is unavailable; falling back to CPU.",
            RuntimeWarning,
            stacklevel=2,
        )
        return torch.device("cpu")
    if device_name not in ("cpu", "cuda"):
        raise ValueError("device must be 'auto', 'cpu', or 'cuda'")
    return torch.device(device_name)


def validate_training_inputs(
    category_labels: list[str],
    attribute_labels: list[str],
    batch_size: int,
    epochs: int,
) -> None:
    if not category_labels:
        raise ValueError("Category label list is empty; prepare the dataset label mappings first.")
    if not attribute_labels:
        raise ValueError("Attribute label list is empty; prepare the dataset label mappings first.")
    if batch_size <= 0:
        raise ValueError("batch_size must be a positive integer.")
    if epochs <= 0:
        raise ValueError("epochs must be a positive integer.")


def validate_training_config(config: dict) -> None:
    if not isinstance(config.get("splits_dir"), str) or not config["splits_dir"]:
        raise ValueError("splits_dir must be a non-empty path string.")
    if "experiment_id" in config and (
        not isinstance(config["experiment_id"], str) or not config["experiment_id"]
    ):
        raise ValueError("experiment_id must be a non-empty string.")
    if "checkpoint_dir" in config and (
        not isinstance(config["checkpoint_dir"], str) or not config["checkpoint_dir"]
    ):
        raise ValueError("checkpoint_dir must be a non-empty path string.")
    if "category_scope_path" in config and (
        not isinstance(config["category_scope_path"], str)
        or not config["category_scope_path"]
    ):
        raise ValueError("category_scope_path must be a non-empty path string.")
    if "architecture" in config and (
        not isinstance(config["architecture"], str) or not config["architecture"]
    ):
        raise ValueError("architecture must be a non-empty string.")
    integer_defaults = {
        "batch_size": 16,
        "epochs": 10,
        "image_size": 224,
        "early_stopping_patience": 5,
    }
    positive_integers = tuple(integer_defaults)
    for name in positive_integers:
        value = config.get(name, integer_defaults[name])
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise ValueError(f"{name} must be a positive integer.")
    for name in ("scheduler_patience",):
        value = config.get(name, 2)
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError(f"{name} must be a non-negative integer.")
    for name in ("num_workers", "fine_tune_last_backbone_blocks", "seed"):
        defaults = {
            "num_workers": 0,
            "fine_tune_last_backbone_blocks": 0,
            "seed": 42,
        }
        value = config.get(name, defaults[name])
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError(f"{name} must be a non-negative integer.")

    positive_numbers = ("learning_rate", "gradient_clip_norm")
    numeric_defaults = {"learning_rate": 1e-3, "gradient_clip_norm": 1.0}
    for name in positive_numbers:
        value = config.get(name, numeric_defaults[name])
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"{name} must be a positive finite number.")
        if not np.isfinite(value) or value <= 0:
            raise ValueError(f"{name} must be a positive finite number.")
    non_negative_numbers = (
        "weight_decay",
        "category_loss_weight",
        "attribute_loss_weight",
    )
    non_negative_defaults = {
        "weight_decay": 1e-4,
        "category_loss_weight": 1.0,
        "attribute_loss_weight": 1.0,
    }
    for name in non_negative_numbers:
        value = config.get(name, non_negative_defaults[name])
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"{name} must be a non-negative finite number.")
        if not np.isfinite(value) or value < 0:
            raise ValueError(f"{name} must be a non-negative finite number.")
    if config.get("category_loss_weight", 1.0) + config.get(
        "attribute_loss_weight", 1.0
    ) <= 0:
        raise ValueError("At least one task loss weight must be positive.")

    scheduler_factor = config.get("scheduler_factor", 0.5)
    if (
        isinstance(scheduler_factor, bool)
        or not isinstance(scheduler_factor, (int, float))
        or not np.isfinite(scheduler_factor)
        or not 0 < scheduler_factor < 1
    ):
        raise ValueError("scheduler_factor must be between 0 and 1.")
    for name in ("category_class_weight_cap", "attribute_pos_weight_cap"):
        value = config.get(name, 5.0 if name == "category_class_weight_cap" else 20.0)
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not np.isfinite(value)
            or value < 1
        ):
            raise ValueError(f"{name} must be a finite number at least 1.")
    if config.get("category_sampling_strategy", "shuffle") not in (
        "shuffle",
        "class_balanced",
    ):
        raise ValueError(
            "category_sampling_strategy must be 'shuffle' or 'class_balanced'."
        )
    if config.get("category_class_weight_mode", "inverse_sqrt") not in (
        "inverse_sqrt",
        "effective_number",
        "none",
    ):
        raise ValueError(
            "category_class_weight_mode must be 'inverse_sqrt', "
            "'effective_number', or 'none'."
        )
    beta = config.get("category_class_weight_beta", 0.9999)
    if (
        isinstance(beta, bool)
        or not isinstance(beta, (int, float))
        or not np.isfinite(beta)
        or not 0 <= beta < 1
    ):
        raise ValueError("category_class_weight_beta must be in [0, 1).")
    if config.get("attribute_loss_type", "bce") not in ("bce", "asymmetric"):
        raise ValueError("attribute_loss_type must be 'bce' or 'asymmetric'.")
    for name, default in (
        ("attribute_asymmetric_gamma_positive", 0.0),
        ("attribute_asymmetric_gamma_negative", 2.0),
    ):
        value = config.get(name, default)
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not np.isfinite(value)
            or value < 0
        ):
            raise ValueError(f"{name} must be a non-negative finite number.")
    negative_clip = config.get("attribute_asymmetric_negative_clip", 0.05)
    if (
        isinstance(negative_clip, bool)
        or not isinstance(negative_clip, (int, float))
        or not np.isfinite(negative_clip)
        or not 0 <= negative_clip < 1
    ):
        raise ValueError(
            "attribute_asymmetric_negative_clip must be in [0, 1)."
        )
    backbone_learning_rate = config.get("backbone_learning_rate")
    if backbone_learning_rate is not None:
        if (
            isinstance(backbone_learning_rate, bool)
            or not isinstance(backbone_learning_rate, (int, float))
            or not np.isfinite(backbone_learning_rate)
            or backbone_learning_rate <= 0
        ):
            raise ValueError(
                "backbone_learning_rate must be a positive finite number."
            )
        if config.get("fine_tune_last_backbone_blocks", 0) <= 0:
            raise ValueError(
                "backbone_learning_rate requires fine_tune_last_backbone_blocks > 0."
            )
    threshold = config.get("confidence_threshold", 0.5)
    if (
        isinstance(threshold, bool)
        or not isinstance(threshold, (int, float))
        or not np.isfinite(threshold)
        or not 0 <= threshold <= 1
    ):
        raise ValueError("confidence_threshold must be between 0 and 1.")
    if config.get("device", "auto") not in ("auto", "cpu", "cuda"):
        raise ValueError("device must be 'auto', 'cpu', or 'cuda'.")
    for name in (
        "mixed_precision",
        "pretrained",
        "use_bbox_cropping",
        "smoke_test",
    ):
        if name in config and not isinstance(config[name], bool):
            raise ValueError(f"{name} must be a boolean.")
    for name, default in (
        ("smoke_train_samples", 8),
        ("smoke_validation_samples", 1),
    ):
        value = config.get(name, default)
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise ValueError(f"{name} must be a positive integer.")


def validated_category_mapping(
    category_labels: list[str],
    category_scope: dict,
) -> tuple[list[str], dict[int, int]]:
    categories = category_scope.get("categories", [])
    supported = category_scope.get("supported_categories", [])
    unsupported = category_scope.get("unsupported_categories", [])
    if [item.get("name") for item in categories] != category_labels:
        raise ValueError(
            "Category training scope does not match category_labels.json; regenerate analysis."
        )
    if category_scope.get("official_category_count") != len(category_labels):
        raise ValueError("Category scope official category count is inconsistent.")
    supported_labels = [item["name"] for item in supported]
    expected_supported = [
        item for item in categories if item.get("status") == "supported"
    ]
    expected_unsupported = [
        item for item in categories if item.get("status") == "unsupported"
    ]
    if supported != expected_supported or unsupported != expected_unsupported:
        raise ValueError(
            "Category scope supported/unsupported lists do not match its taxonomy."
        )
    for manifest_id, item in enumerate(categories):
        if (
            item.get("manifest_category_id") != manifest_id
            or item.get("official_category_id") != manifest_id + 1
        ):
            raise ValueError("Category scope IDs do not follow the canonical mapping.")
    mapping = {
        int(manifest_id): int(model_index)
        for manifest_id, model_index in category_scope.get(
            "manifest_category_id_to_model_index", {}
        ).items()
    }
    expected_mapping = {
        int(item["manifest_category_id"]): int(item["model_index"])
        for item in supported
    }
    if mapping != expected_mapping or sorted(mapping.values()) != list(
        range(len(supported_labels))
    ):
        raise ValueError("Category scope mapping does not match its supported categories.")
    if any(item.get("training_count", 0) <= 0 for item in supported):
        raise ValueError("Supported categories must have training examples.")
    if any(item.get("training_count", 0) != 0 for item in unsupported):
        raise ValueError("Unsupported categories unexpectedly have training examples.")
    if len(supported) + len(unsupported) != len(category_labels):
        raise ValueError("Category scope does not retain the complete official taxonomy.")
    return supported_labels, mapping


def training_validation_manifest_paths(splits_dir: Path) -> tuple[Path, Path]:
    return splits_dir / "train.json", splits_dir / "val.json"


def create_training_validation_datasets(
    splits_dir: Path,
    category_count: int,
    attribute_count: int,
    image_size: int,
    category_index_mapping: dict[int, int],
    use_bbox: bool,
    max_train_records: int | None = None,
    max_validation_records: int | None = None,
) -> tuple[ManifestDataset, ManifestDataset]:
    train_path, validation_path = training_validation_manifest_paths(splits_dir)
    train_dataset = ManifestDataset(
        str(train_path),
        category_count,
        attribute_count,
        training_transform(image_size),
        use_bbox=use_bbox,
        category_index_mapping=category_index_mapping,
        max_records=max_train_records,
    )
    validation_dataset = ManifestDataset(
        str(validation_path),
        category_count,
        attribute_count,
        evaluation_transform(image_size),
        use_bbox=use_bbox,
        category_index_mapping=category_index_mapping,
        max_records=max_validation_records,
    )
    return train_dataset, validation_dataset


def initialize_validation_counts(category_count: int, attribute_count: int) -> dict:
    return {
        "category_confusion": np.zeros(
            (category_count, category_count), dtype=np.int64
        ),
        "attribute_tp": np.zeros(attribute_count, dtype=np.int64),
        "attribute_fp": np.zeros(attribute_count, dtype=np.int64),
        "attribute_fn": np.zeros(attribute_count, dtype=np.int64),
        "attribute_positive_support": np.zeros(attribute_count, dtype=np.int64),
        "attribute_negative_support": np.zeros(attribute_count, dtype=np.int64),
        "attribute_unknown_support": np.zeros(attribute_count, dtype=np.int64),
    }


def update_validation_counts(
    counts: dict,
    category_targets: torch.Tensor,
    category_logits: torch.Tensor,
    attribute_targets: torch.Tensor,
    validity_mask: torch.Tensor,
    attribute_logits: torch.Tensor,
    confidence_threshold: float,
) -> None:
    category_target_values = category_targets.detach().cpu().numpy()
    category_prediction_values = category_logits.detach().argmax(dim=1).cpu().numpy()
    np.add.at(
        counts["category_confusion"],
        (category_target_values, category_prediction_values),
        1,
    )
    raw_attributes = attribute_targets.detach().cpu().numpy()
    known = validity_mask.detach().cpu().numpy().astype(bool)
    positive = raw_attributes == 1
    predicted = (
        torch.sigmoid(attribute_logits.detach().float())
        .ge(confidence_threshold)
        .cpu()
        .numpy()
    )
    counts["attribute_tp"] += np.sum(known & positive & predicted, axis=0)
    counts["attribute_fp"] += np.sum(known & ~positive & predicted, axis=0)
    counts["attribute_fn"] += np.sum(known & positive & ~predicted, axis=0)
    counts["attribute_positive_support"] += np.sum(
        known & positive, axis=0
    )
    counts["attribute_negative_support"] += np.sum(
        known & ~positive, axis=0
    )
    counts["attribute_unknown_support"] += np.sum(~known, axis=0)


def validation_metrics_from_counts(
    counts: dict,
    category_labels: list[str],
    attribute_labels: list[str],
) -> dict:
    confusion = counts["category_confusion"]
    category_tp = np.diag(confusion)
    category_support = confusion.sum(axis=1)
    category_predicted = confusion.sum(axis=0)
    category_precision = np.divide(
        category_tp,
        category_predicted,
        out=np.zeros_like(category_tp, dtype=np.float64),
        where=category_predicted != 0,
    )
    category_recall = np.divide(
        category_tp,
        category_support,
        out=np.zeros_like(category_tp, dtype=np.float64),
        where=category_support != 0,
    )
    category_f1 = np.divide(
        2 * category_precision * category_recall,
        category_precision + category_recall,
        out=np.zeros_like(category_precision),
        where=(category_precision + category_recall) != 0,
    )

    attribute_tp = counts["attribute_tp"]
    attribute_fp = counts["attribute_fp"]
    attribute_fn = counts["attribute_fn"]
    attribute_known = (
        counts["attribute_positive_support"]
        + counts["attribute_negative_support"]
    )
    attribute_precision = np.divide(
        attribute_tp,
        attribute_tp + attribute_fp,
        out=np.zeros_like(attribute_tp, dtype=np.float64),
        where=(attribute_tp + attribute_fp) != 0,
    )
    attribute_recall = np.divide(
        attribute_tp,
        attribute_tp + attribute_fn,
        out=np.zeros_like(attribute_tp, dtype=np.float64),
        where=(attribute_tp + attribute_fn) != 0,
    )
    attribute_f1 = np.divide(
        2 * attribute_precision * attribute_recall,
        attribute_precision + attribute_recall,
        out=np.zeros_like(attribute_precision),
        where=(attribute_precision + attribute_recall) != 0,
    )
    macro_eligible = attribute_known > 0
    micro_denominator = (
        2 * int(attribute_tp.sum())
        + int(attribute_fp.sum())
        + int(attribute_fn.sum())
    )
    per_attribute = {
        label: {
            "precision": float(attribute_precision[index]),
            "recall": float(attribute_recall[index]),
            "f1": float(attribute_f1[index]),
            "positive_support": int(counts["attribute_positive_support"][index]),
            "negative_support": int(counts["attribute_negative_support"][index]),
            "known_support": int(attribute_known[index]),
            "unknown_support": int(counts["attribute_unknown_support"][index]),
        }
        for index, label in enumerate(attribute_labels)
    }
    return {
        "category_accuracy": (
            float(category_tp.sum() / confusion.sum()) if confusion.sum() else 0.0
        ),
        "category_macro_precision": float(category_precision.mean()),
        "category_macro_recall": float(category_recall.mean()),
        "category_macro_f1": float(category_f1.mean()),
        "category_per_class": {
            label: {
                "precision": float(category_precision[index]),
                "recall": float(category_recall[index]),
                "f1": float(category_f1[index]),
                "support": int(category_support[index]),
            }
            for index, label in enumerate(category_labels)
        },
        "category_confusion_matrix": confusion.tolist(),
        "attribute_micro_f1": (
            float(2 * attribute_tp.sum() / micro_denominator)
            if micro_denominator
            else 0.0
        ),
        "attribute_macro_f1": (
            float(attribute_f1[macro_eligible].mean())
            if macro_eligible.any()
            else 0.0
        ),
        "attribute_macro_eligible_count": int(macro_eligible.sum()),
        "attribute_per_label": per_attribute,
    }


def atomic_torch_save(payload: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(
            prefix=f".{path.name}.",
            suffix=".tmp",
            dir=path.parent,
            delete=False,
        ) as temporary:
            temporary_path = Path(temporary.name)
        torch.save(payload, temporary_path)
        os.replace(temporary_path, path)
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()


def atomic_json_save(payload, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            prefix=f".{path.name}.",
            suffix=".tmp",
            dir=path.parent,
            delete=False,
        ) as temporary:
            temporary_path = Path(temporary.name)
            json.dump(payload, temporary, indent=2)
        os.replace(temporary_path, path)
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()


def ensure_fresh_checkpoint_directory(checkpoint_dir: Path) -> None:
    output_dir = checkpoint_dir.parent
    existing = [
        str(path.relative_to(output_dir))
        for path in output_dir.rglob("*")
        if path.is_file()
    ]
    if existing:
        raise FileExistsError(
            f"Training outputs already exist in {output_dir}: "
            f"{', '.join(existing)}. Use --resume or choose a new checkpoint_dir."
        )


RESUME_CONFIG_DEFAULTS = {
    "architecture": "mobilenet_v3_large",
    "image_size": 224,
    "batch_size": 16,
    "learning_rate": 1e-3,
    "weight_decay": 1e-4,
    "mixed_precision": True,
    "gradient_clip_norm": 1.0,
    "category_loss_weight": 1.0,
    "attribute_loss_weight": 1.0,
    "category_class_weight_cap": 5.0,
    "attribute_pos_weight_cap": ATTRIBUTE_POS_WEIGHT_CAP,
    "scheduler_factor": 0.5,
    "scheduler_patience": 2,
    "early_stopping_patience": 5,
    "confidence_threshold": 0.5,
    "num_workers": 0,
    "seed": 42,
    "use_bbox_cropping": False,
    "fine_tune_last_backbone_blocks": 0,
}

RESUME_EXPERIMENT_CONFIG_FIELDS = (
    "experiment_id",
    "category_sampling_strategy",
    "category_class_weight_mode",
    "category_class_weight_beta",
    "attribute_loss_type",
    "attribute_asymmetric_gamma_positive",
    "attribute_asymmetric_gamma_negative",
    "attribute_asymmetric_negative_clip",
    "backbone_learning_rate",
)


def build_resume_signature(
    config: dict,
    splits_dir: Path,
    category_scope_path: Path,
    device: torch.device,
    mixed_precision: bool,
) -> dict:
    signature = {
        **{
            name: config.get(name, default)
            for name, default in RESUME_CONFIG_DEFAULTS.items()
        },
        "splits_dir": str(splits_dir.resolve()),
        "category_scope_path": str(category_scope_path.resolve()),
        "effective_device": device.type,
        "effective_mixed_precision": mixed_precision,
    }
    signature.update(
        {
            name: config[name]
            for name in RESUME_EXPERIMENT_CONFIG_FIELDS
            if name in config
        }
    )
    return signature


def validate_resume_checkpoint(
    checkpoint: dict,
    resume_signature: dict,
    category_labels: list[str],
    official_category_labels: list[str],
    category_scope: dict,
    attribute_labels: list[str],
) -> None:
    if checkpoint.get("resume_signature") != resume_signature:
        raise ValueError(
            "Resume checkpoint training configuration does not match the current configuration."
        )
    if checkpoint.get("category_labels") != category_labels:
        raise ValueError("Resume checkpoint supported category labels do not match.")
    if checkpoint.get("official_category_labels") != official_category_labels:
        raise ValueError("Resume checkpoint official category taxonomy does not match.")
    if checkpoint.get("category_scope") != category_scope:
        raise ValueError("Resume checkpoint category mapping does not match.")
    if checkpoint.get("attribute_labels") != attribute_labels:
        raise ValueError("Resume checkpoint attribute labels do not match.")


def restore_training_state(
    checkpoint: dict,
    model: torch.nn.Module,
    optimizer: torch.optim.Optimizer,
    scheduler: torch.optim.lr_scheduler.ReduceLROnPlateau,
    scaler: torch.amp.GradScaler,
) -> tuple[int, float, int, list]:
    try:
        model.load_state_dict(checkpoint["model_state_dict"])
        optimizer.load_state_dict(checkpoint["optimizer_state_dict"])
        scheduler.load_state_dict(checkpoint["scheduler_state_dict"])
        if scaler.is_enabled():
            scaler.load_state_dict(checkpoint["scaler_state_dict"])
    except (KeyError, RuntimeError, ValueError) as exc:
        raise ValueError(f"Resume checkpoint state is incomplete or incompatible: {exc}") from exc
    return (
        int(checkpoint["epoch"]) + 1,
        float(checkpoint.get("best_val_loss", float("inf"))),
        int(checkpoint.get("epochs_without_improvement", 0)),
        list(checkpoint.get("history", [])),
    )


def load_json_document(path: Path, description: str):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise FileNotFoundError(f"{description} file not found: {path}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"{description} file is not valid JSON: {path}") from exc


def validate_non_empty_splits(train_dataset, val_dataset) -> None:
    prepare_command = (
        "python -m scripts.prepare_dataset --dataset-root .\\data\\raw\\deepfashion "
        "--output-dir .\\data\\processed\\deepfashion"
    )
    if len(train_dataset) == 0:
        raise ValueError(
            f"Training split is empty; prepare it with `{prepare_command}`."
        )
    if len(val_dataset) == 0:
        raise ValueError(
            f"Validation split is empty; prepare it with `{prepare_command}`."
        )


def masked_attribute_loss(
    loss_function: nn.Module,
    logits: torch.Tensor,
    targets: torch.Tensor,
    validity_mask: torch.Tensor,
) -> torch.Tensor:
    targets = torch.where(
        targets == 1,
        torch.ones_like(targets),
        torch.zeros_like(targets),
    ).to(logits.device)
    validity_mask = validity_mask.to(logits.device)
    loss = loss_function(logits, targets)
    return (loss * validity_mask).sum() / validity_mask.sum().clamp_min(1)


def multitask_loss(
    category_loss_function: nn.Module,
    attribute_loss_function: nn.Module,
    category_logits: torch.Tensor,
    category_targets: torch.Tensor,
    attribute_logits: torch.Tensor,
    attribute_targets: torch.Tensor,
    validity_mask: torch.Tensor,
    category_loss_weight: float,
    attribute_loss_weight: float,
) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
    loss_category = category_loss_function(category_logits, category_targets)
    loss_attribute = masked_attribute_loss(
        attribute_loss_function,
        attribute_logits,
        attribute_targets,
        validity_mask,
    )
    combined_loss = (
        category_loss_weight * loss_category
        + attribute_loss_weight * loss_attribute
    )
    return combined_loss, loss_category, loss_attribute


def run_smoke_test(
    model: torch.nn.Module,
    train_loader: DataLoader,
    val_loader: DataLoader,
    optimizer: torch.optim.Optimizer,
    scaler: torch.cuda.amp.GradScaler,
    category_loss_function: nn.Module,
    attribute_loss_function: nn.Module,
    category_loss_weight: float,
    attribute_loss_weight: float,
    device: torch.device,
    mixed_precision: bool,
    fine_tune_last_backbone_blocks: int = 0,
    max_gradient_norm: float = 1.0,
) -> dict[str, float]:
    if len(train_loader) == 0 or len(val_loader) == 0:
        raise ValueError("Smoke test requires non-empty training and validation batches")
    if max_gradient_norm <= 0:
        raise ValueError("Gradient clipping norm must be positive")

    if hasattr(model, "backbone"):
        set_training_mode(model, fine_tune_last_backbone_blocks)
    else:
        model.train()
    optimizer.zero_grad(set_to_none=True)
    images, categories, (attribute_targets, validity_mask) = next(iter(train_loader))
    images = images.to(device)
    categories = categories.to(device)
    validate_training_batch(
        images,
        categories,
        attribute_targets,
        validity_mask,
        model.category_head.out_features,
        getattr(category_loss_function, "weight", None),
        getattr(attribute_loss_function, "pos_weight", None),
    )
    trainable_parameters = [
        parameter
        for parameter in model.parameters()
        if parameter.requires_grad
    ]
    parameters_before_update = [
        parameter.detach().clone() for parameter in trainable_parameters
    ]
    with torch.amp.autocast(device_type=device.type, enabled=mixed_precision):
        category_logits, attribute_logits = model(images)
    combined_loss, category_loss_value, attribute_loss_value = multitask_loss(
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
    if not torch.isfinite(category_loss_value) or not torch.isfinite(attribute_loss_value):
        raise FloatingPointError("Smoke test produced a non-finite loss")
    scaler.scale(combined_loss).backward()
    scaler.unscale_(optimizer)
    ensure_finite_gradients(model)
    torch.nn.utils.clip_grad_norm_(
        trainable_parameters,
        max_gradient_norm,
        error_if_nonfinite=True,
    )
    ensure_finite_gradients(model)
    category_head_gradient_norm = module_gradient_norm(model.category_head)
    attribute_head_gradient_norm = module_gradient_norm(model.attribute_head)
    scaler.step(optimizer)
    scaler.update()
    if not any(
        not torch.equal(before, parameter.detach())
        for before, parameter in zip(parameters_before_update, trainable_parameters)
    ):
        raise RuntimeError("Smoke test did not apply an optimizer update")

    model.eval()
    validation_images, validation_categories, (
        validation_attributes,
        validation_mask,
    ) = next(iter(val_loader))
    validation_images = validation_images.to(device)
    validation_categories = validation_categories.to(device)
    validate_training_batch(
        validation_images,
        validation_categories,
        validation_attributes,
        validation_mask,
        model.category_head.out_features,
        getattr(category_loss_function, "weight", None),
        getattr(attribute_loss_function, "pos_weight", None),
    )
    with torch.inference_mode(), torch.amp.autocast(
        device_type=device.type,
        enabled=mixed_precision,
    ):
        validation_category_logits, validation_attribute_logits = model(
            validation_images
        )
    validation_loss, validation_category_loss, validation_attribute_loss = (
        multitask_loss(
            category_loss_function,
            attribute_loss_function,
            validation_category_logits,
            validation_categories,
            validation_attribute_logits,
            validation_attributes,
            validation_mask,
            category_loss_weight,
            attribute_loss_weight,
        )
    )
    values = {
        "train_loss": float(combined_loss.detach().float().item()),
        "train_category_loss": float(category_loss_value.detach().float().item()),
        "train_attribute_loss": float(attribute_loss_value.detach().float().item()),
        "validation_loss": float(validation_loss.float().item()),
        "validation_category_loss": float(validation_category_loss.float().item()),
        "validation_attribute_loss": float(validation_attribute_loss.float().item()),
        "category_head_gradient_norm": category_head_gradient_norm,
        "attribute_head_gradient_norm": attribute_head_gradient_norm,
    }
    if not all(np.isfinite(value) for value in values.values()):
        raise FloatingPointError("Smoke test produced a non-finite validation loss")
    return values


def set_training_mode(model: torch.nn.Module, fine_tune_last_backbone_blocks: int) -> None:
    model.train()
    backbone = model.backbone
    backbone.eval()
    if fine_tune_last_backbone_blocks > 0:
        blocks = backbone_blocks(backbone)
        if fine_tune_last_backbone_blocks > len(blocks):
            raise ValueError(
                "fine_tune_last_backbone_blocks cannot exceed the backbone block count"
            )
        for block in blocks[-fine_tune_last_backbone_blocks:]:
            block.train()


def backbone_blocks(backbone: torch.nn.Module) -> list[torch.nn.Module]:
    if hasattr(backbone, "features"):
        return list(backbone.features)
    if all(hasattr(backbone, name) for name in ("layer1", "layer2", "layer3", "layer4")):
        return [backbone.layer1, backbone.layer2, backbone.layer3, backbone.layer4]
    raise ValueError("The selected backbone does not expose fine-tunable blocks")


def build_optimizer(
    model: torch.nn.Module,
    learning_rate: float,
    weight_decay: float,
    backbone_learning_rate: float | None = None,
) -> torch.optim.AdamW:
    if backbone_learning_rate is None:
        parameters = [parameter for parameter in model.parameters() if parameter.requires_grad]
        return torch.optim.AdamW(
            parameters,
            lr=learning_rate,
            weight_decay=weight_decay,
        )

    backbone_parameters = [
        parameter
        for parameter in model.backbone.parameters()
        if parameter.requires_grad
    ]
    if not backbone_parameters:
        raise ValueError(
            "backbone_learning_rate requires trainable backbone parameters."
        )
    backbone_parameter_ids = {id(parameter) for parameter in backbone_parameters}
    head_parameters = [
        parameter
        for parameter in model.parameters()
        if parameter.requires_grad and id(parameter) not in backbone_parameter_ids
    ]
    parameter_groups = [
        {"params": backbone_parameters, "lr": backbone_learning_rate},
    ]
    if head_parameters:
        parameter_groups.append({"params": head_parameters, "lr": learning_rate})
    return torch.optim.AdamW(parameter_groups, weight_decay=weight_decay)


def training_transform(image_size: int):
    return transforms.Compose(
        [
            transforms.RandomResizedCrop(image_size, scale=(0.85, 1.0)),
            transforms.RandomHorizontalFlip(),
            transforms.ColorJitter(brightness=0.15, contrast=0.15, saturation=0.15),
            transforms.ToTensor(),
            transforms.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225]),
        ]
    )


def evaluation_transform(image_size: int):
    return transforms.Compose(
        [
            transforms.Resize((image_size, image_size)),
            transforms.ToTensor(),
            transforms.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225]),
        ]
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True)
    parser.add_argument("--smoke-test", action="store_true")
    parser.add_argument("--device", choices=("auto", "cpu", "cuda"))
    parser.add_argument("--no-pretrained", action="store_true")
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Resume from the configured checkpoint directory's last_checkpoint.pth",
    )
    args = parser.parse_args()

    config = load_json_document(Path(args.config), "Training configuration")
    validate_training_config(config)
    seed = int(config.get("seed", 42))
    set_reproducible_seed(seed)
    smoke_test = args.smoke_test or bool(config.get("smoke_test", False))
    if smoke_test and args.resume:
        raise ValueError("The smoke-test mode cannot resume a full-training checkpoint.")

    splits_dir = Path(config["splits_dir"])
    category_labels = load_json_document(
        splits_dir / "category_labels.json",
        "Official category labels",
    )
    attribute_labels = load_json_document(
        splits_dir / "attribute_labels.json",
        "Attribute labels",
    )
    category_scope_path = Path(
        config.get(
            "category_scope_path",
            splits_dir / "analysis" / "category_training_scope.json",
        )
    )
    category_scope = load_json_document(category_scope_path, "Category training scope")
    model_category_labels, manifest_to_model = validated_category_mapping(
        category_labels,
        category_scope,
    )
    batch_size = int(config.get("batch_size", 16))
    epochs = int(config.get("epochs", 10))
    validate_training_inputs(
        model_category_labels,
        attribute_labels,
        batch_size,
        epochs,
    )
    image_size = int(config.get("image_size", 224))
    smoke_train_samples = int(config.get("smoke_train_samples", 8))
    if smoke_train_samples <= 0:
        raise ValueError("smoke_train_samples must be a positive integer.")
    smoke_validation_samples = int(config.get("smoke_validation_samples", 1))
    if smoke_validation_samples <= 0:
        raise ValueError("smoke_validation_samples must be a positive integer.")

    train_dataset, val_dataset = create_training_validation_datasets(
        splits_dir=splits_dir,
        category_count=len(model_category_labels),
        attribute_count=len(attribute_labels),
        image_size=image_size,
        category_index_mapping=manifest_to_model,
        use_bbox=bool(config.get("use_bbox_cropping", False)),
        max_train_records=smoke_train_samples if smoke_test else None,
        max_validation_records=(
            smoke_validation_samples if smoke_test else None
        ),
    )
    validate_non_empty_splits(train_dataset, val_dataset)
    device_name = args.device or config.get(
        "device",
        "auto",
    )
    device = resolve_device(device_name)

    architecture = config.get("architecture", "mobilenet_v3_large")
    pretrained = bool(config.get("pretrained", True)) and not args.no_pretrained
    model = build_multitask_model(
        architecture,
        len(model_category_labels),
        len(attribute_labels),
        pretrained=pretrained,
    ).to(device)

    fine_tune_blocks = int(config.get("fine_tune_last_backbone_blocks", 0))
    if fine_tune_blocks < 0:
        raise ValueError("fine_tune_last_backbone_blocks must be non-negative")
    if fine_tune_blocks > 0:
        block_count = fine_tune_blocks
        blocks = backbone_blocks(model.backbone)
        if block_count > len(blocks):
            raise ValueError(
                "fine_tune_last_backbone_blocks cannot exceed the backbone block count"
            )
        for parameter in blocks[-block_count:]:
            for child_parameter in parameter.parameters():
                child_parameter.requires_grad = True

    train_generator = torch.Generator().manual_seed(seed)
    validation_generator = torch.Generator().manual_seed(seed + 1)
    train_sampler = None
    if config.get("category_sampling_strategy", "shuffle") == "class_balanced":
        train_sampler = WeightedRandomSampler(
            compute_category_sampling_weights(
                train_dataset,
                len(model_category_labels),
            ),
            num_samples=len(train_dataset),
            replacement=True,
            generator=train_generator,
        )
    train_loader = DataLoader(
        train_dataset,
        batch_size=(
            min(batch_size, len(train_dataset))
            if smoke_test
            else batch_size
        ),
        shuffle=train_sampler is None,
        sampler=train_sampler,
        num_workers=int(config.get("num_workers", 0)),
        pin_memory=device.type == "cuda",
        worker_init_fn=seed_data_loader_worker,
        generator=train_generator,
    )
    val_loader = DataLoader(
        val_dataset,
        batch_size=batch_size,
        shuffle=False,
        num_workers=int(config.get("num_workers", 0)),
        pin_memory=device.type == "cuda",
        worker_init_fn=seed_data_loader_worker,
        generator=validation_generator,
    )

    optimizer = build_optimizer(
        model,
        learning_rate=float(config.get("learning_rate", 1e-3)),
        weight_decay=float(config.get("weight_decay", 1e-4)),
        backbone_learning_rate=config.get("backbone_learning_rate"),
    )
    trainable_parameters = [
        parameter for parameter in model.parameters() if parameter.requires_grad
    ]
    category_class_weights = compute_category_class_weights(
        train_dataset,
        len(model_category_labels),
        cap=float(config.get("category_class_weight_cap", 5.0)),
        weight_mode=config.get("category_class_weight_mode", "inverse_sqrt"),
        effective_number_beta=float(
            config.get("category_class_weight_beta", 0.9999)
        ),
    ).to(device)
    attribute_pos_weight = compute_attribute_pos_weight(
        train_dataset,
        len(attribute_labels),
        cap=float(config.get("attribute_pos_weight_cap", ATTRIBUTE_POS_WEIGHT_CAP)),
    ).to(device)
    category_loss = nn.CrossEntropyLoss(weight=category_class_weights)
    if config.get("attribute_loss_type", "bce") == "asymmetric":
        attribute_loss = AsymmetricMultilabelLoss(
            pos_weight=attribute_pos_weight,
            gamma_positive=float(
                config.get("attribute_asymmetric_gamma_positive", 0.0)
            ),
            gamma_negative=float(
                config.get("attribute_asymmetric_gamma_negative", 2.0)
            ),
            negative_clip=float(
                config.get("attribute_asymmetric_negative_clip", 0.05)
            ),
        ).to(device)
    else:
        attribute_loss = nn.BCEWithLogitsLoss(
            reduction="none",
            pos_weight=attribute_pos_weight,
        )
    category_weight = float(config.get("category_loss_weight", 1.0))
    attribute_weight = float(config.get("attribute_loss_weight", 1.0))
    if category_weight < 0 or attribute_weight < 0:
        raise ValueError("Category and attribute loss weights must be non-negative.")
    gradient_clip_norm = float(config.get("gradient_clip_norm", 1.0))
    if gradient_clip_norm <= 0:
        raise ValueError("gradient_clip_norm must be positive.")
    mixed_precision = mixed_precision_enabled(
        bool(config.get("mixed_precision", True)),
        device,
    )
    scaler = create_grad_scaler(mixed_precision)

    if smoke_test:
        smoke_values = run_smoke_test(
            model,
            train_loader,
            val_loader,
            optimizer,
            scaler,
            category_loss,
            attribute_loss,
            category_weight,
            attribute_weight,
            device,
            mixed_precision,
            fine_tune_blocks,
            gradient_clip_norm,
        )
        print(json.dumps({"smoke_test": "passed", **smoke_values}, sort_keys=True))
        return

    output_dir = Path(config.get("checkpoint_dir", "./artifacts/classification"))
    output_dir.mkdir(parents=True, exist_ok=True)
    checkpoint_dir = output_dir / "checkpoints"
    metrics_dir = output_dir / "metrics"
    label_dir = output_dir / "label_maps"
    checkpoint_dir.mkdir(parents=True, exist_ok=True)
    metrics_dir.mkdir(parents=True, exist_ok=True)
    label_dir.mkdir(parents=True, exist_ok=True)

    early_stopping_patience = int(config.get("early_stopping_patience", 5))
    scheduler = torch.optim.lr_scheduler.ReduceLROnPlateau(
        optimizer,
        mode="min",
        factor=float(config.get("scheduler_factor", 0.5)),
        patience=int(config.get("scheduler_patience", 2)),
    )
    resume_signature = build_resume_signature(
        config,
        splits_dir,
        category_scope_path,
        device,
        mixed_precision,
    )
    best_checkpoint_path = checkpoint_dir / "best_model.pth"
    last_checkpoint_path = checkpoint_dir / "last_checkpoint.pth"

    def create_checkpoint(
        epoch: int,
        best_loss: float,
        without_improvement: int,
        completed_history: list,
    ) -> dict:
        return {
            "model_state_dict": model.state_dict(),
            "optimizer_state_dict": optimizer.state_dict(),
            "scheduler_state_dict": scheduler.state_dict(),
            "scaler_state_dict": scaler.state_dict(),
            "epoch": epoch,
            "best_val_loss": best_loss,
            "epochs_without_improvement": without_improvement,
            "history": completed_history,
            "architecture": architecture,
            "category_class_count": len(model_category_labels),
            "attribute_count": len(attribute_labels),
            "category_labels": model_category_labels,
            "official_category_labels": category_labels,
            "category_scope": category_scope,
            "attribute_labels": attribute_labels,
            "category_class_weights": category_class_weights.cpu(),
            "attribute_pos_weight": attribute_pos_weight.cpu(),
            "input_image_size": image_size,
            "preprocessing": {"image_size": image_size, "normalization": "imagenet"},
            "model_version": "1.0.0",
            "resume_signature": resume_signature,
            "training_config": {
                **config,
                "category_loss_weight": category_weight,
                "attribute_loss_weight": attribute_weight,
                "effective_mixed_precision": mixed_precision,
                "effective_device": device.type,
                "seed": seed,
            },
        }

    if args.resume:
        if not last_checkpoint_path.is_file():
            raise FileNotFoundError(
                f"Cannot resume; last checkpoint not found: {last_checkpoint_path}"
            )
        try:
            resume_checkpoint = torch.load(
                last_checkpoint_path,
                map_location=device,
                weights_only=True,
            )
        except (
            OSError,
            RuntimeError,
            EOFError,
            pickle.UnpicklingError,
        ) as exc:
            raise ValueError(
                f"Unable to load resume checkpoint {last_checkpoint_path}: {exc}"
            ) from exc
        validate_resume_checkpoint(
            resume_checkpoint,
            resume_signature,
            model_category_labels,
            category_labels,
            category_scope,
            attribute_labels,
        )
        start_epoch, best_val_loss, epochs_without_improvement, history = (
            restore_training_state(
                resume_checkpoint,
                model,
                optimizer,
                scheduler,
                scaler,
            )
        )
        if start_epoch > epochs:
            raise ValueError(
                f"Resume checkpoint is already at epoch {start_epoch - 1}; "
                f"increase epochs above {start_epoch - 1}."
            )
    else:
        ensure_fresh_checkpoint_directory(checkpoint_dir)
        atomic_json_save(
            {
                **config,
                "config_source": str(Path(args.config).resolve()),
                "resolved_splits_dir": str(splits_dir.resolve()),
                "resolved_category_scope_path": str(category_scope_path.resolve()),
                "effective_device": device.type,
                "effective_mixed_precision": mixed_precision,
                "seed": seed,
            },
            output_dir / "training_config.json",
        )
        history = []
        best_val_loss = float("inf")
        epochs_without_improvement = 0
        start_epoch = 1
        atomic_torch_save(
            create_checkpoint(0, best_val_loss, epochs_without_improvement, history),
            last_checkpoint_path,
        )

    atomic_json_save(history, metrics_dir / "training_history.json")

    try:
        for epoch in range(start_epoch, epochs + 1):
            set_reproducible_seed(seed + epoch)
            train_generator.manual_seed(seed + epoch)
            validation_generator.manual_seed(seed + epoch + 1)
            set_training_mode(model, fine_tune_blocks)
            train_category_loss_sum = 0.0
            train_category_loss_weight_sum = 0.0
            train_attribute_loss_sum = 0.0
            train_known_attribute_count = 0
            amp_overflow_batches = 0
            for images, categories, targets in tqdm(
                train_loader,
                desc=f"Train epoch {epoch}",
            ):
                images = images.to(device, non_blocking=device.type == "cuda")
                categories = categories.to(device, non_blocking=device.type == "cuda")
                attribute_targets, validity_mask = targets
                validate_training_batch(
                    images,
                    categories,
                    attribute_targets,
                    validity_mask,
                    len(model_category_labels),
                    category_class_weights,
                    attribute_pos_weight,
                )

                optimizer.zero_grad(set_to_none=True)
                with torch.amp.autocast(
                    device_type=device.type,
                    enabled=mixed_precision,
                ):
                    category_logits, attribute_logits = model(images)
                loss, category_batch_loss, attribute_batch_loss = multitask_loss(
                    category_loss,
                    attribute_loss,
                    category_logits,
                    categories,
                    attribute_logits,
                    attribute_targets,
                    validity_mask,
                    category_weight,
                    attribute_weight,
                )
                if not torch.isfinite(loss):
                    raise FloatingPointError("Training produced a non-finite loss.")
                scaler.scale(loss).backward()
                scaler.unscale_(optimizer)
                if gradients_are_finite(model):
                    torch.nn.utils.clip_grad_norm_(
                        trainable_parameters,
                        gradient_clip_norm,
                        error_if_nonfinite=True,
                    )
                    ensure_finite_gradients(model)
                elif mixed_precision:
                    amp_overflow_batches += 1
                else:
                    ensure_finite_gradients(model)
                scaler.step(optimizer)
                scaler.update()
                category_weight_sum = float(
                    category_class_weights[categories].sum().item()
                )
                known_attributes = int(validity_mask.sum().item())
                train_category_loss_sum += (
                    float(category_batch_loss.detach().float().item())
                    * category_weight_sum
                )
                train_category_loss_weight_sum += category_weight_sum
                train_attribute_loss_sum += (
                    float(attribute_batch_loss.detach().float().item()) * known_attributes
                )
                train_known_attribute_count += known_attributes

            model.eval()
            validation_counts = initialize_validation_counts(
                len(model_category_labels),
                len(attribute_labels),
            )
            val_category_loss_sum = 0.0
            val_category_loss_weight_sum = 0.0
            val_attribute_loss_sum = 0.0
            val_known_attribute_count = 0
            with torch.inference_mode():
                for images, categories, targets in val_loader:
                    images = images.to(device, non_blocking=device.type == "cuda")
                    categories = categories.to(
                        device,
                        non_blocking=device.type == "cuda",
                    )
                    attribute_targets, validity_mask = targets
                    validate_training_batch(
                        images,
                        categories,
                        attribute_targets,
                        validity_mask,
                        len(model_category_labels),
                        category_class_weights,
                        attribute_pos_weight,
                    )

                    with torch.amp.autocast(
                        device_type=device.type,
                        enabled=mixed_precision,
                    ):
                        category_logits, attribute_logits = model(images)
                    _, category_batch_loss, attribute_batch_loss = multitask_loss(
                        category_loss,
                        attribute_loss,
                        category_logits,
                        categories,
                        attribute_logits,
                        attribute_targets,
                        validity_mask,
                        category_weight,
                        attribute_weight,
                    )
                    if not torch.isfinite(category_batch_loss) or not torch.isfinite(
                        attribute_batch_loss
                    ):
                        raise FloatingPointError(
                            "Validation produced a non-finite loss."
                        )
                    category_weight_sum = float(
                        category_class_weights[categories].sum().item()
                    )
                    known_attributes = int(validity_mask.sum().item())
                    val_category_loss_sum += (
                        float(category_batch_loss.float().item()) * category_weight_sum
                    )
                    val_category_loss_weight_sum += category_weight_sum
                    val_attribute_loss_sum += (
                        float(attribute_batch_loss.float().item()) * known_attributes
                    )
                    val_known_attribute_count += known_attributes
                    update_validation_counts(
                        validation_counts,
                        categories,
                        category_logits,
                        attribute_targets,
                        validity_mask,
                        attribute_logits,
                        float(config.get("confidence_threshold", 0.5)),
                    )

            validation_category_loss = (
                val_category_loss_sum / val_category_loss_weight_sum
                if val_category_loss_weight_sum
                else 0.0
            )
            validation_attribute_loss = (
                val_attribute_loss_sum / val_known_attribute_count
                if val_known_attribute_count
                else 0.0
            )
            val_loss = (
                category_weight * validation_category_loss
                + attribute_weight * validation_attribute_loss
            )
            train_category_loss = (
                train_category_loss_sum / train_category_loss_weight_sum
                if train_category_loss_weight_sum
                else 0.0
            )
            train_attribute_loss = (
                train_attribute_loss_sum / train_known_attribute_count
                if train_known_attribute_count
                else 0.0
            )
            train_loss = (
                category_weight * train_category_loss
                + attribute_weight * train_attribute_loss
            )
            validation_metrics = validation_metrics_from_counts(
                validation_counts,
                model_category_labels,
                attribute_labels,
            )
            scheduler.step(val_loss)
            epoch_record = {
                "epoch": epoch,
                "train_loss": train_loss,
                "train_category_loss": train_category_loss,
                "train_attribute_loss": train_attribute_loss,
                "val_loss": val_loss,
                "val_category_loss": validation_category_loss,
                "val_attribute_loss": validation_attribute_loss,
                "category_accuracy": validation_metrics["category_accuracy"],
                "category_macro_f1": validation_metrics["category_macro_f1"],
                "attribute_micro_f1": validation_metrics["attribute_micro_f1"],
                "attribute_macro_f1": validation_metrics["attribute_macro_f1"],
                "validation_metrics": validation_metrics,
                "learning_rate": optimizer.param_groups[0]["lr"],
                "amp_overflow_batches": amp_overflow_batches,
            }
            history.append(epoch_record)

            improved = val_loss < best_val_loss
            if improved:
                best_val_loss = val_loss
                epochs_without_improvement = 0
                atomic_torch_save(
                    create_checkpoint(
                        epoch,
                        best_val_loss,
                        epochs_without_improvement,
                        history,
                    ),
                    best_checkpoint_path,
                )
            else:
                epochs_without_improvement += 1

            atomic_torch_save(
                create_checkpoint(
                    epoch,
                    best_val_loss,
                    epochs_without_improvement,
                    history,
                ),
                last_checkpoint_path,
            )
            atomic_json_save(history, metrics_dir / "training_history.json")
            print(
                json.dumps(
                    {
                        key: value
                        for key, value in epoch_record.items()
                        if key != "validation_metrics"
                    },
                    sort_keys=True,
                )
            )
            if epochs_without_improvement >= early_stopping_patience:
                print(
                    "Early stopping after "
                    f"{epochs_without_improvement} epochs without validation loss improvement."
                )
                break
    except KeyboardInterrupt:
        print(
            "Training interrupted. The last completed epoch is saved at "
            f"{last_checkpoint_path}; resume with --resume."
        )
        return

    atomic_json_save(
        model_category_labels,
        label_dir / "category_labels.json",
    )
    atomic_json_save(
        category_scope,
        label_dir / "category_training_scope.json",
    )
    atomic_json_save(
        attribute_labels,
        label_dir / "attribute_labels.json",
    )
    atomic_json_save(
        {
            "model": f"{architecture}_multitask",
            "model_version": "1.0.0",
            "category_class_count": len(model_category_labels),
            "attribute_count": len(attribute_labels),
            "input_image_size": image_size,
            "category_scope_path": str(category_scope_path.resolve()),
        },
        output_dir / "model_config.json",
    )


if __name__ == "__main__":
    main()
