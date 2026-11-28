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
modules/
  shared/                 # package `shared`: Pydantic models + PatientResponder protocol
  # case_generation/      # part 1, not created yet
  # patient_simulation/   # part 2, not created yet
```

New Python modules go in `modules/<name>/` (picked up by the `modules/*` workspace
glob). Create them with `uv init --lib modules/<name>` and depend on `shared` for the
data models. A first version of the website (FastAPI `backend/` + React `frontend/`)
lives on branch `feature/website` and is not merged yet.

## Tooling

- Python: **always use uv** (`uv sync --all-packages`, `uv add --package <pkg> ...`,
  `uv run ...`). Python 3.13.

## Shared contracts

- `shared.PatientIntake` is what the student sees at the start of the visit.
  **Never expose the diagnosis or hidden findings to the student.**
- `shared.PatientResponder` is the interface the patient simulation implements:
  `reply(history)` returns an async iterator of text chunks, so replies can stream.
- The student-facing UI is in English. **Visual polish matters a lot to the judges.**

## Status

- Planning and early prototyping. Parts 1 and 2 are not started.
- The overview is rough and **will likely change**. Do not treat it as a fixed spec.
- No LLM provider has been chosen yet. Ask before assuming one.
- Planned changes:
  - The models in `shared` are placeholders. Cases will be imported from a medical
    database that follows a standard medical record format; ask which one before
    remodelling.
  - Vitals will not be shown for free. The student will have to use commands to check
    them.
