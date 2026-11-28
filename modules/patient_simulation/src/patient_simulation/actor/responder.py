"""The actor: an LLM that plays the patient from a briefing.

``ActorPatient`` implements ``shared.PatientResponder``; the backend creates one per
session. Each student message is one turn:

0. The appraiser (``appraise.py``, a separate small call) judges how the patient took
   the student's message; ``emotion.update`` weights that by the character and updates
   the feelings, which the actor sees as words in ``<encounter_state>``.
1. The request is the system prompt (rules + compiled briefing, identical every turn,
   so it is cached), the conversation so far as plain text, and a last user message
   with the ``<encounter_state>`` block and the student's words.
2. The model must call ``patient_turn`` (forced, strict schema). A response without
   that call (cut off, or refused) counts as a failed attempt and is logged with why.
3. ``turn.validate`` checks the reply, including the spoiler guard (``shared.leaks``).
   A failing reply is discarded and the turn is asked again once, with the errors.
4. A reply that still names the diagnosis is replaced by a neutral line. Other
   leftover problems are cleaned up and logged in ``state.warnings``.
5. The state is updated and only the utterance is streamed to the student.

Time limits (``shared.limits``): each call times out after ``ACTOR_CALL_TIMEOUT``
seconds (default 60), the whole turn after ``ACTOR_TURN_TIMEOUT`` (default 150). A
turn that runs out raises ``PatientTimeout`` and leaves the state as it was, so the
student can simply send the message again.

Needs ``OPENAI_API_KEY`` and ``ACTOR_MODEL`` or ``OPENAI_MODEL`` (e.g. ``gpt-6.2-sol``).
Optional: ``ACTOR_REASONING_EFFORT`` (e.g. ``low`` for faster replies), and the
appraiser's ``APPRAISER_MODEL`` and ``APPRAISER_REASONING_EFFORT``.
"""

import asyncio
import hashlib
import json
import logging
import os
import re
from collections.abc import AsyncIterator
from dataclasses import asdict, dataclass
from typing import Any

from openai import APITimeoutError
from shared import Case, Character, ChatMessage, Evidence, Role, TokenCounter, VitalKind
from shared.limits import CLIENT_MAX_RETRIES, seconds

from patient_simulation.actor import emotion
from patient_simulation.actor.appraise import Appraiser, appraiser_model, record_usage

from patient_simulation.actor.compile import compile_briefing, render_system_prompt
from patient_simulation.actor.turn import (
    STAGE_DIRECTION,
    TOOL,
    TOOL_CHOICE,
    TOOL_NAME,
    EncounterState,
    Examination,
    apply,
    leak_errors,
    render_state,
    validate,
)

log = logging.getLogger(__name__)

MAX_RETRIES = 1
CALL_TIMEOUT = 60.0
"""Seconds per actor call (``ACTOR_CALL_TIMEOUT``)."""
TURN_TIMEOUT = 150.0
"""Seconds for a whole turn: appraisal, actor call and its retry (``ACTOR_TURN_TIMEOUT``)."""
NO_TURN = f"the model did not call {TOOL_NAME}"
FALLBACK_UTTERANCE = "Sorry, I lost my train of thought there. Could you ask me that again?"


class PatientTimeout(TimeoutError):
    """A turn ran out of time. Nothing of it was recorded."""


def guard_terms(case: Case, glossary=None) -> list[str]:
    """The diagnosis terms the actor must never say (same guard as the briefing)."""
    from patient_simulation.briefing import Glossary, Guard

    return Guard(case, glossary or Glossary.load()).terms


@dataclass
class TurnRecord:
    """One turn, for the session log and for grading."""

    student: str
    reply: dict[str, Any]
    """The accepted ``patient_turn`` output (after any cleanup)."""
    attempts: int
    errors: list[str]
    """Rule checks that still failed after the retries (empty if the reply was clean)."""
    fallback: bool
    """True if the reply was replaced by ``FALLBACK_UTTERANCE``."""
    appraisal: dict[str, int] | None = None
    """How the appraiser read the student's message: -1/0/+1 per axis."""
    feelings: dict[str, float] | None = None
    """The feelings after the appraisal (``emotion.scores``)."""


