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


class Medication(Event):
    first_date: date | None = None
    reason: str | None = None
    """The condition it was prescribed for, if the record says."""
    frequency: str | None = None
    """E.g. "1x per day"; None if the record has no timing."""
    as_needed: bool = False


class Hospitalization(BaseModel):
    kind: str
    """"inpatient" or "emergency"."""
    reason: str | None = None
    start: date
    end: date | None = None


class SelfTreatment(BaseModel):
    what: str
    """E.g. "ibuprofen tablets from the pharmacy", "hot tea with honey"."""
    how_often: str | None = None
    effect: str | None = None


class PresentIllness(BaseModel):
    """Today's complaint as the patient experiences it (step 9, LLM).

    Ground truth like the rest of the case, but written in plain words from the
    patient's point of view and never naming the diagnosis. ``None`` means the record
    gives no sensible answer, and the briefing cuts the field.
    """

    onset_days_before_visit: int | None = None
    quality: str | None = None
    location: str | None = None
    radiation: str | None = None
    precipitating: str | None = None
    aggravating: str | None = None
    alleviating: str | None = None
    self_treatment: list[SelfTreatment] = Field(default_factory=list)


class Measurement(BaseModel):
    name: str
    value: str
    unit: str | None = None
    date: date


class Talkativeness(StrEnum):
    TERSE = "terse"
    NORMAL = "normal"
    CHATTY = "chatty"


# One disposition per emotion axis (see patient_simulation.actor.emotion): the start
# value of the axis and how easily it moves in each direction.


class TensionTrait(StrEnum):
    """Tension: calm <-> anxious."""

    CALM = "calm"
    CONCERNED = "concerned"
    ANXIOUS = "anxious"
    HYPOCHONDRIAC = "hypochondriac"


class MoodTrait(StrEnum):
    """Mood: upbeat <-> low."""

    CHEERFUL = "cheerful"
    EVEN = "even"
    LOW = "low"


class TrustTrait(StrEnum):
    """Trust: open <-> guarded."""

    TRUSTING = "trusting"
    WARY = "wary"
    DISTRUSTFUL = "distrustful"


class ShameTrait(StrEnum):
    """Shame: at ease <-> exposed."""

    UNBOTHERED = "unbothered"
    PRIVATE = "private"
    EASILY_EMBARRASSED = "easily embarrassed"


class DominanceTrait(StrEnum):
    """Dominance: deferent <-> assertive."""

    DEFERENT = "deferent"
    COOPERATIVE = "cooperative"
    ASSERTIVE = "assertive"


class HealthKnowledge(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    READS_UP_ONLINE = "reads up online"


class Character(BaseModel):
    talkativeness: Talkativeness
    health_knowledge: HealthKnowledge
    tension: TensionTrait
    mood: MoodTrait
    trust: TrustTrait
    shame: ShameTrait
    dominance: DominanceTrait


class Lifestyle(BaseModel):
    """Not in Synthea; filled in by the LLM step."""

    diet: str | None = None
    exercise: str | None = None
    sleep: str | None = None
    hobbies: list[str] = Field(default_factory=list)


class Profile(BaseModel):
    name: str
    age: int
    sex: Sex
    marital_status: str | None = None
    education: str | None = None
    occupation: str | None = None
    """Not in Synthea; filled in by the LLM step."""
    lifestyle: Lifestyle = Field(default_factory=Lifestyle)


class History(BaseModel):
    past_conditions: list[PastCondition] = Field(default_factory=list)
    medications: list[Medication] = Field(default_factory=list)
    allergies: list[str] = Field(default_factory=list)
    procedures: list[Event] = Field(default_factory=list)
    immunizations: list[Event] = Field(default_factory=list)
    care_plans: list[str] = Field(default_factory=list)
    hospitalizations: list[Hospitalization] = Field(default_factory=list)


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
    present_illness: PresentIllness = Field(default_factory=PresentIllness)
    profile: Profile
    character: Character
    history: History
    findings: Findings
