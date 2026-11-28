"""Plain-language glossary for the medical terms of a case.

Synthea uses a few hundred distinct terms. Each is translated by an LLM **once** and
stored in ``data/glossary.json``, which is committed and can be edited by hand. When a
briefing is built, the glossary is read-only, so briefings are deterministic and cost
no tokens. A term missing from the glossary is dropped from the briefing; it is never
copied over raw.

The glossary holds only the neutral meaning, in three variants by health knowledge.
The actor LLM adds the personal voice when it speaks.

CLI: ``uv run build-glossary`` translates the terms of all cases that are not in the
glossary yet.
"""

import argparse
import json
import os
from enum import StrEnum
from pathlib import Path
from typing import Literal

from pydantic import BaseModel
from shared import Case, HealthKnowledge, TokenCounter
from shared.paths import CASES_DIR

GLOSSARY_PATH = Path(__file__).parents[1] / "data" / "glossary.json"


class Kind(StrEnum):
    CONDITION = "condition"
    SYMPTOM = "symptom"
    PROCEDURE = "procedure"
    MEDICATION = "medication"
    VACCINE = "vaccine"
    ALLERGY = "allergy"


Severity = Literal["minor", "moderate", "major"]
ProcedureType = Literal["surgery", "screening", "dental", "other"]


class Plain(BaseModel):
    low: str
    """No medical words at all."""
    medium: str
    """Common everyday terms ("high cholesterol")."""
    reads_up_online: str
    """May use the proper name, as someone who reads up online would."""

    def for_knowledge(self, knowledge: HealthKnowledge) -> str:
        match knowledge:
            case HealthKnowledge.LOW:
                return self.low
            case HealthKnowledge.MEDIUM:
                return self.medium
            case _:
                return self.reads_up_online


class Entry(BaseModel):
    plain: Plain
    severity: Severity
    """How serious it is for the patient; drives how long it is remembered."""
    memorable: bool
    """Would a patient remember that this happened at all? False for paperwork such as
    medication reconciliation or questionnaires."""
    sensitive: bool
    """Something patients often keep to themselves (addiction, sexual health, abuse)."""
    gynecologic: bool
    """Pregnancy, contraception, menstruation: goes to the gynecologic history."""
    procedure_type: ProcedureType | None
    """Only for procedures."""


class Glossary(BaseModel):
    entries: dict[Kind, dict[str, Entry]] = {}

    @classmethod
    def load(cls, path: Path = GLOSSARY_PATH) -> "Glossary":
        return cls.model_validate_json(path.read_text()) if path.exists() else cls()

    def save(self, path: Path = GLOSSARY_PATH) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        ordered = {k: dict(sorted(v.items())) for k, v in sorted(self.entries.items())}
        path.write_text(Glossary(entries=ordered).model_dump_json(indent=1) + "\n")

    def get(self, kind: Kind, term: str) -> Entry | None:
        return self.entries.get(kind, {}).get(term)

    def add(self, kind: Kind, term: str, entry: Entry) -> None:
        self.entries.setdefault(kind, {})[term] = entry

    def missing(self, terms: set[tuple[Kind, str]]) -> list[tuple[Kind, str]]:
        return sorted(t for t in terms if self.get(*t) is None)


def case_terms(case: Case) -> set[tuple[Kind, str]]:
    """Every term a briefing of ``case`` may need translated."""
    h = case.history
    terms = {(Kind.CONDITION, i.name) for i in case.active_illnesses}
    terms |= {(Kind.CONDITION, c.name) for c in h.past_conditions}
    terms |= {(Kind.CONDITION, m.reason) for m in h.medications if m.reason}
    terms |= {(Kind.CONDITION, s.reason) for s in h.hospitalizations if s.reason}
    terms |= {(Kind.SYMPTOM, s.name) for i in case.active_illnesses for s in i.symptoms}
    terms |= {(Kind.PROCEDURE, p.name) for p in h.procedures}
    terms |= {(Kind.MEDICATION, m.name) for m in h.medications}
    terms |= {(Kind.VACCINE, v.name) for v in h.immunizations}
    terms |= {(Kind.ALLERGY, a) for a in h.allergies}
    return terms


# --- LLM translation (only used by build-glossary) ------------------------------------


class Term(BaseModel):
    kind: Kind
    term: str


class TranslatedTerm(BaseModel):
    """Structured-output schema: no defaults, every field listed."""

    kind: Kind
    term: str
    low: str
    medium: str
    reads_up_online: str
    severity: Severity
    memorable: bool
    sensitive: bool
    gynecologic: bool
    procedure_type: ProcedureType | None

    def entry(self) -> Entry:
        return Entry(
            plain=Plain(low=self.low, medium=self.medium, reads_up_online=self.reads_up_online),
            severity=self.severity,
            memorable=self.memorable,
            sensitive=self.sensitive,
            gynecologic=self.gynecologic,
            procedure_type=self.procedure_type if self.kind == Kind.PROCEDURE else None,
        )


