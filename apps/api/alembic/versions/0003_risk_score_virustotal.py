"""Add Case risk scoring and Evidence risk + VirusTotal malware check columns."""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "0003_risk_score_virustotal"
down_revision = "0002_phase1_schema_entities_events"
branch_labels = None
depends_on = None

JSON_VARIANT = sa.JSON().with_variant(JSONB, "postgresql")


def _inspector(bind):
    return sa.inspect(bind)


def _add_column_if_missing(bind, table_name: str, column: sa.Column) -> None:
    existing = {col["name"] for col in _inspector(bind).get_columns(table_name)}
    if column.name not in existing:
        op.add_column(table_name, column)


def _create_index_if_missing(
    bind, index_name: str, table_name: str, columns: list[str], *, unique: bool = False
) -> None:
    existing = {idx["name"] for idx in _inspector(bind).get_indexes(table_name) if idx.get("name")}
    if index_name not in existing:
        op.create_index(index_name, table_name, columns, unique=unique)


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


def upgrade() -> None:
    bind = op.get_bind()

    # Case risk scoring columns
    _add_column_if_missing(bind, "cases", sa.Column("risk_score", sa.Integer(), nullable=False, server_default="0"))
    _add_column_if_missing(bind, "cases", sa.Column("risk_level", sa.String(16), nullable=False, server_default="LOW"))
    _add_column_if_missing(
        bind, "cases", sa.Column("risk_breakdown", JSON_VARIANT, nullable=False, server_default=sa.text("'{}'"))
    )
    _add_column_if_missing(bind, "cases", sa.Column("risk_updated_at", sa.DateTime(timezone=True), nullable=True))
    _create_index_if_missing(bind, "ix_cases_risk_level", "cases", ["risk_level"])

    # Evidence risk scoring & VirusTotal columns
    _add_column_if_missing(bind, "evidence", sa.Column("risk_score", sa.Integer(), nullable=False, server_default="0"))
    _add_column_if_missing(bind, "evidence", sa.Column("risk_level", sa.String(16), nullable=False, server_default="LOW"))
    _add_column_if_missing(
        bind, "evidence", sa.Column("risk_factors", JSON_VARIANT, nullable=False, server_default=sa.text("'[]'"))
    )
    _add_column_if_missing(
        bind, "evidence", sa.Column("vt_status", sa.String(32), nullable=False, server_default="NOT_CHECKED")
    )
    _add_column_if_missing(bind, "evidence", sa.Column("vt_malicious_count", sa.Integer(), nullable=False, server_default="0"))
    _add_column_if_missing(bind, "evidence", sa.Column("vt_suspicious_count", sa.Integer(), nullable=False, server_default="0"))
    _add_column_if_missing(bind, "evidence", sa.Column("vt_harmless_count", sa.Integer(), nullable=False, server_default="0"))
    _add_column_if_missing(bind, "evidence", sa.Column("vt_undetected_count", sa.Integer(), nullable=False, server_default="0"))
    _add_column_if_missing(bind, "evidence", sa.Column("vt_report", JSON_VARIANT, nullable=False, server_default=sa.text("'{}'")))
    _add_column_if_missing(bind, "evidence", sa.Column("vt_checked_at", sa.DateTime(timezone=True), nullable=True))
    _create_index_if_missing(bind, "ix_evidence_risk_level", "evidence", ["risk_level"])
    _create_index_if_missing(bind, "ix_evidence_vt_status", "evidence", ["vt_status"])


def downgrade() -> None:
    bind = op.get_bind()

    _drop_index_if_exists(bind, "ix_evidence_vt_status", "evidence")
    _drop_index_if_exists(bind, "ix_evidence_risk_level", "evidence")
    _drop_column_if_exists(bind, "evidence", "vt_checked_at")
    _drop_column_if_exists(bind, "evidence", "vt_report")
    _drop_column_if_exists(bind, "evidence", "vt_undetected_count")
    _drop_column_if_exists(bind, "evidence", "vt_harmless_count")
    _drop_column_if_exists(bind, "evidence", "vt_suspicious_count")
    _drop_column_if_exists(bind, "evidence", "vt_malicious_count")
    _drop_column_if_exists(bind, "evidence", "vt_status")
    _drop_column_if_exists(bind, "evidence", "risk_factors")
    _drop_column_if_exists(bind, "evidence", "risk_level")
    _drop_column_if_exists(bind, "evidence", "risk_score")

    _drop_index_if_exists(bind, "ix_cases_risk_level", "cases")
    _drop_column_if_exists(bind, "cases", "risk_updated_at")
    _drop_column_if_exists(bind, "cases", "risk_breakdown")
    _drop_column_if_exists(bind, "cases", "risk_level")
    _drop_column_if_exists(bind, "cases", "risk_score")
