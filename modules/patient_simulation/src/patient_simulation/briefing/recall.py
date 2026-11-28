"""What the patient remembers of their record.

A real patient does not know their whole history. Each item is remembered with

    p = base * 0.5 ** (years_since / half_life) * character_factor

(clamped to [0, 1]), where ``base`` and ``half_life`` depend on the kind of item and
its severity (from the glossary). One seeded draw per item: the same case and seed
always give the same memory. Only what is remembered reaches the briefing.
"""

import random
from dataclasses import dataclass, field
from datetime import date

from shared import (
    Case,
    Event,
    HealthKnowledge,
    Hospitalization,
    Illness,
    Medication,
    Symptom,
    TensionTrait,
)

from patient_simulation.briefing.glossary import Glossary, Kind

# --- Tuning: (base probability, half-life in years or None = no decay) --------------
ACTIVE_CONDITION = {"major": (1.0, None), "moderate": (0.95, None), "minor": (0.7, None)}
PAST_CONDITION = {"major": (1.0, None), "moderate": (0.8, 10), "minor": (0.6, 2)}
PROCEDURE = {
    "surgery": (0.95, 20),
    "dental": (0.7, 5),
    "screening": (0.6, 5),
    "other": (0.6, 5),
}
HOSPITALIZATION = (0.95, 15)
CURRENT_MEDICATION = (0.95, None)
PAST_MEDICATION = (0.5, 2)
VACCINE = (0.7, 3)
ALLERGY = (0.95, None)
UNKNOWN_SEVERITY = "moderate"  # term not in the glossary yet
CURRENT_MEDICATION_DAYS = 400
"""A prescription renewed within this many days is still taken (refills are ~yearly)."""
LOW_KNOWLEDGE_FORGETS_STRENGTH = 0.6
WORRIED_FACTOR = 1.15  # anxious and hypochondriac patients keep track of their health
LOW_KNOWLEDGE_FACTOR = 0.85
UNRATED_SYMPTOM = 0.8  # symptom present, but Synthea gave no severity


def symptom_recall(symptom: Symptom) -> float:
    """Today's symptoms: strong ones are certain, faint ones may go unnoticed."""
    if symptom.severity is None:
        return UNRATED_SYMPTOM
    if symptom.severity <= 0:
        return 0.0  # Synthea simulated it as absent
    return min(1.0, 0.3 + symptom.severity / 50)


def recall_probability(base: float, half_life: float | None, years: float,
                       factor: float = 1.0) -> float:
    decay = 1.0 if half_life is None else 0.5 ** (max(years, 0.0) / half_life)
    return max(0.0, min(1.0, base * decay * factor))


def years_between(earlier: date, later: date) -> float:
    return (later - earlier).days / 365.25


@dataclass
class RememberedCondition:
    name: str
    onset: date
    end: date | None
    active: bool


@dataclass
class RememberedMedication:
    medication: Medication
    current: bool
    knows_strength: bool


@dataclass
class Memory:
    symptoms: list[Symptom] = field(default_factory=list)
    """Today's complaint, main symptoms first."""
    other_symptoms: list[tuple[Illness, Symptom]] = field(default_factory=list)
    """Symptoms of the patient's other current illnesses."""
    conditions: list[RememberedCondition] = field(default_factory=list)
    hospitalizations: list[Hospitalization] = field(default_factory=list)
    procedures: list[Event] = field(default_factory=list)
    medications: list[RememberedMedication] = field(default_factory=list)
    vaccines: list[Event] = field(default_factory=list)
    allergies: list[str] = field(default_factory=list)


def is_reason(case: Case, illness: Illness) -> bool:
    r = case.reason_for_visit
    return (illness.snomed_code, illness.onset) == (r.snomed_code, r.onset)


def recall(case: Case, glossary: Glossary, seed: int = 1) -> Memory:
    rng = random.Random(f"{seed}:{case.id}:recall")
    today = case.visit_date
    character = case.character
    factor = 1.0
    if character.tension in (TensionTrait.ANXIOUS, TensionTrait.HYPOCHONDRIAC):
        factor *= WORRIED_FACTOR
    if character.health_knowledge == HealthKnowledge.LOW:
        factor *= LOW_KNOWLEDGE_FACTOR

    def draw(p: float) -> bool:
        return rng.random() < p

    def severity(kind: Kind, term: str) -> str:
        entry = glossary.get(kind, term)
        return entry.severity if entry else UNKNOWN_SEVERITY

    memory = Memory()

    # Today's complaint: the main symptoms always, the rest by severity.
    by_name = {s.name: s for s in case.reason_for_visit.symptoms}
    main = [by_name[n] for n in case.main_symptoms if n in by_name]
    rest = [s for s in case.reason_for_visit.symptoms if s.name not in case.main_symptoms]
    memory.symptoms = main + [s for s in rest if draw(symptom_recall(s))]

    for illness in case.active_illnesses:
        if is_reason(case, illness):
            continue
        if illness.onset >= today:
            continue  # found at today's visit: the patient does not know it yet
        base, half = ACTIVE_CONDITION[severity(Kind.CONDITION, illness.name)]
        if draw(recall_probability(base, half, 0, factor)):
            memory.conditions.append(
                RememberedCondition(illness.name, illness.onset, None, active=True)
            )
        memory.other_symptoms += [(illness, s) for s in illness.symptoms
                                  if draw(symptom_recall(s))]

    for past in case.history.past_conditions:
        base, half = PAST_CONDITION[severity(Kind.CONDITION, past.name)]
        years = years_between(past.end or past.onset, today)
        if draw(recall_probability(base, half, years, factor)):
            memory.conditions.append(
                RememberedCondition(past.name, past.onset, past.end, active=False)
            )

    for stay in case.history.hospitalizations:
        base, half = HOSPITALIZATION
        if draw(recall_probability(base, half, years_between(stay.end or stay.start, today),
                                   factor)):
            memory.hospitalizations.append(stay)

    for procedure in case.history.procedures:
        entry = glossary.get(Kind.PROCEDURE, procedure.name)
        if entry is None or not entry.memorable:
            continue  # unknown or paperwork: never remembered
        base, half = PROCEDURE[entry.procedure_type or "other"]
        if draw(recall_probability(base, half, years_between(procedure.last_date, today),
                                   factor)):
            memory.procedures.append(procedure)

    for med in case.history.medications:
        current = (today - med.last_date).days <= CURRENT_MEDICATION_DAYS
        base, half = CURRENT_MEDICATION if current else PAST_MEDICATION
        if draw(recall_probability(base, half, years_between(med.last_date, today), factor)):
            knows_strength = not (
                character.health_knowledge == HealthKnowledge.LOW
                and draw(LOW_KNOWLEDGE_FORGETS_STRENGTH)
            )
            memory.medications.append(RememberedMedication(med, current, knows_strength))

    for vaccine in case.history.immunizations:
        base, half = VACCINE
        if draw(recall_probability(base, half, years_between(vaccine.last_date, today),
                                   factor)):
            memory.vaccines.append(vaccine)

    base, half = ALLERGY
    memory.allergies = [a for a in case.history.allergies
                        if draw(recall_probability(base, half, 0, factor))]
    return memory
