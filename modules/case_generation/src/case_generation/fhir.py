"""Load a Synthea FHIR R4 bundle into flat, dated records.

Only the parts the pipeline needs are pulled out; ``raw`` keeps the original resource
for the few places that need more (vital-sign components, survey answers).
"""

import json
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

# Billing and bookkeeping: never useful for a case.
DROPPED_TYPES = {
    "Claim",
    "ExplanationOfBenefit",
    "Provenance",
    "SupplyDelivery",
    "Device",
    "CareTeam",
    "DocumentReference",
    "Organization",
    "Practitioner",
    "PractitionerRole",
    "Location",
}


@dataclass(frozen=True)
class Record:
    type: str
    id: str
    display: str
    code: str
    start: date | None
    end: date | None
    raw: dict[str, Any] = field(repr=False, compare=False)


@dataclass
class PatientBundle:
    patient: dict[str, Any]
    records: list[Record]

    @property
    def patient_id(self) -> str:
        return self.patient["id"]

    @property
    def birth_date(self) -> date:
        return date.fromisoformat(self.patient["birthDate"])

    def of_type(self, *types: str) -> list[Record]:
        return [r for r in self.records if r.type in types]


def _day(value: str | None) -> date | None:
    return date.fromisoformat(value[:10]) if value else None


def _coding(resource: dict[str, Any]) -> tuple[str, str]:
    """(code, display) of the resource's main concept."""
    concept = (
        resource.get("code")
        or resource.get("vaccineCode")
        or resource.get("medicationCodeableConcept")
        or (resource.get("type") or [{}])[0]
        or (resource.get("category") or [{}])[-1]
    )
    coding = (concept.get("coding") or [{}])[0]
    display = coding.get("display") or concept.get("text") or ""
    return coding.get("code", ""), display


def _dates(resource: dict[str, Any]) -> tuple[date | None, date | None]:
    match resource["resourceType"]:
        case "Condition":
            return _day(resource.get("onsetDateTime")), _day(
                resource.get("abatementDateTime")
            )
        case "Encounter" | "CarePlan":
            period = resource.get("period", {})
            return _day(period.get("start")), _day(period.get("end"))
        case "Procedure":
            period = resource.get("performedPeriod", {})
            return _day(resource.get("performedDateTime") or period.get("start")), _day(
                period.get("end")
            )
        case "Observation" | "DiagnosticReport":
            return _day(resource.get("effectiveDateTime")), None
        case "MedicationRequest":
            return _day(resource.get("authoredOn")), None
        case "Immunization":
            return _day(resource.get("occurrenceDateTime")), None
        case "AllergyIntolerance":
            return _day(resource.get("recordedDate")), None
        case _:
            return None, None


def load_bundle(path: Path) -> PatientBundle | None:
    """Parse a Synthea patient bundle. Returns None for non-patient bundles
    (Synthea also writes hospitalInformation*.json / practitionerInformation*.json)."""
    resources = [e["resource"] for e in json.loads(path.read_text())["entry"]]
    patient = next((r for r in resources if r["resourceType"] == "Patient"), None)
    if patient is None:
        return None
    records = []
    for r in resources:
        if r["resourceType"] in DROPPED_TYPES or r["resourceType"] == "Patient":
            continue
        code, display = _coding(r)
        start, end = _dates(r)
        records.append(Record(r["resourceType"], r["id"], display, code, start, end, r))
    return PatientBundle(patient, records)
