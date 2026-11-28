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
