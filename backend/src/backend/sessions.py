"""In-memory session store. Data is lost on restart — fine for the demo."""

import uuid
from dataclasses import dataclass, field

from shared import ChatMessage, Notes, PatientIntake, PatientResponder


@dataclass
class Session:
    id: str
    intake: PatientIntake
    responder: PatientResponder
    messages: list[ChatMessage] = field(default_factory=list)
    notes: Notes = field(default_factory=Notes)


class SessionStore:
    def __init__(self) -> None:
        self._sessions: dict[str, Session] = {}

    def create(self, intake: PatientIntake, responder: PatientResponder) -> Session:
        session = Session(id=uuid.uuid4().hex, intake=intake, responder=responder)
        self._sessions[session.id] = session
        return session

    def get(self, session_id: str) -> Session | None:
        return self._sessions.get(session_id)
