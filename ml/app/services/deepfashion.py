from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator


@dataclass
class DatasetInspectionReport:
    dataset_root: str
    required_files: dict[str, bool]
    category_names: list[str] = field(default_factory=list)
    attribute_names: list[str] = field(default_factory=list)
    attribute_types: list[str] = field(default_factory=list)
    split_image_counts: dict[str, int] = field(default_factory=dict)
    category_image_counts: dict[str, int] = field(default_factory=dict)
    attribute_label_distribution: dict[str, dict[str, int]] = field(default_factory=dict)
    missing_images: list[str] = field(default_factory=list)
    malformed_annotations: list[str] = field(default_factory=list)
    duplicate_entries: list[str] = field(default_factory=list)
    corrupt_images: list[str] = field(default_factory=list)
    image_count: int = 0


def find_dataset_root(configured_root: str) -> Path:
    return Path(configured_root).expanduser().resolve()


def find_annotation_file(root: Path, name: str) -> Path | None:
    if name == "list_eval_partition.txt":
        directories = ("Eval", "Anno_coarse", "Anno_fine", "Anno")
    else:
        directories = ("Anno_coarse", "Anno_fine", "Anno", "Eval")
    candidates = tuple(root / directory / name for directory in directories) + (
        root / name,
    )
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def find_image_root(root: Path) -> Path | None:
    candidates = (root / "img", root / "Img", root / "images", root)
    for candidate in candidates:
        if candidate.is_dir():
            return candidate
    return None


def _annotation_records(
    path: Path,
    header_markers: tuple[str, ...],
) -> Iterator[tuple[int, str]]:
    first_nonempty = True
    with path.open(encoding="utf-8") as annotation_file:
        for line_number, raw_line in enumerate(annotation_file, start=1):
            line = raw_line.strip()
            if not line:
                continue
            if first_nonempty:
                first_nonempty = False
                if line.isdigit():
                    continue
            normalized = line.lower().replace("_", " ")
            if any(marker in normalized for marker in header_markers):
                continue
            yield line_number, line


def parse_category_names(path: Path) -> tuple[list[str], list[str]]:
    names: list[str] = []
    malformed: list[str] = []
    if not path.is_file():
        return names, [f"Missing category file: {path}"]

    records = _annotation_records(path, ("category name", "category type"))
    if not records:
        return names, ["Category annotation file is empty"]
    for line_index, line in records:
        parts = line.split()
        if len(parts) < 2:
            malformed.append(f"{path.name}:{line_index}: malformed category record")
            continue
        if parts[0].isdigit():
            name_parts = parts[1:-1] if parts[-1].isdigit() and len(parts) > 2 else parts[1:]
        elif parts[-1].isdigit():
            name_parts = parts[:-1]
        else:
            malformed.append(f"{path.name}:{line_index}: missing category type or ID")
            continue
        if not name_parts:
            malformed.append(f"{path.name}:{line_index}: missing category name")
            continue
        names.append(" ".join(name_parts))
    if not names:
        malformed.append(f"{path.name}: no category names parsed")
    return names, malformed


def parse_attribute_names(path: Path) -> tuple[list[str], list[str], list[str]]:
    names: list[str] = []
    types: list[str] = []
    malformed: list[str] = []
    if not path.is_file():
        return names, types, [f"Missing attribute file: {path}"]

    records = _annotation_records(path, ("attribute name", "attribute type"))
    if not records:
        return names, types, ["Attribute annotation file is empty"]
    for line_index, line in records:
        parts = line.split()
        if len(parts) < 2:
            malformed.append(f"{path.name}:{line_index}: malformed attribute record")
            continue
        names.append(" ".join(parts[:-1]))
        types.append(parts[-1])
    if not names:
        malformed.append(f"{path.name}: no attribute names parsed")
    return names, types, malformed


def parse_category_image_labels(path: Path) -> tuple[dict[str, int], list[str], list[str]]:
    labels: dict[str, int] = {}
    malformed: list[str] = []
    duplicates: list[str] = []
    if not path.is_file():
        return labels, malformed, ["Missing category image annotation"]

    records = _annotation_records(path, ("image name", "category label"))
    for line_index, line in records:
        parts = line.split()
        if len(parts) != 2:
            malformed.append(f"{path.name}:{line_index}: malformed image-category record")
            continue
        image_path, raw_label = parts
        try:
            label = int(raw_label)
        except ValueError:
            malformed.append(f"{path.name}:{line_index}: invalid category label")
            continue
        if image_path in labels:
            duplicates.append(image_path)
            continue
        labels[image_path] = label
    return labels, malformed, duplicates


