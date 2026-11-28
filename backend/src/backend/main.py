"""FastAPI app for the patient-simulation website."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from uvicorn.logging import DefaultFormatter

from backend.cases import ActorNotConfigured, NoCases, check_vital, intake, new_patient
from backend.sessions import Session, SessionStore
from shared import ChatMessage, Notes, PatientIntake, Role, TokenCounter, VitalCheck, VitalKind

log = logging.getLogger(__name__)


def _setup_logging() -> None:
    """Our modules log at INFO in uvicorn's format. Libraries (openai, httpx) stay at the
    root's WARNING, so their per-request lines do not flood the console."""
    root = logging.getLogger()
    if not root.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(DefaultFormatter("%(levelprefix)s %(name)s: %(message)s"))
        root.addHandler(handler)
    for name in ("backend", "patient_simulation", "shared"):
        logging.getLogger(name).setLevel(logging.INFO)


_setup_logging()

tokens = TokenCounter(live=True)
"""Token usage of every actor LLM call in this server run (see CLAUDE.md). Each call
logs a line; the full table is logged when the server stops."""


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    yield
    log.info("%s", tokens.summary())


app = FastAPI(title="SoyLever API", lifespan=lifespan)
store = SessionStore()


class SessionOut(BaseModel):
    id: str
    intake: PatientIntake
    messages: list[ChatMessage]
    notes: Notes
    vital_checks: list[VitalCheck]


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
        vital_checks=session.vital_checks,
    )


def _get(session_id: str) -> Session:
    session = store.get(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")
    return session


@app.post("/api/sessions")
def create_session() -> SessionOut:
    try:
        loaded, actor = new_patient(tokens)
    except (NoCases, ActorNotConfigured) as e:
        raise HTTPException(status_code=503, detail=str(e)) from e
    return _out(store.create(loaded.case, intake(loaded), actor))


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
    student = ChatMessage(role=Role.STUDENT, content=content)
    session.messages.append(student)

    # Wait for the first chunk before the response starts: a failure then becomes a
    # clean error the page shows, not a stream cut off after the headers were sent.
    # (The actor sends its whole checked reply as one chunk, so nothing is lost.)
    chunks = aiter(session.responder.reply(session.messages))
    try:
        first = await anext(chunks, "")
    except Exception as e:
        log.exception("session %s: the patient could not reply", session_id)
        session.messages.remove(student)  # keep the history a clean back-and-forth
        raise HTTPException(status_code=502, detail="The patient could not respond.") from e

    async def stream() -> AsyncIterator[str]:
        parts = [first]
        try:
            yield first
            async for chunk in chunks:
                parts.append(chunk)
                yield chunk
        finally:
            reply = "".join(parts).strip()
            if reply:
                session.messages.append(ChatMessage(role=Role.PATIENT, content=reply))
            if feelings_line := getattr(session.responder, "feelings_line", None):
                log.info("%s", feelings_line())

    return StreamingResponse(stream(), media_type="text/plain; charset=utf-8")


@app.post("/api/sessions/{session_id}/vitals/{kind}")
def check_vital_sign(session_id: str, kind: VitalKind) -> VitalCheck:
    """Reveal one vital. Checking it again returns the first result."""
    session = _get(session_id)
    done = next((c for c in session.vital_checks if c.kind == kind), None)
    if done is not None:
        return done
    check = check_vital(session.case, kind)
    session.vital_checks.append(check)
    session.responder.note_vital_check(kind)  # the patient knows, without the result
    return check


@app.put("/api/sessions/{session_id}/notes")
def save_notes(session_id: str, body: NotesIn) -> Notes:
    session = _get(session_id)
    session.notes = Notes(content=body.content, updated_at=datetime.now(UTC))
    return session.notes


def run() -> None:
    uvicorn.run("backend.main:app", reload=True, port=8000)
