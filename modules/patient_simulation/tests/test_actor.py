"""The actor (briefing -> simulated patient), with a fake OpenAI client: no network."""

import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest
from openai import APITimeoutError
from shared import ChatMessage, PatientResponder, Role, TensionTrait, TokenCounter, TrustTrait, VitalKind

from patient_simulation.actor import (
    ActorPatient,
    UnplayableCase,
    compile_briefing,
    guard_terms,
    render_system_prompt,
)
from patient_simulation.actor.emotion import Axis
from patient_simulation.actor.responder import FALLBACK_UTTERANCE, PatientTimeout
from patient_simulation.actor.turn import TOOL, EncounterState, validate
from patient_simulation.briefing import build_briefing


@pytest.fixture
def briefing(case, glossary):
    return build_briefing(case, glossary, seed=1).briefing


@pytest.fixture
def terms(case, glossary):
    return guard_terms(case, glossary)


def reply(utterance, disclose=(), stage="S0", **extra):
    return {"student_act": "open_question", "topics_addressed": [],
            "disclose": [{"id": i, "how": how, "student_words": words}
                         for i, how, words in disclose],
            "stage": stage, "prompts_done": [], "improvised": [], "encounter_over": False,
            "utterance": utterance, **extra}


def appraisal(reason="Just a routine question.", **moves):
    """An ``appraise_turn`` reply; every axis not in ``moves`` is no_change."""
    out = {"reason": reason, "tension": "no_change", "mood": "no_change",
           "trust": "no_change", "shame": "no_change", "dominance": "no_change"}
    return {**out, **moves}


class FakeResponses:
    """Answers by tool: the scripted ``patient_turn`` replies in order (``requests``), and
    the scripted ``appraise_turn`` replies (``appraisal_requests``; no change once they
    run out). Records each request."""

    def __init__(self, replies, appraisals=()):
        self.replies, self.requests = list(replies), []
        self.appraisals, self.appraisal_requests = list(appraisals), []

    async def create(self, **kwargs):
        name = kwargs["tool_choice"]["name"]
        if name == "appraise_turn":
            self.appraisal_requests.append(kwargs)
            i = len(self.appraisal_requests) - 1
            out = self.appraisals[i] if i < len(self.appraisals) else appraisal()
        else:
            self.requests.append(kwargs)
            out = self.replies[len(self.requests) - 1]
            if out is None:  # a response cut off before the tool call
                return SimpleNamespace(
                    status="incomplete",
                    incomplete_details=SimpleNamespace(reason="max_output_tokens"),
                    output=[SimpleNamespace(type="reasoning")], usage=None)
        return SimpleNamespace(
            output=[SimpleNamespace(type="reasoning"),
                    SimpleNamespace(type="function_call", name=name,
                                    arguments=out if isinstance(out, str) else json.dumps(out))],
            usage=SimpleNamespace(
                input_tokens=5000, output_tokens=120,
                input_tokens_details=SimpleNamespace(cached_tokens=4800),
                output_tokens_details=SimpleNamespace(reasoning_tokens=30)),
        )


def actor_with(briefing, replies, terms=(), tokens=None, appraisals=(), character=None):
    responses = FakeResponses(replies, appraisals)
    actor = ActorPatient(briefing, client=SimpleNamespace(responses=responses),
                         model="test-model", tokens=tokens, forbidden_terms=terms,
                         character=character)
    return actor, responses


def student(*texts):
    return [ChatMessage(role=Role.STUDENT, content=t) for t in texts]


# --- Compiling ------------------------------------------------------------------------


def test_briefing_compiles_to_tiered_facts(briefing):
    c = compile_briefing(briefing)
    tiers = {f.tier for f in c.facts}
    assert {"A", "C", "D"} <= tiers
    drugs = next(f for f in c.facts if f.tier == "D" and "drugs" in f.value)
    assert drugs.unlock_when == "if asked about drugs"  # parsed from "[if asked about drugs]"
    assert not drugs.value.startswith("[")
    # the briefing's note for human actors is not a fact
    assert not any("history_of_present_illness" in f.value for f in c.facts)
    assert c.persona["Summary"].startswith("52-year-old man")
    assert not set(c.presentation) & {"body_language", "facial_expression", "eye_contact"}


