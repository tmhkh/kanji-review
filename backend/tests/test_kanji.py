from collections import Counter

import pytest

from app.kanji import InputError, candidates, clean_word, parse_word, table, unlearned


def test_配当表の字数() -> None:
    counts = Counter(v["grade"] for v in table().values())
    assert [counts[g] for g in range(1, 7)] == [80, 160, 200, 202, 193, 191]


@pytest.mark.parametrize(
    ("word", "reading", "prefix", "runs"),
    [
        ("学校", "がっこう", "", [("学校", "", ("がっ", "こう"))]),
        ("太い", "ふとい", "", [("太", "い", ("ふとい",))]),
        ("味わう", "あじわう", "", [("味", "わう", ("あじわう",))]),
        ("今日", "きょう", "", [("今日", "", ("きょう",))]),
        ("食べ物", "たべもの", "", [("食", "べ", ("たべ",)), ("物", "", ("もの",))]),
        ("お金", "おかね", "お", [("金", "", ("かね",))]),
        ("人々", "ひとびと", "", [("人々", "", ("ひと", "びと"))]),
        ("受付", "うけつけ", "", [("受付", "", ("うけ", "つけ"))]),
        ("三本", "さんぼん", "", [("三本", "", ("さん", "ぼん"))]),
        ("新聞紙", "しんぶんし", "", [("新聞紙", "", ("しん", "ぶん", "し"))]),
    ],
)
def test_言葉を分ける(
    word: str, reading: str, prefix: str, runs: list[tuple[str, str, tuple[str, ...]]]
) -> None:
    parsed = parse_word(word, reading)
    assert parsed.prefix == prefix
    assert [(r.kanji, r.okurigana, r.ruby) for r in parsed.runs] == runs


def test_送りがなと読みが合わない() -> None:
    with pytest.raises(InputError):
        parse_word("太い", "ふと")


@pytest.mark.parametrize("word", ["", "ひらがな", "abc", "漢字<b>", "漢字\n命令", "漢" * 11])
def test_使えない言葉(word: str) -> None:
    with pytest.raises(InputError):
        clean_word(word)


def test_未習の漢字() -> None:
    assert unlearned("図書館で本を読む", 2) == ["館"]
    assert unlearned("図書館で本を読む", 3) == []
    assert unlearned("薔薇", 6) == ["薔", "薇"]


def test_候補() -> None:
    assert ("味わう", "あじわう") in candidates("味")
    assert candidates("薔") == []
