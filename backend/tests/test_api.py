import json
from datetime import date

import pytest
from fastapi.testclient import TestClient
from shared import (
    Attitude,
    Case,
    Character,
    Findings,
    HealthKnowledge,
    History,
    Illness,
    Measurement,
    Openness,
    Profile,
    Sex,
    Talkativeness,
    Worry,
)

from backend import main
from backend.cases import LoadedCase, NoCases, load_random_case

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
            talkativeness=Talkativeness.NORMAL, worry=Worry.CALM, openness=Openness.OPEN,
            attitude=Attitude.TRUSTING, health_knowledge=HealthKnowledge.LOW,
        ),
        history=History(allergies=["Penicillin"]),
        findings=Findings(vitals=[
            Measurement(name="Heart rate", value="70", unit="/min", date=date(2020, 1, 1)),
            Measurement(name="Body temperature", value="38.4", unit="Cel", date=VISIT),
        ]),
    )


BRIEFING = {"disclosure": {"A_opening_statement": ["sinus pain", "pain from bright lights"]}}


@pytest.fixture
def client(monkeypatch) -> TestClient:
    monkeypatch.setattr(main, "load_random_case", lambda: LoadedCase(_case(), BRIEFING))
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
    assert main.store.get(sid).vital_checks[0].value == "38.4"  # kept for the actor


def test_unknown_vital_is_rejected(client):
    sid = client.post("/api/sessions").json()["id"]
    assert client.post(f"/api/sessions/{sid}/vitals/cholesterol").status_code == 422


def test_cases_without_briefing_are_skipped(tmp_path):
    cases, briefings = tmp_path / "cases", tmp_path / "briefings"
    cases.mkdir(), briefings.mkdir()
    (cases / "a.json").write_text(_case().model_dump_json())
    with pytest.raises(NoCases):
        load_random_case(cases, briefings)
    (briefings / "a.json").write_text(json.dumps(BRIEFING))
    assert load_random_case(cases, briefings).case.id == "p-1-2021-07-11"


def test_no_cases_gives_a_clear_error(monkeypatch):
    def none():
        raise NoCases("No case with a briefing found")

    monkeypatch.setattr(main, "load_random_case", none)
    res = TestClient(main.app).post("/api/sessions")
    assert res.status_code == 503
    assert "No case" in res.json()["detail"]