def test_system_prompt_is_filled_and_never_names_the_diagnosis(case, glossary):
    for seed in range(30):
        prompt = render_system_prompt(compile_briefing(
            build_briefing(case, glossary, seed).briefing))
        assert "{{" not in prompt
        assert "sinusitis" not in prompt.lower()
        assert "sinus infection" not in prompt.lower()


def test_briefing_without_a_complaint_is_rejected():
    with pytest.raises(UnplayableCase):
        compile_briefing({"patient_case_name": "Nobody"})


def test_tool_schema_is_strict():
    def check(s):
        if s.get("type") == "object":
            assert s["additionalProperties"] is False
            assert set(s["required"]) == set(s["properties"])
            for v in s["properties"].values():
                check(v)
        if s.get("type") == "array":
            check(s["items"])

    check(TOOL["parameters"])
    assert TOOL["strict"] is True


# --- Rule checks ----------------------------------------------------------------------


def test_validate_enforces_disclosure_rules(briefing, terms):
    c, state = compile_briefing(briefing), EncounterState()
    drugs = next(f.id for f in c.facts if f.tier == "D" and "drugs" in f.value)
    asked = ["Do you use any recreational drugs?"]

    ok = reply("Now and then, yes.", [(drugs, "asked_directly", "use any recreational drugs")])
    assert validate(ok, c, state, asked, terms) == []

    not_direct = reply("Now and then.", [(drugs, "asked", "use any recreational drugs")])
    assert any("asked_directly" in e for e in validate(not_direct, c, state, asked, terms))

    made_up_quote = reply("Yes.", [(drugs, "asked_directly", "how often do you smoke weed")])
    assert any("does not appear" in e for e in validate(made_up_quote, c, state, asked, terms))

    stage_direction = reply("(looks away) Now and then.")
    assert any("stage direction" in e for e in validate(stage_direction, c, state, asked, terms))

    leak = reply("I read online it's probably sinusitis.")
    assert any("diagnosis" in e for e in validate(leak, c, state, asked, terms))


# --- The actor ------------------------------------------------------------------------


def test_actor_is_a_patient_responder_and_records_tokens(briefing, terms):
    tokens = TokenCounter()
    actor, responses = actor_with(briefing, [reply("Hello, doctor.", student_act="greeting")],
                                  terms, tokens)
    assert isinstance(actor, ActorPatient)
    responder: PatientResponder = actor

    async def collect():
        return [chunk async for chunk in responder.reply(student("Hello, I'm Alex."))]

    assert asyncio.run(collect()) == ["Hello, doctor."]
    step = tokens.steps["actor_reply"]
    assert (step.calls, step.input_tokens, step.cached_input_tokens) == (1, 5000, 4800)
    assert (step.output_tokens, step.reasoning_tokens) == (120, 30)
    request = responses.requests[0]
    assert request["input"][0]["role"] == "developer"
    assert request["tool_choice"] == {"type": "function", "name": "patient_turn"}
    assert request["prompt_cache_key"] == actor.cache_key


def test_request_shape_and_state(briefing, terms):
    c = compile_briefing(briefing)
    opening = next(f.id for f in c.facts if f.tier == "A")
    actor, responses = actor_with(briefing, [
        reply("My face has been hurting.", [(opening, "opening", "")]),
        reply("About four days now."),
    ], terms)
    history = student("What brings you in today?")
    history.append(ChatMessage(role=Role.PATIENT, content=asyncio.run(actor.respond(history))))
    history += student("Since when?")
    asyncio.run(actor.respond(history))

    second = responses.requests[1]["input"]
    assert [i["role"] for i in second] == ["developer", "user", "assistant", "user"]
    assert second[1]["content"] == "What brings you in today?"  # history stays plain text
    assert second[2]["content"] == "My face has been hurting."
    assert "<encounter_state>" in second[3]["content"]
    assert f"Disclosed so far: {opening}" in second[3]["content"]
    assert actor.state.turn == 2 and opening in actor.state.revealed
    # the system prompt is identical across turns, so it stays cached
    assert responses.requests[0]["input"][0] == second[0]


