"""Part 2 of SoyLever: patient transformation.

Pipeline (case -> briefing -> conversation):

1. ``translate.build_briefing``: clinical case from part 1 -> ``ActorBriefing``.
2. ``persona``: the character the patient is played as (personality, speech, worry).
3. ``responder.SimulatedPatient``: an LLM plays the briefing; implements
   ``shared.PatientResponder`` so the backend can swap it in for ``MockPatient``.
"""

from patient_simulation.briefing import ActorBriefing
from patient_simulation.persona import Persona
from patient_simulation.responder import SimulatedPatient
from patient_simulation.translate import build_briefing

__all__ = ["ActorBriefing", "Persona", "SimulatedPatient", "build_briefing"]
