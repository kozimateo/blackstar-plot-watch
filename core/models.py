"""Core tables (ANOMALY_ENGINE_SPEC.md section 2) plus operational tables (review, alerts, health, merges).
Geometry is stored as WKT + lat/lon everywhere; on Postgres with PostGIS a migration adds indexed geometry columns."""
from datetime import datetime, timezone

from sqlalchemy import (Boolean, Date, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint)
from sqlalchemy.orm import Mapped, mapped_column

from core.db import Base, JSONType


def now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _fk(table, nullable=True):
    return mapped_column(Integer, ForeignKey(f"{table}.id", ondelete="SET NULL"), nullable=nullable, index=True)


class SourceDocument(Base):
    __tablename__ = "source_document"
    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str | None] = mapped_column(String(80), index=True)
    url: Mapped[str] = mapped_column(Text)
    fetched_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    sha256: Mapped[str | None] = mapped_column(String(64), index=True)
    size: Mapped[int | None] = mapped_column(Integer)
    content_type: Mapped[str | None] = mapped_column(String(120))
    archive_path: Mapped[str | None] = mapped_column(Text)
    meta: Mapped[dict | None] = mapped_column(JSONType)


class Entity(Base):
    __tablename__ = "entity"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(20), index=True)  # person | company | public_body
    canonical_name: Mapped[str] = mapped_column(Text)
    name_norm: Mapped[str | None] = mapped_column(Text, index=True)   # accent-stripped, original script
    name_latin: Mapped[str | None] = mapped_column(Text, index=True)  # transliterated, legal suffixes removed
    country: Mapped[str | None] = mapped_column(String(2), index=True)
    cluster_id: Mapped[int | None] = mapped_column(Integer, index=True)
    attrs: Mapped[dict | None] = mapped_column(JSONType)  # address, postcode, city, lat, lon, phone, email_domain,
    #   website, incorporation_date, dissolution_date, status, activity_codes, employees, revenue, dob (official only)
    source_doc_id: Mapped[int | None] = _fk("source_document")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Identifier(Base):
    __tablename__ = "identifier"
    __table_args__ = (UniqueConstraint("entity_id", "scheme", "value"), Index("ix_identifier_scheme_value", "scheme", "value"))
    id: Mapped[int] = mapped_column(primary_key=True)
    entity_id: Mapped[int] = mapped_column(Integer, ForeignKey("entity.id", ondelete="CASCADE"), index=True)
    scheme: Mapped[str] = mapped_column(String(40))  # vat, lei, registry, wikidata, opensanctions, companies_house, gemi
    value: Mapped[str] = mapped_column(String(120))
    source_doc_id: Mapped[int | None] = _fk("source_document")


class Tender(Base):
    __tablename__ = "tender"
    id: Mapped[int] = mapped_column(primary_key=True)
    source_key: Mapped[str | None] = mapped_column(String(200), unique=True)
    buyer_id: Mapped[int | None] = _fk("entity")
    title: Mapped[str | None] = mapped_column(Text)
    cpv: Mapped[str | None] = mapped_column(String(12), index=True)
    procedure: Mapped[str | None] = mapped_column(String(20))  # open, restricted, negotiated, direct
    urgency: Mapped[bool | None] = mapped_column(Boolean)
    est_value: Mapped[float | None] = mapped_column(Float)
    currency: Mapped[str | None] = mapped_column(String(3))
    value_eur: Mapped[float | None] = mapped_column(Float)
    publish_date: Mapped[datetime | None] = mapped_column(Date)
    deadline_date: Mapped[datetime | None] = mapped_column(Date)
    n_bidders: Mapped[int | None] = mapped_column(Integer)
    country: Mapped[str | None] = mapped_column(String(2), index=True)
    source_doc_id: Mapped[int | None] = _fk("source_document")
    extra: Mapped[dict | None] = mapped_column(JSONType)


class Bid(Base):
    __tablename__ = "bid"
    id: Mapped[int] = mapped_column(primary_key=True)
    tender_id: Mapped[int] = mapped_column(Integer, ForeignKey("tender.id", ondelete="CASCADE"), index=True)
    bidder_id: Mapped[int | None] = _fk("entity")
    amount: Mapped[float | None] = mapped_column(Float)
    rank: Mapped[int | None] = mapped_column(Integer)
    won: Mapped[bool] = mapped_column(Boolean, default=False)


class Contract(Base):
    """Award and contract in one row (spec: `award` / `contract`)."""
    __tablename__ = "contract"
    id: Mapped[int] = mapped_column(primary_key=True)
    source_key: Mapped[str | None] = mapped_column(String(200), unique=True)
    tender_id: Mapped[int | None] = _fk("tender")
    buyer_id: Mapped[int | None] = _fk("entity")
    supplier_id: Mapped[int | None] = _fk("entity")
    title: Mapped[str | None] = mapped_column(Text)
    cpv: Mapped[str | None] = mapped_column(String(12), index=True)
    value_initial: Mapped[float | None] = mapped_column(Float)
    value_final: Mapped[float | None] = mapped_column(Float)
    currency: Mapped[str | None] = mapped_column(String(3))
    value_eur: Mapped[float | None] = mapped_column(Float)
    award_date: Mapped[datetime | None] = mapped_column(Date)
    sign_date: Mapped[datetime | None] = mapped_column(Date)
    decision_date: Mapped[datetime | None] = mapped_column(Date)
    start_date: Mapped[datetime | None] = mapped_column(Date)
    end_date: Mapped[datetime | None] = mapped_column(Date)
    country: Mapped[str | None] = mapped_column(String(2), index=True)
    source_doc_id: Mapped[int | None] = _fk("source_document")
    extra: Mapped[dict | None] = mapped_column(JSONType)


class Amendment(Base):
    __tablename__ = "amendment"
    id: Mapped[int] = mapped_column(primary_key=True)
    contract_id: Mapped[int] = mapped_column(Integer, ForeignKey("contract.id", ondelete="CASCADE"), index=True)
    date: Mapped[datetime | None] = mapped_column(Date)
    value_delta: Mapped[float | None] = mapped_column(Float)
    reason_text: Mapped[str | None] = mapped_column(Text)
    source_doc_id: Mapped[int | None] = _fk("source_document")


class ProjectSite(Base):
    __tablename__ = "project_site"
    id: Mapped[int] = mapped_column(primary_key=True)
    source_key: Mapped[str | None] = mapped_column(String(200), unique=True)
    programme: Mapped[str | None] = mapped_column(String(120), index=True)
    name: Mapped[str | None] = mapped_column(Text)
    lat: Mapped[float | None] = mapped_column(Float)
    lon: Mapped[float | None] = mapped_column(Float)
    geom_wkt: Mapped[str | None] = mapped_column(Text)
    funded_amount: Mapped[float | None] = mapped_column(Float)
    claimed_status: Mapped[str | None] = mapped_column(String(40))
    claimed_completion_date: Mapped[datetime | None] = mapped_column(Date)
    region: Mapped[str | None] = mapped_column(String(120))
    country: Mapped[str | None] = mapped_column(String(2), index=True)
    beneficiary_id: Mapped[int | None] = _fk("entity")
    source_doc_id: Mapped[int | None] = _fk("source_document")
    # Phase 5 (Ghost Projects)
    start_date: Mapped[datetime | None] = mapped_column(Date)
    end_date: Mapped[datetime | None] = mapped_column(Date)
    first_payment_date: Mapped[datetime | None] = mapped_column(Date)
    category: Mapped[str | None] = mapped_column(String(20), index=True)   # intervention category code
    category_label: Mapped[str | None] = mapped_column(Text)
    fund: Mapped[str | None] = mapped_column(String(20))
    nuts2: Mapped[str | None] = mapped_column(String(8))
    nuts3: Mapped[str | None] = mapped_column(String(8))
    shared_point: Mapped[int | None] = mapped_column(Integer)  # projects at exactly this point (high = area centroid, not a site)
    url: Mapped[str | None] = mapped_column(Text)
    sat: Mapped[dict | None] = mapped_column(JSONType)  # latest satellite check results (G01/G02/M5)


class Payment(Base):
    __tablename__ = "payment"
    id: Mapped[int] = mapped_column(primary_key=True)
    contract_id: Mapped[int | None] = _fk("contract")
    project_id: Mapped[int | None] = _fk("project_site")
    payer_id: Mapped[int | None] = _fk("entity")
    payee_id: Mapped[int | None] = _fk("entity")
    amount: Mapped[float | None] = mapped_column(Float)
    currency: Mapped[str | None] = mapped_column(String(3))
    value_eur: Mapped[float | None] = mapped_column(Float)
    date: Mapped[datetime | None] = mapped_column(Date)
    decision_ref: Mapped[str | None] = mapped_column(String(120))
    decision_date: Mapped[datetime | None] = mapped_column(Date)
    source_doc_id: Mapped[int | None] = _fk("source_document")


