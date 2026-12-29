from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app import suggest
from app.deps import get_family, get_store
from app.main import app
from app.store import LocalStore

family = "FAMILY#a"


@pytest.fixture
def client() -> Iterator[TestClient]:
    global family
    family = "FAMILY#a"
    store = LocalStore()
    app.dependency_overrides[get_store] = lambda: store
    app.dependency_overrides[get_family] = lambda: family
    yield TestClient(app)
    app.dependency_overrides.clear()


def add_child(client: TestClient, grade: int = 3) -> str:
    return str(client.post("/api/children", json={"nickname": "テスト", "grade": grade}).json()["id"])


def add(client: TestClient, child: str, word: str, reading: str, sentence: str = "") -> dict[str, object]:
    r = client.post(
        f"/api/children/{child}/entries", json={"word": word, "reading": reading, "sentence": sentence}
    )
    assert r.status_code == 201, r.text
    result: dict[str, object] = r.json()
    return result


def test_同じ言葉は回数を増やす(client: TestClient) -> None:
    child = add_child(client)
    add(client, child, "学校", "がっこう", "学校へ行く。")
    entry = add(client, child, "学校", "がっこう")
    assert entry["miss_count"] == 2 and entry["sentence"] == "学校へ行く。"
    assert len(client.get(f"/api/children/{child}/entries").json()) == 1


def test_子供ごとに分かれ_消すと記録も消える(client: TestClient) -> None:
    a, b = add_child(client), add_child(client)
    add(client, a, "学校", "がっこう")
    assert client.get(f"/api/children/{b}/entries").json() == []
    assert client.delete(f"/api/children/{a}").status_code == 204
    assert client.get(f"/api/children/{a}/entries").status_code == 404
    store = app.dependency_overrides[get_store]()
    assert store.query(family, "ENTRY#") == []


def test_ほかの家族からは見えない(client: TestClient) -> None:
    global family
    child = add_child(client)
    add(client, child, "学校", "がっこう")
    sheet = client.post(f"/api/children/{child}/sheets", json={}).json()["id"]
    family = "FAMILY#b"
    assert client.get("/api/children").json() == []
    for path in ("entries", "sheets", f"sheets/{sheet}/html"):
        assert client.get(f"/api/children/{child}/{path}").status_code == 404
    assert client.delete(f"/api/children/{child}").status_code == 404


@pytest.mark.parametrize(
    "body",
    [
        {"word": "図書館", "reading": "としょかん"},
        {"word": "本", "reading": "ほん", "sentence": "図書館の本。"},
        {"word": "本", "reading": "ほん", "sentence": "ノートに書く。"},
        {"word": "本", "reading": "hon"},
    ],
)
def test_登録できない内容(client: TestClient, body: dict[str, str]) -> None:
    child = add_child(client, grade=2)
    r = client.post(f"/api/children/{child}/entries", json=body)
    assert r.status_code == 422 and isinstance(r.json()["detail"], str)


def test_プリントを作る(client: TestClient) -> None:
    child = add_child(client)
    add(client, child, "学校", "がっこう", "学校へ行く。")
    add(client, child, "太い", "ふとい", "太い木がある。")
    first = client.post(f"/api/children/{child}/sheets", json={"limit": 1}).json()
    assert first["question_count"] == 1
    second = client.post(f"/api/children/{child}/sheets", json={"limit": 1}).json()
    pages = [client.get(f"/api/children/{child}/sheets/{s['id']}/html").text for s in (first, second)]
    # 印刷していないものから出る
    assert sorted("学校" in p for p in pages) == [False, True]
    assert "テスト" not in pages[0] + pages[1]
    assert len(client.get(f"/api/children/{child}/sheets").json()) == 2


def test_学年を下げたら未習の言葉は出ない(client: TestClient) -> None:
    child = add_child(client, grade=3)
    add(client, child, "図書館", "としょかん")
    add(client, child, "学校", "がっこう")
    client.put(f"/api/children/{child}", json={"nickname": "テスト", "grade": 2})
    sheet = client.post(f"/api/children/{child}/sheets", json={}).json()
    assert sheet["question_count"] == 1 and sheet["skipped"] == ["図書館"]


def test_例文の候補は未習の漢字を開く(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    def sentence(*segments: tuple[str, str]) -> suggest.Sentence:
        return suggest.Sentence(segments=[suggest.Segment(text=t, reading=r) for t, r in segments])

    output = suggest.Output(
        reading="ほん",
        sentences=[
            sentence(("図書館", "としょかん"), ("の", ""), ("本", "ほん"), ("。", "")),
            sentence(("本", "ほん"), ("と", ""), ("本", "ほん"), ("。", "")),
            sentence(("<script>", ""), ("本", "ほん")),
            sentence(("館", "kan"), ("の", ""), ("本", "ほん")),
        ],
    )
    monkeypatch.setenv("BEDROCK_MODEL_ID", "test")
    monkeypatch.setattr(suggest, "_ask", lambda word, grade: output)
    child = add_child(client, grade=2)
    r = client.post(f"/api/children/{child}/suggest", json={"word": "本"})
    assert r.json() == {"reading": "ほん", "sentences": ["としょかんの本。"]}


def test_AIの設定がないとき(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("BEDROCK_MODEL_ID", raising=False)
    child = add_child(client)
    assert client.post(f"/api/children/{child}/suggest", json={"word": "本"}).status_code == 503
