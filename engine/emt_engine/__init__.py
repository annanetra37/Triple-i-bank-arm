"""emt_engine: the pure ESG Materiality Toolkit engine.

The engine never touches a database, a file or the network. It receives one
frozen input snapshot (plain JSON-compatible dict) and returns plain JSON
results. Because of that, any past run can be reproduced exactly from its
stored snapshot (backlog US-2.7, US-11.2).
"""

from .checks import run_checks
from .layers import layer2_strength, layer3_outcome, suggested_verdict
from .params import DEFAULT_PARAMETERS, validate_parameters
from .run import ENGINE_VERSION, run_engine, snapshot_hash
from .scoring import distance_to_high, score_row
from .text import render as render_text

__all__ = [
    "DEFAULT_PARAMETERS",
    "validate_parameters",
    "score_row",
    "distance_to_high",
    "layer2_strength",
    "layer3_outcome",
    "suggested_verdict",
    "run_checks",
    "run_engine",
    "ENGINE_VERSION",
    "snapshot_hash",
    "render_text",
]
