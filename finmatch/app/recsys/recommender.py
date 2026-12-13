"""Hybrid recommender = deterministic product engine + bounded collaborative bonus.

    final score = engine score (0-100, rules + economics)  +  community bonus (0..COLLAB_WEIGHT)

The engine is always the source of truth for eligibility, prices and rupee estimates.
"""

from __future__ import annotations

from app.core.product import EngineOutput, ProductModule
from app.core.questionnaire import Answer
from app.recsys.collaborative import CollaborativeSignal


class HybridRecommender:
    def __init__(self, collab: CollaborativeSignal | None, weight: float, top_n: int = 3) -> None:
        self.collab = collab
        self.weight = weight
        self.top_n = top_n

    def recommend(self, module: ProductModule, answers: dict[str, Answer], top_n: int | None = None) -> EngineOutput:
        n = top_n or self.top_n
        if not self.collab or self.weight <= 0:
            return module.recommend(answers, top_n=n)
        out = module.recommend(answers, top_n=n + 4)  # wider candidate pool for re-ranking
        segment = module.segment_key(answers)
        for r in out.results:
            lift = self.collab.lift(module.product_type, segment, r.product_id)
            pts = self.collab.points(lift, self.weight)
            r.score_parts["community"] = pts
            r.score = round(r.score + pts, 1)
            r.facts["communityLift"] = round(lift, 2)
            if lift >= 1.3:
                r.reasons.append("Popular with people with a profile like yours.")
        out.results.sort(key=lambda r: (r.relaxed, -r.score, r.product_id))
        out.results = out.results[:n]
        out.closest_matches = any(r.relaxed for r in out.results)
        for i, r in enumerate(out.results, 1):
            r.rank = i
        return out
