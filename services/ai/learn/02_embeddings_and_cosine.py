"""Step 2: embeddings turn text into vectors; cosine similarity measures closeness.

Run from services/ai:  uv run python learn/02_embeddings_and_cosine.py
Experiment: set USE_PREFIX = False and compare the scores.
"""
import math

import ollama

EMBED_MODEL = "nomic-embed-text"
USE_PREFIX = True  # nomic-embed-text expects these prefixes (see docs/05 section 2)

docs = [
    "Nova Marketplace Plus: 5% cashback on Amazon and Flipkart, capped at Rs 750 per month per platform.",
    "Zenith Fuel Saver: 4% cashback on fuel capped at Rs 400 per month, plus 1% fuel surcharge waiver.",
    "Lotus RuPay UPI Card: lifetime free RuPay credit card that can be linked to UPI apps.",
    "Zenith Travel Elite: 8 domestic airport lounge visits per year and 6% travel points on flights and hotels.",
    "A fee waiver means the issuer does not charge the annual fee if your yearly spending crosses a set amount.",
]
queries = [
    "Which card is good for petrol?",
    "I shop a lot on Amazon",
    "Can I pay through UPI with a credit card?",
    "airport lounge access",
    "What is the best pizza topping?",  # unrelated on purpose
    "cheap card with no yearly charge",
]


def embed(texts: list[str]) -> list[list[float]]:
    return ollama.embed(model=EMBED_MODEL, input=texts).embeddings


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    return dot / (math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b)))


dp, qp = ("search_document: ", "search_query: ") if USE_PREFIX else ("", "")
doc_vecs = embed([dp + d for d in docs])
query_vecs = embed([qp + q for q in queries])

print(f"vector length: {len(doc_vecs[0])}")
print(f"first 5 numbers: {[round(x, 3) for x in doc_vecs[0][:5]]}\n")

for q, qv in zip(queries, query_vecs):
    scores = sorted(((cosine(qv, dv), d) for dv, d in zip(doc_vecs, docs)), reverse=True)
    print(f"Q: {q}")
    for score, d in scores[:2]:
        print(f"   {score:.3f}  {d[:60]}...")
    print()
