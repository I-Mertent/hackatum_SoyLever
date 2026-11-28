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
