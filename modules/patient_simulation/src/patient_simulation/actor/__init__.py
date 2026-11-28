"""The actor: an LLM that plays the patient from a briefing (``shared.PatientResponder``)."""

from patient_simulation.actor.compile import (
    CompiledCase,
    UnplayableCase,
    compile_briefing,
    render_system_prompt,
)
from patient_simulation.actor.responder import ActorPatient, TurnRecord, guard_terms
from patient_simulation.actor.turn import EncounterState, validate

__all__ = [
    "ActorPatient",
    "CompiledCase",
    "EncounterState",
    "TurnRecord",
    "UnplayableCase",
    "compile_briefing",
    "guard_terms",
    "render_system_prompt",
    "validate",
]
