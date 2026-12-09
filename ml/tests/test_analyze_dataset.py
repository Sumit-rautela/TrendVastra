import csv
import json
from pathlib import Path

from PIL import Image

from scripts.analyze_dataset import analyze_dataset, iter_manifest_records


def create_image(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (8, 8), color=(80, 120, 160)).save(path)
    return path


def write_manifest(path: Path, dataset_root: Path, split: str, records: list[dict]) -> None:
    path.write_text(
        json.dumps(
            {
                "dataset_root": str(dataset_root),
                "split": split,
                "records": records,
            }
        ),
        encoding="utf-8",
    )


def test_manifest_records_stream_across_small_chunks(tmp_path: Path) -> None:
    manifest_path = tmp_path / "manifest.json"
    expected_records = [
        {
            "image_path": f"img/{index}.jpg",
            "category": index,
            "attributes": [1, -1, 0] * 8,
            "payload": "x" * 5000,
        }
        for index in range(3)
    ]
    write_manifest(manifest_path, tmp_path, "train", expected_records)

    assert list(iter_manifest_records(manifest_path, chunk_size=13)) == expected_records


def test_analyzer_reports_distributions_images_duplicates_and_leakage(
    tmp_path: Path,
) -> None:
    dataset_root = tmp_path / "dataset"
    manifest_dir = tmp_path / "manifests"
    output_dir = tmp_path / "analysis"
    image_a = create_image(dataset_root / "img" / "top" / "a.jpg")
    image_b = create_image(dataset_root / "img" / "bottom" / "b.jpg")
    image_c = create_image(dataset_root / "img" / "top" / "c.jpg")

    manifest_dir.mkdir()
    (manifest_dir / "category_labels.json").write_text(
        json.dumps(["Top", "Bottom"]),
        encoding="utf-8",
    )
    (manifest_dir / "attribute_labels.json").write_text(
        json.dumps(["sleeveless", "striped", "long"]),
        encoding="utf-8",
    )
    (dataset_root / "Anno_coarse").mkdir(parents=True)
    (dataset_root / "Anno_coarse" / "list_category_cloth.txt").write_text(
        "2\ncategory_name category_type\nTop 1\nBottom 2\n",
        encoding="utf-8",
    )

    write_manifest(
        manifest_dir / "train.json",
        dataset_root,
        "train",
        [
            {"image_path": str(image_a), "category": 0, "attributes": [1, -1, 0]},
            {"image_path": str(image_b), "category": 1, "attributes": [0, 0, 1]},
        ],
    )
    write_manifest(
        manifest_dir / "val.json",
        dataset_root,
        "val",
        [{"image_path": str(image_c), "category": 0, "attributes": [-1, 0, -1]}],
    )
    write_manifest(
        manifest_dir / "test.json",
        dataset_root,
        "test",
        [{"image_path": str(image_c), "category": 0, "attributes": [-1, 0, -1]}],
    )

    analysis = analyze_dataset(manifest_dir, dataset_root, output_dir, low_positive_count=2)

    assert analysis["split_summary"]["train"]["images_openable"] == 2
    assert analysis["split_summary"]["val"]["samples"] == 1
    assert analysis["split_summary"]["test"]["samples"] == 1
    assert analysis["total_samples"] == sum(
        split["samples"] for split in analysis["split_summary"].values()
    )
    assert analysis["category_training_scope"]["supported_category_count"] == 2
    assert analysis["category_training_scope"]["manifest_category_id_to_model_index"] == {
        "0": 0,
        "1": 1,
    }
    assert analysis["supported_scope_readiness"]["ready"] is False
    assert analysis["supported_scope_readiness"]["categories_missing_test_examples"] == [
        "Bottom"
    ]
    assert analysis["category_distribution"][0]["total_count"] == 3
    assert analysis["category_distribution"][0]["total_percent"] == 75.0
    assert analysis["attribute_distribution"][0]["positive"] == 1
    assert analysis["attribute_distribution"][0]["negative"] == 2
    assert analysis["attribute_distribution"][0]["unknown"] == 1
    assert analysis["attribute_label_totals"]["unknown"] == 5
    assert analysis["attribute_label_totals"]["unknown_percent"] == 100 * 5 / 12
    assert analysis["data_quality"]["duplicate_image_paths"] == 1
    assert analysis["data_quality"]["duplicate_image_ids"] == 1
    assert analysis["data_quality"]["cross_split_leakage_paths"] == 1
    assert analysis["training_readiness"]["ready"] is False
    assert (output_dir / "dataset_analysis.json").is_file()
    assert (output_dir / "dataset_readiness_report.md").is_file()
    assert (output_dir / "category_training_scope.json").is_file()
    assert (output_dir / "classification_training_plan.md").is_file()
    saved_analysis = json.loads(
        (output_dir / "dataset_analysis.json").read_text(encoding="utf-8")
    )
    assert saved_analysis["total_samples"] == 4
    assert "**Total records:** 4" in (
        output_dir / "dataset_readiness_report.md"
    ).read_text(encoding="utf-8")
    with (output_dir / "category_distribution.csv").open(
        newline="", encoding="utf-8"
    ) as csv_file:
        assert len(list(csv.DictReader(csv_file))) == 2
    with (output_dir / "attribute_distribution.csv").open(
        newline="", encoding="utf-8"
    ) as csv_file:
        assert len(list(csv.DictReader(csv_file))) == 3


