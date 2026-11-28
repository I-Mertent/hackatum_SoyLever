"""Pydantic models exchanged between the modules and the website.

Provisional: these will change once case generation (part 1) is designed.
"""

from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel, Field


class Sex(StrEnum):
    FEMALE = "female"
    MALE = "male"
    OTHER = "other"


class Vitals(BaseModel):
    heart_rate_bpm: int | None = None
    blood_pressure: str | None = None  # e.g. "138/86"
    temperature_c: float | None = None
    respiratory_rate: int | None = None
    spo2_percent: int | None = None


class PatientIntake(BaseModel):
    """What the student sees before the conversation starts.

    Must never contain the diagnosis or findings the student should elicit.
    """

    name: str
    age: int
    sex: Sex
    occupation: str | None = None
    reason_for_visit: str
    vitals: Vitals = Field(default_factory=Vitals)
    past_medical_history: list[str] = Field(default_factory=list)
    medications: list[str] = Field(default_factory=list)
    allergies: list[str] = Field(default_factory=list)


class Role(StrEnum):
    STUDENT = "student"
    PATIENT = "patient"


class ChatMessage(BaseModel):
    role: Role
    content: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class Notes(BaseModel):
    content: str = ""
    updated_at: datetime | None = None
