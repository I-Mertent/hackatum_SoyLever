"""The emotion model: weighting, clamping and labels (pure code, no LLM)."""

import pytest
from shared import Character, TrustTrait

from patient_simulation.actor.appraise import DIRECTIONS, SCHEMA, parse
from patient_simulation.actor.emotion import (
    LIMIT,
    Axis,
    describe,
    initial,
    label,
    update,
)


def character(**traits):
    base = dict(talkativeness="normal", health_knowledge="medium", tension="concerned",
                mood="even", trust="wary", shame="private", dominance="cooperative")
    return Character(**{**base, **traits})


def test_start_values_come_from_the_character():
    assert initial(character(trust="trusting"))[Axis.TRUST] == -1.0
    assert initial(character(trust="distrustful"))[Axis.TRUST] == 1.4
    assert initial(None)[Axis.TRUST] == initial(character())[Axis.TRUST]  # neutral = wary


def test_distrustful_loses_trust_faster_than_it_gains_it():
    c = character(trust=TrustTrait.DISTRUSTFUL)
    start = {**initial(c), Axis.TRUST: 0.0}
    lost = update(start, {Axis.TRUST: 1}, c)[Axis.TRUST] - 0.0
    gained = 0.0 - update(start, {Axis.TRUST: -1}, c)[Axis.TRUST]
    assert lost > gained > 0


def test_a_good_student_can_win_over_a_distrustful_patient():
    c = character(trust="distrustful")
    feelings = initial(c)
    for _ in range(10):
        feelings = update(feelings, {Axis.TRUST: -1}, c)
    assert label(Axis.TRUST, feelings[Axis.TRUST]) in ("open", "very open")


def test_scores_stay_within_limits_and_dont_drift():
    c = character()
    feelings = initial(c)
    for _ in range(20):
        feelings = update(feelings, {axis: 1 for axis in Axis}, c)
    assert all(v == LIMIT for v in feelings.values())
    assert update(feelings, {axis: 0 for axis in Axis}, c) == feelings  # no change, no drift


@pytest.mark.parametrize(("score", "word"), [
    (-2.0, "very calm"), (-1.6, "very calm"), (-1.5, "calm"), (-0.4, "a little on edge"),
    (0.5, "anxious"), (1.49, "anxious"), (1.5, "very anxious"), (2.0, "very anxious"),
])
def test_labels_round_to_the_nearest_word(score, word):
    assert label(Axis.TENSION, score) == word


def test_describe_marks_what_changed_and_shows_no_numbers():
    before = initial(character())  # wary: trust starts "a bit reserved"
    text = describe({**before, Axis.TRUST: 1.25}, before)
    assert "trust: guarded (was a bit reserved)" in text
    assert text.count("(was") == 1  # the other axes didn't change
    assert "trust: open (was a bit reserved)" in describe({**before, Axis.TRUST: -1.0}, before)
    assert not any(ch.isdigit() for ch in text)


def test_appraisal_schema_and_parsing():
    assert set(SCHEMA["required"]) == set(SCHEMA["properties"])
    out = {"reason": "x", **{a.value: "no_change" for a in Axis}, "trust": "more_guarded",
           "mood": "more_upbeat"}
    assert parse(out) == {Axis.TENSION: 0, Axis.MOOD: -1, Axis.TRUST: 1, Axis.SHAME: 0,
                          Axis.DOMINANCE: 0}
    with pytest.raises(ValueError):
        parse({**out, "trust": "furious"})
    assert set(DIRECTIONS) == set(Axis)
