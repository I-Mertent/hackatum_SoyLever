"""Steps 7-10: the only LLM steps of case generation.

7. ``fill_profile``: invent occupation and lifestyle consistent with the findings.
8. ``pick_main_symptoms``: which symptoms the patient leads with, given their
   character and profile.
9. ``describe_present_illness``: how today's complaint feels to the patient (onset,
   quality, location, triggers, what they tried). The model knows the diagnosis so the
   details fit it. Its answer is ground truth, written in plain words, and is checked
   so that it never names the diagnosis.
10. ``describe_vital_effects``: how a symptom shifts the vitals, for symptoms missing
   from ``data/vital_effects.json`` (see ``vitals.py``). Asked once per symptom; the
   answer is saved to the table.

``OpenAICaseLLM`` needs ``OPENAI_API_KEY`` and ``OPENAI_MODEL``. ``OfflineCaseLLM`` is a
deterministic stand-in for tests and runs without a key.
"""

import json
import os
from typing import Protocol

from pydantic import BaseModel
from shared import (
    Character,
    Findings,
    Illness,
    Lifestyle,
    PresentIllness,
    Profile,
    SelfTreatment,
    Symptom,
    TokenCounter,
    find_leaks,
    forbidden_terms,
)

from case_generation.vitals import Shift, SymptomEffect, Vital, validate_effect

# The schemas sent to the LLM have no defaults: structured output wants every field
# listed. null means "nothing to say".


class LifestyleFill(BaseModel):
    diet: str | None
    exercise: str | None
    sleep: str | None
    hobbies: list[str]


class ProfileFill(BaseModel):
    occupation: str
    lifestyle: LifestyleFill

    def lifestyle_model(self) -> Lifestyle:
        return Lifestyle(**self.lifestyle.model_dump())


class SelfTreatmentFill(BaseModel):
    what: str
    how_often: str | None
    effect: str | None


class PresentIllnessFill(BaseModel):
    onset_days_before_visit: int | None
    quality: str | None
    location: str | None
    radiation: str | None
    precipitating: str | None
    aggravating: str | None
    alleviating: str | None
    self_treatment: list[SelfTreatmentFill]


class MainSymptoms(BaseModel):
    main_symptoms: list[str]


class ShiftFill(BaseModel):
    vital: Vital
    mean: float
    sd: float


class SymptomEffectFill(BaseModel):
    symptom: str
    shifts: list[ShiftFill]


class VitalEffectsFill(BaseModel):
    effects: list[SymptomEffectFill]


class CaseLLM(Protocol):
    tokens: TokenCounter

    def fill_profile(
        self, profile: Profile, findings: Findings, illnesses: list[Illness]
    ) -> ProfileFill: ...

    def pick_main_symptoms(
        self, symptoms: list[Symptom], character: Character, profile: Profile
    ) -> list[str]: ...

    def describe_present_illness(
        self, illness: Illness, main_symptoms: list[str], character: Character,
        profile: Profile,
    ) -> PresentIllness: ...

    def describe_vital_effects(self, symptoms: list[str]) -> dict[str, SymptomEffect]: ...


def _by_severity(symptoms: list[Symptom]) -> list[Symptom]:
    return sorted(symptoms, key=lambda s: s.severity or 0, reverse=True)


def validate_main_symptoms(chosen: list[str], symptoms: list[Symptom]) -> list[str]:
    """Keep only names that exist in ``symptoms`` (case-insensitive, no duplicates);
    fall back to the most severe symptom if nothing valid is left."""
    by_name = {s.name.lower(): s.name for s in symptoms}
    valid = list(dict.fromkeys(by_name[c.lower()] for c in chosen if c.lower() in by_name))
    return valid or [_by_severity(symptoms)[0].name]


def present_symptoms(symptoms: list[Symptom]) -> list[Symptom]:
    """Severity 0 means Synthea simulated the symptom as absent."""
    return [s for s in symptoms if s.severity is None or s.severity > 0]


def validate_present_illness(fill: PresentIllnessFill, illness: Illness) -> PresentIllness:
    """Drop every field and self-treatment that names the diagnosis; a negative or
    absurd onset becomes unknown."""
    terms = forbidden_terms(
        illness.name, illness.snomed_code, allowed=[s.name for s in illness.symptoms]
    )

    def safe(text: str | None) -> str | None:
        return text if text and not find_leaks(text, terms) else None

    onset = fill.onset_days_before_visit
    return PresentIllness(
        onset_days_before_visit=onset if onset is not None and 0 <= onset <= 3650 else None,
        quality=safe(fill.quality),
        location=safe(fill.location),
        radiation=safe(fill.radiation),
        precipitating=safe(fill.precipitating),
        aggravating=safe(fill.aggravating),
        alleviating=safe(fill.alleviating),
        self_treatment=[
            SelfTreatment(what=t.what, how_often=safe(t.how_often), effect=safe(t.effect))
            for t in fill.self_treatment
            if safe(t.what)
        ],
    )


