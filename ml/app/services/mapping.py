from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any


class LabelMappingUnavailableError(ValueError):
    pass


TAG_MAPPING_FIELDS = ("category", "gender", "color", "style")

DEFAULT_MAPPING: dict[str, Any] = {
    "version": "1.0.0",
    "category": {},
    "gender": {},
    "color": {},
    "style": {},
    "limitations": [
        "TrendVastra tag mappings are unavailable; model labels are returned without translation.",
        "DeepFashion category indices are not MySQL category IDs.",
    ],
}


def load_mapping(path: str | None = None) -> dict[str, Any]:
    if not path:
        raise LabelMappingUnavailableError("Label mapping path is not configured")

    mapping_path = Path(path)
    if not mapping_path.is_file():
        raise LabelMappingUnavailableError("Label mapping file is unavailable")
    try:
        mapping = json.loads(mapping_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise LabelMappingUnavailableError("Label mapping file is invalid") from exc

    if not isinstance(mapping, dict) or not isinstance(mapping.get("version"), str):
        raise LabelMappingUnavailableError("Label mapping metadata is invalid")
    for field in TAG_MAPPING_FIELDS:
        values = mapping.get(field)
        if not isinstance(values, dict) or any(
            not isinstance(source, str)
            or not source
            or not isinstance(target, str)
            or not target
            for source, target in values.items()
        ):
            raise LabelMappingUnavailableError(
                f"Label mapping field '{field}' is invalid"
            )

    threshold = mapping.get("threshold", 0.5)
    if (
        isinstance(threshold, bool)
        or not isinstance(threshold, (int, float))
        or not math.isfinite(threshold)
        or not 0.0 <= threshold <= 1.0
    ):
        raise LabelMappingUnavailableError("Label mapping threshold is invalid")
    limitations = mapping.get("limitations", [])
    if not isinstance(limitations, list) or any(
        not isinstance(item, str) for item in limitations
    ):
        raise LabelMappingUnavailableError("Label mapping limitations are invalid")
    return mapping


def validate_mapping_labels(
    mapping: dict[str, Any],
    category_labels: list[str],
    attribute_labels: list[str],
) -> None:
    allowed_labels = {
        "category": set(category_labels),
        "gender": set(attribute_labels),
        "color": set(attribute_labels),
        "style": set(attribute_labels),
    }
    for field, labels in allowed_labels.items():
        unknown = set(mapping[field]) - labels
        if unknown:
            raise LabelMappingUnavailableError(
                f"Label mapping field '{field}' contains unknown model labels"
            )


def apply_mapping(
    category_label: str,
    attribute_labels: list[dict[str, float]],
    mapping: dict[str, Any],
) -> tuple[dict[str, str | None], list[str]]:
    tags: dict[str, str | None] = {
        "gender": None,
        "color": None,
        "style": None,
        "category": None,
    }

    category_map = mapping.get("category", {})
    tags["category"] = category_map.get(category_label)

    attribute_map = mapping.get("gender", {})
    predicted = {item["label"]: item["confidence"] for item in attribute_labels}
    for source_label, target_label in attribute_map.items():
        if predicted.get(source_label, 0.0) >= mapping.get("threshold", 0.5):
            tags["gender"] = target_label
            break

    for field_name in ("color", "style"):
        field_map = mapping.get(field_name, {})
        for source_label, target_label in field_map.items():
            if predicted.get(source_label, 0.0) >= mapping.get("threshold", 0.5):
                tags[field_name] = target_label
                break

    warnings = list(mapping.get("limitations", []))
    return tags, warnings
