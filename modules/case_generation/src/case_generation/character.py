"""Step 6: draw a character by combining random traits.

Every trait is drawn independently. A few findings from the record shift the odds
(``BIASES``), so a patient with a high anxiety score is more likely, but not certain,
to come out anxious. Seeded: the same seed gives the same character.
"""

import random
from enum import StrEnum

from shared import (
    Character,
    DominanceTrait,
    Findings,
    HealthKnowledge,
    Illness,
    MoodTrait,
    ShameTrait,
    Talkativeness,
    TensionTrait,
    TrustTrait,
)

GAD7 = "Generalized anxiety disorder 7 item (GAD-7) total score [Reported.PHQ]"
PHQ2 = "Patient Health Questionnaire 2 item (PHQ-2) total score [Reported]"
PHQ9 = "Patient Health Questionnaire 9 item (PHQ-9) total score [Reported]"


def _score(findings: Findings, name: str) -> float:
    try:
        return float(findings.survey.get(name, 0))
    except ValueError:
        return 0.0


def _signals(findings: Findings, illnesses: list[Illness]) -> set[str]:
    """Which bias rules apply to this patient."""
    names = set(findings.social) | {i.name for i in illnesses}
    signals = set()
    if _score(findings, GAD7) >= 10 or "Severe anxiety (panic)" in names:
        signals.add("anxiety")
    if _score(findings, PHQ2) >= 3 or _score(findings, PHQ9) >= 10:
        signals.add("low mood")
    if "Stress" in names:
        signals.add("stress")
    if {"Social isolation", "Limited social contact"} & names:
        signals.add("isolated")
    return signals


# signal -> {trait value: weight multiplier}
BIASES: dict[str, dict[StrEnum, float]] = {
    "anxiety": {TensionTrait.ANXIOUS: 3, TensionTrait.HYPOCHONDRIAC: 3},
    "low mood": {MoodTrait.LOW: 3, Talkativeness.TERSE: 2},
    "stress": {TensionTrait.CONCERNED: 2},
    "isolated": {Talkativeness.TERSE: 2, TrustTrait.WARY: 2, TrustTrait.DISTRUSTFUL: 2},
}


def _draw[T: StrEnum](rng: random.Random, options: type[T], signals: set[str]) -> T:
    values = list(options)
    weights = [1.0] * len(values)
    for signal in signals:
        for i, value in enumerate(values):
            weights[i] *= BIASES[signal].get(value, 1)
    return rng.choices(values, weights=weights)[0]


def draw_character(
    rng: random.Random, findings: Findings, illnesses: list[Illness]
) -> Character:
    signals = _signals(findings, illnesses)
    return Character(
        talkativeness=_draw(rng, Talkativeness, signals),
        health_knowledge=_draw(rng, HealthKnowledge, signals),
        tension=_draw(rng, TensionTrait, signals),
        mood=_draw(rng, MoodTrait, signals),
        trust=_draw(rng, TrustTrait, signals),
        shame=_draw(rng, ShameTrait, signals),
        dominance=_draw(rng, DominanceTrait, signals),
    )
