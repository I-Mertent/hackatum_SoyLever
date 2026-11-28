import json
from datetime import date
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from shared import (
    Case,
    Character,
    Findings,
    HealthKnowledge,
    History,
    Illness,
    Measurement,
    Profile,
    Sex,
    Talkativeness,
    TokenCounter,
)

from backend import main
from backend.cases import ActorNotConfigured, LoadedCase, NoCases, new_patient

VISIT = date(2021, 7, 11)


def _case() -> Case:
    sinusitis = Illness(name="Viral sinusitis", snomed_code="444814009", onset=VISIT)
    return Case(
        id="p-1-2021-07-11",
        source_patient_id="p-1",
        visit_date=VISIT,
        reason_for_visit=sinusitis,
        active_illnesses=[sinusitis],
        main_symptoms=["Sinus Pain"],
        profile=Profile(name="Anna Smith", age=58, sex=Sex.FEMALE, occupation="unknown"),
        character=Character(
            talkativeness=Talkativeness.NORMAL, health_knowledge=HealthKnowledge.LOW,
            tension="calm", mood="even", trust="trusting", shame="unbothered", dominance="cooperative",
        ),
        history=History(allergies=["Penicillin"]),
        findings=Findings(vitals=[
            Measurement(name="Heart rate", value="70", unit="/min", date=date(2020, 1, 1)),
            Measurement(name="Body temperature", value="38.4", unit="Cel", date=VISIT),
        ]),
    )


BRIEFING = {"disclosure": {"A_opening_statement": ["sinus pain", "pain from bright lights"]}}


class EchoPatient:
    def __init__(self):
        self.checks = []

    async def reply(self, history):
        yield "Hello, doctor."

    def note_vital_check(self, kind):
        self.checks.append(kind)


@pytest.fixture
def client(monkeypatch) -> TestClient:
    monkeypatch.setattr(
        main, "new_patient", lambda tokens: (LoadedCase(_case(), BRIEFING), EchoPatient())
    )
    return TestClient(main.app)


def test_intake_shows_only_what_the_doctor_knows(client):
    res = client.post("/api/sessions")
    assert res.status_code == 200
    body = res.json()
    assert body["intake"] == {
        "name": "Anna Smith", "age": 58, "sex": "female", "occupation": None,
        "reason_for_visit": "Sinus pain, pain from bright lights",
    }
    assert body["vital_checks"] == []
    text = json.dumps(body).lower()
    for secret in ("sinusitis", "444814009", "penicillin", "38.4"):
        assert secret not in text


def test_vitals_are_revealed_one_by_one(client):
    sid = client.post("/api/sessions").json()["id"]
    temp = client.post(f"/api/sessions/{sid}/vitals/temperature").json()
    assert (temp["kind"], temp["value"], temp["unit"]) == ("temperature", "38.4", "Cel")
    # only an old check-up value -> not measured today
    hr = client.post(f"/api/sessions/{sid}/vitals/heart_rate").json()
    assert hr["value"] is None
    # checking again returns the first result, not a second check
    again = client.post(f"/api/sessions/{sid}/vitals/temperature").json()
    assert again == temp
    checks = client.get(f"/api/sessions/{sid}").json()["vital_checks"]
    assert [c["kind"] for c in checks] == ["temperature", "heart_rate"]
    session = main.store.get(sid)
    assert session.vital_checks[0].value == "38.4"
    # the patient is told about each check once, never about the result
    assert session.responder.checks == ["temperature", "heart_rate"]


def test_chat_reply_is_stored(client):
    sid = client.post("/api/sessions").json()["id"]
    res = client.post(f"/api/sessions/{sid}/messages", json={"content": "Hi"})
    assert res.status_code == 200 and res.text == "Hello, doctor."
    roles = [m["role"] for m in client.get(f"/api/sessions/{sid}").json()["messages"]]
    assert roles == ["student", "patient"]


class BrokenPatient(EchoPatient):
    async def reply(self, history):
        raise RuntimeError("model down")
        yield  # an async generator, like a real responder


