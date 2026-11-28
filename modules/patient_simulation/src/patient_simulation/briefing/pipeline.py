"""Case -> actor briefing. Pure and deterministic: no LLM calls.

CLI: ``uv run build-briefings`` writes one briefing per case in ``data/cases/`` to
``data/briefings/`` (see ``shared.paths``).
"""

import argparse
import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from shared import Case, TokenCounter
from shared.paths import BRIEFINGS_DIR, CASES_DIR

from patient_simulation.briefing import sections
from patient_simulation.briefing.glossary import GLOSSARY_PATH, Glossary, Kind
from patient_simulation.briefing.guard import Guard
from patient_simulation.briefing.model import Briefing
from patient_simulation.briefing.recall import recall
from patient_simulation.briefing.social import social_history


class IncompleteGlossary(Exception):
    """The opening complaint cannot be worded: run ``build-glossary`` first."""


@dataclass
class BriefingResult:
    briefing: Briefing
    missing_terms: set[tuple[Kind, str]] = field(default_factory=set)
    """Terms without a glossary entry; their items were left out."""


def build_briefing(case: Case, glossary: Glossary, seed: int = 1) -> BriefingResult:
    ctx = sections.Context(case, glossary, recall(case, glossary, seed), Guard(case, glossary))
    briefing = Briefing(
        patient_case_name=case.profile.name,
        short_title=sections.short_title(ctx),
        presentation=sections.presentation(ctx),
        history_of_present_illness=sections.present_illness(ctx),
        review_of_systems=sections.review_of_systems(ctx),
        past_medical_history=sections.past_medical_history(ctx),
        social_history=social_history(ctx),
        prompts=sections.prompts(ctx),
    )
    briefing.disclosure = sections.disclosure(ctx)  # last: collects the hidden items
    if not briefing.disclosure.A_opening_statement:
        raise IncompleteGlossary(f"{case.id}: no wording for the main symptoms "
                                 f"{case.main_symptoms}; run build-glossary")
    ctx.guard.check(briefing.dump())
    return BriefingResult(briefing, ctx.missing)


def main() -> None:
    parser = argparse.ArgumentParser(description="Build actor briefings from cases.")
    parser.add_argument("--cases", type=Path, default=CASES_DIR)
    parser.add_argument("--out", type=Path, default=BRIEFINGS_DIR)
    parser.add_argument("--glossary", type=Path, default=GLOSSARY_PATH)
    parser.add_argument("--seed", type=int, default=1, help="seed of the recall draw")
    args = parser.parse_args()

    glossary = Glossary.load(args.glossary)
    shutil.rmtree(args.out, ignore_errors=True)
    args.out.mkdir(parents=True)
    missing: set[tuple[Kind, str]] = set()
    written = 0
    for path in sorted(args.cases.glob("*.json")):
        case = Case.model_validate_json(path.read_text())
        try:
            result = build_briefing(case, glossary, args.seed)
        except IncompleteGlossary as e:
            print(f"  skipped {e}")
            continue
        missing |= result.missing_terms
        (args.out / path.name).write_text(
            json.dumps(result.briefing.dump(), indent=2, ensure_ascii=False) + "\n")
        written += 1
        print(f"  {case.id}: {result.briefing.short_title}")
    print(f"Wrote {written} briefings to {args.out}")
    if missing:
        print(f"{len(missing)} terms not in the glossary (left out); run build-glossary:")
        for kind, term in sorted(missing):
            print(f"  {kind}: {term}")
    print(TokenCounter().summary())  # building briefings makes no LLM calls
