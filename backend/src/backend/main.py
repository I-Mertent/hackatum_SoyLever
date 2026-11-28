"""FastAPI app for the patient-simulation website."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from backend.mock_patient import MOCK_INTAKE, MockPatient
from backend.sessions import Session, SessionStore
from shared import ChatMessage, Notes, PatientIntake, Role

app = FastAPI(title="SoyLever API")
store = SessionStore()


class SessionOut(BaseModel):
    id: str
    intake: PatientIntake
    messages: list[ChatMessage]
    notes: Notes


class MessageIn(BaseModel):
    content: str


class NotesIn(BaseModel):
    content: str


def _out(session: Session) -> SessionOut:
    return SessionOut(
        id=session.id,
        intake=session.intake,
        messages=session.messages,
        notes=session.notes,
    )


def _get(session_id: str) -> Session:
    session = store.get(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")
    return session


@app.post("/api/sessions")
def create_session() -> SessionOut:
    # TODO: replace with a generated case + real patient simulation.
    return _out(store.create(MOCK_INTAKE, MockPatient()))


@app.get("/api/sessions/{session_id}")
def get_session(session_id: str) -> SessionOut:
    return _out(_get(session_id))


@app.post("/api/sessions/{session_id}/messages")
async def send_message(session_id: str, body: MessageIn) -> StreamingResponse:
    """Store the student's message and stream the patient's reply as plain text."""
    session = _get(session_id)
    content = body.content.strip()
    if not content:
        raise HTTPException(status_code=422, detail="Message is empty")
    session.messages.append(ChatMessage(role=Role.STUDENT, content=content))

    async def stream() -> AsyncIterator[str]:
        parts: list[str] = []
        try:
            async for chunk in session.responder.reply(session.messages):
                parts.append(chunk)
                yield chunk
        finally:
            reply = "".join(parts).strip()
            if reply:
                session.messages.append(ChatMessage(role=Role.PATIENT, content=reply))

    return StreamingResponse(stream(), media_type="text/plain; charset=utf-8")


@app.put("/api/sessions/{session_id}/notes")
def save_notes(session_id: str, body: NotesIn) -> Notes:
    session = _get(session_id)
    session.notes = Notes(content=body.content, updated_at=datetime.now(UTC))
    return session.notes


def run() -> None:
    uvicorn.run("backend.main:app", reload=True, port=8000)
