"""A tiny hand-built Synthea-like patient (FHIR bundle + symptoms CSV).

Timeline (born 1990-06-01):
  2015-03-10  Prediabetes (finding), never resolved          -> medical, active
  2015-03-10  Stress (finding), never resolved               -> social, active
  2016-02-01  check-up visit                                 -> not a candidate
  2016-02-01  metformin for prediabetes, 2x per day          -> medication with reason
  2017-03-01  inpatient stay for pneumonia                   -> hospitalization
  2018-01-10  bronchitis visit, resolved 2018-01-24          -> candidate (has symptoms)
  2018-01-10  acetaminophen prescribed at that visit         -> visit outcome, cut
  2018-01-17  bronchitis follow-up visit                     -> not a candidate
  2019-05-05  gingivitis "problem" visit, no symptoms        -> not a candidate
  2020-09-01  sinusitis visit, resolved the same day         -> candidate
  2017-06-01  check-up vitals: heart rate 72, BP 131/84       -> baseline for both visits
  2022-01-01  future-only data (heart rate)                  -> cut for both visits
"""

import json
from pathlib import Path

import pytest

PATIENT_ID = "p-0001"


def _condition(cid, code, display, onset, end=None):
    r = {
        "resourceType": "Condition",
        "id": cid,
        "code": {"coding": [{"code": code, "display": display}]},
        "onsetDateTime": f"{onset}T10:00:00+00:00",
    }
    if end:
        r["abatementDateTime"] = f"{end}T10:00:00+00:00"
    return r


def _encounter(eid, display, day, reason_code=None, reason_display=None, cls="AMB"):
    r = {
        "resourceType": "Encounter",
        "id": eid,
        "class": {"code": cls},
        "type": [{"coding": [{"code": "x", "display": display}]}],
        "period": {"start": f"{day}T09:00:00+00:00", "end": f"{day}T09:30:00+00:00"},
    }
    if reason_code:
        r["reasonCode"] = [{"coding": [{"code": reason_code, "display": reason_display}]}]
    return r


def _observation(oid, display, day, value, unit, category="vital-signs"):
    return {
        "resourceType": "Observation",
        "id": oid,
        "category": [{"coding": [{"code": category}]}],
        "code": {"coding": [{"code": oid, "display": display}]},
        "effectiveDateTime": f"{day}T09:00:00+00:00",
        "valueQuantity": {"value": value, "unit": unit},
    }


BRONCHITIS = ("10509002", "Acute bronchitis (disorder)")
SINUSITIS = ("444814009", "Viral sinusitis (disorder)")
GINGIVITIS = ("66383009", "Gingivitis (disorder)")


@pytest.fixture
def synthea_output(tmp_path: Path) -> tuple[Path, Path]:
    resources = [
        {
            "resourceType": "Patient",
            "id": PATIENT_ID,
            "name": [{"given": ["Anna123"], "family": "Smith456"}],
            "gender": "female",
            "birthDate": "1990-06-01",
            "maritalStatus": {"text": "Married"},
        },
        _condition("c-pre", "714628002", "Prediabetes (finding)", "2015-03-10"),
        _condition("c-stress", "73595000", "Stress (finding)", "2015-03-10"),
        _encounter("e-check", "Encounter for check up (procedure)", "2016-02-01"),
        {
            "resourceType": "MedicationRequest",
            "id": "m-met",
            "medicationCodeableConcept": {
                "coding": [{"code": "860975", "display": "24 HR Metformin hydrochloride 500 MG Extended Release Oral Tablet"}]
            },
            "authoredOn": "2016-02-01T09:20:00+00:00",
            "reasonReference": [{"display": "Prediabetes (finding)"}],
            "dosageInstruction": [
                {"timing": {"repeat": {"frequency": 2, "period": 1.0, "periodUnit": "d"}},
                 "asNeededBoolean": False}
            ],
        },
        _encounter("e-imp", "Hospital admission (procedure)", "2017-03-01",
                   "233604007", "Pneumonia (disorder)", cls="IMP"),
        _encounter("e-bron", "Encounter for symptom (procedure)", "2018-01-10", *BRONCHITIS),
        _condition("c-bron", *BRONCHITIS, "2018-01-10", end="2018-01-24"),
        {
            "resourceType": "MedicationRequest",
            "id": "m-1",
            "medicationCodeableConcept": {
                "coding": [{"code": "313782", "display": "Acetaminophen 325 MG Oral Tablet"}]
            },
            "authoredOn": "2018-01-10T09:20:00+00:00",
        },
        _encounter("e-bron2", "Encounter for symptom (procedure)", "2018-01-17", *BRONCHITIS),
        _encounter("e-ging", "Encounter for problem (procedure)", "2019-05-05", *GINGIVITIS),
        _condition("c-ging", *GINGIVITIS, "2019-05-05", end="2019-05-20"),
        _encounter("e-sin", "Encounter for symptom (procedure)", "2020-09-01", *SINUSITIS),
        _condition("c-sin", *SINUSITIS, "2020-09-01", end="2020-09-01"),
        _observation("o-hr1", "Heart rate", "2017-06-01", 72, "/min"),
        _observation("o-hr2", "Heart rate", "2022-01-01", 99, "/min"),
        {  # spelled as Synthea writes it
            "resourceType": "Observation",
            "id": "o-bp",
            "category": [{"coding": [{"code": "vital-signs"}]}],
            "code": {"coding": [{"code": "85354-9", "display": "Blood pressure panel with all children optional"}]},
            "effectiveDateTime": "2017-06-01T09:00:00+00:00",
            "component": [
                {"code": {"coding": [{"display": "Diastolic Blood Pressure"}]},
                 "valueQuantity": {"value": 84, "unit": "mm[Hg]"}},
                {"code": {"coding": [{"display": "Systolic Blood Pressure"}]},
                 "valueQuantity": {"value": 131, "unit": "mm[Hg]"}},
            ],
        },
        _observation(
            "o-gad", "Generalized anxiety disorder 7 item (GAD-7) total score [Reported.PHQ]",
            "2017-06-01", 15, "{score}", category="survey",
        ),
        {"resourceType": "Claim", "id": "claim-1"},
    ]
    fhir_dir = tmp_path / "fhir"
    fhir_dir.mkdir()
    bundle = {"resourceType": "Bundle", "entry": [{"resource": r} for r in resources]}
    (fhir_dir / "Anna_Smith.json").write_text(json.dumps(bundle))
    (fhir_dir / "hospitalInformation1.json").write_text(
        json.dumps({"resourceType": "Bundle", "entry": [{"resource": {"resourceType": "Organization", "id": "o"}}]})
    )

    header = "PATIENT,GENDER,RACE,ETHNICITY,AGE_BEGIN,AGE_END,PATHOLOGY,NUM_SYMPTOMS,SYMPTOMS\n"
    rows = [
        f"{PATIENT_ID},F,white,nonhispanic,24,,Prediabetes (finding),0,",
        f"{PATIENT_ID},F,white,nonhispanic,27,27,Acute bronchitis (disorder),3,Cough:60:0;Fever:30:0;Fatigue:45:0",
        f"{PATIENT_ID},F,white,nonhispanic,28,28,Gingivitis (disorder),0,",
        f"{PATIENT_ID},F,white,nonhispanic,30,30,Viral sinusitis (disorder),2,Sinus Pain:70:0;fever:1",
    ]
    csv_path = tmp_path / "symptoms.csv"
    csv_path.write_text(header + "\n".join(rows) + "\n")
    return fhir_dir, csv_path