class Parcel(Base):
    __tablename__ = "parcel"
    id: Mapped[int] = mapped_column(primary_key=True)
    source_key: Mapped[str | None] = mapped_column(String(200), unique=True)
    geom_wkt: Mapped[str | None] = mapped_column(Text)
    lat: Mapped[float | None] = mapped_column(Float)
    lon: Mapped[float | None] = mapped_column(Float)
    area_ha: Mapped[float | None] = mapped_column(Float)
    region: Mapped[str | None] = mapped_column(String(120))
    country: Mapped[str | None] = mapped_column(String(2))
    year: Mapped[int | None] = mapped_column(Integer, index=True)
    claimed_use: Mapped[str | None] = mapped_column(String(160))   # declared crop / land use, as published
    use_class: Mapped[str | None] = mapped_column(String(30))      # our class: permanent_grassland, arable, orchard, ...
    source: Mapped[str | None] = mapped_column(String(40))
    sat: Mapped[dict | None] = mapped_column(JSONType)             # NDVI profile + WorldCover (S01)


class SubsidyClaim(Base):
    __tablename__ = "subsidy_claim"
    id: Mapped[int] = mapped_column(primary_key=True)
    beneficiary_id: Mapped[int | None] = _fk("entity")
    scheme: Mapped[str | None] = mapped_column(String(120))
    year: Mapped[int | None] = mapped_column(Integer, index=True)
    amount: Mapped[float | None] = mapped_column(Float)
    parcel_ids: Mapped[list | None] = mapped_column(JSONType)
    claimed_land_use: Mapped[str | None] = mapped_column(String(80))
    animals: Mapped[float | None] = mapped_column(Float)
    region: Mapped[str | None] = mapped_column(String(120))
    country: Mapped[str | None] = mapped_column(String(2))
    source_doc_id: Mapped[int | None] = _fk("source_document")


class Position(Base):
    __tablename__ = "position"
    id: Mapped[int] = mapped_column(primary_key=True)
    person_id: Mapped[int] = mapped_column(Integer, ForeignKey("entity.id", ondelete="CASCADE"), index=True)
    body_id: Mapped[int | None] = _fk("entity")
    role: Mapped[str | None] = mapped_column(String(120))
    start: Mapped[datetime | None] = mapped_column(Date)
    end: Mapped[datetime | None] = mapped_column(Date)
    source_doc_id: Mapped[int | None] = _fk("source_document")
    source_key: Mapped[str | None] = mapped_column(String(200), unique=True)   # e.g. wikidata statement id
    party: Mapped[str | None] = mapped_column(String(200))


class Declaration(Base):
    __tablename__ = "declaration"
    id: Mapped[int] = mapped_column(primary_key=True)
    person_id: Mapped[int] = mapped_column(Integer, ForeignKey("entity.id", ondelete="CASCADE"), index=True)
    year: Mapped[int | None] = mapped_column(Integer)
    assets: Mapped[float | None] = mapped_column(Float)
    income: Mapped[float | None] = mapped_column(Float)
    interests: Mapped[dict | None] = mapped_column(JSONType)
    filed_date: Mapped[datetime | None] = mapped_column(Date)
    due_date: Mapped[datetime | None] = mapped_column(Date)
    source_doc_id: Mapped[int | None] = _fk("source_document")


class Bill(Base):
    __tablename__ = "bill"
    id: Mapped[int] = mapped_column(primary_key=True)
    source_key: Mapped[str | None] = mapped_column(String(200), unique=True)
    title: Mapped[str | None] = mapped_column(Text)
    sector: Mapped[str | None] = mapped_column(String(80))
    date: Mapped[datetime | None] = mapped_column(Date)
    body: Mapped[str | None] = mapped_column(String(60))          # EP, GR-parliament, UK-commons, US-house, ...
    url: Mapped[str | None] = mapped_column(Text)
    source_doc_id: Mapped[int | None] = _fk("source_document")


class Vote(Base):
    __tablename__ = "vote"
    id: Mapped[int] = mapped_column(primary_key=True)
    person_id: Mapped[int] = mapped_column(Integer, ForeignKey("entity.id", ondelete="CASCADE"), index=True)
    bill_id: Mapped[int] = mapped_column(Integer, ForeignKey("bill.id", ondelete="CASCADE"), index=True)
    date: Mapped[datetime | None] = mapped_column(Date)
    value: Mapped[str | None] = mapped_column(String(20))
    __table_args__ = (UniqueConstraint("person_id", "bill_id", name="uq_vote_person_bill"),)


class LobbyMeeting(Base):
    __tablename__ = "lobby_meeting"
    id: Mapped[int] = mapped_column(primary_key=True)
    person_id: Mapped[int | None] = _fk("entity")
    org_id: Mapped[int | None] = _fk("entity")
    date: Mapped[datetime | None] = mapped_column(Date)
    topic: Mapped[str | None] = mapped_column(Text)
    source_doc_id: Mapped[int | None] = _fk("source_document")


class Relation(Base):
    __tablename__ = "relation"
    id: Mapped[int] = mapped_column(primary_key=True)
    src_id: Mapped[int] = mapped_column(Integer, ForeignKey("entity.id", ondelete="CASCADE"), index=True)
    dst_id: Mapped[int] = mapped_column(Integer, ForeignKey("entity.id", ondelete="CASCADE"), index=True)
    type: Mapped[str] = mapped_column(String(40), index=True)
    # officer_of, owner_of, declared_relative_of, member_of, lobbyist_for, donor_to, registered_at, associate_of
    start: Mapped[datetime | None] = mapped_column(Date)
    end: Mapped[datetime | None] = mapped_column(Date)
    source_doc_id: Mapped[int | None] = _fk("source_document")
    confidence: Mapped[float] = mapped_column(Float, default=1.0)
    attrs: Mapped[dict | None] = mapped_column(JSONType)


