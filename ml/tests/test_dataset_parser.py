import json
from pathlib import Path

from app.services.deepfashion import (
    find_annotation_file,
    find_image_root,
    inspect_dataset,
    parse_attribute_image_labels,
    parse_attribute_names,
    parse_category_image_labels,
    parse_category_names,
    parse_partition,
    resolve_image_path,
)
from app.services.datasets import ManifestDataset
from scripts import prepare_dataset as prepare_dataset_module
from scripts.prepare_dataset import write_split_manifests


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_category_name_and_image_parsing(tmp_path: Path) -> None:
    category_file = write(
        tmp_path / "list_category_cloth.txt",
        "2\n1 Anorak\n2 Blazer\n",
    )
    image_file = write(
        tmp_path / "list_category_img.txt",
        "2\n\nimg/one.jpg 1\nimg/two.jpg 2\n",
    )

    names, malformed = parse_category_names(category_file)
    labels, label_errors, duplicates = parse_category_image_labels(image_file)

    assert names == ["Anorak", "Blazer"]
    assert malformed == []
    assert labels == {"img/one.jpg": 1, "img/two.jpg": 2}
    assert label_errors == []
    assert duplicates == []


def test_attribute_names_preserve_types_and_unknown_labels(tmp_path: Path) -> None:
    attribute_file = write(
        tmp_path / "list_attr_cloth.txt",
        "3\nSleeve length 1\nNeckline 2\nPattern 1\n",
    )
    image_file = write(
        tmp_path / "list_attr_img.txt",
        "2\n\nimg/one.jpg 1 -1 0\nimg/two.jpg 0 1 -1\n",
    )

    names, types, malformed = parse_attribute_names(attribute_file)
    labels, label_errors, duplicates = parse_attribute_image_labels(image_file)

    assert names == ["Sleeve length", "Neckline", "Pattern"]
    assert types == ["1", "2", "1"]
    assert malformed == []
    assert labels["img/one.jpg"] == [1, -1, 0]
    assert 0 in labels["img/one.jpg"]
    assert label_errors == []
    assert duplicates == []


def test_official_partition_parsing_uses_train_val_test(tmp_path: Path) -> None:
    partition_file = write(
        tmp_path / "list_eval_partition.txt",
        "3\n\nimg/train.jpg 1\nimg/val.jpg 2\nimg/test.jpg 3\n",
    )

    partitions, malformed, duplicates = parse_partition(partition_file)

    assert partitions == {
        "img/train.jpg": "train",
        "img/val.jpg": "val",
        "img/test.jpg": "test",
    }
    assert malformed == []
    assert duplicates == []


def test_deepfashion_layout_prefers_coarse_and_eval_annotations(tmp_path: Path) -> None:
    coarse = write(
        tmp_path / "Anno_coarse" / "list_category_cloth.txt",
        "1\ncategory_name category_type\n1 Coarse\n",
    )
    write(
        tmp_path / "Anno_fine" / "list_category_cloth.txt",
        "1\ncategory_name category_type\n1 Fine\n",
    )
    coarse_partition = write(
        tmp_path / "Anno_coarse" / "list_eval_partition.txt",
        "1\nimage_name evaluation_status\nimg/example.jpg test\n",
    )
    eval_partition = write(
        tmp_path / "Eval" / "list_eval_partition.txt",
        "1\nimage_name evaluation_status\nimg/example.jpg train\n",
    )

    assert find_annotation_file(tmp_path, "list_category_cloth.txt") == coarse
    assert find_annotation_file(tmp_path, "list_eval_partition.txt") == eval_partition
    assert coarse_partition.is_file()


def test_annotation_discovery_supports_fine_and_legacy_anno(tmp_path: Path) -> None:
    fine = write(tmp_path / "Anno_fine" / "list_attr_cloth.txt", "1\nSleeve 1\n")
    assert find_annotation_file(tmp_path, "list_attr_cloth.txt") == fine

    legacy = write(tmp_path / "Anno" / "list_category_img.txt", "1\nimg/a.jpg 1\n")
    assert find_annotation_file(tmp_path, "list_category_img.txt") == legacy


def test_annotation_discovery_supports_root_fallback(tmp_path: Path) -> None:
    root_annotation = write(tmp_path / "list_attr_img.txt", "1\nimg/a.jpg 1\n")

    assert find_annotation_file(tmp_path, "list_attr_img.txt") == root_annotation


