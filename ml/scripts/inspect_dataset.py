from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from app.services.deepfashion import inspect_dataset


def main() -> None:
    parser = argparse.ArgumentParser(description="Inspect an official DeepFashion dataset")
    parser.add_argument(
        "--dataset-root",
        default="./data/raw/deepfashion",
        help="DeepFashion dataset root",
    )
    parser.add_argument(
        "--output",
        default="./data/processed/deepfashion_inspection.json",
        help="Machine-readable report output",
    )
    args = parser.parse_args()

    report = inspect_dataset(args.dataset_root)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(asdict(report), indent=2),
        encoding="utf-8",
    )

    print(f"Dataset root: {report.dataset_root}")
    print(f"Required files: {json.dumps(report.required_files, sort_keys=True)}")
    print(f"Images found/referenced: {report.image_count}")
    print(f"Missing images: {len(report.missing_images)}")
    print(f"Corrupt images: {len(report.corrupt_images)}")
    print(f"Malformed annotations: {len(report.malformed_annotations)}")
    print(f"Duplicate entries: {len(report.duplicate_entries)}")
    print(f"Split counts: {json.dumps(report.split_image_counts, sort_keys=True)}")
    print(f"Category counts: {json.dumps(report.category_image_counts, sort_keys=True)}")
    print("Attribute distribution:")
    for name, distribution in report.attribute_label_distribution.items():
        print(f"  {name}: {distribution}")
    print(f"Inspection report saved to: {output}")


if __name__ == "__main__":
    main()