class Flag(Base):
    __tablename__ = "flag"
    __table_args__ = (UniqueConstraint("detector_id", "fingerprint"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    detector_id: Mapped[str] = mapped_column(String(10), index=True)
    detector_version: Mapped[str] = mapped_column(String(20))
    family: Mapped[str] = mapped_column(String(4), index=True)
    fingerprint: Mapped[str] = mapped_column(String(64))  # stable hash of what was flagged (re-runs update, never duplicate)
    entity_ids: Mapped[list] = mapped_column(JSONType)
    refs: Mapped[dict | None] = mapped_column(JSONType)  # {"tender": [..], "contract": [..], "site": [..]}
    strength: Mapped[float] = mapped_column(Float)
    metrics: Mapped[dict | None] = mapped_column(JSONType)
    baseline: Mapped[dict | None] = mapped_column(JSONType)
    evidence_doc_ids: Mapped[list | None] = mapped_column(JSONType)
    innocent_reasons: Mapped[list | None] = mapped_column(JSONType)
    summary: Mapped[str | None] = mapped_column(Text)
    value_eur: Mapped[float | None] = mapped_column(Float)
    event_date: Mapped[datetime | None] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Case(Base):
    __tablename__ = "case"
    id: Mapped[int] = mapped_column(primary_key=True)
    entity_ids: Mapped[list] = mapped_column(JSONType)   # cluster ids
    flag_ids: Mapped[list] = mapped_column(JSONType)
    score: Mapped[float] = mapped_column(Float, default=0)
    tier: Mapped[str] = mapped_column(String(10), default="low")
    families: Mapped[list | None] = mapped_column(JSONType)
    status: Mapped[str] = mapped_column(String(20), default="new", index=True)
    # new, reviewing, confirmed, dismissed, need_data, published
    names_person: Mapped[bool] = mapped_column(Boolean, default=False)
    value_eur: Mapped[float | None] = mapped_column(Float)
    priority: Mapped[float] = mapped_column(Float, default=0)
    summary: Mapped[str | None] = mapped_column(Text)
    first_seen: Mapped[datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    reviewer_notes: Mapped[str | None] = mapped_column(Text)


class ReviewAction(Base):
    __tablename__ = "review_action"
    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = mapped_column(Integer, ForeignKey("case.id", ondelete="CASCADE"), index=True)
    reviewer: Mapped[str] = mapped_column(String(80))
    action: Mapped[str] = mapped_column(String(20))  # confirm, dismiss, need_data, publish, reopen
    reason_code: Mapped[str | None] = mapped_column(String(20))  # data_error, legitimate, duplicate, other
    note: Mapped[str | None] = mapped_column(Text)
    at: Mapped[datetime] = mapped_column(DateTime, default=now)


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)
    actor: Mapped[str] = mapped_column(String(80))
    action: Mapped[str] = mapped_column(String(40))
    object_type: Mapped[str] = mapped_column(String(40))
    object_id: Mapped[int | None] = mapped_column(Integer)
    detail: Mapped[dict | None] = mapped_column(JSONType)


class MergeLog(Base):
    __tablename__ = "merge_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime, default=now)
    kept_cluster: Mapped[int] = mapped_column(Integer)
    merged_cluster: Mapped[int] = mapped_column(Integer)
    moved_entity_ids: Mapped[list] = mapped_column(JSONType)
    probability: Mapped[float] = mapped_column(Float)
    features: Mapped[dict | None] = mapped_column(JSONType)
    decided_by: Mapped[str] = mapped_column(String(80))  # "auto" or reviewer name
    undone_at: Mapped[datetime | None] = mapped_column(DateTime)


class MatchCandidate(Base):
    __tablename__ = "match_candidate"
    __table_args__ = (UniqueConstraint("a_id", "b_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    a_id: Mapped[int] = mapped_column(Integer, ForeignKey("entity.id", ondelete="CASCADE"))
    b_id: Mapped[int] = mapped_column(Integer, ForeignKey("entity.id", ondelete="CASCADE"))
    probability: Mapped[float] = mapped_column(Float)
    features: Mapped[dict | None] = mapped_column(JSONType)
    status: Mapped[str] = mapped_column(String(12), default="pending")  # pending, accepted, rejected
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Watchlist(Base):
    __tablename__ = "watchlist"
    id: Mapped[int] = mapped_column(primary_key=True)
    owner: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(20))  # entity, buyer, politician, region, cpv, programme, site, any
    value: Mapped[str] = mapped_column(String(200))
    min_tier: Mapped[str] = mapped_column(String(10), default="high")
    triggers: Mapped[list | None] = mapped_column(JSONType)  # case_tier, new_contract, politician_firm_win, site_change, new_declaration
    channels: Mapped[dict] = mapped_column(JSONType)  # {"telegram": chat_id, "email": addr, "webhook": url}
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class AlertLog(Base):
    __tablename__ = "alert_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    dedupe_key: Mapped[str] = mapped_column(String(200), unique=True)
    watchlist_id: Mapped[int | None] = _fk("watchlist")
    at: Mapped[datetime] = mapped_column(DateTime, default=now)
    channel: Mapped[str] = mapped_column(String(20))
    ok: Mapped[bool] = mapped_column(Boolean)
    detail: Mapped[str | None] = mapped_column(Text)


class SourceHealth(Base):
    __tablename__ = "source_health"
    source: Mapped[str] = mapped_column(String(80), primary_key=True)
    expected_interval_s: Mapped[int] = mapped_column(Integer, default=86400)
    expected_volume: Mapped[float | None] = mapped_column(Float)
    last_ok_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_fail_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_error: Mapped[str | None] = mapped_column(Text)
    last_volume: Mapped[int | None] = mapped_column(Integer)
    schema_hash: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(12), default="unknown")  # ok, failing, silent, low_volume, changed


class SourceRun(Base):
    __tablename__ = "source_run"
    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(80), index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)
    ok: Mapped[bool | None] = mapped_column(Boolean)
    n_records: Mapped[int | None] = mapped_column(Integer)
    error: Mapped[str | None] = mapped_column(Text)


class Reviewer(Base):
    """Review UI accounts. Only a SHA-256 of the token is stored; the token is shown once by `cli reviewer-add`."""
    __tablename__ = "reviewer"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    role: Mapped[str] = mapped_column(String(20), default="reviewer")  # reviewer, admin, journalist
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


# ---------------- Shield tools ----------------
class LinkShare(Base):
    """A Link Check result the user chose to share (/r/<id>). Deleted after 7 days. Nothing is stored unless shared."""
    __tablename__ = "link_share"
    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)
    result: Mapped[dict] = mapped_column(JSONType)


class ScamStat(Base):
    """Anonymous Scam Radar totals for the 'current scam waves' map. Never the user's text, links or numbers."""
    __tablename__ = "scam_stat"
    id: Mapped[int] = mapped_column(primary_key=True)
    day: Mapped[datetime] = mapped_column(Date, index=True)
    country: Mapped[str] = mapped_column(String(2), default="??")
    scam_type: Mapped[str] = mapped_column(String(24))
    brand: Mapped[str] = mapped_column(String(60), default="")
    count: Mapped[int] = mapped_column(Integer, default=0)
    __table_args__ = (UniqueConstraint("day", "country", "scam_type", "brand", name="uq_scam_stat"),)


# ---------------- Company engine (E2) ----------------
class SanctionEntry(Base):
    """OpenSanctions target (sanctions, PEPs, crime lists). Loaded from the API cache or the bulk file (licence-gated)."""
    __tablename__ = "sanction_entry"
    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    schema: Mapped[str] = mapped_column(String(30))
    name: Mapped[str] = mapped_column(Text)
    name_latin: Mapped[str | None] = mapped_column(Text, index=True)
    aliases: Mapped[list | None] = mapped_column(JSONType)
    alias_latin: Mapped[list | None] = mapped_column(JSONType)
    countries: Mapped[list | None] = mapped_column(JSONType)
    birth_date: Mapped[str | None] = mapped_column(String(20))
    identifiers: Mapped[list | None] = mapped_column(JSONType)
    datasets: Mapped[list | None] = mapped_column(JSONType)
    topics: Mapped[list | None] = mapped_column(JSONType)   # sanction, role.pep, crime, debarment, ...
    last_seen: Mapped[str | None] = mapped_column(String(20))


