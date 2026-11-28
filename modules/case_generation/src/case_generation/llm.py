"""Steps 7-8: the only LLM steps of case generation.

7. ``fill_profile``: invent occupation and lifestyle consistent with the findings.
8. ``pick_main_symptoms``: which symptoms the patient leads with, given their
   character and profile. Runs last, since it depends on both.

``OpenAICaseLLM`` needs ``OPENAI_API_KEY`` and ``OPENAI_MODEL``. ``OfflineCaseLLM`` is a
deterministic stand-in for tests and runs without a key.
"""

import json
import os
from typing import Protocol

from pydantic import BaseModel
from shared import Character, Findings, Illness, Profile, Symptom, TokenCounter


class ProfileFill(BaseModel):
    occupation: str
    lifestyle: list[str]


class MainSymptoms(BaseModel):
    main_symptoms: list[str]


class CaseLLM(Protocol):
    tokens: TokenCounter

    def fill_profile(
        self, profile: Profile, findings: Findings, illnesses: list[Illness]
    ) -> ProfileFill: ...

    def pick_main_symptoms(
        self, symptoms: list[Symptom], character: Character, profile: Profile
    ) -> list[str]: ...


def _by_severity(symptoms: list[Symptom]) -> list[Symptom]:
    return sorted(symptoms, key=lambda s: s.severity or 0, reverse=True)


def validate_main_symptoms(chosen: list[str], symptoms: list[Symptom]) -> list[str]:
    """Keep only names that exist in ``symptoms`` (case-insensitive, no duplicates);
    fall back to the most severe symptom if nothing valid is left."""
    by_name = {s.name.lower(): s.name for s in symptoms}
    valid = list(dict.fromkeys(by_name[c.lower()] for c in chosen if c.lower() in by_name))
    return valid or [_by_severity(symptoms)[0].name]


PROFILE_INSTRUCTIONS = """\
You complete the profile of a synthetic patient for a medical training simulation.
You get what is known from the patient's record. Invent what is missing:
- occupation: one concrete everyday job title. It must match the employment status
  (e.g. part-time, unemployed, not in labor force -> student, retired, homemaker...),
  age and education. Example: "part-time cashier at a supermarket".
- lifestyle: 3 to 5 short, concrete facts about daily life (exercise, diet, alcohol,
  smoking, hobbies, living situation, sleep). Consistent with the record, e.g. a
  smoking status or alcohol score must be reflected, never contradicted.
Do not invent illnesses, diagnoses or symptoms."""

MAIN_SYMPTOM_INSTRUCTIONS = """\
You decide why a synthetic patient in a medical training simulation comes to the
doctor today. From the patient's current symptoms (severity 0-100, or null if only
present), pick the ones the patient mentions first when asked "What brings you here?".
Base this on severity and on the character: an anxious, hypochondriac or chatty
patient lists more (2-4), a calm or terse one leads with only the one or two that
bother them most. Use the symptom names exactly as given."""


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


class OfflineCaseLLM:
    """No LLM: occupation unknown, the two most severe symptoms lead."""

    def __init__(self) -> None:
        self.tokens = TokenCounter()  # stays empty

    def fill_profile(
        self, profile: Profile, findings: Findings, illnesses: list[Illness]
    ) -> ProfileFill:
        return ProfileFill(occupation="unknown", lifestyle=[])

    def pick_main_symptoms(
        self, symptoms: list[Symptom], character: Character, profile: Profile
    ) -> list[str]:
        return [s.name for s in _by_severity(symptoms)[:2]]
