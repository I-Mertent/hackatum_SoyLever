"""Step 10: the vitals measured at the visit.

Synthea only takes vitals at check-ups, never at symptom visits, so they are made up
here from two parts:

1. **Baseline**: the patient's latest check-up value, or an adult normal value if the
   record has none (Synthea never records temperature or SpO2). Plus a little
   day-to-day jitter.
2. **Symptom effects** (``data/vital_effects.json``, committed, editable by hand):
   for each symptom, how far it shifts each vital at severity 100, as a normal
   distribution (mean, sd). The shift is scaled linearly by severity. With several
   symptoms the **largest** shift per vital wins, so related symptoms (fever + chills)
   are not counted twice. Heart rate also rises with temperature (``BPM_PER_DEGREE``).

A symptom missing from the table is described by the LLM once (step
``vital_effects``) and saved. A symptom with no effect on vitals is stored as ``{}``.

Values are drawn once per case, seeded, and written to ``findings.vitals`` dated on
the visit day, next to the older check-up values.
"""

import random
from datetime import date
from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel, Field
from shared import VITAL_NAMES, Findings, Measurement, Symptom, VitalKind

VITAL_EFFECTS_PATH = Path(__file__).parent / "data" / "vital_effects.json"


class Vital(StrEnum):
    """Single numbers the effects act on (blood pressure is two)."""

    HEART_RATE = "heart_rate_bpm"
    SYSTOLIC = "systolic_mmhg"
    DIASTOLIC = "diastolic_mmhg"
    TEMPERATURE = "temperature_c"
    RESPIRATORY_RATE = "respiratory_rate"
    SPO2 = "spo2_percent"


class Shift(BaseModel):
    mean: float
    sd: float = Field(ge=0)


SymptomEffect = dict[Vital, Shift]


# Adult normal values, used when the record has no check-up value.
NORMAL: dict[Vital, float] = {
    Vital.HEART_RATE: 74,
    Vital.SYSTOLIC: 122,
    Vital.DIASTOLIC: 79,
    Vital.TEMPERATURE: 36.8,
    Vital.RESPIRATORY_RATE: 14,
    Vital.SPO2: 98,
}
# Day-to-day variation around the baseline (sd).
JITTER: dict[Vital, float] = {
    Vital.HEART_RATE: 4,
    Vital.SYSTOLIC: 5,
    Vital.DIASTOLIC: 3,
    Vital.TEMPERATURE: 0.2,
    Vital.RESPIRATORY_RATE: 1,
    Vital.SPO2: 0.7,
}
# What is physically possible in a patient who walks in; also the clamp for drawn values.
LIMITS: dict[Vital, tuple[float, float]] = {
    Vital.HEART_RATE: (40, 160),
    Vital.SYSTOLIC: (80, 210),
    Vital.DIASTOLIC: (45, 130),
    Vital.TEMPERATURE: (35.0, 41.0),
    Vital.RESPIRATORY_RATE: (8, 36),
    Vital.SPO2: (82, 100),
}
# Largest shift a single symptom may have at severity 100 (checks LLM answers).
MAX_SHIFT: dict[Vital, tuple[float, float]] = {
    Vital.HEART_RATE: (-20, 50),
    Vital.SYSTOLIC: (-40, 50),
    Vital.DIASTOLIC: (-25, 30),
    Vital.TEMPERATURE: (-1.0, 3.5),
    Vital.RESPIRATORY_RATE: (-4, 20),
    Vital.SPO2: (-14, 0),
}
BPM_PER_DEGREE = 10
"""Heart rate rises about 10 bpm per degree C of fever above 37."""
UNKNOWN_SEVERITY = 50
"""Synthea sometimes records only that a symptom is present."""

_BASELINE_NAMES = {
    Vital.HEART_RATE: VITAL_NAMES[VitalKind.HEART_RATE],
    Vital.TEMPERATURE: VITAL_NAMES[VitalKind.TEMPERATURE],
    Vital.RESPIRATORY_RATE: VITAL_NAMES[VitalKind.RESPIRATORY_RATE],
    Vital.SPO2: VITAL_NAMES[VitalKind.SPO2],
}


