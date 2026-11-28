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
uv run generate-cases --patients 10 --seed 1
```

This downloads Synthea on first use, generates the patients and writes one ground-truth
case per JSON file to `data/cases/` (git-ignored). The raw
FHIR records are in `data/synthea/fhir/`; to browse one, drag
it into the [Synthea Patient Viewer](https://synthetichealth.github.io/spt/#/).
More details: [`modules/case_generation/README.md`](modules/case_generation/README.md).
