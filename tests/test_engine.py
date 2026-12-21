import copy

import pytest
from emt_engine import DEFAULT_PARAMETERS, layer2_strength, layer3_outcome, run_engine, score_row, validate_parameters
from emt_engine.checks import typed_numbers

P = DEFAULT_PARAMETERS


def row(**kw):
    base = dict(side="risk", event_basis="forward", historical=None,
                occurrence_short=3, occurrence_medium=3, occurrence_long=3,
                reach=3, business_lines=3, own_operations=3, momentum=3,
                financial=3, strategic=3, regulatory=3, operational=3, reputational=3)
    base.update(kw)
    return base


def test_default_weights_sum_to_100():
    assert validate_parameters(P) == []


def test_bad_weights_flagged():
    p = copy.deepcopy(P)
    p["magnitude_weights"]["financial"] = 0.5
    assert any("Magnitude" in x for x in validate_parameters(p))


def test_all_threes_score_9_medium():
    r = score_row(row(), P)
    assert r["likelihood"] == {"short": 3.0, "medium": 3.0, "long": 3.0}
    assert r["magnitude"] == 3.0
    assert r["score"] == 9.0
    assert r["rating"] == "Medium"
    assert r["material_in"] == []


def test_short_term_uses_max_of_historical_when_historical_forward():
    r = score_row(row(event_basis="historical_forward", historical=5, occurrence_short=2), P)
    assert r["occurrence_short_used"] == 5
    r2 = score_row(row(event_basis="forward", historical=5, occurrence_short=2), P)
    assert r2["occurrence_short_used"] == 2


def test_likelihood_weighted_sum():
    r = score_row(row(occurrence_short=5, reach=1, business_lines=1, own_operations=1, momentum=1), P)
    w = P["likelihood_weights"]["risk"]
    assert r["likelihood"]["short"] == pytest.approx(5 * w["occurrence"] + (1 - w["occurrence"]))


def test_opportunity_cap():
    r = score_row(row(side="opportunity", occurrence_short=2, reach=5, business_lines=5, own_operations=5,
                      momentum=5, occurrence_medium=4), P)
    assert r["likelihood"]["short"] == 2.0
    assert r["likelihood"]["medium"] > 2.0


def test_magnitude_rescales_non_blank():
    r = score_row(row(side="opportunity", financial=4, strategic=None, regulatory=None,
                      operational=None, reputational=None), P)
    assert r["magnitude"] == 4.0


def test_rating_thresholds():
    assert score_row(row(financial=5, strategic=5, regulatory=5, operational=5, reputational=5,
                         occurrence_short=2, occurrence_medium=2, occurrence_long=2,
                         reach=2, business_lines=2, own_operations=2, momentum=2), P)["rating"] == "Medium"  # M>=4.5
    hi = score_row(row(occurrence_short=4, reach=4, business_lines=4, own_operations=4, momentum=4,
                       financial=4, strategic=4, regulatory=4, operational=4, reputational=4), P)
    assert hi["score"] == 16.0 and hi["rating"] == "High" and "short" in hi["material_in"]
    lo = score_row(row(occurrence_short=1, occurrence_medium=1, occurrence_long=1, reach=1,
                       business_lines=1, own_operations=1, momentum=1), P)
    assert lo["rating"] == "Low"


def test_proposed_horizon_highest_earliest_on_tie():
    r = score_row(row(occurrence_short=2, occurrence_medium=4, occurrence_long=4), P)
    assert r["proposed_horizon"] == "medium"
    r = score_row(row(occurrence_short=2, occurrence_medium=4, occurrence_long=4, chosen_horizon="long"), P)
    assert r["chosen_horizon"] == "long" and r["horizon_overridden"] is True
    assert r["proposed_horizon"] == "medium"


def test_layer2_strength():
    assert layer2_strength(dict(s1=2, s2=2, s3=2, s4=1, s5=0), P)["strength"] == "Strong"
    assert layer2_strength(dict(s1=2, s2=2, s3=1, s4=1, s5=1), P)["strength"] == "Moderate"  # 7 but only 2 twos
    assert layer2_strength(dict(s1=1, s2=1, s3=1, s4=1, s5=0), P)["strength"] == "Weak"


