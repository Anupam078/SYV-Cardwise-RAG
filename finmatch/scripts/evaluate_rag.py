"""Retrieval evaluation on the synthetic question set (data/generated/rag_eval.json).

Metrics: Hit@1, Hit@3 (is the expected chunk in the top 1 / 3?) and MRR (mean reciprocal rank).
Questions are routed through the same QA retrieval path the app uses (entity filtering etc.).

Run: python scripts/evaluate_rag.py [--verbose]
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.container import build  # noqa: E402


def main() -> dict:
    c = build()
    ev = json.loads((ROOT / "data" / "generated" / "rag_eval.json").read_text())
    h1 = h3 = mrr = 0.0
    misses = []
    by_kind: dict[str, list[int]] = {}
    for row in ev:
        q = row["question"]
        ents = c.qa.entities(q)
        pt = row["productType"] or (ents[0][0] if ents else None) or c.qa.detect_product_type(q)
        hits = c.qa._retrieve(q, ents, pt)
        ids = [h.doc.id for h in hits]
        rank = ids.index(row["expected"]) + 1 if row["expected"] in ids else 0
        h1 += rank == 1
        h3 += 0 < rank <= 3
        mrr += 1 / rank if rank else 0
        kind = "knowledge_base" if row["expected"].startswith("kb:") else "catalog"
        by_kind.setdefault(kind, []).append(int(rank == 1))
        if rank != 1:
            misses.append((q, row["expected"], ids[:3]))
    n = len(ev)
    res = {"questions": n, "hit@1": round(h1 / n, 3), "hit@3": round(h3 / n, 3), "mrr": round(mrr / n, 3),
           "hit@1_by_kind": {k: round(sum(v) / len(v), 3) for k, v in by_kind.items()}, "retrieval": c.index.mode}
    print(json.dumps(res, indent=1))
    if "--verbose" in sys.argv:
        for m in misses:
            print("MISS", m)
    return res


if __name__ == "__main__":
    main()
