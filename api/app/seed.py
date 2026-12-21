"""Bootstrap data. Idempotent: safe to run on every deploy (`python -m app.seed`).

- Creates the first Admin from ADMIN_EMAIL / ADMIN_PASSWORD if no user exists.
- Creates the DEMO library version (illustrative content) if no library exists.
- With SEED_DEMO=true, creates a fictional "Demo Bank" engagement with sample data
  so every screen can be tried. All demo content is illustrative, not client data.

The real library (378 requirements, 75 topics, 204 questions, method parameters,
five peers) must be imported from the V15 workbook: see docs/DATA_IMPORT.md.
"""

from __future__ import annotations

import hashlib
import logging

from emt_engine import DEFAULT_PARAMETERS
from sqlalchemy import select

from . import audit, storage
from .config import get_settings
from .db import SessionLocal
from .models import (
    STEPS,
    Candidate,
    Citation,
    Document,
    DocumentVersion,
    Engagement,
    EngagementMember,
    EngagementPeer,
    EngagementStep,
    LibraryVersion,
    Peer,
    PeerScore,
    RequestTemplate,
    Requirement,
    RoleAssignment,
    ScoringRow,
    Tenant,
    Topic,
    TopicAssessment,
    User,
    utcnow,
)
from .security import hash_password

log = logging.getLogger("emt.seed")

TOPICS = [
    # code, name, theme, preset_role, s2_relevant
    ("E01", "Transition risk in the lending portfolio", "Climate", None, True),
    ("E02", "Physical climate risk to collateral and borrowers", "Climate", None, True),
    ("E03", "Financed emissions (Scope 3 category 15)", "Climate", None, True),
    ("E04", "Own operations energy use and Scope 1-2 emissions", "Climate", None, True),
    ("E05", "Green and sustainable finance products", "Climate", None, True),
    ("E06", "Water stress in agriculture lending", "Environment", None, False),
    ("E07", "Biodiversity and land use impacts of financed projects", "Environment", None, False),
    ("E08", "Pollution and mining sector exposure", "Environment", None, False),
    ("E09", "Energy efficiency lending for households", "Climate", None, True),
    ("E10", "Renewable energy project finance", "Climate", None, True),
    ("E11", "Environmental and social risk management of loans (ESMS)", "Environment", None, False),
    ("E12", "Waste and resource use in own operations", "Environment", None, False),
    ("S01", "Financial inclusion and access to finance", "Social", None, False),
    ("S02", "MSME and women-led business finance", "Social", None, False),
    ("S03", "Customer protection and responsible lending", "Social", None, False),
    ("S04", "Data privacy and cyber security", "Social", None, False),
    ("S05", "Employee development and retention", "Social", None, False),
    ("S06", "Diversity, equity and inclusion", "Social", None, False),
    ("S07", "Health and safety", "Social", None, False),
    ("S08", "Community investment", "Social", None, False),
    ("S09", "Human rights in the value chain", "Social", None, False),
    ("S10", "Digital banking and service accessibility", "Social", None, False),
    ("G01", "Board oversight of sustainability", "Governance", "Enabler", True),
    ("G02", "Management roles and responsibilities for ESG", "Governance", "Enabler", True),
    ("G03", "Risk management integration of ESG", "Governance", "Enabler", True),
    ("G04", "Strategy and resilience (scenario analysis)", "Governance", "Enabler", True),
    ("G05", "Metrics, targets and remuneration links", "Governance", "Enabler", True),
    ("G06", "Business ethics and anti-corruption", "Governance", None, False),
    ("G07", "Anti-money laundering and sanctions", "Governance", None, False),
    ("G08", "Regulatory compliance (CBA ESG requirements)", "Governance", None, True),
    ("G09", "Tax transparency", "Governance", None, False),
    ("G10", "Responsible procurement", "Governance", None, False),
    ("G16", "Data quality and ESG data systems", "Governance", "Enabler", True),
    ("G17", "Internal control over sustainability reporting", "Governance", "Enabler", True),
    ("X01", "Climate-related risks and opportunities (IFRS S2 core)", "Core", "Core", True),
    ("X02", "General sustainability-related disclosures (IFRS S1 core)", "Core", "Core", False),
    ("X03", "Industry-based metrics for commercial banks", "Core", "Core", True),
    ("X04", "Cross-industry climate metrics", "Core", "Core", True),
]

