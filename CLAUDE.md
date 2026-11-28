# CLAUDE.md

## Project overview

Hackathon project (hackaTUM) built with **Avelios**: a practice platform where medical
students hold a first patient conversation with a simulated patient.

**Problem:** students normally practise these first conversations with paid actors. There
are far more students than actors, so there is almost no room for practice.

**Idea:** generate a patient case, use an LLM to turn it into a realistic everyday person
who is visiting a doctor, and let the student talk to that patient on a website. The LLM
plays different characters (personalities, ways of speaking, levels of worry, and so on).

## Architecture (rough, subject to change)

The system has three parts:

1. **Case creation**: produce a patient case or record (diagnosis, findings, history,
   demographics). This is the ground truth.
2. **Patient transformation**: turn the case into what the patient actually experiences.
   The patient does **not** know their diagnosis or medical terms. They describe how they
   feel in everyday language, in keeping with their character. The clinical facts must
   not leak into how the patient talks.
3. **Student presentation**: a website where the student talks to the simulated patient.

**Interaction mode:** chat (text) only for now. Voice and avatars were left out on
purpose, because they add many failure points in non-verbal communication.

## Repo layout

```
pyproject.toml            # uv workspace root (virtual, no package of its own)
backend/                  # FastAPI app: package `backend`, src/backend/
  main.py                 #   API routes (/api/...), entry point `uv run backend`
  sessions.py             #   in-memory session store (lost on restart)
  patients.py             #   new session: random briefing + ActorPatient, or the mock
  mock_patient.py         #   placeholder intake + canned streaming replies (fallback)
modules/
  shared/                 # package `shared`: Pydantic models, PatientResponder protocol,
                          #   TokenCounter, spoiler guard (leaks.py)
  case_generation/        # part 1: Synthea bundle -> ground-truth Case
  patient_simulation/     # part 2: Case -> actor briefing (briefing/) -> actor LLM (actor/)
data/                     # generated, git-ignored: synthea/, cases/, briefings/
                          #   (paths in modules/shared/src/shared/paths.py)
frontend/                 # React + Vite + TypeScript + Tailwind v4 + lucide-react
  src/api.ts              #   API client + TS types (mirror shared/models.py by hand)
  src/components/         #   Tile, PatientTile, ChatTile, NotesTile
```

New Python modules go in `modules/<name>/` (picked up by the `modules/*` workspace
glob). Create them with `uv init --lib modules/<name>` and depend on `shared` for the
data models.

## Tooling and commands

- Python: **always use uv** (`uv add --package <pkg> ...`, `uv run ...`). Python 3.13.
- Backend: `uv sync --all-packages && uv run backend` serves on :8000 with reload.
- Frontend: `cd frontend && npm run dev` serves on :5173 and proxies `/api` to :8000.
  Run `npm run build` to type-check and build.

## LLM calls: always count tokens

- **Every LLM call must record its token usage** in a `shared.TokenCounter`
  (`modules/shared/src/shared/usage.py`), under a step name that says what the call
  is for (e.g. `fill_profile`). Record input, cached input, output and reasoning
  tokens from the provider's usage field.
- Every command or run that makes LLM calls prints `counter.summary()` at the end.
- Example: `OpenAICaseLLM._ask` in `modules/case_generation/src/case_generation/llm.py`.
- Test that usage is recorded with a fake client (no network, no API key), as in
  `modules/case_generation/tests/test_pipeline.py`.

## Website (part 3)

The page has three tiles: patient intake info (left), the chat (centre) and the
student's notes (right).
- The intake tile shows only what a doctor would know at the start (`PatientIntake`).
  **Never send the diagnosis or hidden findings to the frontend.**
- Chat: `POST /api/sessions/{id}/messages` streams the patient reply as chunked plain
  text. The backend calls `session.responder.reply(history)`. Any object that matches
  `shared.PatientResponder` (an async iterator of text chunks) works: `ActorPatient`
  when `data/briefings/` and an API key are present, `MockPatient` otherwise.
- Notes autosave via `PUT /api/sessions/{id}/notes`.
- The UI is in English. **Visual polish matters a lot to the judges**, so keep the clean
  slate/teal look consistent.

## Status

- The website runs end to end against a mock patient.
- Part 1 (case_generation) works. Part 2 has the briefing step (Case -> filled
  `patient_case.json` via glossary, recall and tables) and the actor
  (`patient_simulation.actor`, briefing -> LLM patient with disclosure tracking).
- **Never let the diagnosis reach the actor**: anything written for it goes through
  `shared.leaks` / `patient_simulation.briefing.Guard`.
- The overview is rough and **will likely change**. Do not treat it as a fixed spec.
- LLM provider: OpenAI (Responses API). The actor uses `ACTOR_MODEL` or
  `OPENAI_MODEL` (e.g. `gpt-6.2-sol`).
- Planned changes:
  - The models in `shared` are placeholders. Cases will be imported from a medical
    database that follows a standard medical record format; ask which one before
    remodelling.
  - Vitals will not be shown for free. The student will have to use commands to check
    them, so the intake tile will shrink.