def test_image_root_prefers_lowercase_img_and_resolves_nested_paths(tmp_path: Path) -> None:
    image_root = tmp_path / "img"
    image_path = image_root / "2-in-1_Space_Dye_Athletic_Tank" / "img_00000001.jpg"
    image_path.parent.mkdir(parents=True)
    image_path.write_bytes(b"test")

    assert find_image_root(tmp_path) == image_root
    assert (
        resolve_image_path(
            image_root,
            "img/2-in-1_Space_Dye_Athletic_Tank/img_00000001.jpg",
        )
        == image_path
    )


def test_image_root_preserves_uppercase_images_and_root_fallbacks(tmp_path: Path) -> None:
    upper_image_root = tmp_path / "Img"
    upper_image_root.mkdir()
    assert find_image_root(tmp_path) == upper_image_root

    upper_image_root.rmdir()
    images_root = tmp_path / "images"
    images_root.mkdir()
    assert find_image_root(tmp_path) == images_root

    images_root.rmdir()
    assert find_image_root(tmp_path) == tmp_path


def test_official_header_lines_and_text_partition_values_are_parsed(tmp_path: Path) -> None:
    category_file = write(
        tmp_path / "categories.txt",
        "50\ncategory_name category_type\n1 Anorak\n",
    )
    partition_file = write(
        tmp_path / "partition.txt",
        "1\nimage_name evaluation_status\nimg/example.jpg train\n",
    )

    category_names, category_errors = parse_category_names(category_file)
    partitions, partition_errors, _ = parse_partition(partition_file)

    assert category_names == ["Anorak"]
    assert category_errors == []
    assert partitions == {"img/example.jpg": "train"}
    assert partition_errors == []


def test_official_category_names_use_name_column_and_preserve_order(tmp_path: Path) -> None:
    category_file = write(
        tmp_path / "list_category_cloth.txt",
        "3\ncategory_name category_type\nAnorak 1\nT-shirt 2\nBlazer 1\n",
    )

    names, malformed = parse_category_names(category_file)

    assert names == ["Anorak", "T-shirt", "Blazer"]
    assert malformed == []


def test_missing_images_are_reported_without_synthetic_data(tmp_path: Path) -> None:
    write(tmp_path / "list_category_cloth.txt", "1\n1 Anorak\n")
    write(tmp_path / "list_attr_cloth.txt", "1\nSleeve 1\n")
    write(tmp_path / "list_category_img.txt", "1\n\nimg/missing.jpg 1\n")
    write(tmp_path / "list_attr_img.txt", "1\n\nimg/missing.jpg 1\n")
    write(tmp_path / "list_eval_partition.txt", "1\n\nimg/missing.jpg 1\n")

    report = inspect_dataset(str(tmp_path))

    assert report.missing_images == ["img/missing.jpg"]
    assert report.image_count == 1
    assert report.split_image_counts["train"] == 1


def test_prepare_dataset_reports_skips_and_missing_optional_bbox(tmp_path: Path) -> None:
    from PIL import Image

    root = tmp_path / "deepfashion"
    anno = root / "Anno"
    image_root = root / "Img" / "img"
    image_root.mkdir(parents=True)

    write(anno / "list_category_cloth.txt", "2\n1 Anorak\n2 Blazer\n")
    write(anno / "list_attr_cloth.txt", "1\nSleeve 1\n")
    write(
        anno / "list_category_img.txt",
        "6\n\n"
        "img/accepted.jpg 1\n"
        "img/no_attributes.jpg 2\n"
        "img/missing.jpg 1\n"
        "img/invalid_category.jpg 9\n"
        "img/wrong_attributes.jpg 2\n",
    )
    write(
        anno / "list_attr_img.txt",
        "6\n\n"
        "img/accepted.jpg 1\n"
        "img/no_category.jpg -1\n"
        "img/missing.jpg 0\n"
        "img/invalid_category.jpg 1\n"
        "img/wrong_attributes.jpg 1 0\n",
    )
    write(
        anno / "list_eval_partition.txt",
        "6\n\n"
        "img/accepted.jpg 1\n"
        "img/no_category.jpg 1\n"
        "img/no_attributes.jpg 2\n"
        "img/missing.jpg 3\n"
        "img/invalid_category.jpg 2\n"
        "img/wrong_attributes.jpg 3\n",
    )
    for image_name in (
        "accepted.jpg",
        "no_category.jpg",
        "no_attributes.jpg",
        "invalid_category.jpg",
        "wrong_attributes.jpg",
    ):
        Image.new("RGB", (8, 8)).save(image_root / image_name)

    result = write_split_manifests(str(root), str(tmp_path / "prepared"))
    saved_report = json.loads(
        (tmp_path / "prepared" / "preparation_report.json").read_text(encoding="utf-8")
    )

    assert result["accepted_count"] == 1
    assert result["split_counts"] == {"train": 1, "val": 0, "test": 0}
    assert result["accepted_count"] == sum(result["split_counts"].values())
    assert result["skipped_counts"] == {
        "missing_category_label": 1,
        "missing_attribute_label": 1,
        "missing_image": 1,
        "invalid_category_id": 1,
        "incorrect_attribute_vector_length": 1,
        "duplicate_physical_image": 0,
        "ambiguous_duplicate_image": 0,
    }
    assert saved_report == result
    accepted_manifest = json.loads(
        (tmp_path / "prepared" / "train.json").read_text(encoding="utf-8")
    )
    assert len(accepted_manifest["records"]) == 1


