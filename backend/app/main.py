"""漢字復習アプリの API。"""

from __future__ import annotations

import hashlib
import secrets
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, Field, StringConstraints

from . import kanji, suggest
from .deps import FamilyDep, StoreDep
from .kanji import InputError
from .store import ConflictError, Item, Store, update
from .worksheet import LAYOUT_VERSION, PER_PAGE, Question, layout_question, render

app = FastAPI(title="kanji-review", docs_url=None, redoc_url=None, openapi_url=None)

Grade = Annotated[int, Field(ge=1, le=6)]
Kind = Literal["blank", "shape", "homophone", "okurigana"]


class ChildInput(BaseModel):
    nickname: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20)]
    grade: Grade


class Child(ChildInput):
    id: str


class EntryContent(BaseModel):
    word: str = Field(max_length=100)
    reading: str = Field(max_length=100)
    sentence: str = Field(default="", max_length=200)


class EntryInput(EntryContent):
    kind: Kind | None = None


class Entry(BaseModel):
    id: str
    word: str
    reading: str
    sentence: str
    kind: Kind | None
    miss_count: int
    last_missed_at: str
    last_printed_at: str | None


class SheetInput(BaseModel):
    # 省略すると、まだ印刷していないもの、前の印刷が古いもの、間違いが多いものの順に選ぶ
    entry_ids: list[str] | None = Field(default=None, min_length=1, max_length=PER_PAGE * 3)
    limit: int = Field(default=PER_PAGE, ge=1, le=PER_PAGE * 3)


class Sheet(BaseModel):
    id: str
    created_at: str
    question_count: int


class SheetCreated(Sheet):
    # 学年を下げたときなど、未習の漢字があって出題しなかった言葉
    skipped: list[str]


class Candidate(BaseModel):
    word: str
    reading: str


class SuggestInput(BaseModel):
    word: str = Field(max_length=100)


@app.exception_handler(InputError)
def input_error(_: Request, exc: InputError) -> JSONResponse:
    return JSONResponse({"detail": str(exc)}, 422)


@app.exception_handler(ConflictError)
def conflict_error(_: Request, __: ConflictError) -> JSONResponse:
    return JSONResponse({"detail": "同時に更新されました。もう一度お試しください"}, 409)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _child(store: Store, family: str, child_id: str) -> Child:
    item = store.get(family, f"CHILD#{child_id}")
    if item is None:
        raise HTTPException(404, "子供が見つかりません")
    return Child(**item)


def _check_learned(text: str, grade: int, what: str) -> None:
    if chars := kanji.unlearned(text, grade):
        raise InputError(f"{what}に小学{grade}年生までに習わない漢字があります: {'、'.join(chars)}")


def _checked(content: EntryContent, grade: int) -> tuple[str, str, str]:
    """登録できる内容か確かめる。プリントに収まることもここで確かめる。"""
    word = kanji.clean_word(content.word)
    reading = kanji.clean_reading(content.reading)
    _check_learned(word, grade, "言葉")
    sentence = kanji.clean_sentence(content.sentence) if content.sentence.strip() else ""
    question = _question(word, reading, sentence)
    _check_learned(question.before + question.after, grade, "例文")
    layout_question(question, 0)
    return word, reading, sentence


def _question(word: str, reading: str, sentence: str) -> Question:
    before, after = kanji.split_sentence(sentence, word) if sentence else ("", "")
    return Question(word, reading, before, after)


@app.get("/api/health")
def health() -> dict[str, bool]:
    return {"ok": True}


@app.get("/api/children")
def list_children(store: StoreDep, family: FamilyDep) -> list[Child]:
    return [Child(**item) for item in store.query(family, "CHILD#")]


@app.post("/api/children", status_code=201)
def create_child(body: ChildInput, store: StoreDep, family: FamilyDep) -> Child:
    child = Child(id=secrets.token_hex(8), **body.model_dump())
    store.put(family, f"CHILD#{child.id}", child.model_dump())
    return child


@app.put("/api/children/{child_id}")
def update_child(child_id: str, body: ChildInput, store: StoreDep, family: FamilyDep) -> Child:
    item = update(
        store, family, f"CHILD#{child_id}", lambda old: {**old, **body.model_dump()} if old else None
    )
    if item is None:
        raise HTTPException(404, "子供が見つかりません")
    return Child(**item)


@app.delete("/api/children/{child_id}", status_code=204)
def delete_child(child_id: str, store: StoreDep, family: FamilyDep) -> None:
    _child(store, family, child_id)
    for kind in ("ENTRY", "SHEET"):
        for item in store.query(family, f"{kind}#{child_id}#"):
            store.delete(family, f"{kind}#{child_id}#{item['id']}")
    store.delete(family, f"CHILD#{child_id}")


@app.get("/api/children/{child_id}/entries")
def list_entries(child_id: str, store: StoreDep, family: FamilyDep) -> list[Entry]:
    _child(store, family, child_id)
    entries = [Entry(**item) for item in store.query(family, f"ENTRY#{child_id}#")]
    return sorted(entries, key=lambda e: e.last_missed_at, reverse=True)


