"""Small helpers shared by product engines."""

from __future__ import annotations

from app.core.product import EngineOutput, Recommendation


def finalize(
    version: str,
    passing: list[Recommendation],
    relaxed: list[Recommendation],
    top_n: int,
    excluded: dict[str, str],
    empty_message: str,
    sort_key=None,
) -> EngineOutput:
    """Sort passing results, top up with 'relaxed' (soft-preference-violating) ones if needed."""
    key = sort_key or (lambda r: (-r.score, r.product_id))
    passing = sorted(passing, key=key)[:top_n]
    closest = False
    if len(passing) < top_n and relaxed:
        passing += sorted(relaxed, key=key)[: top_n - len(passing)]
        closest = True
    for i, r in enumerate(passing, 1):
        r.rank = i
    return EngineOutput(version, passing, closest, "" if passing else empty_message, excluded)


def lin(x: float, x0: float, x1: float) -> float:
    """Linear 0..1 ramp between x0 and x1 (clamped)."""
    if x1 == x0:
        return 1.0
    return max(0.0, min(1.0, (x - x0) / (x1 - x0)))
