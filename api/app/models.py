"""Database models.

Platform rules (backlog 0.3) applied to every table through `Base` mixins:
- UUID primary key, created/updated by/at, row_version (optimistic locking)
- nothing is hard-deleted: archived_at / archived_by / archive_reason
- engagement-scoped records carry tenant_id and engagement_id

Audit metadata on each class:
- __audit__            write audit events for this model (default True)
- __reason_fields__    fields whose change needs a written reason (rule 7)
- __step__             workflow step whose approval makes the record read-only
                       (int, or dict field -> step for field-level mapping)
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, declared_attr, mapped_column, relationship

from .db import Base

JSONType = JSON().with_variant(JSONB(), "postgresql")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Common:
    """Columns every table has."""

    __audit__ = True
    __reason_fields__: set[str] = set()
    __step__: int | dict | None = None
    __code_attr__ = "code"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    created_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    row_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    archived_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    archive_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    @declared_attr.directive
    def __mapper_args__(cls):  # noqa: N805
        return {"version_id_col": cls.row_version}


class EngagementScoped(Common):
    @declared_attr
    def tenant_id(cls) -> Mapped[uuid.UUID]:  # noqa: N805
        return mapped_column(ForeignKey("tenants.id"), index=True)

    @declared_attr
    def engagement_id(cls) -> Mapped[uuid.UUID]:  # noqa: N805
        return mapped_column(ForeignKey("engagements.id"), index=True)


# --------------------------------------------------------------------------- identity


class Tenant(Common, Base):
    __tablename__ = "tenants"
    code: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    loan_mapping: Mapped[dict | None] = mapped_column(JSONType, nullable=True)


ROLES = [
    "admin",
    "library_admin",
    "lead_reviewer",
    "consultant",
    "bank_coordinator",
    "bank_risk_owner",
    "auditor",
]
BANK_ROLES = {"bank_coordinator", "bank_risk_owner"}


class User(Common, Base):
    __tablename__ = "users"
    __code_attr__ = "email"
    email: Mapped[str] = mapped_column(String(254), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(200))
    password_hash: Mapped[str] = mapped_column(String(200))
    totp_secret: Mapped[str | None] = mapped_column(String(64), nullable=True)
    totp_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    failed_logins: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    timezone: Mapped[str] = mapped_column(String(64), default="Asia/Yerevan")
    sessions_revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    roles: Mapped[list["RoleAssignment"]] = relationship(
        back_populates="user", lazy="selectin", primaryjoin="and_(User.id==RoleAssignment.user_id, RoleAssignment.archived_at.is_(None))"
    )


class RoleAssignment(Common, Base):
    """A role for a user; bank roles carry the bank (tenant) they belong to."""

    __tablename__ = "role_assignments"
    __reason_fields__ = {"role"}
    __code_attr__ = "role"
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    role: Mapped[str] = mapped_column(String(32))
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("tenants.id"), nullable=True)
    user: Mapped[User] = relationship(back_populates="roles", foreign_keys=[user_id])


# --------------------------------------------------------------------------- audit


class AppSecret(Base):
    """Secrets the app generates for itself (e.g. the JWT signing key when JWT_SECRET is unset)."""
    __tablename__ = "app_secrets"
    name: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(String(256))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AuditEvent(Base):
    """Append-only. UPDATE and DELETE are blocked by a database trigger (US-2.1)."""

    __tablename__ = "audit_events"
    __audit__ = False
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    seq: Mapped[int] = mapped_column(BigInteger, unique=True, index=True)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True, index=True)
    engagement_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True, index=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True, index=True)
    user_email: Mapped[str | None] = mapped_column(String(254), nullable=True)
    role: Mapped[str | None] = mapped_column(String(200), nullable=True)
    ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    request_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    action: Mapped[str] = mapped_column(String(32), index=True)
    object_type: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    object_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    object_code: Mapped[str | None] = mapped_column(String(254), nullable=True)
    field: Mapped[str | None] = mapped_column(String(64), nullable=True)
    old_value: Mapped[object | None] = mapped_column(JSONType, nullable=True)
    new_value: Mapped[object | None] = mapped_column(JSONType, nullable=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    prev_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    hash: Mapped[str] = mapped_column(String(64))


# --------------------------------------------------------------------------- library


class LibraryVersion(Common, Base):
    __tablename__ = "library_versions"
    code: Mapped[str] = mapped_column(String(32), unique=True)
    status: Mapped[str] = mapped_column(String(16), default="Draft")  # Draft / Published / Retired
    change_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    parameters: Mapped[dict] = mapped_column(JSONType)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    __reason_fields__ = {"parameters"}


class Topic(Common, Base):
    __tablename__ = "topics"
    __table_args__ = (UniqueConstraint("library_version_id", "code"),)
    library_version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("library_versions.id"), index=True)
    code: Mapped[str] = mapped_column(String(16))
    name: Mapped[str] = mapped_column(String(300))
    theme: Mapped[str] = mapped_column(String(64))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    preset_role: Mapped[str | None] = mapped_column(String(16), nullable=True)  # Enabler / Core
    s2_relevant: Mapped[bool] = mapped_column(Boolean, default=False)


class Requirement(Common, Base):
    __tablename__ = "requirements"
    library_version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("library_versions.id"), index=True)
    code: Mapped[str] = mapped_column(String(32))
    standard: Mapped[str] = mapped_column(String(64))
    paragraph: Mapped[str] = mapped_column(String(64))
    text: Mapped[str] = mapped_column(Text)
    lens: Mapped[str | None] = mapped_column(String(64), nullable=True)
    topic_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("topics.id"))


class RequestTemplate(Common, Base):
    """Standard information request list (R01-R43) loaded into each engagement."""

    __tablename__ = "request_templates"
    library_version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("library_versions.id"), index=True)
    code: Mapped[str] = mapped_column(String(16))
    title: Mapped[str] = mapped_column(String(300))
    purpose: Mapped[str | None] = mapped_column(Text, nullable=True)
    priority: Mapped[str] = mapped_column(String(16), default="Medium")


class Peer(Common, Base):
    __tablename__ = "peers"
    __code_attr__ = "name"
    library_version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("library_versions.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    country: Mapped[str | None] = mapped_column(String(64), nullable=True)
    report_year: Mapped[int] = mapped_column(Integer)
    report_title: Mapped[str | None] = mapped_column(String(300), nullable=True)
    method_note: Mapped[str | None] = mapped_column(Text, nullable=True)


class PeerScore(Common, Base):
    __tablename__ = "peer_scores"
    __table_args__ = (UniqueConstraint("peer_id", "topic_id"),)
    __reason_fields__ = {"score"}
    __code_attr__ = "score"
    peer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("peers.id"), index=True)
    topic_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("topics.id"), index=True)
    score: Mapped[int] = mapped_column(Integer)  # 0/1/2
    citation: Mapped[str | None] = mapped_column(Text, nullable=True)
    page: Mapped[str | None] = mapped_column(String(32), nullable=True)


# --------------------------------------------------------------------------- engagement

STEPS = [
    (0, "Setup and bank profile"),
    (1, "Documents and information requests"),
    (2, "Portfolio analytics"),
    (3, "Value chain"),
    (4, "Layer 1 screening"),
    (5, "Layer 2 bank evidence"),
    (6, "Layer 3 peers"),
    (7, "Grouping and scoring rows"),
    (8, "Scoring"),
    (9, "Engine run and quality checks"),
    (10, "Validation workshop"),
    (11, "Readiness checklist"),
    (12, "Gap register and roadmap"),
    (13, "Report outputs"),
]
ENGAGEMENT_STATUSES = ["Setup", "In progress", "In review", "Validated", "Locked"]


class Engagement(Common, Base):
    __tablename__ = "engagements"
    __reason_fields__ = {"horizons", "status"}
    __step__ = {"profile": 0, "horizons": 0}
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"), index=True)
    code: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    financial_year: Mapped[int] = mapped_column(Integer)
    library_version_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("library_versions.id"))
    status: Mapped[str] = mapped_column(String(16), default="Setup")
    profile: Mapped[dict] = mapped_column(JSONType, default=dict)
    horizons: Mapped[dict] = mapped_column(JSONType, default=dict)
    export_counter: Mapped[int] = mapped_column(Integer, default=0)
    workshop_mode: Mapped[bool] = mapped_column(Boolean, default=False)
    last_input_change_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    @property
    def engagement_id(self):
        return self.id


class EngagementMember(Common, Base):
    __tablename__ = "engagement_members"
    __code_attr__ = "user_id"
    tenant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("tenants.id"))
    engagement_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("engagements.id"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)


class EngagementStep(EngagementScoped, Base):
    __tablename__ = "engagement_steps"
    __reason_fields__ = set()  # reversals are checked in the router
    __code_attr__ = "name"
    step_no: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(16), default="Draft")  # Draft / In review / Approved
    approved_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


# --------------------------------------------------------------------------- documents


class Document(EngagementScoped, Base):
    __tablename__ = "documents"
    __reason_fields__ = set()
    __step__ = 1
    code: Mapped[str] = mapped_column(String(16))
    title: Mapped[str] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(24), default="Not requested")
    readability: Mapped[str | None] = mapped_column(String(16), nullable=True)
    priority: Mapped[str] = mapped_column(String(16), default="Medium")
    bank_owner: Mapped[str | None] = mapped_column(String(200), nullable=True)
    purpose: Mapped[str | None] = mapped_column(Text, nullable=True)
    request_code: Mapped[str | None] = mapped_column(String(16), nullable=True)
    requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    linked_topic_codes: Mapped[list] = mapped_column(JSONType, default=list)
    versions: Mapped[list["DocumentVersion"]] = relationship(
        lazy="selectin", order_by="DocumentVersion.version_no", back_populates="document"
    )


class DocumentVersion(EngagementScoped, Base):
    __tablename__ = "document_versions"
    __code_attr__ = "filename"
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id"), index=True)
    version_no: Mapped[int] = mapped_column(Integer)
    filename: Mapped[str] = mapped_column(String(300))
    content_type: Mapped[str | None] = mapped_column(String(200), nullable=True)
    size: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64))
    storage_key: Mapped[str] = mapped_column(String(500))
    # Virus scan (US-5.4): not_scanned / clean / infected / scan_failed. Only not_scanned and clean download.
    scan_status: Mapped[str] = mapped_column(String(16), default="not_scanned", server_default="not_scanned")
    scan_detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    scanned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    document: Mapped[Document] = relationship(back_populates="versions")


class Citation(EngagementScoped, Base):
    """An exact source. No free-text sources (US-5.6). Either:
    - a document version + page (+ quote), or
    - a loan-book dataset version + table + cell (US-6.9).
    """

    __tablename__ = "citations"
    __code_attr__ = "page"
    document_version_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("document_versions.id"), nullable=True)
    loan_dataset_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("loan_datasets.id"), nullable=True)
    dataset_table: Mapped[str | None] = mapped_column(String(64), nullable=True)
    dataset_cell: Mapped[str | None] = mapped_column(String(200), nullable=True)
    page: Mapped[str | None] = mapped_column(String(32), nullable=True)
    quote: Mapped[str | None] = mapped_column(Text, nullable=True)
    object_type: Mapped[str] = mapped_column(String(64), index=True)
    object_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    field: Mapped[str] = mapped_column(String(64))


class ValueChainNode(EngagementScoped, Base):
    """Standard value-chain node (US-7.1): U1-U8 upstream, C1-C10 core, D1-D11 downstream."""

    __tablename__ = "value_chain_nodes"
    __table_args__ = (UniqueConstraint("engagement_id", "code"),)
    __step__ = 3
    code: Mapped[str] = mapped_column(String(8))
    stage: Mapped[str] = mapped_column(String(16))  # Upstream / Core / Downstream
    name: Mapped[str] = mapped_column(String(200))
    facts: Mapped[str | None] = mapped_column(Text, nullable=True)
    applicable: Mapped[bool] = mapped_column(Boolean, default=True)
    sort: Mapped[int] = mapped_column(Integer, default=0)


# --------------------------------------------------------------------------- portfolio


class LoanDataset(EngagementScoped, Base):
    """Immutable dataset version of an uploaded loan book (US-6.1)."""

    __tablename__ = "loan_datasets"
    __code_attr__ = "version_no"
    __step__ = 2
    version_no: Mapped[int] = mapped_column(Integer)
    filename: Mapped[str] = mapped_column(String(300))
    sha256: Mapped[str] = mapped_column(String(64))
    row_count: Mapped[int] = mapped_column(Integer)
    total_outstanding: Mapped[int] = mapped_column(BigInteger)
    mapping: Mapped[dict] = mapped_column(JSONType)
    exceptions: Mapped[list] = mapped_column(JSONType)
    tables: Mapped[dict] = mapped_column(JSONType)
    storage_key: Mapped[str] = mapped_column(String(500))
    fs_total_loans: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    reconciliation_note: Mapped[str | None] = mapped_column(Text, nullable=True)


# --------------------------------------------------------------------------- assessment

L1_RESULTS = ["Pass", "Pass - conditional", "Filter out", "Enabler", "Core"]
VERDICTS = ["Keep", "Merge", "Drop", "Tentative"]
FINAL_ROLES = ["Lead", "Sub-topic", "Not material", "Enabler", "Core"]


class TopicAssessment(EngagementScoped, Base):
    """One row per universe topic per engagement: Layers 1-3 and grouping."""

    __tablename__ = "topic_assessments"
    __table_args__ = (UniqueConstraint("engagement_id", "topic_id"),)
    __reason_fields__ = {
        "l1_result", "s1", "s2", "s3", "s4", "s5", "critical_rule_applied", "verdict",
        "l3_override_role", "candidate_id", "is_lead",
    }
    __step__ = {
        "l1_result": 4, "l1_nodes": 4, "l1_risk_channel": 4, "l1_opportunity_channel": 4,
        "l1_horizon": 4, "l1_rationale": 4,
        "s1": 5, "s2": 5, "s3": 5, "s4": 5, "s5": 5, "critical_rule_applied": 5, "critical_signal": 5,
        "critical_reason": 5, "verdict": 5, "merge_target_code": 5,
        "l3_override_role": 6, "l3_override_reason_code": 6, "l3_override_text": 6,
        "candidate_id": 7, "is_lead": 7,
    }
    topic_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("topics.id"))
    code: Mapped[str] = mapped_column(String(16))
    # Layer 1
    l1_result: Mapped[str | None] = mapped_column(String(24), nullable=True)
    l1_nodes: Mapped[str | None] = mapped_column(Text, nullable=True)
    l1_risk_channel: Mapped[str | None] = mapped_column(Text, nullable=True)
    l1_opportunity_channel: Mapped[str | None] = mapped_column(Text, nullable=True)
    l1_horizon: Mapped[str | None] = mapped_column(String(16), nullable=True)
    l1_rationale: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Layer 2
    s1: Mapped[int] = mapped_column(Integer, default=0)
    s2: Mapped[int] = mapped_column(Integer, default=0)
    s3: Mapped[int] = mapped_column(Integer, default=0)
    s4: Mapped[int] = mapped_column(Integer, default=0)
    s5: Mapped[int] = mapped_column(Integer, default=0)
    critical_rule_applied: Mapped[bool] = mapped_column(Boolean, default=False)
    critical_signal: Mapped[str | None] = mapped_column(String(4), nullable=True)
    critical_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    verdict: Mapped[str | None] = mapped_column(String(16), nullable=True)
    merge_target_code: Mapped[str | None] = mapped_column(String(16), nullable=True)
    # Layer 3
    l3_override_role: Mapped[str | None] = mapped_column(String(16), nullable=True)
    l3_override_reason_code: Mapped[str | None] = mapped_column(String(8), nullable=True)
    l3_override_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Evidence gap (US-8.4): what is missing; linked request items carry the topic code
    evidence_gap_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Grouping
    candidate_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("candidates.id"), nullable=True)
    is_lead: Mapped[bool] = mapped_column(Boolean, default=False)


class EngagementPeer(EngagementScoped, Base):
    __tablename__ = "engagement_peers"
    __code_attr__ = "peer_id"
    __step__ = 6
    peer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("peers.id"))
    reason: Mapped[str] = mapped_column(Text)


class Candidate(EngagementScoped, Base):
    __tablename__ = "candidates"
    __reason_fields__ = {"side"}
    __step__ = 7
    code: Mapped[str] = mapped_column(String(16))
    name: Mapped[str] = mapped_column(String(300))
    side: Mapped[str] = mapped_column(String(16), default="Risk")  # Risk / Opportunity / Both
    rule_code: Mapped[str | None] = mapped_column(String(8), nullable=True)
    kept_apart_note: Mapped[str | None] = mapped_column(Text, nullable=True)


SCORE_FIELDS = [
    "historical", "occurrence_short", "occurrence_medium", "occurrence_long", "reach",
    "business_lines", "own_operations", "momentum", "financial", "strategic", "regulatory",
    "operational", "reputational",
]


class ScoringRow(EngagementScoped, Base):
    __tablename__ = "scoring_rows"
    __reason_fields__ = set(SCORE_FIELDS) | {"chosen_horizon", "event_basis", "provisional", "decision"}
    __step__ = {f: 8 for f in SCORE_FIELDS + ["event_basis", "chosen_horizon", "event_description", "rationale"]}
    candidate_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("candidates.id"), index=True)
    code: Mapped[str] = mapped_column(String(24))
    side: Mapped[str] = mapped_column(String(16))  # risk / opportunity
    source_topic_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("topics.id"), nullable=True)
    event_basis: Mapped[str] = mapped_column(String(24), default="forward")  # forward / historical_forward
    historical: Mapped[int | None] = mapped_column(Integer, nullable=True)
    occurrence_short: Mapped[int | None] = mapped_column(Integer, nullable=True)
    occurrence_medium: Mapped[int | None] = mapped_column(Integer, nullable=True)
    occurrence_long: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reach: Mapped[int | None] = mapped_column(Integer, nullable=True)
    business_lines: Mapped[int | None] = mapped_column(Integer, nullable=True)
    own_operations: Mapped[int | None] = mapped_column(Integer, nullable=True)
    momentum: Mapped[int | None] = mapped_column(Integer, nullable=True)
    financial: Mapped[int | None] = mapped_column(Integer, nullable=True)
    strategic: Mapped[int | None] = mapped_column(Integer, nullable=True)
    regulatory: Mapped[int | None] = mapped_column(Integer, nullable=True)
    operational: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reputational: Mapped[int | None] = mapped_column(Integer, nullable=True)
    chosen_horizon: Mapped[str | None] = mapped_column(String(8), nullable=True)
    event_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    rationale: Mapped[str | None] = mapped_column(Text, nullable=True)
    provisional: Mapped[bool] = mapped_column(Boolean, default=False)
    provisional_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    funding_sources: Mapped[list] = mapped_column(JSONType, default=list)
    linked_request_codes: Mapped[list] = mapped_column(JSONType, default=list)
    # Workshop decision for Medium rows (US-13.2)
    decision: Mapped[str | None] = mapped_column(String(40), nullable=True)
    decision_rationale: Mapped[str | None] = mapped_column(Text, nullable=True)
    decision_maker: Mapped[str | None] = mapped_column(String(200), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


DECISIONS = ["Report", "Do not report", "Describe under risk management"]
FUNDING_TAGS = ["Green", "MSME", "Other"]


class FundingSource(EngagementScoped, Base):
    """A funding line (e.g. an IFI green credit line), tagged and allocated to ONE opportunity row (US-6.5)."""

    __tablename__ = "funding_sources"
    __table_args__ = (UniqueConstraint("engagement_id", "code"),)
    __reason_fields__ = {"allocated_row_id", "tag"}
    __step__ = {"allocated_row_id": 8}
    code: Mapped[str] = mapped_column(String(16))
    name: Mapped[str] = mapped_column(String(200))
    tag: Mapped[str] = mapped_column(String(16), default="Other")
    amount: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    allocated_row_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("scoring_rows.id"), nullable=True)


# --------------------------------------------------------------------------- runs and exports


class Run(EngagementScoped, Base):
    """Frozen engine run: inputs, parameters, results, checks, hash (US-2.7)."""

    __tablename__ = "runs"
    __code_attr__ = "run_no"
    run_no: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16), default="queued")  # queued / done / failed
    engine_version: Mapped[str | None] = mapped_column(String(16), nullable=True)
    library_version_code: Mapped[str] = mapped_column(String(32))
    input_snapshot: Mapped[dict] = mapped_column(JSONType)
    input_hash: Mapped[str] = mapped_column(String(64))
    results: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
    result_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    checks: Mapped[list | None] = mapped_column(JSONType, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    released_by: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)


class Export(EngagementScoped, Base):
    __tablename__ = "exports"
    __code_attr__ = "filename"
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("runs.id"))
    version_no: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(32), default="client_workbook")
    filename: Mapped[str] = mapped_column(String(300))
    sha256: Mapped[str] = mapped_column(String(64))
    size: Mapped[int] = mapped_column(BigInteger)
    recipient: Mapped[str | None] = mapped_column(String(300), nullable=True)
    checks_result: Mapped[list] = mapped_column(JSONType, default=list)
    storage_key: Mapped[str] = mapped_column(String(500))


class AcceptedWarning(EngagementScoped, Base):
    """A lead reviewer accepted a warning with a reason (US-16.2)."""

    __tablename__ = "accepted_warnings"
    code: Mapped[str] = mapped_column(String(8))
    object_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reason: Mapped[str] = mapped_column(Text)


class BlobStore(Base):
    """Fallback file store in Postgres when no S3 bucket is configured.

    Railway container disks are ephemeral, so storing in the database is safer
    than local disk. Use an S3/R2 bucket in production (US-0.3).
    """

    __tablename__ = "blob_store"
    __audit__ = False
    key: Mapped[str] = mapped_column(String(500), primary_key=True)
    data: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

