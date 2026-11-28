"""Steps 3-4: sort a (cut-off) bundle into history, findings and active illnesses.

Everything here is deterministic.
"""

import re
from collections.abc import Iterable
from datetime import date
from typing import Any

from shared import (
    Event,
    Findings,
    History,
    Hospitalization,
    Illness,
    Measurement,
    Medication,
    PastCondition,
    Profile,
    Sex,
)

from case_generation.anchor import age_at
from case_generation.fhir import PatientBundle, Record
from case_generation.symptoms import SymptomIndex

# Synthea "Condition"s that describe the patient's life, not their health. The SNOMED
# tag "(finding)" alone is not enough: "Prediabetes (finding)" is medical.
SOCIAL_FINDINGS = {
    "Full-time employment (finding)",
    "Part-time employment (finding)",
    "Not in labor force (finding)",
    "Unemployed (finding)",
    "Educated to high school level (finding)",
    "Only received primary school education (finding)",
    "Received higher education (finding)",
    "Has a criminal record (finding)",
    "Housing unsatisfactory (finding)",
    "Limited social contact (finding)",
    "Social isolation (finding)",
    "Refugee (person)",
    "Reports of violence in the environment (finding)",
    "Risk activity involvement (finding)",
    "Stress (finding)",
    "Victim of intimate partner abuse (finding)",
}
EDUCATION_FINDINGS = {
    "Only received primary school education (finding)": "primary school",
    "Educated to high school level (finding)": "high school",
    "Received higher education (finding)": "higher education",
}
# Administrative reminders, neither medical nor social.
IGNORED_CONDITIONS = {"Medication review due (situation)"}
# PRAPARE answers that add nothing (US street address) or are covered elsewhere.
IGNORED_SURVEY_ANSWERS = {"Address"}
PRAPARE = "Protocol for Responding to and Assessing Patients' Assets, Risks, and Experiences [PRAPARE]"

_TAG = re.compile(r"\s*\((finding|disorder|situation|person|procedure)\)$")


def clean(display: str) -> str:
    """'Stress (finding)' -> 'Stress'."""
    return _TAG.sub("", display)


def is_past_event(display: str) -> bool:
    """'History of tubal ligation (situation)' describes the past, not an illness."""
    return display.startswith(("History of", "Past pregnancy history"))


def is_active(condition: Record, day: date) -> bool:
    return (
        not is_past_event(condition.display)
        and condition.start is not None
        and condition.start <= day
        and (condition.end is None or condition.end > day)
    )


def _medical_conditions(bundle: PatientBundle) -> list[Record]:
    return [
        c
        for c in bundle.of_type("Condition")
        if c.display not in SOCIAL_FINDINGS and c.display not in IGNORED_CONDITIONS
    ]


def active_illnesses(
    bundle: PatientBundle, visit_date: date, symptoms: SymptomIndex
) -> list[Illness]:
    illnesses = []
    for c in sorted(_medical_conditions(bundle), key=lambda c: c.start):
        if not is_active(c, visit_date):
            continue
        episode = symptoms.find(
            bundle.patient_id, c.display, age_at(bundle.birth_date, c.start)
        )
        illnesses.append(
            Illness(
                name=clean(c.display),
                snomed_code=c.code,
                onset=c.start,
                symptoms=list(episode.symptoms) if episode else [],
            )
        )
    return illnesses


def _events(records: Iterable[Record]) -> list[Event]:
    """Collapse repeated records (refills, yearly vaccines) into one event per name."""
    events: dict[str, Event] = {}
    for r in sorted(records, key=lambda r: r.start):
        name = clean(r.display)
        if name in events:
            events[name].last_date = r.start
            events[name].count += 1
        else:
            events[name] = Event(name=name, last_date=r.start)
    return list(events.values())


_PERIOD_UNITS = {"h": "hour", "d": "day", "wk": "week", "mo": "month", "a": "year"}
HOSPITAL_CLASSES = {"IMP": "inpatient", "EMER": "emergency"}


def _frequency(raw: dict[str, Any]) -> str | None:
    """dosageInstruction timing -> "1x per day", "2x per 3 days"; None if missing."""
    repeat = ((raw.get("dosageInstruction") or [{}])[0].get("timing") or {}).get("repeat")
    if not repeat or "frequency" not in repeat or repeat.get("periodUnit") not in _PERIOD_UNITS:
        return None
    period = repeat.get("period", 1)
    period = int(period) if period == int(period) else period
    unit = _PERIOD_UNITS[repeat["periodUnit"]]
    per = unit if period == 1 else f"{period} {unit}s"
    return f"{repeat['frequency']}x per {per}"


def _medications(records: Iterable[Record]) -> list[Medication]:
    """Like ``_events``, keeping reason and dosage of the latest prescription."""
    meds: dict[str, Medication] = {}
    for r in sorted(records, key=lambda r: r.start):
        name = clean(r.display)
        reason = (r.raw.get("reasonReference") or [{}])[0].get("display")
        dosage = (r.raw.get("dosageInstruction") or [{}])[0]
        first = meds.get(name)
        meds[name] = Medication(
            name=name,
            first_date=first.first_date if first else r.start,
            last_date=r.start,
            count=first.count + 1 if first else 1,
            reason=clean(reason) if reason else None,
            frequency=_frequency(r.raw),
            as_needed=bool(dosage.get("asNeededBoolean", False)),
        )
    return list(meds.values())


