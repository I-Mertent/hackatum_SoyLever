"""Interface the patient simulation (part 2) implements to answer the student."""

from collections.abc import AsyncIterator
from typing import Protocol

from shared.models import ChatMessage, VitalKind


class PatientResponder(Protocol):
    def reply(self, history: list[ChatMessage]) -> AsyncIterator[str]:
        """Stream the patient's next reply in chunks.

        `history` is the whole conversation so far, ending with the student's
        latest message.
        """
        ...

    def note_vital_check(self, kind: VitalKind) -> None:
        """The student checked a vital outside the chat. The patient must know it
        happened, but never learns the result."""
        ...
