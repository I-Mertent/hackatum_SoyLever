import random
from datetime import date

from shared import Character, Findings, Illness, Symptom, Worry

from case_generation.anchor import candidate_visits, cut_off
from case_generation.character import draw_character
from case_generation.fhir import load_bundle
from case_generation.llm import (
    LifestyleFill,
    OfflineCaseLLM,
    PresentIllnessFill,
    ProfileFill,
    SelfTreatmentFill,
    validate_main_symptoms,
    validate_present_illness,
)
from case_generation.organize import active_illnesses, findings, history
from case_generation.pipeline import build_cases
from case_generation.symptoms import SymptomIndex, parse_symptoms


def _load(synthea_output):
    fhir_dir, csv_path = synthea_output
    return load_bundle(fhir_dir / "Anna_Smith.json"), SymptomIndex.load(csv_path)


def test_non_patient_bundles_are_skipped(synthea_output):
    fhir_dir, _ = synthea_output
    assert load_bundle(fhir_dir / "hospitalInformation1.json") is None


def test_billing_is_dropped(synthea_output):
    bundle, _ = _load(synthea_output)
    assert not bundle.of_type("Claim")


def test_parse_symptoms_handles_both_forms():
    assert parse_symptoms("Cough:58:0;fever:1;") == [
        Symptom(name="Cough", severity=58),
        Symptom(name="Fever"),
    ]


def test_candidates_are_first_symptom_visits_only(synthea_output):
    bundle, symptoms = _load(synthea_output)
    visits = candidate_visits(bundle, symptoms)
    # check-up, bronchitis follow-up and symptomless gingivitis are not candidates
    assert [(v.date, v.reason.display) for v in visits] == [
        (date(2018, 1, 10), "Acute bronchitis (disorder)"),
        (date(2020, 9, 1), "Viral sinusitis (disorder)"),
    ]
    assert [s.name for s in visits[0].episode.symptoms] == ["Cough", "Fever", "Fatigue"]


def test_cut_off_hides_the_future(synthea_output):
    bundle, _ = _load(synthea_output)
    known = cut_off(bundle, date(2018, 1, 10))
    assert all(r.start <= date(2018, 1, 10) for r in known.records)
    # resolution after the visit is unknown
    bron = next(r for r in known.records if r.id == "c-bron")
    assert bron.end is None
    # treatment of today is the visit's outcome; earlier prescriptions stay
    assert [m.id for m in known.of_type("MedicationRequest")] == ["m-met"]


def test_illness_resolved_on_visit_day_is_still_active(synthea_output):
    bundle, symptoms = _load(synthea_output)
    day = date(2020, 9, 1)
    names = [i.name for i in active_illnesses(cut_off(bundle, day), day, symptoms)]
    assert names == ["Prediabetes", "Viral sinusitis"]


def test_medical_and_social_are_split(synthea_output):
    bundle, symptoms = _load(synthea_output)
    day = date(2020, 9, 1)
    known = cut_off(bundle, day)
    facts = findings(known, day)
    assert facts.social == ["Stress"]  # Prediabetes "(finding)" is medical
    assert [p.name for p in history(known, day).past_conditions] == [
        "Acute bronchitis",
        "Gingivitis",
    ]
    meds = history(known, day).medications
    assert [m.name for m in meds] == [
        "24 HR Metformin hydrochloride 500 MG Extended Release Oral Tablet",
        "Acetaminophen 325 MG Oral Tablet",
    ]
    assert (meds[0].reason, meds[0].frequency, meds[0].as_needed) == (
        "Prediabetes", "2x per day", False
    )
    assert meds[0].first_date == date(2016, 2, 1)
    assert meds[1].reason is None and meds[1].frequency is None
    assert facts.vitals[0].value == "72"  # latest heart rate *before* the visit
    [stay] = history(known, day).hospitalizations
    assert (stay.kind, stay.reason, stay.start) == ("inpatient", "Pneumonia", date(2017, 3, 1))


def test_character_is_seeded_and_biased():
    anxious = Findings(
        survey={"Generalized anxiety disorder 7 item (GAD-7) total score [Reported.PHQ]": "15"}
    )
    a = draw_character(random.Random("s"), anxious, [])
    b = draw_character(random.Random("s"), anxious, [])
    assert a == b
    draws = [draw_character(random.Random(i), anxious, []).worry for i in range(400)]
    worried = sum(w in (Worry.ANXIOUS, Worry.HYPOCHONDRIAC) for w in draws)
    assert worried > 400 * 0.6  # uniform would be ~50 %; bias gives 6/8 = 75 %


def test_main_symptoms_are_validated():
    symptoms = [Symptom(name="Cough", severity=60), Symptom(name="Fever", severity=30)]
    assert validate_main_symptoms(["cough", "Cough", "Headache"], symptoms) == ["Cough"]
    assert validate_main_symptoms(["Headache"], symptoms) == ["Cough"]


def _lifestyle(**kwargs):
    return LifestyleFill(**({"diet": None, "exercise": None, "sleep": None,
                             "hobbies": []} | kwargs))


