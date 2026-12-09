from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import tempfile
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path
import sys
from typing import Any

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.deepfashion import (
    find_annotation_file,
    find_image_root,
    parse_attribute_image_labels_compact,
    parse_attribute_names,
    parse_bboxes,
    parse_category_image_labels,
    parse_category_names,
    parse_partition,
    resolve_image_path,
)


REQUIRED_ANNOTATIONS = (
    "list_category_cloth.txt",
    "list_category_img.txt",
    "list_attr_cloth.txt",
    "list_attr_img.txt",
    "list_eval_partition.txt",
)
GENERATED_OUTPUTS = (
    "train.json",
    "val.json",
    "test.json",
    "category_labels.json",
    "attribute_labels.json",
    "preparation_report.json",
)


def _save_report(output: Path, report: dict[str, Any]) -> None:
    output.mkdir(parents=True, exist_ok=True)
    (output / "preparation_report.json").write_text(
        json.dumps(report, indent=2),
        encoding="utf-8",
    )


def _identify_physical_image_groups(
    partitions: dict[str, str],
    image_root: Path,
) -> list[dict[str, Any]]:
    groups_by_normalized_path: dict[str, list[dict[str, Any]]] = {}
    groups: list[dict[str, Any]] = []
    for image_path in partitions:
        resolved = resolve_image_path(image_root, image_path)
        if not resolved.is_file():
            continue
        normalized_path = os.path.normcase(os.path.normpath(str(resolved)))
        candidates = groups_by_normalized_path.setdefault(normalized_path, [])
        group = None
        for candidate in candidates:
            try:
                same_file = os.path.samefile(resolved, candidate["representative"])
            except OSError:
                same_file = False
            if same_file:
                group = candidate
                break
        if group is None:
            group = {"representative": resolved, "paths": []}
            candidates.append(group)
            groups.append(group)
        group["paths"].append(image_path)
    return groups


def _describe_record(
    image_path: str,
    partitions: dict[str, str],
    category_labels: dict[str, int],
    category_names: list[str],
    attribute_labels: dict[str, bytes],
) -> dict[str, Any]:
    category_id = category_labels.get(image_path)
    encoded_attributes = attribute_labels.get(image_path)
    return {
        "record_id": f"{partitions[image_path]}:{image_path}",
        "image_path": image_path,
        "split": partitions[image_path],
        "category_id": category_id,
        "category_name": (
            category_names[category_id - 1]
            if category_id is not None and 1 <= category_id <= len(category_names)
            else None
        ),
        "attribute_vector_sha256": (
            hashlib.sha256(encoded_attributes).hexdigest()
            if encoded_attributes is not None
            else None
        ),
        "attribute_label_counts": (
            {
                "positive": encoded_attributes.count(2),
                "negative": encoded_attributes.count(0),
                "unknown": encoded_attributes.count(1),
            }
            if encoded_attributes is not None
            else None
        ),
    }


def _resolve_physical_image_duplicates(
    partitions: dict[str, str],
    image_root: Path,
    category_labels: dict[str, int],
    category_names: list[str],
    attribute_labels: dict[str, bytes],
    bboxes: dict[str, tuple[int, int, int, int]],
) -> tuple[set[str], set[str], dict[str, Any]]:
    duplicates_to_skip: set[str] = set()
    ambiguous_paths: set[str] = set()
    duplicate_groups = 0
    duplicate_occurrences = 0
    ambiguous_groups: list[dict[str, Any]] = []
    deduplicated_record_ids: list[str] = []

    for group in _identify_physical_image_groups(partitions, image_root):
        paths = group["paths"]
        if len(paths) < 2:
            continue
        duplicate_groups += 1
        duplicate_occurrences += len(paths) - 1
        signatures = [
            (
                category_labels.get(path),
                attribute_labels.get(path),
                bboxes.get(path),
            )
            for path in paths
        ]
        if all(signature == signatures[0] for signature in signatures[1:]):
            duplicates_to_skip.update(paths[1:])
            deduplicated_record_ids.extend(
                f"{partitions[path]}:{path}" for path in paths[1:]
            )
            continue

        ambiguous_paths.update(paths)
        conflict_fields: list[str] = []
        if len({category_labels.get(path) for path in paths}) > 1:
            conflict_fields.append("category")
        if len({attribute_labels.get(path) for path in paths}) > 1:
            conflict_fields.append("attribute_vector")
        if len({bboxes.get(path) for path in paths}) > 1:
            conflict_fields.append("bounding_box")
        if len({partitions[path] for path in paths}) > 1:
            conflict_fields.append("official_split")
        ambiguous_groups.append(
            {
                "physical_image_path": str(group["representative"]),
                "conflict_fields": conflict_fields,
                "records": [
                    _describe_record(
                        path,
                        partitions,
                        category_labels,
                        category_names,
                        attribute_labels,
                    )
                    for path in paths
                ],
            }
        )

    resolution = {
        "physical_image_groups": duplicate_groups,
        "duplicate_occurrences": duplicate_occurrences,
        "deduplicated_record_ids": deduplicated_record_ids,
        "ambiguous_groups_excluded": len(ambiguous_groups),
        "ambiguous_records_excluded": len(ambiguous_paths),
        "ambiguous_groups": ambiguous_groups,
        "policy": (
            "Identical duplicate annotations retain the first official partition entry. "
            "When records for one physical image disagree on labels or bounding boxes, "
            "all affected entries are excluded and listed rather than choosing a label."
        ),
    }
    return duplicates_to_skip, ambiguous_paths, resolution


