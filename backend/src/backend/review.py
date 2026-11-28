"""End of the visit: build the evidence list and review the student's assessment."""

from typing import Any

from feedback import Reviewer, review_configured
from shared import VITAL_NAMES, Evidence, TokenCounter, VitalKind

from backend.cases import check_vital
from backend.sessions import Session


class ReviewNotConfigured(Exception):
    """No API key or model for the reviewer LLM."""


def evidence(session: Session) -> list[Evidence]:
    """What the student could have learned, and whether they did.

    History: the actor's briefing facts (``ActorPatient.evidence()``). Vitals: every
    vital measured on the visit day, disclosed if the student checked it; vitals not
    measured that day are left out (there was nothing to learn).
    """
    history = getattr(session.responder, "evidence", None)
    items = list(history()) if callable(history) else []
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
