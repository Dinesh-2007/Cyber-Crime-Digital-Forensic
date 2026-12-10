"""Add Phase 1 dynamic schema discovery, field mapping, entity registry, and unified event tables."""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Session

from alembic import op
from app.services.seed_defaults import seed_default_entity_types

revision = "0002_phase1_schema_entities_events"
down_revision = "0001_initial"
branch_labels = None
depends_on = None

JSON_VARIANT = sa.JSON().with_variant(JSONB, "postgresql")


def _inspector(bind):
    return sa.inspect(bind)


def _create_table_if_missing(bind, table_name: str, *items) -> None:
    if table_name not in set(_inspector(bind).get_table_names()):
        op.create_table(table_name, *items)


def _create_index_if_missing(
    bind, index_name: str, table_name: str, columns: list[str], *, unique: bool = False
) -> None:
    existing = {idx["name"] for idx in _inspector(bind).get_indexes(table_name) if idx.get("name")}
    if index_name not in existing:
        op.create_index(index_name, table_name, columns, unique=unique)


def _add_column_if_missing(bind, table_name: str, column: sa.Column) -> None:
    existing = {col["name"] for col in _inspector(bind).get_columns(table_name)}
    if column.name not in existing:
        op.add_column(table_name, column)


def _drop_index_if_exists(bind, index_name: str, table_name: str) -> None:
    if table_name not in set(_inspector(bind).get_table_names()):
        return
    existing = {idx["name"] for idx in _inspector(bind).get_indexes(table_name) if idx.get("name")}
    if index_name in existing:
        op.drop_index(index_name, table_name=table_name)


def _drop_column_if_exists(bind, table_name: str, column_name: str) -> None:
    if table_name not in set(_inspector(bind).get_table_names()):
        return
    existing = {col["name"] for col in _inspector(bind).get_columns(table_name)}
    if column_name in existing:
        if bind.dialect.name == "sqlite":
            with op.batch_alter_table(table_name) as batch_op:
                batch_op.drop_column(column_name)
        else:
            op.drop_column(table_name, column_name)


def _drop_table_if_exists(bind, table_name: str) -> None:
    if table_name in set(_inspector(bind).get_table_names()):
        op.drop_table(table_name)


