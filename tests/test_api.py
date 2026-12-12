import pytest
from fastapi.testclient import TestClient

from app import bedrock, main
from app.config import Settings

EMPTY = Settings(
    _env_file=None,
    aws_region="us-east-1",
    bedrock_model_id="model",
    knowledge_base_id="",
    guardrail_id="",
    guardrail_version="",
)


@pytest.fixture
def client(monkeypatch):
    def no_aws(service):
        raise AssertionError("The test tried to call AWS")

    monkeypatch.setattr(main, "get_settings", lambda: EMPTY)
    monkeypatch.setattr(bedrock, "get_settings", lambda: EMPTY)
    monkeypatch.setattr(bedrock, "get_client", no_aws)
    return TestClient(main.app, base_url="http://127.0.0.1")


def test_page_loads(client):
    assert client.get("/").status_code == 200
    assert client.get("/static/app.js").status_code == 200


def test_config_lists_problems_per_stage(client):
    body = client.get("/api/config").json()
    assert [stage["id"] for stage in body["stages"]] == [1, 2, 3, 4]
    assert [problem["stage"] for problem in body["problems"]] == [3, 4]


@pytest.mark.parametrize("stage", [3, 4])
def test_missing_config_is_a_friendly_error(client, stage):
    response = client.post("/api/chat", json={"stage": stage, "message": "Hi"})
    assert response.status_code == 503
    error = response.json()["error"]
    assert error["code"] == "config_missing"
    assert "KNOWLEDGE_BASE_ID" in error["message"]


@pytest.mark.parametrize(
    "change",
    [
        {"stage": 0},
        {"stage": 5},
        {"message": "   "},
        {"message": "x" * 2001},
        {"temperature": 1.1},
        {"system_prompt": "x" * 4001},
    ],
)
def test_invalid_requests_are_rejected(client, change):
    response = client.post("/api/chat", json={"stage": 1, "message": "Hi", **change})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_request"


def test_other_hosts_are_rejected(client):
    response = client.get("/api/config", headers={"host": "evil.example"})
    assert response.status_code == 400
