"""Grounding check for LLM output: every number the model writes must exist in the sources.

Small models confidently invent or swap numbers (seen in CardWise learn/03: a model swapped
lounge visits 2 <-> 16 between two cards). In finance a wrong number is worse than no answer,
so generated text is rejected - and the extractive answer used instead - when:
  1. a number in the answer is not present in the facts/context, or
  2. (entity-scoped) a sentence names a product and quotes a number that is not in THAT
     product's own facts (catches swaps between products).
Numbers are normalised: '1,00,000' == '100000', '5.0%' == '5', 'Rs 10 lakh' == '1000000'.
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

_NUM = re.compile(r"(rs\.?\s*|inr\s*|₹\s*)?(?<![\w.])(\d[\d,]*(?:\.\d+)?)\s*(lakh|lakhs|lac|crore|crores|cr|k|%)?(?![\w])", re.IGNORECASE)
_UNIT = {"lakh": 100_000, "lakhs": 100_000, "lac": 100_000, "crore": 10_000_000, "crores": 10_000_000, "cr": 10_000_000, "k": 1000}
_SENT = re.compile(r"(?<=[.!?])\s+")


def numbers(text: str, ignore_small: bool = False) -> set[str]:
    out = set()
    for m in _NUM.finditer(text):
        try:
            v = Decimal(m.group(2).replace(",", ""))
        except InvalidOperation:
            continue
        unit = (m.group(3) or "").lower()
        if unit in _UNIT:
            v *= _UNIT[unit]
        if ignore_small and v <= 12 and not unit and not m.group(1):
            continue  # bare tiny integers ('2 cards', '3 steps') are not claims; '7%' and 'Rs 5' are
        out.add(format(v.normalize(), "f"))
    return out


def check(answer: str, sources: str, per_entity: dict[str, str] | None = None) -> tuple[bool, str]:
    allowed = numbers(sources)
    bad = numbers(answer, ignore_small=True) - allowed
    if bad:
        return False, f"ungrounded numbers: {sorted(bad)[:5]}"
    for sent in _SENT.split(answer):
        named = [n for n in (per_entity or {}) if n.lower() in sent.lower()]
        if len(named) == 1:
            nums = numbers(sent, ignore_small=True)
            if not nums <= numbers(per_entity[named[0]]):
                return False, f"number attributed to wrong product: {named[0]}"
    return True, "ok"
