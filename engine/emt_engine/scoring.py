"""Scoring rules (backlog US-11.2, US-11.3, US-11.5).

Rules implemented exactly as specified:
1. Short-term occurrence = MAX(historical, occurrence short) when the event
   basis is "historical_forward" (Historical + forward-looking).
2. L_h = sum(weight x factor), using the risk or the opportunity weight set.
3. Opportunity cap: if occurrence in the horizon is below 3, L_h = MIN(L_h, 2).
4. Magnitude = weighted average of the non-blank dimensions, weights rescaled.
5. Score = L at the chosen horizon x M.
6. Rating: High if score >= 12; Medium if score >= 8 or M >= 4.5; Low otherwise.
7. "Material in" = the horizons where L_h x M >= 12.
"""

from __future__ import annotations

from .params import HORIZONS, LIKELIHOOD_FACTORS, MAGNITUDE_DIMENSIONS


def _r(x: float) -> float:
    return round(x + 0.0, 4)


def _num(v):
    if v is None or v == "":
        return None
    return float(v)


def occurrence_for(row: dict, horizon: str) -> float | None:
    occ = _num(row.get(f"occurrence_{horizon}"))
    if horizon == "short" and row.get("event_basis") == "historical_forward":
        hist = _num(row.get("historical"))
        if hist is not None:
            occ = hist if occ is None else max(hist, occ)
    return occ


def likelihood(row: dict, horizon: str, params: dict) -> float | None:
    side = "opportunity" if row.get("side") == "opportunity" else "risk"
    weights = params["likelihood_weights"][side]
    occ = occurrence_for(row, horizon)
    if occ is None:
        return None
    values = {
        "occurrence": occ,
        "reach": _num(row.get("reach")),
        "business_lines": _num(row.get("business_lines")),
        "own_operations": _num(row.get("own_operations")),
        "momentum": _num(row.get("momentum")),
    }
    if any(values[f] is None for f in LIKELIHOOD_FACTORS):
        return None
    lh = sum(float(weights[f]) * values[f] for f in LIKELIHOOD_FACTORS)
    th = params["thresholds"]
    if side == "opportunity" and occ < th["opportunity_cap_occurrence"]:
        lh = min(lh, float(th["opportunity_cap_value"]))
    return _r(lh)


def magnitude(row: dict, params: dict) -> float | None:
    weights = params["magnitude_weights"]
    used = {d: _num(row.get(d)) for d in MAGNITUDE_DIMENSIONS}
    used = {d: v for d, v in used.items() if v is not None}
    if not used:
        return None
    wsum = sum(float(weights[d]) for d in used)
    if wsum == 0:
        return None
    return _r(sum(float(weights[d]) * v for d, v in used.items()) / wsum)


def rating(score: float | None, m: float | None, params: dict) -> str | None:
    if score is None or m is None:
        return None
    th = params["thresholds"]
    if score >= th["high_score"] - 1e-9:
        return "High"
    if score >= th["medium_score"] - 1e-9 or m >= th["medium_magnitude"] - 1e-9:
        return "Medium"
    return "Low"


def proposed_horizon(l_by_h: dict) -> str | None:
    """Highest L, earliest horizon on a tie (US-11.3)."""
    best = None
    for h in HORIZONS:
        v = l_by_h.get(h)
        if v is None:
            continue
        if best is None or v > l_by_h[best] + 1e-9:
            best = h
    return best


def score_row(row: dict, params: dict) -> dict:
    l_by_h = {h: likelihood(row, h, params) for h in HORIZONS}
    m = magnitude(row, params)
    proposed = proposed_horizon(l_by_h)
    chosen = row.get("chosen_horizon") or proposed
    l_chosen = l_by_h.get(chosen) if chosen else None
    score = _r(l_chosen * m) if (l_chosen is not None and m is not None) else None
    th = params["thresholds"]["high_score"]
    material_in = [
        h for h in HORIZONS if l_by_h[h] is not None and m is not None and l_by_h[h] * m >= th - 1e-9
    ]
    return {
        "likelihood": l_by_h,
        "occurrence_short_used": occurrence_for(row, "short"),
        "magnitude": m,
        "proposed_horizon": proposed,
        "chosen_horizon": chosen,
        "horizon_overridden": bool(row.get("chosen_horizon")) and row.get("chosen_horizon") != proposed,
        "likelihood_chosen": l_chosen,
        "score": score,
        "rating": rating(score, m, params),
        "material_in": material_in,
    }


def distance_to_high(row: dict, params: dict) -> list[str]:
    """Single one-step changes (+1 on one factor) that would make the row High (US-11.5)."""
    base = score_row(row, params)
    if base["rating"] == "High" or base["score"] is None:
        return []
    out: list[str] = []
    h = base["chosen_horizon"]
    fields = [f"occurrence_{h}", "reach", "business_lines", "own_operations", "momentum"] + MAGNITUDE_DIMENSIONS
    for f in fields:
        cur = _num(row.get(f))
        if cur is None or cur >= 5:
            continue
        trial = dict(row)
        trial[f] = cur + 1
        res = score_row(trial, params)
        if res["rating"] == "High":
            out.append(f"{f.replace('_', ' ')} {int(cur)} -> {int(cur + 1)} makes it High (score {res['score']:.2f})")
    return out
