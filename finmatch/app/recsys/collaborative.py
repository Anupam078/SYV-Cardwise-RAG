"""Collaborative 'people like you' signal learned from interaction logs.

Why: the rule-based engine knows the *economics* of a product, but not what real users
end up preferring (brand trust, app experience, approval odds...). Interaction logs capture
that. This module learns a per-(segment, product) **engagement lift** and blends a small,
bounded bonus into the deterministic score.

Method (simple, explainable, robust to little data):
1. engagement = click + 2 x application for every impression.
2. Position bias correction: users click rank 1 more regardless of quality, so we compare
   each impression against the average engagement *at that rank* (expected engagement).
3. lift(item) = (observed + a) / (expected + a)                - global, shrunk towards 1.0
   lift(segment, item) = (observed + a*lift(item)) / (expected + a)  - shrunk towards global
4. bonus points = COLLAB_WEIGHT x clamp((log2(lift) + 1) / 2, 0, 1)   (lift 0.5 -> 0, 2 -> max)

Safety: the bonus is bounded (default max 5 of 100 points), only re-orders products that
already passed every hard eligibility filter, and is shown separately in score parts.
"""

from __future__ import annotations

import csv
import math
from collections import defaultdict
from pathlib import Path

PRIOR = 8.0  # pseudo-impressions of evidence required before trusting a lift


class CollaborativeSignal:
    def __init__(self, data_dir: Path, product_types: list[str]) -> None:
        self.global_lift: dict[str, dict[str, float]] = {}
        self.segment_lift: dict[str, dict[tuple[str, str], float]] = {}
        self.stats: dict[str, dict[str, int]] = {}
        for pt in product_types:
            path = data_dir / "generated" / f"interactions_{pt}.csv"
            if path.exists():
                self._fit(pt, path)

    def _fit(self, pt: str, path: Path) -> None:
        rows = []
        with path.open(encoding="utf-8") as f:
            for r in csv.DictReader(f):
                rows.append((r["segment"], r["product_id"], int(r["rank"]), int(r["clicked"]) + 2 * int(r["applied"])))
        by_rank: dict[int, list[int]] = defaultdict(list)
        for _, _, rank, eng in rows:
            by_rank[rank].append(eng)
        expected_at = {k: sum(v) / len(v) for k, v in by_rank.items()}
        obs_i, exp_i = defaultdict(float), defaultdict(float)
        obs_s, exp_s = defaultdict(float), defaultdict(float)
        for seg, pid, rank, eng in rows:
            e = expected_at[rank]
            obs_i[pid] += eng
            exp_i[pid] += e
            obs_s[(seg, pid)] += eng
            exp_s[(seg, pid)] += e
        prior_eng = PRIOR * (sum(expected_at.values()) / len(expected_at))
        g = {pid: (obs_i[pid] + prior_eng) / (exp_i[pid] + prior_eng) for pid in obs_i}
        s = {k: (obs_s[k] + prior_eng * g[k[1]]) / (exp_s[k] + prior_eng) for k in obs_s}
        self.global_lift[pt], self.segment_lift[pt] = g, s
        self.stats[pt] = {"impressions": len(rows), "segments": len({k[0] for k in s}), "products": len(g)}

    def lift(self, pt: str, segment: str, product_id: str) -> float:
        seg = self.segment_lift.get(pt, {}).get((segment, product_id))
        if seg is not None:
            return seg
        return self.global_lift.get(pt, {}).get(product_id, 1.0)

    @staticmethod
    def points(lift: float, weight: float) -> float:
        return weight * max(0.0, min(1.0, (math.log2(max(lift, 1e-6)) + 1) / 2))

    def top_global(self, pt: str, n: int = 5) -> list[tuple[str, float]]:
        g = self.global_lift.get(pt, {})
        return sorted(g.items(), key=lambda kv: -kv[1])[:n]
