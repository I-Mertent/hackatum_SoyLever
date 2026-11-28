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

Open http://localhost:5173. The patient is currently a mock with canned replies.

## Generating patient cases (Synthea)

Patient cases come from [Synthea](https://github.com/synthetichealth/synthea), a
synthetic patient generator. Requires Java 17+.

```bash
uv sync --all-packages
uv run synthea-download                      # one-time: fetches the pinned Synthea jar (~200 MB)

cd modules/case_generation/synthea
java -jar synthea-v4.0.0.jar -p 10           # generate 10 patients
```

Records land in `modules/case_generation/synthea/output/fhir/` as FHIR JSON (one file per
patient). The jar and the output are git-ignored. To browse a record, drag the patient's
JSON file into the [Synthea Patient Viewer](https://synthetichealth.github.io/spt/#/).
More details: [`modules/case_generation/README.md`](modules/case_generation/README.md).
