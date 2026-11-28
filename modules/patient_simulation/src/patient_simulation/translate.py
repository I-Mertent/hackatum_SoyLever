"""Translate a clinical case (part 1) into an actor briefing.

This is the step that strips clinical facts down to what the patient experiences.
Nothing from the ground truth (diagnosis, codes, lab values, medical terms) may leak
into the briefing verbatim.
"""

from patient_simulation.briefing import ActorBriefing
from patient_simulation.persona import Persona


def build_briefing(case: object, persona: Persona) -> ActorBriefing:
    """Build the actor briefing for ``case`` played as ``persona``.

    TODO: ``case`` is typed ``object`` until case_generation (part 1) settles on a case
    model (currently Synthea FHIR R4 bundles). Replace with that type.
    """
    raise NotImplementedError
