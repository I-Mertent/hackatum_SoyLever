"""The reviewer, with a fake OpenAI client: no network."""

import asyncio
from datetime import date
from types import SimpleNamespace

import httpx
import pytest
from openai import APITimeoutError
from shared import (
    Assessment,
    Case,
    Character,
    Evidence,
    Findings,
    FindingCheck,
    HealthKnowledge,
    History,
    Hypothesis,
    HypothesisReview,
    Illness,
    MissedEvidence,
    Profile,
    RelevantVital,
    Review,
    Sex,
    Talkativeness,
    TokenCounter,
    WorthAsking,
)

from feedback import Reviewer, check_review, clean_review, render_review_input

VISIT = date(2021, 7, 11)


@pytest.fixture
def case() -> Case:
    sinusitis = Illness(name="Viral sinusitis", snomed_code="444814009", onset=VISIT)
    prediabetes = Illness(name="Prediabetes", snomed_code="714628002", onset=date(2012, 1, 1))
    return Case(
        id="p-1", source_patient_id="p-1", visit_date=VISIT,
        reason_for_visit=sinusitis, active_illnesses=[sinusitis, prediabetes],
        main_symptoms=["Sinus Pain"],
        profile=Profile(name="Tom Becker", age=52, sex=Sex.MALE),
        character=Character(talkativeness=Talkativeness.NORMAL,
                            health_knowledge=HealthKnowledge.MEDIUM, tension="calm",
                            mood="even", trust="trusting", shame="unbothered",
                            dominance="cooperative"),
        history=History(), findings=Findings(),
    )


EVIDENCE = [
    Evidence(id="A1", source="history", tier="A", text="pain around the nose and cheeks",
             disclosed=True, how="opening", turn=1),
    Evidence(id="hpi.aggravating_factors", source="history", tier="C",
             text="bending forward", disclosed=True, how="asked", turn=3),
    Evidence(id="C1", source="history", tier="C", text="cough", disclosed=False),
    Evidence(id="D1", source="history", tier="D", text="has used drugs now and then",
             disclosed=False),
    Evidence(id="vital.temperature", source="vital", text="Body temperature: 37.9 Cel",
             disclosed=True, how="checked"),
]

ASSESSMENT = Assessment(differential=[
    Hypothesis(diagnosis="Acute sinusitis", findings_for=["facial pain", "worse bending over"],
               findings_against=["no fever"]),
    Hypothesis(diagnosis="Migraine", findings_for=["headache"], findings_against=[]),
])


def check(finding, ids, status="disclosed", direction="correct"):
    return FindingCheck(finding=finding, evidence_ids=ids, status=status,
                        direction=direction, comment="")


def good_review() -> Review:
    return Review(
        hypotheses=[
            HypothesisReview(
                diagnosis="Acute sinusitis", matches_true_diagnosis=True,
                plausibility="plausible",
                findings_for=[check("facial pain", ["A1"]),
                              check("worse bending over", ["hpi.aggravating_factors"])],
                findings_against=[check("no fever", ["vital.temperature"], "wrong", "correct")],
                missed_evidence=[], comment="Well supported.",
            ),
            HypothesisReview(
                diagnosis="Migraine", matches_true_diagnosis=False,
                plausibility="possible_but_unlikely",
                findings_for=[check("headache", [], "wrong", "correct")],
                findings_against=[],
                missed_evidence=[MissedEvidence(evidence_id="hpi.aggravating_factors",
                                                belongs="against", why="Typical of sinuses.")],
                comment="A reasonable alternative.",
            ),
        ],
        relevant_vitals=[RelevantVital(evidence_id="vital.temperature",
                                       why="A fever points to an infection.")],
        worth_asking=[WorthAsking(evidence_id="C1", why="Supports an infection.")],
        summary="You named the diagnosis, viral sinusitis.",
    )


class FakeResponses:
    def __init__(self, reviews):
        self.reviews, self.requests = list(reviews), []

    async def parse(self, **kwargs):
        self.requests.append(kwargs)
        return SimpleNamespace(
            output_parsed=self.reviews[len(self.requests) - 1],
            usage=SimpleNamespace(
                input_tokens=3000, output_tokens=800,
                input_tokens_details=SimpleNamespace(cached_tokens=1200),
                output_tokens_details=SimpleNamespace(reasoning_tokens=300)),
        )


