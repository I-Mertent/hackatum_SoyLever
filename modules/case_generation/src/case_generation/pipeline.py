"""Wire steps 1-9 together: Synthea bundle -> ground-truth ``Case``s.

CLI: ``uv run generate-cases --patients 10 --seed 1`` writes one JSON per case to
``modules/case_generation/synthea/cases/``.
"""

import argparse
import random
import shutil
from pathlib import Path

from shared import Case

from case_generation import synthea
from case_generation.anchor import Visit, candidate_visits, cut_off
from case_generation.fhir import PatientBundle, load_bundle
from case_generation.character import draw_character
from case_generation.llm import CaseLLM, OfflineCaseLLM, OpenAICaseLLM, present_symptoms
from case_generation.organize import (
    active_illnesses,
    base_profile,
    findings,
    history,
)
from case_generation.symptoms import SymptomIndex

CASES_DIR = synthea.SYNTHEA_DIR / "cases"


def build_case(bundle: PatientBundle, visit: Visit, symptoms: SymptomIndex,
               llm: CaseLLM, seed: int) -> Case:
    case_id = f"{bundle.patient_id[:8]}-{visit.date.isoformat()}"
    known = cut_off(bundle, visit.date)  # step 2

    # Steps 3-4 (deterministic).
    facts = findings(known, visit.date)
    illnesses = active_illnesses(known, visit.date, symptoms)
    reason = next(i for i in illnesses if i.snomed_code == visit.reason.code)
    reason.symptoms = list(visit.episode.symptoms)  # step 5: this visit's episode

    # Step 6: seeded per case, so re-running gives the same character.
    character = draw_character(random.Random(f"{seed}:{case_id}"), facts, illnesses)

    # Steps 7-9 (LLM).
    profile = base_profile(known, visit.date, facts)
    fill = llm.fill_profile(profile, facts, illnesses)
    profile.occupation, profile.lifestyle = fill.occupation, fill.lifestyle_model()
    # Severity 0 = absent; if Synthea marked all absent, fall back to the full list.
    leading = present_symptoms(reason.symptoms) or reason.symptoms
    main = llm.pick_main_symptoms(leading, character, profile)
    present = llm.describe_present_illness(reason, main, character, profile)

    return Case(
        id=case_id,
        source_patient_id=bundle.patient_id,
        visit_date=visit.date,
        reason_for_visit=reason,
        active_illnesses=illnesses,
        main_symptoms=main,
        present_illness=present,
        profile=profile,
        character=character,
        history=history(known, visit.date),
        findings=facts,
    )


def build_cases(fhir_dir: Path, symptoms_csv: Path, llm: CaseLLM, seed: int,
                limit: int | None = None) -> list[Case]:
    symptoms = SymptomIndex.load(symptoms_csv)
    cases = []
    for path in sorted(fhir_dir.glob("*.json")):
        bundle = load_bundle(path)
        if bundle is None:
            continue
        for visit in candidate_visits(bundle, symptoms):  # step 1
            if limit is not None and len(cases) >= limit:
                return cases
            cases.append(build_case(bundle, visit, symptoms, llm, seed))
            print(f"  {cases[-1].id}: {cases[-1].reason_for_visit.name}")
    return cases


def write_cases(cases: list[Case], out_dir: Path) -> None:
    shutil.rmtree(out_dir, ignore_errors=True)
    out_dir.mkdir(parents=True)
    for case in cases:
        (out_dir / f"{case.id}.json").write_text(case.model_dump_json(indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate ground-truth patient cases.")
    parser.add_argument("--patients", type=int, default=10, help="Synthea population")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--limit", type=int, help="stop after this many cases")
    parser.add_argument("--skip-synthea", action="store_true",
                        help="reuse the existing synthea/output instead of regenerating")
    parser.add_argument("--no-llm", action="store_true",
                        help="offline stand-in for the LLM steps (no API key needed)")
    args = parser.parse_args()

    llm: CaseLLM = OfflineCaseLLM() if args.no_llm else OpenAICaseLLM()
    if not args.skip_synthea:
        print(f"Running Synthea: {args.patients} patients, seed {args.seed} ...")
        synthea.generate(args.patients, args.seed)
    print("Building cases:")
    cases = build_cases(synthea.FHIR_DIR, synthea.SYMPTOMS_CSV, llm, args.seed, args.limit)
    write_cases(cases, CASES_DIR)
    print(f"Wrote {len(cases)} cases to {CASES_DIR}")
    print(llm.tokens.summary())