def test_vital_checks_are_in_the_state_without_results(briefing, terms):
    actor, responses = actor_with(briefing, [reply("Okay."), reply("Sure."), reply("Fine.")],
                                  terms)

    def state_of(request):
        content = request["input"][-1]["content"]
        return content[content.index("<encounter_state>"):content.index("</encounter_state>")]

    history = student("Hello")
    asyncio.run(actor.respond(history))
    assert "Examinations" not in state_of(responses.requests[0])

    actor.note_vital_check(VitalKind.TEMPERATURE)
    history += student("I took your temperature.")
    asyncio.run(actor.respond(history))
    state = state_of(responses.requests[1])
    assert "- took your temperature (just now, since your last reply)" in state

    actor.note_vital_check(VitalKind.BLOOD_PRESSURE)
    history += student("And your blood pressure.")
    asyncio.run(actor.respond(history))
    state = state_of(responses.requests[2])
    assert "- took your temperature (earlier)" in state
    assert "- measured your blood pressure with a cuff on your arm (just now" in state
    assert not any(ch.isdigit() for ch in state.split("outside the chat")[1])  # no values
    # the system prompt is unchanged, so the cache still holds
    assert responses.requests[0]["input"][0] == responses.requests[2]["input"][0]


def test_vital_check_during_a_turn_stays_new(briefing, terms):
    actor, responses = actor_with(briefing, [reply("Okay."), reply("Sure.")], terms)
    real_call = actor._call

    async def call_then_check(items, step):
        out = await real_call(items, step)
        if len(responses.requests) == 1:
            actor.note_vital_check(VitalKind.SPO2)  # clicked while the reply was running
        return out

    actor._call = call_then_check
    history = student("Hello")
    asyncio.run(actor.respond(history))
    history += student("How are you?")
    asyncio.run(actor.respond(history))
    assert "check your oxygen (just now" in responses.requests[1]["input"][-1]["content"]


def test_evidence_lists_every_fact_and_what_was_disclosed(briefing, terms):
    c = compile_briefing(briefing)
    opening = next(f.id for f in c.facts if f.tier == "A")
    actor, _ = actor_with(briefing, [reply("My face hurts.", [(opening, "opening", "")])], terms)
    asyncio.run(actor.respond(student("What brings you in?")))
    evidence = actor.evidence()
    assert [e.id for e in evidence] == [f.id for f in c.facts]
    got = next(e for e in evidence if e.id == opening)
    assert (got.disclosed, got.how, got.turn, got.source) == (True, "opening", 1, "history")
    assert all(not e.disclosed for e in evidence if e.id != opening)
    assert all(e.tier in {"A", "B", "C", "D"} for e in evidence)


def test_evidence_includes_what_the_patient_made_up(briefing, terms):
    actor, _ = actor_with(briefing, [
        reply("About a week now.", improvised=["the pain started about a week ago"]),
    ], terms)
    asyncio.run(actor.respond(student("How long has this been going on?")))
    said = [e for e in actor.evidence() if e.source == "said"]
    assert [(e.id, e.text, e.disclosed, e.how, e.turn) for e in said] == [
        ("said.1", "the pain started about a week ago", True, "improvised", 1)]


def test_failing_reply_is_retried_with_the_errors(briefing, terms):
    tokens = TokenCounter()
    actor, responses = actor_with(briefing, [
        reply("*sighs* It hurts."),
        reply("Um, it just hurts, you know?"),
    ], terms, tokens)
    assert asyncio.run(actor.respond(student("How does it feel?"))) == "Um, it just hurts, you know?"
    assert "<validator>" in responses.requests[1]["input"][-1]["content"]
    assert "<validator>" not in responses.requests[0]["input"][-1]["content"]
    assert tokens.steps["actor_reply"].calls == 1
    assert tokens.steps["actor_retry"].calls == 1
    assert actor.turns[-1].attempts == 2 and actor.turns[-1].errors == []


