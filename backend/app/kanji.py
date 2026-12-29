"""漢字の学年・読みと、単語の分解。"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import TypedDict

KANJI = r"\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff々"
KANA = r"ぁ-ゖァ-ヺー"
MAX_WORD_LENGTH = 10
MAX_READING_LENGTH = 20
MAX_SENTENCE_LENGTH = 40

_WORD = re.compile(rf"[{KANA}]*[{KANJI}][{KANJI}{KANA}]*")
_READING = re.compile(r"[ぁ-ゖー]+")
_SENTENCE = re.compile(rf"[{KANJI}{KANA}０-９、。「」・！？]+")
_HALF_TO_FULL = str.maketrans("0123456789!?", "０１２３４５６７８９！？")


class KanjiInfo(TypedDict):
    grade: int
    on: list[str]
    kun: list[str]


class InputError(ValueError):
    """利用者に直してもらう入力の誤り。メッセージはそのまま画面に出す。"""


@dataclass(frozen=True)
class Run:
    """連続する漢字と、それに続く送りがな。"""

    kanji: str
    okurigana: str
    # 漢字1文字ずつの読み。分けられない場合と送りがながある場合は、全体の読み1つ
    ruby: tuple[str, ...]


@dataclass(frozen=True)
class Word:
    prefix: str  # 「お金」の「お」
    runs: tuple[Run, ...]


@lru_cache(maxsize=1)
def table() -> dict[str, KanjiInfo]:
    path = Path(__file__).parent / "data" / "kanji.json"
    data: dict[str, KanjiInfo] = json.loads(path.read_text(encoding="utf-8"))
    return data


def to_hiragana(text: str) -> str:
    return "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in text)


def is_kanji(char: str) -> bool:
    return re.fullmatch(f"[{KANJI}]", char) is not None


def unlearned(text: str, grade: int) -> list[str]:
    """その学年までに習わない漢字(配当表にない漢字を含む)を、出てくる順に返す。"""
    found = [
        c for c in text if is_kanji(c) and c != "々" and (c not in table() or table()[c]["grade"] > grade)
    ]
    return list(dict.fromkeys(found))


def clean_word(word: str) -> str:
    word = word.strip()
    if len(word) > MAX_WORD_LENGTH or not _WORD.fullmatch(word):
        raise InputError(f"漢字をふくむ{MAX_WORD_LENGTH}文字以内の言葉を入力してください")
    return word


def clean_reading(reading: str) -> str:
    reading = to_hiragana(reading.strip())
    if len(reading) > MAX_READING_LENGTH or not _READING.fullmatch(reading):
        raise InputError("読みはひらがなで入力してください")
    return reading


def clean_sentence(sentence: str) -> str:
    sentence = sentence.strip().translate(_HALF_TO_FULL)
    if len(sentence) > MAX_SENTENCE_LENGTH or not _SENTENCE.fullmatch(sentence):
        raise InputError(f"例文は{MAX_SENTENCE_LENGTH}文字以内の日本語で入力してください")
    return sentence


def split_sentence(sentence: str, word: str) -> tuple[str, str]:
    """例文を、出題する言葉の前と後に分ける。"""
    if sentence.count(word) != 1:
        raise InputError(f"例文に「{word}」を1回だけ入れてください")
    before, after = sentence.split(word)
    return before, after


def _stems(kun: str) -> set[str]:
    """「う.ける」から「う」「うけ」のように、熟語の中で使われる形を作る。"""
    kun = kun.replace("-", "")
    stem, _, okurigana = kun.partition(".")
    result = {stem}
    if okurigana:
        if len(okurigana) > 1:
            result.add(stem + okurigana[:-1])
        i_form = dict(zip("うくぐすつぬぶむる", "いきぎしちにびみり", strict=True)).get(okurigana[-1])
        if i_form:
            result.add(stem + okurigana[:-1] + i_form)
    return result


@lru_cache(maxsize=2048)
def _readings(char: str) -> frozenset[str]:
    info = table().get(char)
    if info is None:
        return frozenset()
    base = {to_hiragana(on.replace("-", "")) for on in info["on"]}
    for kun in info["kun"]:
        base |= _stems(to_hiragana(kun))
    base.discard("")
    result = set(base)
    for r in base:
        head = [r[0]]
        if r[0] in "かきくけこさしすせそたちつてと":
            head.append(chr(ord(r[0]) + 1))  # 連濁
        elif r[0] in "はひふへほ":
            head += [chr(ord(r[0]) + 1), chr(ord(r[0]) + 2)]
        for h in head:
            result.add(h + r[1:])
            if len(r) > 1 and r[-1] in "つくちき":
                result.add(h + r[1:-1] + "っ")  # 促音便
    return frozenset(result)


def _split_ruby(kanji: str, reading: str) -> tuple[str, ...] | None:
    """熟語の読みを1文字ずつに分ける。「今日(きょう)」のように分けられなければ None。"""
    if not kanji:
        return () if not reading else None
    source = kanji[0]
    for end in range(len(reading) - len(kanji) + 1, 0, -1):
        if reading[:end] in _readings(source):
            # 「々」は前の漢字の読みを使う
            tail = source + kanji[2:] if kanji[1:2] == "々" else kanji[1:]
            rest = _split_ruby(tail, reading[end:])
            if rest is not None:
                return (reading[:end], *rest)
    return None


def parse_word(word: str, reading: str) -> Word:
    """言葉を、漢字のまとまりと送りがなに分け、読みを割り当てる。"""
    match = re.match(rf"[{KANA}]*", word)
    prefix = match.group() if match else ""
    parts: list[tuple[str, str]] = re.findall(rf"([{KANJI}]+)([{KANA}]*)", word)
    pattern = re.escape(to_hiragana(prefix)) + "".join(
        f"(.{{{len(k)},}}?)" + re.escape(to_hiragana(o)) for k, o in parts
    )
    matched = re.fullmatch(pattern, reading)
    if matched is None:
        raise InputError(f"「{word}」と読み「{reading}」が合いません。送りがなも読みに入れてください")
    runs = []
    for (kanji, okurigana), ruby in zip(parts, matched.groups(), strict=True):
        split = None if okurigana else _split_ruby(kanji, ruby)
        runs.append(Run(kanji, okurigana, split or (ruby + to_hiragana(okurigana),)))
    return Word(prefix, tuple(runs))


def candidates(char: str) -> list[tuple[str, str]]:
    """漢字1文字から、登録する言葉と読みの候補を作る。「味」なら「味(あじ)」「味わう(あじわう)」など。"""
    info = table().get(char)
    if info is None:
        return []
    result = []
    for kun in info["kun"]:
        stem, _, okurigana = to_hiragana(kun).replace("-", "").partition(".")
        result.append((char + okurigana, stem + okurigana))
    result += [(char, to_hiragana(on).replace("-", "")) for on in info["on"]]
    return list(dict.fromkeys(result))