def _hospitalizations(bundle: PatientBundle, visit_date: date) -> list[Hospitalization]:
    """Inpatient stays and emergency visits before today (today's are its outcome)."""
    stays = []
    for e in sorted(bundle.of_type("Encounter"), key=lambda e: e.start or visit_date):
        kind = HOSPITAL_CLASSES.get((e.raw.get("class") or {}).get("code"))
        if kind is None or e.start is None or e.start >= visit_date:
            continue
        reason = ((e.raw.get("reasonCode") or [{}])[0].get("coding") or [{}])[0].get("display")
        stays.append(
            Hospitalization(
                kind=kind, reason=clean(reason) if reason else None, start=e.start, end=e.end
            )
        )
    return stays


def history(bundle: PatientBundle, visit_date: date) -> History:
    past = [
        PastCondition(name=clean(c.display), onset=c.start, end=c.end)
        for c in sorted(_medical_conditions(bundle), key=lambda c: c.start)
        if not is_active(c, visit_date)
    ]
    return History(
        past_conditions=past,
        medications=_medications(bundle.of_type("MedicationRequest")),
        allergies=sorted({clean(a.display) for a in bundle.of_type("AllergyIntolerance")}),
        procedures=_events(bundle.of_type("Procedure")),
        immunizations=_events(bundle.of_type("Immunization")),
        care_plans=sorted({clean(c.display) for c in bundle.of_type("CarePlan")}),
        hospitalizations=_hospitalizations(bundle, visit_date),
    )


def _value(raw: dict[str, Any]) -> tuple[str, str | None] | None:
    if "valueQuantity" in raw:
        q = raw["valueQuantity"]
        value = round(q["value"], 1)
        return str(int(value) if value == int(value) else value), q.get("unit")
    if "valueCodeableConcept" in raw:
        concept = raw["valueCodeableConcept"]
        return concept.get("text") or concept["coding"][0]["display"], None
    if "valueString" in raw:
        return raw["valueString"], None
    return None


def _category(r: Record) -> str | None:
    return (r.raw.get("category") or [{}])[0].get("coding", [{}])[0].get("code")


def _latest(records: list[Record]) -> dict[str, Record]:
    latest: dict[str, Record] = {}
    for r in sorted(records, key=lambda r: r.start):
        latest[r.display] = r
    return latest


def _measurements(records: list[Record]) -> list[Measurement]:
    out = []
    for name, r in sorted(_latest(records).items()):
        if "component" in r.raw:  # blood pressure panel
            # Synthea writes "Systolic Blood Pressure": match case-insensitively.
            parts = {
                c["code"]["coding"][0]["display"].lower(): _value(c)
                for c in r.raw["component"]
            }
            sys_ = parts.get("systolic blood pressure")
            dia = parts.get("diastolic blood pressure")
            if sys_ and dia:
                out.append(
                    Measurement(
                        name="Blood pressure",
                        value=f"{sys_[0]}/{dia[0]}",
                        unit=sys_[1],
                        date=r.start,
                    )
                )
            continue
        value = _value(r.raw)
        if value:
            out.append(Measurement(name=name, value=value[0], unit=value[1], date=r.start))
    return out


def findings(bundle: PatientBundle, visit_date: date) -> Findings:
    social = [
        clean(c.display)
        for c in sorted(bundle.of_type("Condition"), key=lambda c: c.start)
        if c.display in SOCIAL_FINDINGS and is_active(c, visit_date)
    ]
    observations = bundle.of_type("Observation")
    survey: dict[str, str] = {}
    for name, r in _latest(
        [o for o in observations if _category(o) in ("survey", "social-history")]
    ).items():
        if name == PRAPARE:
            for c in r.raw.get("component", []):
                question = c["code"]["coding"][0]["display"]
                answer = _value(c)
                if answer and question not in IGNORED_SURVEY_ANSWERS:
                    survey[question] = answer[0]
        elif value := _value(r.raw):
            survey[name] = value[0]
    return Findings(
        social=social,
        survey=survey,
        vitals=_measurements([o for o in observations if _category(o) == "vital-signs"]),
        labs=_measurements([o for o in observations if _category(o) == "laboratory"]),
    )


def _strip_digits(name: str) -> str:
    return re.sub(r"\d+", "", name).strip()


def base_profile(bundle: PatientBundle, visit_date: date, facts: Findings) -> Profile:
    """Everything of the profile Synthea knows. occupation/lifestyle come later."""
    name = bundle.patient["name"][0]
    full_name = " ".join(_strip_digits(n) for n in [*name.get("given", []), name["family"]])
    education = next(
        (
            label
            for display, label in EDUCATION_FINDINGS.items()
            if clean(display) in facts.social
        ),
        facts.survey.get("Highest level of education"),
    )
    gender = bundle.patient.get("gender")
    return Profile(
        name=full_name,
        age=age_at(bundle.birth_date, visit_date),
        sex=Sex(gender) if gender in ("male", "female") else Sex.OTHER,
        # Synthea only records the marital status at the end of the record.
        marital_status=(bundle.patient.get("maritalStatus") or {}).get("text"),
        education=education,
    )
