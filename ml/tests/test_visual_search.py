import json
from io import BytesIO

import httpx
import numpy as np
import pytest
import torch
from fastapi.testclient import TestClient
from PIL import Image

from app.main import app
from app.services.visual_search import (
    DIMENSION,
    VisualSearchService,
    VisualSearchUnavailable,
    catalogue_image_url,
    decode_image,
    rebuild_index,
)


def image_bytes(color="red"):
    buffer = BytesIO()
    Image.new("RGB", (16, 16), color).save(buffer, "PNG")
    return buffer.getvalue()


class FakeModel:
    def eval(self):
        return self

    def encode_image(self, tensors):
        vectors = torch.zeros((len(tensors), DIMENSION))
        vectors[:, :2] = tensors[:, :2]
        return vectors


def fake_clip(monkeypatch):
    calls = []

    def load(*args, **kwargs):
        calls.append((args, kwargs))
        return FakeModel(), None, lambda image: torch.tensor([
            float(np.asarray(image)[0, 0, 0]),
            float(np.asarray(image)[0, 0, 1]),
        ])

    monkeypatch.setattr("app.services.visual_search.open_clip.create_model_and_transforms", load)
    monkeypatch.setattr("app.services.visual_search.hf_hub_download", lambda **kwargs: "test.safetensors")
    return calls


def test_model_loads_once_and_normalizes(monkeypatch, tmp_path):
    monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
    calls = fake_clip(monkeypatch)
    service = VisualSearchService(tmp_path)
    vectors = service.embed([decode_image(image_bytes()), decode_image(image_bytes("green"))])
    service.embed([decode_image(image_bytes())])
    assert len(calls) == 1
    assert service.device.type == "cpu"
    assert vectors.shape == (2, DIMENSION)
    assert np.allclose(np.linalg.norm(vectors, axis=1), 1)


def test_rebuild_persist_search_and_corruption(monkeypatch, tmp_path):
    fake_clip(monkeypatch)
    manifest = tmp_path / "catalogue.json"
    manifest.write_text(json.dumps({"products": [
        {"product_id": 11, "image_url": "/catalogue/red.png"},
        {"product_id": 12, "image_url": "/catalogue/green.png"},
        {"product_id": 13, "image_url": "/catalogue/missing.png"},
    ]}), encoding="utf-8")
    original_client = httpx.Client

    def make_client(**kwargs):
        def respond(request):
            if request.url.path.endswith("missing.png"):
                return httpx.Response(404)
            return httpx.Response(200, content=image_bytes("red" if "red" in request.url.path else "green"))
        return original_client(transport=httpx.MockTransport(respond), **kwargs)

    monkeypatch.setattr("app.services.visual_search.httpx.Client", make_client)
    assert rebuild_index(manifest, tmp_path, "http://localhost:5000", 2) == (2, 1)
    service = VisualSearchService(tmp_path)
    results = service.search(decode_image(image_bytes("green")), 8, -1)["results"]
    assert [item["product_id"] for item in results] == [12, 11]
    assert results[0]["similarity"] == pytest.approx(1.0)
    metadata = json.loads((tmp_path / "current.json").read_text())
    malformed = {**metadata, "products": ["not a product", "also not a product"]}
    (tmp_path / "current.json").write_text(json.dumps(malformed))
    with pytest.raises(VisualSearchUnavailable):
        service.load_index()
    (tmp_path / "current.json").write_text(json.dumps(metadata))
    (tmp_path / metadata["index_file"]).write_bytes(b"corrupt")
    service = VisualSearchService(tmp_path)
    with pytest.raises(VisualSearchUnavailable):
        service.load_index()


def test_missing_index_and_invalid_images(tmp_path):
    with pytest.raises(VisualSearchUnavailable):
        VisualSearchService(tmp_path).load_index()
    with pytest.raises(ValueError):
        decode_image(b"not an image")
    for path in ["/catalogue/../secret", "http://169.254.169.254/metadata", "//evil.test/a"]:
        with pytest.raises(ValueError):
            catalogue_image_url(path, "http://127.0.0.1:5000")


def test_model_download_failure_is_controlled(monkeypatch, tmp_path):
    def fail(**kwargs):
        raise FileNotFoundError("missing checkpoint")
    monkeypatch.setattr("app.services.visual_search.hf_hub_download", fail)
    with pytest.raises(VisualSearchUnavailable):
        VisualSearchService(tmp_path).load_model()


def test_search_api_validates_image_and_uses_service(monkeypatch):
    with TestClient(app) as client:
        service = client.app.state.visual_search_service
        monkeypatch.setattr(service, "search", lambda image, top_k, minimum_similarity: {
            "model_version": "test", "index_version": "v1",
            "results": [{"product_id": 9, "similarity": 0.75, "rank": 1}],
        })
        bad = client.post("/api/v1/visual-search/search", files={"file": ("x.png", b"bad", "image/png")})
        assert bad.status_code == 422
        good = client.post("/api/v1/visual-search/search", files={"file": ("x.png", image_bytes(), "image/png")})
        assert good.status_code == 200
        assert good.json()["results"][0]["product_id"] == 9
        assert client.post("/api/v1/visual-search/index/rebuild").status_code == 404
