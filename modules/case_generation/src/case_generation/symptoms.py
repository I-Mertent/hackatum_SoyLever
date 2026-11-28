"""Read Synthea's symptom export (``symptoms/csv/symptoms.csv``).

One row per illness episode: patient id, age (in years) at begin/end, the pathology's
display name and its simulated symptoms, e.g.
``Cough:58:0;Fever:49:0`` (name:severity 0-100:unused) or ``fever:1`` (presence only).

The CSV has no dates, so an episode is linked to a FHIR condition by
(patient id, pathology name, age at onset). If several episodes share that key, they
are handed out in file order, which follows the patient's timeline.
"""

import csv
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from shared import Symptom


@dataclass(frozen=True)
class Episode:
    pathology: str
    age_begin: int
    symptoms: tuple[Symptom, ...]


def parse_symptoms(field: str) -> list[Symptom]:
    symptoms = []
    for entry in filter(None, field.split(";")):
        parts = entry.split(":")
        if len(parts) >= 3:
            symptoms.append(Symptom(name=parts[0], severity=int(parts[1])))
        else:
            # Two-field form ("fever:1") only records that the symptom is present.
            symptoms.append(Symptom(name=parts[0].capitalize()))
    return symptoms


class SymptomIndex:
    def __init__(self, episodes: dict[tuple[str, str, int], list[Episode]]) -> None:
        self._episodes = episodes

    @classmethod
    def load(cls, path: Path) -> "SymptomIndex":
        episodes: dict[tuple[str, str, int], list[Episode]] = defaultdict(list)
        with path.open(newline="") as f:
            for row in csv.DictReader(f):
                if int(row["NUM_SYMPTOMS"] or 0) == 0:
                    continue
                episode = Episode(
                    pathology=row["PATHOLOGY"],
                    age_begin=int(row["AGE_BEGIN"]),
                    symptoms=tuple(parse_symptoms(row["SYMPTOMS"])),
                )
                episodes[(row["PATIENT"], episode.pathology, episode.age_begin)].append(
                    episode
                )
        return cls(dict(episodes))

    def find(
        self, patient_id: str, pathology: str, age: int, occurrence: int = 0
    ) -> Episode | None:
        """The ``occurrence``-th episode of ``pathology`` starting at ``age``."""
        matches = self._episodes.get((patient_id, pathology, age), [])
        return matches[occurrence] if occurrence < len(matches) else None
