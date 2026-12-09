from __future__ import annotations

from typing import Any


def build_category_training_scope(
    category_labels: list[str],
    training_counts: list[int],
) -> dict[str, Any]:
    if len(category_labels) != len(training_counts):
        raise ValueError("Category labels and training counts must have equal lengths")
    if not category_labels:
        raise ValueError("At least one official category is required")
    if len(set(category_labels)) != len(category_labels):
        raise ValueError("Official category labels must be unique")
    if any(
        isinstance(count, bool) or not isinstance(count, int) or count < 0
        for count in training_counts
    ):
        raise ValueError("Training counts must be non-negative integers")

    categories: list[dict[str, Any]] = []
    manifest_to_model: dict[str, int] = {}
    model_to_manifest: list[int] = []
    for manifest_id, (name, training_count) in enumerate(
        zip(category_labels, training_counts)
    ):
        model_index = None
        if training_count > 0:
            model_index = len(model_to_manifest)
            manifest_to_model[str(manifest_id)] = model_index
            model_to_manifest.append(manifest_id)
        categories.append(
            {
                "official_category_id": manifest_id + 1,
                "manifest_category_id": manifest_id,
                "name": name,
                "training_count": training_count,
                "status": "supported" if model_index is not None else "unsupported",
                "model_index": model_index,
            }
        )

    supported = [category for category in categories if category["model_index"] is not None]
    unsupported = [category for category in categories if category["model_index"] is None]
    return {
        "mapping_version": "1.0.0",
        "official_id_convention": "One-based IDs from list_category_cloth.txt.",
        "manifest_id_convention": "Zero-based indices into the official category order.",
        "official_category_count": len(category_labels),
        "supported_category_count": len(supported),
        "unsupported_category_count": len(unsupported),
        "categories": categories,
        "supported_categories": supported,
        "unsupported_categories": unsupported,
        "manifest_category_id_to_model_index": manifest_to_model,
        "model_index_to_manifest_category_id": model_to_manifest,
        "model_index_to_official_category_id": [index + 1 for index in model_to_manifest],
    }


def category_status_for_official_id(
    scope: dict[str, Any],
    official_category_id: int,
) -> dict[str, Any]:
    if (
        isinstance(official_category_id, bool)
        or not isinstance(official_category_id, int)
        or not 1 <= official_category_id <= scope["official_category_count"]
    ):
        raise ValueError(f"Invalid official category ID: {official_category_id}")
    category = scope["categories"][official_category_id - 1]
    return {
        "status": category["status"],
        "official_category_id": category["official_category_id"],
        "manifest_category_id": category["manifest_category_id"],
        "model_index": category["model_index"],
        "name": category["name"],
    }


def category_for_model_index(
    scope: dict[str, Any],
    model_index: int,
) -> dict[str, Any]:
    if (
        isinstance(model_index, bool)
        or not isinstance(model_index, int)
        or not 0 <= model_index < scope["supported_category_count"]
    ):
        raise ValueError(f"Invalid category model index: {model_index}")
    manifest_id = scope["model_index_to_manifest_category_id"][model_index]
    return scope["categories"][manifest_id]
