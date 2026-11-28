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


class VitalKind(StrEnum):
    """The vitals a student can check during the visit, one at a time."""

    HEART_RATE = "heart_rate"
    BLOOD_PRESSURE = "blood_pressure"
    TEMPERATURE = "temperature"
    RESPIRATORY_RATE = "respiratory_rate"
    SPO2 = "spo2"


VITAL_NAMES: dict[VitalKind, str] = {
    VitalKind.HEART_RATE: "Heart rate",
    VitalKind.BLOOD_PRESSURE: "Blood pressure",
    VitalKind.TEMPERATURE: "Body temperature",
    VitalKind.RESPIRATORY_RATE: "Respiratory rate",
    VitalKind.SPO2: "Oxygen saturation in Arterial blood",
}
"""``Measurement.name`` of each vital in ``Case.findings.vitals``."""


class VitalCheck(BaseModel):
    """A vital the student checked. ``value`` is None if it was not measured on the
    visit day (older check-up values do not count)."""

    kind: VitalKind
    value: str | None
    unit: str | None = None
    checked_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class PatientIntake(BaseModel):
    """What the student sees before the conversation starts.

    Must never contain the diagnosis or findings the student should elicit. Vitals
    are checked one by one (``VitalCheck``); history is asked about in the chat.
    """

    name: str
    age: int
    sex: Sex
    occupation: str | None = None
    reason_for_visit: str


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
