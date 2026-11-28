from typing import Any
from pydantic import BaseModel, Field
from shared.models import PatientIntake, Sex, Vitals


class NormalizedCase(BaseModel):
    """Stable internal model used by translator.py and responder.py."""

    # Locked fields (must match what the UI intake tile displays)
    name: str
    age: int
    sex: Sex
    occupation: str | None = None
    reason_for_visit: str
    past_medical_history: list[str] = Field(default_factory=list)
    medications: list[str] = Field(default_factory=list)
    allergies: list[str] = Field(default_factory=list)

    # Hidden clinical ground truth (used in Stage 1 translation, never sent to chat LLM)
    diagnosis: str | None = None
    clinical_findings: list[str] = Field(default_factory=list)
    hidden_history: list[str] = Field(default_factory=list)
    physical_exam: str = "No acute distress."

    # Objective vitals (held back for student vitals commands)
    vitals: Vitals = Field(default_factory=Vitals)


def adapt_case(raw_case: PatientIntake | BaseModel | dict[str, Any]) -> NormalizedCase:
    """Convert any upstream case object into NormalizedCase.

    Update ONLY this function when Part 1 introduces a medical record schema (e.g., FHIR).
    """
    if isinstance(raw_case, PatientIntake):
        return NormalizedCase(
            name=raw_case.name,
            age=raw_case.age,
            sex=raw_case.sex,
            occupation=raw_case.occupation,
            reason_for_visit=raw_case.reason_for_visit,
            past_medical_history=list(raw_case.past_medical_history),
            medications=list(raw_case.medications),
            allergies=list(raw_case.allergies),
            vitals=raw_case.vitals,
        )

    data = raw_case.model_dump() if isinstance(raw_case, BaseModel) else dict(raw_case)
    intake_data = data.get("intake", data)

    raw_sex = str(intake_data.get("sex", "other")).lower()
    sex = Sex(raw_sex) if raw_sex in Sex._value2member_map_ else Sex.OTHER

    raw_vitals = intake_data.get("vitals") or data.get("vitals") or {}
    vitals = raw_vitals if isinstance(raw_vitals, Vitals) else Vitals(**raw_vitals)

    findings = data.get("findings") or data.get("clinical_findings") or []
    if isinstance(findings, str):
        findings = [findings]

    hidden = data.get("hidden_history") or data.get("social_history") or []
    if isinstance(hidden, str):
        hidden = [hidden]

    return NormalizedCase(
        name=intake_data.get("name", "Alex"),
        age=int(intake_data.get("age", 35)),
        sex=sex,
        occupation=intake_data.get("occupation"),
        reason_for_visit=intake_data.get("reason_for_visit", "General checkup"),
        past_medical_history=list(intake_data.get("past_medical_history", [])),
        medications=list(intake_data.get("medications", [])),
        allergies=list(intake_data.get("allergies", [])),
        diagnosis=data.get("diagnosis") or data.get("primary_diagnosis"),
        clinical_findings=list(findings),
        hidden_history=list(hidden),
        physical_exam=str(data.get("physical_exam", "No acute distress.")),
        vitals=vitals,
    )