def test_reply_that_keeps_naming_the_diagnosis_is_never_shown(briefing, terms):
    c = compile_briefing(briefing)
    opening = next(f.id for f in c.facts if f.tier == "A")
    actor, _ = actor_with(briefing, [
        reply("It's sinusitis, I'm sure.", [(opening, "opening", "")]),
        reply("Definitely sinusitis.", [(opening, "opening", "")]),
    ], terms)
    assert asyncio.run(actor.respond(student("What do you think it is?"))) == FALLBACK_UTTERANCE
    assert actor.state.revealed == {}  # nothing of the leaking reply is recorded
    assert actor.turns[-1].fallback and actor.state.warnings


def test_minor_leftover_problems_are_cleaned(briefing, terms):
    actor, _ = actor_with(briefing, [
        reply("(shrugs) Not really.", stage="S9"),
        reply("(shrugs) Not really.", stage="S9"),
    ], terms)
    assert asyncio.run(actor.respond(student("Anything else?"))) == "Not really."
    assert actor.state.stage == "S0"
    assert actor.state.warnings and not actor.turns[-1].fallback


def test_response_without_the_tool_call_is_asked_again(briefing, terms):
    actor, responses = actor_with(briefing, [None, reply("Um, it hurts.")], terms)
    assert asyncio.run(actor.respond(student("How does it feel?"))) == "Um, it hurts."
    assert "<validator>" not in responses.requests[1]["input"][-1]["content"]
    assert actor.turns[-1].attempts == 2 and actor.turns[-1].errors == []


def test_no_tool_call_at_all_gives_the_fallback_and_logs_why(briefing, terms, caplog):
    actor, _ = actor_with(briefing, [None, None], terms)
    assert asyncio.run(actor.respond(student("How does it feel?"))) == FALLBACK_UTTERANCE
    assert actor.turns[-1].fallback and actor.state.turn == 1
    assert actor.state.stage == "S0" and actor.state.revealed == {}
    assert "incomplete_reason=max_output_tokens" in caplog.text


# --- Feelings ---------------------------------------------------------------------------


def state_text(request):
    content = request["input"][-1]["content"]
    return content[content.index("<encounter_state>"):content.index("</encounter_state>")]


def test_appraisal_runs_first_and_moves_the_feelings(briefing, terms, case):
    tokens = TokenCounter()
    case.character.trust = TrustTrait.DISTRUSTFUL
    case.character.tension = TensionTrait.ANXIOUS
    actor, responses = actor_with(
        briefing, [reply("Fine. Whatever.")], terms, tokens,
        appraisals=[appraisal("They brushed off my worry.", trust="more_guarded",
                              tension="more_anxious")],
        character=case.character,
    )
    before = actor.state.feelings[Axis.TRUST]
    asyncio.run(actor.respond(student("It's nothing, stop worrying.")))

    # distrustful: one bad message costs 1.5 * STEP of trust
    assert actor.state.feelings[Axis.TRUST] == pytest.approx(min(2.0, before + 0.75))
    assert tokens.steps["appraise"].calls == 1
    assert tokens.steps["actor_reply"].calls == 1
    # the actor sees the updated labels and the reason, never a number
    state = state_text(responses.requests[0])
    assert "How you feel right now:" in state
    assert "tension: very anxious (was anxious)" in state
    assert "What just affected you: They brushed off my worry." in state
    feelings_line = next(line for line in state.splitlines() if line.startswith("How you feel"))
    assert not any(ch.isdigit() for ch in feelings_line)
    assert actor.turns[-1].appraisal == {"tension": 1, "mood": 0, "trust": 1, "shame": 0,
                                         "dominance": 0}
    assert actor.turns[-1].feelings["tension"] == 1.5  # anxious: 1.0 + 1.0 * STEP


def test_appraiser_sees_no_case_facts(briefing, terms):
    actor, responses = actor_with(briefing, [reply("Okay.")], terms)
    asyncio.run(actor.respond(student("Hello")))
    request = responses.appraisal_requests[0]
    assert request["tool_choice"] == {"type": "function", "name": "appraise_turn"}
    system = request["input"][0]["content"]
    assert "<case_facts>" not in system and "sinusitis" not in system.lower()
    assert "<patient_feels>" in request["input"][-1]["content"]
    assert request["prompt_cache_key"] != actor.cache_key