class Translations(BaseModel):
    terms: list[TranslatedTerm]


TRANSLATE_INSTRUCTIONS = """\
You translate medical record terms into the plain words a patient would use about
their own health, for a medical training simulation. For each term give:
- low: no medical words at all (e.g. "Hyperlipidemia" -> "fat in the blood is too high";
  "Simvastatin 10 MG Oral Tablet" -> "a pill for my blood fats")
- medium: common everyday terms ("high cholesterol"; "simvastatin, a cholesterol pill")
- reads_up_online: may use the proper name, as someone who reads up online would
  ("hyperlipidemia"; "simvastatin 10 mg")
Symptoms: describe them as felt, from the patient's side ("Pain with Bright Lights"
-> "bright light hurts the eyes"). Keep every variant short (1-6 words), the way a
patient would actually say it: no technical details such as dose, strain count,
"preservative-free" or BMI values. Neutral phrases, not sentences, no personality,
no first person.
- severity (for the patient): minor (passing, trivial), moderate, major (serious or
  life-changing: cancer, heart attack, stroke, major surgery).
- memorable: would a patient remember that this happened at all? False for paperwork,
  questionnaires, assessments, medication reviews and routine lab checks.
- sensitive: something patients often keep to themselves (substance use, sexual
  health, mental illness, abuse).
- gynecologic: about pregnancy, contraception or menstruation.
- procedure_type: for procedures only (surgery, screening, dental or other); null otherwise.
Return exactly one entry per input term, with kind and term copied unchanged."""


class GlossaryLLM:
    def __init__(self, model: str | None = None) -> None:
        from openai import OpenAI

        self.model = model or os.environ.get("OPENAI_MODEL")
        if not self.model or not os.environ.get("OPENAI_API_KEY"):
            raise RuntimeError("Set OPENAI_MODEL and OPENAI_API_KEY.")
        self.client = OpenAI()
        self.tokens = TokenCounter()

    def translate(self, terms: list[tuple[Kind, str]]) -> list[TranslatedTerm]:
        response = self.client.responses.parse(
            model=self.model,
            instructions=TRANSLATE_INSTRUCTIONS,
            input=json.dumps([Term(kind=k, term=t).model_dump() for k, t in terms], indent=1),
            text_format=Translations,
        )
        if usage := response.usage:
            self.tokens.add(
                "translate_terms",
                input_tokens=usage.input_tokens,
                output_tokens=usage.output_tokens,
                cached_input_tokens=getattr(usage.input_tokens_details, "cached_tokens", 0) or 0,
                reasoning_tokens=getattr(usage.output_tokens_details, "reasoning_tokens", 0) or 0,
            )
        if response.output_parsed is None:
            raise RuntimeError("LLM returned no Translations")
        return response.output_parsed.terms


def fill_glossary(
    glossary: Glossary, terms: set[tuple[Kind, str]], llm: GlossaryLLM, batch: int = 40
) -> list[tuple[Kind, str]]:
    """Translate the missing ``terms`` in batches; returns those still missing."""
    todo = glossary.missing(terms)
    for start in range(0, len(todo), batch):
        asked = set(todo[start : start + batch])
        for t in llm.translate(sorted(asked)):
            if (t.kind, t.term) in asked:  # ignore anything the LLM made up
                glossary.add(t.kind, t.term, t.entry())
    return glossary.missing(terms)


def main() -> None:
    parser = argparse.ArgumentParser(description="Translate new case terms into the glossary.")
    parser.add_argument("--cases", type=Path, default=CASES_DIR)
    parser.add_argument("--glossary", type=Path, default=GLOSSARY_PATH)
    args = parser.parse_args()

    glossary = Glossary.load(args.glossary)
    terms: set[tuple[Kind, str]] = set()
    for path in sorted(args.cases.glob("*.json")):
        terms |= case_terms(Case.model_validate_json(path.read_text()))
    todo = glossary.missing(terms)
    print(f"{len(terms)} terms in {args.cases}, {len(todo)} not in the glossary yet.")
    tokens = TokenCounter()
    if todo:
        llm = GlossaryLLM()
        tokens = llm.tokens
        left = fill_glossary(glossary, terms, llm)
        glossary.save(args.glossary)
        print(f"Added {len(todo) - len(left)} terms to {args.glossary}.")
        for kind, term in left:
            print(f"  still missing: {kind}: {term}")
    print(tokens.summary())
