"""Step 3: a complete RAG system with no database.

chunk card data -> embed -> keep vectors in memory -> retrieve top-k -> answer ONLY from them.
The S2 production code (chunker, index, retriever, prompts) is based on this file.

Run from services/ai:  uv run python learn/03_in_memory_rag.py
Other model:           $env:CHAT_MODEL="qwen2.5:3b-instruct"; uv run python learn/03_in_memory_rag.py
"""
import json
import math
import os
import time
from pathlib import Path

import ollama

CHAT_MODEL = os.getenv("CHAT_MODEL", "phi3:latest")
EMBED_MODEL = "nomic-embed-text"
TOP_K = 4
MIN_SIM = 0.55  # provisional, from Step 2

# learn/ -> ai/ -> services/ -> repo root
DATA = Path(__file__).resolve().parents[3] / "data"

SYSTEM = """You answer questions about credit cards for an Indian user, using ONLY the CONTEXT below.
If the context does not contain the answer, say you don't have that information and suggest checking the issuer's website.
Never promise approval, limits or returns. Keep it under 80 words. Do not mention the word "context".
Write amounts as digits (for example Rs 1,00,000), never "lakh", "crore" or "k".

CONTEXT:
{context}"""


def inr(n: int) -> str:
    """Indian digit grouping: 100000 -> Rs 1,00,000"""
    s = str(int(n))
    if len(s) <= 3:
        return f"Rs {s}"
    head, tail = s[:-3], s[-3:]
    parts = []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    if head:
        parts.insert(0, head)
    return "Rs " + ",".join(parts + [tail])


def card_chunks(c: dict) -> list[tuple[str, str]]:
    n, f, e, r, ft = c["name"], c["fees"], c["eligibility"], c["rewards"], c["features"]
    out = [("overview", f"{n} is a {c['tier']} {r['type']} credit card from {c['issuer']} on the {c['network']} network.")]
    waiver = (
        f"The annual fee is waived on yearly spends of {inr(f['annualWaiverSpend'])}."
        if f["annualWaiverSpend"]
        else "There is no fee waiver condition."
    )
    out.append(("fees", f"{n} has a joining fee of {inr(f['joining'])} and an annual fee of {inr(f['annual'])}. {waiver}"))
    out.append(
        (
            "eligibility",
            f"{n} requires a minimum monthly income of {inr(e['minMonthlyIncome'])} and a minimum credit score of {e['minCreditScore']}.",
        )
    )
    rates = [f"{r['baseRatePct']}% on all other spends"]
    for x in r["categoryRates"]:
        cap = f" (up to {inr(x['monthlyCapRs'])} per month)" if x["monthlyCapRs"] else ""
        rates.append(f"{x['ratePct']}% on {x['category'].replace('_', ' ')}{cap}")
    for x in r["platformRates"]:
        cap = f" (up to {inr(x['monthlyCapRs'])} per month)" if x["monthlyCapRs"] else ""
        rates.append(f"{x['ratePct']}% on {x['platform']}{cap}")
    if r["upiRatePct"] is not None:
        rates.append(f"{r['upiRatePct']}% on UPI payments")
    out.append(("rewards", f"{n} rewards: " + "; ".join(rates) + "."))
    out.append(("benefits", f"{n} benefits: " + " ".join(c["benefits"])))
    emi = ft["emiConversion"]
    if emi["available"]:
        out.append(
            (
                "emi",
                f"{n} allows EMI conversion with a {emi['processingFeePct']}% processing fee and {emi['interestAprPct']}% yearly interest.",
            )
        )
    else:
        out.append(("emi", f"{n} does not offer EMI conversion."))
    extras = []
    if ft["loungeVisitsPerYear"]:
        extras.append(f"{ft['loungeVisitsPerYear']} domestic airport lounge visits per year")
    if ft["fuelSurchargeWaiver"]:
        extras.append("fuel surcharge waiver")
    if extras:
        out.append(("lounge_fuel", f"{n} also offers " + " and ".join(extras) + "."))
    return out


def glossary_chunks() -> list[tuple[str, str]]:
    text = (DATA / "glossary.md").read_text(encoding="utf-8")
    out = []
    for block in text.split("\n## ")[1:]:
        title, _, body = block.partition("\n")
        out.append((f"glossary:{title.strip().lower()}", f"{title.strip()}: {' '.join(body.split())}"))
    return out


def embed(texts: list[str], prefix: str) -> list[list[float]]:
    vecs = []
    for i in range(0, len(texts), 16):
        batch = [prefix + t for t in texts[i : i + 16]]
        vecs += ollama.embed(model=EMBED_MODEL, input=batch).embeddings
    return vecs


def cosine(a, b) -> float:
    return sum(x * y for x, y in zip(a, b)) / (math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b)))


# ---- 1. build the index (chunks + vectors) ----
cards = json.loads((DATA / "cards.seed.json").read_text(encoding="utf-8"))["cards"]
chunks = [(c["id"], sec, txt) for c in cards for sec, txt in card_chunks(c)]
chunks += [(None, sec, txt) for sec, txt in glossary_chunks()]
t0 = time.time()
vectors = embed([t for _, _, t in chunks], "search_document: ")
print(f"indexed {len(chunks)} chunks in {time.time() - t0:.1f}s\n")


# ---- 2. retrieve ----
def retrieve(question: str):
    qv = embed([question], "search_query: ")[0]
    scored = sorted(((cosine(qv, v), ch) for v, ch in zip(vectors, chunks)), key=lambda x: x[0], reverse=True)
    return [(s, ch) for s, ch in scored[:TOP_K] if s >= MIN_SIM]


# ---- 3. generate ----
def ask(question: str) -> None:
    print(f"Q: {question}")
    hits = retrieve(question)
    for s, (cid, sec, txt) in hits:
        print(f"   {s:.3f} [{cid or 'glossary'} / {sec}] {txt[:70]}...")
    if not hits:
        print("A: I don't have that information. (no chunk passed the similarity cutoff, LLM not called)\n")
        return
    context = "\n".join(f"- {txt}" for _, (_, _, txt) in hits)
    t = time.time()
    res = ollama.chat(
        model=CHAT_MODEL,
        messages=[
            {"role": "system", "content": SYSTEM.format(context=context)},
            {"role": "user", "content": question},
        ],
        options={"temperature": 0.2},
    )
    print(f"A: {res.message.content.strip()}   ({time.time() - t:.1f}s)\n")


if __name__ == "__main__":
    for q in [
        "Which card is good for fuel?",
        "What is the joining fee of Nova Marketplace Plus?",
        "What is a fee waiver?",
        "Which card gives lounge access?",
        "Who won the cricket world cup?",
    ]:
        ask(q)

    while True:
        q = input("Ask> ").strip()
        if not q:
            break
        ask(q)
