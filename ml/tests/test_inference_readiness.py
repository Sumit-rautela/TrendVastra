from io import BytesIO
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import torch
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from app.api.health import router as health_router
from app.config import Settings
from app.services.classification import (
    CheckpointUnavailableError,
    ClassificationService,
)
from app.services.mapping import (
    LabelMappingUnavailableError,
    load_mapping,
    validate_mapping_labels,
)


ML_ROOT = Path(__file__).resolve().parents[1]
EXPERIMENTS = {
    "A": "A_baseline_reproduction",
    "C": "C_effective_number_category_weights",
    "D1": "D1_attribute_pos_weight_cap5",
}
MAPPING_PATH = (
    ML_ROOT / "artifacts" / "classification" / "label_maps" / "trendvastra_mapping.json"
)


def make_image_bytes() -> bytes:
    buffer = BytesIO()
    Image.new("RGB", (32, 32), color=(120, 80, 40)).save(buffer, format="PNG")
    return buffer.getvalue()


@pytest.mark.parametrize("experiment", ["A", "C", "D1"])
def test_experiment_setting_resolves_to_its_checkpoint(experiment: str) -> None:
    settings = Settings(_env_file=None, classification_experiment=experiment)

    expected = (
        "./artifacts/classification/experiments/"
        f"{EXPERIMENTS[experiment]}/checkpoints/best_model.pth"
    )
    assert settings.resolved_classification_checkpoint == expected


def test_checkpoint_path_requires_explicit_selection() -> None:
    settings = Settings(_env_file=None)

    assert settings.resolved_classification_checkpoint is None


def test_unconfigured_checkpoint_is_not_replaced_automatically() -> None:
    service = ClassificationService(None, mapping_path=str(MAPPING_PATH))

    assert not service.load()
    assert service.checkpoint_status == "unconfigured"
    assert service.unavailable_message == "Classification checkpoint is not configured"
    with pytest.raises(CheckpointUnavailableError):
        service.predict(b"")


def test_checkpoint_selector_and_path_cannot_conflict() -> None:
    with pytest.raises(ValueError, match="Set either"):
        Settings(
            _env_file=None,
            classification_experiment="C",
            classification_checkpoint="./some/checkpoint.pth",
        )


@pytest.mark.parametrize("experiment", ["A", "C", "D1"])
def test_saved_experiment_checkpoint_and_label_maps_load(experiment: str) -> None:
    checkpoint_path = (
        ML_ROOT
        / "artifacts"
        / "classification"
        / "experiments"
        / EXPERIMENTS[experiment]
        / "checkpoints"
        / "best_model.pth"
    )
    if not checkpoint_path.is_file():
        pytest.skip(f"Local {experiment} checkpoint is not present")

    service = ClassificationService(
        str(checkpoint_path),
        mapping_path=str(MAPPING_PATH),
    )

    assert service.load()
    assert service.checkpoint_status == "loaded"
    assert len(service.category_labels) == 46
    assert len(service.attribute_labels) == 1000
    assert service.label_mappings_status == "partial"
    assert service.unmapped_tag_fields == ["gender", "color", "style"]
    prediction = service.predict(make_image_bytes(), include_all_attributes=True)
    assert prediction["category"]["label"] in service.category_labels
    assert len(prediction["all_attributes"]) == 1000
    assert all(
        0.0 <= item["confidence"] <= 1.0
        for item in prediction["all_attributes"]
    )


def test_missing_checkpoint_returns_controlled_unavailable_state(tmp_path: Path) -> None:
    service = ClassificationService(
        str(tmp_path / "missing.pth"),
        mapping_path=str(MAPPING_PATH),
    )

    assert not service.load()
    assert service.checkpoint_status == "unavailable"
    assert service.unavailable_message == "Configured classification checkpoint is unavailable"
    with pytest.raises(CheckpointUnavailableError):
        service.predict(b"")


def test_invalid_mapping_file_is_rejected(tmp_path: Path) -> None:
    invalid_mapping = tmp_path / "invalid.json"
    invalid_mapping.write_text(
        json.dumps(
            {
                "version": "1",
                "category": {"not-a-checkpoint-label": "Target"},
                "gender": {},
                "color": {},
                "style": {},
            }
        ),
        encoding="utf-8",
    )
    mapping = load_mapping(str(invalid_mapping))

    with pytest.raises(LabelMappingUnavailableError, match="unknown model labels"):
        validate_mapping_labels(mapping, ["Dress"], ["sleeveless"])


def test_malformed_mapping_file_is_rejected(tmp_path: Path) -> None:
    invalid_mapping = tmp_path / "invalid.json"
    invalid_mapping.write_text('{"category": []}', encoding="utf-8")

    with pytest.raises(LabelMappingUnavailableError, match="metadata"):
        load_mapping(str(invalid_mapping))


