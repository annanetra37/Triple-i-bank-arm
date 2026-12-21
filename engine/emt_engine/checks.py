"""Quality checks that can be decided from the snapshot alone (US-16.1).

Checks needing database state (Q08, Q09, Q11, Q14-Q17) run in the API and are
merged with these results there.
"""

from __future__ import annotations

import re

from .params import SIGNALS, validate_parameters
from .text import render

# A digit typed close to a score word, e.g. "score of 8.7" or "rated 12 (High)".
_SCORE_WORDS = r"(score[sd]?|rating|rated|likelihood|magnitude|high|medium|low|pbt)"
_Q01 = re.compile(
    rf"(\b{_SCORE_WORDS}\b[^.{{}}\n]{{0,15}}?\d)|(\d[\d.,%]*\s*(?:%\s*)?(?:of\s+)?\b{_SCORE_WORDS}\b)",
    re.IGNORECASE,
)
_PLACEHOLDER = re.compile(r"\{[^{}]*\}")


def typed_numbers(text: str | None) -> list[str]:
    if not text:
        return []
    clean = _PLACEHOLDER.sub(" ", text)
    return [m.group(0).strip() for m in _Q01.finditer(clean)]


def _issue(code, severity, message, object_type=None, object_id=None, object_code=None):
    return {
        "code": code,
        "severity": severity,
        "message": message,
        "object_type": object_type,
        "object_id": object_id,
        "object_code": object_code,
    }


def run_checks(snapshot: dict, results: dict | None = None) -> list[dict]:
    issues: list[dict] = []
    params = snapshot["parameters"]
    topics = snapshot.get("topics", [])
    rows = snapshot.get("rows", [])
    candidates = snapshot.get("candidates", [])

    # Q01: typed digits next to score words in narrative text.
    for r in rows:
        for field in ("rationale", "event_description"):
            hits = typed_numbers(r.get(field))
            if hits:
                issues.append(_issue("Q01", "error",
                    f"{field.replace('_', ' ').capitalize()} contains typed numbers next to score words "
                    f"({'; '.join(hits[:3])}). Use placeholders such as {{row.score}}.",
                    "scoring_row", r["id"], r.get("code")))

        if results is not None:
            for field in ("rationale", "event_description"):
                _, unknown = render(r.get(field), results, snapshot, r["id"])
                if unknown:
                    issues.append(_issue("Q01", "warning",
                        f"{field.replace('_', ' ').capitalize()} has placeholders the toolkit does not know "
                        f"({', '.join(unknown[:3])}); they will be exported as typed.",
                        "scoring_row", r["id"], r.get("code")))

    # Q02: weight sets must sum to 100%.
    for p in validate_parameters(params):
        issues.append(_issue("Q02", "error", p, "library_version", None, snapshot.get("library_version")))

    # Q03/Q04 need layer results.
    if results is not None:
        journey = results.get("topic_journey", [])
        if len(journey) != len(topics):
            issues.append(_issue("Q03", "error",
                f"Topic journey has {len(journey)} topics but the universe has {len(topics)}"))
        roles = {t["topic_id"]: t for t in results.get("topics", [])}
        cand_ids = {c["id"] for c in candidates}
        leads_per_cand = {c["id"]: 0 for c in candidates}
        for t in topics:
            role = roles.get(t["topic_id"], {}).get("final_role")
            if role == "Lead":
                if not t.get("candidate_id") or t["candidate_id"] not in cand_ids:
                    issues.append(_issue("Q04", "error", f"Lead topic {t['code']} is in no candidate",
                                         "topic_assessment", t.get("assessment_id"), t["code"]))
                else:
                    leads_per_cand[t["candidate_id"]] += 1
        for c in candidates:
            if leads_per_cand.get(c["id"], 0) == 0:
                issues.append(_issue("Q04", "error", f"Candidate {c['code']} has no lead topic",
                                     "candidate", c["id"], c["code"]))

    # Q05: an opportunity row must name its source topic.
    for r in rows:
        if r.get("side") == "opportunity" and not r.get("source_topic_id"):
            issues.append(_issue("Q05", "error", f"Opportunity row {r.get('code')} has no source topic",
                                 "scoring_row", r["id"], r.get("code")))

    # Q06 / Q07: signal citations and critical-rule reasons.
    for t in topics:
        cites = t.get("citation_count") or {}
        for s in SIGNALS:
            if int(t.get(s) or 0) > 0 and not cites.get(s):
                issues.append(_issue("Q06", "error", f"{t['code']} {s.upper()} is above 0 without a citation",
                                     "topic_assessment", t.get("assessment_id"), t["code"]))
        if t.get("critical_rule_applied") and not (t.get("critical_reason") or "").strip():
            issues.append(_issue("Q07", "error", f"{t['code']} critical-topic rule applied without a reason",
                                 "topic_assessment", t.get("assessment_id"), t["code"]))

    # Q12: a funding source allocated to more than one opportunity row.
    seen: dict[str, str] = {}
    for r in rows:
        for fs in r.get("funding_sources") or []:
            if fs in seen and seen[fs] != r["id"]:
                issues.append(_issue("Q12", "error",
                    f"Funding source '{fs}' is allocated to more than one opportunity row",
                    "scoring_row", r["id"], r.get("code")))
            seen.setdefault(fs, r["id"])

    # Q13: provisional row without open item or reason.
    for r in rows:
        if r.get("provisional") and not (r.get("provisional_reason") or "").strip() and not r.get("open_requests"):
            issues.append(_issue("Q13", "warning", f"Provisional row {r.get('code')} has no open item or reason",
                                 "scoring_row", r["id"], r.get("code")))
    return issues