REQUESTS = [
    ("R01", "Annual report and audited financial statements", "Bank profile, PBT, equity, gross loans", "High"),
    ("R02", "Strategy document and business plan", "Horizons, strategic momentum", "High"),
    ("R03", "Risk management framework and risk appetite", "Layer 2 signals, risk integration", "High"),
    ("R04", "Contract-level loan book extract", "Portfolio analytics", "High"),
    ("R05", "Board and committee minutes on ESG", "Governance signals", "Medium"),
    ("R06", "Environmental and social management system (ESMS)", "E11, E&S risk", "Medium"),
    ("R07", "Green / sustainable product list and volumes", "Opportunities, funding allocation", "Medium"),
    ("R08", "IFI funding agreements (green / MSME credit lines)", "Funding source allocation", "Medium"),
    ("R09", "Energy and fuel consumption of own operations", "Scope 1-2 baseline", "Low"),
    ("R10", "Customer complaints statistics", "S03 evidence", "Low"),
    ("R11", "HR statistics (headcount, turnover, training)", "S05, S06 evidence", "Low"),
    ("R12", "Information security policy and incident log", "S04 evidence", "Medium"),
    ("R13", "CBA correspondence on ESG and climate", "G08, regulatory momentum", "Medium"),
    ("R14", "Collateral register with locations", "Physical risk overlay", "Medium"),
    ("R15", "Existing ESG or sustainability report", "Baseline disclosures", "Low"),
]


def ensure_admin(db) -> None:
    s = get_settings()
    if db.execute(select(User).limit(1)).first():
        return
    if not (s.admin_email and s.admin_password):
        log.warning("No users exist. Set ADMIN_EMAIL and ADMIN_PASSWORD to create the first admin.")
        return
    u = User(email=s.admin_email.lower(), name="Administrator", password_hash=hash_password(s.admin_password))
    db.add(u)
    db.flush()
    for role in ("admin", "library_admin", "lead_reviewer"):
        db.add(RoleAssignment(user_id=u.id, role=role))
    log.info("Created admin %s", u.email)


def ensure_library(db) -> LibraryVersion:
    lib = db.execute(select(LibraryVersion).order_by(LibraryVersion.created_at).limit(1)).scalar_one_or_none()
    if lib:
        return lib
    lib = LibraryVersion(code="DEMO-2026.1", status="Published", parameters=DEFAULT_PARAMETERS,
                         change_notes="Illustrative starter library. Replace with the V15 library (see docs).",
                         published_at=utcnow())
    db.add(lib)
    db.flush()
    topics = {}
    for code, name, theme, preset, s2 in TOPICS:
        t = Topic(library_version_id=lib.id, code=code, name=name, theme=theme, preset_role=preset, s2_relevant=s2)
        db.add(t)
        db.flush()
        topics[code] = t
    reqs = [
        ("S1-26", "IFRS S1", "26", "Governance body oversight of sustainability-related risks and opportunities", "G01"),
        ("S1-30", "IFRS S1", "30", "Short, medium and long-term horizons and their link to planning", "G04"),
        ("S2-6", "IFRS S2", "6", "Governance of climate-related risks and opportunities", "G01"),
        ("S2-10", "IFRS S2", "10", "Climate-related risks and opportunities that could affect prospects", "X01"),
        ("S2-22", "IFRS S2", "22", "Climate resilience and scenario analysis", "G04"),
        ("S2-25", "IFRS S2", "25", "Processes to identify, assess and monitor climate risks", "G03"),
        ("S2-29a", "IFRS S2", "29(a)", "Scope 1, 2 and 3 greenhouse gas emissions", "X04"),
        ("S2-29c", "IFRS S2", "29(c)", "Assets vulnerable to physical risks", "E02"),
        ("S2-B58", "IFRS S2", "B58-B63", "Financed emissions for commercial banking", "E03"),
        ("CBA-1", "CBA", "ESG regulation", "CBA expectations for ESG risk management in banks", "G08"),
    ]
    for code, std, para, text, tc in reqs:
        db.add(Requirement(library_version_id=lib.id, code=code, standard=std, paragraph=para, text=text,
                           lens="Disclosure", topic_id=topics[tc].id))
    for code, title, purpose, prio in REQUESTS:
        db.add(RequestTemplate(library_version_id=lib.id, code=code, title=title, purpose=purpose, priority=prio))
    peer_names = ["Peer Bank A", "Peer Bank B", "Peer Bank C", "Peer Bank D", "Peer Bank E"]
    for pn in peer_names:
        p = Peer(library_version_id=lib.id, name=pn, country="Illustrative", report_year=2025,
                 report_title="Sustainability report 2025 (illustrative)",
                 method_note="Illustrative peer used for the demo library")
        db.add(p)
        db.flush()
        for j, (code, *_rest) in enumerate(TOPICS):
            if topics[code].preset_role:
                continue
            score = (hash_int(f"{pn}{code}") % 3)
            db.add(PeerScore(peer_id=p.id, topic_id=topics[code].id, score=score,
                             citation="Illustrative quote" if score else None, page=str(10 + j) if score else None))
    log.info("Created library %s", lib.code)
    return lib