def parse_attribute_image_labels(
    path: Path,
) -> tuple[dict[str, list[int]], list[str], list[str]]:
    labels: dict[str, list[int]] = {}
    malformed: list[str] = []
    duplicates: list[str] = []
    if not path.is_file():
        return labels, malformed, ["Missing attribute image annotation"]

    records = _annotation_records(path, ("image name", "attribute labels"))
    for line_index, line in records:
        parts = line.split()
        if len(parts) < 2:
            malformed.append(f"{path.name}:{line_index}: malformed image-attribute record")
            continue
        image_path = parts[0]
        values = parts[1:]
        try:
            parsed = [int(value) for value in values]
        except ValueError:
            malformed.append(f"{path.name}:{line_index}: invalid attribute label")
            continue
        if any(value not in (-1, 0, 1) for value in parsed):
            malformed.append(f"{path.name}:{line_index}: attribute label outside -1/0/1")
            continue
        if image_path in labels:
            duplicates.append(image_path)
            continue
        labels[image_path] = parsed
    return labels, malformed, duplicates


def parse_attribute_image_labels_compact(
    path: Path,
) -> tuple[dict[str, bytes], list[str], list[str]]:
    """Parse labels into bytes using value+1 encoding (-1, 0, 1 -> 0, 1, 2)."""
    labels: dict[str, bytes] = {}
    malformed: list[str] = []
    duplicates: list[str] = []
    if not path.is_file():
        return labels, malformed, ["Missing attribute image annotation"]

    for line_index, line in _annotation_records(path, ("image name", "attribute labels")):
        parts = line.split()
        if len(parts) < 2:
            malformed.append(f"{path.name}:{line_index}: malformed image-attribute record")
            continue
        image_path = parts[0]
        try:
            raw_values = [int(value) for value in parts[1:]]
        except ValueError:
            malformed.append(f"{path.name}:{line_index}: invalid attribute label")
            continue
        if any(value not in (-1, 0, 1) for value in raw_values):
            malformed.append(f"{path.name}:{line_index}: attribute label outside -1/0/1")
            continue
        encoded = bytes(value + 1 for value in raw_values)
        if image_path in labels:
            duplicates.append(image_path)
            continue
        labels[image_path] = encoded
    return labels, malformed, duplicates


def parse_partition(path: Path) -> tuple[dict[str, str], list[str], list[str]]:
    partitions: dict[str, str] = {}
    malformed: list[str] = []
    duplicates: list[str] = []
    if not path.is_file():
        return partitions, malformed, ["Missing official partition annotation"]

    records = _annotation_records(
        path,
        ("image name", "evaluation status", "partition label"),
    )
    for line_index, line in records:
        parts = line.split()
        if len(parts) != 2:
            malformed.append(f"{path.name}:{line_index}: malformed partition record")
            continue
        image_path, raw_partition = parts
        partition_by_name = {
            "1": "train",
            "2": "val",
            "3": "test",
            "train": "train",
            "val": "val",
            "validation": "val",
            "test": "test",
        }
        if raw_partition not in partition_by_name:
            malformed.append(f"{path.name}:{line_index}: unknown partition label")
            continue
        if image_path in partitions:
            duplicates.append(image_path)
            continue
        partitions[image_path] = partition_by_name[raw_partition]
    return partitions, malformed, duplicates


def parse_bboxes(path: Path) -> tuple[dict[str, tuple[int, int, int, int]], list[str], list[str]]:
    boxes: dict[str, tuple[int, int, int, int]] = {}
    malformed: list[str] = []
    duplicates: list[str] = []
    if not path.is_file():
        return boxes, malformed, ["Missing bounding-box annotation"]

    records = _annotation_records(path, ("image name", "x 1", "y 1", "x 2", "y 2"))
    for line_index, line in records:
        parts = line.split()
        if len(parts) != 5:
            malformed.append(f"{path.name}:{line_index}: malformed bounding-box record")
            continue
        image_path = parts[0]
        try:
            box = tuple(int(value) for value in parts[1:])
        except ValueError:
            malformed.append(f"{path.name}:{line_index}: invalid bounding-box coordinate")
            continue
        x1, y1, x2, y2 = box
        if x1 < 0 or y1 < 0 or x2 <= x1 or y2 <= y1:
            malformed.append(f"{path.name}:{line_index}: invalid bounding-box dimensions")
            continue
        if image_path in boxes:
            duplicates.append(image_path)
            continue
        boxes[image_path] = box
    return boxes, malformed, duplicates