def test_critical_rule_lifts_signal():
    t = dict(s1=2, s2=2, s3=0, s4=0, s5=0, critical_rule_applied=True, critical_signal="s3")
    assert layer2_strength(t, P)["total"] == 5


def test_layer3_outcomes():
    assert layer3_outcome({"verdict": "Keep", "l1_result": "Pass"}, [2, 2, 1], P)["outcome"] == "Confirmed"
    assert layer3_outcome({"verdict": "Drop", "l1_result": "Pass"}, [2, 2], P)["outcome"] == "Added"
    assert layer3_outcome({"verdict": "Keep", "l1_result": "Pass"}, [1], P)["outcome"] == "Kept - bank-specific"
    assert layer3_outcome({"verdict": "Drop", "l1_result": "Pass", "s2_relevant": True}, [], P)["final_role"] == "Lead"
    assert layer3_outcome({"verdict": "Drop", "l1_result": "Pass"}, [], P)["final_role"] == "Not material"
    assert layer3_outcome({"preset_role": "Core"}, [], P)["final_role"] == "Core"
    o = layer3_outcome({"verdict": "Drop", "l1_result": "Pass", "l3_override_role": "Lead"}, [], P)
    assert o["final_role"] == "Lead" and o["overridden"]


def test_q01_typed_numbers():
    assert typed_numbers("The score of 8.7 is Low")
    assert typed_numbers("about 2% of PBT")
    assert not typed_numbers("The score is {row.score} and rating {row.rating}")
    assert not typed_numbers("Armenia adopted the law in 2023.")


def test_run_engine_is_deterministic_and_checks():
    snap = {
        "parameters": P,
        "topics": [
            {"topic_id": "t1", "code": "E01", "l1_result": "Pass", "s1": 2, "s2": 2, "s3": 2, "s4": 1,
             "verdict": "Keep", "candidate_id": "c1", "citation_count": {"s1": 1, "s2": 1, "s3": 1, "s4": 1}},
            {"topic_id": "t2", "code": "E02", "l1_result": "Filter out"},
        ],
        "peers": [{"id": "p1"}, {"id": "p2"}],
        "peer_scores": [{"peer_id": "p1", "topic_id": "t1", "score": 2}, {"peer_id": "p2", "topic_id": "t1", "score": 2}],
        "candidates": [{"id": "c1", "code": "T01", "name": "Climate"}],
        "rows": [dict(row(), id="r1", code="T01-R", candidate_id="c1", rationale="Score is {row.score}")],
    }
    a, b = run_engine(snap), run_engine(copy.deepcopy(snap))
    assert a == b
    assert a["funnel"]["universe"] == 2 and a["funnel"]["layer3_lead"] == 1
    assert a["ratings"]["Medium"] == 1
    assert [c["code"] for c in a["checks"]] == []
    snap["rows"][0]["side"] = "opportunity"
    assert any(c["code"] == "Q05" for c in run_engine(snap)["checks"])


def test_rationale_placeholders_render_from_the_run():
    from emt_engine import render_text

    results = {"rows": [{"row_id": "r1", "code": "K01-R", "candidate_code": "K01", "side": "risk", "score": 3.456,
                         "rating": "High", "likelihood_chosen": 3.2, "magnitude": 3.7, "chosen_horizon": "Medium",
                         "name": "Floods", "distance_to_high": 0}],
               "ratings": {"High": 5, "Medium": 7, "Low": 1}, "funnel": {"universe": 75}}
    snap = {"rows": [{"id": "r1", "financial": 3}], "parameters": {"financial_anchor_pct_pbt": {"3": 2.5}}}
    text, unknown = render_text("Score {row.score} ({row.rating}), about {pct_pbt} of PBT; K01 is {K01.rating}; "
                                "{ratings.High} High of {funnel.universe}; {nope.score}", results, snap, "r1")
    assert text == "Score 3.46 (High), about 2.5% of PBT; K01 is High; 5 High of 75; {nope.score}"
    assert unknown == ["{nope.score}"]
