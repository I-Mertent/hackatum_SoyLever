"""Steps 1-2: pick the visit that becomes "today" and cut off the future."""

from dataclasses import dataclass, replace
from datetime import date

from case_generation.fhir import PatientBundle, Record
from case_generation.symptoms import Episode, SymptomIndex

VISIT_TYPES = {
    "Encounter for symptom (procedure)",
    "Encounter for problem (procedure)",
}
# What the doctor does during a visit: the outcome of "today", not yet known.
VISIT_OUTCOME_TYPES = {"MedicationRequest", "Procedure", "Immunization", "CarePlan"}
# Patient age on the visit day. Younger children come with a parent who does the
# talking, which this chat does not simulate.
MIN_AGE = 16
MAX_AGE = 85


@dataclass(frozen=True)
class Visit:
    date: date
    encounter: Record
    reason: Record
    """The Condition the patient came in with."""
    episode: Episode
    """Its symptoms from the Synthea export."""


def age_at(birth: date, day: date) -> int:
    return day.year - birth.year - ((day.month, day.day) < (birth.month, birth.day))


def _reason_condition(bundle: PatientBundle, encounter: Record) -> Record | None:
    """The Condition named by the encounter's reasonCode, onset on or before the visit
    (the latest such one)."""
    reason_codes = encounter.raw.get("reasonCode") or []
    if not reason_codes:
        return None
    code = reason_codes[0]["coding"][0]["code"]
    matches = [
        c
        for c in bundle.of_type("Condition")
        if c.code == code and c.start and encounter.start and c.start <= encounter.start
    ]
    return max(matches, key=lambda c: c.start) if matches else None


def _occurrence(bundle: PatientBundle, condition: Record, age: int) -> int:
    """How many earlier conditions of the same name started at the same age; the
    symptom CSV lists such episodes in timeline order."""
    same = sorted(
        (
            c
            for c in bundle.of_type("Condition")
            if c.display == condition.display
            and c.start
            and age_at(bundle.birth_date, c.start) == age
        ),
        key=lambda c: c.start,
    )
    return [c.id for c in same].index(condition.id)


def candidate_visits(bundle: PatientBundle, symptoms: SymptomIndex,
                     min_age: int = MIN_AGE, max_age: int = MAX_AGE) -> list[Visit]:
    """Symptom/problem visits whose reason illness has exported symptoms.

    Only the first visit per illness counts; later ones are follow-ups. Visits where
    the patient is younger than ``min_age`` or older than ``max_age`` are skipped.
    """
    visits = []
    used_conditions: set[str] = set()
    encounters = sorted(
        (e for e in bundle.of_type("Encounter") if e.display in VISIT_TYPES and e.start),
        key=lambda e: e.start,
    )
    for encounter in encounters:
        reason = _reason_condition(bundle, encounter)
        if reason is None or reason.start is None or reason.id in used_conditions:
            continue
        used_conditions.add(reason.id)
        if not min_age <= age_at(bundle.birth_date, encounter.start) <= max_age:
            continue
        age = age_at(bundle.birth_date, reason.start)
        episode = symptoms.find(
            bundle.patient_id, reason.display, age, _occurrence(bundle, reason, age)
        )
        if episode is not None:
            visits.append(Visit(encounter.start, encounter, reason, episode))
    return visits


def cut_off(bundle: PatientBundle, visit_date: date) -> PatientBundle:
    """Keep only what exists on the visit date.

    End dates on or after the visit are not known yet: an illness resolved on the visit
    day was resolved by (or after) this visit, so the patient walks in with it. For the
    same reason, treatment started on the visit day (``VISIT_OUTCOME_TYPES``) is dropped.
    Conditions and measurements of that day stay: they are what the visit finds.
    """
    kept = []
    for r in bundle.records:
        if r.start is None or r.start > visit_date:
            continue
        if r.start == visit_date and r.type in VISIT_OUTCOME_TYPES:
            continue
        if r.end is not None and r.end >= visit_date:
            r = replace(r, end=None)
        kept.append(r)
    return PatientBundle(bundle.patient, kept)