def test_failed_reply_is_a_clean_error_and_leaves_no_message(monkeypatch):
    monkeypatch.setattr(
        main, "new_patient", lambda tokens: (LoadedCase(_case(), BRIEFING), BrokenPatient())
    )
    http = TestClient(main.app)
    sid = http.post("/api/sessions").json()["id"]
    res = http.post(f"/api/sessions/{sid}/messages", json={"content": "Hi"})
    assert res.status_code == 502
    assert res.json()["detail"] == "The patient could not respond."
    assert http.get(f"/api/sessions/{sid}").json()["messages"] == []


class SlowPatient(EchoPatient):
    async def reply(self, history):
        raise TimeoutError("the patient took too long to reply")  # like PatientTimeout
        yield


def test_timed_out_reply_is_a_504_and_leaves_no_message(monkeypatch):
    monkeypatch.setattr(
        main, "new_patient", lambda tokens: (LoadedCase(_case(), BRIEFING), SlowPatient())
    )
    http = TestClient(main.app)
    sid = http.post("/api/sessions").json()["id"]
    res = http.post(f"/api/sessions/{sid}/messages", json={"content": "Hi"})
    assert res.status_code == 504
    assert "send your message again" in res.json()["detail"]
    assert http.get(f"/api/sessions/{sid}").json()["messages"] == []


def test_unknown_vital_is_rejected(client):
    sid = client.post("/api/sessions").json()["id"]
    assert client.post(f"/api/sessions/{sid}/vitals/cholesterol").status_code == 422


class FakeResponses:
    """Answers every turn with one scripted ``patient_turn`` (as in test_actor.py)."""

    def __init__(self, utterance):
        self.utterance, self.requests = utterance, []

    async def create(self, **kwargs):
        self.requests.append(kwargs)
        turn = {"student_act": "greeting", "topics_addressed": [], "disclose": [],
                "stage": "S0", "prompts_done": [], "improvised": [],
                "encounter_over": False, "utterance": self.utterance}
        return SimpleNamespace(
            output=[SimpleNamespace(type="function_call", name="patient_turn",
                                    arguments=json.dumps(turn))],
            usage=SimpleNamespace(input_tokens=500, output_tokens=40,
                                  input_tokens_details=None, output_tokens_details=None),
        )