def validate_vital_effects(
    fill: VitalEffectsFill, asked: list[str]
) -> dict[str, SymptomEffect]:
    """Keep only symptoms that were asked for (named as asked), clamp the shifts."""
    by_name = {name.lower(): name for name in asked}
    out = {}
    for item in fill.effects:
        name = by_name.get(item.symptom.lower())
        if name is None:
            continue
        out[name] = validate_effect(
            {s.vital: Shift(mean=s.mean, sd=abs(s.sd)) for s in item.shifts}
        )
    return out


PROFILE_INSTRUCTIONS = """\
You complete the profile of a synthetic patient for a medical training simulation.
You get what is known from the patient's record. Invent what is missing:
- occupation: one concrete everyday job title. It must match the employment status
  (e.g. part-time, unemployed, not in labor force -> student, retired, homemaker...),
  age and education. Example: "part-time cashier at a supermarket".
- lifestyle: one short phrase each for diet, exercise and sleep, plus 1-3 hobbies.
  Consistent with the record (age, employment, income, social contact): never
  contradict it. Do NOT mention alcohol, smoking, drugs, money or food shortages,
  housing problems, safety or legal issues: those come from the record separately
  and are kept private. Use null or an empty list where nothing fits.
Do not invent illnesses, diagnoses or symptoms."""

MAIN_SYMPTOM_INSTRUCTIONS = """\
You decide why a synthetic patient in a medical training simulation comes to the
doctor today. From the patient's current symptoms (severity 0-100, or null if only
present), pick the ones the patient mentions first when asked "What brings you here?".
Base this on severity and on the character: an anxious, hypochondriac or chatty
patient lists more (2-4), a calm or terse one leads with only the one or two that
bother them most. Use the symptom names exactly as given."""

PRESENT_ILLNESS_INSTRUCTIONS = """\
You write part of a patient case for a medical training simulation. A student doctor
will interview an actor playing this patient. You get the diagnosis and the
symptoms the patient has today (severity 0-100). Describe the complaint as the
patient experiences it, clinically typical for the diagnosis:
- onset_days_before_visit: when it started, in days before today
- quality: what the main complaint feels like (e.g. "pressure, like a heavy weight",
  "dull ache"). Do not list the other symptoms here: when each one is revealed is
  decided elsewhere.
- location, radiation: where it is and whether it spreads somewhere
- precipitating: what set it off, if anything
- aggravating / alleviating: what makes it worse / better
- self_treatment: what the patient tried before coming (over-the-counter medicine,
  home remedies), how often, and how well it worked. Fitting the character and the
  severity; an empty list is fine.
Rules: short plain phrases, not full sentences, no "I"/"my" (e.g. "dull pressure
in the face, sharper in bright light"; "bending forward"). Everyday words as a
patient would use them. NEVER name the diagnosis or any word of it, and no medical
jargon. Use null for any field that
does not apply to this complaint (e.g. radiation for a cough). Do not add symptoms
beyond the ones given."""


VITAL_EFFECTS_INSTRUCTIONS = """\
You calibrate a medical training simulation. For each symptom, say how it changes a
patient's vital signs at the doctor's visit, at the highest severity (100 of 100),
compared with the same patient on a healthy day. The simulation scales the shift
down for milder cases and adds it to the patient's normal values.
For each vital the symptom itself changes, give the typical shift (mean) and its
spread between patients (sd), in the vital's unit:
heart_rate_bpm (beats/min), systolic_mmhg and diastolic_mmhg (mmHg), temperature_c
(degrees C), respiratory_rate (breaths/min), spo2_percent (percentage points).
Leave out vitals the symptom does not change; an empty list is common and fine
(e.g. a runny nose). Do NOT add heart rate for fever: the simulation raises heart
rate from temperature on its own. Be clinically realistic and conservative.
Examples: Fever -> temperature_c +2.4 (sd 0.4), respiratory_rate +3 (sd 1).
Sinus Pain -> heart_rate_bpm +6 (sd 3), systolic_mmhg +6 (sd 3). Nasal Discharge -> none.
Use the symptom names exactly as given."""