def reviewer_with(reviews, tokens=None):
    responses = FakeResponses(reviews)
    return Reviewer(client=SimpleNamespace(responses=responses), model="test-model",
                    tokens=tokens), responses


# --- Input ----------------------------------------------------------------------------


def test_input_has_diagnosis_evidence_and_assessment_but_no_conversation(case):
    text = render_review_input(case, EVIDENCE, ASSESSMENT)
    assert "<true_diagnosis>\nViral sinusitis\n</true_diagnosis>" in text
    assert "- Prediabetes" in text and "- Viral sinusitis" not in text  # others only
    assert "[A1] (history, tier A) pain around the nose and cheeks -- disclosed " \
           "(turn 1, said in the opening)" in text
    assert "[D1] (history, tier D) has used drugs now and then -- not disclosed" in text
    assert "[vital.temperature] (vital) Body temperature: 37.9 Cel -- disclosed (checked)" in text
    assert "1. Acute sinusitis\n   Findings for:\n   - facial pain" in text
    assert "2. Migraine" in text and "   (none given)" in text
    assert "Student:" not in text and "Patient:" not in text


def test_intake_items_are_shown_as_known_from_the_start(case):
    age = Evidence(id="intake.age", source="intake", text="Age: 52", disclosed=True,
                   how="intake")
    opening = EVIDENCE[0].model_copy(update={"how": "intake", "turn": None})
    text = render_review_input(case, [age, opening, *EVIDENCE[1:]], ASSESSMENT)
    assert "[intake.age] (intake form) Age: 52 -- disclosed (shown on the intake form)" in text
    assert ("[A1] (history, tier A) pain around the nose and cheeks -- disclosed "
            "(shown on the intake form)") in text


def test_made_up_details_are_shown_as_disclosed_and_can_be_cited(case):
    said = Evidence(id="said.1", source="said", text="the pain started about a week ago",
                    disclosed=True, how="improvised", turn=2)
    text = render_review_input(case, [*EVIDENCE, said], ASSESSMENT)
    assert ("[said.1] (said in the conversation, not in the case) the pain started about "
            "a week ago -- disclosed (turn 2, made up by the patient)") in text
    review = good_review()
    review.hypotheses[0].findings_for[0] = check("facial pain", ["said.1"])
    assert check_review(review, ASSESSMENT, [*EVIDENCE, said]) == []


# --- Checks ---------------------------------------------------------------------------


def test_consistent_review_passes():
    assert check_review(good_review(), ASSESSMENT, EVIDENCE) == []


def test_checks_catch_claims_the_evidence_contradicts():
    bad = good_review()
    first = bad.hypotheses[0]
    first.findings_for[0] = check("facial pain", ["C1"])            # cites undisclosed
    first.findings_for[1] = check("worse bending over", ["nope"])   # unknown id
    first.missed_evidence = [MissedEvidence(evidence_id="D1", belongs="for", why="x")]
    bad.worth_asking = [WorthAsking(evidence_id="A1", why="x")]     # already disclosed
    bad.hypotheses[1].findings_for = []                              # one finding unchecked
    errors = "\n".join(check_review(bad, ASSESSMENT, EVIDENCE))
    assert "marked disclosed but cites no disclosed evidence" in errors
    assert "unknown evidence id 'nope'" in errors
    assert "'D1' was never disclosed" in errors
    assert "worth_asking 'A1' was already disclosed" in errors
    assert "the student gave 1 findings_for but the review checks 0" in errors


def test_relevant_vitals_must_be_vitals():
    bad = good_review()
    bad.relevant_vitals = [RelevantVital(evidence_id="A1", why="x"),
                           RelevantVital(evidence_id="vital.spo2", why="y")]
    errors = "\n".join(check_review(bad, ASSESSMENT, EVIDENCE))
    assert "relevant_vitals 'A1' is not a vital" in errors
    assert "relevant_vitals cites unknown id 'vital.spo2'" in errors  # not measured


