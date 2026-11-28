"""End of the visit: build the evidence list and review the student's assessment."""

from typing import Any

from feedback import Reviewer, review_configured
from shared import VITAL_NAMES, Evidence, PatientIntake, TokenCounter, VitalKind

from backend.cases import check_vital
from backend.sessions import Session


class ReviewNotConfigured(Exception):
    """No API key or model for the reviewer LLM."""


INTAKE_FACTS = {"sh.occupation": "occupation", "sh.sex_assigned_at_birth": "sex"}
"""Briefing facts that the intake tile also shows (fact id -> ``PatientIntake`` field)."""


def _on_tile(e: Evidence, shown: PatientIntake) -> bool:
    """The opening complaint (tier A) is the tile's reason for visit; some briefing facts
    repeat a tile field."""
    field = INTAKE_FACTS.get(e.id)
    return e.tier == "A" or (field is not None and bool(getattr(shown, field)))


def _from_intake(e: Evidence) -> Evidence:
    return e.model_copy(update={"disclosed": True, "how": "intake", "turn": None})


def evidence(session: Session) -> list[Evidence]:
    """What the student could have learned, and whether they did.

    Intake: what the intake tile shows from the start (age, sex, occupation, and the
    opening complaint as reason for visit). The opening complaint's facts (tier A) and
    the briefing facts the tile repeats count as disclosed even if the patient never
    said them. History: the actor's briefing facts (``ActorPatient.evidence()``).
    Vitals: every vital measured on the visit day, disclosed if the student checked it;
    vitals not measured that day are left out (there was nothing to learn).
    """
    shown = session.intake
    items = [
        Evidence(id="intake.age", source="intake", text=f"Age: {shown.age}",
                 disclosed=True, how="intake"),
        Evidence(id="intake.sex", source="intake", text=f"Sex: {shown.sex.value}",
                 disclosed=True, how="intake"),
    ]
    if shown.occupation:
        items.append(Evidence(id="intake.occupation", source="intake",
                              text=f"Occupation: {shown.occupation}", disclosed=True,
                              how="intake"))
    history = getattr(session.responder, "evidence", None)
    for e in (list(history()) if callable(history) else []):
        items.append(_from_intake(e) if not e.disclosed and _on_tile(e, shown) else e)
    checked = {c.kind: c for c in session.vital_checks}
    for kind in VitalKind:
        result = checked.get(kind) or check_vital(session.case, kind)
        if result.value is None:
            continue
        unit = f" {result.unit}" if result.unit else ""
        items.append(Evidence(
            id=f"vital.{kind.value}", source="vital",
            text=f"{VITAL_NAMES[kind]}: {result.value}{unit}",
            disclosed=kind in checked, how="checked" if kind in checked else None,
        ))
    return items


def new_reviewer(tokens: TokenCounter, client: Any = None) -> Reviewer:
    if not review_configured():
        raise ReviewNotConfigured(
            "The feedback needs an LLM: set OPENAI_API_KEY and OPENAI_MODEL "
            "(or REVIEW_MODEL) and restart the backend."
        )
    return Reviewer(client=client, tokens=tokens)
