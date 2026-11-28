"""The appraiser: an LLM that judges how the patient took the student's latest message.

It runs before the actor on every turn, as a separate, small instance: it gets who the
person is and the conversation, but no case facts, so it cannot leak them, and its short
prompt keeps the extra call quick. Per axis it answers with a direction (toward the
left pole, no change, toward the right pole); ``emotion.update`` turns that into the new
feelings, weighted by the patient's disposition. It never sees a number.

Model: ``APPRAISER_MODEL``, else the actor's model. Optional:
``APPRAISER_REASONING_EFFORT``.
"""

import json
import os
from dataclasses import dataclass
from typing import Any

from openai import APIError
from shared import ChatMessage, Role, TokenCounter, find_leaks
from shared.limits import seconds

from patient_simulation.actor.compile import CompiledCase
from patient_simulation.actor.emotion import POLES, Appraisal, Axis

TOOL_NAME = "appraise_turn"
APPRAISE_TIMEOUT = 20.0
"""Seconds per appraisal call (``APPRAISER_TIMEOUT``). Feelings are optional: a failed or
slow appraisal counts as no change, and the patient still replies."""

DIRECTIONS: dict[Axis, tuple[str, str]] = {
    Axis.TENSION: ("calmer", "more_anxious"),
    Axis.MOOD: ("more_upbeat", "lower"),
    Axis.TRUST: ("more_open", "more_guarded"),
    Axis.SHAME: ("more_at_ease", "more_exposed"),
    Axis.DOMINANCE: ("more_deferent", "more_assertive"),
}
NO_CHANGE = "no_change"

SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "reason": {
            "type": "string",
            "description": "One short sentence, as the patient: how the student's latest "
                           "message came across to you and why.",
        },
        **{axis.value: {"type": "string", "enum": [left, NO_CHANGE, right]}
           for axis, (left, right) in DIRECTIONS.items()},
    },
    "required": ["reason", *(axis.value for axis in Axis)],
    "additionalProperties": False,
}

TOOL = {
    "type": "function",
    "name": TOOL_NAME,
    "description": "How the student's latest message moved you, per feeling.",
    "parameters": SCHEMA,
    "strict": True,
}
TOOL_CHOICE = {"type": "function", "name": TOOL_NAME}

PROMPT = """\
You are the inner voice of a patient at a doctor's appointment. A medical student is \
interviewing them. You don't talk to the student. After each message from the student \
you judge how this particular person took it, given who they are and how they feel \
right now.

For each feeling, say which way the student's latest message moved the patient:
{axes}

Most messages move only one or two feelings, and a routine question ("How long has it \
been going on?") usually moves none. Judge the latest message in the context of the \
conversation: being ignored, rushed, talked down to, lectured or not believed pushes \
toward anxious, low, guarded, exposed or assertive (pushing back), or deferent \
(giving in), depending on the person. Being listened to, taken seriously, given reasons \
and reassured pushes the other way. Intimate or embarrassing topics make a person more \
exposed, less so when the student explains why they ask and is tactful.

Judge as this person would, not as a fair observer: a distrustful person reads a \
neutral remark as dismissive; a worrier hears a vague answer as bad news.

<patient>
{patient}
</patient>"""


@dataclass
class Judgement:
    appraisal: Appraisal
    reason: str | None
    """None if it was dropped (it named the diagnosis) or the call failed."""
    warning: str | None = None


def record_usage(tokens: TokenCounter, step: str, response: Any) -> None:
    """Record a Responses API response's usage (see CLAUDE.md)."""
    if (usage := getattr(response, "usage", None)) is None:
        return
    tokens.add(
        step,
        input_tokens=usage.input_tokens or 0,
        output_tokens=usage.output_tokens or 0,
        cached_input_tokens=getattr(usage.input_tokens_details, "cached_tokens", 0) or 0,
        reasoning_tokens=getattr(usage.output_tokens_details, "reasoning_tokens", 0) or 0,
    )


