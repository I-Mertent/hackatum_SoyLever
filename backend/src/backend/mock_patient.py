"""Placeholder patient used until the real simulation (part 2) exists."""

import asyncio
import random
from collections.abc import AsyncIterator

from shared import ChatMessage, PatientIntake, Sex, Vitals

MOCK_INTAKE = PatientIntake(
    name="Martin Keller",
    age=54,
    sex=Sex.MALE,
    occupation="Warehouse supervisor",
    reason_for_visit="Chest discomfort when climbing stairs",
    vitals=Vitals(
        heart_rate_bpm=88,
        blood_pressure="148/92",
        temperature_c=36.8,
        respiratory_rate=16,
        spo2_percent=97,
    ),
    past_medical_history=["Hypertension (diagnosed 2019)", "Smoker, ~20 pack-years"],
    medications=["Ramipril 5 mg once daily"],
    allergies=["Penicillin (rash)"],
)

_REPLIES = [
    "Well, it's this pressure in my chest. Mostly when I take the stairs at work. "
    "It goes away if I stand still for a few minutes.",
    "Maybe three or four weeks now? I thought it was just me getting older, "
    "but my wife made me come in.",
    "It's more like a tightness, like someone sitting on me. Sometimes it goes "
    "into my left arm a little.",
    "No, not when I'm resting. Just when I'm moving around. Should I be worried?",
    "I still smoke, yes... I've been trying to cut down. About a pack a day.",
    "Sorry, I'm not sure what you mean. Could you put that another way?",
]


class MockPatient:
    """Streams canned replies word by word to mimic an LLM."""

    def __init__(self) -> None:
        self._turn = 0

    async def reply(self, history: list[ChatMessage]) -> AsyncIterator[str]:
        text = _REPLIES[min(self._turn, len(_REPLIES) - 1)]
        self._turn += 1
        await asyncio.sleep(0.6)  # "thinking"
        for word in text.split(" "):
            yield word + " "
            await asyncio.sleep(random.uniform(0.02, 0.08))