def test_prepare_preserves_official_categories_without_image_records(
    tmp_path: Path,
) -> None:
    from PIL import Image

    root = tmp_path / "deepfashion"
    anno = root / "Anno"
    image_root = root / "Img" / "img"
    image_root.mkdir(parents=True)
    Image.new("RGB", (8, 8)).save(image_root / "one.jpg")

    category_names = [f"Category {index}" for index in range(1, 51)]
    category_names[37] = "Cape"
    category_names[40] = "Dress"
    category_names[44] = "Nightdress"
    category_names[48] = "Shirtdress"
    category_names[49] = "Sundress"
    category_rows = "\n".join(f"{name} 1" for name in category_names)
    write(
        anno / "list_category_cloth.txt",
        f"50\ncategory_name category_type\n{category_rows}\n",
    )
    write(anno / "list_attr_cloth.txt", "1\nSleeve 1\n")
    write(anno / "list_category_img.txt", "1\nimg/one.jpg 41\n")
    write(anno / "list_attr_img.txt", "1\nimg/one.jpg 1\n")
    write(anno / "list_eval_partition.txt", "1\nimg/one.jpg train\n")

    output_dir = tmp_path / "prepared"
    result = write_split_manifests(str(root), str(output_dir))
    labels = json.loads(
        (output_dir / "category_labels.json").read_text(encoding="utf-8")
    )
    manifest = json.loads(
        (output_dir / "train.json").read_text(encoding="utf-8")
    )
    unsupported_indices = (37, 44, 48, 49)

    assert labels == category_names
    assert result["category_count"] == 50
    assert [labels[index] for index in unsupported_indices] == [
        "Cape",
        "Nightdress",
        "Shirtdress",
        "Sundress",
    ]
    assert [record["category"] for record in manifest["records"]] == [40]
    assert result["accepted_count"] == sum(result["split_counts"].values()) == 1
    assert result["skipped_counts"]["invalid_category_id"] == 0


def test_prepare_dataset_records_duplicate_counts(tmp_path: Path) -> None:
    from PIL import Image

    root = tmp_path / "deepfashion"
    anno = root / "Anno"
    image_root = root / "Img" / "img"
    image_root.mkdir(parents=True)
    Image.new("RGB", (8, 8)).save(image_root / "one.jpg")
    write(anno / "list_category_cloth.txt", "1\n1 Anorak\n")
    write(anno / "list_attr_cloth.txt", "1\nSleeve 1\n")
    write(
        anno / "list_category_img.txt",
        "2\n\nimg/one.jpg 1\nimg/one.jpg 1\n",
    )
    write(
        anno / "list_attr_img.txt",
        "1\n\nimg/one.jpg 1\n",
    )
    write(anno / "list_eval_partition.txt", "1\n\nimg/one.jpg 1\n")

    result = write_split_manifests(str(root), str(tmp_path / "prepared"))

    assert result["duplicate_counts"]["category_image"] == 1
    assert result["accepted_count"] == 1