def hash_int(s: str) -> int:
    return int(hashlib.sha256(s.encode()).hexdigest()[:8], 16)


def ensure_demo(db, lib: LibraryVersion) -> None:
    if db.execute(select(Tenant).where(Tenant.code == "DEMO")).first():
        return
    admin = db.execute(select(User).order_by(User.created_at).limit(1)).scalar_one_or_none()
    tenant = Tenant(code="DEMO", name="Demo Bank (sample data)")
    db.add(tenant)
    db.flush()
    eng = Engagement(tenant_id=tenant.id, code="DEMO-2026-01", name="IFRS S1/S2 materiality 2026", financial_year=2026,
                     library_version_id=lib.id, status="In progress",
                     profile={"pbt": 20_000_000_000, "equity": 120_000_000_000, "total_gross_loans": 600_000_000_000,
                              "reporting_currency": "AMD", "segments": "Corporate, SME, Retail",
                              "perimeter": "Bank only (illustrative)"},
                     horizons={"short_years": 1, "medium_years": 5, "short_link": "Annual budget",
                               "medium_link": "2026-2030 strategy", "long_link": "Beyond the strategy period"})
    db.add(eng)
    db.flush()
    for no, name in STEPS:
        db.add(EngagementStep(tenant_id=tenant.id, engagement_id=eng.id, step_no=no, name=name))
    if admin:
        db.add(EngagementMember(tenant_id=tenant.id, engagement_id=eng.id, user_id=admin.id))
    docs = []
    for i, (code, title, purpose, prio) in enumerate(REQUESTS, start=1):
        status = "Received" if i <= 6 else ("Requested" if i <= 11 else "Not requested")
        d = Document(tenant_id=tenant.id, engagement_id=eng.id, code=f"D{i:02d}", title=title, purpose=purpose,
                     priority=prio, request_code=code, status=status, bank_owner="Demo coordinator",
                     requested_at=utcnow() if status != "Not requested" else None,
                     received_at=utcnow() if status == "Received" else None)
        db.add(d)
        docs.append(d)
    db.flush()
    versions = {}
    for d in docs[:6]:
        data = f"Illustrative file for {d.title}\n".encode()
        key = f"tenants/{tenant.id}/{eng.id}/documents/{d.id}/v1-demo.txt"
        storage.put(db, key, data, "text/plain")
        v = DocumentVersion(tenant_id=tenant.id, engagement_id=eng.id, document_id=d.id, version_no=1,
                            filename=f"{d.request_code}_demo.txt", content_type="text/plain", size=len(data),
                            sha256=hashlib.sha256(data).hexdigest(), storage_key=key)
        db.add(v)
        db.flush()
        versions[d.request_code] = v

    topics = {t.code: t for t in db.execute(select(Topic).where(Topic.library_version_id == lib.id)).scalars()}
    l2 = {  # signals for passing topics: s1..s5, verdict
        "E01": (2, 2, 2, 1, 1, "Keep"), "E02": (2, 1, 2, 2, 1, "Keep"), "E03": (1, 2, 1, 1, 0, "Tentative"),
        "E05": (2, 2, 2, 1, 1, "Keep"), "E09": (1, 1, 1, 1, 0, "Drop"), "E10": (2, 1, 1, 1, 1, "Tentative"),
        "E11": (2, 2, 1, 2, 2, "Keep"), "S01": (2, 2, 2, 2, 1, "Keep"), "S02": (2, 2, 2, 1, 2, "Keep"),
        "S03": (1, 2, 1, 1, 1, "Tentative"), "S04": (2, 2, 2, 2, 1, "Keep"), "S05": (1, 1, 1, 0, 0, "Drop"),
        "G06": (1, 1, 2, 1, 0, "Drop"), "G07": (2, 1, 2, 1, 1, "Tentative"), "G08": (2, 2, 2, 1, 1, "Keep"),
    }
    assessments = {}
    # Illustrative value-chain links by theme: Environment, Social, Governance
    DEMO_NODES = {"E": "C3, C10, D4, D5, D6, D7", "S": "C5, C7, D1, D2, D3, D11", "G": "C1, C2, C8, U2, U3"}
    for code, t in topics.items():
        a = TopicAssessment(tenant_id=tenant.id, engagement_id=eng.id, topic_id=t.id, code=code)
        if t.preset_role:
            a.l1_result = t.preset_role
        elif code in l2:
            s = l2[code]
            a.l1_result = "Pass"
            a.l1_nodes = DEMO_NODES.get(code[0], "C3, D3, D4")
            a.l1_risk_channel = "Credit risk"
            a.l1_rationale = "Illustrative: relevant to the bank's lending value chain"
            a.s1, a.s2, a.s3, a.s4, a.s5, a.verdict = s
        else:
            a.l1_result = "Filter out"
            a.l1_rationale = "Illustrative: no material link to the bank's value chain"
        db.add(a)
        assessments[code] = a
    db.flush()
    src = list(versions.values())
    for code, a in assessments.items():
        for k, sname in enumerate(("s1", "s2", "s3", "s4", "s5")):
            if getattr(a, sname) > 0:
                v = src[(hash_int(code + sname)) % len(src)]
                db.add(Citation(tenant_id=tenant.id, engagement_id=eng.id, document_version_id=v.id,
                                page=str(3 + k), quote="Illustrative evidence", object_type="topic_assessment",
                                object_id=a.id, field=sname))
    peers = db.execute(select(Peer).where(Peer.library_version_id == lib.id).order_by(Peer.name)).scalars().all()
    for p in peers[:5]:
        db.add(EngagementPeer(tenant_id=tenant.id, engagement_id=eng.id, peer_id=p.id,
                              reason="Illustrative: comparable regional commercial bank"))

    groups = [  # code, name, side, rule, lead topics, scores (risk) , scores (opp)
        ("Climate transition risk in lending", "Both", "R1", ["E01", "E03"],
         dict(occurrence_short=3, occurrence_medium=4, occurrence_long=4, reach=4, business_lines=3, own_operations=2,
              momentum=4, financial=3, strategic=3, regulatory=4, operational=2, reputational=3),
         dict(occurrence_short=2, occurrence_medium=3, occurrence_long=4, reach=3, business_lines=3, own_operations=1,
              momentum=4, financial=3, strategic=4, regulatory=None, operational=None, reputational=3)),
        ("Physical climate risk", "Risk", "R2", ["E02"],
         dict(occurrence_short=2, occurrence_medium=3, occurrence_long=4, reach=3, business_lines=3, own_operations=2,
              momentum=3, financial=3, strategic=2, regulatory=2, operational=3, reputational=2), None),
        ("Green and inclusive finance", "Opportunity", "R4", ["E05", "S02", "E09", "E10"], None,
         dict(occurrence_short=4, occurrence_medium=4, occurrence_long=4, reach=3, business_lines=4, own_operations=1,
              momentum=4, financial=3, strategic=4, regulatory=None, operational=None, reputational=3)),
        ("E&S risk and compliance", "Risk", "R3", ["E11", "G08", "G06", "G07"],
         dict(occurrence_short=3, occurrence_medium=3, occurrence_long=3, reach=3, business_lines=3, own_operations=2,
              momentum=4, financial=2, strategic=2, regulatory=4, operational=2, reputational=3), None),
        ("Customer data and cyber", "Risk", "R1", ["S04"],
         dict(occurrence_short=4, occurrence_medium=4, occurrence_long=4, reach=4, business_lines=4, own_operations=4,
              momentum=3, financial=3, strategic=3, regulatory=4, operational=4, reputational=4), None),
        ("Financial inclusion", "Opportunity", "R2", ["S01"], None,
         dict(occurrence_short=3, occurrence_medium=3, occurrence_long=3, reach=3, business_lines=3, own_operations=1,
              momentum=3, financial=2, strategic=3, regulatory=None, operational=None, reputational=3)),
    ]
    for n, (name, side, rule, leads, risk, opp) in enumerate(groups, start=1):
        c = Candidate(tenant_id=tenant.id, engagement_id=eng.id, code=f"T{n:02d}", name=name, side=side, rule_code=rule)
        db.add(c)
        db.flush()
        for lc in leads:
            assessments[lc].candidate_id = c.id
            assessments[lc].is_lead = True
        for s, vals in (("risk", risk), ("opportunity", opp)):
            if vals is None:
                continue
            r = ScoringRow(tenant_id=tenant.id, engagement_id=eng.id, candidate_id=c.id,
                           code=f"{c.code}-{'R' if s == 'risk' else 'O'}", side=s, event_basis="forward",
                           source_topic_id=topics[leads[0]].id if s == "opportunity" else None,
                           event_description=f"Illustrative event for {name.lower()}",
                           rationale="Rated {row.rating} with a score of {row.score} in the {row.chosen_horizon} term.",
                           linked_request_codes=["R04"] if n == 2 else [], **vals)
            db.add(r)
    log.info("Created demo engagement %s", eng.code)


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    db = SessionLocal()
    audit.set_context(db, audit.AuditContext(user_email="system", reason="Initial seed", request_id="seed"))
    try:
        ensure_admin(db)
        db.flush()
        lib = ensure_library(db)
        if get_settings().seed_demo:
            db.flush()
            ensure_demo(db, lib)
        db.commit()
    finally:
        db.close()


if __name__ == "__main__":
    main()