def test_retries_reuse_the_appraisal(briefing, terms):
    actor, responses = actor_with(briefing, [reply("*sighs* It hurts."), reply("It hurts.")],
                                  terms, appraisals=[appraisal(mood="lower")])
    asyncio.run(actor.respond(student("How does it feel?")))
    assert len(responses.requests) == 2 and len(responses.appraisal_requests) == 1
    assert actor.state.feelings[Axis.MOOD] == pytest.approx(0.375)  # even: 0 + 0.75 * 0.5


def test_unusable_appraisal_counts_as_no_change(briefing, terms):
    actor, _ = actor_with(briefing, [reply("Okay.")], terms, appraisals=["not json"])
    start = dict(actor.state.feelings)
    asyncio.run(actor.respond(student("Hello")))
    assert actor.state.feelings == start
    assert any("appraisal unusable" in e for _, errs in actor.state.warnings for e in errs)


def test_appraisal_reason_naming_the_diagnosis_is_dropped(briefing, terms):
    actor, responses = actor_with(
        briefing, [reply("Okay.")], terms,
        appraisals=[appraisal("They think it's sinusitis.", tension="more_anxious")])
    asyncio.run(actor.respond(student("Hello")))
    assert actor.state.last_reason is None
    assert "sinusitis" not in responses.requests[0]["input"][-1]["content"].lower()
    assert actor.state.feelings[Axis.TENSION] > 0  # the judgement itself still counts


# --- Time limits ------------------------------------------------------------------------


def _api_timeout():
    return APITimeoutError(request=httpx.Request("POST", "https://api.openai.com/v1/responses"))


class StallingResponses(FakeResponses):
    """Like FakeResponses, but the actor call (or the appraisal) times out or stalls."""

    def __init__(self, replies, *, actor="ok", appraise="ok"):
        super().__init__(replies)
        self.actor, self.appraise = actor, appraise

    async def create(self, **kwargs):
        mode = self.appraise if kwargs["tool_choice"]["name"] == "appraise_turn" else self.actor
        if mode == "timeout":
            raise _api_timeout()
        if mode == "stall":
            await asyncio.sleep(5)
        return await super().create(**kwargs)


def _stalling_actor(briefing, **modes):
    responses = StallingResponses([reply("Hello.")], **modes)
    actor = ActorPatient(briefing, client=SimpleNamespace(responses=responses),
                         model="test-model")
    return actor, responses


def test_every_call_has_a_time_limit(briefing, terms):
    actor, responses = actor_with(briefing, [reply("Hello.")], terms)
    asyncio.run(actor.respond(student("Hi.")))
    assert responses.requests[0]["timeout"] == actor.call_timeout == 60.0
    assert responses.appraisal_requests[0]["timeout"] == actor.appraiser.timeout == 20.0


def test_time_limits_can_be_set_from_the_environment(briefing, monkeypatch):
    monkeypatch.setenv("ACTOR_CALL_TIMEOUT", "30")
    monkeypatch.setenv("ACTOR_TURN_TIMEOUT", "not a number")
    actor, _ = actor_with(briefing, [])
    assert (actor.call_timeout, actor.turn_timeout) == (30.0, 150.0)


def test_timed_out_turn_raises_and_leaves_the_state_unchanged(briefing):
    actor, _ = _stalling_actor(briefing, actor="timeout")
    before = (actor.state.feelings, actor.state.turn)
    with pytest.raises(PatientTimeout):
        asyncio.run(actor.respond(student("How long has it hurt?")))
    assert (actor.state.feelings, actor.state.turn) == before
    assert actor.state.warnings == [] and actor.turns == []


def test_a_stalled_turn_is_cut_off_at_the_turn_deadline(briefing):
    actor, _ = _stalling_actor(briefing, actor="stall")
    actor.turn_timeout = 0.05
    with pytest.raises(PatientTimeout):
        asyncio.run(actor.respond(student("Hi.")))
    assert actor.state.turn == 0 and not actor._lock.locked()


def test_failed_appraisal_does_not_block_the_reply(briefing):
    actor, _ = _stalling_actor(briefing, appraise="timeout")
    before = actor.state.feelings
    assert asyncio.run(actor.respond(student("Hi."))) == "Hello."
    assert actor.state.feelings == before  # counted as no change
    assert any("appraisal failed (APITimeoutError)" in w
               for _, ws in actor.state.warnings for w in ws)
