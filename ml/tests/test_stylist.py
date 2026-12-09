import json

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.schemas.stylist import StylistResponse
from app.services.stylist import StylistInvalidResponse, StylistUnavailable, parse_response


def test_response_requires_unique_catalogue_ids():
    assert parse_response('{"reply":"Try layering.","product_ids":[1]}', {1}).product_ids == [1]
    for text in ['{}', '{"reply":"x","product_ids":[2]}', '{"reply":"x","product_ids":[1,1]}', 'not json']:
        with pytest.raises(StylistInvalidResponse):
            parse_response(text, {1})
    for reply in ["Try the Example Shirt.", "Costs ₹500.", "x"]:
        parsed = parse_response(json.dumps({"reply": reply, "product_ids": []}), {1}, ["Example Shirt"])
        assert "Example Shirt" not in parsed.reply and "₹" not in parsed.reply


def test_unverified_sentences_are_dropped_not_fatal():
    text = json.dumps({"reply": "Keep it simple. The Example Shirt costs ₹500. Add neutral shoes.", "product_ids": [1]})
    assert parse_response(text, {1}, ["Example Shirt"]).reply == "Keep it simple. Add neutral shoes."


def test_ground_reply_drops_unselected_garments_and_colours():
    from types import SimpleNamespace
    from app.services.stylist import ground_reply

    dress = SimpleNamespace(category="Dresses", color="Cream")
    reply = "A cream dress suits the farewell. Add loafers and a blazer. A red belt works too. It pairs with your black shirt."
    assert ground_reply(reply, [dress], "outfit using a black shirt") == "A cream dress suits the farewell. It pairs with your black shirt."
    assert ground_reply("Wear loafers.", [], "") == "Wear loafers."


def test_api_provider_failures_and_validation(monkeypatch):
    class Provider:
        def generate(self, payload):
            if payload.message == "unavailable":
                raise StylistUnavailable()
            if payload.message == "invalid":
                raise StylistInvalidResponse()
            return StylistResponse(reply="Try layering.", product_ids=[])

    with TestClient(app) as client:
        client.app.state.stylist_provider = None
        assert client.post("/api/v1/stylist/reply", json={"message": "hello"}).status_code == 503
        client.app.state.stylist_provider = Provider()
        assert client.post("/api/v1/stylist/reply", json={"message": ""}).status_code == 422
        assert client.post("/api/v1/stylist/reply", json={"message": "unavailable"}).status_code == 503
        assert client.post("/api/v1/stylist/reply", json={"message": "invalid"}).status_code == 502
        response = client.post("/api/v1/stylist/reply", json={"message": "hello"})
        assert response.json() == {"reply": "Try layering.", "product_ids": []}

        async def timeout(coroutine, timeout):
            coroutine.close()
            raise TimeoutError()

        monkeypatch.setattr("app.api.stylist.asyncio.wait_for", timeout)
        assert client.post("/api/v1/stylist/reply", json={"message": "hello"}).status_code == 504
