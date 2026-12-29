"""復習プリントの組版。

位置はすべて mm で計算する。撮影したプリントからマスを切り出せるように、
同じ問題からは必ず同じ位置になる。位置を変えるときは LAYOUT_VERSION を上げる。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from html import escape

import segno

from .kanji import InputError, Word, parse_word

LAYOUT_VERSION = 1
PER_ROW = 10
PER_PAGE = PER_ROW * 2

PAGE_W, PAGE_H = 297.0, 210.0
CELL = 17.0  # 91字詰めノート(13行×7列)と同じ
COLUMN_W = 26.6
COLUMNS_RIGHT = 287.0
ROW_TOPS = (6.0, 105.0)
ROW_PAD = 2.0
ROW_CONTENT_H = 95.0
NUMBER_H = 6.5
RUBY_W = 4.0
RUBY_SIZE = 2.8
RUBY_MAX_PITCH = 4.2
PT = 25.4 / 72
TEXT_PITCH = 12 * PT * 1.05
TEXT_MIN_PITCH = 10 * PT
OKURIGANA_PER_CHAR = 7.5
OKURIGANA_PAD = 6.0
MARKER = 4.0
MARKER_INSET = 5.0
QR_SIZE = 13.0


@dataclass(frozen=True)
class Question:
    word: str
    reading: str
    before: str
    after: str


@dataclass(frozen=True)
class Box:
    kind: str  # number / text / cell / okurigana / ruby
    x: float
    y: float
    w: float
    h: float
    text: str = ""


def _content(question: Question, word: Word) -> tuple[int, float]:
    """本文の文字数と、マス・送りがな欄の高さの合計。"""
    chars = len(question.before) + len(word.prefix) + len(question.after)
    blocks = sum(
        len(r.kanji) * CELL + (len(r.okurigana) * OKURIGANA_PER_CHAR + OKURIGANA_PAD if r.okurigana else 0)
        for r in word.runs
    )
    return chars, blocks


def layout_question(question: Question, index: int) -> list[Box]:
    """1ページの中の index 番目(0〜19)の問題を配置する。1段に収まらなければ InputError。"""
    word = parse_word(question.word, question.reading)
    chars, blocks = _content(question, word)
    space = ROW_CONTENT_H - NUMBER_H - blocks
    pitch = min(TEXT_PITCH, space / chars) if chars else TEXT_PITCH
    if space < 0:
        raise InputError(f"「{question.word}」は長すぎてプリントに入りません")
    if pitch < TEXT_MIN_PITCH:
        limit = int(space / TEXT_MIN_PITCH) - len(word.prefix)
        raise InputError(f"例文が長すぎます。「{question.word}」以外を{max(limit, 0)}文字以内にしてください")

    row, column = divmod(index, PER_ROW)
    x = COLUMNS_RIGHT - column * COLUMN_W - 1.0 - RUBY_W - 0.3 - CELL
    y = ROW_TOPS[row] + ROW_PAD
    boxes = [Box("number", x, y, CELL, NUMBER_H, chr(ord("①") + index))]
    y += NUMBER_H

    def add_text(text: str) -> None:
        nonlocal y
        if text:
            boxes.append(Box("text", x, y, CELL, len(text) * pitch, text))
            y += len(text) * pitch

    add_text(question.before + word.prefix)
    for run in word.runs:
        top = y
        for _ in run.kanji:
            boxes.append(Box("cell", x, y, CELL, CELL))
            y += CELL
        if run.okurigana:
            height = len(run.okurigana) * OKURIGANA_PER_CHAR + OKURIGANA_PAD
            boxes.append(Box("okurigana", x, y, CELL, height))
            y += height
        ruby_h = (y - top) / len(run.ruby)
        for i, ruby in enumerate(run.ruby):
            boxes.append(Box("ruby", x + CELL + 0.3, top + i * ruby_h, RUBY_W, ruby_h, ruby))
    add_text(question.after)
    return boxes


def _style(x: float, y: float, w: float, h: float) -> str:
    return f"left:{x:.2f}mm;top:{y:.2f}mm;width:{w:.2f}mm;height:{h:.2f}mm"


def _render_box(box: Box) -> str:
    style = _style(box.x, box.y, box.w, box.h)
    if box.kind == "number":
        return f'<div class="number" style="{style}">{box.text}</div>'
    if box.kind == "cell":
        return f'<div class="cell" style="{style}"></div>'
    if box.kind == "okurigana":
        w, h, mid = box.w, box.h, box.w / 2
        return (
            f'<svg class="okurigana" style="{style}" viewBox="0 0 {w} {h}">'
            f'<path d="M1.5 3.2Q{mid} -1.2 {w - 1.5} 3.2'
            f'M1.5 {h - 3.2}Q{mid} {h + 1.2} {w - 1.5} {h - 3.2}"/>'
            "</svg>"
        )
    # 縦書きの文字。字送りは計算した高さから決める
    count = len(box.text)
    if box.kind == "ruby":
        pitch = min(box.h / count, RUBY_MAX_PITCH)
        size = min(RUBY_SIZE, pitch)
        style = _style(box.x, box.y + (box.h - pitch * count) / 2, box.w, pitch * count)
    else:
        pitch = box.h / count
        size = pitch / 1.05
    # 字送りの情報が不正確なフォントでも重ならないように、1文字ずつ置く
    chars = "".join(
        f'<i style="top:{i * pitch:.3f}mm;height:{pitch:.3f}mm">{escape(c)}</i>'
        for i, c in enumerate(box.text)
    )
    style += f";font-size:{size:.3f}mm;line-height:{box.w:.2f}mm"
    return f'<div class="{box.kind}" style="{style}">{chars}</div>'


def _render_page(sheet_id: str, page: int, questions: Sequence[Question]) -> str:
    parts = ['<section class="page">']
    for x in (MARKER_INSET, PAGE_W - MARKER_INSET - MARKER):
        for y in (MARKER_INSET, PAGE_H - MARKER_INSET - MARKER):
            parts.append(f'<div class="marker" style="{_style(x, y, MARKER, MARKER)}"></div>')
    # 名前などは入れず、プリントの番号だけを入れる
    qr = segno.make(f"KR1:{sheet_id}:{page}", error="m", micro=False).svg_inline(omitsize=True, border=4)
    parts.append(
        f'<div class="qr" style="{_style(5.5, (PAGE_H - QR_SIZE) / 2, QR_SIZE, QR_SIZE)}">{qr}</div>'
    )
    parts.append(f'<div class="divider" style="{_style(21, PAGE_H / 2, COLUMNS_RIGHT - 21, 0)}"></div>')
    for index, question in enumerate(questions):
        parts += [_render_box(box) for box in layout_question(question, index)]
    parts.append("</section>")
    return "".join(parts)


def _render_answers(page: int, pages: int, questions: Sequence[Question]) -> str:
    title = "解答一覧" + (f"({page}枚目)" if pages > 1 else "")
    items = "".join(
        f"<li><span>{chr(ord('①') + i)}</span><div><b>{escape(q.word)}</b>({escape(q.reading)})<br>"
        f"<small>{escape(q.before)}<u>{escape(q.word)}</u>{escape(q.after)}</small></div></li>"
        for i, q in enumerate(questions)
    )
    return f'<section class="page answers"><h1>{title}</h1><ol>{items}</ol></section>'


CSS = """
@page { size: A4 landscape; margin: 0; }
* { box-sizing: border-box; }
html, body { margin: 0; padding: 0; }
body { color: #000; font-family: "UD デジタル 教科書体 N-R", "UD Digi Kyokasho N-R", "YuKyokasho",
  "Klee One", "Hiragino Mincho ProN", "Yu Mincho",
  "Noto Serif CJK JP", "Noto Sans CJK JP", serif;
  -webkit-print-color-adjust: exact; print-color-adjust: exact; }
