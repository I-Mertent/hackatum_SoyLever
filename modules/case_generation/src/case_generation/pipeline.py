"""Wire steps 1-10 together: Synthea bundle -> ground-truth ``Case``s.

CLI: ``uv run generate-cases --patients 200 --cases 10 --seed 1`` writes one JSON per
case to ``data/cases/`` (see ``shared.paths``).
"""

import argparse
import random
import shutil
from datetime import date
from pathlib import Path

from shared import Case, Findings, Symptom
from shared.paths import CASES_DIR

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
from case_generation.vitals import VitalEffects, as_measurements, baseline, draw_vitals


def visit_vitals(case_id: str, visit_date: date, facts: Findings, today: list[Symptom],
                 llm: CaseLLM, table: VitalEffects, seed: int) -> None:
    """Step 10: add the vitals measured at the visit to ``facts.vitals``.

    Symptoms missing from ``table`` are described by the LLM and added to it. Vitals
    the record already has for the visit day are kept, not replaced.
    """
    if missing := table.missing(today):
        table.effects.update(llm.describe_vital_effects(missing))
    measured = {m.name for m in facts.vitals if m.date == visit_date}
    rng = random.Random(f"{seed}:{case_id}:vitals")
    drawn = draw_vitals(baseline(facts, visit_date), today, table, rng)
    facts.vitals += [m for m in as_measurements(drawn, visit_date) if m.name not in measured]


def build_case(bundle: PatientBundle, visit: Visit, symptoms: SymptomIndex,
               llm: CaseLLM, seed: int, table: VitalEffects) -> Case:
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

    # Step 10: seeded vitals; the effect table is filled by the LLM for new symptoms.
    visit_vitals(case_id, visit.date, facts, present_symptoms(reason.symptoms), llm,
                 table, seed)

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


Candidate = tuple[Path, Visit]
"""A possible case: the patient's bundle file and the visit that becomes "today"."""


def select_visits(candidates: list[Candidate], n: int, seed: int) -> list[Candidate]:
    """Pick ``n`` visits, as many different illnesses as possible.

    Rotates over the illnesses (Synthea's condition name) in a seeded random order and
    takes one random visit of each per round, so common illnesses such as sinusitis
    only repeat once every illness has been used. No LLM calls: this runs before any.
    """
    rng = random.Random(f"{seed}:select")
    by_illness: dict[str, list[Candidate]] = {}
    for candidate in candidates:
        by_illness.setdefault(candidate[1].reason.display, []).append(candidate)
    queues = [by_illness[name] for name in sorted(by_illness)]
    rng.shuffle(queues)
    for queue in queues:
        rng.shuffle(queue)
    chosen: list[Candidate] = []
    while len(chosen) < n and any(queues):
        for queue in queues:
            if queue and len(chosen) < n:
                chosen.append(queue.pop())
    return chosen


def find_candidates(fhir_dir: Path, symptoms: SymptomIndex) -> list[Candidate]:
    """Step 1 for every patient. Bundles are not kept, only the visits."""
    candidates = []
    for path in sorted(fhir_dir.glob("*.json")):
        bundle = load_bundle(path)
        if bundle is not None:
            candidates += [(path, visit) for visit in candidate_visits(bundle, symptoms)]
    return candidates


def build_cases(fhir_dir: Path, symptoms_csv: Path, llm: CaseLLM, seed: int,
                cases: int | None = None, table: VitalEffects | None = None) -> list[Case]:
    """Build ``cases`` cases picked by ``select_visits`` (all candidates if None).

    The LLM is only called for the picked visits. ``table`` is updated in place with
    new symptoms; the caller saves it.
    """
    symptoms = SymptomIndex.load(symptoms_csv)
    table = VitalEffects.load() if table is None else table
    candidates = find_candidates(fhir_dir, symptoms)
    illnesses = {visit.reason.display for _, visit in candidates}
    print(f"  {len(candidates)} candidate visits, {len(illnesses)} different illnesses")
    picked = candidates if cases is None else select_visits(candidates, cases, seed)
    built = []
    for path, visit in picked:
        bundle = load_bundle(path)
        assert bundle is not None  # it gave candidates above
        built.append(build_case(bundle, visit, symptoms, llm, seed, table))
        print(f"  {built[-1].id}: {built[-1].reason_for_visit.name}")
    return built


def write_cases(cases: list[Case], out_dir: Path) -> None:
    shutil.rmtree(out_dir, ignore_errors=True)
    out_dir.mkdir(parents=True)
    for case in cases:
        (out_dir / f"{case.id}.json").write_text(case.model_dump_json(indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate ground-truth patient cases.")
    parser.add_argument("--patients", type=int, default=200,
                        help="Synthea population (cheap: no LLM calls)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--cases", type=int, default=10,
                        help="cases to build, as many different illnesses as possible; "
                             "the LLM is only called for these")
    parser.add_argument("--skip-synthea", action="store_true",
                        help="reuse the existing data/synthea output instead of regenerating")
    parser.add_argument("--no-llm", action="store_true",
                        help="offline stand-in for the LLM steps (no API key needed)")
    args = parser.parse_args()

    llm: CaseLLM = OfflineCaseLLM() if args.no_llm else OpenAICaseLLM()
    if not args.skip_synthea:
        print(f"Running Synthea: {args.patients} patients, seed {args.seed} ...")
        synthea.generate(args.patients, args.seed)
    print("Building cases:")
    table = VitalEffects.load()
    known = set(table.effects)
    cases = build_cases(synthea.FHIR_DIR, synthea.SYMPTOMS_CSV, llm, args.seed, args.cases,
                        table)
    if new := sorted(set(table.effects) - known):
        table.save()
        print(f"Added vital effects for {len(new)} symptoms: {', '.join(new)}")
    write_cases(cases, CASES_DIR)
    print(f"Wrote {len(cases)} cases to {CASES_DIR}")
    print(llm.tokens.summary())