def upgrade() -> None:
    bind = op.get_bind()

    # 1. Create new tables idempotently (safe both when migrating from legacy 0001 and when 0001 created current models).
    _create_table_if_missing(
        bind,
        "evidence_schemas",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("case_id", sa.String(36), sa.ForeignKey("cases.id", ondelete="CASCADE"), nullable=False),
        sa.Column("evidence_id", sa.String(36), sa.ForeignKey("evidence.id", ondelete="CASCADE"), nullable=False),
        sa.Column("schema_fingerprint", sa.String(128), nullable=False),
        sa.Column("evidence_category", sa.String(64), nullable=False, server_default="UNKNOWN"),
        sa.Column("source_format", sa.String(32), nullable=False, server_default="UNKNOWN"),
        sa.Column("detected_encoding", sa.String(64), nullable=True),
        sa.Column("record_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("field_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("mapped_field_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("unmapped_field_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("ambiguous_field_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(32), nullable=False, server_default="DISCOVERED"),
        sa.Column("sample_records", JSON_VARIANT, nullable=False),
        sa.Column("timestamp_formats", JSON_VARIANT, nullable=False),
        sa.Column("schema_summary", JSON_VARIANT, nullable=False),
        sa.Column("discovered_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("evidence_id", name="uq_evidence_schema_evidence"),
    )
    _create_index_if_missing(bind, "ix_evidence_schemas_case_id", "evidence_schemas", ["case_id"])
    _create_index_if_missing(bind, "ix_evidence_schemas_evidence_id", "evidence_schemas", ["evidence_id"])
    _create_index_if_missing(bind, "ix_evidence_schemas_schema_fingerprint", "evidence_schemas", ["schema_fingerprint"])
    _create_index_if_missing(bind, "ix_evidence_schemas_evidence_category", "evidence_schemas", ["evidence_category"])
    _create_index_if_missing(bind, "ix_evidence_schemas_status", "evidence_schemas", ["status"])
    _create_index_if_missing(bind, "ix_evidence_schemas_case_evidence", "evidence_schemas", ["case_id", "evidence_id"])

    _create_table_if_missing(
        bind,
        "field_definitions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("case_id", sa.String(36), sa.ForeignKey("cases.id", ondelete="CASCADE"), nullable=False),
        sa.Column("evidence_id", sa.String(36), sa.ForeignKey("evidence.id", ondelete="CASCADE"), nullable=False),
        sa.Column("schema_id", sa.String(36), sa.ForeignKey("evidence_schemas.id", ondelete="CASCADE"), nullable=False),
        sa.Column("field_name", sa.String(255), nullable=False),
        sa.Column("field_path", sa.String(512), nullable=False),
        sa.Column("normalized_field_name", sa.String(255), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("source_kind", sa.String(32), nullable=False, server_default="COLUMN"),
        sa.Column("inferred_type", sa.String(32), nullable=False, server_default="STRING"),
        sa.Column("sample_values", JSON_VARIANT, nullable=False),
        sa.Column("missing_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("non_null_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("unique_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("detected_timestamp_format", sa.String(120), nullable=True),
        sa.Column("is_potential_identifier", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_timestamp_candidate", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_unknown_parameter", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("stats_json", JSON_VARIANT, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("schema_id", "field_path", name="uq_field_def_schema_path"),
    )
    _create_index_if_missing(bind, "ix_field_definitions_case_id", "field_definitions", ["case_id"])
    _create_index_if_missing(bind, "ix_field_definitions_evidence_id", "field_definitions", ["evidence_id"])
    _create_index_if_missing(bind, "ix_field_definitions_schema_id", "field_definitions", ["schema_id"])
    _create_index_if_missing(
        bind, "ix_field_definitions_normalized_field_name", "field_definitions", ["normalized_field_name"]
    )
    _create_index_if_missing(bind, "ix_field_defs_case_evidence", "field_definitions", ["case_id", "evidence_id"])

    _create_table_if_missing(
        bind,
        "mapping_templates",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("case_id", sa.String(36), sa.ForeignKey("cases.id", ondelete="SET NULL"), nullable=True),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("evidence_category", sa.String(64), nullable=True),
        sa.Column("schema_fingerprint", sa.String(128), nullable=True),
        sa.Column("source_format", sa.String(32), nullable=True),
        sa.Column("mappings_json", JSON_VARIANT, nullable=False),
        sa.Column("created_by", sa.String(160), nullable=False, server_default="investigator@cybertrace.ai"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("usage_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("case_id", "name", name="uq_mapping_template_case_name"),
    )
    _create_index_if_missing(bind, "ix_mapping_templates_case_id", "mapping_templates", ["case_id"])
    _create_index_if_missing(bind, "ix_mapping_templates_name", "mapping_templates", ["name"])
    _create_index_if_missing(bind, "ix_mapping_templates_evidence_category", "mapping_templates", ["evidence_category"])
    _create_index_if_missing(bind, "ix_mapping_templates_schema_fingerprint", "mapping_templates", ["schema_fingerprint"])

    _create_table_if_missing(
        bind,
        "field_mappings",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("case_id", sa.String(36), sa.ForeignKey("cases.id", ondelete="CASCADE"), nullable=False),
        sa.Column("evidence_id", sa.String(36), sa.ForeignKey("evidence.id", ondelete="CASCADE"), nullable=False),
        sa.Column("schema_id", sa.String(36), sa.ForeignKey("evidence_schemas.id", ondelete="CASCADE"), nullable=False),
        sa.Column("field_definition_id", sa.String(36), sa.ForeignKey("field_definitions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source_field_name", sa.String(255), nullable=False),
        sa.Column("source_field_path", sa.String(512), nullable=False),
        sa.Column("suggested_canonical_field", sa.String(120), nullable=True),
        sa.Column("canonical_field", sa.String(120), nullable=True),
        sa.Column("entity_type_code", sa.String(64), nullable=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="PENDING_REVIEW"),
        sa.Column("confidence", sa.Float(), nullable=False, server_default="0"),
        sa.Column("match_method", sa.String(40), nullable=False, server_default="UNMAPPED"),
        sa.Column("is_ambiguous", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("ambiguity_reason", sa.Text(), nullable=True),
        sa.Column("candidate_mappings", JSON_VARIANT, nullable=False),
        sa.Column("is_locked", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("template_id", sa.String(36), sa.ForeignKey("mapping_templates.id", ondelete="SET NULL"), nullable=True),
        sa.Column("reviewed_by", sa.String(160), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("metadata_json", JSON_VARIANT, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("evidence_id", "source_field_path", name="uq_field_mapping_evidence_path"),
    )
    _create_index_if_missing(bind, "ix_field_mappings_case_id", "field_mappings", ["case_id"])
    _create_index_if_missing(bind, "ix_field_mappings_evidence_id", "field_mappings", ["evidence_id"])
    _create_index_if_missing(bind, "ix_field_mappings_schema_id", "field_mappings", ["schema_id"])
    _create_index_if_missing(bind, "ix_field_mappings_field_definition_id", "field_mappings", ["field_definition_id"])
    _create_index_if_missing(bind, "ix_field_mappings_canonical_field", "field_mappings", ["canonical_field"])
    _create_index_if_missing(bind, "ix_field_mappings_status", "field_mappings", ["status"])
    _create_index_if_missing(bind, "ix_field_mappings_is_ambiguous", "field_mappings", ["is_ambiguous"])
    _create_index_if_missing(bind, "ix_field_mappings_case_status", "field_mappings", ["case_id", "status"])

    _create_table_if_missing(
        bind,
        "entity_types",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("code", sa.String(64), nullable=False, unique=True),
        sa.Column("display_name", sa.String(120), nullable=False),
        sa.Column("category", sa.String(64), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("is_builtin", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("case_id", sa.String(36), sa.ForeignKey("cases.id", ondelete="CASCADE"), nullable=True),
        sa.Column("normalizer_key", sa.String(64), nullable=True),
        sa.Column("default_canonical_field", sa.String(120), nullable=True),
        sa.Column("validation_pattern", sa.String(512), nullable=True),
        sa.Column("metadata_json", JSON_VARIANT, nullable=False),
        sa.Column("created_by", sa.String(160), nullable=False, server_default="system"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    _create_index_if_missing(bind, "ix_entity_types_code", "entity_types", ["code"], unique=True)
    _create_index_if_missing(bind, "ix_entity_types_category", "entity_types", ["category"])
    _create_index_if_missing(bind, "ix_entity_types_case_id", "entity_types", ["case_id"])

    _create_table_if_missing(
        bind,
        "entity_attributes",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("case_id", sa.String(36), sa.ForeignKey("cases.id", ondelete="CASCADE"), nullable=False),
        sa.Column("entity_id", sa.String(36), sa.ForeignKey("canonical_entities.id", ondelete="CASCADE"), nullable=False),
        sa.Column("evidence_id", sa.String(36), sa.ForeignKey("evidence.id", ondelete="CASCADE"), nullable=True),
        sa.Column("chunk_id", sa.String(36), sa.ForeignKey("evidence_chunks.id", ondelete="CASCADE"), nullable=True),
        sa.Column("attribute_name", sa.String(255), nullable=False),
        sa.Column("attribute_value", sa.Text(), nullable=True),
        sa.Column("value_json", JSON_VARIANT, nullable=True),
        sa.Column("value_type", sa.String(32), nullable=False, server_default="STRING"),
        sa.Column("source_field_path", sa.String(512), nullable=True),
        sa.Column("is_unknown_field", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("entity_id", "evidence_id", "chunk_id", "attribute_name", name="uq_entity_attr_source"),
    )
    _create_index_if_missing(bind, "ix_entity_attributes_case_id", "entity_attributes", ["case_id"])
    _create_index_if_missing(bind, "ix_entity_attributes_entity_id", "entity_attributes", ["entity_id"])
    _create_index_if_missing(bind, "ix_entity_attributes_evidence_id", "entity_attributes", ["evidence_id"])
    _create_index_if_missing(bind, "ix_entity_attributes_attribute_name", "entity_attributes", ["attribute_name"])
    _create_index_if_missing(
        bind, "ix_entity_attrs_case_entity_name", "entity_attributes", ["case_id", "entity_id", "attribute_name"]
    )

    _create_table_if_missing(
        bind,
        "identity_aliases",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("case_id", sa.String(36), sa.ForeignKey("cases.id", ondelete="CASCADE"), nullable=False),
        sa.Column("primary_entity_id", sa.String(36), sa.ForeignKey("canonical_entities.id", ondelete="CASCADE"), nullable=False),
        sa.Column("alias_entity_id", sa.String(36), sa.ForeignKey("canonical_entities.id", ondelete="SET NULL"), nullable=True),
        sa.Column("alias_type", sa.String(64), nullable=False, server_default="ALIAS"),
        sa.Column("alias_value", sa.String(1024), nullable=False),
        sa.Column("canonical_alias_value", sa.String(1024), nullable=False),
        sa.Column("verification_status", sa.String(32), nullable=False, server_default="UNVERIFIED"),
        sa.Column("confidence", sa.Float(), nullable=False, server_default="0"),
        sa.Column("link_basis", sa.String(120), nullable=False, server_default="MANUAL"),
        sa.Column("explanation", sa.Text(), nullable=False, server_default=""),
        sa.Column("evidence_id", sa.String(36), sa.ForeignKey("evidence.id", ondelete="SET NULL"), nullable=True),
        sa.Column("chunk_id", sa.String(36), sa.ForeignKey("evidence_chunks.id", ondelete="SET NULL"), nullable=True),
        sa.Column("verified_by", sa.String(160), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("metadata_json", JSON_VARIANT, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "case_id", "primary_entity_id", "alias_type", "canonical_alias_value", name="uq_identity_alias_case_primary_value"
        ),
    )
    _create_index_if_missing(bind, "ix_identity_aliases_case_id", "identity_aliases", ["case_id"])
    _create_index_if_missing(bind, "ix_identity_aliases_primary_entity_id", "identity_aliases", ["primary_entity_id"])
    _create_index_if_missing(bind, "ix_identity_aliases_alias_entity_id", "identity_aliases", ["alias_entity_id"])
    _create_index_if_missing(bind, "ix_identity_aliases_alias_value", "identity_aliases", ["alias_value"])
    _create_index_if_missing(bind, "ix_identity_aliases_canonical_alias_value", "identity_aliases", ["canonical_alias_value"])
    _create_index_if_missing(bind, "ix_identity_aliases_verification_status", "identity_aliases", ["verification_status"])

    _create_table_if_missing(
        bind,
        "investigation_events",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("case_id", sa.String(36), sa.ForeignKey("cases.id", ondelete="CASCADE"), nullable=False),
        sa.Column("evidence_id", sa.String(36), sa.ForeignKey("evidence.id", ondelete="CASCADE"), nullable=False),
        sa.Column("chunk_id", sa.String(36), sa.ForeignKey("evidence_chunks.id", ondelete="CASCADE"), nullable=True),
        sa.Column("legacy_event_id", sa.String(36), sa.ForeignKey("events.id", ondelete="SET NULL"), nullable=True),
        sa.Column("event_fingerprint", sa.String(128), nullable=False),
        sa.Column("event_type", sa.String(80), nullable=False, server_default="GENERIC_EVENT"),
        sa.Column("event_category", sa.String(64), nullable=False, server_default="GENERAL"),
        sa.Column("title", sa.String(240), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("status", sa.String(64), nullable=True),
        sa.Column("amount", sa.Float(), nullable=True),
        sa.Column("currency", sa.String(16), nullable=True),
        sa.Column("message_content", sa.Text(), nullable=True),
        sa.Column("actor_entity_id", sa.String(36), sa.ForeignKey("canonical_entities.id", ondelete="SET NULL"), nullable=True),
        sa.Column("target_entity_id", sa.String(36), sa.ForeignKey("canonical_entities.id", ondelete="SET NULL"), nullable=True),
        sa.Column("actor_label", sa.String(512), nullable=True),
        sa.Column("target_label", sa.String(512), nullable=True),
        sa.Column("start_timestamp", sa.DateTime(timezone=True), nullable=True),
        sa.Column("end_timestamp", sa.DateTime(timezone=True), nullable=True),
        sa.Column("duration_seconds", sa.Float(), nullable=True),
        sa.Column("original_timezone", sa.String(64), nullable=True),
        sa.Column("timestamp_raw", sa.String(120), nullable=True),
        sa.Column("timestamp_precision", sa.String(24), nullable=False, server_default="UNKNOWN"),
        sa.Column("location_entity_id", sa.String(36), sa.ForeignKey("canonical_entities.id", ondelete="SET NULL"), nullable=True),
        sa.Column("location_label", sa.String(512), nullable=True),
        sa.Column("latitude", sa.Float(), nullable=True),
        sa.Column("longitude", sa.Float(), nullable=True),
        sa.Column("communication_channel", sa.String(120), nullable=True),
        sa.Column("protocol", sa.String(64), nullable=True),
        sa.Column("classification", sa.String(24), nullable=False, server_default="OBSERVED"),
        sa.Column("verification_status", sa.String(32), nullable=False, server_default="UNVERIFIED"),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("source_reference", sa.String(255), nullable=False, server_default=""),
        sa.Column("evidence_references", JSON_VARIANT, nullable=False),
        sa.Column("attributes", JSON_VARIANT, nullable=False),
        sa.Column("unknown_fields", JSON_VARIANT, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("case_id", "evidence_id", "event_fingerprint", name="uq_investigation_event_fingerprint"),
    )
    _create_index_if_missing(bind, "ix_investigation_events_case_id", "investigation_events", ["case_id"])
    _create_index_if_missing(bind, "ix_investigation_events_evidence_id", "investigation_events", ["evidence_id"])
    _create_index_if_missing(bind, "ix_investigation_events_chunk_id", "investigation_events", ["chunk_id"])
    _create_index_if_missing(bind, "ix_investigation_events_event_fingerprint", "investigation_events", ["event_fingerprint"])
    _create_index_if_missing(bind, "ix_investigation_events_event_type", "investigation_events", ["event_type"])
    _create_index_if_missing(bind, "ix_investigation_events_event_category", "investigation_events", ["event_category"])
    _create_index_if_missing(bind, "ix_investigation_events_actor_entity_id", "investigation_events", ["actor_entity_id"])
    _create_index_if_missing(bind, "ix_investigation_events_target_entity_id", "investigation_events", ["target_entity_id"])
    _create_index_if_missing(bind, "ix_investigation_events_start_timestamp", "investigation_events", ["start_timestamp"])
    _create_index_if_missing(bind, "ix_investigation_events_classification", "investigation_events", ["classification"])
    _create_index_if_missing(
        bind, "ix_investigation_events_verification_status", "investigation_events", ["verification_status"]
    )
    _create_index_if_missing(bind, "ix_inv_events_case_time", "investigation_events", ["case_id", "start_timestamp"])
    _create_index_if_missing(bind, "ix_inv_events_case_type", "investigation_events", ["case_id", "event_type"])

    _create_table_if_missing(
        bind,
        "event_participants",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("case_id", sa.String(36), sa.ForeignKey("cases.id", ondelete="CASCADE"), nullable=False),
        sa.Column("event_id", sa.String(36), sa.ForeignKey("investigation_events.id", ondelete="CASCADE"), nullable=False),
        sa.Column("entity_id", sa.String(36), sa.ForeignKey("canonical_entities.id", ondelete="CASCADE"), nullable=True),
        sa.Column("role", sa.String(64), nullable=False, server_default="PARTICIPANT"),
        sa.Column("participant_label", sa.String(512), nullable=False, server_default=""),
        sa.Column("entity_type", sa.String(64), nullable=True),
        sa.Column("source_field", sa.String(255), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("attributes", JSON_VARIANT, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("event_id", "entity_id", "role", name="uq_event_participant_role"),
    )
    _create_index_if_missing(bind, "ix_event_participants_case_id", "event_participants", ["case_id"])
    _create_index_if_missing(bind, "ix_event_participants_event_id", "event_participants", ["event_id"])
    _create_index_if_missing(bind, "ix_event_participants_entity_id", "event_participants", ["entity_id"])
    _create_index_if_missing(bind, "ix_event_participants_role", "event_participants", ["role"])

    # 2. Extend existing tables idempotently (SQLite + PostgreSQL compatible).
    _add_column_if_missing(bind, "evidence", sa.Column("evidence_category", sa.String(64), nullable=True))
    _add_column_if_missing(bind, "evidence", sa.Column("detected_encoding", sa.String(64), nullable=True))
    _add_column_if_missing(bind, "evidence", sa.Column("schema_status", sa.String(32), nullable=True))
    _add_column_if_missing(bind, "evidence", sa.Column("ocr_status", sa.String(32), nullable=True))
    _add_column_if_missing(bind, "evidence", sa.Column("metadata", JSON_VARIANT, nullable=True))
    _create_index_if_missing(bind, "ix_evidence_evidence_category", "evidence", ["evidence_category"])

    _add_column_if_missing(bind, "evidence_chunks", sa.Column("raw_record", JSON_VARIANT, nullable=True))

    if bind.dialect.name == "postgresql":
        ce_cols = {col["name"]: col for col in _inspector(bind).get_columns("canonical_entities")}
        entity_type_col = ce_cols.get("entity_type")
        if entity_type_col is not None and getattr(entity_type_col["type"], "length", None) != 64:
            op.alter_column(
                "canonical_entities",
                "entity_type",
                existing_type=sa.String(32),
                type_=sa.String(64),
                existing_nullable=False,
            )
        _add_column_if_missing(
            bind,
            "canonical_entities",
            sa.Column("entity_type_id", sa.String(36), sa.ForeignKey("entity_types.id", ondelete="SET NULL"), nullable=True),
        )
    else:
        _add_column_if_missing(bind, "canonical_entities", sa.Column("entity_type_id", sa.String(36), nullable=True))
    _add_column_if_missing(bind, "canonical_entities", sa.Column("category", sa.String(64), nullable=True))
    _add_column_if_missing(bind, "canonical_entities", sa.Column("confidence", sa.Float(), nullable=True))
    _add_column_if_missing(
        bind, "canonical_entities", sa.Column("is_verified", sa.Boolean(), nullable=False, server_default=sa.false())
    )
    _add_column_if_missing(bind, "canonical_entities", sa.Column("attributes_summary", JSON_VARIANT, nullable=True))
    _add_column_if_missing(bind, "canonical_entities", sa.Column("metadata", JSON_VARIANT, nullable=True))
    _add_column_if_missing(bind, "canonical_entities", sa.Column("created_at", sa.DateTime(timezone=True), nullable=True))
    _add_column_if_missing(bind, "canonical_entities", sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True))
    _create_index_if_missing(bind, "ix_canonical_entities_entity_type_id", "canonical_entities", ["entity_type_id"])
    _create_index_if_missing(bind, "ix_canonical_entities_category", "canonical_entities", ["category"])

    _add_column_if_missing(bind, "entity_occurrences", sa.Column("entity_type", sa.String(64), nullable=True))
    _add_column_if_missing(bind, "entity_occurrences", sa.Column("field_name", sa.String(255), nullable=True))
    _add_column_if_missing(bind, "entity_occurrences", sa.Column("canonical_field", sa.String(120), nullable=True))
    _add_column_if_missing(bind, "entity_occurrences", sa.Column("source_record_id", sa.String(255), nullable=True))
    _add_column_if_missing(bind, "entity_occurrences", sa.Column("metadata", JSON_VARIANT, nullable=True))
    _create_index_if_missing(bind, "ix_occurrences_evidence_chunk", "entity_occurrences", ["evidence_id", "chunk_id"])

    _add_column_if_missing(bind, "relationships", sa.Column("support_count", sa.Integer(), nullable=True, server_default="1"))
    if bind.dialect.name == "postgresql":
        _add_column_if_missing(
            bind,
            "relationships",
            sa.Column("evidence_id", sa.String(36), sa.ForeignKey("evidence.id", ondelete="SET NULL"), nullable=True),
        )
    else:
        _add_column_if_missing(bind, "relationships", sa.Column("evidence_id", sa.String(36), nullable=True))
    _add_column_if_missing(bind, "relationships", sa.Column("attributes", JSON_VARIANT, nullable=True))
    _add_column_if_missing(bind, "relationships", sa.Column("created_at", sa.DateTime(timezone=True), nullable=True))
    _add_column_if_missing(bind, "relationships", sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True))

    if bind.dialect.name == "postgresql":
        _add_column_if_missing(
            bind,
            "relationship_support",
            sa.Column("event_id", sa.String(36), sa.ForeignKey("investigation_events.id", ondelete="SET NULL"), nullable=True),
        )
    else:
        _add_column_if_missing(bind, "relationship_support", sa.Column("event_id", sa.String(36), nullable=True))
    _add_column_if_missing(bind, "relationship_support", sa.Column("confidence", sa.Float(), nullable=True))
    _add_column_if_missing(bind, "relationship_support", sa.Column("metadata", JSON_VARIANT, nullable=True))
    _add_column_if_missing(bind, "relationship_support", sa.Column("created_at", sa.DateTime(timezone=True), nullable=True))
    _create_index_if_missing(bind, "ix_relationship_support_event_id", "relationship_support", ["event_id"])

    # 3. Seed built-in EntityType definitions idempotently.
    session = Session(bind=bind)
    seed_default_entity_types(session)


def downgrade() -> None:
    bind = op.get_bind()

    _drop_index_if_exists(bind, "ix_relationship_support_event_id", "relationship_support")
    _drop_column_if_exists(bind, "relationship_support", "created_at")
    _drop_column_if_exists(bind, "relationship_support", "metadata")
    _drop_column_if_exists(bind, "relationship_support", "confidence")
    _drop_column_if_exists(bind, "relationship_support", "event_id")

    _drop_column_if_exists(bind, "relationships", "updated_at")
    _drop_column_if_exists(bind, "relationships", "created_at")
    _drop_column_if_exists(bind, "relationships", "attributes")
    _drop_column_if_exists(bind, "relationships", "evidence_id")
    _drop_column_if_exists(bind, "relationships", "support_count")

    _drop_index_if_exists(bind, "ix_occurrences_evidence_chunk", "entity_occurrences")
    _drop_column_if_exists(bind, "entity_occurrences", "metadata")
    _drop_column_if_exists(bind, "entity_occurrences", "source_record_id")
    _drop_column_if_exists(bind, "entity_occurrences", "canonical_field")
    _drop_column_if_exists(bind, "entity_occurrences", "field_name")
    _drop_column_if_exists(bind, "entity_occurrences", "entity_type")

    _drop_index_if_exists(bind, "ix_canonical_entities_category", "canonical_entities")
    _drop_index_if_exists(bind, "ix_canonical_entities_entity_type_id", "canonical_entities")
    _drop_column_if_exists(bind, "canonical_entities", "updated_at")
    _drop_column_if_exists(bind, "canonical_entities", "created_at")
    _drop_column_if_exists(bind, "canonical_entities", "metadata")
    _drop_column_if_exists(bind, "canonical_entities", "attributes_summary")
    _drop_column_if_exists(bind, "canonical_entities", "is_verified")
    _drop_column_if_exists(bind, "canonical_entities", "confidence")
    _drop_column_if_exists(bind, "canonical_entities", "category")
    _drop_column_if_exists(bind, "canonical_entities", "entity_type_id")
    if bind.dialect.name == "postgresql":
        op.alter_column(
            "canonical_entities",
            "entity_type",
            existing_type=sa.String(64),
            type_=sa.String(32),
            existing_nullable=False,
        )

    _drop_column_if_exists(bind, "evidence_chunks", "raw_record")

    _drop_index_if_exists(bind, "ix_evidence_evidence_category", "evidence")
    _drop_column_if_exists(bind, "evidence", "metadata")
    _drop_column_if_exists(bind, "evidence", "ocr_status")
    _drop_column_if_exists(bind, "evidence", "schema_status")
    _drop_column_if_exists(bind, "evidence", "detected_encoding")
    _drop_column_if_exists(bind, "evidence", "evidence_category")

    _drop_table_if_exists(bind, "event_participants")
    _drop_table_if_exists(bind, "investigation_events")
    _drop_table_if_exists(bind, "identity_aliases")
    _drop_table_if_exists(bind, "entity_attributes")
    _drop_table_if_exists(bind, "entity_types")
    _drop_table_if_exists(bind, "field_mappings")
    _drop_table_if_exists(bind, "mapping_templates")
    _drop_table_if_exists(bind, "field_definitions")
    _drop_table_if_exists(bind, "evidence_schemas")
