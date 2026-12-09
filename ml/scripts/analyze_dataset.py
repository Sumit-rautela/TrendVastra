from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
import warnings
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

import numpy as np

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image, UnidentifiedImageError

from app.services.category_scope import build_category_training_scope


SPLITS = ("train", "val", "test")
RECORDS_MARKER = re.compile(r',\s*"records"\s*:\s*\[')


def _read_manifest_header(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as manifest:
        prefix = manifest.read(4096)
    match = RECORDS_MARKER.search(prefix)
    if match is None:
        raise ValueError(f"Manifest has no records array: {path}")
    try:
        return json.loads(prefix[: match.start()] + "}")
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid manifest metadata in {path}") from exc


def iter_manifest_records(path: Path, chunk_size: int = 1024 * 1024) -> Iterator[dict[str, Any]]:
    decoder = json.JSONDecoder()
    with path.open("r", encoding="utf-8") as manifest:
        buffer = manifest.read(4096)
        match = RECORDS_MARKER.search(buffer)
        if match is None:
            raise ValueError(f"Manifest has no records array: {path}")
        buffer = buffer[match.end() :]
        position = 0

        while True:
            while position < len(buffer) and buffer[position].isspace():
                position += 1
            if position == len(buffer):
                buffer = manifest.read(chunk_size)
                position = 0
                if not buffer:
                    raise ValueError(f"Unexpected end of manifest: {path}")
                continue
            if buffer[position] == "]":
                trailing = buffer[position + 1 :] + manifest.read()
                if trailing.strip() != "}":
                    raise ValueError(f"Invalid manifest ending: {path}")
                return

            try:
                record, end = decoder.raw_decode(buffer, position)
            except json.JSONDecodeError:
                more = manifest.read(chunk_size)
                if not more:
                    raise ValueError(f"Invalid record JSON in manifest: {path}")
                if position:
                    buffer = buffer[position:]
                    position = 0
                buffer += more
                continue

            if not isinstance(record, dict):
                raise ValueError(f"Manifest record must be an object: {path}")
            yield record

            position = end
            while position < len(buffer) and buffer[position].isspace():
                position += 1
            if position == len(buffer):
                buffer = manifest.read(chunk_size)
                position = 0
                if not buffer:
                    raise ValueError(f"Missing record separator in manifest: {path}")
            elif buffer[position] == ",":
                position += 1
            elif buffer[position] == "]":
                trailing = buffer[position + 1 :] + manifest.read()
                if trailing.strip() != "}":
                    raise ValueError(f"Invalid manifest ending: {path}")
                return
            else:
                raise ValueError(f"Invalid record separator in manifest: {path}")

            if position >= chunk_size:
                buffer = buffer[position:]
                position = 0


def _load_label_list(path: Path) -> list[str]:
    if not path.is_file():
        return []
    labels = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(labels, list) or not all(isinstance(label, str) for label in labels):
        raise ValueError(f"Expected a JSON array of strings in {path}")
    return labels


def _read_official_category_names(dataset_root: Path) -> list[str]:
    candidates = (
        dataset_root / "Anno_coarse" / "list_category_cloth.txt",
        dataset_root / "Anno_fine" / "list_category_cloth.txt",
        dataset_root / "Anno" / "list_category_cloth.txt",
        dataset_root / "list_category_cloth.txt",
    )
    annotation = next((candidate for candidate in candidates if candidate.is_file()), None)
    if annotation is None:
        return []

    names: list[str] = []
    with annotation.open("r", encoding="utf-8") as source:
        for line_number, raw_line in enumerate(source, start=1):
            parts = raw_line.split()
            if not parts:
                continue
            normalized = raw_line.lower().replace("_", " ")
            if line_number == 1 and parts[0].isdigit():
                continue
            if "category name" in normalized or "category type" in normalized:
                continue
            if len(parts) < 2:
                raise ValueError(f"Malformed category annotation at {annotation}:{line_number}")
            names.append(" ".join(parts[:-1]))
    return names


def _resolve_image_path(value: str, dataset_root: Path) -> Path:
    image_path = Path(value)
    if not image_path.is_absolute():
        image_path = dataset_root / image_path
    return Path(os.path.abspath(image_path))


def _image_id(image_path: Path, dataset_root: Path) -> str:
    try:
        relative = image_path.relative_to(dataset_root)
    except ValueError:
        relative = image_path
    return relative.with_suffix("").as_posix().casefold()


def _empty_attribute_count() -> dict[str, int]:
    return {
        "positive": 0,
        "negative": 0,
        "unknown": 0,
        "invalid": 0,
        "missing": 0,
    }


def _count_attribute_value(counts: dict[str, int], value: Any) -> None:
    if value == 1:
        counts["positive"] += 1
    elif value == -1:
        counts["negative"] += 1
    elif value == 0:
        counts["unknown"] += 1
    else:
        counts["invalid"] += 1


def _accumulate_attribute_batch(
    counts: np.ndarray,
    batch: list[list[Any]],
) -> None:
    if not batch:
        return
    values = np.asarray(batch)
    if values.ndim != 2 or values.dtype.kind in "US":
        values = np.asarray(batch, dtype=object)
    if values.ndim == 2:
        counts[0] += np.count_nonzero(values == 1, axis=0)
        counts[1] += np.count_nonzero(values == -1, axis=0)
        counts[2] += np.count_nonzero(values == 0, axis=0)
        counts[3] += np.count_nonzero(
            (values != 1) & (values != -1) & (values != 0),
            axis=0,
        )
    else:
        for row in batch:
            for index, value in enumerate(row):
                if index < counts.shape[1]:
                    if value == 1:
                        counts[0, index] += 1
                    elif value == -1:
                        counts[1, index] += 1
                    elif value == 0:
                        counts[2, index] += 1
                    else:
                        counts[3, index] += 1
    batch.clear()


def _analyze(
    manifest_dir: Path,
    dataset_root: Path,
    rare_category_percent: float,
    low_positive_count: int,
    severe_imbalance_threshold: float,
) -> dict[str, Any]:
    category_labels = _load_label_list(manifest_dir / "category_labels.json")
    attribute_labels = _load_label_list(manifest_dir / "attribute_labels.json")
    official_category_names = _read_official_category_names(dataset_root)

    mapping_matches: bool | None = None
    if official_category_names and category_labels:
        mapping_matches = [
            label.strip().casefold() for label in category_labels
        ] == [label.strip().casefold() for label in official_category_names]
    categories = official_category_names or category_labels
    if not categories:
        raise ValueError("No category labels found in the manifest directory or dataset annotations")
    if not attribute_labels:
        raise ValueError("No attribute labels found in the manifest directory")

    split_stats: dict[str, dict[str, Any]] = {
        split: {
            "samples": 0,
            "images_exist": 0,
            "images_openable": 0,
            "missing_images": 0,
            "unreadable_images": 0,
            "invalid_category_ids": 0,
            "malformed_attribute_vectors": 0,
            "category_counts": [0] * len(categories),
            "attribute_counts": [_empty_attribute_count() for _ in attribute_labels],
        }
        for split in SPLITS
    }
    attribute_count_arrays = {
        split: np.zeros((4, len(attribute_labels)), dtype=np.int64)
        for split in SPLITS
    }
    seen_paths: set[str] = set()
    seen_ids: set[str] = set()
    path_splits: dict[str, set[str]] = {}
    duplicate_path_examples: list[str] = []
    duplicate_id_examples: list[str] = []
    leakage_examples: list[str] = []
    duplicate_path_count = 0
    duplicate_id_count = 0
    leakage_path_count = 0

    manifest_headers: dict[str, dict[str, Any]] = {}
    for split in SPLITS:
        manifest_path = manifest_dir / f"{split}.json"
        if not manifest_path.is_file():
            raise FileNotFoundError(f"Missing {split} manifest: {manifest_path}")
        manifest_headers[split] = _read_manifest_header(manifest_path)
        manifest_root = manifest_headers[split].get("dataset_root")
        record_root = Path(manifest_root).resolve() if manifest_root else dataset_root
        attribute_batch: list[list[Any]] = []

        for record in iter_manifest_records(manifest_path):
            stats = split_stats[split]
            stats["samples"] += 1

            image_value = record.get("image_path")
            if not isinstance(image_value, str) or not image_value:
                stats["missing_images"] += 1
                continue
            image_path = _resolve_image_path(image_value, record_root)
            canonical_path = os.path.normcase(os.path.normpath(str(image_path)))
            image_id = _image_id(image_path, record_root)

            if canonical_path in seen_paths:
                duplicate_path_count += 1
                if len(duplicate_path_examples) < 20:
                    duplicate_path_examples.append(str(image_path))
            else:
                seen_paths.add(canonical_path)
            if image_id in seen_ids:
                duplicate_id_count += 1
                if len(duplicate_id_examples) < 20:
                    duplicate_id_examples.append(image_id)
            else:
                seen_ids.add(image_id)

            prior_splits = path_splits.setdefault(canonical_path, set())
            if prior_splits and split not in prior_splits:
                leakage_path_count += 1
                if len(leakage_examples) < 20:
                    leakage_examples.append(str(image_path))
            prior_splits.add(split)

            try:
                with warnings.catch_warnings():
                    warnings.simplefilter("error", Image.DecompressionBombWarning)
                    with Image.open(image_path) as image:
                        image.verify()
                stats["images_exist"] += 1
                stats["images_openable"] += 1
            except FileNotFoundError:
                stats["missing_images"] += 1
            except (
                UnidentifiedImageError,
                Image.DecompressionBombError,
                Image.DecompressionBombWarning,
                OSError,
                ValueError,
            ):
                if os.path.exists(image_path):
                    stats["images_exist"] += 1
                    stats["unreadable_images"] += 1
                else:
                    stats["missing_images"] += 1

            category_id = record.get("category")
            if (
                isinstance(category_id, int)
                and not isinstance(category_id, bool)
                and 0 <= category_id < len(categories)
            ):
                stats["category_counts"][category_id] += 1
            else:
                stats["invalid_category_ids"] += 1

            values = record.get("attributes")
            if not isinstance(values, list) or len(values) != len(attribute_labels):
                stats["malformed_attribute_vectors"] += 1
                for index, counts in enumerate(stats["attribute_counts"]):
                    if not isinstance(values, list) or index >= len(values):
                        counts["missing"] += 1
                    else:
                        _count_attribute_value(counts, values[index])
            else:
                attribute_batch.append(values)
                if len(attribute_batch) == 256:
                    _accumulate_attribute_batch(attribute_count_arrays[split], attribute_batch)
            if stats["samples"] % 10000 == 0:
                print(
                    f"Analyzed {split}: {stats['samples']:,} records",
                    file=sys.stderr,
                    flush=True,
                )

        _accumulate_attribute_batch(attribute_count_arrays[split], attribute_batch)
        for index, counts in enumerate(split_stats[split]["attribute_counts"]):
            for array_index, label_type in enumerate(
                ("positive", "negative", "unknown", "invalid")
            ):
                counts[label_type] += int(attribute_count_arrays[split][array_index, index])

    total_samples = sum(split_stats[split]["samples"] for split in SPLITS)
    category_rows: list[dict[str, Any]] = []
    for category_index, category_name in enumerate(categories):
        counts = {
            split: split_stats[split]["category_counts"][category_index]
            for split in SPLITS
        }
        percentages = {
            split: (
                100.0 * counts[split] / split_stats[split]["samples"]
                if split_stats[split]["samples"]
                else 0.0
            )
            for split in SPLITS
        }
        total_count = sum(counts.values())
        category_rows.append(
            {
                "category_id": category_index,
                "category": category_name,
                **{f"{split}_count": counts[split] for split in SPLITS},
                **{f"{split}_percent": percentages[split] for split in SPLITS},
                "total_count": total_count,
                "total_percent": 100.0 * total_count / total_samples if total_samples else 0.0,
                "rare_splits": [
                    split
                    for split in SPLITS
                    if split_stats[split]["samples"]
                    and percentages[split] < rare_category_percent
                ],
            }
        )

    attribute_rows: list[dict[str, Any]] = []
    attribute_totals = [_empty_attribute_count() for _ in attribute_labels]
    for split in SPLITS:
        for index, counts in enumerate(split_stats[split]["attribute_counts"]):
            for label_type in attribute_totals[index]:
                attribute_totals[index][label_type] += counts[label_type]

    for attribute_index, attribute_name in enumerate(attribute_labels):
        counts = attribute_totals[attribute_index]
        observed_valid = counts["positive"] + counts["negative"] + counts["unknown"]
        known = counts["positive"] + counts["negative"]
        positive_rate = counts["positive"] / known if known else 0.0
        attribute_row: dict[str, Any] = {
            "attribute_id": attribute_index,
            "attribute": attribute_name,
            "positive": counts["positive"],
            "negative": counts["negative"],
            "unknown": counts["unknown"],
            "invalid": counts["invalid"],
            "missing": counts["missing"],
            "known": known,
            "positive_percent_of_known": 100.0 * positive_rate,
            "unknown_percent_of_valid": (
                100.0 * counts["unknown"] / observed_valid if observed_valid else 0.0
            ),
            "low_positive_count": counts["positive"] < low_positive_count,
            "severely_imbalanced": bool(known)
            and (
                positive_rate < severe_imbalance_threshold
                or positive_rate > 1.0 - severe_imbalance_threshold
            ),
        }
        for split in SPLITS:
            split_counts = split_stats[split]["attribute_counts"][attribute_index]
            split_known = split_counts["positive"] + split_counts["negative"]
            split_samples = split_stats[split]["samples"]
            split_positive = split_counts["positive"]
            split_positive_prevalence = (
                split_positive / split_known if split_known else 0.0
            )
            attribute_row.update(
                {
                    f"{split}_positive": split_positive,
                    f"{split}_negative": split_counts["negative"],
                    f"{split}_unknown": split_counts["unknown"],
                    f"{split}_known": split_known,
                    f"{split}_positive_frequency_percent": (
                        100.0 * split_positive / split_samples if split_samples else 0.0
                    ),
                    f"{split}_positive_prevalence_percent": (
                        100.0 * split_positive_prevalence
                    ),
                }
            )
        train_positive = attribute_row["train_positive"]
        train_negative = attribute_row["train_negative"]
        train_known = train_positive + train_negative
        train_prevalence = train_positive / train_known if train_known else 0.0
        attribute_row.update(
            {
                "no_positive_training_examples": train_positive == 0,
                "train_positive_below_50": train_positive < 50,
                "train_positive_below_100": train_positive < 100,
                "train_positive_below_500": train_positive < 500,
                "train_severely_imbalanced": bool(train_known)
                and (
                    train_prevalence < severe_imbalance_threshold
                    or train_prevalence > 1.0 - severe_imbalance_threshold
                ),
            }
        )
        attribute_rows.append(attribute_row)

    all_attribute_counts = {
        label_type: sum(counts[label_type] for counts in attribute_totals)
        for label_type in ("positive", "negative", "unknown", "invalid", "missing")
    }
    valid_attribute_total = sum(
        all_attribute_counts[label_type]
        for label_type in ("positive", "negative", "unknown")
    )
    category_mapping_issue = mapping_matches is False
    quality_issues = {
        "missing_images": sum(split_stats[split]["missing_images"] for split in SPLITS),
        "unreadable_images": sum(split_stats[split]["unreadable_images"] for split in SPLITS),
        "invalid_category_ids": sum(split_stats[split]["invalid_category_ids"] for split in SPLITS),
        "malformed_attribute_vectors": sum(
            split_stats[split]["malformed_attribute_vectors"] for split in SPLITS
        ),
        "invalid_attribute_labels": all_attribute_counts["invalid"],
        "missing_attribute_labels": all_attribute_counts["missing"],
        "duplicate_image_paths": duplicate_path_count,
        "duplicate_image_ids": duplicate_id_count,
        "cross_split_leakage_paths": leakage_path_count,
        "category_label_mapping_mismatch": category_mapping_issue,
    }
    categories_without_training_samples = [
        row["category"] for row in category_rows if row["train_count"] == 0
    ]
    category_training_scope = build_category_training_scope(
        categories,
        [row["train_count"] for row in category_rows],
    )
    supported_categories = category_training_scope["supported_categories"]
    supported_category_names = {
        category["name"] for category in supported_categories
    }
    supported_scope_missing_validation = [
        row["category"]
        for row in category_rows
        if row["category"] in supported_category_names and row["val_count"] == 0
    ]
    supported_scope_missing_test = [
        row["category"]
        for row in category_rows
        if row["category"] in supported_category_names and row["test_count"] == 0
    ]
    supported_scope_integrity_issues = [
        name
        for name, value in quality_issues.items()
        if value is True or (isinstance(value, int) and value > 0)
    ]
    supported_scope_readiness = {
        "ready": (
            not supported_scope_missing_validation
            and not supported_scope_missing_test
            and not supported_scope_integrity_issues
        ),
        "supported_category_count": len(supported_categories),
        "categories_missing_validation_examples": supported_scope_missing_validation,
        "categories_missing_test_examples": supported_scope_missing_test,
        "integrity_issues": supported_scope_integrity_issues,
    }
    zero_sample_categories = [
        row["category"] for row in category_rows if row["total_count"] == 0
    ]
    blockers = [
        f"{name}: {value}"
        for name, value in quality_issues.items()
        if value is True or (isinstance(value, int) and value > 0)
    ]
    if categories_without_training_samples:
        blockers.append(
            "categories_without_training_samples: "
            f"{len(categories_without_training_samples)}"
        )
    rare_categories = [
        row for row in category_rows if row["rare_splits"]
    ]
    low_positive_attributes = [
        row for row in attribute_rows if row["low_positive_count"]
    ]
    severe_attributes = [
        row for row in attribute_rows if row["severely_imbalanced"]
    ]
    no_positive_training_attributes = [
        row["attribute"]
        for row in attribute_rows
        if row["no_positive_training_examples"]
    ]
    low_positive_training_attributes = {
        str(threshold): [
            row["attribute"]
            for row in attribute_rows
            if row[f"train_positive_below_{threshold}"]
        ]
        for threshold in (50, 100, 500)
    }
    severely_imbalanced_training_attributes = [
        row["attribute"]
        for row in attribute_rows
        if row["train_severely_imbalanced"]
    ]
    test_positive_below_50_attributes = [
        row["attribute"] for row in attribute_rows if row["test_positive"] < 50
    ]
    test_no_positive_attributes = [
        row["attribute"] for row in attribute_rows if row["test_positive"] == 0
    ]
    unknown_percent = (
        100.0 * all_attribute_counts["unknown"] / valid_attribute_total
        if valid_attribute_total
        else 0.0
    )

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "dataset_root": str(dataset_root.resolve()),
        "manifest_dir": str(manifest_dir.resolve()),
        "total_samples": total_samples,
        "definitions": {
            "category_ids": "Zero-based indices into the official category annotation order.",
            "attribute_labels": "1 is positive, -1 is negative, and 0 is unknown; unknown labels are excluded from known-label counts.",
            "image_id": "Normalized image path relative to the manifest dataset_root, without its file suffix.",
            "rare_category_threshold_percent": rare_category_percent,
            "low_positive_count_threshold": low_positive_count,
            "severe_attribute_imbalance_threshold": severe_imbalance_threshold,
            "image_validation": "Each image is opened and verified individually; pixel data is not loaded into memory.",
        },
        "label_mapping": {
            "category_count": len(categories),
            "attribute_count": len(attribute_labels),
            "category_labels_source": (
                "official category annotation" if official_category_names else "category_labels.json"
            ),
            "category_label_mapping_matches_official": mapping_matches,
            "category_label_mapping_warning": (
                "category_labels.json differs from official category names; training/inference label display must be corrected."
                if category_mapping_issue
                else None
            ),
        },
        "split_summary": {
            split: {
                "samples": split_stats[split]["samples"],
                "images_exist": split_stats[split]["images_exist"],
                "images_openable": split_stats[split]["images_openable"],
                "missing_images": split_stats[split]["missing_images"],
                "unreadable_images": split_stats[split]["unreadable_images"],
                "invalid_category_ids": split_stats[split]["invalid_category_ids"],
                "malformed_attribute_vectors": split_stats[split]["malformed_attribute_vectors"],
            }
            for split in SPLITS
        },
        "category_distribution": category_rows,
        "category_coverage": {
            "categories_without_training_samples": categories_without_training_samples,
            "categories_without_training_sample_count": len(
                categories_without_training_samples
            ),
            "zero_sample_category_count": len(zero_sample_categories),
            "zero_sample_categories": zero_sample_categories,
        },
        "category_training_scope": category_training_scope,
        "supported_scope_readiness": supported_scope_readiness,
        "attribute_distribution": attribute_rows,
        "attribute_trainability": {
            "thresholds_are_strictly_fewer_than": [50, 100, 500],
            "no_positive_training_count": len(no_positive_training_attributes),
            "no_positive_training_attributes": no_positive_training_attributes,
            "below_positive_threshold_counts": {
                threshold: len(names)
                for threshold, names in low_positive_training_attributes.items()
            },
            "below_positive_threshold_attributes": low_positive_training_attributes,
            "severely_imbalanced_training_count": len(
                severely_imbalanced_training_attributes
            ),
            "severely_imbalanced_training_attributes": (
                severely_imbalanced_training_attributes
            ),
            "test_positive_support_threshold": 50,
            "test_attributes_below_positive_threshold_count": len(
                test_positive_below_50_attributes
            ),
            "test_attributes_below_positive_threshold": (
                test_positive_below_50_attributes
            ),
            "test_attributes_with_no_positive_count": len(
                test_no_positive_attributes
            ),
            "test_attributes_with_no_positive": test_no_positive_attributes,
            "positive_frequency_definition": (
                "Positive count divided by all records in that split."
            ),
            "positive_prevalence_definition": (
                "Positive count divided by known positive plus negative labels."
            ),
            "recommended_policy": {
                "retain_all_official_attributes": True,
                "unknown_label_handling": (
                    "Keep 0 as unknown and mask it from attribute loss and metrics."
                ),
                "imbalance_handling": (
                    "Use per-attribute positive weights computed from training positives "
                    "and negatives only; cap extreme weights and use weight 1 when no "
                    "training positives exist. Keep all attributes in the output head."
                ),
                "split_policy": (
                    "Do not oversample validation or test and do not use test statistics "
                    "to choose weights or thresholds."
                ),
                "zero_positive_policy": (
                    "Retain the attribute, flag it as not learnable from this training "
                    "split, and report test metrics with its positive support."
                ),
            },
        },
        "attribute_label_totals": {
            **all_attribute_counts,
            "valid_label_total": valid_attribute_total,
            "unknown_percent": unknown_percent,
        },
        "data_quality": {
            **quality_issues,
            "duplicate_image_path_examples": duplicate_path_examples,
            "duplicate_image_id_examples": duplicate_id_examples,
            "cross_split_leakage_examples": leakage_examples,
        },
        "imbalance": {
            "rare_category_count": len(rare_categories),
            "rare_categories": [
                {
                    "category": row["category"],
                    "total_count": row["total_count"],
                    "rare_splits": row["rare_splits"],
                }
                for row in rare_categories
            ],
            "low_positive_attribute_count": len(low_positive_attributes),
            "low_positive_attributes": [
                {
                    "attribute": row["attribute"],
                    "positive": row["positive"],
                    "negative": row["negative"],
                    "unknown": row["unknown"],
                }
                for row in low_positive_attributes
            ],
            "severely_imbalanced_attribute_count": len(severe_attributes),
            "severely_imbalanced_attributes": [
                {
                    "attribute": row["attribute"],
                    "positive_percent_of_known": row["positive_percent_of_known"],
                }
                for row in severe_attributes
            ],
        },
        "training_readiness": {
            "ready": not blockers,
            "blockers": blockers,
            "imbalance_is_reported_but_not_automatically_a_blocker": True,
        },
    }


