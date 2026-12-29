import json
import time
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any

import anthropic
import boto3
import httpx2
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from moto import mock_aws

from app import deps, suggest
from app.main import app
from app.store import ConflictError, DynamoStore, LocalStore, Store, update

KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
ISSUER = "https://cognito-idp.ap-northeast-1.amazonaws.com/pool"


@pytest.fixture(params=["local", "dynamo"])
def store(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> Iterator[Store]:
    if request.param == "local":
        yield LocalStore()
        return
    monkeypatch.setenv("AWS_DEFAULT_REGION", "ap-northeast-1")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    with mock_aws():
        boto3.client("dynamodb").create_table(
            TableName="t",
            BillingMode="PAY_PER_REQUEST",
            KeySchema=[
                {"AttributeName": "PK", "KeyType": "HASH"},
                {"AttributeName": "SK", "KeyType": "RANGE"},
            ],
            AttributeDefinitions=[
                {"AttributeName": "PK", "AttributeType": "S"},
                {"AttributeName": "SK", "AttributeType": "S"},
            ],
        )
        yield DynamoStore("t")


def test_保存(store: Store) -> None:
    saved = store.put("p", "A#1", {"n": 1, "list": [{"x": 2}]})
    assert store.get("p", "A#1") == saved == {"n": 1, "list": [{"x": 2}], "version": 1}
    with pytest.raises(ConflictError):
        store.put("p", "A#1", {"n": 9})
    store.put("p", "A#1", {**saved, "n": 2})
    with pytest.raises(ConflictError):
        store.put("p", "A#1", {**saved, "n": 3})
    store.put("p", "B#1", {"n": 0})
    assert [i["n"] for i in store.query("p", "A#")] == [2]
    assert store.query("other", "A#") == []
    store.delete("p", "A#1")
    assert store.get("p", "A#1") is None


def test_同時の更新を失わない(store: Store) -> None:
    store.put("p", "x", {"n": 0})
    interrupted = False

    def change(old: dict[str, Any] | None) -> dict[str, Any]:
        nonlocal interrupted
        assert old is not None
        if not interrupted:
            interrupted = True
            store.put("p", "x", {**old, "n": old["n"] + 10})
        return {**old, "n": old["n"] + 1}

    result = update(store, "p", "x", change)
    assert result is not None and result["n"] == 11


def token(**changes: Any) -> str:
    claims = {
        "sub": "user",
        "aud": "client",
        "iss": ISSUER,
        "token_use": "id",
        "exp": time.time() + 60,
        **changes,
    }
    return jwt.encode(claims, KEY, algorithm="RS256")


@pytest.fixture
def auth_client(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.delenv("APP_ENV", raising=False)
    monkeypatch.setenv("COGNITO_USER_POOL_ID", "pool")
    monkeypatch.setenv("COGNITO_CLIENT_ID", "client")
    keys = SimpleNamespace(get_signing_key_from_jwt=lambda _: KEY.public_key())
    monkeypatch.setattr(deps, "_jwks", lambda _: keys)
    memory = LocalStore()
    memory.put("USER#user", "MEMBERSHIP", {"family_id": "f"})
    app.dependency_overrides[deps.get_store] = lambda: memory
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.mark.parametrize(
    ("changes", "status"),
    [
        ({}, 200),
        ({"sub": "stranger"}, 403),
        ({"aud": "other"}, 401),
        ({"iss": "https://example.com"}, 401),
        ({"token_use": "access"}, 401),
        ({"exp": 1}, 401),
    ],
)
def test_ログインの確認(auth_client: TestClient, changes: dict[str, Any], status: int) -> None:
    r = auth_client.get("/api/children", headers={"Authorization": f"Bearer {token(**changes)}"})
    assert r.status_code == status


def test_ログインしていない(auth_client: TestClient) -> None:
    assert auth_client.get("/api/children").status_code == 401


def test_AWS上ではログインを省けない(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("AWS_LAMBDA_FUNCTION_NAME", "f")
    with pytest.raises(RuntimeError):
        deps.is_local()


def _bedrock(monkeypatch: pytest.MonkeyPatch, text: str, stop_reason: str) -> list[httpx2.Request]:
    requests: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        return httpx2.Response(
            200,
            json={
                "id": "m",
                "type": "message",
                "role": "assistant",
                "model": "test",
                "content": [{"type": "text", "text": text}],
                "stop_reason": stop_reason,
                "stop_sequence": None,
                "usage": {"input_tokens": 1, "output_tokens": 1},
            },
        )

    client = anthropic.AnthropicBedrock(
        aws_region="ap-northeast-1",
        aws_access_key="testing",
        aws_secret_key="testing",
        http_client=httpx2.Client(transport=httpx2.MockTransport(handler)),
    )
    monkeypatch.setenv("BEDROCK_MODEL_ID", "test-model")
    monkeypatch.setattr(suggest, "_client", lambda: client)
    return requests


def test_Bedrockの呼び出し(monkeypatch: pytest.MonkeyPatch) -> None:
    segments = [{"text": "太い", "reading": "ふとい"}, {"text": "木。", "reading": "き"}]
    text = json.dumps({"reading": "ふとい", "sentences": [{"segments": segments}]})
    requests = _bedrock(monkeypatch, text, "end_turn")
    assert suggest.suggest("太い", 2) == suggest.Suggestion(reading="ふとい", sentences=["太い木。"])
    body = json.loads(requests[0].content)
    assert "test-model" in str(requests[0].url)
    assert body["output_config"]["effort"] == "low" and "format" in body["output_config"]


@pytest.mark.parametrize(("text", "stop"), [("{", "max_tokens"), ("", "refusal")])
def test_Bedrockの出力が使えない(monkeypatch: pytest.MonkeyPatch, text: str, stop: str) -> None:
    _bedrock(monkeypatch, text, stop)
    with pytest.raises(suggest.SuggestError):
        suggest.suggest("太い", 2)
