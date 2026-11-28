import random
from datetime import date

from shared import (
    VITAL_NAMES,
    Character,
    Findings,
    Illness,
    Measurement,
    MoodTrait,
    Symptom,
    TensionTrait,
)

from case_generation.anchor import candidate_visits, cut_off
from case_generation.character import draw_character
from case_generation.fhir import load_bundle
from case_generation.llm import (
    LifestyleFill,
    OfflineCaseLLM,
    PresentIllnessFill,
    ProfileFill,
    SelfTreatmentFill,
    ShiftFill,
    SymptomEffectFill,
    VitalEffectsFill,
    validate_main_symptoms,
    validate_present_illness,
    validate_vital_effects,
)
from case_generation.organize import active_illnesses, findings, history
from case_generation.pipeline import build_cases, select_visits
from case_generation.vitals import (
    NORMAL,
    Shift,
    Vital,
    VitalEffects,
    as_measurements,
    baseline,
    draw_vitals,
)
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


def test_candidates_outside_the_age_range_are_skipped(synthea_output):
    bundle, symptoms = _load(synthea_output)  # born 1990-06-01: visits at 27 and 30
    assert [v.date for v in candidate_visits(bundle, symptoms, min_age=28)] == [
        date(2020, 9, 1)
    ]
    assert [v.date for v in candidate_visits(bundle, symptoms, max_age=29)] == [
        date(2018, 1, 10)
    ]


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
    vitals = {m.name: m.value for m in facts.vitals}
    assert vitals["Heart rate"] == "72"  # latest heart rate *before* the visit
    assert vitals["Blood pressure"] == "131/84"  # Synthea's "Systolic Blood Pressure"
    [stay] = history(known, day).hospitalizations
    assert (stay.kind, stay.reason, stay.start) == ("inpatient", "Pneumonia", date(2017, 3, 1))


def test_character_is_seeded_and_biased():
    anxious = Findings(
        survey={"Generalized anxiety disorder 7 item (GAD-7) total score [Reported.PHQ]": "15"}
    )
    a = draw_character(random.Random("s"), anxious, [])
    b = draw_character(random.Random("s"), anxious, [])
    assert a == b
    draws = [draw_character(random.Random(i), anxious, []).tension for i in range(400)]
    worried = sum(w in (TensionTrait.ANXIOUS, TensionTrait.HYPOCHONDRIAC) for w in draws)
    assert worried > 400 * 0.6  # uniform would be ~50 %; bias gives 6/8 = 75 %


def test_low_mood_survey_biases_mood():
    low = Findings(survey={"Patient Health Questionnaire 2 item (PHQ-2) total score "
                           "[Reported]": "4"})
    draws = [draw_character(random.Random(i), low, []).mood for i in range(400)]
    assert sum(m == MoodTrait.LOW for m in draws) > 400 * 0.45  # uniform 33 %, bias 60 %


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
        self.vital_questions = []

    def describe_vital_effects(self, symptoms):
        self.vital_questions.append(symptoms)
        return {name: {} for name in symptoms}

    def fill_profile(self, profile, findings, illnesses):
        self.profile_inputs.append((profile, findings, illnesses))
        return ProfileFill(occupation="teacher", lifestyle=_lifestyle(hobbies=["jogging"]))

    def pick_main_symptoms(self, symptoms, character: Character, profile):
        return [symptoms[0].name]


def test_build_cases_end_to_end(synthea_output):
    fhir_dir, csv_path = synthea_output
    llm = FakeLLM()
    table = VitalEffects(effects={"Fever": {Vital.TEMPERATURE: Shift(mean=2, sd=0)}})
    cases = build_cases(fhir_dir, csv_path, llm, seed=1, table=table)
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
    # step 10: five vitals dated on the visit day; the check-up values stay
    today = [m for m in first.findings.vitals if m.date == first.visit_date]
    assert {m.name for m in today} == set(VITAL_NAMES.values())
    assert any(m.date < first.visit_date for m in first.findings.vitals)
    # only symptoms missing from the table are asked, each once; answers are kept
    assert llm.vital_questions == [["Cough", "Fatigue"], ["Sinus Pain"]]
    assert table.get("fatigue") == {}
    # same seed, same characters and vitals
    again = build_cases(fhir_dir, csv_path, FakeLLM(), seed=1, table=table)
    assert [c.character for c in again] == [c.character for c in cases]
    assert [c.findings.vitals for c in again] == [c.findings.vitals for c in cases]


def test_select_visits_rotates_over_illnesses():
    from pathlib import Path
    from types import SimpleNamespace

    def visit(illness):
        return Path(f"{illness}.json"), SimpleNamespace(reason=SimpleNamespace(display=illness))

    candidates = [visit("Sinusitis") for _ in range(20)] + [visit("Gout"), visit("Lupus")]
    picked = select_visits(candidates, 4, seed=1)
    names = [v.reason.display for _, v in picked]
    assert sorted(names[:3]) == ["Gout", "Lupus", "Sinusitis"]  # every illness once first
    assert names[3] == "Sinusitis"  # only sinusitis is left
    assert select_visits(candidates, 4, seed=1) == picked  # seeded
    assert len(select_visits(candidates, 100, seed=1)) == len(candidates)