class OpenAICaseLLM:
    def __init__(self, model: str | None = None) -> None:
        from openai import OpenAI

        self.model = model or os.environ.get("OPENAI_MODEL")
        if not self.model:
            raise RuntimeError(
                "Set OPENAI_MODEL (and OPENAI_API_KEY), or run with --no-llm."
            )
        if not os.environ.get("OPENAI_API_KEY"):
            raise RuntimeError("Set OPENAI_API_KEY, or run with --no-llm.")
        self.client = OpenAI()
        self.tokens = TokenCounter()

    def _ask[T: BaseModel](
        self, step: str, instructions: str, data: dict, schema: type[T]
    ) -> T:
        response = self.client.responses.parse(
            model=self.model,
            instructions=instructions,
            input=json.dumps(data, default=str, indent=1),
            text_format=schema,
        )
        if usage := response.usage:
            self.tokens.add(
                step,
                input_tokens=usage.input_tokens,
                output_tokens=usage.output_tokens,
                cached_input_tokens=getattr(usage.input_tokens_details, "cached_tokens", 0) or 0,
                reasoning_tokens=getattr(usage.output_tokens_details, "reasoning_tokens", 0) or 0,
            )
        if response.output_parsed is None:
            raise RuntimeError(f"LLM returned no {schema.__name__}")
        return response.output_parsed

    def fill_profile(
        self, profile: Profile, findings: Findings, illnesses: list[Illness]
    ) -> ProfileFill:
        data = {
            "age": profile.age,
            "sex": profile.sex,
            "marital_status": profile.marital_status,
            "education": profile.education,
            "social_findings": findings.social,
            "questionnaire_answers": findings.survey,
            "current_illnesses": [i.name for i in illnesses],
        }
        return self._ask("fill_profile", PROFILE_INSTRUCTIONS, data, ProfileFill)

    def pick_main_symptoms(
        self, symptoms: list[Symptom], character: Character, profile: Profile
    ) -> list[str]:
        data = {
            "symptoms": [s.model_dump() for s in symptoms],
            "character": character.model_dump(),
            "profile": profile.model_dump(include={"age", "sex", "occupation", "lifestyle"}),
        }
        chosen = self._ask(
            "pick_main_symptoms", MAIN_SYMPTOM_INSTRUCTIONS, data, MainSymptoms
        ).main_symptoms
        return validate_main_symptoms(chosen, symptoms)

    def describe_present_illness(
        self, illness: Illness, main_symptoms: list[str], character: Character,
        profile: Profile,
    ) -> PresentIllness:
        data = {
            "diagnosis": illness.name,
            "symptoms_today": [s.model_dump() for s in present_symptoms(illness.symptoms)],
            "main_symptoms": main_symptoms,
            "character": character.model_dump(),
            "profile": profile.model_dump(include={"age", "sex", "occupation"}),
        }
        fill = self._ask(
            "describe_present_illness", PRESENT_ILLNESS_INSTRUCTIONS, data,
            PresentIllnessFill,
        )
        return validate_present_illness(fill, illness)

    def describe_vital_effects(self, symptoms: list[str]) -> dict[str, SymptomEffect]:
        fill = self._ask(
            "describe_vital_effects", VITAL_EFFECTS_INSTRUCTIONS,
            {"symptoms": symptoms}, VitalEffectsFill,
        )
        return validate_vital_effects(fill, symptoms)


class OfflineCaseLLM:
    """No LLM: occupation unknown, the two most severe symptoms lead, nothing known
    about the present illness, symptoms missing from the vital table have no effect
    (and are not saved, so a later run with the LLM fills them)."""

    def __init__(self) -> None:
        self.tokens = TokenCounter()  # stays empty

    def fill_profile(
        self, profile: Profile, findings: Findings, illnesses: list[Illness]
    ) -> ProfileFill:
        return ProfileFill(
            occupation="unknown",
            lifestyle=LifestyleFill(diet=None, exercise=None, sleep=None, hobbies=[]),
        )

    def pick_main_symptoms(
        self, symptoms: list[Symptom], character: Character, profile: Profile
    ) -> list[str]:
        return [s.name for s in _by_severity(symptoms)[:2]]

    def describe_present_illness(
        self, illness: Illness, main_symptoms: list[str], character: Character,
        profile: Profile,
    ) -> PresentIllness:
        return PresentIllness()

    def describe_vital_effects(self, symptoms: list[str]) -> dict[str, SymptomEffect]:
        return {}
