import pytest

from app.kanji import InputError
from app.worksheet import (
    CELL,
    COLUMN_W,
    PAGE_W,
    ROW_CONTENT_H,
    ROW_PAD,
    ROW_TOPS,
    Question,
    layout_question,
    render,
)


def test_マスと送りがな欄の大きさ() -> None:
    boxes = layout_question(Question("味わう", "あじわう", "料理を", "。"), 0)
    cells = [b for b in boxes if b.kind == "cell"]
    assert [(b.w, b.h) for b in cells] == [(CELL, CELL)] and CELL == 17
    okurigana = next(b for b in boxes if b.kind == "okurigana")
    assert okurigana.h >= 21
    ruby = [b for b in boxes if b.kind == "ruby"]
    assert [b.text for b in ruby] == ["あじわう"]
    assert ruby[0].h == cells[0].h + okurigana.h


@pytest.mark.parametrize("index", range(20))
def test_問題は自分の場所に収まる(index: int) -> None:
    boxes = layout_question(Question("新聞紙", "しんぶんし", "古い", "をまとめる。"), index)
    top = ROW_TOPS[index // 10] + ROW_PAD
    right = 287 - (index % 10) * COLUMN_W
    for b in boxes:
        assert top <= b.y and b.y + b.h <= top + ROW_CONTENT_H + 1e-6
        assert right - COLUMN_W <= b.x and b.x + b.w <= right
    assert 21 <= right - COLUMN_W + 1e-6 and right <= PAGE_W


def test_長すぎる例文() -> None:
    with pytest.raises(InputError, match="長すぎ"):
        layout_question(Question("学校", "がっこう", "あ" * 30, "。"), 0)


def test_ページ数と解答とエスケープ() -> None:
    html = render("abc", [Question("学校", "がっこう", "<b>", "。")] * 21)
    assert html.count('<section class="page">') == 2
    assert html.count('<section class="page answers">') == 2
    assert "<b><u>" not in html and "&lt;</i>" in html