def test_invalid_mapping_is_reported_without_disabling_checkpoint(tmp_path: Path) -> None:
    checkpoint_path = (
        ML_ROOT
        / "artifacts"
        / "classification"
        / "experiments"
        / EXPERIMENTS["A"]
        / "checkpoints"
        / "best_model.pth"
    )
    if not checkpoint_path.is_file():
        pytest.skip("Local A checkpoint is not present")
    invalid_mapping = tmp_path / "invalid.json"
    invalid_mapping.write_text(
        json.dumps(
            {
                "version": "1",
                "category": {"unknown": "unknown"},
                "gender": {},
                "color": {},
                "style": {},
            }
        ),
        encoding="utf-8",
    )
    service = ClassificationService(
        str(checkpoint_path),
        mapping_path=str(invalid_mapping),
    )

    assert service.load()
    assert service.checkpoint_status == "loaded"
    assert service.label_mappings_status == "unavailable"
    assert service.label_mapping_message == "Label mappings do not match the checkpoint labels"
    prediction = service.predict(make_image_bytes())
    assert prediction["trendvastra_tags"]["category"] is None
    assert "Label mappings do not match the checkpoint labels" in prediction["warnings"]


def test_verified_category_mapping_preserves_all_checkpoint_names() -> None:
    checkpoint_path = (
        ML_ROOT
        / "artifacts"
        / "classification"
        / "experiments"
        / EXPERIMENTS["A"]
        / "checkpoints"
        / "best_model.pth"
    )
    if not checkpoint_path.is_file():
        pytest.skip("Local A checkpoint is not present")
    checkpoint = torch.load(checkpoint_path, map_location="cpu", weights_only=True)
    mapping = load_mapping(str(MAPPING_PATH))

    assert list(mapping["category"]) == checkpoint["category_labels"]
    assert all(
        mapping["category"][label] == label
        for label in checkpoint["category_labels"]
    )
    assert mapping["gender"] == {}
    assert mapping["color"] == {}
    assert mapping["style"] == {}


def test_readiness_distinguishes_alive_from_unloaded_model() -> None:
    test_app = FastAPI()
    test_app.include_router(health_router)
    test_app.state.classification_service = SimpleNamespace(
        model=None,
        checkpoint_status="unconfigured",
        label_mappings_status="unavailable",
        unmapped_tag_fields=["category", "gender", "color", "style"],
        unavailable_message="Classification checkpoint is not configured",
        label_mapping_message="Label mappings are unavailable",
    )

    with TestClient(test_app) as client:
        response = client.get("/ready")

    assert response.status_code == 503
    assert response.json() == {
        "status": "not_ready",
        "service_alive": True,
        "inference_ready": False,
        "checkpoint_status": "unconfigured",
        "label_mappings_status": "unavailable",
        "unmapped_tag_fields": ["category", "gender", "color", "style"],
        "message": "Classification checkpoint is not configured",
    }


def test_readiness_reports_degraded_mapping_without_disabling_inference() -> None:
    test_app = FastAPI()
    test_app.include_router(health_router)
    test_app.state.classification_service = SimpleNamespace(
        model=object(),
        checkpoint_status="loaded",
        label_mappings_status="partial",
        unmapped_tag_fields=["gender", "color", "style"],
        unavailable_message="",
        label_mapping_message=None,
    )

    with TestClient(test_app) as client:
        response = client.get("/ready")

    assert response.status_code == 200
    assert response.json()["status"] == "degraded"
    assert response.json()["service_alive"] is True
    assert response.json()["inference_ready"] is True
    assert response.json()["checkpoint_status"] == "loaded"
    assert response.json()["label_mappings_status"] == "partial"
    assert response.json()["unmapped_tag_fields"] == ["gender", "color", "style"]


def test_readiness_reports_unavailable_mapping_separately() -> None:
    test_app = FastAPI()
    test_app.include_router(health_router)
    test_app.state.classification_service = SimpleNamespace(
        model=object(),
        checkpoint_status="loaded",
        label_mappings_status="unavailable",
        unmapped_tag_fields=["category", "gender", "color", "style"],
        unavailable_message="",
        label_mapping_message="Label mappings are unavailable",
    )

    with TestClient(test_app) as client:
        response = client.get("/ready")

    assert response.status_code == 200
    assert response.json()["status"] == "degraded"
    assert response.json()["inference_ready"] is True
    assert response.json()["label_mappings_status"] == "unavailable"
    assert response.json()["message"] == "Label mappings are unavailable"
