"""Text preparation: markdown/HTML cleaning, tokenization and lemmatization.

CLEANING_VERSION embeds the rules version into every corpus record, so a
future change of cleaning rules will not alter old corpora.
"""

from __future__ import annotations

import html
import re
from functools import lru_cache

CLEANING_VERSION = "1.1"

STOPWORDS = set(
    """
    и в во не что он на я с со как а то все она так его но да ты к у же вы за бы по только
    ее мне было вот от меня еще нет о из ему теперь когда даже ну вдруг ли если уже или ни быть
    был него до вас нибудь опять уж вам сказал ведь там потом себя ничего ей может они тут где
    есть надо ней для мы тебя их чем была сам чтоб без будто чего раз тоже себе под будет ж тогда
    кто этот того потому этого какой совсем ним здесь этом один почти мой тем чтобы нее сейчас
    были куда зачем всех никогда можно при наконец два об другой хоть после над больше тот через
    эти нас про всего них какая много разве три эту моя впрочем хорошо свою этой перед иногда
    лучше чуть том нельзя такой им более всегда конечно всю между собой также таких такие какой
    которые которая который которое которые этого этой этих тем самым того этому том при этом
    еще уже ведь вот именно только даже если чтобы когда где куда откуда почему зачем
    the a an and or but if in on at to of for with is are was were be been being this that these
    those it its as by from not no yes you your we our they their he she his her i me my will would
    can could should may might do does did have has had about into over after before under between
    href http https www html src alt span div img pre code table thead tbody tr td th li ul ol strong
    em br p h1 h2 h3 h4 h5 h6 class style script
    стать статья минута место день время год мочь свой самый другой новый первый последний
    простой маленький большой жизнь мир человек люди работа дело слово вопрос ответ часть случай пример
    """.split()
)

WORD_RE = re.compile(r"[A-Za-zА-Яа-яЁё][A-Za-zА-Яа-яЁё0-9-]*")
FENCE_RE = re.compile(r"```.*?```", re.DOTALL)
INLINE_CODE_RE = re.compile(r"`([^`\n]*)`")
IMAGE_RE = re.compile(r"!\[([^\]]*)\]\([^)]*\)")
LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]*\)")
URL_RE = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)
TABLE_SEPARATOR_RE = re.compile(r"^\s*\|?[\s:|-]+\|[\s:|-]*$", re.MULTILINE)
HEADING_RE = re.compile(r"^\s{0,3}#{1,6}\s*", re.MULTILINE)
QUOTE_RE = re.compile(r"^\s{0,3}>\s?", re.MULTILINE)
LIST_RE = re.compile(r"^\s{0,3}(?:[-*+]|\d+[.)])\s+", re.MULTILINE)
RULE_LINE_RE = re.compile(r"^\s*([-*_])(?:\s*\1){2,}\s*$", re.MULTILINE)
EMPHASIS_RE = re.compile(r"[*_~]{1,3}")
SPACES_RE = re.compile(r"[ \t]+")
NEWLINES_RE = re.compile(r"\n{3,}")


def strip_markdown(raw: str) -> str:
    """Remove service elements of markdown (and simple HTML) leaving plain text."""
    text = raw or ""
    text = FENCE_RE.sub(" ", text)
    # Unclosed code fence: drop the remainder of the block.
    if text.count("```") % 2 == 1:
        text = text[: text.rfind("```")]
    text = INLINE_CODE_RE.sub(r"\1", text)
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", text, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"<br\s*/?>|</p>|</li>|</h\d>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    text = IMAGE_RE.sub(r"\1", text)
    text = LINK_RE.sub(r"\1", text)
    text = URL_RE.sub(" ", text)
    text = TABLE_SEPARATOR_RE.sub("", text)
    text = re.sub(r"^\s*\|+|\|+\s*$", "", text, flags=re.MULTILINE)
    text = text.replace("|", " ")
    text = HEADING_RE.sub("", text)
    text = QUOTE_RE.sub("", text)
    text = LIST_RE.sub("", text)
    text = RULE_LINE_RE.sub("", text)
    text = EMPHASIS_RE.sub("", text)
    text = SPACES_RE.sub(" ", text)
    text = NEWLINES_RE.sub("\n\n", text)
    return text.strip()


@lru_cache(maxsize=1)
def _morph():
    try:
        import pymorphy3

        return pymorphy3.MorphAnalyzer()
    except Exception:  # noqa: BLE001
        return None


@lru_cache(maxsize=8192)
def normal_form(word: str) -> str:
    morph = _morph()
    if morph is None:
        return word.lower()
    try:
        return morph.parse(word)[0].normal_form.lower()
    except Exception:  # noqa: BLE001
        return word.lower()


def tokenize(text: str) -> list[str]:
    return [match.group(0).lower() for match in WORD_RE.finditer(text or "")]


def lemmatize(text: str) -> list[str]:
    result: list[str] = []
    for token in tokenize(text):
        if len(token) < 3 or token in STOPWORDS:
            continue
        lemma = normal_form(token)
        if len(lemma) < 3 or lemma in STOPWORDS:
            continue
        result.append(lemma)
    return result


def preprocess_text(raw: str) -> tuple[str, list[str]]:
    """Return (clean lemmatized text, list of lemmas) for a raw publication."""
    plain = strip_markdown(raw)
    lemmas = lemmatize(plain)
    return " ".join(lemmas), lemmas
