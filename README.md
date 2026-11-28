# SoyLever

Practice platform for medical students: hold a first patient consultation with an
LLM-simulated patient (hackaTUM project with Avelios).

## Run locally

Requires [uv](https://docs.astral.sh/uv/) and Node.js.

```bash
# Backend (FastAPI, http://localhost:8000)
uv sync --all-packages
uv run backend

# Frontend (Vite, http://localhost:5173) — in a second terminal
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. Every new session picks a random generated case (see
below) and an LLM plays the patient, so the backend needs
`export OPENAI_API_KEY=... OPENAI_MODEL=...` (or `ACTOR_MODEL` for the actor only).

To talk to the LLM patient in the terminal: `uv run chat-patient`.

## Generating patient cases (Synthea)

Patient cases come from [Synthea](https://github.com/synthetichealth/synthea), a
synthetic patient generator. Requires Java 17+.

```bash
uv sync --all-packages
export OPENAI_API_KEY=... OPENAI_MODEL=...   # or pass --no-llm to run offline
uv run generate-cases --patients 200 --cases 10 --seed 1
```

This downloads Synthea on first use, generates the patients and writes one ground-truth
case per JSON file to `data/cases/` (git-ignored). The raw
FHIR records are in `data/synthea/fhir/`; to browse one, drag
it into the [Synthea Patient Viewer](https://synthetichealth.github.io/spt/#/).
More details: [`modules/case_generation/README.md`](modules/case_generation/README.md).

## Building actor briefings

A case is the ground truth and contains the diagnosis, so the patient actor never sees
it. Instead, each case is turned into a briefing: what the patient feels and remembers,
in plain words, and when they reveal each part (opening complaint, volunteered,
on topic, only when asked directly). The website only offers cases that have a
briefing.

```bash
export OPENAI_API_KEY=... OPENAI_MODEL=...   # build-glossary only
uv run build-glossary    # plain wording for medical terms that are new (LLM, once per term)
uv run build-briefings   # data/cases/ -> data/briefings/ (deterministic, no LLM)
```

`build-glossary` adds the plain-language wording for every medical term in
`data/cases/` that is not yet in the committed glossary
(`modules/patient_simulation/src/patient_simulation/data/glossary.json`). If all
terms are known, it makes no LLM calls. `build-briefings` then rebuilds
`data/briefings/` from scratch, one JSON file per case, with the same file name as the
case. A term still missing from the glossary is left out of the briefing, and the
command lists such terms. A case whose main symptoms have no wording is skipped.
Every briefing is checked so it never names the diagnosis.

Re-run both after every `generate-cases` run: cases are rebuilt then, and old
briefings would no longer match them.

The full pipeline, from nothing to a playable patient:

```bash
uv run generate-cases --patients 200 --cases 10 --seed 1
uv run build-glossary && uv run build-briefings
uv run backend          # or: uv run chat-patient
```

More details: [`modules/patient_simulation/README.md`](modules/patient_simulation/README.md).

## Ending the visit: assessment and feedback

The student ends the visit with an assessment: up to three diagnoses, most likely
first, each with findings for and against. Submitting it closes the chat, vitals and
notes, and a reviewer LLM checks it against the true diagnosis and the evidence the
student could gather (`REVIEW_MODEL`, or `OPENAI_MODEL`). There is no UI for it yet; to
try it against a running backend:

```bash
curl -s -X POST localhost:8000/api/sessions/<id>/assessment \
  -H 'Content-Type: application/json' -d '{"differential": [
    {"diagnosis": "Acute sinusitis",
     "findings_for": ["pain over the cheeks", "worse when bending forward"],
     "findings_against": ["no fever"]},
    {"diagnosis": "Tension headache", "findings_for": ["headache"]}]}'
```

More details: [`modules/feedback/README.md`](modules/feedback/README.md).
