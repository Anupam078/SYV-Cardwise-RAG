"""Tokenisation shared by every lexical retriever (BM25, TF-IDF) and the query router."""

from __future__ import annotations

import re

_TOKEN = re.compile(r"[a-z0-9]+(?:\.[0-9]+)?")
STOP = set("""
a about an and are as at be by can do does for from get give gives has have how i if in is it its
me my of on or should that the their them there these this to was what when where which who why will
with you your would could please tell much many any some also than then into per
""".split())

# Domain synonyms: query words users type -> words the corpus uses.
SYNONYMS = {
    "copay": ["co", "payment"], "copayment": ["co", "payment"], "foreclose": ["foreclosure"],
    "preclosure": ["foreclosure"], "mediclaim": ["health", "insurance"], "cibil": ["credit", "score"],
    "ped": ["pre", "existing"], "csr": ["claim", "settlement", "ratio"], "roi": ["interest", "rate"],
    "apr": ["interest"], "petrol": ["fuel"], "diesel": ["fuel"], "lounges": ["lounge"],
    "upi": ["upi", "rupay"], "fee": ["fee", "fees"], "maternity": ["maternity", "delivery"],
    "cashback": ["cashback", "back"], "nominee": ["sum", "assured"], "lakh": [], "lakhs": [], "rs": [], "inr": [],
}


def stem(t: str) -> str:
    if len(t) > 4 and not t[0].isdigit():
        if t.endswith("ies"):
            return t[:-3] + "y"
        if t.endswith("ses") or t.endswith("xes"):
            return t[:-2]
        if t.endswith("s") and not t.endswith("ss"):
            return t[:-1]
    return t


def tokenize(text: str, expand: bool = False) -> list[str]:
    out: list[str] = []
    for t in _TOKEN.findall(text.lower()):
        if t in STOP:
            continue
        if expand and t in SYNONYMS:
            out.extend(stem(s) for s in SYNONYMS[t])
            if not SYNONYMS[t]:
                continue
        out.append(stem(t))
    return out


def bigrams(tokens: list[str]) -> list[str]:
    return [f"{a}_{b}" for a, b in zip(tokens, tokens[1:])]


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