@pytest.fixture
def data_dirs(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    monkeypatch.setenv("ACTOR_MODEL", "test-model")
    cases_dir, briefings_dir = tmp_path / "cases", tmp_path / "briefings"
    cases_dir.mkdir(), briefings_dir.mkdir()
    return cases_dir, briefings_dir


def _add(dirs, name, briefing):
    (dirs[0] / name).write_text(_case().model_dump_json())
    (dirs[1] / name).write_text(json.dumps(briefing))


def test_actor_plays_the_case_and_counts_tokens(data_dirs, monkeypatch):
    _add(data_dirs, "a.json", BRIEFING)
    _add(data_dirs, "b.json", {"disclosure": {}})  # nothing to present -> skipped
    (data_dirs[0] / "c.json").write_text(_case().model_dump_json())  # no briefing
    fake = SimpleNamespace(responses=FakeResponses("It's my face, it hurts."))
    monkeypatch.setattr(main, "new_patient", lambda tokens: new_patient(
        tokens, *data_dirs, client=fake))
    monkeypatch.setattr(main, "tokens", TokenCounter())
    http = TestClient(main.app)
    for _ in range(3):  # whatever the shuffle, the unplayable case is never picked
        sid = http.post("/api/sessions").json()["id"]
        assert main.store.get(sid).responder.forbidden  # diagnosis guard is on
    res = http.post(f"/api/sessions/{sid}/messages", json={"content": "Hello"})
    assert res.text == "It's my face, it hurts."
    assert main.tokens.steps["actor_reply"].calls == 1


def test_only_unplayable_cases_give_no_cases(data_dirs):
    _add(data_dirs, "b.json", {"disclosure": {}})
    with pytest.raises(NoCases):
        new_patient(TokenCounter(), *data_dirs, client=object())


def test_actor_needs_an_api_key(data_dirs, monkeypatch):
    _add(data_dirs, "a.json", BRIEFING)
    monkeypatch.delenv("OPENAI_API_KEY")
    with pytest.raises(ActorNotConfigured):
        new_patient(TokenCounter(), *data_dirs)


@pytest.mark.parametrize("error", [NoCases("No case found"),
                                   ActorNotConfigured("set OPENAI_API_KEY")])
def test_missing_setup_gives_a_clear_error(monkeypatch, error):
    def fail(tokens):
        raise error

    monkeypatch.setattr(main, "new_patient", fail)
    res = TestClient(main.app).post("/api/sessions")
    assert res.status_code == 503
    assert res.json()["detail"] == str(error)


# --- End of the visit: assessment and feedback ------------------------------------------


class FakeReviewer:
    """Records what it was asked to review and returns a fixed feedback."""

    def __init__(self, fail=False):
        self.fail, self.calls = fail, []

    async def review(self, case, evidence, assessment):
        self.calls.append((case, evidence, assessment))
        if self.fail:
            raise RuntimeError("model down")
        from shared import Feedback, Review
        return Feedback(diagnosis=case.reason_for_visit.name, true_diagnosis_rank=1,
                        review=Review(hypotheses=[], relevant_vitals=[], worth_asking=[],
                                      summary="Good."),
                        evidence=evidence)


ASSESSMENT = {"differential": [
    {"diagnosis": "Acute sinusitis", "findings_for": ["facial pain"],
     "findings_against": ["no fever"]},
    {"diagnosis": "Migraine", "findings_for": ["light hurts"]},
]}


@pytest.fixture
def reviewer(monkeypatch):
    fake = FakeReviewer()
    monkeypatch.setattr(main, "new_reviewer", lambda tokens: fake)
    return fake


def test_assessment_ends_the_visit_and_returns_feedback(client, reviewer):
    sid = client.post("/api/sessions").json()["id"]
    client.post(f"/api/sessions/{sid}/vitals/temperature")
    # no feedback (and no diagnosis) before the visit ends
    assert client.get(f"/api/sessions/{sid}/feedback").status_code == 404

    res = client.post(f"/api/sessions/{sid}/assessment", json=ASSESSMENT)
    assert res.status_code == 200
    assert res.json()["diagnosis"] == "Viral sinusitis"
    assert client.get(f"/api/sessions/{sid}/feedback").json() == res.json()

    session = client.get(f"/api/sessions/{sid}").json()
    assert session["ended"] is True
    assert session["assessment"]["differential"][1]["diagnosis"] == "Migraine"
    # the visit is closed
    assert client.post(f"/api/sessions/{sid}/messages",
                       json={"content": "One more thing"}).status_code == 409
    assert client.post(f"/api/sessions/{sid}/vitals/spo2").status_code == 409
    assert client.put(f"/api/sessions/{sid}/notes", json={"content": "x"}).status_code == 409
    assert client.post(f"/api/sessions/{sid}/assessment", json=ASSESSMENT).status_code == 409


def test_reviewer_gets_vitals_as_evidence(client, reviewer):
    sid = client.post("/api/sessions").json()["id"]
    client.post(f"/api/sessions/{sid}/vitals/temperature")
    client.post(f"/api/sessions/{sid}/assessment", json=ASSESSMENT)
    _, evidence, assessment = reviewer.calls[0]
    temp = next(e for e in evidence if e.id == "vital.temperature")
    assert (temp.text, temp.disclosed, temp.how) == ("Body temperature: 38.4 Cel", True, "checked")
    # heart rate was only measured at an old check-up: nothing to learn today
    assert not any(e.id == "vital.heart_rate" for e in evidence)
    assert assessment.differential[0].findings_against == ["no fever"]


def test_unchecked_visit_day_vitals_are_undisclosed_evidence(client, reviewer):
    sid = client.post("/api/sessions").json()["id"]
    client.post(f"/api/sessions/{sid}/assessment", json=ASSESSMENT)
    temp = next(e for e in reviewer.calls[0][1] if e.id == "vital.temperature")
    assert temp.disclosed is False and temp.how is None


@pytest.mark.parametrize("bad", [
    {"differential": []},
    {"differential": [{"diagnosis": f"d{i}"} for i in range(4)]},
    {"differential": [{"diagnosis": "  "}]},
])
def test_invalid_assessment_is_rejected_and_the_visit_stays_open(client, reviewer, bad):
    sid = client.post("/api/sessions").json()["id"]
    assert client.post(f"/api/sessions/{sid}/assessment", json=bad).status_code == 422
    assert client.get(f"/api/sessions/{sid}").json()["ended"] is False


def test_failed_review_can_be_retried(client, monkeypatch):
    failing, working = FakeReviewer(fail=True), FakeReviewer()
    monkeypatch.setattr(main, "new_reviewer", lambda tokens: failing)
    sid = client.post("/api/sessions").json()["id"]
    res = client.post(f"/api/sessions/{sid}/assessment", json=ASSESSMENT)
    assert res.status_code == 502
    assert client.get(f"/api/sessions/{sid}").json()["ended"] is True
    monkeypatch.setattr(main, "new_reviewer", lambda tokens: working)
    assert client.post(f"/api/sessions/{sid}/feedback").json()["diagnosis"] == "Viral sinusitis"


def test_timed_out_review_is_a_504_and_can_be_retried(client, monkeypatch):
    class SlowReviewer(FakeReviewer):
        async def review(self, case, evidence, assessment):
            raise TimeoutError("the review took too long")

    monkeypatch.setattr(main, "new_reviewer", lambda tokens: SlowReviewer())
    sid = client.post("/api/sessions").json()["id"]
    res = client.post(f"/api/sessions/{sid}/assessment", json=ASSESSMENT)
    assert res.status_code == 504
    monkeypatch.setattr(main, "new_reviewer", lambda tokens: FakeReviewer())
    assert client.post(f"/api/sessions/{sid}/feedback").status_code == 200


def test_review_needs_an_api_key(client, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    sid = client.post("/api/sessions").json()["id"]
    res = client.post(f"/api/sessions/{sid}/assessment", json=ASSESSMENT)
    assert res.status_code == 503
    assert "OPENAI_API_KEY" in res.json()["detail"]
    assert client.get(f"/api/sessions/{sid}").json()["ended"] is False  # can submit later


class PatientWithEvidence(EchoPatient):
    """A responder that reports the briefing facts, like ActorPatient.evidence()."""

    def evidence(self):
        from shared import Evidence

        def fact(fid, tier, text, **got):
            return Evidence(id=fid, source="history", tier=tier, text=text,
                            disclosed=bool(got), **got)

        return [
            fact("A1", "A", "sinus pain"),                                  # never said
            fact("A2", "A", "pain from bright lights", how="opening", turn=1),
            fact("C1", "C", "cough"),
            fact("sh.sex_assigned_at_birth", "C", "female"),
            fact("sh.occupation", "C", "librarian"),
        ]


def test_what_the_intake_shows_counts_as_known(monkeypatch, reviewer):
    monkeypatch.setattr(main, "new_patient", lambda tokens: (
        LoadedCase(_case(), BRIEFING), PatientWithEvidence()))
    http = TestClient(main.app)
    sid = http.post("/api/sessions").json()["id"]
    http.post(f"/api/sessions/{sid}/assessment", json=ASSESSMENT)
    ev = {e.id: e for e in reviewer.calls[0][1]}
    # the intake tile's own fields (this case shows no occupation)
    assert (ev["intake.age"].text, ev["intake.age"].disclosed) == ("Age: 58", True)
    assert ev["intake.sex"].text == "Sex: female"
    assert "intake.occupation" not in ev
    # the opening complaint is on the tile as the reason for visit
    assert (ev["A1"].disclosed, ev["A1"].how, ev["A1"].turn) == (True, "intake", None)
    assert (ev["A2"].how, ev["A2"].turn) == ("opening", 1)  # said in the chat: kept as is
    # briefing facts the tile repeats; occupation only if the tile shows one
    assert (ev["sh.sex_assigned_at_birth"].disclosed, ev["sh.sex_assigned_at_birth"].how) == (
        True, "intake")
    assert ev["sh.occupation"].disclosed is False
    assert ev["C1"].disclosed is False


def test_intake_occupation_is_known_when_shown(monkeypatch, reviewer):
    case = _case()
    case.profile.occupation = "librarian"
    monkeypatch.setattr(main, "new_patient", lambda tokens: (
        LoadedCase(case, BRIEFING), PatientWithEvidence()))
    http = TestClient(main.app)
    sid = http.post("/api/sessions").json()["id"]
    http.post(f"/api/sessions/{sid}/assessment", json=ASSESSMENT)
    ev = {e.id: e for e in reviewer.calls[0][1]}
    assert ev["intake.occupation"].text == "Occupation: librarian"
    assert (ev["sh.occupation"].disclosed, ev["sh.occupation"].how) == (True, "intake")