def test_analyzer_flags_missing_and_unreadable_images(tmp_path: Path) -> None:
    dataset_root = tmp_path / "dataset"
    manifest_dir = tmp_path / "manifests"
    output_dir = tmp_path / "analysis"
    manifest_dir.mkdir()
    (manifest_dir / "category_labels.json").write_text('["Top"]', encoding="utf-8")
    (manifest_dir / "attribute_labels.json").write_text('["tag"]', encoding="utf-8")
    unreadable_path = dataset_root / "not-an-image.jpg"
    unreadable_path.parent.mkdir(parents=True)
    unreadable_path.write_bytes(b"not an image")

    record_template = {"category": 0, "attributes": [1]}
    write_manifest(
        manifest_dir / "train.json",
        dataset_root,
        "train",
        [{**record_template, "image_path": str(unreadable_path)}],
    )
    write_manifest(manifest_dir / "val.json", dataset_root, "val", [])
    write_manifest(manifest_dir / "test.json", dataset_root, "test", [])

    analysis = analyze_dataset(manifest_dir, dataset_root, output_dir)

    assert analysis["split_summary"]["train"]["images_exist"] == 1
    assert analysis["split_summary"]["train"]["unreadable_images"] == 1
    assert analysis["training_readiness"]["ready"] is False


def test_analyzer_counts_malformed_and_invalid_attribute_labels(tmp_path: Path) -> None:
    dataset_root = tmp_path / "dataset"
    manifest_dir = tmp_path / "manifests"
    output_dir = tmp_path / "analysis"
    image_a = create_image(dataset_root / "img" / "a.jpg")
    image_b = create_image(dataset_root / "img" / "b.jpg")
    manifest_dir.mkdir()
    (manifest_dir / "category_labels.json").write_text('["Top"]', encoding="utf-8")
    (manifest_dir / "attribute_labels.json").write_text(
        '["first", "second"]',
        encoding="utf-8",
    )
    write_manifest(
        manifest_dir / "train.json",
        dataset_root,
        "train",
        [{"image_path": str(image_a), "category": 0, "attributes": [1]}],
    )
    write_manifest(
        manifest_dir / "val.json",
        dataset_root,
        "val",
        [{"image_path": str(image_b), "category": 0, "attributes": [2, 0]}],
    )
    write_manifest(manifest_dir / "test.json", dataset_root, "test", [])

    analysis = analyze_dataset(manifest_dir, dataset_root, output_dir)

    assert analysis["data_quality"]["malformed_attribute_vectors"] == 1
    assert analysis["data_quality"]["invalid_attribute_labels"] == 1
    assert analysis["data_quality"]["missing_attribute_labels"] == 1
    assert analysis["attribute_distribution"][0]["positive"] == 1
    assert analysis["attribute_distribution"][0]["invalid"] == 1
    assert analysis["attribute_distribution"][1]["unknown"] == 1


