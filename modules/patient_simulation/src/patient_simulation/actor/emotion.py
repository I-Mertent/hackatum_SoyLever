"""How the patient feels during the visit: five axes, kept as numbers in the backend.

Each axis is a float in [-2, 2]; -2 is the left pole. After every student message the
appraiser (``appraise.py``) judges which way the message pushed the patient on each
axis: toward the left pole, not at all, or toward the right. ``update`` weights that by
the patient's disposition (``Character``): a distrustful person loses trust faster than
they gain it. There is no drift: what the student earns or loses stays.

The actor never sees a number. ``describe`` rounds each axis to a word ("guarded",
"very anxious"), like the scale on a questionnaire.
"""

import math
from dataclasses import dataclass
from enum import StrEnum

from shared import (
    Character,
    DominanceTrait,
    MoodTrait,
    ShameTrait,
    TensionTrait,
    TrustTrait,
)


class Axis(StrEnum):
    """Named after the ``Character`` field that holds the disposition."""

    TENSION = "tension"
    MOOD = "mood"
    TRUST = "trust"
    SHAME = "shame"
    DOMINANCE = "dominance"


Feelings = dict[Axis, float]
Appraisal = dict[Axis, int]
"""-1 toward the left pole, 0 no change, +1 toward the right pole."""

LIMIT = 2.0
STEP = 0.5
"""How far one turn moves an axis before the disposition's gain."""

POLES: dict[Axis, tuple[str, str]] = {
    Axis.TENSION: ("calm", "anxious"),
    Axis.MOOD: ("upbeat", "low"),
    Axis.TRUST: ("open", "guarded"),
    Axis.SHAME: ("at ease", "exposed"),
    Axis.DOMINANCE: ("deferent", "assertive"),
}

LABELS: dict[Axis, tuple[str, str, str, str, str]] = {
    # Index = rounded score + 2.
    Axis.TENSION: ("very calm", "calm", "a little on edge", "anxious", "very anxious"),
    Axis.MOOD: ("very upbeat", "upbeat", "so-so", "down", "very low"),
    Axis.TRUST: ("very open", "open", "a bit reserved", "guarded", "very guarded"),
    Axis.SHAME: ("completely at ease", "at ease", "a little self-conscious", "embarrassed",
                 "very exposed"),
    Axis.DOMINANCE: ("very deferent", "deferent", "cooperative", "assertive",
                     "confrontational"),
}


@dataclass(frozen=True)
class Gain:
    start: float
    left: float
    """Multiplier on ``STEP`` for a move toward the left pole."""
    right: float
    """Multiplier on ``STEP`` for a move toward the right pole."""


# Start values sit off the .5 rounding boundaries, so each disposition starts on a
# clear label (wary = "a bit reserved", distrustful = "guarded").
PROFILE: dict[StrEnum, Gain] = {
    TensionTrait.CALM: Gain(-1.0, 1.0, 0.5),
    TensionTrait.CONCERNED: Gain(0.0, 1.0, 0.75),
    TensionTrait.ANXIOUS: Gain(1.0, 0.75, 1.0),
    TensionTrait.HYPOCHONDRIAC: Gain(1.4, 0.4, 1.25),
    MoodTrait.CHEERFUL: Gain(-1.0, 1.0, 0.5),
    MoodTrait.EVEN: Gain(0.0, 0.75, 0.75),
    MoodTrait.LOW: Gain(1.0, 0.5, 1.0),
    TrustTrait.TRUSTING: Gain(-1.0, 1.0, 0.5),
    TrustTrait.WARY: Gain(0.4, 0.75, 1.0),
    TrustTrait.DISTRUSTFUL: Gain(1.4, 0.4, 1.5),
    ShameTrait.UNBOTHERED: Gain(-1.4, 1.0, 0.4),
    ShameTrait.PRIVATE: Gain(-0.6, 0.75, 1.0),
    ShameTrait.EASILY_EMBARRASSED: Gain(0.0, 0.5, 1.5),
    DominanceTrait.DEFERENT: Gain(-1.4, 1.0, 0.5),
    DominanceTrait.COOPERATIVE: Gain(-0.4, 0.75, 0.75),
    DominanceTrait.ASSERTIVE: Gain(1.0, 0.5, 1.25),
}

NEUTRAL: dict[Axis, StrEnum] = {
    Axis.TENSION: TensionTrait.CONCERNED,
    Axis.MOOD: MoodTrait.EVEN,
    Axis.TRUST: TrustTrait.WARY,
    Axis.SHAME: ShameTrait.PRIVATE,
    Axis.DOMINANCE: DominanceTrait.COOPERATIVE,
}
"""Dispositions used when no ``Character`` is given."""


def disposition(character: Character | None, axis: Axis) -> StrEnum:
    return getattr(character, axis.value) if character is not None else NEUTRAL[axis]


def initial(character: Character | None) -> Feelings:
    return {axis: PROFILE[disposition(character, axis)].start for axis in Axis}


def update(feelings: Feelings, appraisal: Appraisal, character: Character | None) -> Feelings:
    """The feelings after one student message; axes missing from ``appraisal`` stay."""
    out = dict(feelings)
    for axis, direction in appraisal.items():
        if direction == 0:
            continue
        gain = PROFILE[disposition(character, axis)]
        delta = STEP * (gain.left if direction < 0 else gain.right)
        value = out[axis] + (delta if direction > 0 else -delta)
        out[axis] = max(-LIMIT, min(LIMIT, value))
    return out


def label(axis: Axis, score: float) -> str:
    # Round half up: Python's round() rounds half to even (0.5 -> 0, 1.5 -> 2).
    index = int(math.floor(score + 0.5)) + 2
    return LABELS[axis][max(0, min(4, index))]


def describe(feelings: Feelings, before: Feelings | None = None) -> str:
    """One line of labels, e.g. ``tension: anxious; trust: guarded (was a bit reserved)``."""
    parts = []
    for axis in Axis:
        now = label(axis, feelings[axis])
        was = label(axis, before[axis]) if before is not None else now
        parts.append(f"{axis.value}: {now}" + (f" (was {was})" if was != now else ""))
    return "; ".join(parts)


def scores(feelings: Feelings) -> dict[str, float]:
    """For logs: plain keys, rounded for reading."""
    return {axis.value: round(feelings[axis], 2) for axis in Axis}
