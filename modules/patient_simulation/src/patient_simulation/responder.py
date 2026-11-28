"""The LLM that plays the patient during the chat.

``SimulatedPatient`` satisfies ``shared.PatientResponder``, so the backend can use it in
place of ``backend.mock_patient.MockPatient`` without other changes.
"""

from collections.abc import AsyncIterator

from shared import ChatMessage

from patient_simulation.briefing import ActorBriefing


class SimulatedPatient:
    def __init__(self, briefing: ActorBriefing) -> None:
        self.briefing = briefing

    async def reply(self, history: list[ChatMessage]) -> AsyncIterator[str]:
        """Stream the patient's next reply in chunks.

        TODO: build the prompt from ``prompts/`` + briefing + history and stream the
        LLM's answer. No LLM provider has been chosen yet.
        """
        raise NotImplementedError
        yield  # makes this an async generator
