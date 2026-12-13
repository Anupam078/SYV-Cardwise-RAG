"""Deterministic free-text parsing ("40k", "1.5 lakh", "yes please", "amazon and myntra").

Why deterministic first: it is instant, free, testable and never hallucinates. The optional
LLM extractor is only consulted when this parser returns nothing (see services/chat.py).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.core.questionnaire import Answer, Question

BACK_WORDS = ("go back", "back", "previous question", "change my last", "change previous", "undo")
RESTART_WORDS = ("start over", "restart", "reset", "begin again", "start again")
YES = {"yes", "y", "yeah", "yep", "sure", "ok", "okay", "definitely", "of course", "haan", "ha", "true", "often", "regularly"}
NO = {"no", "n", "nope", "nah", "not really", "never", "nahi", "false", "rarely"}

_AMOUNT = re.compile(
    r"(?:rs\.?|inr|₹)?\s*(\d+(?:[.,]\d+)*)\s*(k|thousand|l|lac|lacs|lakh|lakhs|cr|crore|crores|m|mn|million)?\b",
    re.IGNORECASE,
)
_MULT = {
    "k": 1_000, "thousand": 1_000,
    "l": 100_000, "lac": 100_000, "lacs": 100_000, "lakh": 100_000, "lakhs": 100_000,
    "cr": 10_000_000, "crore": 10_000_000, "crores": 10_000_000,
    "m": 1_000_000, "mn": 1_000_000, "million": 1_000_000,
}
_WORD = re.compile(r"[a-z0-9]+")


@dataclass(frozen=True)
class ParseResult:
    intent: str  # answer | back | restart | none
    value: Answer | None = None
    confidence: float = 0.0


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower())


def parse_amount(text: str) -> float | None:
    """Return the first money/number amount in the text, in rupees (or plain number)."""
    for m in _AMOUNT.finditer(text):
        raw, unit = m.group(1), (m.group(2) or "").lower()
        # Indian grouping 1,00,000 and decimals 1.5
        if raw.count(",") >= 1 and "." not in raw:
            num = float(raw.replace(",", ""))
        else:
            num = float(raw.replace(",", ""))
        return num * _MULT.get(unit, 1)
    return None


def _band_match(question: Question, amount: float) -> str | None:
    """Map a number to the option whose [min, max] contains it (null max = open-ended)."""
    for opt in question.options:
        lo, hi = opt.meta.get("min"), opt.meta.get("max")
        if lo is None and hi is None:
            continue
        lo = float("-inf") if lo is None else lo
        hi = float("inf") if hi is None else hi
        if lo <= amount <= hi:
            return opt.value
    return None


def _has_bands(question: Question) -> bool:
    return any("min" in o.meta or "max" in o.meta for o in question.options)


def _tokens(text: str) -> set[str]:
    return set(_WORD.findall(text.lower()))


def _option_mentions(question: Question, text: str) -> list[str]:
    """Options whose value, label keyword or alias appears in the text."""
    t = _norm(text)
    toks = _tokens(t)
    hits: list[str] = []
    for opt in question.options:
        candidates = [opt.value.replace("_", " "), opt.label.lower(), *[a.lower() for a in opt.aliases]]
        matched = False
        for cand in candidates:
            cand = _norm(cand)
            if not cand:
                continue
            if re.search(rf"(?<![a-z0-9]){re.escape(cand)}(?![a-z0-9])", t):
                matched = True
                break
        if not matched:
            # single distinctive label word (e.g. "Amazon", "Fuel") - ignore generic words
            label_words = _tokens(opt.label) - GENERIC_WORDS
            if len(label_words) == 1 and label_words & toks:
                matched = True
        if matched:
            hits.append(opt.value)
    return hits


GENERIC_WORDS = {
    "i", "my", "the", "a", "an", "and", "or", "of", "to", "is", "it", "in", "on", "for", "only",
    "yes", "no", "not", "fine", "up", "above", "below", "under", "over", "than", "more", "less",
    "rs", "inr", "cards", "card", "other", "sites", "don", "t", "know", "if", "be", "me", "with",
    "important", "nice", "have", "doesn", "matter", "value", "high", "low", "plan", "cover",
}


def parse_answer(question: Question, text: str) -> ParseResult:
    t = _norm(text)
    if not t:
        return ParseResult("none")
    if any(re.search(rf"\b{re.escape(w)}\b", t) for w in RESTART_WORDS):
        return ParseResult("restart", confidence=1.0)
    if any(t == w or t.startswith(w + " ") for w in BACK_WORDS):
        return ParseResult("back", confidence=1.0)

    # 1) Exact option value / label
    for opt in question.options:
        if t in {opt.value, opt.label.lower(), _norm(opt.value.replace("_", " "))}:
            return ParseResult("answer", [opt.value] if question.type == "multi" else opt.value, 1.0)

    # 2) Numeric bands (income, spend, age, score, amount...)
    if _has_bands(question):
        amount = parse_amount(t)
        if amount is not None:
            band = _band_match(question, amount)
            if band:
                return ParseResult("answer", band, 0.95)

    # 3) Boolean
    if question.type == "boolean":
        words = set(_WORD.findall(t))
        if t in YES or words & YES and not words & NO:
            yes = next((o.value for o in question.options if o.value in {"yes", "true"}), question.options[0].value)
            return ParseResult("answer", yes, 0.9)
        if t in NO or words & NO:
            no = next((o.value for o in question.options if o.value in {"no", "false"}), question.options[-1].value)
            return ParseResult("answer", no, 0.9)

    # 4) Mentions of option labels / aliases
    hits = _option_mentions(question, t)
    if question.type == "multi" and hits:
        if question.max_select:
            hits = hits[: question.max_select]
        return ParseResult("answer", hits, 0.85)
    if len(hits) == 1:
        return ParseResult("answer", hits[0], 0.85)

    # 5) yes/no answers to single questions whose first option is affirmative
    if question.type == "single" and {"yes", "no"} & set(question.values):
        words = set(_WORD.findall(t))
        if words & YES:
            return ParseResult("answer", "yes", 0.7)
        if words & NO:
            return ParseResult("answer", "no", 0.7)
    return ParseResult("none")


QUESTION_WORDS = ("what", "how", "why", "is ", "are ", "does", "do ", "can ", "which", "when", "explain", "difference", "meaning", "tell me", "should")


def looks_like_question(text: str) -> bool:
    t = _norm(text)
    return t.endswith("?") or t.startswith(QUESTION_WORDS)
