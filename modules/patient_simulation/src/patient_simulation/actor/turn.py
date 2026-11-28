"""One actor turn: the output schema, the encounter state, and the rule checks.

The actor LLM answers every turn by calling ``patient_turn`` (forced, strict). The
bookkeeping fields come first and the utterance last, so the model decides what it may
reveal before it writes what it says. The code then checks the reply (``validate``) and
applies it to the state (``apply``). Only the utterance is shown to the student.
"""

import re
from dataclasses import dataclass, field
from typing import Any

from shared import VitalKind, find_leaks

from patient_simulation.actor import emotion
from patient_simulation.actor.compile import CompiledCase

TOOL_NAME = "patient_turn"

PATIENT_TURN_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "student_act": {
            "type": "string",
            "enum": ["greeting", "open_question", "closed_question", "direct_question",
                     "multiple_questions", "exam", "explanation", "empathy", "closing",
                     "other"],
            "description": "What the student's latest message mainly was.",
        },
        "topics_addressed": {
            "type": "array", "items": {"type": "string"},
            "description": "Short topic tags for what the student asked about or discussed.",
        },
        "disclose": {
            "type": "array",
            "description": "Fact ids you reveal in this utterance, including partial "
                           "mentions. Leave out facts disclosed earlier.",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "how": {"type": "string",
                            "enum": ["opening", "volunteered", "asked", "asked_directly"]},
                    "student_words": {
                        "type": "string",
                        "description": "C and D facts: the student's words that unlock this "
                                       "fact, copied exactly. Empty string for A and B.",
                    },
                },
                "required": ["id", "how", "student_words"],
            },
        },
        "stage": {"type": "string",
                  "description": "Progression stage id after this turn (S0 = baseline)."},
        "prompts_done": {
            "type": "array", "items": {"type": "string"},
            "description": "Patient prompt ids (M/O/E) you asked or said this turn, or that "
                           "the student just covered.",
        },
        "improvised": {
            "type": "array", "items": {"type": "string"},
            "description": "New everyday details you made up this turn, as short "
                           "third-person facts.",
        },
        "encounter_over": {"type": "boolean"},
        "utterance": {
            "type": "string",
            "description": "Exactly what you say out loud. Words only: no actions, gestures "
                           "or stage directions, and no asterisks, brackets or parentheses.",
        },
    },
    "required": ["student_act", "topics_addressed", "disclose", "stage", "prompts_done",
                 "improvised", "encounter_over", "utterance"],
}


def strict(schema: dict[str, Any]) -> dict[str, Any]:
    """OpenAI strict mode: every object gets additionalProperties: false (all fields are
    already required)."""
    if schema.get("type") == "object":
        return {**schema, "additionalProperties": False,
                "properties": {k: strict(v) for k, v in schema["properties"].items()}}
    if schema.get("type") == "array":
        return {**schema, "items": strict(schema["items"])}
    return schema


TOOL = {
    "type": "function",
    "name": TOOL_NAME,
    "description": "Your reply as the patient for this turn: bookkeeping first, then what "
                   "you say out loud.",
    "parameters": strict(PATIENT_TURN_SCHEMA),
    "strict": True,
}
TOOL_CHOICE = {"type": "function", "name": TOOL_NAME}


@dataclass
class Disclosed:
    turn: int
    how: str


EXAMINATIONS: dict[VitalKind, str] = {
    VitalKind.HEART_RATE: "took your pulse",
    VitalKind.BLOOD_PRESSURE: "measured your blood pressure with a cuff on your arm",
    VitalKind.TEMPERATURE: "took your temperature",
    VitalKind.RESPIRATORY_RATE: "counted your breathing",
    VitalKind.SPO2: "put a clip on your finger to check your oxygen",
}
"""How a vital check feels to the patient (they never learn the result)."""


@dataclass
class Examination:
    """A vital the student checked outside the chat (on the website's patient tile)."""

    kind: VitalKind
    reacted_in: int | None = None
    """The turn whose reply first saw it; None while it is new to the patient."""


@dataclass
class EncounterState:
    turn: int = 0
    stage: str = "S0"
    revealed: dict[str, Disclosed] = field(default_factory=dict)
    prompts_done: dict[str, int] = field(default_factory=dict)
    improvised: list[tuple[int, str]] = field(default_factory=list)
    examinations: list[Examination] = field(default_factory=list)
    warnings: list[tuple[int, list[str]]] = field(default_factory=list)
    """Rule checks that still failed after the retries, per turn."""
    over: bool = False
    feelings: emotion.Feelings = field(default_factory=lambda: emotion.initial(None))
    """The five emotion axes, as floats; the actor only ever sees their labels."""
    feelings_before: emotion.Feelings | None = None
    """The feelings before the latest student message, to show what changed."""
    last_reason: str | None = None
    """The appraiser's one-line reading of the latest student message."""


