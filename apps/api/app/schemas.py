from datetime import datetime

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
        if value not in {"NEW", "REVIEWED", "DISMISSED"}:
            raise ValueError("Finding status must be NEW, REVIEWED, or DISMISSED.")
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
