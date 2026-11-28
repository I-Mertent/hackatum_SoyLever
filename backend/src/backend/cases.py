"""Load a generated case for a new session and derive what the student may see.

The ``Case`` is the ground truth (diagnosis included) and stays on the server. The
student gets only the ``PatientIntake`` built here and the vitals they check.
"""

import json
import random
from dataclasses import dataclass
from pathlib import Path

from shared import VITAL_NAMES, Case, PatientIntake, VitalCheck, VitalKind
from shared.paths import BRIEFINGS_DIR, CASES_DIR


class NoCases(Exception):
    """No case in ``data/cases/`` has a briefing in ``data/briefings/``."""


@dataclass(frozen=True)
class LoadedCase:
    case: Case
    briefing: dict
    """``patient_case.json`` filled for this case (actor briefing, no diagnosis)."""


def load_random_case(
    cases_dir: Path = CASES_DIR, briefings_dir: Path = BRIEFINGS_DIR,
    rng: random.Random | None = None,
) -> LoadedCase:
    paths = sorted(p for p in cases_dir.glob("*.json") if (briefings_dir / p.name).exists())
    if not paths:
        raise NoCases(
            f"No case with a briefing found in {cases_dir} and {briefings_dir}. "
            "Run `uv run generate-cases` and `uv run build-briefings`."
        )
    path = (rng or random).choice(paths)
    return LoadedCase(
        case=Case.model_validate_json(path.read_text()),
        briefing=json.loads((briefings_dir / path.name).read_text()),
    )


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