def _write_reports(analysis: dict[str, Any], output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "dataset_analysis.json").write_text(
        json.dumps(analysis, indent=2),
        encoding="utf-8",
    )
    (output_dir / "category_training_scope.json").write_text(
        json.dumps(analysis["category_training_scope"], indent=2),
        encoding="utf-8",
    )

    with (output_dir / "category_distribution.csv").open(
        "w", newline="", encoding="utf-8"
    ) as output:
        rows = analysis["category_distribution"]
        writer = csv.DictWriter(output, fieldnames=list(rows[0].keys()) if rows else ["category"])
        writer.writeheader()
        writer.writerows(rows)

    with (output_dir / "attribute_distribution.csv").open(
        "w", newline="", encoding="utf-8"
    ) as output:
        rows = analysis["attribute_distribution"]
        writer = csv.DictWriter(output, fieldnames=list(rows[0].keys()) if rows else ["attribute"])
        writer.writeheader()
        writer.writerows(rows)

    lines = [
        "# DeepFashion Dataset Readiness Report",
        "",
        f"- **Training readiness:** {'READY' if analysis['training_readiness']['ready'] else 'NOT READY'}",
        f"- **Total records:** {analysis['total_samples']:,}",
        f"- **Dataset root:** `{analysis['dataset_root']}`",
        f"- **Category labels:** {analysis['label_mapping']['category_count']}",
        f"- **Supported training categories:** "
        f"{analysis['category_training_scope']['supported_category_count']}",
        f"- **Supported-scope split/data readiness:** "
        f"{'READY' if analysis['supported_scope_readiness']['ready'] else 'NOT READY'}",
        f"- **Attribute labels:** {analysis['label_mapping']['attribute_count']}",
        f"- **Unknown attribute labels:** {analysis['attribute_label_totals']['unknown']:,} "
        f"({analysis['attribute_label_totals']['unknown_percent']:.2f}% of valid labels)",
        "",
        "## Split and Image Validation",
        "",
        "| Split | Samples | Existing | Openable | Missing | Unreadable |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for split, stats in analysis["split_summary"].items():
        lines.append(
            f"| {split} | {stats['samples']:,} | {stats['images_exist']:,} | "
            f"{stats['images_openable']:,} | {stats['missing_images']:,} | "
            f"{stats['unreadable_images']:,} |"
        )

    lines.extend(
        [
            "",
            "## Category Distribution",
            "",
            f"- Categories with no training samples: "
            f"{analysis['category_coverage']['categories_without_training_sample_count']}"
            + (
                f" ({', '.join(analysis['category_coverage']['categories_without_training_samples'])})"
                if analysis["category_coverage"]["categories_without_training_samples"]
                else ""
            ),
            f"- Categories with no samples in any split: "
            f"{analysis['category_coverage']['zero_sample_category_count']}"
            + (
                f" ({', '.join(analysis['category_coverage']['zero_sample_categories'])})"
                if analysis["category_coverage"]["zero_sample_categories"]
                else ""
            ),
            f"Rare categories use the configured threshold of "
            f"{analysis['definitions']['rare_category_threshold_percent']:.2f}% of a split.",
            "",
            "| Category | Total | Total % | Train | Validation | Test |",
            "|---|---:|---:|---:|---:|---:|",
        ]
    )
    for row in sorted(analysis["category_distribution"], key=lambda item: item["total_count"]):
        lines.append(
            f"| {row['category']} | {row['total_count']:,} | {row['total_percent']:.3f}% | "
            f"{row['train_count']:,} | {row['val_count']:,} | {row['test_count']:,} |"
        )

    lines.extend(
        [
            "",
            "## Attribute Imbalance",
            "",
            f"Low-positive attributes have fewer than "
            f"{analysis['definitions']['low_positive_count_threshold']} positive samples. "
            f"Severe imbalance uses a known-label positive rate below "
            f"{100 * analysis['definitions']['severe_attribute_imbalance_threshold']:.1f}% "
            "or above its complement.",
            "",
            f"- Low-positive attributes: {analysis['imbalance']['low_positive_attribute_count']}",
            f"- Severely imbalanced attributes: {analysis['imbalance']['severely_imbalanced_attribute_count']}",
            "",
            "| Attribute | Positive | Negative | Unknown | Positive % of known |",
            "|---|---:|---:|---:|---:|",
        ]
    )
    for row in sorted(
        analysis["attribute_distribution"],
        key=lambda item: (item["positive"], item["attribute"]),
    )[:30]:
        lines.append(
            f"| {row['attribute']} | {row['positive']:,} | {row['negative']:,} | "
            f"{row['unknown']:,} | {row['positive_percent_of_known']:.3f}% |"
        )

    lines.extend(["", "## Data Quality and Readiness", ""])
    for name, value in analysis["data_quality"].items():
        if not name.endswith("_examples"):
            lines.append(f"- **{name}:** {value}")
    if analysis["training_readiness"]["blockers"]:
        lines.extend(["", "Blockers:"])
        lines.extend(f"- {blocker}" for blocker in analysis["training_readiness"]["blockers"])
    if analysis["label_mapping"]["category_label_mapping_warning"]:
        lines.extend(
            [
                "",
                f"**Category label warning:** {analysis['label_mapping']['category_label_mapping_warning']}",
            ]
        )
    lines.extend(
        [
            "",
            "This is a data-quality/readiness analysis only. It does not train a model or report predictive performance.",
            "",
        ]
    )
    (output_dir / "dataset_readiness_report.md").write_text(
        "\n".join(lines),
        encoding="utf-8",
    )
    _write_classification_training_plan(analysis, output_dir)


def _write_classification_training_plan(
    analysis: dict[str, Any],
    output_dir: Path,
) -> None:
    scope = analysis["category_training_scope"]
    trainability = analysis["attribute_trainability"]
    lines = [
        "# DeepFashion Classification Training Plan",
        "",
        "Preparation and recommendations only; no model training was run.",
        "",
        "## Category scope",
        "",
        f"- Official taxonomy retained: {scope['official_category_count']} categories.",
        f"- Supported training classes: {scope['supported_category_count']}.",
        f"- Supported-scope train/validation/test data readiness: "
        f"{'READY' if analysis['supported_scope_readiness']['ready'] else 'NOT READY'}.",
        f"- Unsupported categories retained in metadata: "
        f"{', '.join(item['name'] for item in scope['unsupported_categories']) or 'none'}.",
        "- Official IDs are one-based; manifest IDs are zero-based; model output indices "
        "are contiguous and include supported classes only.",
        "",
        "The generated `category_training_scope.json` contains the forward and reverse "
        "mappings. Inference must resolve model indices through this metadata; unsupported "
        "official categories are not valid classifier outputs.",
        "",
        "## Attribute trainability",
        "",
        f"- Attributes with no positive training examples: "
        f"{trainability['no_positive_training_count']}.",
        f"- Attributes with fewer than 50 / 100 / 500 positive training examples: "
        + " / ".join(
            str(trainability["below_positive_threshold_counts"][str(threshold)])
            for threshold in (50, 100, 500)
        )
        + ".",
        f"- Severely imbalanced attributes in train: "
        f"{trainability['severely_imbalanced_training_count']}.",
        f"- Test attributes with fewer than 50 positives: "
        f"{trainability['test_attributes_below_positive_threshold_count']}; "
        f"with no positive test examples: "
        f"{trainability['test_attributes_with_no_positive_count']}.",
        "- Per-attribute counts, frequency, prevalence, and split distributions are in "
        "`attribute_distribution.csv` and `dataset_analysis.json`.",
        "",
        "### Recommended attribute policy",
        "",
        "- Retain all 1,000 official attributes; do not rewrite or drop labels.",
        "- Interpret 1 as positive, -1 as negative, and 0 as unknown. Mask unknowns from "
        "the attribute loss and all evaluation metrics.",
        "- Compute per-attribute positive weights from train only, cap extreme weights, "
        "and use neutral weight 1 for attributes with zero training positives.",
        "- Keep zero-positive and rare attributes in the head, but flag them as weakly or "
        "not trainable and disclose their test positive support.",
        "- Do not resample validation/test or tune thresholds on the test split.",
        "",
        "## Backbone recommendation",
        "",
        "| Backbone | TorchVision parameters | Approx. FP32 weights (MiB) | Assessment |",
        "|---|---:|---:|---|",
        "| MobileNetV3-Large | 5,483,032 | 20.9 | Primary: efficient, suitable for 6 GB VRAM at 224 px, and strong capacity for two heads. |",
        "| EfficientNet-B0 | 5,288,548 | 20.2 | Close lightweight alternative; similar parameter footprint. |",
        "| ResNet50 | 25,557,032 | 97.5 | Heavier baseline; use only if quality gains justify more activation memory and lower batch size. |",
        "",
        "Parameter counts are for the unmodified pretrained backbones; activation memory and "
        "throughput have not been benchmarked on this machine.",
        "",
        "Use one shared pretrained backbone and separate linear heads: MobileNetV3-Large "
        "features (960) to a 46-logit category head and a 1,000-logit attribute head. "
        "Train category with multiclass cross-entropy and attributes with masked "
        "BCE-with-logits; keep the two losses separately measurable and weighted.",
        "",
        "## Suggested initial configuration",
        "",
        "| Setting | Recommendation |",
        "|---|---|",
        "| Image resolution | 224 × 224 |",
        "| Batch size | 16; reduce to 8 if peak VRAM approaches 6 GB |",
        "| Optimizer | AdamW |",
        "| Learning rate | 1e-3 for heads while backbone is frozen; 1e-4 for fine-tuning, preferably a lower separate backbone rate |",
        "| Scheduler | ReduceLROnPlateau on validation loss, factor 0.5, patience 2 |",
        "| Weight decay | 1e-4 |",
        "| Epochs | Up to 30 |",
        "| Early stopping | Patience 5 on validation composite score |",
        "| Checkpointing | Save best validation checkpoint and last checkpoint; never select by test metrics |",
        "| Mixed precision | CUDA autocast FP16 with GradScaler; retain FP32 master weights |",
        "| Category imbalance | Inverse-square-root train-frequency weights, normalized and capped |",
        "| Attribute imbalance | Train-only per-attribute positive weights, capped (initial cap 20); neutral weight for zero-positive attributes |",
        "| Reproducibility | Seed 42 for Python, NumPy, Torch and workers; deterministic cuDNN for repeatable runs |",
        "",
        "These are initial recommendations, not measured optima. Confirm peak VRAM and "
        "validation behavior before increasing batch size or changing weights.",
        "",
        "## Evaluation protocol",
        "",
        "- **Category:** accuracy, macro precision/recall/F1 over all 46 supported classes, "
        "per-class precision/recall/F1/support, and a 46 × 46 confusion matrix. Keep all "
        "four unsupported official categories in scope metadata and report that they have "
        "no test examples and no model outputs.",
        "- **Attributes:** known-label micro F1 and macro F1 (average per-attribute scores), "
        "per-attribute precision/recall/F1 and positive/negative/unknown support. Report "
        "attributes with fewer than 50 test positives as low-support.",
        "- **Mean average precision:** compute per attribute over known labels only when "
        "both positive and negative test examples exist; report the number of eligible "
        "attributes and list those excluded for missing class support.",
        "- Use the test split once for final reporting; do not tune thresholds or training "
        "weights from test results.",
        "",
    ]
    (output_dir / "classification_training_plan.md").write_text(
        "\n".join(lines),
        encoding="utf-8",
    )


def analyze_dataset(
    manifest_dir: str | Path,
    dataset_root: str | Path,
    output_dir: str | Path,
    rare_category_percent: float = 1.0,
    low_positive_count: int = 100,
    severe_imbalance_threshold: float = 0.05,
) -> dict[str, Any]:
    manifest_path = Path(manifest_dir).expanduser().resolve()
    root = Path(dataset_root).expanduser().resolve()
    analysis = _analyze(
        manifest_path,
        root,
        rare_category_percent,
        low_positive_count,
        severe_imbalance_threshold,
    )
    _write_reports(analysis, Path(output_dir).expanduser().resolve())
    return analysis


def main() -> None:
    parser = argparse.ArgumentParser(description="Analyze prepared DeepFashion manifests")
    parser.add_argument("--manifest-dir", default="./data/processed/deepfashion")
    parser.add_argument("--dataset-root", default="./data/raw/deepfashion")
    parser.add_argument("--output-dir", default="./data/processed/deepfashion/analysis")
    parser.add_argument("--rare-category-percent", type=float, default=1.0)
    parser.add_argument("--low-positive-count", type=int, default=100)
    parser.add_argument("--severe-imbalance-threshold", type=float, default=0.05)
    args = parser.parse_args()

    analysis = analyze_dataset(
        args.manifest_dir,
        args.dataset_root,
        args.output_dir,
        args.rare_category_percent,
        args.low_positive_count,
        args.severe_imbalance_threshold,
    )
    print(
        json.dumps(
            {
                "ready": analysis["training_readiness"]["ready"],
                "supported_scope_ready": analysis["supported_scope_readiness"]["ready"],
                "total_samples": analysis["total_samples"],
                "split_summary": analysis["split_summary"],
                "unknown_percent": analysis["attribute_label_totals"]["unknown_percent"],
                "blockers": analysis["training_readiness"]["blockers"],
                "output_dir": str(Path(args.output_dir).resolve()),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
