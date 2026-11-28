"""Pick the patient for a new session: a generated case played by the actor LLM, or the
mock when there are no briefings or no API key."""

import json
import os
import random
from functools import cache
from pathlib import Path
from typing import Any

from patient_simulation.actor import ActorPatient
from patient_simulation.briefing import Glossary, Guard
from shared import Case, PatientIntake, PatientResponder, TokenCounter
from shared.paths import BRIEFINGS_DIR, CASES_DIR

from backend.mock_patient import MOCK_INTAKE, MockPatient


def actor_configured() -> bool:
    model = os.environ.get("ACTOR_MODEL") or os.environ.get("OPENAI_MODEL")
    return bool(os.environ.get("OPENAI_API_KEY") and model)


def playable_cases() -> list[Path]:
    """Briefings that have their ground-truth case next to them (same file name)."""
    return [p for p in sorted(BRIEFINGS_DIR.glob("*.json")) if (CASES_DIR / p.name).exists()]


@cache
def _glossary() -> Glossary:
    return Glossary.load()


def intake_for(case: Case, briefing: dict[str, Any]) -> PatientIntake:
    """What the student sees at the start: no diagnosis, no history to elicit.

    The reason for visit is the opening complaint in the briefing's plain wording, which
    the briefing guard has already checked. Vitals are left empty: they are planned as
    student commands.
    """
    p = case.profile
    opening = (briefing.get("disclosure") or {}).get("A_opening_statement") or []
    reason = "; ".join(opening) or "Not stated"
    occupation = p.occupation if p.occupation and p.occupation != "unknown" else None
    return PatientIntake(name=p.name, age=p.age, sex=p.sex, occupation=occupation,
                         reason_for_visit=reason[:1].upper() + reason[1:])


def new_patient(tokens: TokenCounter) -> tuple[PatientIntake, PatientResponder]:
    cases = playable_cases()
    if not cases or not actor_configured():
        why = "no briefings in data/briefings/" if not cases else "OPENAI_API_KEY or model not set"
        print(f"[session] mock patient ({why})")
        return MOCK_INTAKE, MockPatient()
    path = random.choice(cases)
    briefing = json.loads(path.read_text())
    case = Case.model_validate_json((CASES_DIR / path.name).read_text())
    actor = ActorPatient(briefing, tokens=tokens,
                         forbidden_terms=Guard(case, _glossary()).terms)
    print(f"[session] actor patient: {path.name} ({actor.model})")
    return intake_for(case, briefing), actor