class ActorPatient:
    def __init__(
        self,
        briefing: Any,
        *,
        client: Any = None,
        model: str | None = None,
        tokens: TokenCounter | None = None,
        character: Character | None = None,
        forbidden_terms: list[str] | tuple[str, ...] = (),
        reasoning_effort: str | None = None,
        max_retries: int = MAX_RETRIES,
    ) -> None:
        """``briefing``: a ``Briefing``, its ``dump()`` or a dict in the template shape.
        ``forbidden_terms``: use ``guard_terms(case)``; without them, leaks are not checked.
        ``character``: ``case.character`` (no clinical facts); sets how the patient's
        feelings start and move. Without it, neutral dispositions are used."""
        self.case = compile_briefing(briefing)
        self.system_prompt = render_system_prompt(self.case)
        self.model = model or os.environ.get("ACTOR_MODEL") or os.environ.get("OPENAI_MODEL")
        if not self.model:
            raise RuntimeError("Set ACTOR_MODEL or OPENAI_MODEL (e.g. gpt-6.2-sol).")
        if client is None:
            from openai import AsyncOpenAI

            client = AsyncOpenAI(max_retries=CLIENT_MAX_RETRIES)
        self.client = client
        self.tokens = tokens if tokens is not None else TokenCounter()
        self.call_timeout = seconds("ACTOR_CALL_TIMEOUT", CALL_TIMEOUT)
        self.turn_timeout = seconds("ACTOR_TURN_TIMEOUT", TURN_TIMEOUT)
        self.forbidden = list(forbidden_terms)
        self.reasoning_effort = reasoning_effort or os.environ.get("ACTOR_REASONING_EFFORT")
        self.max_retries = max_retries
        self.character = character
        self.state = EncounterState(feelings=emotion.initial(character))
        self.appraiser = Appraiser(
            self.case, client=client, model=appraiser_model(self.model), tokens=self.tokens,
            forbidden_terms=self.forbidden,
            reasoning_effort=os.environ.get("APPRAISER_REASONING_EFFORT"),
        )
        self.turns: list[TurnRecord] = []
        # Same briefing -> same prompt -> same key, so sessions of one case share a cache.
        self.cache_key = "actor-" + hashlib.sha256(self.system_prompt.encode()).hexdigest()[:16]
        self._lock = asyncio.Lock()

    # --- PatientResponder ---------------------------------------------------------------

    async def reply(self, history: list[ChatMessage]) -> AsyncIterator[str]:
        # The whole utterance is checked before anything is shown, so it arrives as one
        # chunk; streaming partial text would show the student rejected replies.
        yield await self.respond(history)

    def note_vital_check(self, kind: VitalKind) -> None:
        """The student checked a vital outside the chat. The next turns' state lists it
        (never its result), so the patient knows it happened."""
        self.state.examinations.append(Examination(kind))

    # --- One turn -----------------------------------------------------------------------

    def input_items(self, history: list[ChatMessage], note: str | None = None) -> list[dict]:
        """The Responses API ``input`` for this turn."""
        if not history or history[-1].role != Role.STUDENT:
            raise ValueError("history must end with the student's message")
        *earlier, latest = history
        items = [{"role": "developer", "content": self.system_prompt}]
        items += [{"role": "user" if m.role == Role.STUDENT else "assistant",
                   "content": m.content} for m in earlier]
        content = (f"{render_state(self.case, self.state)}\n\n"
                   f"<student>\n{latest.content}\n</student>")
        if note:
            content += f"\n\n<validator>\n{note}\n</validator>"
        items.append({"role": "user", "content": content})
        return items

    async def respond(self, history: list[ChatMessage]) -> str:
        """One checked reply. Raises ``PatientTimeout`` if the turn takes longer than
        ``turn_timeout`` (waiting for an earlier turn included) or a call times out; the
        state is then unchanged."""
        try:
            async with asyncio.timeout(self.turn_timeout):
                async with self._lock:  # one turn at a time: the state is shared
                    saved = self._save()
                    try:
                        return await self._turn(history)
                    except BaseException:
                        self._restore(saved)
                        raise
        except (TimeoutError, APITimeoutError) as e:
            log.warning("turn %d: timed out (%s); state left unchanged",
                        self.state.turn + 1, type(e).__name__)
            raise PatientTimeout("the patient took too long to reply") from e

    def _save(self) -> tuple[Any, ...]:
        """What a turn changes before its last step: the appraisal's results."""
        s = self.state
        return s.feelings, s.feelings_before, s.last_reason, len(s.warnings)

    def _restore(self, saved: tuple[Any, ...]) -> None:
        s = self.state
        s.feelings, s.feelings_before, s.last_reason, n = saved
        del s.warnings[n:]

    async def _turn(self, history: list[ChatMessage]) -> str:
        students = [m.content for m in history if m.role == Role.STUDENT]
        # Checks that arrive while this turn runs stay "just now" for the next one.
        new_exams = [e for e in self.state.examinations if e.reacted_in is None]
        appraisal = await self._appraise(history)
        note: str | None = None
        out: dict[str, Any] = {}
        errs: list[str] = []
        attempts = 0
        for attempt in range(self.max_retries + 1):
            attempts += 1
            step = "actor_reply" if attempt == 0 else "actor_retry"
            turn = await self._call(self.input_items(history, note), step)
            if turn is None:  # nothing to correct: just ask again
                out, errs, note = {}, [NO_TURN], None
                continue
            out = turn
            errs = validate(out, self.case, self.state, students, self.forbidden)
            if not errs:
                break
            note = ("Your previous reply was discarded and not shown to the student:\n- "
                    + "\n- ".join(errs) + "\nRedo this turn following the rules above.")
        fallback = False
        if errs:
            if not out or leak_errors(out, self.forbidden):
                out, fallback = self._fallback(out), True
            else:
                out = self._clean(out)
            log.warning("turn %d: %s after %d attempts: %s", self.state.turn + 1,
                        "fallback reply" if fallback else "kept a cleaned reply",
                        attempts, "; ".join(errs))
            self.state.warnings.append((self.state.turn + 1, errs))
        apply(out, self.state)
        for e in new_exams:
            e.reacted_in = self.state.turn
        self.turns.append(TurnRecord(
            history[-1].content, out, attempts, errs, fallback,
            appraisal={a.value: d for a, d in appraisal.items()},
            feelings=emotion.scores(self.state.feelings),
        ))
        return out["utterance"].strip()

    async def _appraise(self, history: list[ChatMessage]) -> emotion.Appraisal:
        """Judge the student's latest message and move the feelings. The actor's retries
        reuse this result."""
        judgement = await self.appraiser.judge(
            history, emotion.describe(self.state.feelings),
            cache_key=self.cache_key.replace("actor-", "appraise-", 1))
        if judgement.warning:
            self.state.warnings.append((self.state.turn + 1, [judgement.warning]))
        self.state.feelings_before = self.state.feelings
        self.state.feelings = emotion.update(self.state.feelings, judgement.appraisal,
                                             self.character)
        self.state.last_reason = judgement.reason
        return judgement.appraisal

    async def _call(self, items: list[dict], step: str) -> dict[str, Any] | None:
        """The model's ``patient_turn`` arguments, or None (logged) if it gave none."""
        extra = {"reasoning": {"effort": self.reasoning_effort}} if self.reasoning_effort else {}
        response = await self.client.responses.create(
            model=self.model,
            # In a developer message, not `instructions`: top-level instructions are put
            # after the input and are never cached (GPT-6.2 and later).
            input=items,
            tools=[TOOL],
            tool_choice=TOOL_CHOICE,
            parallel_tool_calls=False,
            prompt_cache_key=self.cache_key,
            timeout=self.call_timeout,
            **extra,
        )
        self._record(step, response)
        for item in response.output:
            if getattr(item, "type", None) == "function_call" and item.name == TOOL_NAME:
                try:
                    return json.loads(item.arguments)
                except json.JSONDecodeError as e:
                    log.warning("%s: %s arguments are not JSON (%s); %s",
                                step, TOOL_NAME, e, _describe(response))
                    return None
        log.warning("%s: %s; %s", step, NO_TURN, _describe(response))
        return None

    def _record(self, step: str, response: Any) -> None:
        record_usage(self.tokens, step, response)

    def _fallback(self, out: dict[str, Any]) -> dict[str, Any]:
        """Nothing of a leaking reply is shown or recorded."""
        return {**out, "disclose": [], "prompts_done": [], "improvised": [],
                "stage": self.state.stage, "encounter_over": False,
                "utterance": FALLBACK_UTTERANCE}

    def _clean(self, out: dict[str, Any]) -> dict[str, Any]:
        """Keep a reply that still breaks a minor rule, minus what cannot be recorded."""
        known = {f.id for f in self.case.facts}
        prompts = {p.id for p in self.case.prompts}
        utterance = STAGE_DIRECTION.sub("", _strip_directions(out.get("utterance", ""))).strip()
        return {
            **out,
            "disclose": [d for d in out.get("disclose", []) if d.get("id") in known],
            "prompts_done": [p for p in out.get("prompts_done", []) if p in prompts],
            "stage": out.get("stage") if out.get("stage") in self.case.stage_ids
            else self.state.stage,
            "utterance": " ".join(utterance.split()) or FALLBACK_UTTERANCE,
        }

    # --- After the visit ----------------------------------------------------------------

    def evidence(self) -> list[Evidence]:
        """Every briefing fact, and whether (and in which turn) the student got it, plus
        every detail the patient made up and said (``state.improvised``: not in the case,
        but the student heard it). Used for the feedback."""
        out = []
        for f in self.case.facts:
            got = self.state.revealed.get(f.id)
            out.append(Evidence(
                id=f.id, source="history", tier=f.tier, text=f.value,
                disclosed=got is not None, how=got.how if got else None,
                turn=got.turn if got else None,
            ))
        out += [Evidence(id=f"said.{i}", source="said", text=text, disclosed=True,
                         how="improvised", turn=turn)
                for i, (turn, text) in enumerate(self.state.improvised, 1)]
        return out

    # --- Log --------------------------------------------------------------------------

    def feelings_line(self) -> str:
        """The feelings after the latest turn and how much they moved, for the console."""
        now = self.state.feelings
        before = self.state.feelings_before or now
        parts = []
        for axis in emotion.Axis:
            delta = now[axis] - before[axis]
            parts.append(f"{axis.value} {now[axis]:+.2f}" + (f" ({delta:+.2f})" if delta else ""))
        return "[feelings] " + "  ".join(parts)

    def log(self) -> dict[str, Any]:
        """Everything a grader needs: per-turn bookkeeping and the final state."""
        return {"model": self.model, "state": asdict(self.state),
                "turns": [asdict(t) for t in self.turns]}


def _describe(response: Any) -> str:
    """Why a response has no usable tool call: its status, why it stopped early, the
    output item types and any refusal text."""
    output = getattr(response, "output", None) or []
    details = getattr(response, "incomplete_details", None)
    parts = [f"status={getattr(response, 'status', None)}"]
    if details is not None:
        parts.append(f"incomplete_reason={getattr(details, 'reason', details)}")
    parts.append(f"output={[getattr(i, 'type', '?') for i in output]}")
    refusals = [c.refusal for i in output if getattr(i, "type", None) == "message"
                for c in getattr(i, "content", None) or []
                if getattr(c, "type", None) == "refusal"]
    if refusals:
        parts.append(f"refusal={' '.join(refusals)[:300]!r}")
    return ", ".join(parts)


def _strip_directions(text: str) -> str:
    """Remove "*sighs*", "(looks away)" and "[pauses]" with their contents."""
    return re.sub(r"\*[^*]*\*|\([^)]*\)|\[[^\]]*\]", " ", text)