@app.post("/api/children/{child_id}/entries", status_code=201)
def record_mistake(child_id: str, body: EntryInput, store: StoreDep, family: FamilyDep) -> Entry:
    """間違えた言葉を記録する。登録済みの言葉なら、間違えた回数を増やす。"""
    word, reading, sentence = _checked(body, _child(store, family, child_id).grade)
    entry_id = hashlib.sha256(f"{word}\n{reading}".encode()).hexdigest()[:16]

    def change(old: Item | None) -> Item:
        base = old or {
            "id": entry_id,
            "word": word,
            "reading": reading,
            "miss_count": 0,
            "last_printed_at": None,
        }
        return {
            **base,
            "sentence": sentence or base.get("sentence", ""),
            "kind": body.kind or base.get("kind"),
            "miss_count": base["miss_count"] + 1,
            "last_missed_at": _now(),
        }

    item = update(store, family, f"ENTRY#{child_id}#{entry_id}", change)
    assert item is not None
    return Entry(**item)


class SentenceInput(BaseModel):
    sentence: str = Field(max_length=200)


@app.put("/api/children/{child_id}/entries/{entry_id}")
def update_sentence(
    child_id: str, entry_id: str, body: SentenceInput, store: StoreDep, family: FamilyDep
) -> Entry:
    grade = _child(store, family, child_id).grade

    def change(old: Item | None) -> Item | None:
        if old is None:
            return None
        content = EntryContent(word=old["word"], reading=old["reading"], sentence=body.sentence)
        return {**old, "sentence": _checked(content, grade)[2]}

    item = update(store, family, f"ENTRY#{child_id}#{entry_id}", change)
    if item is None:
        raise HTTPException(404, "記録が見つかりません")
    return Entry(**item)


@app.delete("/api/children/{child_id}/entries/{entry_id}", status_code=204)
def delete_entry(child_id: str, entry_id: str, store: StoreDep, family: FamilyDep) -> None:
    store.delete(family, f"ENTRY#{child_id}#{entry_id}")


@app.get("/api/children/{child_id}/sheets")
def list_sheets(child_id: str, store: StoreDep, family: FamilyDep) -> list[Sheet]:
    _child(store, family, child_id)
    sheets = [
        Sheet(id=item["id"], created_at=item["created_at"], question_count=len(item["questions"]))
        for item in store.query(family, f"SHEET#{child_id}#")
    ]
    return sorted(sheets, key=lambda s: s.created_at, reverse=True)


@app.post("/api/children/{child_id}/sheets", status_code=201)
def create_sheet(child_id: str, body: SheetInput, store: StoreDep, family: FamilyDep) -> SheetCreated:
    grade = _child(store, family, child_id).grade
    entries = [Entry(**item) for item in store.query(family, f"ENTRY#{child_id}#")]
    if body.entry_ids is not None:
        by_id = {e.id: e for e in entries}
        entries = [by_id[i] for i in dict.fromkeys(body.entry_ids) if i in by_id]
    else:
        entries.sort(key=lambda e: (e.last_printed_at or "", -e.miss_count, e.last_missed_at))
    skipped = [e.word for e in entries if kanji.unlearned(e.word + e.sentence, grade)]
    entries = [e for e in entries if not kanji.unlearned(e.word + e.sentence, grade)]
    if body.entry_ids is None:
        entries = entries[: body.limit]
    if not entries:
        raise InputError("プリントにできる漢字がありません")

    # あとで記録を変えても同じプリントを出せるように、問題を写して保存する
    questions = []
    for e in entries:
        q = _question(e.word, e.reading, e.sentence)
        questions.append(
            {"entry_id": e.id, "word": q.word, "reading": q.reading, "before": q.before, "after": q.after}
        )
    now = _now()
    sheet = {
        "id": secrets.token_hex(8),
        "created_at": now,
        "layout_version": LAYOUT_VERSION,
        "questions": questions,
    }
    store.put(family, f"SHEET#{child_id}#{sheet['id']}", sheet)
    for e in entries:
        update(
            store,
            family,
            f"ENTRY#{child_id}#{e.id}",
            lambda old: {**old, "last_printed_at": now} if old else None,
        )
    return SheetCreated(id=str(sheet["id"]), created_at=now, question_count=len(questions), skipped=skipped)


@app.get("/api/children/{child_id}/sheets/{sheet_id}/html")
def sheet_html(child_id: str, sheet_id: str, store: StoreDep, family: FamilyDep) -> HTMLResponse:
    sheet = store.get(family, f"SHEET#{child_id}#{sheet_id}")
    if sheet is None:
        raise HTTPException(404, "プリントが見つかりません")
    questions = [Question(q["word"], q["reading"], q["before"], q["after"]) for q in sheet["questions"]]
    return HTMLResponse(render(sheet["id"], questions))


@app.get("/api/kanji/{char}")
def kanji_candidates(char: str, _: FamilyDep) -> list[Candidate]:
    return [Candidate(word=w, reading=r) for w, r in kanji.candidates(char)]


@app.post("/api/children/{child_id}/suggest")
def suggest_sentences(
    child_id: str, body: SuggestInput, store: StoreDep, family: FamilyDep
) -> suggest.Suggestion:
    grade = _child(store, family, child_id).grade
    word = kanji.clean_word(body.word)
    _check_learned(word, grade, "言葉")
    if not suggest.enabled():
        raise HTTPException(503, "例文の自動作成は設定されていません。例文を入力してください")
    try:
        return suggest.suggest(word, grade)
    except suggest.SuggestError as exc:
        raise HTTPException(502, "例文を作れませんでした。もう一度試すか、例文を入力してください") from exc
