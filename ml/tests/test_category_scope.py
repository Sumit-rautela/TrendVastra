import json

import pytest
from PIL import Image

from app.services.category_scope import (
    build_category_training_scope,
    category_for_model_index,
    category_status_for_official_id,
)
from app.services.datasets import ManifestDataset


def test_category_scope_keeps_taxonomy_and_maps_supported_ids_contiguously() -> None:
    scope = build_category_training_scope(
        ["Top", "Dress", "Cape", "Skirt"],
        [12, 4, 0, 3],
    )

    assert scope["official_category_count"] == 4
    assert scope["supported_category_count"] == 3
    assert scope["manifest_category_id_to_model_index"] == {
        "0": 0,
        "1": 1,
        "3": 2,
    }
    assert scope["model_index_to_manifest_category_id"] == [0, 1, 3]
    assert scope["model_index_to_official_category_id"] == [1, 2, 4]
    assert scope["unsupported_categories"] == [
        {
            "official_category_id": 3,
            "manifest_category_id": 2,
            "name": "Cape",
            "training_count": 0,
            "status": "unsupported",
            "model_index": None,
        }
    ]


def test_official_category_conversion_distinguishes_unsupported_and_valid() -> None:
    scope = build_category_training_scope(["Top", "Cape", "Skirt"], [3, 0, 2])

    assert category_status_for_official_id(scope, 1) == {
        "status": "supported",
        "official_category_id": 1,
        "manifest_category_id": 0,
        "model_index": 0,
        "name": "Top",
    }
    assert category_status_for_official_id(scope, 2)["status"] == "unsupported"
    assert category_for_model_index(scope, 0)["official_category_id"] == 1
    assert category_for_model_index(scope, 1)["official_category_id"] == 3
    with pytest.raises(ValueError, match="Invalid official category ID"):
        category_status_for_official_id(scope, 0)
    with pytest.raises(ValueError, match="Invalid category model index"):
        category_for_model_index(scope, 2)


def test_manifest_dataset_converts_category_indices_and_rejects_unsupported(
    tmp_path,
) -> None:
    image_path = tmp_path / "example.jpg"
    Image.new("RGB", (8, 8)).save(image_path)
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "dataset_root": str(tmp_path),
                "records": [
                    {
                        "image_path": str(image_path),
                        "category": 2,
                        "attributes": [1],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    dataset = ManifestDataset(
        str(manifest_path),
        category_count=2,
        attribute_count=1,
        category_index_mapping={2: 1},
    )

    assert dataset[0][1].item() == 1
    dataset.category_index_mapping = {0: 0}
    with pytest.raises(ValueError, match="unsupported by the training scope"):
        dataset[0]


def test_manifest_dataset_limits_smoke_records_while_reading_manifest_prefix(
    tmp_path,
) -> None:
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "dataset_root": str(tmp_path),
                "records": [
                    {"category": 0, "attributes": [1], "image_path": "one.jpg"},
                    {"category": 0, "attributes": [1], "image_path": "two.jpg"},
                ],
            }
        ),
        encoding="utf-8",
    )
    dataset = ManifestDataset(
        str(manifest_path),
        category_count=1,
        attribute_count=1,
        max_records=1,
    )

    assert len(dataset) == 1
    assert dataset.records[0]["image_path"] == "one.jpg"