def _present_fill(**kwargs):
    return PresentIllnessFill(**({
        "onset_days_before_visit": 3, "quality": None, "location": None,
        "radiation": None, "precipitating": None, "aggravating": None,
        "alleviating": None, "self_treatment": [],
    } | kwargs))


def test_present_illness_never_names_the_diagnosis():
    sinusitis = Illness(
        name="Viral sinusitis", snomed_code="444814009", onset=date(2020, 9, 1),
        symptoms=[Symptom(name="Sinus Pain", severity=70)],
    )
    fill = _present_fill(
        quality="pressure, like my sinusitis from last year",  # leaks -> cut
        location="behind the eyes and around the sinus area",  # "sinus" is a symptom word
        onset_days_before_visit=-2,  # nonsense -> unknown
        self_treatment=[
            SelfTreatmentFill(what="ibuprofen", how_often="twice a day", effect="helps a bit"),
            SelfTreatmentFill(what="sinusitis spray", how_often=None, effect=None),
        ],
    )
    present = validate_present_illness(fill, sinusitis)
    assert present.quality is None
    assert present.location == "behind the eyes and around the sinus area"
    assert present.onset_days_before_visit is None
    assert [t.what for t in present.self_treatment] == ["ibuprofen"]


class FakeLLM(OfflineCaseLLM):
    def __init__(self):
        super().__init__()
        self.profile_inputs = []

    def fill_profile(self, profile, findings, illnesses):
        self.profile_inputs.append((profile, findings, illnesses))
        return ProfileFill(occupation="teacher", lifestyle=_lifestyle(hobbies=["jogging"]))

    def pick_main_symptoms(self, symptoms, character: Character, profile):
        return [symptoms[0].name]


def test_build_cases_end_to_end(synthea_output):
    fhir_dir, csv_path = synthea_output
    llm = FakeLLM()
    cases = build_cases(fhir_dir, csv_path, llm, seed=1)
    assert [c.id for c in cases] == ["p-0001-2018-01-10", "p-0001-2020-09-01"]
    first = cases[0]
    assert first.profile.name == "Anna Smith"
    assert first.profile.age == 27
    assert first.profile.occupation == "teacher"
    assert first.profile.lifestyle.hobbies == ["jogging"]
    assert first.reason_for_visit.name == "Acute bronchitis"
    assert first.main_symptoms == ["Cough"]
    # acetaminophen was prescribed at this visit -> cut
    assert [m.reason for m in first.history.medications] == ["Prediabetes"]
    # same seed, same characters
    assert [c.character for c in build_cases(fhir_dir, csv_path, FakeLLM(), seed=1)] == [
        c.character for c in cases
    ]


def test_token_counter_sums_per_step_and_total():
    from shared import TokenCounter

    counter = TokenCounter()
    counter.add("fill_profile", input_tokens=100, output_tokens=20, cached_input_tokens=40)
    counter.add("fill_profile", input_tokens=110, output_tokens=25)
    counter.add("pick_main_symptoms", input_tokens=80, output_tokens=10, reasoning_tokens=6)
    assert counter.steps["fill_profile"].calls == 2
    assert counter.steps["fill_profile"].total_tokens == 255
    assert counter.total.calls == 3
    assert counter.total.total_tokens == 345
    assert counter.total.cached_input_tokens == 40
    assert "TOTAL" in counter.summary()


def test_openai_calls_record_tokens():
    from types import SimpleNamespace

    from shared import Profile, Sex, TokenCounter

    from case_generation.llm import OpenAICaseLLM

    usage = SimpleNamespace(
        input_tokens=300,
        output_tokens=50,
        input_tokens_details=SimpleNamespace(cached_tokens=100),
        output_tokens_details=SimpleNamespace(reasoning_tokens=20),
    )
    response = SimpleNamespace(
        output_parsed=ProfileFill(occupation="baker", lifestyle=_lifestyle()), usage=usage
    )
    llm = OpenAICaseLLM.__new__(OpenAICaseLLM)  # skip key check, no network
    llm.model, llm.tokens = "test-model", TokenCounter()
    llm.client = SimpleNamespace(
        responses=SimpleNamespace(parse=lambda **kwargs: response)
    )
    llm.fill_profile(Profile(name="A", age=30, sex=Sex.FEMALE), Findings(), [])
    step = llm.tokens.steps["fill_profile"]
    assert (step.calls, step.input_tokens, step.cached_input_tokens) == (1, 300, 100)
    assert (step.output_tokens, step.reasoning_tokens) == (50, 20)

    response.output_parsed = _present_fill(quality="dull ache")
    illness = Illness(name="Acute bronchitis", snomed_code="10509002", onset=date(2018, 1, 10))
    present = llm.describe_present_illness(
        illness, [], Character(talkativeness="normal", worry="calm", openness="open",
                               attitude="trusting", health_knowledge="low"),
        Profile(name="A", age=30, sex=Sex.FEMALE),
    )
    assert present.quality == "dull ache"
    assert llm.tokens.steps["describe_present_illness"].calls == 1
