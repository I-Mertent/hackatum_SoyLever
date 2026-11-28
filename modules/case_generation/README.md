# case_generation

Part 1 of SoyLever: creates the ground-truth patient cases.

Cases come from [Synthea](https://github.com/synthetichealth/synthea), a synthetic
patient generator. Synthea is **not** checked into this repo. A pinned release jar is
downloaded into `synthea/` (git-ignored).

## Setup

Requires Java 17+.

```sh
uv run synthea-download          # fetches the pinned jar (see SYNTHEA_VERSION in synthea.py)
```

## Generating cases

```sh
export OPENAI_API_KEY=...        # needed for the LLM steps
export OPENAI_MODEL=...          # no default, pick the model you have access to

uv run generate-cases --patients 200 --cases 10 --seed 1
```

This runs Synthea (with its symptom export on) into `data/synthea/` at the repo root,
then writes one ground-truth case per JSON file to `data/cases/`. Both folders are
git-ignored (paths in `shared/paths.py`) and
rebuilt on every run. Synthea is cheap, so generate many patients: they give a
few hundred candidate visits. Only `--cases` of them are built (the LLM is called
only for these), picked so that as many different illnesses as possible appear;
sinusitis and sore throat, the most common, repeat only once every illness has
been used.

| Option | |
|---|---|
| `--skip-synthea` | reuse the existing `data/synthea/` |
| `--no-llm` | offline stand-in for the LLM steps (occupation "unknown", the two most severe symptoms lead, present illness unknown, new symptoms leave vitals unchanged); no key needed |
| `--patients N` | Synthea population (default 200) |
| `--cases N` | cases to build (default 10), about 3-4 LLM calls each |

The case model is `shared.Case` (`modules/shared/src/shared/case.py`). It is the full
truth, diagnosis included: **never send it to the frontend as is.**

### How a case is built

1. **Pick the visit ("today")**: a symptom/problem visit whose illness has symptoms in
   Synthea's export. Only the first visit per illness; follow-ups are skipped.
2. **Cut off the future**: everything after the visit is dropped. End dates on or after
   the visit, and treatment started on the visit day, are not known yet.
3. **Organise** into active illnesses, history (past conditions, medications with
   reason and dosage, procedures, vaccinations, allergies, care plans, hospital stays
   and emergency visits) and findings (social findings,
   questionnaire answers, latest vitals and labs). Social findings are an explicit
   list in `organize.py` (`SOCIAL_FINDINGS`).
4. **Active illnesses**: started on or before the visit and not yet resolved.
5. **Symptoms**: the ones Synthea simulated for this illness episode (severity 0-100),
   matched by patient, illness name and age, because the CSV has no dates.
6. **Character**: random traits (`character.py`), with a few findings shifting the odds
   (e.g. a high anxiety score makes "anxious" more likely). Seeded per case.
7. **LLM: occupation and lifestyle** (diet, exercise, sleep, hobbies), consistent with
   the social findings. Private topics (alcohol, money, safety...) are left out on
   purpose: the briefing takes them from the record and decides who hears them.
8. **LLM: main symptoms**: which symptoms the patient leads with, given character and
   profile. Only names of present symptoms (severity > 0) are accepted.
9. **LLM: present illness**: how today's complaint feels to the patient (onset,
   quality, location, triggers, what they tried, e.g. over-the-counter medicine). The
   model knows the diagnosis so the details fit it; any field that names the
   diagnosis is dropped (`shared.leaks`). Stored on the case as ground truth.
10. **Visit-day vitals** (`vitals.py`): Synthea only takes vitals at check-ups, never at
   symptom visits, so heart rate, blood pressure, temperature, respiratory rate and
   SpO2 are drawn here: the latest check-up value (or an adult normal value) plus a
   shift per symptom, from `data/vital_effects.json` (committed, editable). Each entry
   is a mean and sd per vital at severity 100, scaled by severity; with several
   symptoms the largest shift per vital wins, and fever also raises heart rate. A
   symptom missing from the table is described once by the LLM and saved
   (`--no-llm`: no effect, not saved). Written to `findings.vitals`, dated on the visit
   day; real visit-day values, if a record has them, are kept.

Steps 1-6 are deterministic; step 10 is seeded. Tests: `uv run --package case-generation pytest modules/case_generation`.

## Synthea output

Each patient file is a FHIR `Bundle` holding the patient's whole simulated life history
(conditions, encounters, observations, medications, ...). The
`hospitalInformation*.json` and `practitionerInformation*.json` files are not patients.

## Viewing records

- **[Synthea Patient Viewer](https://synthetichealth.github.io/spt/#/)**: drag a patient
  JSON file in to see conditions, medications, encounters, and other resources as readable lists.
  The data is synthetic, so uploading it is fine.
- **[clinFHIR Bundle Visualizer](https://clinfhir.com/clinfhir/bundleViewer.html)**: shows
  how the resources in a bundle reference each other, as a graph.
