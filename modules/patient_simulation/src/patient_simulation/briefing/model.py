"""The actor briefing: ``patient_case.json`` (repo root) as a Pydantic model.

Every field is optional. ``Briefing.dump()`` drops empty fields, so a field this case
cannot answer leaves no key behind (a *dynamic* cut). Lists replace the template's
prose strings where a field holds several items.

*Static* cuts: fields of the template that never get filled, left out on purpose:

- ``presentation.body_language``, ``facial_expression``, ``eye_contact``: non-verbal;
  the simulation is chat only by design.
- ``history_of_present_illness.associated_symptoms``: every symptom is listed exactly
  once, in the disclosure tier that says when to reveal it.
- ``history_of_present_illness.duration_frequency``: neither Synthea nor the
  present-illness step knows it.
- ``family_history``: Synthea has no family data.
- ``physical_exam_findings``: examinations and vitals are student commands, not
  something the actor plays.
- ``social_history``: ``home_location``, ``religious_or_community_groups``,
  ``sexual_partners_current_and_lifetime``, ``sexual_orientation``,
  ``gender_identity``, ``pronouns``, ``recent_travel``: no source data.
"""

from typing import Any

from pydantic import BaseModel, Field


class Presentation(BaseModel):
    affect: str | None = None
    speech: str | None = None
    changes_as_case_progresses: list[str] = Field(default_factory=list)


class Disclosure(BaseModel):
    A_opening_statement: list[str] = Field(default_factory=list)
    B_offered_spontaneously: list[str] = Field(default_factory=list)
    C_elicited_when_topic_raised: list[str] = Field(default_factory=list)
    D_hidden_until_asked_directly: list[str] = Field(default_factory=list)


class PresentIllness(BaseModel):
    quality_character: str | None = None
    onset: str | None = None
    location: str | None = None
    radiation: str | None = None
    intensity: list[str] = Field(default_factory=list)
    treatment_tried_and_results: list[str] = Field(default_factory=list)
    aggravating_factors: str | None = None
    alleviating_factors: str | None = None
    precipitating_factors: str | None = None
    significance_to_patient: str | None = None


class MedicationEntry(BaseModel):
    name: str
    strength: str | None = None
    form: str | None = None
    route: str | None = None
    frequency: str | None = None
    duration: str | None = None
    reason: str | None = None


class PastMedicalHistory(BaseModel):
    illnesses_injuries: list[str] = Field(default_factory=list)
    hospitalizations: list[str] = Field(default_factory=list)
    surgical_history: list[str] = Field(default_factory=list)
    screening_preventive_and_vaccinations: list[str] = Field(default_factory=list)
    medications: list[MedicationEntry] = Field(default_factory=list)
    allergies: list[str] = Field(default_factory=list)
    gynecologic_history: list[str] = Field(default_factory=list)


class SocialHistory(BaseModel):
    drug_use: str | None = None
    tobacco_use: str | None = None
    alcohol_use: str | None = None
    home_type: str | None = None
    lives_with: str | None = None
    family_and_friends: str | None = None
    financial: list[str] = Field(default_factory=list)
    health_care_access_and_insurance: list[str] = Field(default_factory=list)
    education: str | None = None
    occupation: str | None = None
    health_literacy: str | None = None
    relationship_status: str | None = None
    safety_in_relationship: str | None = None
    sex_assigned_at_birth: str | None = None
    hobbies_and_interests: list[str] = Field(default_factory=list)
    diet: str | None = None
    exercise: str | None = None
    sleep: str | None = None
    stressors: list[str] = Field(default_factory=list)


class Prompts(BaseModel):
    must_ask_or_say: list[str] = Field(default_factory=list)
    will_ask_if_given_opportunity: list[str] = Field(default_factory=list)
    expects_by_end_of_visit: list[str] = Field(default_factory=list)


class Briefing(BaseModel):
    patient_case_name: str
    short_title: str | None = None
    presentation: Presentation = Field(default_factory=Presentation)
    disclosure: Disclosure = Field(default_factory=Disclosure)
    history_of_present_illness: PresentIllness = Field(default_factory=PresentIllness)
    review_of_systems: list[str] = Field(default_factory=list)
    past_medical_history: PastMedicalHistory = Field(default_factory=PastMedicalHistory)
    social_history: SocialHistory = Field(default_factory=SocialHistory)
    prompts: Prompts = Field(default_factory=Prompts)

    def dump(self) -> dict[str, Any]:
        """The briefing as JSON-ready dict, without empty fields."""
        return _prune(self.model_dump(mode="json"))


def _prune(value: Any) -> Any:
    if isinstance(value, dict):
        pruned = {k: _prune(v) for k, v in value.items()}
        return {k: v for k, v in pruned.items() if not _empty(v)}
    if isinstance(value, list):
        return [p for p in (_prune(v) for v in value) if not _empty(p)]
    return value


def _empty(value: Any) -> bool:
    return value is None or value == "" or value == [] or value == {}