def test_build_cases_calls_the_llm_only_for_picked_visits(synthea_output):
    fhir_dir, csv_path = synthea_output
    llm = FakeLLM()
    table = VitalEffects(effects={})
    cases = build_cases(fhir_dir, csv_path, llm, seed=1, cases=1, table=table)
    assert len(cases) == 1
    assert len(llm.profile_inputs) == 1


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
        illness, [], Character(talkativeness="normal", health_knowledge="low", tension="calm", mood="even", trust="trusting", shame="unbothered", dominance="cooperative"),
        Profile(name="A", age=30, sex=Sex.FEMALE),
    )
    assert present.quality == "dull ache"
    assert llm.tokens.steps["describe_present_illness"].calls == 1


def test_openai_vital_effects_record_tokens_and_are_validated():
    from types import SimpleNamespace

    from shared import TokenCounter

    from case_generation.llm import OpenAICaseLLM

    usage = SimpleNamespace(input_tokens=200, output_tokens=40,
                            input_tokens_details=None, output_tokens_details=None)
    fill = VitalEffectsFill(effects=[
        SymptomEffectFill(symptom="wheezing", shifts=[
            ShiftFill(vital=Vital.SPO2, mean=-40, sd=-2),  # absurd -> clamped
            ShiftFill(vital=Vital.RESPIRATORY_RATE, mean=6, sd=2),
        ]),
        SymptomEffectFill(symptom="Invented", shifts=[]),  # not asked -> dropped
    ])
    llm = OpenAICaseLLM.__new__(OpenAICaseLLM)
    llm.model, llm.tokens = "test-model", TokenCounter()
    llm.client = SimpleNamespace(responses=SimpleNamespace(
        parse=lambda **kwargs: SimpleNamespace(output_parsed=fill, usage=usage)))
    effects = llm.describe_vital_effects(["Wheezing"])
    assert set(effects) == {"Wheezing"}
    assert effects["Wheezing"][Vital.SPO2] == Shift(mean=-14, sd=2)
    assert effects["Wheezing"][Vital.RESPIRATORY_RATE] == Shift(mean=6, sd=2)
    step = llm.tokens.steps["describe_vital_effects"]
    assert (step.calls, step.input_tokens, step.output_tokens) == (1, 200, 40)


def test_validate_vital_effects_matches_asked_names():
    fill = VitalEffectsFill(effects=[SymptomEffectFill(symptom="COUGH", shifts=[])])
    assert validate_vital_effects(fill, ["Cough"]) == {"Cough": {}}


def test_baseline_uses_latest_check_up_else_normal():
    visit = date(2020, 9, 1)
    facts = Findings(vitals=[
        Measurement(name="Heart rate", value="66", unit="/min", date=date(2019, 1, 1)),
        Measurement(name="Blood pressure", value="140/90", unit="mm[Hg]", date=date(2019, 1, 1)),
        Measurement(name="Respiratory rate", value="30", unit="/min", date=visit),  # today
    ])
    base = baseline(facts, visit)
    assert (base[Vital.HEART_RATE], base[Vital.SYSTOLIC], base[Vital.DIASTOLIC]) == (66, 140, 90)
    assert base[Vital.RESPIRATORY_RATE] == NORMAL[Vital.RESPIRATORY_RATE]
    assert base[Vital.TEMPERATURE] == NORMAL[Vital.TEMPERATURE]


def _mean_vitals(symptoms, table, n=300):
    import random

    draws = [draw_vitals(dict(NORMAL), symptoms, table, random.Random(i)) for i in range(n)]
    return {v: sum(d[v] for d in draws) / n for v in Vital}


TABLE = VitalEffects(effects={
    "Fever": {Vital.TEMPERATURE: Shift(mean=2.0, sd=0.2)},
    "Chills": {Vital.TEMPERATURE: Shift(mean=1.0, sd=0.2)},
})


def test_fever_raises_temperature_and_heart_rate():
    calm = _mean_vitals([], TABLE)
    fever = _mean_vitals([Symptom(name="fever", severity=100)], TABLE)  # lookup ignores case
    assert 38.6 < fever[Vital.TEMPERATURE] < 39.0
    # about 10 bpm per degree above 37
    assert 15 < fever[Vital.HEART_RATE] - calm[Vital.HEART_RATE] < 21


def test_effects_scale_with_severity_and_the_largest_wins():
    half = _mean_vitals([Symptom(name="Fever", severity=50)], TABLE)
    assert 37.6 < half[Vital.TEMPERATURE] < 38.0
    both = _mean_vitals([Symptom(name="Fever", severity=100),
                         Symptom(name="Chills", severity=100)], TABLE)
    assert both[Vital.TEMPERATURE] < 39.0  # not 2.0 + 1.0
    absent = _mean_vitals([Symptom(name="Fever", severity=0)], TABLE)
    assert absent[Vital.TEMPERATURE] < 37.0


def test_drawn_vitals_stay_plausible():
    import random

    extreme = VitalEffects(effects={"X": {Vital.SPO2: Shift(mean=-14, sd=5),
                                          Vital.DIASTOLIC: Shift(mean=30, sd=5)}})
    for i in range(200):
        v = draw_vitals(dict(NORMAL), [Symptom(name="X", severity=100)], extreme,
                        random.Random(i))
        assert 82 <= v[Vital.SPO2] <= 100
        assert v[Vital.DIASTOLIC] <= v[Vital.SYSTOLIC] - 20
    [hr, bp, temp, rr, spo2] = as_measurements(dict(NORMAL), date(2020, 9, 1))
    assert (bp.name, bp.value, temp.value, spo2.unit) == ("Blood pressure", "122/79", "36.8", "%")


def test_committed_vital_table_loads():
    table = VitalEffects.load()
    assert table.get("Fever")[Vital.TEMPERATURE].mean > 1
