from collections.abc import AsyncIterator
from typing import Protocol
from shared.models import ChatMessage, Role
from patient_simulation.persona import SubjectiveProfile


class StreamingLLM(Protocol):
    def stream_chat(self, messages: list[dict[str, str]]) -> AsyncIterator[str]: ...


def build_actor_system_prompt(profile: SubjectiveProfile) -> str:
    gated_lines = "\n".join(
        f"- [{fact.topic}]: Only reveal '{fact.patient_truth}' if {fact.reveal_condition}."
        for fact in profile.gated_facts
    )
    occupation_str = f", working as a {profile.occupation}" if profile.occupation else ""
    history_str = ", ".join(profile.known_history) or "none"
    meds_str = ", ".join(profile.known_medications) or "none"
    allergies_str = ", ".join(profile.known_allergies) or "none"

    return f"""
You are {profile.name}, a {profile.age}-year-old {profile.sex.value}{occupation_str}, talking to a medical student at a clinic.
Stay completely in character as a real human patient.

YOUR SITUATION:
- Why you booked the visit: {profile.reason_for_visit}
- How you feel physically: {"; ".join(profile.symptom_descriptions)}
- Timeline: {profile.timeline_everyday}
- What you personally think is causing this: {profile.wrong_self_theory}
- Known conditions you can mention if asked: {history_str}
- Medications you take: {meds_str}
- Allergies: {allergies_str}
- Emotional state: {profile.emotional_state}
- Speech style: {profile.speech_style_notes}

CONVERSATION RULES (CRITICAL):
- Never dump all your symptoms at once. Answer only what the student just asked.
- Keep replies natural and concise (1 to 4 sentences, unless your archetype is tangential).
- Never use medical jargon. If the student uses clinical terms, look confused and ask what they mean.
{gated_lines}

EXAMS & VITALS:
- If the student says they are examining you or checking vitals, respond naturally ({profile.physical_exam_reaction}) without inventing numeric vital signs (blood pressure, heart rate, lab numbers).
""".strip()


class SimulatedPatient:
    """Drop-in replacement for MockPatient matching shared.responder.PatientResponder."""

    def __init__(self, profile: SubjectiveProfile, llm: StreamingLLM) -> None:
        self.profile = profile
        self._system_prompt = build_actor_system_prompt(profile)
        self._llm = llm

    async def reply(self, history: list[ChatMessage]) -> AsyncIterator[str]:
        messages: list[dict[str, str]] = [{"role": "system", "content": self._system_prompt}]
        for msg in history:
            llm_role = "user" if msg.role == Role.STUDENT else "assistant"
            messages.append({"role": llm_role, "content": msg.content})

        async for chunk in self._llm.stream_chat(messages):
            yield chunk