def test_analyzer_blocks_training_when_a_category_has_no_samples(
    tmp_path: Path,
) -> None:
    dataset_root = tmp_path / "dataset"
    manifest_dir = tmp_path / "manifests"
    output_dir = tmp_path / "analysis"
    image_path = create_image(dataset_root / "img" / "top.jpg")
    val_image_path = create_image(dataset_root / "img" / "dress.jpg")
    manifest_dir.mkdir()
    (manifest_dir / "category_labels.json").write_text(
        '["Top", "Dress", "Sundress"]',
        encoding="utf-8",
    )
    (manifest_dir / "attribute_labels.json").write_text('["tag"]', encoding="utf-8")
    write_manifest(
        manifest_dir / "train.json",
        dataset_root,
        "train",
        [{"image_path": str(image_path), "category": 0, "attributes": [1]}],
    )
    write_manifest(
        manifest_dir / "val.json",
        dataset_root,
        "val",
        [{"image_path": str(val_image_path), "category": 1, "attributes": [0]}],
    )
    write_manifest(manifest_dir / "test.json", dataset_root, "test", [])

    analysis = analyze_dataset(manifest_dir, dataset_root, output_dir)

    assert analysis["category_coverage"] == {
        "categories_without_training_samples": ["Dress", "Sundress"],
        "categories_without_training_sample_count": 2,
        "zero_sample_category_count": 1,
        "zero_sample_categories": ["Sundress"],
    }
    assert analysis["training_readiness"]["ready"] is False
    assert "categories_without_training_samples: 2" in analysis["training_readiness"]["blockers"]
    assert analysis["category_training_scope"]["unsupported_category_count"] == 2


def test_analyzer_reports_train_positive_thresholds_and_split_prevalence(
    tmp_path: Path,
) -> None:
    dataset_root = tmp_path / "dataset"
    manifest_dir = tmp_path / "manifests"
    output_dir = tmp_path / "analysis"
    image_path = create_image(dataset_root / "img" / "sample.jpg")
    manifest_dir.mkdir()
    (manifest_dir / "category_labels.json").write_text('["Top"]', encoding="utf-8")
    attribute_labels = ["zero", "forty_nine", "fifty", "hundred", "five_hundred"]
    (manifest_dir / "attribute_labels.json").write_text(
        json.dumps(attribute_labels),
        encoding="utf-8",
    )
    positive_counts = [0, 49, 50, 100, 500]
    train_records = []
    for record_index in range(501):
        train_records.append(
            {
                "image_path": str(image_path),
                "category": 0,
                "attributes": [
                    1 if record_index < positive_count else -1
                    for positive_count in positive_counts
                ],
            }
        )
    write_manifest(
        manifest_dir / "train.json",
        dataset_root,
        "train",
        train_records,
    )
    write_manifest(manifest_dir / "val.json", dataset_root, "val", [])
    write_manifest(manifest_dir / "test.json", dataset_root, "test", [])

    analysis = analyze_dataset(manifest_dir, dataset_root, output_dir)
    by_name = {row["attribute"]: row for row in analysis["attribute_distribution"]}

    assert by_name["forty_nine"]["train_positive"] == 49
    assert by_name["fifty"]["train_positive"] == 50
    assert by_name["fifty"]["train_positive_frequency_percent"] == (
        100 * 50 / 501
    )
    assert by_name["fifty"]["train_positive_prevalence_percent"] == (
        100 * 50 / 501
    )
    assert analysis["attribute_trainability"]["no_positive_training_attributes"] == [
        "zero"
    ]
    assert analysis["attribute_trainability"]["below_positive_threshold_attributes"] == {
        "50": ["zero", "forty_nine"],
        "100": ["zero", "forty_nine", "fifty"],
        "500": ["zero", "forty_nine", "fifty", "hundred"],
    }
