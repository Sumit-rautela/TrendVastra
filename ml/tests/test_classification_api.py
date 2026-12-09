from io import BytesIO

from fastapi.testclient import TestClient
from PIL import Image
import torch

from app.main import app, settings as app_settings
from app.services.category_scope import build_category_training_scope


def make_image_bytes() -> bytes:
    buffer = BytesIO()
    Image.new("RGB", (32, 32), color=(120, 80, 40)).save(buffer, format="PNG")
    return buffer.getvalue()


def test_invalid_file_format_returns_415() -> None:
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/classification/predict",
            files={"file": ("test.txt", b"not an image", "text/plain")},
        )
    assert response.status_code == 415


def test_invalid_image_content_returns_422() -> None:
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/classification/predict",
            files={"file": ("test.png", b"not an image", "image/png")},
        )
    assert response.status_code in (422, 503)


def test_valid_image_is_controlled_when_checkpoint_is_unavailable(monkeypatch) -> None:
    with TestClient(app) as client:
        classifier = client.app.state.classification_service
        monkeypatch.setattr(classifier, "model", None)
        monkeypatch.setattr(classifier, "_load_error", "Classification checkpoint is unavailable")
        response = client.post(
            "/api/v1/classification/predict",
            files={"file": ("test.png", make_image_bytes(), "image/png")},
        )
    assert response.status_code == 503
    assert response.json()["status"] == "unavailable"


def test_valid_image_when_prediction_service_is_available(monkeypatch) -> None:
    def fake_predict(_bytes, include_all_attributes=False):
        response = {
            "model_version": "test",
            "category": {"label": "Test", "confidence": 0.9},
            "top_categories": [{"label": "Test", "confidence": 0.9}],
            "attributes": [{"label": "Test", "confidence": 0.8}],
            "trendvastra_tags": {},
            "warnings": [],
        }
        if include_all_attributes:
            response["all_attributes"] = [
                {"label": "Test", "confidence": 0.8},
                {"label": "Other", "confidence": 0.2},
            ]
        return response

    with TestClient(app) as client:
        classifier = client.app.state.classification_service
        monkeypatch.setattr(classifier, "predict", fake_predict)
        response = client.post(
            "/api/v1/classification/predict",
            files={"file": ("test.png", make_image_bytes(), "image/png")},
        )
        detailed_response = client.post(
            "/api/v1/classification/predict?include_all_attributes=true",
            files={"file": ("test.png", make_image_bytes(), "image/png")},
        )
    assert response.status_code == 200
    assert response.json()["category"]["label"] == "Test"
    assert response.json()["attributes"] == [{"label": "Test", "confidence": 0.8}]
    assert "all_attributes" not in response.json()
    assert detailed_response.status_code == 200
    assert detailed_response.json()["attributes"] == response.json()["attributes"]
    assert len(detailed_response.json()["all_attributes"]) == 2
    assert all(
        0.0 <= item["confidence"] <= 1.0
        for item in detailed_response.json()["all_attributes"]
    )


def test_configured_mapping_tags_and_warnings_are_returned(monkeypatch) -> None:
    class FixedModel:
        def __call__(self, _image):
            return torch.tensor([[5.0]]), torch.tensor([[5.0, -5.0]])

    # Keep this test independent of a developer's local CLASSIFICATION_EXPERIMENT setting.
    monkeypatch.setattr(app_settings, "classification_experiment", None)
    monkeypatch.setattr(app_settings, "classification_checkpoint", None)

    with TestClient(app) as client:
        classifier = client.app.state.classification_service
        classifier.model = FixedModel()
        classifier.category_labels = ["top"]
        classifier.attribute_labels = ["sleeveless", "striped"]
        classifier.model_version = "mapping-test"
        classifier.image_size = 16
        classifier.device = torch.device("cpu")
        classifier.threshold = 0.5
        classifier.top_k = 1
        classifier.mapping = {
            "category": {"top": "mapped-top"},
            "gender": {"sleeveless": "mapped-gender"},
            "color": {},
            "style": {},
            "threshold": 0.5,
            "limitations": ["mapping limitation retained"],
        }

        response = client.post(
            "/api/v1/classification/predict",
            files={"file": ("test.png", make_image_bytes(), "image/png")},
        )

    assert response.status_code == 200
    body = response.json()
    assert body["trendvastra_tags"] == {
        "gender": "mapped-gender",
        "color": None,
        "style": None,
        "category": "mapped-top",
    }
    assert "mapping limitation retained" in body["warnings"]


def test_inference_uses_supported_scope_reverse_mapping() -> None:
    class FixedModel:
        def __call__(self, _image):
            return torch.tensor([[1.0, 5.0]]), torch.tensor([[5.0]])

    with TestClient(app) as client:
        classifier = client.app.state.classification_service
        classifier.model = FixedModel()
        classifier.category_labels = ["Top", "Skirt"]
        classifier.category_scope = build_category_training_scope(
            ["Top", "Cape", "Skirt"],
            [4, 0, 2],
        )
        classifier.attribute_labels = ["tag"]
        classifier.image_size = 16
        classifier.device = torch.device("cpu")
        classifier.threshold = 0.5
        classifier.top_k = 2

        result = classifier.predict(make_image_bytes(), include_all_attributes=True)

    assert result["category"]["label"] == "Skirt"
    assert [item["label"] for item in result["top_categories"]] == ["Skirt", "Top"]
    assert all(item["label"] != "Cape" for item in result["top_categories"])
    assert result["all_attributes"] == [{"label": "tag", "confidence": 0.9933071732521057}]


def test_configured_upload_size_and_pixel_limits_are_enforced(monkeypatch) -> None:
    with TestClient(app) as client:
        settings = client.app.state.settings
        monkeypatch.setattr(settings, "classification_max_file_size", 4)
        size_response = client.post(
            "/api/v1/classification/predict",
            files={"file": ("test.png", make_image_bytes(), "image/png")},
        )

        monkeypatch.setattr(settings, "classification_max_file_size", 1024 * 1024)
        monkeypatch.setattr(settings, "classification_max_image_pixels", 100)
        image = BytesIO()
        Image.new("RGB", (32, 32)).save(image, format="PNG")
        pixel_response = client.post(
            "/api/v1/classification/predict",
            files={"file": ("large.png", image.getvalue(), "image/png")},
        )
        monkeypatch.setattr(settings, "classification_max_image_pixels", 25_000_000)
        monkeypatch.setattr(settings, "classification_max_image_dimension", 16)
        dimension_response = client.post(
            "/api/v1/classification/predict",
            files={"file": ("large.png", image.getvalue(), "image/png")},
        )

    assert size_response.status_code == 413
    assert pixel_response.status_code == 413
    assert dimension_response.status_code == 413
