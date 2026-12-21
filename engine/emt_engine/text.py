"""Rationale templates (US-11.8): text with placeholders always matches the numbers.

Write {row.score} in a row's rationale and it becomes that row's score from the run; write
{K03-R.rating} to quote another row, {K03.rating} for a candidate (its risk row first), {pct_pbt}
for the row's financial anchor as a % of profit before tax, {ratings.High} or {funnel.universe}
for summary numbers. Unknown placeholders are left as they are and reported.
"""

from __future__ import annotations

import re

PLACEHOLDER = re.compile(r"\{\s*([A-Za-z0-9_.\-]+)\s*\}")
ROW_FIELDS = {
    "score": lambda r: f"{r['score']:.2f}" if r.get("score") is not None else "–",
    "rating": lambda r: r.get("rating") or "–",
    "likelihood": lambda r: f"{r['likelihood_chosen']:.2f}" if r.get("likelihood_chosen") is not None else "–",
    "magnitude": lambda r: f"{r['magnitude']:.2f}" if r.get("magnitude") is not None else "–",
    "horizon": lambda r: r.get("chosen_horizon") or "–",
    "chosen_horizon": lambda r: r.get("chosen_horizon") or "–",
    "code": lambda r: r.get("code") or "–",
    "name": lambda r: r.get("name") or "–",
    "distance_to_high": lambda r: (f"{r['distance_to_high']:.2f}" if isinstance(r.get("distance_to_high"), (int, float))
                                   else str(r.get("distance_to_high") or "–")),
}


def _pct_pbt(row_input: dict | None, params: dict) -> str | None:
    if not row_input or row_input.get("financial") in (None, ""):
        return None
    pct = (params.get("financial_anchor_pct_pbt") or {}).get(str(row_input["financial"]))
    return None if pct is None else f"{pct:g}%"


def render(text: str | None, results: dict, snapshot: dict, row_id: str | None = None) -> tuple[str, list[str]]:
    """Return (rendered text, unknown placeholders)."""
    if not text:
        return text or "", []
    rows = results.get("rows", [])
    by_id = {r["row_id"]: r for r in rows}
    by_code = {str(r.get("code")).upper(): r for r in rows}
    by_cand: dict[str, dict] = {}
    for r in sorted(rows, key=lambda x: x.get("side") != "risk"):
        by_cand.setdefault(str(r.get("candidate_code")).upper(), r)
    inputs = {r["id"]: r for r in snapshot.get("rows", [])}
    params = snapshot.get("parameters", {})
    unknown: list[str] = []

    def sub(m: re.Match) -> str:
        key = m.group(1)
        parts = key.split(".")
        if key == "pct_pbt" or key == "row.pct_pbt":
            v = _pct_pbt(inputs.get(row_id or ""), params)
            if v is not None:
                return v
        elif len(parts) == 2 and parts[0] in ("ratings", "funnel"):
            v = (results.get(parts[0]) or {}).get(parts[1])
            if v is not None:
                return str(v)
        elif len(parts) == 2 and parts[1] in ROW_FIELDS:
            who = parts[0]
            r = by_id.get(row_id or "") if who == "row" else by_code.get(who.upper()) or by_cand.get(who.upper())
            if r is not None:
                return ROW_FIELDS[parts[1]](r)
        elif len(parts) == 2 and parts[1] == "pct_pbt":
            r = by_code.get(parts[0].upper()) or by_cand.get(parts[0].upper())
            v = _pct_pbt(inputs.get(r["row_id"]) if r else None, params)
            if v is not None:
                return v
        unknown.append(m.group(0))
        return m.group(0)

    return PLACEHOLDER.sub(sub, text), unknown