def _write_staged_manifests(
    staging_dir: Path,
    root: Path,
    partitions: dict[str, str],
    category_names: list[str],
    attribute_names: list[str],
    category_labels: dict[str, int],
    attribute_labels: dict[str, bytes],
    bboxes: dict[str, tuple[int, int, int, int]],
    image_root: Path,
    duplicate_paths: set[str],
    ambiguous_paths: set[str],
    report: dict[str, Any],
) -> None:
    with ExitStack() as stack:
        manifest_files = {}
        for split_name in ("train", "val", "test"):
            manifest_file = stack.enter_context(
                (staging_dir / f"{split_name}.json").open("w", encoding="utf-8")
            )
            manifest_file.write(
                json.dumps({"dataset_root": str(root), "split": split_name})
                .rstrip("}")
                + ',"records":['
            )
            manifest_files[split_name] = manifest_file

        for image_path, split in partitions.items():
            reasons: list[str] = []
            if image_path in ambiguous_paths:
                reasons.append("ambiguous_duplicate_image")
            elif image_path in duplicate_paths:
                reasons.append("duplicate_physical_image")
            if image_path not in category_labels:
                reasons.append("missing_category_label")
            if image_path not in attribute_labels:
                reasons.append("missing_attribute_label")

            resolved = resolve_image_path(image_root, image_path)
            if not resolved.is_file():
                reasons.append("missing_image")

            category_label = category_labels.get(image_path)
            if category_label is not None and not 1 <= category_label <= len(category_names):
                reasons.append("invalid_category_id")

            encoded_attributes = attribute_labels.get(image_path)
            if (
                encoded_attributes is not None
                and len(encoded_attributes) != len(attribute_names)
            ):
                reasons.append("incorrect_attribute_vector_length")

            if reasons:
                for reason in reasons:
                    report["skipped_counts"][reason] += 1
                continue

            manifest_file = manifest_files[split]
            if report["accepted_counts"][split]:
                manifest_file.write(",")
            record = {
                "image_path": str(resolved),
                "category": category_label - 1,
                "attributes": [value - 1 for value in encoded_attributes],
                "bbox": list(bboxes[image_path]) if image_path in bboxes else None,
            }
            json.dump(record, manifest_file, separators=(",", ":"))
            report["accepted_counts"][split] += 1

        for split_name, manifest_file in manifest_files.items():
            manifest_file.write("]}\n")
            report["split_counts"][split_name] = report["accepted_counts"][split_name]

    report["accepted_count"] = sum(report["accepted_counts"].values())
    report["category_count"] = len(category_names)
    report["attribute_count"] = len(attribute_names)
    _save_report(staging_dir, report)
    (staging_dir / "category_labels.json").write_text(
        json.dumps(category_names, indent=2),
        encoding="utf-8",
    )
    (staging_dir / "attribute_labels.json").write_text(
        json.dumps(attribute_names, indent=2),
        encoding="utf-8",
    )


def _install_staged_outputs(staging_dir: Path, output_dir: Path, report: dict[str, Any]) -> None:
    existing_outputs = [
        name for name in GENERATED_OUTPUTS if (output_dir / name).is_file()
    ]
    if existing_outputs:
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        backup_dir = output_dir / "backups" / timestamp
        backup_dir.mkdir(parents=True, exist_ok=False)
        for name in existing_outputs:
            shutil.copy2(output_dir / name, backup_dir / name)
            if (backup_dir / name).stat().st_size != (output_dir / name).stat().st_size:
                raise OSError(f"Backup size verification failed for {name}")
        report["backup_dir"] = str(backup_dir)
        _save_report(staging_dir, report)
    else:
        report["backup_dir"] = None
        _save_report(staging_dir, report)

    for name in GENERATED_OUTPUTS:
        os.replace(staging_dir / name, output_dir / name)