class VitalEffects(BaseModel):
    """The committed symptom -> effect table. Lookup ignores case."""

    effects: dict[str, SymptomEffect] = {}

    @classmethod
    def load(cls, path: Path = VITAL_EFFECTS_PATH) -> "VitalEffects":
        return cls.model_validate_json(path.read_text()) if path.exists() else cls()

    def save(self, path: Path = VITAL_EFFECTS_PATH) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        ordered = {k: dict(sorted(v.items())) for k, v in sorted(self.effects.items())}
        path.write_text(VitalEffects(effects=ordered).model_dump_json(indent=1) + "\n")

    def get(self, symptom: str) -> SymptomEffect | None:
        key = symptom.lower()
        return next((v for k, v in self.effects.items() if k.lower() == key), None)

    def missing(self, symptoms: list[Symptom]) -> list[str]:
        return sorted({s.name for s in symptoms if self.get(s.name) is None})


def validate_effect(effect: SymptomEffect) -> SymptomEffect:
    """Clamp a (LLM) effect to ``MAX_SHIFT``; sd at most half the allowed range."""
    out = {}
    for vital, shift in effect.items():
        low, high = MAX_SHIFT[vital]
        mean = min(max(shift.mean, low), high)
        sd = min(shift.sd, (high - low) / 4)
        if mean or sd:
            out[vital] = Shift(mean=mean, sd=sd)
    return out


def baseline(findings: Findings, visit_date: date) -> dict[Vital, float]:
    """Latest check-up value before the visit, else the adult normal value."""
    known = {m.name: m for m in findings.vitals if m.date < visit_date}
    base = dict(NORMAL)
    for vital, name in _BASELINE_NAMES.items():
        if (m := known.get(name)) is not None:
            base[vital] = float(m.value)
    if (bp := known.get(VITAL_NAMES[VitalKind.BLOOD_PRESSURE])) is not None:
        systolic, diastolic = bp.value.split("/")
        base[Vital.SYSTOLIC], base[Vital.DIASTOLIC] = float(systolic), float(diastolic)
    return base


def _clamp(vital: Vital, value: float) -> float:
    low, high = LIMITS[vital]
    return min(max(value, low), high)


def draw_vitals(
    base: dict[Vital, float], symptoms: list[Symptom], table: VitalEffects,
    rng: random.Random,
) -> dict[Vital, float]:
    """Baseline + jitter + the largest symptom shift per vital, then fever -> heart rate.

    Absent symptoms (severity 0) and symptoms missing from the table have no effect.
    """
    strongest: dict[Vital, Shift] = {}
    for symptom in symptoms:
        severity = UNKNOWN_SEVERITY if symptom.severity is None else symptom.severity
        scale = severity / 100
        for vital, shift in (table.get(symptom.name) or {}).items():
            scaled = Shift(mean=shift.mean * scale, sd=shift.sd * scale)
            if vital not in strongest or abs(scaled.mean) > abs(strongest[vital].mean):
                strongest[vital] = scaled

    values = {}
    for vital in Vital:
        value = rng.gauss(base[vital], JITTER[vital])
        if (shift := strongest.get(vital)) is not None:
            value += rng.gauss(shift.mean, shift.sd)
        values[vital] = _clamp(vital, value)
    values[Vital.DIASTOLIC] = min(values[Vital.DIASTOLIC], values[Vital.SYSTOLIC] - 20)
    fever = values[Vital.TEMPERATURE] - 37
    if fever > 0:
        values[Vital.HEART_RATE] = _clamp(
            Vital.HEART_RATE, values[Vital.HEART_RATE] + BPM_PER_DEGREE * fever
        )
    return values


def as_measurements(values: dict[Vital, float], visit_date: date) -> list[Measurement]:
    """The five vitals as ``Measurement``s named like Synthea's (``VITAL_NAMES``)."""

    def m(kind: VitalKind, value: str, unit: str) -> Measurement:
        return Measurement(name=VITAL_NAMES[kind], value=value, unit=unit, date=visit_date)

    whole = {v: str(round(values[v])) for v in Vital}
    return [
        m(VitalKind.HEART_RATE, whole[Vital.HEART_RATE], "/min"),
        m(VitalKind.BLOOD_PRESSURE,
          f"{whole[Vital.SYSTOLIC]}/{whole[Vital.DIASTOLIC]}", "mm[Hg]"),
        m(VitalKind.TEMPERATURE, f"{values[Vital.TEMPERATURE]:.1f}", "Cel"),
        m(VitalKind.RESPIRATORY_RATE, whole[Vital.RESPIRATORY_RATE], "/min"),
        m(VitalKind.SPO2, whole[Vital.SPO2], "%"),
    ]