def test_clean_keeps_relevant_vitals_once_and_out_of_worth_asking():
    unchecked = Evidence(id="vital.heart_rate", source="vital", text="Heart rate: 104 /min",
                         disclosed=False)
    evidence = [*EVIDENCE, unchecked]
    bad = good_review()
    bad.relevant_vitals = [RelevantVital(evidence_id="vital.temperature", why="fever"),
                           RelevantVital(evidence_id="vital.temperature", why="again"),
                           RelevantVital(evidence_id="vital.heart_rate", why="infection"),
                           RelevantVital(evidence_id="A1", why="not a vital")]
    bad.worth_asking = [WorthAsking(evidence_id="vital.heart_rate", why="x"),
                        WorthAsking(evidence_id="C1", why="y")]
    cleaned = clean_review(bad, evidence)
    assert [v.evidence_id for v in cleaned.relevant_vitals] == ["vital.temperature",
                                                                "vital.heart_rate"]
    assert [w.evidence_id for w in cleaned.worth_asking] == ["C1"]


def test_clean_fixes_statuses_and_drops_what_cannot_be_shown():
    bad = good_review()
    bad.hypotheses[0].findings_for[0] = check("facial pain", ["C1", "nope"])
    bad.worth_asking = [WorthAsking(evidence_id="A1", why="x"),
                        WorthAsking(evidence_id="C1", why="y")]
    cleaned = clean_review(bad, EVIDENCE)
    fc = cleaned.hypotheses[0].findings_for[0]
    assert fc.evidence_ids == ["C1"] and fc.status == "not_elicited"
    assert [w.evidence_id for w in cleaned.worth_asking] == ["C1"]


# --- Reviewer -------------------------------------------------------------------------


def test_review_records_tokens_and_ranks_the_true_diagnosis(case):
    tokens = TokenCounter()
    reviewer, responses = reviewer_with([good_review()], tokens)
    feedback = asyncio.run(reviewer.review(case, EVIDENCE, ASSESSMENT))
    assert feedback.diagnosis == "Viral sinusitis"
    assert feedback.true_diagnosis_rank == 1
    assert feedback.review_issues == []
    step = tokens.steps["review"]
    assert (step.calls, step.input_tokens, step.cached_input_tokens) == (1, 3000, 1200)
    assert (step.output_tokens, step.reasoning_tokens) == (800, 300)
    request = responses.requests[0]
    assert request["text_format"] is Review
    assert request["input"][0]["role"] == "developer"
    assert "<true_diagnosis>" in request["input"][1]["content"]


def test_inconsistent_review_is_asked_again_with_the_problems(case):
    bad = good_review()
    bad.worth_asking = [WorthAsking(evidence_id="A1", why="x")]
    tokens = TokenCounter()
    reviewer, responses = reviewer_with([bad, good_review()], tokens)
    feedback = asyncio.run(reviewer.review(case, EVIDENCE, ASSESSMENT))
    assert "<problems>" in responses.requests[1]["input"][1]["content"]
    assert "worth_asking 'A1' was already disclosed" in responses.requests[1]["input"][1]["content"]
    assert tokens.steps["review_retry"].calls == 1
    assert feedback.review_issues == []


def test_problems_left_after_the_retry_are_cleaned_and_reported(case):
    bad = good_review()
    bad.hypotheses = bad.hypotheses[:1]  # the second diagnosis is not reviewed
    reviewer, _ = reviewer_with([bad, bad])
    feedback = asyncio.run(reviewer.review(case, EVIDENCE, ASSESSMENT))
    assert any("2 diagnoses but the review has 1" in i for i in feedback.review_issues)
    assert feedback.true_diagnosis_rank == 1


def test_assessment_allows_one_to_three_diagnoses():
    with pytest.raises(ValueError):
        Assessment(differential=[])
    with pytest.raises(ValueError):
        Assessment(differential=[Hypothesis(diagnosis=f"d{i}") for i in range(4)])
    with pytest.raises(ValueError):
        Hypothesis(diagnosis="  ")
    assert Hypothesis(diagnosis="x", findings_for=["a", " ", ""]).findings_for == ["a"]


def test_review_call_has_a_time_limit_and_a_timeout_is_a_timeout_error(case):
    reviewer, responses = reviewer_with([good_review()])
    asyncio.run(reviewer.review(case, EVIDENCE, ASSESSMENT))
    assert responses.requests[0]["timeout"] == reviewer.timeout == 120.0

    class Stalled:
        async def parse(self, **kwargs):
            raise APITimeoutError(request=httpx.Request("POST", "https://api.openai.com"))

    stalled = Reviewer(client=SimpleNamespace(responses=Stalled()), model="m")
    with pytest.raises(TimeoutError):
        asyncio.run(stalled.review(case, EVIDENCE, ASSESSMENT))
