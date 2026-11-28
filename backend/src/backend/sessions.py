"""In-memory session store. Data is lost on restart — fine for the demo."""

import uuid
from dataclasses import dataclass, field
from datetime import datetime

from shared import (
    Assessment,
    Case,
    ChatMessage,
    Feedback,
    Notes,
    PatientIntake,
    PatientResponder,
    VitalCheck,
)


@dataclass
class Session:
    id: str
    case: Case
    """Ground truth: never send it to the frontend."""
    intake: PatientIntake
    responder: PatientResponder
    messages: list[ChatMessage] = field(default_factory=list)
    notes: Notes = field(default_factory=Notes)
    vital_checks: list[VitalCheck] = field(default_factory=list)
    """Vitals the student checked, in order. Each new check is also passed to the
    responder (``note_vital_check``), without its result."""
    assessment: Assessment | None = None
    """The student's differential; submitting it ends the visit."""
    ended_at: datetime | None = None
    feedback: Feedback | None = None
    """Names the diagnosis: only ever sent after the visit ended."""

    @property
    def ended(self) -> bool:
        return self.ended_at is not None


class SessionStore:
    def __init__(self) -> None:
        self._sessions: dict[str, Session] = {}

    def create(
        self, case: Case, intake: PatientIntake, responder: PatientResponder
    ) -> Session:
        session = Session(id=uuid.uuid4().hex, case=case, intake=intake, responder=responder)
        self._sessions[session.id] = session
        return session

    def get(self, session_id: str) -> Session | None:
        return self._sessions.get(session_id)
