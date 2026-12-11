"""Learning from your own crafts: how far your real costs were from the app's estimates.

The odds stay exact (game data and simulation). What your record corrects is the cost estimate: luck,
prices you really paid, mistakes and things the engine does not model. Each logged craft gives
ratio = real chaos / estimated chaos. The correction is the geometric mean of the ratios, pulled toward
1 (= "the estimate was right") as if PRIOR crafts had matched the estimate exactly, so one lucky or
unlucky craft cannot swing it. Crafts you gave up on count with what they cost so far (a lower bound).
"""
from __future__ import annotations

import math

PRIOR = 2  # imaginary crafts that matched the estimate; their weight fades as real ones are logged
MIN_OVERALL = 3  # crafts before the record of all methods together is used for a method with none of its own


def record(ratios: list[float]) -> dict | None:
    """{'factor', 'n', 'low', 'high'} from real/estimated ratios; low/high is a rough 95% band (3+ crafts)."""
    logs = [math.log(r) for r in ratios if r > 0]
    if not logs:
        return None
    n = len(logs)
    mean = sum(logs) / (n + PRIOR)
    out = {"factor": math.exp(mean), "n": n, "low": None, "high": None}
    if n >= 3:
        sd = math.sqrt(sum((x - sum(logs) / n) ** 2 for x in logs) / (n - 1))
        out.update(low=math.exp(mean - 1.96 * sd / math.sqrt(n)), high=math.exp(mean + 1.96 * sd / math.sqrt(n)))
    return out


def learned(rows: list[dict]) -> dict:
    """rows: logged crafts with 'method', 'predicted_chaos', 'actual_chaos'. -> {'all': record, 'methods': {method: record}}."""
    usable = [r for r in rows if (r.get("predicted_chaos") or 0) > 0 and (r.get("actual_chaos") or 0) > 0]
    by: dict[str, list[float]] = {}
    for r in usable:
        by.setdefault(r["method"], []).append(r["actual_chaos"] / r["predicted_chaos"])
    return {"all": record([x for v in by.values() for x in v]), "methods": {m: record(v) for m, v in by.items()}}


def correction(learn: dict, method: str) -> dict | None:
    """The record to apply to an estimate of this method: its own, else all crafts once there are enough."""
    own = learn["methods"].get(method)
    if own:
        return {**own, "based_on": method}
    if learn["all"] and learn["all"]["n"] >= MIN_OVERALL:
        return {**learn["all"], "based_on": "all your crafts"}
    return None