def render_state(c: CompiledCase, state: EncounterState) -> str:
    pending_b = [f.id for f in c.facts if f.tier == "B" and f.id not in state.revealed]
    pending_p = [f"{p.id} ({p.kind})" for p in c.prompts if p.id not in state.prompts_done]
    lines = [
        "<encounter_state>",
        f"This is turn {state.turn + 1}. Current stage: {state.stage}.",
        "Disclosed so far: " + (", ".join(state.revealed) or "nothing yet"),
        "B items not yet volunteered: " + (", ".join(pending_b) or "none"),
        "Patient prompts not yet done: " + (", ".join(pending_p) or "none"),
        "How you feel right now: " + emotion.describe(state.feelings, state.feelings_before),
    ]
    if state.last_reason:
        lines.append(f"What just affected you: {state.last_reason}")
    if state.improvised:
        lines.append("Details you improvised earlier (stay consistent):")
        lines += [f"- {fact}" for _, fact in state.improvised]
    if state.examinations:
        lines.append("Examinations the student did outside the chat (they happened; you "
                     "don't know any results):")
        lines += [f"- {EXAMINATIONS[e.kind]} "
                  f"({'just now, since your last reply' if e.reacted_in is None else 'earlier'})"
                  for e in state.examinations]
    lines.append("</encounter_state>")
    return "\n".join(lines)


def _norm(s: str) -> str:
    s = s.lower().replace("’", "'").replace("‘", "'")
    s = re.sub(r"[^a-z0-9' ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


STAGE_DIRECTION = re.compile(r"[*\[\]()]")


def leak_errors(out: dict[str, Any], forbidden: list[str]) -> list[str]:
    """The utterance or an improvised detail names the diagnosis (``shared.leaks``)."""
    texts = [out.get("utterance", ""), *out.get("improvised", [])]
    leaks = sorted({t for text in texts for t in find_leaks(text, forbidden)})
    if not leaks:
        return []
    return [f"you named or guessed a diagnosis ({', '.join(leaks)}). You don't know what "
            f"you have: describe how you feel instead."]


def validate(out: dict[str, Any], c: CompiledCase, state: EncounterState,
             student_messages: list[str], forbidden: list[str] = ()) -> list[str]:
    """Rule violations in a ``patient_turn`` reply; empty if it may be shown."""
    errs: list[str] = []
    said = [_norm(m) for m in student_messages]
    for d in out.get("disclose", []):
        fid = d.get("id", "")
        f = c.fact(fid)
        if f is None:
            errs.append(f"disclose: unknown fact id {fid!r}.")
            continue
        if fid in state.revealed:
            continue
        if f.tier in ("C", "D"):
            words = _norm(d.get("student_words", ""))
            if len(words) < 3 or not any(words in m for m in said):
                errs.append(f"{fid} is tier {f.tier}: student_words "
                            f"{d.get('student_words', '')!r} does not appear in anything the "
                            f"student said, so the fact is not unlocked. Leave it out.")
        if f.tier == "D" and d.get("how") != "asked_directly":
            errs.append(f"{fid} is tier D and may only be disclosed with how='asked_directly'.")
    if out.get("stage") not in c.stage_ids:
        errs.append(f"stage must be one of {sorted(c.stage_ids)}.")
    prompt_ids = {p.id for p in c.prompts}
    errs += [f"prompts_done: unknown id {p!r}." for p in out.get("prompts_done", [])
             if p not in prompt_ids]
    utterance = out.get("utterance", "")
    if STAGE_DIRECTION.search(utterance):
        errs.append("utterance contains a stage direction (asterisks, brackets or "
                    "parentheses). This encounter is text only: express it in words, or "
                    "leave it out.")
    if not utterance.strip():
        errs.append("utterance is empty.")
    return errs + leak_errors(out, list(forbidden))


def apply(out: dict[str, Any], state: EncounterState) -> None:
    state.turn += 1
    for d in out.get("disclose", []):
        state.revealed.setdefault(d["id"], Disclosed(state.turn, d["how"]))
    for p in out.get("prompts_done", []):
        state.prompts_done.setdefault(p, state.turn)
    state.improvised += [(state.turn, x.strip()) for x in out.get("improvised", []) if x.strip()]
    state.stage = out.get("stage") or state.stage
    state.over = state.over or bool(out.get("encounter_over"))
