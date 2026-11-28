import json
from types import SimpleNamespace

import pytest
from shared import Openness, Sex, TokenCounter

from patient_simulation.briefing import (
    BriefingLeak,
    Guard,
    IncompleteGlossary,
    build_briefing,
    recall,
)
from patient_simulation.briefing.glossary import (
    GlossaryLLM,
    Kind,
    TranslatedTerm,
    Translations,
    case_terms,
    fill_glossary,
)
from patient_simulation.briefing.recall import (
    PAST_CONDITION,
    recall_probability,
    symptom_recall,
    years_between,
)
from patient_simulation.briefing import wording

from conftest import SINUSITIS


def _text(dump) -> str:
    return json.dumps(dump).lower()


def test_briefing_never_names_the_diagnosis(case, glossary):
    for seed in range(50):
        text = _text(build_briefing(case, glossary, seed).briefing.dump())
        assert "sinusitis" not in text
        assert "sinus infection" not in text


def _first_seed(case, glossary, predicate):
    """The first seed whose briefing satisfies ``predicate`` (recall is random)."""
    for seed in range(500):
        dump = build_briefing(case, glossary, seed).briefing.dump()
        if predicate(dump):
            return dump
    raise AssertionError("no seed found")


def _hidden(dump):
    return dump["disclosure"].get("D_hidden_until_asked_directly", [])


def test_past_episode_is_hidden_and_unnamed(case, glossary):
    seen = 0
    for seed in range(200):
        dump = build_briefing(case, glossary, seed).briefing.dump()
        pmh = dump.get("past_medical_history", {})
        assert not any("similar" in i for i in pmh.get("illnesses_injuries", []))
        # the amoxicillin course belongs to the episode, never to the medication list
        assert not any(m["name"] == "antibiotics" for m in pmh.get("medications", []))
        episode = [h for h in _hidden(dump) if "something similar happened before" in h]
        if episode:
            seen += 1
            assert episode[0].startswith("[if asked about earlier illnesses")
            assert "about 6 years ago" in episode[0]
    assert 0 < seen < 200  # it goes through the normal recall draw
    # if the course of antibiotics is remembered too, it is told with the episode
    dump = _first_seed(case, glossary, lambda d: any("antibiotics" in h for h in _hidden(d)))
    assert any("was given antibiotics back then" in h for h in _hidden(dump))


def test_static_cuts_are_absent(case, glossary):
    dump = build_briefing(case, glossary).briefing.dump()
    assert "family_history" not in dump
    assert "physical_exam_findings" not in dump
    assert "body_language" not in dump["presentation"]
    for key in ("pronouns", "sexual_orientation", "recent_travel", "religious_or_community_groups"):
        assert key not in dump["social_history"]
    assert "associated_symptoms" not in dump["history_of_present_illness"]


def test_dynamic_cuts_leave_no_key(case, glossary):
    case.history.allergies = []
    case.present_illness.radiation = None
    dump = build_briefing(case, glossary).briefing.dump()
    assert "allergies" not in dump["past_medical_history"]
    assert "gynecologic_history" not in dump["past_medical_history"]  # male patient
    assert "radiation" not in dump["history_of_present_illness"]
    assert "financial" not in dump["social_history"]  # no income answer


def test_symptoms_and_tiers(case, glossary):
    dump = build_briefing(case, glossary).briefing.dump()
    tiers = dump["disclosure"]
    assert tiers["A_opening_statement"] == ["pain around the nose and cheeks"]
    assert "headache" in tiers["B_offered_spontaneously"]  # severity 40, chatty
    assert "swollen face" not in _text(dump)  # severity 0 = absent
    hpi = dump["history_of_present_illness"]
    assert hpi["onset"] == "4 days ago"
    assert hpi["intensity"] == ["pain around the nose and cheeks: quite bad, about 7/10 if asked for a number"]
    assert hpi["treatment_tried_and_results"] == ["ibuprofen (twice a day): helps a little"]
    assert "does not want to miss work (bus driver)" in hpi["significance_to_patient"]


def test_history_sections(case, glossary):
    dump = _first_seed(case, glossary, lambda d: {"surgical_history", "hospitalizations"}
                       <= d["past_medical_history"].keys())
    pmh = dump["past_medical_history"]
    assert any(i.startswith("high cholesterol (for about 8 years)") for i in pmh["illnesses_injuries"])
    assert pmh["surgical_history"] == ["operation to remove the appendix, about 24 years ago"]
    assert not any("medication check" in s for s in pmh.get("screening_preventive_and_vaccinations", []))
    [statin] = pmh["medications"]
    assert statin == {
        "name": "simvastatin, a cholesterol pill", "strength": "10 mg", "form": "tablet",
        "route": "by mouth", "frequency": "once a day", "duration": "for about 8 years",
        "reason": "high cholesterol",
    }
    assert pmh["hospitalizations"] == ["stayed in hospital for appendicitis, about 24 years ago"]


def test_missing_term_is_dropped_not_copied(case, glossary):
    result = build_briefing(case, glossary)
    assert "unlisted" not in _text(result.briefing.dump())
    assert (Kind.MEDICATION, "Unlisted 5 MG Oral Tablet") in result.missing_terms


def test_missing_opening_complaint_raises(case, glossary):
    del glossary.entries[Kind.SYMPTOM]["Sinus Pain"]
    with pytest.raises(IncompleteGlossary):
        build_briefing(case, glossary)