def test_prepare_excludes_conflicting_case_aliases_and_backs_up_outputs(
    tmp_path: Path,
    monkeypatch,
) -> None:
    from PIL import Image

    root = tmp_path / "deepfashion"
    anno = root / "Anno"
    image_path = root / "Img" / "img" / "Upper" / "one.jpg"
    image_path.parent.mkdir(parents=True)
    Image.new("RGB", (8, 8)).save(image_path)
    write(anno / "list_category_cloth.txt", "1\ncategory_name category_type\nAnorak 1\n")
    write(anno / "list_attr_cloth.txt", "3\nfirst 1\nsecond 1\nthird 1\n")
    write(
        anno / "list_category_img.txt",
        "2\nimg/Upper/one.jpg 1\nimg/upper/one.jpg 1\n",
    )
    write(
        anno / "list_attr_img.txt",
        "2\nimg/Upper/one.jpg 1 -1 0\nimg/upper/one.jpg -1 1 0\n",
    )
    write(
        anno / "list_eval_partition.txt",
        "2\nimg/Upper/one.jpg test\nimg/upper/one.jpg train\n",
    )

    monkeypatch.setattr(
        prepare_dataset_module,
        "resolve_image_path",
        lambda image_root, image_name: image_path,
    )
    output = tmp_path / "prepared"
    output.mkdir()
    for filename in (
        "train.json",
        "val.json",
        "test.json",
        "category_labels.json",
        "attribute_labels.json",
        "preparation_report.json",
    ):
        (output / filename).write_text(f"old {filename}", encoding="utf-8")

    result = write_split_manifests(str(root), str(output))

    assert result["accepted_count"] == 0
    assert result["skipped_counts"]["ambiguous_duplicate_image"] == 2
    assert result["duplicate_resolution"]["ambiguous_groups_excluded"] == 1
    records = result["duplicate_resolution"]["ambiguous_groups"][0]["records"]
    assert [record["record_id"] for record in records] == [
        "test:img/Upper/one.jpg",
        "train:img/upper/one.jpg",
    ]
    assert result["duplicate_resolution"]["ambiguous_groups"][0]["conflict_fields"] == [
        "attribute_vector",
        "official_split",
    ]
    assert json.loads((output / "category_labels.json").read_text(encoding="utf-8")) == [
        "Anorak"
    ]
    backup_dir = Path(result["backup_dir"])
    assert (backup_dir / "train.json").read_text(encoding="utf-8") == "old train.json"
    for split in ("train", "val", "test"):
        manifest = json.loads((output / f"{split}.json").read_text(encoding="utf-8"))
        assert manifest["records"] == []


def test_prepare_deduplicates_identical_aliases_in_first_official_split(
    tmp_path: Path,
    monkeypatch,
) -> None:
    from PIL import Image

    root = tmp_path / "deepfashion"
    anno = root / "Anno"
    image_path = root / "Img" / "img" / "First" / "one.jpg"
    image_path.parent.mkdir(parents=True)
    Image.new("RGB", (8, 8)).save(image_path)
    write(anno / "list_category_cloth.txt", "1\n1 Anorak\n")
    write(anno / "list_attr_cloth.txt", "3\nfirst 1\nsecond 1\nthird 1\n")
    write(
        anno / "list_category_img.txt",
        "2\nimg/First/one.jpg 1\nimg/first/one.jpg 1\n",
    )
    write(
        anno / "list_attr_img.txt",
        "2\nimg/First/one.jpg 1 -1 0\nimg/first/one.jpg 1 -1 0\n",
    )
    write(
        anno / "list_eval_partition.txt",
        "2\nimg/First/one.jpg test\nimg/first/one.jpg train\n",
    )
    monkeypatch.setattr(
        prepare_dataset_module,
        "resolve_image_path",
        lambda image_root, image_name: image_path,
    )

    output = tmp_path / "prepared"
    result = write_split_manifests(str(root), str(output))

    assert result["accepted_counts"] == {"train": 0, "val": 0, "test": 1}
    assert result["skipped_counts"]["duplicate_physical_image"] == 1
    assert result["duplicate_resolution"]["deduplicated_record_ids"] == [
        "train:img/first/one.jpg"
    ]
    test_manifest = json.loads((output / "test.json").read_text(encoding="utf-8"))
    assert test_manifest["records"][0]["attributes"] == [1, -1, 0]


def test_manifest_dataset_masks_only_zero_unknown_attributes(tmp_path: Path) -> None:
    from PIL import Image

    image_path = tmp_path / "sample.jpg"
    Image.new("RGB", (8, 8)).save(image_path)
    manifest_path = write(
        tmp_path / "manifest.json",
        json.dumps(
            {
                "dataset_root": str(tmp_path),
                "records": [
                    {
                        "image_path": str(image_path),
                        "category": 0,
                        "attributes": [1, -1, 0],
                    }
                ],
            }
        ),
    )

    _, _, (values, validity_mask) = ManifestDataset(
        str(manifest_path),
        category_count=1,
        attribute_count=3,
    )[0]

    assert values.tolist() == [1.0, -1.0, 0.0]
    assert validity_mask.tolist() == [1.0, 1.0, 0.0]