class SanctionMatch(Base):
    __tablename__ = "sanction_match"
    __table_args__ = (UniqueConstraint("entity_id", "entry_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    entity_id: Mapped[int] = mapped_column(Integer, ForeignKey("entity.id", ondelete="CASCADE"), index=True)
    entry_id: Mapped[str] = mapped_column(String(120))
    score: Mapped[float] = mapped_column(Float)
    basis: Mapped[list | None] = mapped_column(JSONType)     # e.g. ["name", "country"] or ["identifier"]
    topics: Mapped[list | None] = mapped_column(JSONType)
    status: Mapped[str] = mapped_column(String(12), default="auto")  # auto, confirmed, rejected
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class LeakNode(Base):
    """ICIJ Offshore Leaks node (ODbL; cite ICIJ). Kept apart from `entity`: a name in the leaks is a lead, not identity."""
    __tablename__ = "leak_node"
    id: Mapped[int] = mapped_column(primary_key=True)    # ICIJ node_id
    kind: Mapped[str] = mapped_column(String(14))          # entity, officer, intermediary, address, other
    name: Mapped[str | None] = mapped_column(Text)
    name_latin: Mapped[str | None] = mapped_column(Text, index=True)
    countries: Mapped[str | None] = mapped_column(String(200))
    jurisdiction: Mapped[str | None] = mapped_column(String(80))
    incorporation_date: Mapped[str | None] = mapped_column(String(20))
    source: Mapped[str | None] = mapped_column(String(80))  # Panama Papers, Paradise Papers, Pandora Papers, ...


class LeakEdge(Base):
    __tablename__ = "leak_edge"
    id: Mapped[int] = mapped_column(primary_key=True)
    start_id: Mapped[int] = mapped_column(Integer, index=True)
    end_id: Mapped[int] = mapped_column(Integer, index=True)
    rel_type: Mapped[str | None] = mapped_column(String(60))


# ---------------- Integrity core (Phase 3) ----------------
class PublicDecision(Base):
    """A published public decision (Diavgeia ADA, TED notice). Kept for linking (payment -> approval -> award) and
    for M4 Silent Edits."""
    __tablename__ = "public_decision"
    id: Mapped[str] = mapped_column(String(80), primary_key=True)     # "diavgeia:<ADA>" / "ted:<publication-number>"
    source: Mapped[str] = mapped_column(String(20), index=True)
    dtype: Mapped[str | None] = mapped_column(String(20), index=True)  # Δ.1, Δ.2.1, Β.2.2, cn-standard, ...
    org_id: Mapped[int | None] = _fk("entity")
    issue_date: Mapped[datetime | None] = mapped_column(Date, index=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime)
    subject: Mapped[str | None] = mapped_column(Text)
    amount: Mapped[float | None] = mapped_column(Float)
    related: Mapped[list | None] = mapped_column(JSONType)
    version_id: Mapped[str | None] = mapped_column(String(80))
    fields_hash: Mapped[str | None] = mapped_column(String(64))
    fields: Mapped[dict | None] = mapped_column(JSONType)               # the comparable fields M4 watches
    source_doc_id: Mapped[int | None] = _fk("source_document")
    status: Mapped[str] = mapped_column(String(12), default="live")     # live, changed, removed
    first_seen: Mapped[datetime] = mapped_column(DateTime, default=now)
    last_checked: Mapped[datetime | None] = mapped_column(DateTime, index=True)


class DecisionChange(Base):
    """M4: a difference between our archived copy and the live record."""
    __tablename__ = "decision_change"
    id: Mapped[int] = mapped_column(primary_key=True)
    decision_id: Mapped[str] = mapped_column(String(80), ForeignKey("public_decision.id", ondelete="CASCADE"), index=True)
    detected_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    kind: Mapped[str] = mapped_column(String(20))                       # fields_changed, removed, new_version
    before: Mapped[dict | None] = mapped_column(JSONType)
    after: Mapped[dict | None] = mapped_column(JSONType)
    before_doc_id: Mapped[int | None] = _fk("source_document")
    after_doc_id: Mapped[int | None] = _fk("source_document")
    amended_by: Mapped[str | None] = mapped_column(String(80))          # an amending decision that explains it, if any


class DocMeta(Base):
    """O2 Doc X-ray: metadata pulled from an archived PDF/Office file."""
    __tablename__ = "doc_meta"
    doc_id: Mapped[int] = mapped_column(Integer, ForeignKey("source_document.id", ondelete="CASCADE"), primary_key=True)
    author: Mapped[str | None] = mapped_column(Text)
    creator_tool: Mapped[str | None] = mapped_column(Text)
    producer: Mapped[str | None] = mapped_column(Text)
    company: Mapped[str | None] = mapped_column(Text)
    created: Mapped[datetime | None] = mapped_column(DateTime)
    modified: Mapped[datetime | None] = mapped_column(DateTime)
    pages: Mapped[int | None] = mapped_column(Integer)
    has_tracked_changes: Mapped[bool | None] = mapped_column(Boolean)
    has_hidden_text: Mapped[bool | None] = mapped_column(Boolean)
    raw: Mapped[dict | None] = mapped_column(JSONType)



# ---------------- Power Map (Phase 4) ----------------
class Trade(Base):
    """M10: an officially disclosed securities or crypto trade (e.g. US STOCK Act periodic transaction report)."""
    __tablename__ = "trade"
    id: Mapped[int] = mapped_column(primary_key=True)
    source_key: Mapped[str | None] = mapped_column(String(200), unique=True)
    person_id: Mapped[int] = mapped_column(Integer, ForeignKey("entity.id", ondelete="CASCADE"), index=True)
    owner: Mapped[str | None] = mapped_column(String(20))      # self, spouse, joint, dependent (as filed)
    date: Mapped[datetime | None] = mapped_column(Date, index=True)
    filed_date: Mapped[datetime | None] = mapped_column(Date)
    ticker: Mapped[str | None] = mapped_column(String(20), index=True)
    asset: Mapped[str | None] = mapped_column(Text)
    kind: Mapped[str | None] = mapped_column(String(20))       # purchase, sale, sale_partial, exchange
    amount_min: Mapped[float | None] = mapped_column(Float)
    amount_max: Mapped[float | None] = mapped_column(Float)
    sector: Mapped[str | None] = mapped_column(String(80))
    source_doc_id: Mapped[int | None] = _fk("source_document")


class Donation(Base):
    """Political donation (FEC, national registers). Donor may be a company or its officers."""
    __tablename__ = "donation"
    id: Mapped[int] = mapped_column(primary_key=True)
    source_key: Mapped[str | None] = mapped_column(String(200), unique=True)
    donor_id: Mapped[int | None] = _fk("entity")
    recipient_id: Mapped[int | None] = _fk("entity")
    employer_id: Mapped[int | None] = _fk("entity")             # donor's declared employer (company link for P09)
    date: Mapped[datetime | None] = mapped_column(Date, index=True)
    amount: Mapped[float | None] = mapped_column(Float)
    currency: Mapped[str | None] = mapped_column(String(3))
    source_doc_id: Mapped[int | None] = _fk("source_document")


class PublicEvent(Base):
    """Hearings, votes and announcements with a sector, for P03 (trades before events) and P06."""
    __tablename__ = "public_event"
    id: Mapped[int] = mapped_column(primary_key=True)
    source_key: Mapped[str | None] = mapped_column(String(200), unique=True)
    kind: Mapped[str | None] = mapped_column(String(30))         # hearing, vote, announcement, regulation, licence
    date: Mapped[datetime | None] = mapped_column(Date, index=True)
    sector: Mapped[str | None] = mapped_column(String(80))
    title: Mapped[str | None] = mapped_column(Text)
    body_id: Mapped[int | None] = _fk("entity")
    person_ids: Mapped[list | None] = mapped_column(JSONType)     # members involved (committee members, voters)
    org_ids: Mapped[list | None] = mapped_column(JSONType)        # companies favoured/affected
    source_doc_id: Mapped[int | None] = _fk("source_document")


class CorrectionRequest(Base):
    """Correction form and right of reply for Power Map pages. Contact is optional and only used to answer."""
    __tablename__ = "correction_request"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(20))  # correction | reply
    subject_cluster: Mapped[int | None] = mapped_column(Integer, index=True)
    section: Mapped[str | None] = mapped_column(String(40))
    message: Mapped[str] = mapped_column(Text)
    contact: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20), default="new", index=True)  # new, accepted, rejected, published
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    handled_by: Mapped[str | None] = mapped_column(String(80))
    handled_at: Mapped[datetime | None] = mapped_column(DateTime)
    public_reply: Mapped[str | None] = mapped_column(Text)


class TextDoc(Base):
    """M1 Lobby Fingerprint texts: lobby submissions (organisations only), amendments and bill texts."""
    __tablename__ = "text_doc"
    id: Mapped[int] = mapped_column(primary_key=True)
    source_key: Mapped[str] = mapped_column(String(160), unique=True)
    kind: Mapped[str] = mapped_column(String(20), index=True)  # lobby | amendment | bill
    ref: Mapped[str | None] = mapped_column(String(120), index=True)  # procedure / initiative reference, e.g. 2021/0106(COD)
    title: Mapped[str | None] = mapped_column(Text)
    date: Mapped[datetime | None] = mapped_column(Date, index=True)
    org_id: Mapped[int | None] = _fk("entity")       # who submitted it (lobby)
    author_ids: Mapped[list | None] = mapped_column(JSONType)  # who tabled it (amendment), entity ids
    lang: Mapped[str | None] = mapped_column(String(8))
    text: Mapped[str] = mapped_column(Text)
    url: Mapped[str | None] = mapped_column(Text)
    source_doc_id: Mapped[int | None] = _fk("source_document")


class SocialAccount(Base):
    """M9: official public accounts of people in Power Map. status: candidate (from Wikidata) -> confirmed by a human."""
    __tablename__ = "social_account"
    __table_args__ = (UniqueConstraint("platform", "handle"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    person_id: Mapped[int | None] = _fk("entity")
    platform: Mapped[str] = mapped_column(String(20))  # youtube, bluesky, telegram, x, facebook, instagram, tiktok, mastodon
    handle: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20), default="candidate", index=True)
    confirmed_by: Mapped[str | None] = mapped_column(String(80))
    source: Mapped[str | None] = mapped_column(String(80))
    last_fetch: Mapped[datetime | None] = mapped_column(DateTime)
    followers: Mapped[list | None] = mapped_column(JSONType)  # [[iso date, count], ...] for SM12


