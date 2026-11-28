"""Ground-truth patient case produced by case_generation (part 1).

Everything later modules build on (actor briefing, grading) comes from here. This is
the full truth about the patient on the day of the visit: it contains diagnoses,
codes and sensitive findings and must **never** be sent to the frontend as is.
"""

from datetime import date
from enum import StrEnum

from pydantic import BaseModel, Field

from shared.models import Sex


class Symptom(BaseModel):
    name: str
    severity: int | None = None
    """0-100 as simulated by Synthea; None if Synthea only recorded presence."""


class Illness(BaseModel):
    name: str
    snomed_code: str
    onset: date
    symptoms: list[Symptom] = Field(default_factory=list)


class PastCondition(BaseModel):
    name: str
    onset: date
    end: date | None = None


class Event(BaseModel):
    """Something that happened on a date (procedure, vaccination, prescription...)."""

    name: str
    last_date: date
    count: int = 1


class Measurement(BaseModel):
    name: str
    value: str
    unit: str | None = None
    date: date


class Talkativeness(StrEnum):
    TERSE = "terse"
    NORMAL = "normal"
    CHATTY = "chatty"


class Worry(StrEnum):
    CALM = "calm"
    CONCERNED = "concerned"
    ANXIOUS = "anxious"
    HYPOCHONDRIAC = "hypochondriac"


class Openness(StrEnum):
    OPEN = "open"
    GUARDED = "guarded"


class Attitude(StrEnum):
    TRUSTING = "trusting"
    SKEPTICAL = "skeptical"
    DEMANDING = "demanding"


class HealthKnowledge(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    READS_UP_ONLINE = "reads up online"


class Character(BaseModel):
    talkativeness: Talkativeness
    worry: Worry
    openness: Openness
    attitude: Attitude
    health_knowledge: HealthKnowledge


class Profile(BaseModel):
    name: str
    age: int
    sex: Sex
    marital_status: str | None = None
    education: str | None = None
    occupation: str | None = None
    """Not in Synthea; filled in by the LLM step."""
    lifestyle: list[str] = Field(default_factory=list)
    """Not in Synthea; filled in by the LLM step."""


class History(BaseModel):
    past_conditions: list[PastCondition] = Field(default_factory=list)
    medications: list[Event] = Field(default_factory=list)
    allergies: list[str] = Field(default_factory=list)
    procedures: list[Event] = Field(default_factory=list)
    immunizations: list[Event] = Field(default_factory=list)
    care_plans: list[str] = Field(default_factory=list)


class Findings(BaseModel):
    social: list[str] = Field(default_factory=list)
    """Social / non-medical findings active at the visit (employment, stress, ...)."""
    survey: dict[str, str] = Field(default_factory=dict)
    """Latest questionnaire answers and scores (PRAPARE, GAD-7, PHQ, AUDIT-C, ...)."""
    vitals: list[Measurement] = Field(default_factory=list)
    labs: list[Measurement] = Field(default_factory=list)


class Case(BaseModel):
    id: str
    source_patient_id: str
    visit_date: date
    reason_for_visit: Illness
    """The illness the patient comes in with today (ground truth diagnosis)."""
    active_illnesses: list[Illness]
    """All illnesses active on the visit date, including ``reason_for_visit``."""
    main_symptoms: list[str]
    """What the patient leads with; a subset of ``reason_for_visit.symptoms``."""
    profile: Profile
    character: Character
    history: History
    findings: Findings