def test_social_history_and_privacy(case, glossary):
    dump = build_briefing(case, glossary).briefing.dump()
    social = dump["social_history"]
    assert social["tobacco_use"] == "has never smoked"
    assert social["lives_with"] == "lives with their spouse and 1 other person"
    assert social["stressors"] == ["feels quite stressed lately"]
    assert "drug_use" not in social  # DAST 2 -> hidden
    hidden = dump["disclosure"]["D_hidden_until_asked_directly"]
    assert "[if asked about drugs] has used drugs now and then" in hidden

    case.character.openness = Openness.GUARDED
    guarded = build_briefing(case, glossary).briefing.dump()
    assert "stressors" not in guarded["social_history"]
    assert any("stressed" in h for h in guarded["disclosure"]["D_hidden_until_asked_directly"])


def test_leaking_llm_text_is_cut(case, glossary):
    case.present_illness.quality = "feels like the sinusitis I had before"
    dump = build_briefing(case, glossary).briefing.dump()
    assert "quality_character" not in dump["history_of_present_illness"]


def test_final_check_raises_on_leak(case, glossary):
    guard = Guard(case, glossary)
    with pytest.raises(BriefingLeak):
        guard.check({"x": ["probably a Sinus Infection"]})
    guard.check({"x": ["pain around the sinus area"]})  # symptom word, not the diagnosis


def test_recall_is_seeded(case, glossary):
    assert recall(case, glossary, 3) == recall(case, glossary, 3)


def test_recall_frequency_matches_the_table(case, glossary):
    base, half = PAST_CONDITION["moderate"]
    past = case.history.past_conditions[0]
    expected = recall_probability(base, half, years_between(past.end, case.visit_date))
    hits = sum(
        any(c.name == SINUSITIS and not c.active for c in recall(case, glossary, s).conditions)
        for s in range(1000)
    )
    assert abs(hits / 1000 - expected) < 0.05


def test_symptom_recall():
    from shared import Symptom

    assert symptom_recall(Symptom(name="x", severity=0)) == 0
    assert symptom_recall(Symptom(name="x", severity=40)) == 1
    assert symptom_recall(Symptom(name="x", severity=10)) == pytest.approx(0.5)


def test_wording():
    assert wording.frequency("1x per day", False) == "once a day"
    assert wording.frequency("2x per 3 days", False) == "twice every 3 days"
    assert wording.frequency(None, True) == "only when needed"
    assert wording.parse_rxnorm("24 HR Metformin hydrochloride 500 MG Extended Release Oral Tablet") == (
        "500 mg", "slow-release tablet", "by mouth")
    assert wording.onset(0) == "today" and wording.onset(21) == "about 3 weeks ago"
    assert wording.intensity(22).startswith("mild, about 2/10")  # word follows the number


def test_gynecologic_history_only_for_women(case, glossary):
    from patient_simulation.briefing.glossary import Entry, Plain

    glossary.add(Kind.CONDITION, "Normal pregnancy", Entry(
        plain=Plain(low="pregnant", medium="pregnancy", reads_up_online="pregnancy"),
        severity="major", memorable=True, sensitive=False, gynecologic=True, procedure_type=None))
    from datetime import date
    from shared import PastCondition

    case.history.past_conditions.append(
        PastCondition(name="Normal pregnancy", onset=date(2000, 1, 1), end=date(2000, 9, 1)))
    assert "pregnancy" not in _text(build_briefing(case, glossary).briefing.dump())
    case.profile.sex = Sex.FEMALE
    dump = build_briefing(case, glossary).briefing.dump()
    assert dump["past_medical_history"]["gynecologic_history"] == ["pregnancy, about 24 years ago"]


# --- Glossary LLM ---------------------------------------------------------------------


def _fake_glossary_llm(reply_terms):
    usage = SimpleNamespace(
        input_tokens=200, output_tokens=80,
        input_tokens_details=SimpleNamespace(cached_tokens=50),
        output_tokens_details=SimpleNamespace(reasoning_tokens=10),
    )
    llm = GlossaryLLM.__new__(GlossaryLLM)  # skip key check, no network
    llm.model, llm.tokens = "test-model", TokenCounter()
    llm.client = SimpleNamespace(responses=SimpleNamespace(
        parse=lambda **kwargs: SimpleNamespace(
            output_parsed=Translations(terms=reply_terms), usage=usage)))
    return llm


def _translated(kind, term):
    return TranslatedTerm(kind=kind, term=term, low="x", medium="x", reads_up_online="x",
                          severity="minor", memorable=True, sensitive=False,
                          gynecologic=False, procedure_type=None)


def test_fill_glossary_records_tokens_and_ignores_made_up_terms(case, glossary):
    terms = case_terms(case)
    assert (Kind.MEDICATION, "Unlisted 5 MG Oral Tablet") in terms
    llm = _fake_glossary_llm([
        _translated(Kind.MEDICATION, "Unlisted 5 MG Oral Tablet"),
        _translated(Kind.SYMPTOM, "Made-up symptom"),
    ])
    left = fill_glossary(glossary, terms, llm)
    assert left == []
    assert glossary.get(Kind.SYMPTOM, "Made-up symptom") is None
    step = llm.tokens.steps["translate_terms"]
    assert (step.calls, step.input_tokens, step.cached_input_tokens) == (1, 200, 50)
    assert (step.output_tokens, step.reasoning_tokens) == (80, 10)


def test_glossary_roundtrip(tmp_path, glossary):
    path = tmp_path / "g.json"
    glossary.save(path)
    from patient_simulation.briefing.glossary import Glossary

    assert Glossary.load(path) == glossary
