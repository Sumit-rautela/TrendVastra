from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_root_returns_service_information() -> None:
    response = client.get("/")

    assert response.status_code == 200
    assert response.json() == {
        "status": "running",
        "service": "TrendVastra ML Service",
        "version": "1.0.0",
    }


def test_health_returns_healthy_status() -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "healthy"


def test_health_contains_service_name_and_version() -> None:
    response = client.get("/health")

    assert response.json()["service"] == "TrendVastra ML Service"
    assert response.json()["version"] == "1.0.0"
