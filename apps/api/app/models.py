from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    false,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import JSON

from app.db import Base

JSON_VARIANT = JSON().with_variant(JSONB, "postgresql")


def new_id() -> str:
    return str(uuid4())


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Case(Base):
    __tablename__ = "cases"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    case_number: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    incident_type: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="OPEN", index=True)
    priority: Mapped[str] = mapped_column(String(24), default="MEDIUM")
    occurred_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    investigator: Mapped[str] = mapped_column(String(160), default="Investigator")
    risk_score: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    risk_level: Mapped[str] = mapped_column(String(16), default="LOW", server_default="LOW", index=True)
    risk_breakdown: Mapped[dict] = mapped_column(JSON_VARIANT, default=dict)
    risk_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class Evidence(Base):
    __tablename__ = "evidence"
    __table_args__ = (Index("ix_evidence_case_status", "case_id", "status"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(512), nullable=False)
    file_extension: Mapped[str] = mapped_column(String(16), nullable=False)
    detected_mime_type: Mapped[str] = mapped_column(String(120), default="application/octet-stream")
    byte_size: Mapped[int] = mapped_column(Integer, default=0)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    source_type: Mapped[str] = mapped_column(String(40), default="FILE")
    status: Mapped[str] = mapped_column(String(24), default="QUEUED", index=True)
    uploaded_by: Mapped[str] = mapped_column(String(160), default="investigator@cybertrace.ai")
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    processing_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    processing_completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    processing_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    failure_code: Mapped[str | None] = mapped_column(String(80), nullable=True)
    failure_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    parser_warning: Mapped[str | None] = mapped_column(Text, nullable=True)
    evidence_category: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    detected_encoding: Mapped[str | None] = mapped_column(String(64), nullable=True)
    schema_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    ocr_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    metadata_json: Mapped[dict | None] = mapped_column("metadata", JSON_VARIANT, default=dict, nullable=True)
    risk_score: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    risk_level: Mapped[str] = mapped_column(String(16), default="LOW", server_default="LOW", index=True)
    risk_factors: Mapped[list] = mapped_column(JSON_VARIANT, default=list)
    vt_status: Mapped[str] = mapped_column(String(32), default="NOT_CHECKED", server_default="NOT_CHECKED", index=True)
    vt_malicious_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    vt_suspicious_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    vt_harmless_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    vt_undetected_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    vt_report: Mapped[dict] = mapped_column(JSON_VARIANT, default=dict)
    vt_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ProcessingJob(Base):
    __tablename__ = "processing_jobs"
    __table_args__ = (Index("ix_jobs_case_status", "case_id", "status"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    evidence_id: Mapped[str] = mapped_column(ForeignKey("evidence.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(24), default="QUEUED", index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(80), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    parser_name: Mapped[str | None] = mapped_column(String(80), nullable=True)
    parser_version: Mapped[str] = mapped_column(String(24), default="1.0")


class EvidenceChunk(Base):
    __tablename__ = "evidence_chunks"
    __table_args__ = (UniqueConstraint("evidence_id", "sequence_number", name="uq_chunk_evidence_sequence"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    evidence_id: Mapped[str] = mapped_column(ForeignKey("evidence.id", ondelete="CASCADE"), index=True)
    chunk_type: Mapped[str] = mapped_column(String(40), default="TEXT")
    sequence_number: Mapped[int] = mapped_column(Integer)
    page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    row_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    line_start: Mapped[int | None] = mapped_column(Integer, nullable=True)
    line_end: Mapped[int | None] = mapped_column(Integer, nullable=True)
    message_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    field_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    char_start: Mapped[int | None] = mapped_column(Integer, nullable=True)
    char_end: Mapped[int | None] = mapped_column(Integer, nullable=True)
    text: Mapped[str] = mapped_column(Text, default="")
    metadata_json: Mapped[dict] = mapped_column("metadata", JSON_VARIANT, default=dict)
    raw_record: Mapped[dict | None] = mapped_column(JSON_VARIANT, nullable=True)
    observed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    timestamp_raw: Mapped[str | None] = mapped_column(String(120), nullable=True)
    timestamp_precision: Mapped[str | None] = mapped_column(String(24), nullable=True)


class EvidenceSchema(Base):
    __tablename__ = "evidence_schemas"
    __table_args__ = (
        UniqueConstraint("evidence_id", name="uq_evidence_schema_evidence"),
        Index("ix_evidence_schemas_case_evidence", "case_id", "evidence_id"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    evidence_id: Mapped[str] = mapped_column(ForeignKey("evidence.id", ondelete="CASCADE"), index=True)
    schema_fingerprint: Mapped[str] = mapped_column(String(128), index=True)
    evidence_category: Mapped[str] = mapped_column(String(64), default="UNKNOWN", index=True)
    source_format: Mapped[str] = mapped_column(String(32), default="UNKNOWN")
    detected_encoding: Mapped[str | None] = mapped_column(String(64), nullable=True)
    record_count: Mapped[int] = mapped_column(Integer, default=0)
    field_count: Mapped[int] = mapped_column(Integer, default=0)
    mapped_field_count: Mapped[int] = mapped_column(Integer, default=0)
    unmapped_field_count: Mapped[int] = mapped_column(Integer, default=0)
    ambiguous_field_count: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(32), default="DISCOVERED", index=True)
    sample_records: Mapped[list] = mapped_column(JSON_VARIANT, default=list)
    timestamp_formats: Mapped[list] = mapped_column(JSON_VARIANT, default=list)
    schema_summary: Mapped[dict] = mapped_column(JSON_VARIANT, default=dict)
    discovered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class FieldDefinition(Base):
    __tablename__ = "field_definitions"
    __table_args__ = (
        UniqueConstraint("schema_id", "field_path", name="uq_field_def_schema_path"),
        Index("ix_field_defs_case_evidence", "case_id", "evidence_id"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    evidence_id: Mapped[str] = mapped_column(ForeignKey("evidence.id", ondelete="CASCADE"), index=True)
    schema_id: Mapped[str] = mapped_column(ForeignKey("evidence_schemas.id", ondelete="CASCADE"), index=True)
    field_name: Mapped[str] = mapped_column(String(255), nullable=False)
    field_path: Mapped[str] = mapped_column(String(512), nullable=False)
    normalized_field_name: Mapped[str] = mapped_column(String(255), index=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    source_kind: Mapped[str] = mapped_column(String(32), default="COLUMN")
    inferred_type: Mapped[str] = mapped_column(String(32), default="STRING")
    sample_values: Mapped[list] = mapped_column(JSON_VARIANT, default=list)
    missing_count: Mapped[int] = mapped_column(Integer, default=0)
    non_null_count: Mapped[int] = mapped_column(Integer, default=0)
    unique_count: Mapped[int] = mapped_column(Integer, default=0)
    detected_timestamp_format: Mapped[str | None] = mapped_column(String(120), nullable=True)
    is_potential_identifier: Mapped[bool] = mapped_column(Boolean, default=False)
    is_timestamp_candidate: Mapped[bool] = mapped_column(Boolean, default=False)
    is_unknown_parameter: Mapped[bool] = mapped_column(Boolean, default=True)
    stats_json: Mapped[dict] = mapped_column(JSON_VARIANT, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class MappingTemplate(Base):
    __tablename__ = "mapping_templates"
    __table_args__ = (UniqueConstraint("case_id", "name", name="uq_mapping_template_case_name"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    case_id: Mapped[str | None] = mapped_column(ForeignKey("cases.id", ondelete="SET NULL"), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    description: Mapped[str] = mapped_column(Text, default="")
    evidence_category: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    schema_fingerprint: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    source_format: Mapped[str | None] = mapped_column(String(32), nullable=True)
    mappings_json: Mapped[dict] = mapped_column(JSON_VARIANT, default=dict)
    created_by: Mapped[str] = mapped_column(String(160), default="investigator@cybertrace.ai")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    usage_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class FieldMapping(Base):
    __tablename__ = "field_mappings"
    __table_args__ = (
        UniqueConstraint("evidence_id", "source_field_path", name="uq_field_mapping_evidence_path"),
        Index("ix_field_mappings_case_status", "case_id", "status"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    evidence_id: Mapped[str] = mapped_column(ForeignKey("evidence.id", ondelete="CASCADE"), index=True)
    schema_id: Mapped[str] = mapped_column(ForeignKey("evidence_schemas.id", ondelete="CASCADE"), index=True)
    field_definition_id: Mapped[str] = mapped_column(ForeignKey("field_definitions.id", ondelete="CASCADE"), index=True)
    source_field_name: Mapped[str] = mapped_column(String(255), nullable=False)
    source_field_path: Mapped[str] = mapped_column(String(512), nullable=False)
    suggested_canonical_field: Mapped[str | None] = mapped_column(String(120), nullable=True)
    canonical_field: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    entity_type_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="PENDING_REVIEW", index=True)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    match_method: Mapped[str] = mapped_column(String(40), default="UNMAPPED")
    is_ambiguous: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    ambiguity_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    candidate_mappings: Mapped[list] = mapped_column(JSON_VARIANT, default=list)
    is_locked: Mapped[bool] = mapped_column(Boolean, default=False)
    template_id: Mapped[str | None] = mapped_column(ForeignKey("mapping_templates.id", ondelete="SET NULL"), nullable=True)
    reviewed_by: Mapped[str | None] = mapped_column(String(160), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[dict] = mapped_column(JSON_VARIANT, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class EntityType(Base):
    __tablename__ = "entity_types"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    code: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    category: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    is_builtin: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    case_id: Mapped[str | None] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), nullable=True, index=True)
    normalizer_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    default_canonical_field: Mapped[str | None] = mapped_column(String(120), nullable=True)
    validation_pattern: Mapped[str | None] = mapped_column(String(512), nullable=True)
    metadata_json: Mapped[dict] = mapped_column(JSON_VARIANT, default=dict)
    created_by: Mapped[str] = mapped_column(String(160), default="system")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class CanonicalEntity(Base):
    __tablename__ = "canonical_entities"
    __table_args__ = (UniqueConstraint("case_id", "entity_type", "canonical_value", name="uq_entity_case_type_value"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    entity_type: Mapped[str] = mapped_column(String(64), index=True)
    entity_type_id: Mapped[str | None] = mapped_column(
        ForeignKey("entity_types.id", ondelete="SET NULL"), nullable=True, index=True
    )
    category: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    canonical_value: Mapped[str] = mapped_column(String(1024), index=True)
    display_value: Mapped[str] = mapped_column(String(1024))
    normalization_version: Mapped[str] = mapped_column(String(32), default="v1")
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    attributes_summary: Mapped[dict | None] = mapped_column(JSON_VARIANT, default=dict, nullable=True)
    metadata_json: Mapped[dict | None] = mapped_column("metadata", JSON_VARIANT, default=dict, nullable=True)
    first_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    occurrence_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=True)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=True)


class EntityOccurrence(Base):
    __tablename__ = "entity_occurrences"
    __table_args__ = (
        Index("ix_occurrences_case_entity", "case_id", "entity_id"),
        Index("ix_occurrences_evidence_chunk", "evidence_id", "chunk_id"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    evidence_id: Mapped[str] = mapped_column(ForeignKey("evidence.id", ondelete="CASCADE"), index=True)
    chunk_id: Mapped[str] = mapped_column(ForeignKey("evidence_chunks.id", ondelete="CASCADE"), index=True)
    entity_id: Mapped[str] = mapped_column(ForeignKey("canonical_entities.id", ondelete="CASCADE"), index=True)
    entity_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    field_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    canonical_field: Mapped[str | None] = mapped_column(String(120), nullable=True)
    source_record_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    raw_value: Mapped[str] = mapped_column(String(1024))
    normalized_value: Mapped[str] = mapped_column(String(1024))
    extraction_method: Mapped[str] = mapped_column(String(32), default="REGEX")
    extraction_rule: Mapped[str] = mapped_column(String(80), default="regex-v1")
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    char_start: Mapped[int | None] = mapped_column(Integer, nullable=True)
    char_end: Mapped[int | None] = mapped_column(Integer, nullable=True)
    metadata_json: Mapped[dict | None] = mapped_column("metadata", JSON_VARIANT, default=dict, nullable=True)
    observed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class EntityAttribute(Base):
    __tablename__ = "entity_attributes"
    __table_args__ = (
        UniqueConstraint("entity_id", "evidence_id", "chunk_id", "attribute_name", name="uq_entity_attr_source"),
        Index("ix_entity_attrs_case_entity_name", "case_id", "entity_id", "attribute_name"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    entity_id: Mapped[str] = mapped_column(ForeignKey("canonical_entities.id", ondelete="CASCADE"), index=True)
    evidence_id: Mapped[str | None] = mapped_column(ForeignKey("evidence.id", ondelete="CASCADE"), nullable=True, index=True)
    chunk_id: Mapped[str | None] = mapped_column(ForeignKey("evidence_chunks.id", ondelete="CASCADE"), nullable=True)
    attribute_name: Mapped[str] = mapped_column(String(255), index=True, nullable=False)
    attribute_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    value_json: Mapped[dict | list | str | int | float | bool | None] = mapped_column(JSON_VARIANT, nullable=True)
    value_type: Mapped[str] = mapped_column(String(32), default="STRING")
    source_field_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    is_unknown_field: Mapped[bool] = mapped_column(Boolean, default=False)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    observed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class IdentityAlias(Base):
    __tablename__ = "identity_aliases"
    __table_args__ = (
        UniqueConstraint(
            "case_id", "primary_entity_id", "alias_type", "canonical_alias_value", name="uq_identity_alias_case_primary_value"
        ),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    primary_entity_id: Mapped[str] = mapped_column(ForeignKey("canonical_entities.id", ondelete="CASCADE"), index=True)
    alias_entity_id: Mapped[str | None] = mapped_column(
        ForeignKey("canonical_entities.id", ondelete="SET NULL"), nullable=True, index=True
    )
    alias_type: Mapped[str] = mapped_column(String(64), default="ALIAS")
    alias_value: Mapped[str] = mapped_column(String(1024), nullable=False, index=True)
    canonical_alias_value: Mapped[str] = mapped_column(String(1024), nullable=False, index=True)
    verification_status: Mapped[str] = mapped_column(String(32), default="UNVERIFIED", index=True)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    link_basis: Mapped[str] = mapped_column(String(120), default="MANUAL")
    explanation: Mapped[str] = mapped_column(Text, default="")
    evidence_id: Mapped[str | None] = mapped_column(ForeignKey("evidence.id", ondelete="SET NULL"), nullable=True)
    chunk_id: Mapped[str | None] = mapped_column(ForeignKey("evidence_chunks.id", ondelete="SET NULL"), nullable=True)
    verified_by: Mapped[str | None] = mapped_column(String(160), nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    metadata_json: Mapped[dict] = mapped_column(JSON_VARIANT, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class Event(Base):
    __tablename__ = "events"
    __table_args__ = (Index("ix_events_case_time", "case_id", "event_time"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    evidence_id: Mapped[str] = mapped_column(ForeignKey("evidence.id", ondelete="CASCADE"), index=True)
    chunk_id: Mapped[str | None] = mapped_column(ForeignKey("evidence_chunks.id", ondelete="CASCADE"), nullable=True)
    event_type: Mapped[str] = mapped_column(String(80), default="EVIDENCE_TIMESTAMP")
    title: Mapped[str] = mapped_column(String(240))
    description: Mapped[str] = mapped_column(Text, default="")
    event_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    timestamp_source: Mapped[str] = mapped_column(String(120), default="source text")
    timestamp_precision: Mapped[str] = mapped_column(String(24), default="EXACT")
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    source_reference: Mapped[str] = mapped_column(String(255), default="")


class InvestigationEvent(Base):
    __tablename__ = "investigation_events"
    __table_args__ = (
        UniqueConstraint("case_id", "evidence_id", "event_fingerprint", name="uq_investigation_event_fingerprint"),
        Index("ix_inv_events_case_time", "case_id", "start_timestamp"),
        Index("ix_inv_events_case_type", "case_id", "event_type"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    evidence_id: Mapped[str] = mapped_column(ForeignKey("evidence.id", ondelete="CASCADE"), index=True)
    chunk_id: Mapped[str | None] = mapped_column(ForeignKey("evidence_chunks.id", ondelete="CASCADE"), nullable=True, index=True)
    legacy_event_id: Mapped[str | None] = mapped_column(ForeignKey("events.id", ondelete="SET NULL"), nullable=True)
    event_fingerprint: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    event_type: Mapped[str] = mapped_column(String(80), default="GENERIC_EVENT", index=True)
    event_category: Mapped[str] = mapped_column(String(64), default="GENERAL", index=True)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str | None] = mapped_column(String(64), nullable=True)
    amount: Mapped[float | None] = mapped_column(Float, nullable=True)
    currency: Mapped[str | None] = mapped_column(String(16), nullable=True)
    message_content: Mapped[str | None] = mapped_column(Text, nullable=True)
    actor_entity_id: Mapped[str | None] = mapped_column(
        ForeignKey("canonical_entities.id", ondelete="SET NULL"), nullable=True, index=True
    )
    target_entity_id: Mapped[str | None] = mapped_column(
        ForeignKey("canonical_entities.id", ondelete="SET NULL"), nullable=True, index=True
    )
    actor_label: Mapped[str | None] = mapped_column(String(512), nullable=True)
    target_label: Mapped[str | None] = mapped_column(String(512), nullable=True)
    start_timestamp: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    end_timestamp: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    duration_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    original_timezone: Mapped[str | None] = mapped_column(String(64), nullable=True)
    timestamp_raw: Mapped[str | None] = mapped_column(String(120), nullable=True)
    timestamp_precision: Mapped[str] = mapped_column(String(24), default="UNKNOWN")
    location_entity_id: Mapped[str | None] = mapped_column(
        ForeignKey("canonical_entities.id", ondelete="SET NULL"), nullable=True
    )
    location_label: Mapped[str | None] = mapped_column(String(512), nullable=True)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    communication_channel: Mapped[str | None] = mapped_column(String(120), nullable=True)
    protocol: Mapped[str | None] = mapped_column(String(64), nullable=True)
    classification: Mapped[str] = mapped_column(String(24), default="OBSERVED", index=True)
    verification_status: Mapped[str] = mapped_column(String(32), default="UNVERIFIED", index=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    source_reference: Mapped[str] = mapped_column(String(255), default="")
    evidence_references: Mapped[list] = mapped_column(JSON_VARIANT, default=list)
    attributes: Mapped[dict] = mapped_column(JSON_VARIANT, default=dict)
    unknown_fields: Mapped[dict] = mapped_column(JSON_VARIANT, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class EventParticipant(Base):
    __tablename__ = "event_participants"
    __table_args__ = (UniqueConstraint("event_id", "entity_id", "role", name="uq_event_participant_role"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    event_id: Mapped[str] = mapped_column(ForeignKey("investigation_events.id", ondelete="CASCADE"), index=True)
    entity_id: Mapped[str | None] = mapped_column(
        ForeignKey("canonical_entities.id", ondelete="CASCADE"), nullable=True, index=True
    )
    role: Mapped[str] = mapped_column(String(64), default="PARTICIPANT", index=True)
    participant_label: Mapped[str] = mapped_column(String(512), default="")
    entity_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source_field: Mapped[str | None] = mapped_column(String(255), nullable=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    attributes: Mapped[dict] = mapped_column(JSON_VARIANT, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Relationship(Base):
    __tablename__ = "relationships"
    __table_args__ = (
        UniqueConstraint(
            "case_id", "source_entity_id", "target_entity_id", "relationship_type", "link_type", name="uq_relationship_edge"
        ),
        Index("ix_relationship_case_source", "case_id", "source_entity_id"),
        Index("ix_relationship_case_target", "case_id", "target_entity_id"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    source_entity_id: Mapped[str] = mapped_column(ForeignKey("canonical_entities.id", ondelete="CASCADE"), index=True)
    target_entity_id: Mapped[str] = mapped_column(ForeignKey("canonical_entities.id", ondelete="CASCADE"), index=True)
    relationship_type: Mapped[str] = mapped_column(String(80), default="CO_OCCURS_IN_RECORD")
    link_type: Mapped[str] = mapped_column(String(24), default="EXACT")
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    rule_id: Mapped[str] = mapped_column(String(80), default="R_EXACT_RECORD_CO_OCCURRENCE")
    explanation: Mapped[str] = mapped_column(Text, default="")
    support_count: Mapped[int | None] = mapped_column(Integer, default=1, nullable=True)
    evidence_id: Mapped[str | None] = mapped_column(ForeignKey("evidence.id", ondelete="SET NULL"), nullable=True)
    attributes: Mapped[dict | None] = mapped_column(JSON_VARIANT, default=dict, nullable=True)
    first_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=True)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=True)


class RelationshipSupport(Base):
    __tablename__ = "relationship_support"
    __table_args__ = (UniqueConstraint("relationship_id", "chunk_id", name="uq_relationship_support_chunk"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    relationship_id: Mapped[str] = mapped_column(ForeignKey("relationships.id", ondelete="CASCADE"), index=True)
    evidence_id: Mapped[str] = mapped_column(ForeignKey("evidence.id", ondelete="CASCADE"), index=True)
    chunk_id: Mapped[str | None] = mapped_column(ForeignKey("evidence_chunks.id", ondelete="CASCADE"), nullable=True)
    occurrence_id: Mapped[str | None] = mapped_column(ForeignKey("entity_occurrences.id", ondelete="CASCADE"), nullable=True)
    event_id: Mapped[str | None] = mapped_column(
        ForeignKey("investigation_events.id", ondelete="SET NULL"), nullable=True, index=True
    )
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    reason: Mapped[str] = mapped_column(Text, default="")
    metadata_json: Mapped[dict | None] = mapped_column("metadata", JSON_VARIANT, default=dict, nullable=True)
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=True)


class Finding(Base):
    __tablename__ = "findings"
    __table_args__ = (UniqueConstraint("case_id", "fingerprint", name="uq_finding_fingerprint"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    finding_type: Mapped[str] = mapped_column(String(80))
    severity: Mapped[str] = mapped_column(String(24), default="MEDIUM", index=True)
    title: Mapped[str] = mapped_column(String(240))
    explanation: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(24), default="NEW")
    rule_id: Mapped[str] = mapped_column(String(80))
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    fingerprint: Mapped[str] = mapped_column(String(1024))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class FindingSupport(Base):
    __tablename__ = "finding_support"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    finding_id: Mapped[str] = mapped_column(ForeignKey("findings.id", ondelete="CASCADE"), index=True)
    evidence_id: Mapped[str] = mapped_column(ForeignKey("evidence.id", ondelete="CASCADE"), index=True)
    chunk_id: Mapped[str | None] = mapped_column(ForeignKey("evidence_chunks.id", ondelete="CASCADE"), nullable=True)
    entity_id: Mapped[str | None] = mapped_column(ForeignKey("canonical_entities.id", ondelete="CASCADE"), nullable=True)
    relationship_id: Mapped[str | None] = mapped_column(ForeignKey("relationships.id", ondelete="CASCADE"), nullable=True)
    reason: Mapped[str] = mapped_column(Text, default="")


class Report(Base):
    __tablename__ = "reports"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(240))
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    generated_by: Mapped[str] = mapped_column(String(160), default="Investigator")
    summary: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(24), default="GENERATED")
    payload: Mapped[dict] = mapped_column(JSON_VARIANT, default=dict)
    __table_args__ = (UniqueConstraint("case_id", "version", name="uq_report_case_version"),)


class ReportFinding(Base):
    __tablename__ = "report_findings"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    report_id: Mapped[str] = mapped_column(ForeignKey("reports.id", ondelete="CASCADE"), index=True)
    finding_id: Mapped[str | None] = mapped_column(ForeignKey("findings.id", ondelete="SET NULL"), nullable=True)
    statement: Mapped[str] = mapped_column(Text)
    evidence_reference_count: Mapped[int] = mapped_column(Integer, default=0)


class AuditEvent(Base):
    __tablename__ = "audit_events"
    __table_args__ = (Index("ix_audit_case_created", "case_id", "created_at"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    evidence_id: Mapped[str | None] = mapped_column(ForeignKey("evidence.id", ondelete="SET NULL"), nullable=True)
    actor_id: Mapped[str | None] = mapped_column(String(160), nullable=True)
    action: Mapped[str] = mapped_column(String(80))
    details: Mapped[dict] = mapped_column(JSON_VARIANT, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class EvaluationRun(Base):
    __tablename__ = "evaluation_runs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    ground_truth_version: Mapped[str] = mapped_column(String(120))
    entity_precision: Mapped[float | None] = mapped_column(Float, nullable=True)
    entity_recall: Mapped[float | None] = mapped_column(Float, nullable=True)
    entity_f1: Mapped[float | None] = mapped_column(Float, nullable=True)
    relationship_accuracy: Mapped[float | None] = mapped_column(Float, nullable=True)
    timeline_ordering_accuracy: Mapped[float | None] = mapped_column(Float, nullable=True)
    avg_processing_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    evidence_retrieval_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    report_traceability_pct: Mapped[float | None] = mapped_column(Float, nullable=True)
    details: Mapped[dict] = mapped_column(JSON_VARIANT, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
