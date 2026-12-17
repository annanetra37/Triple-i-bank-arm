"""Method parameters (backlog US-3.5).

IMPORTANT: the numeric weights below are PLACEHOLDERS so the tool works out of
the box. Replace them with the values from the V15 workbook, sheet 7, by
publishing a new library version (Library > Parameters). Every weight set must
sum to 100% (quality check Q02).
"""

from __future__ import annotations

import copy

LIKELIHOOD_FACTORS = ["occurrence", "reach", "business_lines", "own_operations", "momentum"]
MAGNITUDE_DIMENSIONS = ["financial", "strategic", "regulatory", "operational", "reputational"]
HORIZONS = ["short", "medium", "long"]
SIGNALS = ["s1", "s2", "s3", "s4", "s5"]

DEFAULT_PARAMETERS: dict = {
    "likelihood_weights": {
        "risk": {
            "occurrence": 0.40,
            "reach": 0.20,
            "business_lines": 0.15,
            "own_operations": 0.10,
            "momentum": 0.15,
        },
        "opportunity": {
            "occurrence": 0.35,
            "reach": 0.25,
            "business_lines": 0.15,
            "own_operations": 0.05,
            "momentum": 0.20,
        },
    },
    "magnitude_weights": {
        "financial": 0.30,
        "strategic": 0.20,
        "regulatory": 0.20,
        "operational": 0.15,
        "reputational": 0.15,
    },
    "thresholds": {
        "high_score": 12.0,
        "medium_score": 8.0,
        "medium_magnitude": 4.5,
        "opportunity_cap_occurrence": 3,
        "opportunity_cap_value": 2.0,
    },
    "layer2": {"strong_total": 7, "strong_min_twos": 3, "moderate_total": 5},
    "layer3": {"lead_peers_at_2": 2},
    "anchors": {
        str(i): {
            "risk": f"Anchor {i} (risk reading) - replace with V15 sheet 7 text",
            "opportunity": f"Anchor {i} (opportunity reading) - replace with V15 sheet 7 text",
        }
        for i in range(1, 6)
    },
    "financial_anchor_pct_pbt": {"1": 0.5, "2": 1.0, "3": 2.5, "4": 5.0, "5": 10.0},
    "grouping_rules": {
        "R1": "Same underlying event or driver",
        "R2": "Same affected stakeholders and value-chain node",
        "R3": "Same disclosure requirement cluster",
        "R4": "Cause and effect of the same issue",
        "R5": "Sub-topic too small to score on its own",
        "R6": "Kept apart: different risk channel or horizon",
    },
}


def default_parameters() -> dict:
    return copy.deepcopy(DEFAULT_PARAMETERS)


def validate_parameters(params: dict) -> list[str]:
    """Return a list of problems (empty = valid). Used by Q02 and library publish."""
    problems: list[str] = []
    for side, weights in params.get("likelihood_weights", {}).items():
        total = round(sum(float(v) for v in weights.values()) * 100, 6)
        if abs(total - 100) > 1e-6:
            problems.append(f"Likelihood weights ({side}) sum to {total:g}%, not 100%")
        missing = set(LIKELIHOOD_FACTORS) - set(weights)
        if missing:
            problems.append(f"Likelihood weights ({side}) missing: {', '.join(sorted(missing))}")
    mw = params.get("magnitude_weights", {})
    total = round(sum(float(v) for v in mw.values()) * 100, 6)
    if abs(total - 100) > 1e-6:
        problems.append(f"Magnitude weights sum to {total:g}%, not 100%")
    return problems