def resolve_image_path(image_root: Path, image_path: str) -> Path:
    normalized = image_path.replace("\\", "/")
    relative_path = Path(normalized)
    if relative_path.is_absolute():
        return relative_path
    candidate = image_root / relative_path
    if candidate.is_file():
        return candidate
    if normalized.lower().startswith("img/"):
        relative_path = Path(normalized.split("/", 1)[1])
        candidate = image_root / relative_path
        if candidate.is_file():
            return candidate
    if image_root.name.lower() != "img":
        candidate = image_root / "img" / relative_path
        if candidate.is_file():
            return candidate
    if image_root.name.lower() == "img":
        return image_root / relative_path
    return candidate


def inspect_dataset(root: str) -> DatasetInspectionReport:
    dataset_root = find_dataset_root(root)
    required_names = [
        "list_category_cloth.txt",
        "list_category_img.txt",
        "list_attr_cloth.txt",
        "list_attr_img.txt",
        "list_eval_partition.txt",
    ]
    required_files = {
        name: find_annotation_file(dataset_root, name) is not None
        for name in required_names
    }

    report = DatasetInspectionReport(
        dataset_root=str(dataset_root),
        required_files=required_files,
    )

    category_file = find_annotation_file(dataset_root, "list_category_cloth.txt")
    if category_file:
        report.category_names, malformed = parse_category_names(category_file)
        report.malformed_annotations.extend(malformed)

    attribute_file = find_annotation_file(dataset_root, "list_attr_cloth.txt")
    if attribute_file:
        names, types, malformed = parse_attribute_names(attribute_file)
        report.attribute_names = names
        report.attribute_types = types
        report.malformed_annotations.extend(malformed)

    category_labels_file = find_annotation_file(dataset_root, "list_category_img.txt")
    category_labels: dict[str, int] = {}
    if category_labels_file:
        category_labels, malformed, duplicates = parse_category_image_labels(category_labels_file)
        report.malformed_annotations.extend(malformed)
        report.duplicate_entries.extend(duplicates)

    attribute_labels_file = find_annotation_file(dataset_root, "list_attr_img.txt")
    attribute_labels: dict[str, list[int]] = {}
    if attribute_labels_file:
        attribute_labels, malformed, duplicates = parse_attribute_image_labels(attribute_labels_file)
        report.malformed_annotations.extend(malformed)
        report.duplicate_entries.extend(duplicates)

    partition_file = find_annotation_file(dataset_root, "list_eval_partition.txt")
    partitions: dict[str, str] = {}
    if partition_file:
        partitions, malformed, duplicates = parse_partition(partition_file)
        report.malformed_annotations.extend(malformed)
        report.duplicate_entries.extend(duplicates)

    image_root = find_image_root(dataset_root)
    if image_root is None:
        report.malformed_annotations.append("No image directory found")

    all_image_paths = set(category_labels) | set(attribute_labels) | set(partitions)
    report.image_count = len(all_image_paths)
    for image_path in sorted(all_image_paths):
        if image_root is None:
            report.missing_images.append(image_path)
            continue
        resolved = resolve_image_path(image_root, image_path)
        if not resolved.is_file():
            report.missing_images.append(image_path)
            continue
        try:
            from PIL import Image
            with Image.open(resolved) as image:
                image.verify()
        except Exception:
            report.corrupt_images.append(image_path)

    for split in ("train", "val", "test"):
        report.split_image_counts[split] = sum(
            1 for image_path in partitions if partitions[image_path] == split
        )

    for image_path, label in category_labels.items():
        if 1 <= label <= len(report.category_names):
            name = report.category_names[label - 1]
        else:
            name = f"unknown_category_{label}"
        report.category_image_counts[name] = report.category_image_counts.get(name, 0) + 1

    for attribute_index, attribute_name in enumerate(report.attribute_names):
        distribution = { "positive": 0, "negative": 0, "unknown": 0 }
        for values in attribute_labels.values():
            if attribute_index >= len(values):
                continue
            value = values[attribute_index]
            if value == 1:
                distribution["positive"] += 1
            elif value == -1:
                distribution["negative"] += 1
            else:
                distribution["unknown"] += 1
        report.attribute_label_distribution[attribute_name] = distribution

    return report
