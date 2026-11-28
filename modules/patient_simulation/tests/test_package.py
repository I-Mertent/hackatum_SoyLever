"""Smoke test: the package and its public interface import cleanly."""

from shared import PatientResponder

import patient_simulation
from patient_simulation import ActorBriefing, SimulatedPatient


def test_public_api() -> None:
    assert set(patient_simulation.__all__) == {
        "ActorBriefing",
        "Persona",
        "SimulatedPatient",
        "build_briefing",
    }


def test_simulated_patient_matches_responder_protocol() -> None:
    patient: PatientResponder = SimulatedPatient(ActorBriefing())
    assert callable(patient.reply)
