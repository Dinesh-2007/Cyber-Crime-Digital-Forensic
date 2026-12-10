from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class LoginRequest(BaseModel):
    email: str
    password: str


class CaseCreate(BaseModel):
    title: str = Field(min_length=3, max_length=240)
    description: str = Field(default="", max_length=12000)
    incident_type: str = Field(min_length=2, max_length=80)
    priority: str = "MEDIUM"
    occurred_at: datetime | None = None
    investigator: str = Field(default="Investigator", max_length=160)

    @field_validator("title")
    @classmethod
    def valid_title(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("Title must be at least 3 characters.")
        return cleaned

    @field_validator("incident_type")
    @classmethod
    def valid_incident_type(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Incident type must be at least 2 characters.")
        return cleaned

    @field_validator("priority")
    @classmethod
    def valid_priority(cls, value: str) -> str:
        value = value.upper()
        if value not in {"LOW", "MEDIUM", "HIGH", "CRITICAL"}:
            raise ValueError("Priority must be LOW, MEDIUM, HIGH, or CRITICAL.")
        return value


class CaseUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=240)
    description: str | None = Field(default=None, max_length=12000)
    incident_type: str | None = Field(default=None, min_length=2, max_length=80)
    priority: str | None = None
    status: str | None = None
    occurred_at: datetime | None = None
    investigator: str | None = Field(default=None, max_length=160)

    @field_validator("title")
    @classmethod
    def valid_title(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("Title must be at least 3 characters.")
        return cleaned

    @field_validator("incident_type")
    @classmethod
    def valid_incident_type(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Incident type must be at least 2 characters.")
        return cleaned

    @field_validator("priority")
    @classmethod
    def valid_priority(cls, value: str | None) -> str | None:
        if value is None:
            return value
        value = value.upper()
        if value not in {"LOW", "MEDIUM", "HIGH", "CRITICAL"}:
            raise ValueError("Priority must be LOW, MEDIUM, HIGH, or CRITICAL.")
        return value

    @field_validator("status")
    @classmethod
    def valid_status(cls, value: str | None) -> str | None:
        if value is None:
            return value
        value = value.upper()
        if value not in {"OPEN", "PROCESSING", "REVIEW", "CLOSED"}:
            raise ValueError("Status must be OPEN, PROCESSING, REVIEW, or CLOSED.")
        return value


class FindingReview(BaseModel):
    status: str

    @field_validator("status")
    @classmethod
    def valid_status(cls, value: str) -> str:
        value = value.upper()
        if value not in {"NEW", "OPEN", "REVIEWED", "CONFIRMED", "DISMISSED"}:
            raise ValueError("Finding status must be NEW, OPEN, REVIEWED, CONFIRMED, or DISMISSED.")
        return value


class EvaluationRequest(BaseModel):
    ground_truth_version: str | None = None


class PaginationMeta(BaseModel):
    page: int
    page_size: int
    total: int


class CaseRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    case_number: str
    title: str
    description: str
    incident_type: str
    status: str
    priority: str
    occurred_at: datetime | None
    investigator: str
    created_at: datetime
    updated_at: datetime


class FieldMappingActionItem(BaseModel):
    mapping_id: str | None = None
    source_field_path: str | None = None
    source_field_name: str | None = None
    action: str | None = None
    status: str | None = None
    canonical_field: str | None = None
    entity_type_code: str | None = None
    is_locked: bool | None = None
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("action")
    @classmethod
    def valid_action(cls, value: str | None) -> str | None:
        if value is None:
            return value
        cleaned = value.strip().upper()
        if cleaned not in {"APPROVE", "CONFIRM", "OVERRIDE", "REJECT", "RESET"}:
            raise ValueError("Action must be APPROVE, CONFIRM, OVERRIDE, REJECT, or RESET.")
        return cleaned

    @field_validator("status")
    @classmethod
    def valid_status(cls, value: str | None) -> str | None:
        if value is None:
            return value
        cleaned = value.strip().upper()
        if cleaned not in {"APPROVED", "CONFIRMED", "OVERRIDDEN", "REJECTED", "PENDING_REVIEW", "SUGGESTED", "UNMAPPED"}:
            raise ValueError("Invalid mapping status.")
        return cleaned


class FieldMappingUpdateRequest(BaseModel):
    mappings: list[FieldMappingActionItem] | None = None
    mapping_id: str | None = None
    source_field_path: str | None = None
    source_field_name: str | None = None
    action: str | None = None
    status: str | None = None
    canonical_field: str | None = None
    entity_type_code: str | None = None
    is_locked: bool | None = None
    notes: str | None = Field(default=None, max_length=2000)
    remap: bool = True

    @field_validator("action")
    @classmethod
    def valid_action(cls, value: str | None) -> str | None:
        if value is None:
            return value
        cleaned = value.strip().upper()
        if cleaned not in {"APPROVE", "CONFIRM", "OVERRIDE", "REJECT", "RESET"}:
            raise ValueError("Action must be APPROVE, CONFIRM, OVERRIDE, REJECT, or RESET.")
        return cleaned

    @field_validator("status")
    @classmethod
    def valid_status(cls, value: str | None) -> str | None:
        if value is None:
            return value
        cleaned = value.strip().upper()
        if cleaned not in {"APPROVED", "CONFIRMED", "OVERRIDDEN", "REJECTED", "PENDING_REVIEW", "SUGGESTED", "UNMAPPED"}:
            raise ValueError("Invalid mapping status.")
        return cleaned


class MappingTemplateCreate(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    description: str = Field(default="", max_length=2000)
    case_id: str | None = None
    is_global: bool = False
    evidence_id: str | None = None
    source_evidence_id: str | None = None
    evidence_category: str | None = Field(default=None, max_length=64)
    schema_fingerprint: str | None = Field(default=None, max_length=128)
    source_format: str | None = Field(default=None, max_length=32)
    mappings: dict[str, Any] | list[dict[str, Any]] | None = None

    @field_validator("name")
    @classmethod
    def valid_name(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Template name must be at least 2 characters.")
        return cleaned


class ApplyMappingTemplateRequest(BaseModel):
    template_id: str | None = None
    evidence_id: str | None = None
    overwrite_locked: bool = False
    remap: bool = True


class ReprocessRequest(BaseModel):
    preserve_confirmed_mappings: bool = True
    template_id: str | None = None


class RemapRequest(BaseModel):
    template_id: str | None = None


class EntityTypeCreate(BaseModel):
    code: str = Field(min_length=2, max_length=64)
    display_name: str | None = Field(default=None, max_length=120)
    category: str = Field(default="Custom", max_length=64)
    description: str = Field(default="", max_length=2000)
    case_id: str | None = None
    normalizer_key: str | None = Field(default="namespaced_id", max_length=64)
    default_canonical_field: str | None = Field(default=None, max_length=120)
    validation_pattern: str | None = Field(default=None, max_length=512)

    @field_validator("code")
    @classmethod
    def valid_code(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Entity type code must be at least 2 characters.")
        return cleaned


class IdentityAliasCreate(BaseModel):
    primary_entity_id: str
    alias_entity_id: str | None = None
    alias_type: str = Field(default="ALIAS", max_length=64)
    alias_value: str = Field(min_length=1, max_length=1024)
    link_basis: str = Field(default="MANUAL", max_length=120)
    explanation: str = Field(default="", max_length=2000)
    verification_status: str = Field(default="UNVERIFIED", max_length=32)
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    evidence_id: str | None = None
    chunk_id: str | None = None

    @field_validator("verification_status")
    @classmethod
    def valid_verification_status(cls, value: str) -> str:
        cleaned = value.strip().upper()
        if cleaned not in {"VERIFIED", "UNVERIFIED", "REJECTED"}:
            raise ValueError("Verification status must be VERIFIED, UNVERIFIED, or REJECTED.")
        return cleaned


class IdentityAliasVerify(BaseModel):
    verification_status: str
    explanation: str | None = Field(default=None, max_length=2000)

    @field_validator("verification_status")
    @classmethod
    def valid_verification_status(cls, value: str) -> str:
        cleaned = value.strip().upper()
        if cleaned not in {"VERIFIED", "UNVERIFIED", "REJECTED"}:
            raise ValueError("Verification status must be VERIFIED, UNVERIFIED, or REJECTED.")
        return cleaned


class VirusTotalCheckRequest(BaseModel):
    submit_if_missing: bool = False


class RiskRecalculateRequest(BaseModel):
    use_gemini: bool = True