.page { position: relative; width: 297mm; height: 209.9mm; overflow: hidden; break-after: page; }
.page:last-child { break-after: auto; }
.page > div, .page > svg { position: absolute; }
.marker { background: #000; }
.qr svg { width: 100%; height: 100%; display: block; }
.divider { border-top: 0.2mm dashed #aaa; }
.number { text-align: center; font-size: 4.6mm; line-height: 6mm; }
.text i, .ruby i { position: absolute; left: 0; width: 100%; font-style: normal;
  writing-mode: vertical-rl; text-align: center; white-space: nowrap; }
.cell { border: 0.35mm solid #333; }
.cell::before, .cell::after { content: ""; position: absolute; }
.cell::before { left: 50%; top: 0; bottom: 0; border-left: 0.2mm dotted #aaa; }
.cell::after { top: 50%; left: 0; right: 0; border-top: 0.2mm dotted #aaa; }
.okurigana path { fill: none; stroke: #333; stroke-width: 0.35; }
.answers { padding: 10mm 14mm; }
.answers h1 { font-size: 5mm; margin: 0 0 4mm; }
.answers ol { list-style: none; margin: 0; padding: 0; columns: 2; column-gap: 10mm; }
.answers li { display: flex; gap: 2mm; height: 17mm; break-inside: avoid; font-size: 4.4mm; }
.answers small { font-size: 3.5mm; }
.toolbar { padding: 12px; font-family: sans-serif; background: #eef4fb; }
.toolbar button { font-size: 16px; padding: 8px 20px; margin-right: 12px; }
@media screen { .page { border-bottom: 1px solid #ccc; } }
@media print { .toolbar { display: none; } }
"""


def render(sheet_id: str, questions: Sequence[Question]) -> str:
    pages = [questions[i : i + PER_PAGE] for i in range(0, len(questions), PER_PAGE)]
    body = [_render_page(sheet_id, n, page) for n, page in enumerate(pages, 1)]
    body += [_render_answers(n, len(pages), page) for n, page in enumerate(pages, 1)]
    return (
        '<!DOCTYPE html><html lang="ja"><head><meta charset="utf-8">'
        f"<title>漢字の復習プリント</title><style>{CSS}</style></head><body>"
        '<div class="toolbar"><button onclick="window.print()">印刷する</button>'
        "A4横・倍率100%・余白なしで印刷してください</div>" + "".join(body) + "</body></html>"
    )