class SocialPost(Base):
    __tablename__ = "social_post"
    __table_args__ = (UniqueConstraint("account_id", "post_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(Integer, ForeignKey("social_account.id", ondelete="CASCADE"), index=True)
    post_id: Mapped[str] = mapped_column(String(200))
    at: Mapped[datetime | None] = mapped_column(DateTime, index=True)
    text: Mapped[str | None] = mapped_column(Text)
    url: Mapped[str | None] = mapped_column(Text)
    links: Mapped[list | None] = mapped_column(JSONType)
    media_hashes: Mapped[list | None] = mapped_column(JSONType)
    engagement: Mapped[list | None] = mapped_column(JSONType)  # [[iso time, {likes, reposts, replies, views}], ...]
    mentions: Mapped[list | None] = mapped_column(JSONType)    # matched entity cluster ids
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime)


class AdRecord(Base):
    """M9: political ads from official ad libraries (Meta Ad Library, Google political ads)."""
    __tablename__ = "ad_record"
    id: Mapped[int] = mapped_column(primary_key=True)
    source_key: Mapped[str] = mapped_column(String(160), unique=True)
    platform: Mapped[str] = mapped_column(String(20))
    page_name: Mapped[str | None] = mapped_column(Text)
    person_id: Mapped[int | None] = _fk("entity")    # the politician the ad promotes, when the page is their confirmed account
    payer_name: Mapped[str | None] = mapped_column(Text)
    payer_id: Mapped[int | None] = _fk("entity")     # "paid for by" organisation, when resolvable
    start: Mapped[datetime | None] = mapped_column(Date)
    end: Mapped[datetime | None] = mapped_column(Date)
    spend_min: Mapped[float | None] = mapped_column(Float)
    spend_max: Mapped[float | None] = mapped_column(Float)
    impressions_min: Mapped[float | None] = mapped_column(Float)
    impressions_max: Mapped[float | None] = mapped_column(Float)
    currency: Mapped[str | None] = mapped_column(String(3))
    country: Mapped[str | None] = mapped_column(String(2))
    text: Mapped[str | None] = mapped_column(Text)
    url: Mapped[str | None] = mapped_column(Text)


class SatObservation(Base):
    """Cache of per-site, per-scene index statistics, so re-checks never re-download the same pixels."""
    __tablename__ = "sat_observation"
    __table_args__ = (UniqueConstraint("site_key", "scene_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    site_key: Mapped[str] = mapped_column(String(80), index=True)   # project:<id>, parcel:<id>, plot:<id>, event:<id>
    scene_id: Mapped[str] = mapped_column(String(120))
    date: Mapped[datetime] = mapped_column(Date, index=True)
    clear: Mapped[float | None] = mapped_column(Float)              # share of clear pixels
    stats: Mapped[dict | None] = mapped_column(JSONType)            # {"ndvi": .., "ndbi": .., "nbr": .., "bright": .., "vv": ..}


class PlotWatch(Base):
    """Plot Watch: a polygon a user draws; checked on every new satellite pass."""
    __tablename__ = "plot_watch"
    id: Mapped[int] = mapped_column(primary_key=True)
    owner: Mapped[str] = mapped_column(String(80), index=True)      # reviewer name or anonymous watch token hash
    name: Mapped[str | None] = mapped_column(String(200))
    geojson: Mapped[dict] = mapped_column(JSONType)
    area_m2: Mapped[float | None] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    last_scene_date: Mapped[datetime | None] = mapped_column(Date)
    pending: Mapped[dict | None] = mapped_column(JSONType)          # change seen once, waiting for a 2nd pass
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class PlotAlert(Base):
    __tablename__ = "plot_alert"
    id: Mapped[int] = mapped_column(primary_key=True)
    plot_id: Mapped[int] = mapped_column(Integer, ForeignKey("plot_watch.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(30))                   # vegetation_loss, burn, built_up, radar_change
    first_seen: Mapped[datetime] = mapped_column(Date)
    confirmed: Mapped[datetime] = mapped_column(Date)
    area_m2: Mapped[float] = mapped_column(Float)
    stats: Mapped[dict | None] = mapped_column(JSONType)
    before_png: Mapped[str | None] = mapped_column(Text)
    after_png: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Permit(Base):
    """Building permits from cities that publish them (Permit Gap)."""
    __tablename__ = "permit"
    id: Mapped[int] = mapped_column(primary_key=True)
    source_key: Mapped[str] = mapped_column(String(160), unique=True)
    city: Mapped[str] = mapped_column(String(40), index=True)
    kind: Mapped[str | None] = mapped_column(String(60))
    issued: Mapped[datetime | None] = mapped_column(Date, index=True)
    lat: Mapped[float | None] = mapped_column(Float)
    lon: Mapped[float | None] = mapped_column(Float)
    address: Mapped[str | None] = mapped_column(Text)
    url: Mapped[str | None] = mapped_column(Text)


class Footprint(Base):
    """New building footprints (from footprint datasets or our own change detection)."""
    __tablename__ = "footprint"
    id: Mapped[int] = mapped_column(primary_key=True)
    source_key: Mapped[str] = mapped_column(String(160), unique=True)
    city: Mapped[str | None] = mapped_column(String(40), index=True)
    source: Mapped[str] = mapped_column(String(40))
    first_seen: Mapped[datetime | None] = mapped_column(Date, index=True)
    lat: Mapped[float] = mapped_column(Float)
    lon: Mapped[float] = mapped_column(Float)
    area_m2: Mapped[float | None] = mapped_column(Float)
    geom_wkt: Mapped[str | None] = mapped_column(Text)


class BurnArea(Base):
    """Burnt areas (EFFIS) for W3 Burn-to-Build."""
    __tablename__ = "burn_area"
    id: Mapped[int] = mapped_column(primary_key=True)
    source_key: Mapped[str] = mapped_column(String(160), unique=True)
    country: Mapped[str | None] = mapped_column(String(2), index=True)
    fire_date: Mapped[datetime | None] = mapped_column(Date, index=True)
    area_ha: Mapped[float | None] = mapped_column(Float)
    lat: Mapped[float | None] = mapped_column(Float)
    lon: Mapped[float | None] = mapped_column(Float)
    geom_wkt: Mapped[str | None] = mapped_column(Text)
    place: Mapped[str | None] = mapped_column(Text)
    sat: Mapped[dict | None] = mapped_column(JSONType)


class GroundPoint(Base):
    """W4 Ground Watch: EGMS ground-motion points near public assets (aggregated per asset)."""
    __tablename__ = "ground_point"
    id: Mapped[int] = mapped_column(primary_key=True)
    asset_key: Mapped[str] = mapped_column(String(160), index=True)  # osm:way/123 or project:<id>
    asset_name: Mapped[str | None] = mapped_column(Text)
    asset_kind: Mapped[str | None] = mapped_column(String(40))       # bridge, dam, school, hospital, road, building
    lat: Mapped[float] = mapped_column(Float)
    lon: Mapped[float] = mapped_column(Float)
    n_points: Mapped[int] = mapped_column(Integer)
    velocity_mm_yr: Mapped[float | None] = mapped_column(Float)      # median vertical velocity
    accel: Mapped[float | None] = mapped_column(Float)               # change in velocity, recent vs earlier (mm/yr)
    period: Mapped[str | None] = mapped_column(String(40))
    source_doc_id: Mapped[int | None] = _fk("source_document")


class PhotoHash(Base):
    """Rental Check: perceptual hashes of listing photos we've checked (no photos, no URLs of private people)."""
    __tablename__ = "photo_hash"
    id: Mapped[int] = mapped_column(primary_key=True)
    phash: Mapped[str] = mapped_column(String(16), index=True)
    listing_key: Mapped[str] = mapped_column(String(64), index=True)  # sha256 of the listing URL
    site: Mapped[str | None] = mapped_column(String(80))
    city: Mapped[str | None] = mapped_column(String(80))
    seen_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class Camera(Base):
    """Cam Monitor: official public cameras only (traffic, road-weather, city webcams published for public viewing)."""
    __tablename__ = "camera"
    __table_args__ = (UniqueConstraint("source", "source_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(40), index=True)
    source_id: Mapped[str] = mapped_column(String(160))
    name: Mapped[str | None] = mapped_column(Text)
    lat: Mapped[float] = mapped_column(Float, index=True)
    lon: Mapped[float] = mapped_column(Float, index=True)
    country: Mapped[str | None] = mapped_column(String(2), index=True)
    region: Mapped[str | None] = mapped_column(String(80))
    direction: Mapped[str | None] = mapped_column(String(40))
    kind: Mapped[str] = mapped_column(String(10))                # image | hls | mjpeg
    url: Mapped[str] = mapped_column(Text)
    update_rate_s: Mapped[int | None] = mapped_column(Integer)
    licence: Mapped[str | None] = mapped_column(String(80))
    attribution: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(10), default="unknown", index=True)  # live | stale | dead | unknown
    last_ok: Mapped[datetime | None] = mapped_column(DateTime)
    last_check: Mapped[datetime | None] = mapped_column(DateTime, index=True)
    fails: Mapped[int] = mapped_column(Integer, default=0)
    vision: Mapped[bool] = mapped_column(Boolean, default=False)  # included in E5 events-only analysis


class CamStat(Base):
    """E5 events-only counts per snapshot (no images, no plates, no faces, no vehicle identities)."""
    __tablename__ = "cam_stat"
    id: Mapped[int] = mapped_column(primary_key=True)
    camera_id: Mapped[int] = mapped_column(Integer, ForeignKey("camera.id", ondelete="CASCADE"), index=True)
    at: Mapped[datetime] = mapped_column(DateTime, index=True)
    persons: Mapped[int | None] = mapped_column(Integer)
    vehicles: Mapped[int | None] = mapped_column(Integer)
    occupancy: Mapped[list | None] = mapped_column(JSONType)       # coarse 8x8 grid of vehicle cover (0/1), for stopped-traffic events
    fire_px: Mapped[float | None] = mapped_column(Float)
    img_hash: Mapped[str | None] = mapped_column(String(16))


class DisruptionEvent(Base):
    """Common event format for the Disruptions layer (fires, quakes, disasters, warnings, outages, transit, camera events)."""
    __tablename__ = "disruption_event"
    id: Mapped[int] = mapped_column(primary_key=True)
    source_key: Mapped[str] = mapped_column(String(200), unique=True)
    type: Mapped[str] = mapped_column(String(30), index=True)       # fire, earthquake, disaster, weather, power, water, transit, traffic, camera
    subtype: Mapped[str | None] = mapped_column(String(60))
    severity: Mapped[str | None] = mapped_column(String(10), index=True)  # minor | moderate | severe | extreme
    title: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    lat: Mapped[float | None] = mapped_column(Float, index=True)
    lon: Mapped[float | None] = mapped_column(Float, index=True)
    geometry: Mapped[dict | None] = mapped_column(JSONType)
    start: Mapped[datetime | None] = mapped_column(DateTime, index=True)
    end: Mapped[datetime | None] = mapped_column(DateTime, index=True)
    country: Mapped[str | None] = mapped_column(String(2), index=True)
    source: Mapped[str] = mapped_column(String(40), index=True)
    url: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class AssetSighting(Base):
    """O6 Asset Tracker: government/military aircraft and ships of interest (sanctioned or flagged), never private people."""
    __tablename__ = "asset_sighting"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(10), index=True)       # aircraft | ship
    ident: Mapped[str] = mapped_column(String(20), index=True)      # ICAO hex | MMSI
    imo: Mapped[str | None] = mapped_column(String(12), index=True)
    name: Mapped[str | None] = mapped_column(String(120))
    operator: Mapped[str | None] = mapped_column(String(160))
    category: Mapped[str] = mapped_column(String(30))               # government | military | sanctioned | watch
    at: Mapped[datetime] = mapped_column(DateTime, index=True)
    lat: Mapped[float] = mapped_column(Float)
    lon: Mapped[float] = mapped_column(Float)
    speed: Mapped[float | None] = mapped_column(Float)
    heading: Mapped[float | None] = mapped_column(Float)
    source: Mapped[str] = mapped_column(String(30))


class NarrativeTrend(Base):
    """O7 Narrative Radar: daily volume/tone of a topic in the news (GDELT) and in public posts (anonymous totals)."""
    __tablename__ = "narrative_trend"
    __table_args__ = (UniqueConstraint("topic", "day", "source"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    topic: Mapped[str] = mapped_column(String(120), index=True)
    day: Mapped[datetime] = mapped_column(Date, index=True)
    source: Mapped[str] = mapped_column(String(20))                 # gdelt | social
    volume: Mapped[float | None] = mapped_column(Float)
    tone: Mapped[float | None] = mapped_column(Float)
    top: Mapped[dict | None] = mapped_column(JSONType)              # top source countries / languages (totals only)


# ---------------------------------------------------------------- Phase 7: advanced and watchdog modules
class PriceObs(Base):
    """M3 Fair Price: one priced award (TED or our own contract) with its extracted quantity and model benchmarks."""
    __tablename__ = "price_obs"
    id: Mapped[int] = mapped_column(primary_key=True)
    source_key: Mapped[str] = mapped_column(String(80), unique=True)
    contract_id: Mapped[int | None] = _fk("contract")
    buyer_id: Mapped[int | None] = _fk("entity")
    category: Mapped[str] = mapped_column(String(20), index=True)
    cpv: Mapped[str | None] = mapped_column(String(12), index=True)
    title: Mapped[str | None] = mapped_column(Text)
    quantity: Mapped[float] = mapped_column(Float)
    unit: Mapped[str] = mapped_column(String(10))
    confidence: Mapped[float] = mapped_column(Float)
    quote: Mapped[str | None] = mapped_column(Text)      # the words the quantity was read from
    value_orig: Mapped[float | None] = mapped_column(Float)
    currency: Mapped[str | None] = mapped_column(String(3))
    value_eur: Mapped[float | None] = mapped_column(Float)
    unit_price: Mapped[float | None] = mapped_column(Float)        # nominal € per unit
    unit_price_real: Mapped[float | None] = mapped_column(Float)   # 2025 € at EU27 price level
    year: Mapped[int | None] = mapped_column(Integer, index=True)
    pub_date: Mapped[datetime | None] = mapped_column(Date)
    country: Mapped[str | None] = mapped_column(String(2), index=True)
    nuts: Mapped[str | None] = mapped_column(String(5))
    city: Mapped[str | None] = mapped_column(String(120))
    buyer_name: Mapped[str | None] = mapped_column(String(300), index=True)
    winner: Mapped[str | None] = mapped_column(String(300))
    procedure: Mapped[str | None] = mapped_column(String(20))
    n_bids: Mapped[int | None] = mapped_column(Integer)
    terrain: Mapped[str | None] = mapped_column(String(10))
    p50: Mapped[float | None] = mapped_column(Float)     # predicted, in this contract's own € and price level
    p75: Mapped[float | None] = mapped_column(Float)
    p90: Mapped[float | None] = mapped_column(Float)
    n_comp: Mapped[int | None] = mapped_column(Integer)
    comp_median: Mapped[float | None] = mapped_column(Float)
    model_version: Mapped[str | None] = mapped_column(String(30))
    extra: Mapped[dict | None] = mapped_column(JSONType)


class ConsultReport(Base):
    """M2 Copy-Paste Consultants: a paid study/report and what was found copied in it."""
    __tablename__ = "consult_report"
    id: Mapped[int] = mapped_column(primary_key=True)
    source_key: Mapped[str] = mapped_column(String(120), unique=True)
    contract_id: Mapped[int | None] = _fk("contract")
    buyer_id: Mapped[int | None] = _fk("entity")
    supplier_id: Mapped[int | None] = _fk("entity")
    buyer_name: Mapped[str | None] = mapped_column(String(300), index=True)
    supplier_name: Mapped[str | None] = mapped_column(String(300))
    title: Mapped[str | None] = mapped_column(Text)
    url: Mapped[str | None] = mapped_column(Text)
    cpv: Mapped[str | None] = mapped_column(String(12))
    value_eur: Mapped[float | None] = mapped_column(Float)
    year: Mapped[int | None] = mapped_column(Integer)
    lang: Mapped[str | None] = mapped_column(String(8))
    pages: Mapped[int | None] = mapped_column(Integer)
    words: Mapped[int | None] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    copied_share: Mapped[float | None] = mapped_column(Float)
    sources: Mapped[list | None] = mapped_column(JSONType)   # [{kind, ref, title, url, share, runs:[[a,b]]}]
    ai_score: Mapped[float | None] = mapped_column(Float)
    eur_per_original_page: Mapped[float | None] = mapped_column(Float)
    checked_at: Mapped[datetime | None] = mapped_column(DateTime)
    extra: Mapped[dict | None] = mapped_column(JSONType)


class Promise(Base):
    """M6 Promise Ledger: one concrete public promise, its links to money and the ground, and its status."""
    __tablename__ = "promise"
    id: Mapped[int] = mapped_column(primary_key=True)
    source_key: Mapped[str] = mapped_column(String(200), unique=True)
    statement_id: Mapped[int | None] = _fk("text_doc")
    country: Mapped[str | None] = mapped_column(String(2), index=True)
    who: Mapped[str | None] = mapped_column(String(300), index=True)      # the officials named on the statement
    org: Mapped[str | None] = mapped_column(String(200), index=True)      # department / government / party
    person_ids: Mapped[list | None] = mapped_column(JSONType)
    said: Mapped[datetime] = mapped_column(Date, index=True)
    what: Mapped[str] = mapped_column(Text)
    quote: Mapped[str] = mapped_column(Text)
    amount: Mapped[float | None] = mapped_column(Float)
    currency: Mapped[str | None] = mapped_column(String(3))
    count: Mapped[float | None] = mapped_column(Float)
    count_noun: Mapped[str | None] = mapped_column(String(40))
    deadline: Mapped[datetime | None] = mapped_column(Date, index=True)
    deadline_text: Mapped[str | None] = mapped_column(String(60))
    place: Mapped[str | None] = mapped_column(String(120))
    lat: Mapped[float | None] = mapped_column(Float)
    lon: Mapped[float | None] = mapped_column(Float)
    url: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="announced", index=True)
    status_history: Mapped[list | None] = mapped_column(JSONType)
    links: Mapped[list | None] = mapped_column(JSONType)          # [{kind: funded|tendered|contracted, title, date, value, ref, url}]
    sat_check: Mapped[dict | None] = mapped_column(JSONType)
    cluster_id: Mapped[int | None] = mapped_column(Integer, index=True)   # same promise announced again
    times_announced: Mapped[int | None] = mapped_column(Integer)
    checked_at: Mapped[datetime | None] = mapped_column(DateTime)
    extra: Mapped[dict | None] = mapped_column(JSONType)


class TradeFlow(Base):
    """W1 Mirror Gap: one official trade figure (reporter declares a flow with partner for a product and period)."""
    __tablename__ = "trade_flow"
    __table_args__ = (UniqueConstraint("reporter", "partner", "product", "flow", "period", "source"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(12), default="comext")
    reporter: Mapped[str] = mapped_column(String(4), index=True)
    partner: Mapped[str] = mapped_column(String(4), index=True)
    product: Mapped[str] = mapped_column(String(10), index=True)   # HS2 / HS6
    flow: Mapped[int] = mapped_column(Integer)                     # 1 import, 2 export
    freq: Mapped[str] = mapped_column(String(1))                   # A | M
    period: Mapped[str] = mapped_column(String(7), index=True)     # 2024 | 2024-05
    value_eur: Mapped[float | None] = mapped_column(Float)
    qty_kg: Mapped[float | None] = mapped_column(Float)


class ElectionStation(Base):
    """W5 Election Fingerprint: one polling station's official result."""
    __tablename__ = "election_station"
    __table_args__ = (UniqueConstraint("election", "station_key"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    election: Mapped[str] = mapped_column(String(60), index=True)     # e.g. gr-parl-2023-06, ru-pres-2018
    station_key: Mapped[str] = mapped_column(String(160))
    region: Mapped[str | None] = mapped_column(String(120), index=True)
    district: Mapped[str | None] = mapped_column(String(120))
    registered: Mapped[int | None] = mapped_column(Integer)
    cast: Mapped[int | None] = mapped_column(Integer)
    valid: Mapped[int | None] = mapped_column(Integer)
    votes: Mapped[dict | None] = mapped_column(JSONType)               # {party or candidate: votes}
    reported_at: Mapped[datetime | None] = mapped_column(DateTime)
    source: Mapped[str | None] = mapped_column(String(120))


class CbcrRow(Base):
    """W7 Profit Shift Radar: one line of a public country-by-country report (company, year, jurisdiction)."""
    __tablename__ = "cbcr_row"
    id: Mapped[int] = mapped_column(primary_key=True)
    company: Mapped[str] = mapped_column(String(200), index=True)
    company_id: Mapped[int | None] = _fk("entity")
    hq: Mapped[str | None] = mapped_column(String(8))
    year: Mapped[int] = mapped_column(Integer, index=True)
    jurisdiction: Mapped[str] = mapped_column(String(8), index=True)      # ISO3 (or the report's own code for "other")
    revenue_total: Mapped[float | None] = mapped_column(Float)
    revenue_related: Mapped[float | None] = mapped_column(Float)
    revenue_unrelated: Mapped[float | None] = mapped_column(Float)
    profit: Mapped[float | None] = mapped_column(Float)
    tax_paid: Mapped[float | None] = mapped_column(Float)
    tax_accrued: Mapped[float | None] = mapped_column(Float)
    employees: Mapped[float | None] = mapped_column(Float)
    activities: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str | None] = mapped_column(String(120))


class Plume(Base):
    """W2 Claim vs Plume: one methane/CO2 plume detection (satellite or aircraft)."""
    __tablename__ = "plume"
    id: Mapped[int] = mapped_column(primary_key=True)
    plume_id: Mapped[str] = mapped_column(String(80), unique=True)
    source: Mapped[str] = mapped_column(String(20))
    gas: Mapped[str] = mapped_column(String(4))
    lat: Mapped[float] = mapped_column(Float, index=True)
    lon: Mapped[float] = mapped_column(Float, index=True)
    at: Mapped[datetime] = mapped_column(DateTime, index=True)
    rate_kg_h: Mapped[float | None] = mapped_column(Float)
    uncertainty_kg_h: Mapped[float | None] = mapped_column(Float)
    platform: Mapped[str | None] = mapped_column(String(60))
    sector: Mapped[str | None] = mapped_column(String(60))
    source_id: Mapped[int | None] = mapped_column(Integer, index=True)    # plumes within 500 m = one source
    operator: Mapped[str | None] = mapped_column(String(200), index=True)  # from OSM operator tags near the source
    company_id: Mapped[int | None] = _fk("entity")


class ClimateClaim(Base):
    """W2: a company's climate claim or target, quoted with its source."""
    __tablename__ = "climate_claim"
    id: Mapped[int] = mapped_column(primary_key=True)
    company: Mapped[str] = mapped_column(String(300))
    company_norm: Mapped[str] = mapped_column(String(300), index=True)
    company_id: Mapped[int | None] = _fk("entity")
    source: Mapped[str] = mapped_column(String(20))          # SBTi | report
    kind: Mapped[str] = mapped_column(String(30))            # net_zero | near_term_reduction | reduction
    status: Mapped[str | None] = mapped_column(String(60))
    target_year: Mapped[int | None] = mapped_column(Integer)
    country: Mapped[str | None] = mapped_column(String(60))
    sector: Mapped[str | None] = mapped_column(String(120))
    quote: Mapped[str | None] = mapped_column(Text)
    url: Mapped[str | None] = mapped_column(Text)
    said: Mapped[datetime | None] = mapped_column(Date)


class EmissionRecord(Base):
    """W2: verified emissions per installation and year (EU ETS)."""
    __tablename__ = "emission_record"
    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(20))
    installation_id: Mapped[str] = mapped_column(String(40), index=True)
    installation: Mapped[str | None] = mapped_column(String(300))
    operator: Mapped[str | None] = mapped_column(String(300), index=True)
    company_id: Mapped[int | None] = _fk("entity")
    country: Mapped[str | None] = mapped_column(String(2))
    year: Mapped[int] = mapped_column(Integer, index=True)
    co2e_t: Mapped[float] = mapped_column(Float)
    lat: Mapped[float | None] = mapped_column(Float)
    lon: Mapped[float | None] = mapped_column(Float)


class AidProject(Base):
    """W8 Double Dip: one funded project (IATI activity, World Bank project or EU cohesion project)."""
    __tablename__ = "aid_project"
    __table_args__ = (UniqueConstraint("source", "ref"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(20), index=True)   # iati | worldbank | kohesio
    ref: Mapped[str] = mapped_column(String(160))
    funder: Mapped[str | None] = mapped_column(String(200), index=True)
    funder_group: Mapped[str | None] = mapped_column(String(40))   # one government or institution (IATI funder ref)
    implementer: Mapped[str | None] = mapped_column(String(300))
    implementer_id: Mapped[int | None] = _fk("entity")
    country: Mapped[str | None] = mapped_column(String(2), index=True)
    title: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    start: Mapped[datetime | None] = mapped_column(Date)
    end: Mapped[datetime | None] = mapped_column(Date)
    amount_eur: Mapped[float | None] = mapped_column(Float)
    place: Mapped[str | None] = mapped_column(String(300))
    lat: Mapped[float | None] = mapped_column(Float)
    lon: Mapped[float | None] = mapped_column(Float)
    url: Mapped[str | None] = mapped_column(Text)


class RiskForecast(Base):
    """M7 Risk Forecast: next-90-day risk for a public buyer (never a person), with the reasons (SHAP)."""
    __tablename__ = "risk_forecast"
    id: Mapped[int] = mapped_column(primary_key=True)
    buyer_id: Mapped[int | None] = _fk("entity")
    buyer: Mapped[str] = mapped_column(String(300))
    country: Mapped[str | None] = mapped_column(String(2), index=True)
    city: Mapped[str | None] = mapped_column(String(120))
    lat: Mapped[float | None] = mapped_column(Float)
    lon: Mapped[float | None] = mapped_column(Float)
    month: Mapped[datetime] = mapped_column(Date)
    predicted: Mapped[float] = mapped_column(Float)
    level: Mapped[str] = mapped_column(String(8), index=True)
    reasons: Mapped[list | None] = mapped_column(JSONType)
    model: Mapped[str | None] = mapped_column(String(30))


class CitizenUser(Base):
    """M8 Citizen Check contributor (opt-in, a handle, an area rounded to ~1 km; no name, no address)."""
    __tablename__ = "citizen_user"
    id: Mapped[int] = mapped_column(primary_key=True)
    handle: Mapped[str] = mapped_column(String(40))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    area_lat: Mapped[float] = mapped_column(Float)
    area_lon: Mapped[float] = mapped_column(Float)
    radius_km: Mapped[int] = mapped_column(Integer, default=5)
    opted_in_at: Mapped[datetime] = mapped_column(DateTime)
    points: Mapped[int] = mapped_column(Integer, default=0)
    accepted: Mapped[int] = mapped_column(Integer, default=0)
    rejected: Mapped[int] = mapped_column(Integer, default=0)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class CitizenTask(Base):
    """M8: photograph a public works site from the street."""
    __tablename__ = "citizen_task"
    id: Mapped[int] = mapped_column(primary_key=True)
    ref_kind: Mapped[str] = mapped_column(String(10))     # site | promise
    ref_id: Mapped[int] = mapped_column(Integer)
    flag_id: Mapped[int | None] = _fk("flag")
    name: Mapped[str | None] = mapped_column(String(300))
    lat: Mapped[float] = mapped_column(Float)
    lon: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(10), default="open", index=True)   # open | verified | closed
    label: Mapped[str | None] = mapped_column(String(15))                           # built | partly_built | nothing
    created: Mapped[datetime] = mapped_column(DateTime)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime)


class CitizenPhoto(Base):
    """M8: one uploaded photo (only the blurred copy is kept) and its checks."""
    __tablename__ = "citizen_photo"
    id: Mapped[int] = mapped_column(primary_key=True)
    task_id: Mapped[int] = mapped_column(Integer, ForeignKey("citizen_task.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("citizen_user.id", ondelete="CASCADE"), index=True)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime)
    label: Mapped[str] = mapped_column(String(15))
    accepted: Mapped[bool] = mapped_column(Boolean)
    reasons: Mapped[list | None] = mapped_column(JSONType)
    checks: Mapped[dict | None] = mapped_column(JSONType)
    dhash: Mapped[str | None] = mapped_column(String(16), index=True)
    path: Mapped[str | None] = mapped_column(String(80))


class PropertyTitle(Base):
    """W6 Dirty Property Map: a land title held by an overseas company (HMLR OCOD)."""
    __tablename__ = "property_title"
    id: Mapped[int] = mapped_column(primary_key=True)
    title_number: Mapped[str] = mapped_column(String(20), unique=True)
    tenure: Mapped[str | None] = mapped_column(String(20))
    address: Mapped[str | None] = mapped_column(String(400))
    postcode: Mapped[str | None] = mapped_column(String(10), index=True)
    district: Mapped[str | None] = mapped_column(String(80))
    lat: Mapped[float | None] = mapped_column(Float)
    lon: Mapped[float | None] = mapped_column(Float)
    price_paid: Mapped[float | None] = mapped_column(Float)
    owner_name: Mapped[str] = mapped_column(String(300), index=True)
    owner_number: Mapped[str | None] = mapped_column(String(40))
    owner_country: Mapped[str | None] = mapped_column(String(60), index=True)
    owner_category: Mapped[str | None] = mapped_column(String(60))
    owner_id: Mapped[int | None] = _fk("entity")
    beneficial_owners: Mapped[list | None] = mapped_column(JSONType)   # registrable beneficial owners (ROE), when declared
    screen: Mapped[list | None] = mapped_column(JSONType)              # sanctions / politician / leaks hits
    added: Mapped[datetime | None] = mapped_column(Date)
    removed: Mapped[datetime | None] = mapped_column(Date)             # proprietor removed (sold) per change files


class PriceSector(Base):
    """W6: median sale price per postcode sector, property type and year (HMLR Price Paid Data)."""
    __tablename__ = "price_sector"
    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    sector: Mapped[str] = mapped_column(String(10), index=True)
    ptype: Mapped[str] = mapped_column(String(2))
    year: Mapped[int] = mapped_column(Integer)
    n: Mapped[int] = mapped_column(Integer)
    median: Mapped[float] = mapped_column(Float)


# ---------------------------------------------------------------- Phase 8: OSINT toolkit and front door
class InfraSnapshot(Base):
    """O1 Infra X-ray: a dated snapshot of a crawled domain's infrastructure (never a user's Link Check query)."""
    __tablename__ = "infra_snapshot"
    id: Mapped[int] = mapped_column(primary_key=True)
    domain: Mapped[str] = mapped_column(String(253), index=True)
    at: Mapped[datetime] = mapped_column(DateTime, index=True)
    status: Mapped[int | None] = mapped_column(Integer)
    title: Mapped[str | None] = mapped_column(String(300))
    ips: Mapped[list | None] = mapped_column(JSONType)
    ns: Mapped[list | None] = mapped_column(JSONType)
    mx: Mapped[list | None] = mapped_column(JSONType)
    trackers: Mapped[list | None] = mapped_column(JSONType)       # ["ga4:G-XXXX", "adsense:pub-…"]
    cert_names: Mapped[list | None] = mapped_column(JSONType)
    registrar: Mapped[str | None] = mapped_column(String(200))
    registered: Mapped[str | None] = mapped_column(String(40))
    page_hash: Mapped[str | None] = mapped_column(String(32))
    source: Mapped[str | None] = mapped_column(String(40))         # seed list / investigation
    entity_id: Mapped[int | None] = _fk("entity")


class MediaAd(Base):
    """O3: state advertising money to an outlet (where the state publishes it)."""
    __tablename__ = "media_ad"
    id: Mapped[int] = mapped_column(primary_key=True)
    outlet_id: Mapped[int] = mapped_column(Integer, ForeignKey("entity.id", ondelete="CASCADE"), index=True)
    amount_eur: Mapped[float] = mapped_column(Float)
    year: Mapped[int] = mapped_column(Integer)
    campaign: Mapped[str | None] = mapped_column(String(200))
    payer: Mapped[str | None] = mapped_column(String(200))
    source_doc_id: Mapped[int | None] = _fk("source_document")


class GazetteNotice(Base):
    """O4 Court & Gazette Watch: a public notice or court decision about an organisation."""
    __tablename__ = "gazette_notice"
    __table_args__ = (UniqueConstraint("source", "ref"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(30), index=True)    # uk-gazette | courtlistener | et-gr | …
    ref: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(60))
    code: Mapped[str | None] = mapped_column(String(10))
    title: Mapped[str] = mapped_column(String(400))
    summary: Mapped[str | None] = mapped_column(Text)
    published: Mapped[datetime | None] = mapped_column(Date, index=True)
    country: Mapped[str | None] = mapped_column(String(2))
    url: Mapped[str | None] = mapped_column(Text)
    parties: Mapped[list | None] = mapped_column(JSONType)       # organisation names as printed
    entity_ids: Mapped[list | None] = mapped_column(JSONType)    # matched organisations


class CryptoAddress(Base):
    """O5 Crypto Trail: a blockchain address known from a public source (sanctions list, scam list, or published by its
    owner). Never an owner guessed from analysis."""
    __tablename__ = "crypto_address"
    id: Mapped[int] = mapped_column(primary_key=True)
    address: Mapped[str] = mapped_column(String(120), unique=True)
    chain: Mapped[str] = mapped_column(String(10))
    category: Mapped[str] = mapped_column(String(12), index=True)    # sanctioned | mixer | scam | watched
    label: Mapped[str | None] = mapped_column(String(300))
    source: Mapped[str | None] = mapped_column(String(200))
    source_url: Mapped[str | None] = mapped_column(Text)
    source_doc_id: Mapped[int | None] = _fk("source_document")
    entity_id: Mapped[int | None] = _fk("entity")
    added: Mapped[datetime | None] = mapped_column(DateTime)
    exposure: Mapped[dict | None] = mapped_column(JSONType)
    checked_at: Mapped[datetime | None] = mapped_column(DateTime)