def write_split_manifests(dataset_root: str, output_dir: str) -> dict[str, Any]:
    root = Path(dataset_root).expanduser().resolve()
    output = Path(output_dir).expanduser().resolve()
    output.mkdir(parents=True, exist_ok=True)

    annotation_files = {
        name: find_annotation_file(root, name)
        for name in REQUIRED_ANNOTATIONS
    }
    missing_annotations = [
        name for name, path in annotation_files.items() if path is None
    ]
    report: dict[str, Any] = {
        "dataset_root": str(root),
        "accepted_count": 0,
        "accepted_counts": {"train": 0, "val": 0, "test": 0},
        "split_counts": {"train": 0, "val": 0, "test": 0},
        "skipped_counts": {
            "missing_category_label": 0,
            "missing_attribute_label": 0,
            "missing_image": 0,
            "invalid_category_id": 0,
            "incorrect_attribute_vector_length": 0,
            "duplicate_physical_image": 0,
            "ambiguous_duplicate_image": 0,
        },
        "duplicate_counts": {
            "category_image": 0,
            "attribute_image": 0,
            "partition": 0,
            "bounding_box": 0,
            "physical_image_groups": 0,
            "duplicate_occurrences": 0,
            "deduplicated_records": 0,
            "ambiguous_groups_excluded": 0,
        },
        "malformed_annotation_count": 0,
        "malformed_annotations": [],
        "missing_required_annotations": missing_annotations,
    }

    if missing_annotations:
        _save_report(output, report)
        raise RuntimeError(
            "Missing required DeepFashion annotations: "
            + ", ".join(missing_annotations)
            + f". Details saved to {output / 'preparation_report.json'}"
        )

    category_names, category_errors = parse_category_names(
        annotation_files["list_category_cloth.txt"]
    )
    attribute_names, _, attribute_errors = parse_attribute_names(
        annotation_files["list_attr_cloth.txt"]
    )
    category_labels, category_errors_img, category_duplicates = (
        parse_category_image_labels(annotation_files["list_category_img.txt"])
    )
    attribute_labels, attribute_errors_img, attribute_duplicates = (
        parse_attribute_image_labels_compact(annotation_files["list_attr_img.txt"])
    )
    partitions, partition_errors, partition_duplicates = parse_partition(
        annotation_files["list_eval_partition.txt"]
    )

    bbox_file = find_annotation_file(root, "list_bbox.txt")
    bboxes: dict[str, tuple[int, int, int, int]] = {}
    bbox_errors: list[str] = []
    bbox_duplicates: list[str] = []
    if bbox_file is not None:
        bboxes, bbox_errors, bbox_duplicates = parse_bboxes(bbox_file)

    annotation_errors = (
        category_errors
        + attribute_errors
        + category_errors_img
        + attribute_errors_img
        + partition_errors
        + bbox_errors
    )
    report["malformed_annotation_count"] = len(annotation_errors)
    report["malformed_annotations"] = annotation_errors
    report["duplicate_counts"] = {
        "category_image": len(category_duplicates),
        "attribute_image": len(attribute_duplicates),
        "partition": len(partition_duplicates),
        "bounding_box": len(bbox_duplicates),
    }
    if annotation_errors:
        _save_report(output, report)
        raise RuntimeError(
            f"Malformed DeepFashion annotations: {len(annotation_errors)} issue(s). "
            f"Details saved to {output / 'preparation_report.json'}"
        )

    image_root = find_image_root(root)
    if image_root is None:
        report["malformed_annotations"].append("No DeepFashion image directory found")
        report["malformed_annotation_count"] += 1
        _save_report(output, report)
        raise RuntimeError(
            f"No DeepFashion image directory found. Details saved to "
            f"{output / 'preparation_report.json'}"
        )

    duplicate_paths, ambiguous_paths, duplicate_resolution = (
        _resolve_physical_image_duplicates(
            partitions,
            image_root,
            category_labels,
            category_names,
            attribute_labels,
            bboxes,
        )
    )
    report["duplicate_resolution"] = duplicate_resolution
    report["duplicate_counts"].update(
        {
            "physical_image_groups": duplicate_resolution["physical_image_groups"],
            "duplicate_occurrences": duplicate_resolution["duplicate_occurrences"],
            "deduplicated_records": len(
                duplicate_resolution["deduplicated_record_ids"]
            ),
            "ambiguous_groups_excluded": duplicate_resolution[
                "ambiguous_groups_excluded"
            ],
        }
    )
    with tempfile.TemporaryDirectory(
        prefix=f".{output.name}-prepare-",
        dir=output.parent,
    ) as staging_name:
        staging_dir = Path(staging_name)
        _write_staged_manifests(
            staging_dir,
            root,
            partitions,
            category_names,
            attribute_names,
            category_labels,
            attribute_labels,
            bboxes,
            image_root,
            duplicate_paths,
            ambiguous_paths,
            report,
        )
        _install_staged_outputs(staging_dir, output, report)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepare official DeepFashion manifests")
    parser.add_argument("--dataset-root", default="./data/raw/deepfashion")
    parser.add_argument("--output-dir", default="./data/splits")
    args = parser.parse_args()
    summary = write_split_manifests(args.dataset_root, args.output_dir)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