def render_prompt(case: CompiledCase) -> str:
    axes = "\n".join(f"- {axis.value} ({left} <-> {right}): {DIRECTIONS[axis][0]}, "
                     f"{NO_CHANGE} or {DIRECTIONS[axis][1]}"
                     for axis, (left, right) in POLES.items())
    patient = [f"{k}: {v}" for k, v in case.persona.items()]
    patient += [f"{k.replace('_', ' ').capitalize()}: {v}" for k, v in case.presentation.items()]
    return PROMPT.format(axes=axes, patient="\n".join(patient))


def parse(out: dict[str, Any]) -> Appraisal:
    """Directions -> -1/0/+1; raises ValueError on anything outside the schema."""
    appraisal: Appraisal = {}
    for axis, (left, right) in DIRECTIONS.items():
        value = out.get(axis.value)
        if value not in (left, NO_CHANGE, right):
            raise ValueError(f"{axis.value}: unexpected value {value!r}")
        appraisal[axis] = -1 if value == left else 1 if value == right else 0
    return appraisal


class Appraiser:
    def __init__(self, case: CompiledCase, *, client: Any, model: str, tokens: TokenCounter,
                 forbidden_terms: list[str] | tuple[str, ...] = (),
                 reasoning_effort: str | None = None) -> None:
        self.system_prompt = render_prompt(case)
        self.client = client
        self.model = model
        self.tokens = tokens
        self.forbidden = list(forbidden_terms)
        self.reasoning_effort = reasoning_effort
        self.timeout = seconds("APPRAISER_TIMEOUT", APPRAISE_TIMEOUT)

    def input_items(self, history: list[ChatMessage], feelings: str) -> list[dict]:
        *earlier, latest = history
        items = [{"role": "developer", "content": self.system_prompt}]
        items += [{"role": "user" if m.role == Role.STUDENT else "assistant",
                   "content": m.content} for m in earlier]
        items.append({"role": "user", "content": f"<patient_feels>\n{feelings}\n"
                      f"</patient_feels>\n\n<student>\n{latest.content}\n</student>"})
        return items

    async def judge(self, history: list[ChatMessage], feelings: str,
                    cache_key: str | None = None) -> Judgement:
        """``feelings``: the current labels (``emotion.describe``). Never raises on a bad
        reply, an API error or a timeout: that turn counts as no change, with a warning."""
        extra: dict[str, Any] = {}
        if self.reasoning_effort:
            extra["reasoning"] = {"effort": self.reasoning_effort}
        if cache_key:
            extra["prompt_cache_key"] = cache_key
        try:
            response = await self.client.responses.create(
                model=self.model, input=self.input_items(history, feelings), tools=[TOOL],
                tool_choice=TOOL_CHOICE, parallel_tool_calls=False, timeout=self.timeout,
                **extra,
            )
        except (APIError, TimeoutError) as e:  # includes the SDK's APITimeoutError
            return Judgement({axis: 0 for axis in Axis}, None,
                             f"appraisal failed ({type(e).__name__}), counted as no change")
        record_usage(self.tokens, "appraise", response)
        try:
            call = next(item for item in response.output
                        if getattr(item, "type", None) == "function_call"
                        and item.name == TOOL_NAME)
            out = json.loads(call.arguments)
            appraisal = parse(out)
        except (StopIteration, ValueError) as e:
            return Judgement({axis: 0 for axis in Axis}, None,
                             f"appraisal unusable, counted as no change: {e}")
        reason = (out.get("reason") or "").strip() or None
        if reason and find_leaks(reason, self.forbidden):
            return Judgement(appraisal, None, "appraisal reason named the diagnosis: dropped")
        return Judgement(appraisal, reason)


def appraiser_model(actor_model: str) -> str:
    return os.environ.get("APPRAISER_MODEL") or actor_model
