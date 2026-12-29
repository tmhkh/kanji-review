"""Amazon Bedrock の Claude による、読みと例文の候補。

送るのは言葉と学年だけで、子供の名前や記録は送らない。
AI の出力はそのまま信用せず、未習の漢字と文字の種類をプログラムで確かめる。
"""

from __future__ import annotations

import logging
import os
from functools import lru_cache

import anthropic
from pydantic import BaseModel, ValidationError

from .kanji import InputError, clean_reading, clean_sentence, clean_word, split_sentence, unlearned
from .worksheet import Question, layout_question

logger = logging.getLogger(__name__)

SYSTEM = """あなたは日本の小学校の漢字ドリルを作る編集者です。
指定された言葉の読みと、その言葉を使った短い例文を5つ作ります。

- 例文は指定された学年の子供が分かる、自然で具体的な日常の文にする。
- 言葉は指定された表記のまま(活用を変えずに)、1つの例文に1回だけ使う。
- 言葉を除いて4〜10文字にし、「。」で終える。
- 前後の文から、入る言葉が1つに決まるようにする。
- 人名、怖い内容、暴力的な内容は使わない。
- 例文は segments に分ける。漢字を含む語は1語ずつ分け、reading にひらがなで読みを書く。
  かなや記号だけの部分の reading は空にする。指定された言葉は、それだけで1つの segment にする。
- 言葉の reading は送りがなも含めて、すべてひらがなで書く。"""


class Segment(BaseModel):
    text: str
    reading: str


class Sentence(BaseModel):
    segments: list[Segment]


class Output(BaseModel):
    reading: str
    sentences: list[Sentence]


class Suggestion(BaseModel):
    reading: str
    sentences: list[str]


class SuggestError(Exception):
    pass


def enabled() -> bool:
    return bool(os.environ.get("BEDROCK_MODEL_ID"))


@lru_cache(maxsize=1)
def _client() -> anthropic.AnthropicBedrock:
    region = os.environ.get("BEDROCK_REGION", "ap-northeast-1")
    # API Gateway や Lambda の制限より先に、こちらで打ち切る
    return anthropic.AnthropicBedrock(aws_region=region, timeout=25.0, max_retries=0)


def _ask(word: str, grade: int) -> Output:
    try:
        response = _client().messages.parse(
            model=os.environ["BEDROCK_MODEL_ID"],
            max_tokens=8000,
            system=SYSTEM,
            messages=[{"role": "user", "content": f"言葉: {word}\n学年: 小学{grade}年生"}],
            output_config={"effort": "low"},
            output_format=Output,
        )
    except (anthropic.AnthropicError, ValidationError, ValueError) as exc:
        logger.warning("例文を作れませんでした: %s", type(exc).__name__)
        raise SuggestError from exc
    if response.stop_reason != "end_turn" or response.parsed_output is None:
        logger.warning("例文を作れませんでした: stop_reason=%s", response.stop_reason)
        raise SuggestError
    return response.parsed_output


def _open_unlearned(sentence: Sentence, word: str, grade: int) -> str:
    """未習の漢字を含む語を、ひらがなに開く。"""
    text = ""
    for segment in sentence.segments:
        if segment.text != word and unlearned(segment.text, grade):
            text += clean_reading(segment.reading)
        else:
            text += segment.text
    return text


def suggest(word: str, grade: int) -> Suggestion:
    word = clean_word(word)
    output = _ask(word, grade)
    try:
        reading = clean_reading(output.reading)
    except InputError as exc:
        raise SuggestError from exc
    sentences: list[str] = []
    for candidate in output.sentences:
        try:
            text = clean_sentence(_open_unlearned(candidate, word, grade))
            before, after = split_sentence(text, word)
            layout_question(Question(word, reading, before, after), 0)
        except InputError:
            continue  # プリントに使えない候補は出さない
        if text not in sentences and not unlearned(before + after, grade):
            sentences.append(text)
    return Suggestion(reading=reading, sentences=sentences[:3])
