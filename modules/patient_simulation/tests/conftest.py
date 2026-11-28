"""A hand-built case and glossary.

Today: viral sinusitis. The patient had a sinus infection before (2018, treated with
amoxicillin), so that episode must only appear in tier D and never by name.
"""

from datetime import date

import pytest
from shared import (
    Case,
    Character,
    Event,
    Findings,
    History,
    Hospitalization,
    Illness,
    Lifestyle,
    Medication,
    PastCondition,
    PresentIllness,
    Profile,
    SelfTreatment,
    Sex,
    Symptom,
)

from patient_simulation.briefing.glossary import Entry, Glossary, Kind, Plain

SINUSITIS = "Viral sinusitis"


def entry(low, medium=None, informed=None, severity="moderate", memorable=True,
          sensitive=False, gynecologic=False, procedure_type=None):
    return Entry(
        plain=Plain(low=low, medium=medium or low, reads_up_online=informed or medium or low),
        severity=severity, memorable=memorable, sensitive=sensitive,
        gynecologic=gynecologic, procedure_type=procedure_type,
    )


@pytest.fixture
def glossary() -> Glossary:
    g = Glossary()
    for kind, term, e in [
        (Kind.CONDITION, SINUSITIS, entry("a cold in the head", "sinus infection", "sinusitis")),
        (Kind.CONDITION, "Prediabetes", entry("sugar a bit high", "borderline diabetes",
                                              "prediabetes")),
        (Kind.CONDITION, "Hyperlipidemia", entry("fat in the blood too high", "high cholesterol",
                                                 "hyperlipidemia")),
        (Kind.CONDITION, "Appendicitis", entry("inflamed gut", "appendicitis", severity="major")),
        (Kind.SYMPTOM, "Sinus Pain", entry("pain around the nose and cheeks")),
        (Kind.SYMPTOM, "Headache", entry("headache")),
        (Kind.SYMPTOM, "Facial Swelling", entry("swollen face")),
        (Kind.SYMPTOM, "Cough", entry("cough")),
        (Kind.SYMPTOM, "Fatigue", entry("tiredness")),
        (Kind.PROCEDURE, "Appendectomy", entry("operation to remove the appendix",
                                               severity="major", procedure_type="surgery")),
        (Kind.PROCEDURE, "Medication reconciliation", entry("medication check", memorable=False,
                                                            procedure_type="other")),
        (Kind.MEDICATION, "Simvastatin 10 MG Oral Tablet",
         entry("a pill for blood fats", "simvastatin, a cholesterol pill", "simvastatin 10 mg")),
        (Kind.MEDICATION, "Amoxicillin 500 MG Oral Capsule", entry("antibiotics")),
        (Kind.VACCINE, "Influenza, seasonal, injectable, preservative free", entry("flu shot")),
        (Kind.ALLERGY, "Allergy to mould", entry("allergic to mould")),
    ]:
        g.add(kind, term, e)
    return g


@pytest.fixture
def case() -> Case:
    today = date(2024, 3, 10)
    sinusitis = Illness(
        name=SINUSITIS, snomed_code="444814009", onset=today,
        symptoms=[
            Symptom(name="Sinus Pain", severity=70),
            Symptom(name="Headache", severity=40),
            Symptom(name="Facial Swelling", severity=0),
            Symptom(name="Cough", severity=9),
        ],
    )
    return Case(
        id="p-test-2024-03-10",
        source_patient_id="p-test",
        visit_date=today,
        reason_for_visit=sinusitis,
        active_illnesses=[
            Illness(name="Prediabetes", snomed_code="714628002", onset=date(2015, 1, 1)),
            Illness(name="Hyperlipidemia", snomed_code="55822004", onset=date(2016, 1, 1),
                    symptoms=[Symptom(name="Fatigue", severity=80)]),
            sinusitis,
        ],
        main_symptoms=["Sinus Pain"],
        present_illness=PresentIllness(
            onset_days_before_visit=4,
            quality="pressure, like my head is full",
            location="behind the cheeks and eyes",
            aggravating="bending forward",
            self_treatment=[SelfTreatment(what="ibuprofen", how_often="twice a day",
                                          effect="helps a little")],
        ),
        profile=Profile(
            name="Tom Becker", age=52, sex=Sex.MALE, marital_status="Married",
            education="higher education", occupation="bus driver",
            lifestyle=Lifestyle(diet="lots of takeaway", exercise="walks the dog daily",
                                sleep="sleeps about 6 hours", hobbies=["fishing"]),
        ),
        character=Character(talkativeness="chatty", health_knowledge="medium",
                            tension="calm", mood="even", trust="trusting", shame="unbothered", dominance="cooperative"),
        history=History(
            past_conditions=[
                PastCondition(name=SINUSITIS, onset=date(2018, 2, 1), end=date(2018, 2, 20)),
                PastCondition(name="Appendicitis", onset=date(2000, 5, 1), end=date(2000, 5, 9)),
            ],
            medications=[
                Medication(name="Simvastatin 10 MG Oral Tablet", first_date=date(2016, 2, 1),
                           last_date=date(2023, 9, 1), count=8, reason="Hyperlipidemia",
                           frequency="1x per day"),
                Medication(name="Amoxicillin 500 MG Oral Capsule", first_date=date(2018, 2, 1),
                           last_date=date(2018, 2, 1), reason=SINUSITIS, frequency="3x per day"),
                Medication(name="Unlisted 5 MG Oral Tablet", first_date=date(2023, 1, 1),
                           last_date=date(2024, 1, 1), reason="Prediabetes"),
            ],
            allergies=["Allergy to mould"],
            procedures=[
                Event(name="Appendectomy", last_date=date(2000, 5, 2)),
                Event(name="Medication reconciliation", last_date=date(2023, 9, 1), count=4),
            ],
            immunizations=[Event(name="Influenza, seasonal, injectable, preservative free",
                                 last_date=date(2023, 10, 1), count=6)],
            hospitalizations=[Hospitalization(kind="inpatient", reason="Appendicitis",
                                              start=date(2000, 5, 1), end=date(2000, 5, 9))],
        ),
        findings=Findings(
            social=["Received higher education", "Full-time employment", "Stress"],
            survey={
                "Tobacco smoking status": "Never smoked tobacco (finding)",
                "Total score [AUDIT-C]": "1",
                "Total score [DAST-10]": "2",
                "Stress level": "Quite a bit",
                "Housing status": "I have housing",
                "How many people are living or staying at this address [#]": "3",
                "Primary insurance": "Private insurance",
                "Within the last year, have you been afraid of your partner or ex-partner": "No",
            },
        ),
    )
