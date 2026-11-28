"""Pick the patient for a new session and derive what the student may see.

A random generated case with its briefing, played by the actor LLM. The ``Case`` is
the ground truth (diagnosis included) and stays on the server. The student gets only
the ``PatientIntake`` built here and the vitals they check.
"""

import json
import logging
import os
import random
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

from patient_simulation.actor import ActorPatient, UnplayableCase
from patient_simulation.briefing import Glossary, Guard
from shared import VITAL_NAMES, Case, PatientIntake, TokenCounter, VitalCheck, VitalKind
from shared.paths import BRIEFINGS_DIR, CASES_DIR

log = logging.getLogger(__name__)


class NoCases(Exception):
    """No case in ``data/cases/`` has a playable briefing in ``data/briefings/``."""


class ActorNotConfigured(Exception):
    """No API key or model for the actor LLM."""


@dataclass(frozen=True)
class LoadedCase:
    case: Case
    briefing: dict
    """``patient_case.json`` filled for this case (actor briefing, no diagnosis)."""


def _playable_paths(cases_dir: Path, briefings_dir: Path) -> list[Path]:
    """Cases that have a briefing next to them (same file name)."""
    return sorted(p for p in cases_dir.glob("*.json") if (briefings_dir / p.name).exists())


def _load(path: Path, briefings_dir: Path) -> LoadedCase:
    return LoadedCase(
        case=Case.model_validate_json(path.read_text()),
        briefing=json.loads((briefings_dir / path.name).read_text()),
    )


def _no_cases(cases_dir: Path, briefings_dir: Path) -> NoCases:
    return NoCases(
        f"No case with a playable briefing found in {cases_dir} and {briefings_dir}. "
        "Run `uv run generate-cases` and `uv run build-briefings`."
    )


def actor_configured() -> bool:
    model = os.environ.get("ACTOR_MODEL") or os.environ.get("OPENAI_MODEL")
    return bool(os.environ.get("OPENAI_API_KEY") and model)


@cache
def _glossary() -> Glossary:
    return Glossary.load()


def new_patient(
    tokens: TokenCounter, cases_dir: Path = CASES_DIR, briefings_dir: Path = BRIEFINGS_DIR,
    rng: random.Random | None = None, client: Any = None,
) -> tuple[LoadedCase, ActorPatient]:
    """A random case and the actor playing it. Cases the actor cannot play (no
    complaint in the briefing) are skipped. ``client`` replaces the OpenAI client
    (tests)."""
    if not actor_configured():
        raise ActorNotConfigured(
            "The patient actor needs an LLM: set OPENAI_API_KEY and OPENAI_MODEL "
            "(or ACTOR_MODEL) and restart the backend."
        )
    paths = _playable_paths(cases_dir, briefings_dir)
    (rng or random).shuffle(paths)
    for path in paths:
        loaded = _load(path, briefings_dir)
        try:
            actor = ActorPatient(
                loaded.briefing, client=client, tokens=tokens,
                character=loaded.case.character,
                forbidden_terms=Guard(loaded.case, _glossary()).terms,
            )
        except UnplayableCase as e:
            log.warning("skipping %s: %s", path.name, e)
            continue
        log.info("actor patient: %s (%s)", path.name, actor.model)
        return loaded, actor
    raise _no_cases(cases_dir, briefings_dir)


def _sentence(phrases: list[str]) -> str:
    text = ", ".join(phrases)
    return text[:1].upper() + text[1:]


def intake(loaded: LoadedCase) -> PatientIntake:
    """Who walks in and what they say first. The reason for visit is the briefing's
    opening statement, which has passed the spoiler guard."""
    profile = loaded.case.profile
    opening = loaded.briefing.get("disclosure", {}).get("A_opening_statement", [])
    occupation = profile.occupation if profile.occupation not in (None, "unknown") else None
    return PatientIntake(
        name=profile.name,
        age=profile.age,
        sex=profile.sex,
        occupation=occupation,
        reason_for_visit=_sentence(opening) or "Not stated",
    )


def check_vital(case: Case, kind: VitalKind) -> VitalCheck:
    """The vital as measured on the visit day; older check-up values do not count."""
    name = VITAL_NAMES[kind]
    measured = next(
        (m for m in case.findings.vitals if m.name == name and m.date == case.visit_date),
        None,
    )
    if measured is None:
        return VitalCheck(kind=kind, value=None)
    return VitalCheck(kind=kind, value=measured.value, unit=measured.unit)
