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
  cases.py                #   new session: random case + briefing -> ActorPatient, intake
  review.py               #   end of visit: evidence list + reviewer
  sessions.py             #   in-memory session store (lost on restart)
modules/
  shared/                 # package `shared`: Pydantic models, PatientResponder protocol,
                          #   TokenCounter, spoiler guard (leaks.py)
  case_generation/        # part 1: Synthea bundle -> ground-truth Case
  patient_simulation/     # part 2: Case -> actor briefing (briefing/) -> actor LLM (actor/)
  feedback/               # after the visit: review of the student's assessment (LLM)
data/                     # generated, git-ignored: synthea/, cases/, briefings/
                          #   (paths in modules/shared/src/shared/paths.py)
frontend/                 # React + Vite + TypeScript + Tailwind v4 + lucide-react
  src/api.ts              #   API client + TS types (mirror shared/models.py by hand)
  src/components/         #   Tile, PatientTile, ChatTile, NotesTile,
                          #   AssessmentTile, FeedbackTile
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
- Each new session loads a random case from `data/cases/` that has a briefing in
  `data/briefings/`. The `Case` stays on the server (`Session.case`).
- The intake tile shows only what a doctor would know at the start (`PatientIntake`:
  name, age, sex, occupation, and the briefing's opening statement as reason for
  visit). No history, medications or allergies: the student asks for them.
  **Never send the diagnosis or hidden findings to the frontend before the visit
  has ended** (only `Feedback`, after the assessment, contains them).
- Vitals start hidden. Clicking one calls `POST /api/sessions/{id}/vitals/{kind}`,
  which returns the value measured on the visit day, or "not measured" (older
  check-up values do not count). Checks are stored in `Session.vital_checks` and
  passed to the responder (`note_vital_check`): the actor's `<encounter_state>` lists
  them, never their results.
- Chat: `POST /api/sessions/{id}/messages` streams the patient reply as chunked plain
  text. The backend calls `session.responder.reply(history)`. Any object that matches
  `shared.PatientResponder` (an async iterator of text chunks) works; the backend uses
  `patient_simulation.actor.ActorPatient`. There is no mock: without
  `OPENAI_API_KEY` and `OPENAI_MODEL` (or `ACTOR_MODEL`), new sessions fail with a 503
  that the page shows. The actor's token usage is printed when the server stops.
- Notes autosave via `PUT /api/sessions/{id}/notes`.
- The visit ends with `POST /api/sessions/{id}/assessment` (`shared.Assessment`: up to
  three diagnoses, most likely first, each with findings for and against). That
  closes chat, vitals and notes (409 afterwards) and returns `shared.Feedback` from
  `feedback.Reviewer`: one LLM call that sees the true diagnosis, the evidence list
  (briefing facts from `ActorPatient.evidence()` plus visit-day vitals, each marked
  disclosed or not, plus the details the patient made up in the conversation; what
  the intake tile shows counts as disclosed from the start) and the assessment, but not the conversation. It also
  judges which vitals were relevant for the presentation (`Review.relevant_vitals`);
  the UI's "Relevant vitals checked" counts only those. Its claims are checked
  against the evidence list in code. `GET .../feedback` returns it again;
  `POST .../feedback` retries a failed review.
- UI for the end of the visit: "End visit" in the header swaps the chat tile for the
  assessment form (`AssessmentTile`; "Back to consultation" keeps the chat). The notes
  stay open beside it, because the student writes the assessment from them. Submitting
  replaces the centre tile with `FeedbackTile` (true diagnosis, check of every finding,
  missed evidence, worth asking, plus a Conversation tab with the transcript); vitals
  and notes become read-only. A failed review (502/504) shows "Review again".
- The UI is in English. **Visual polish matters a lot to the judges**, so keep the clean
  slate/teal look consistent.

## Status

- The website runs end to end on real cases with the actor LLM.
- Part 1 (case_generation) works, including generated visit-day vitals (step 10).
  Part 2 has the briefing step (Case -> filled `patient_case.json` via glossary,
  recall and tables) and the actor (`patient_simulation.actor`, briefing -> LLM
  patient with disclosure tracking; try it with `uv run chat-patient`).
- Emotions: five axes (tension, mood, trust, shame, dominance), floats in [-2, 2] kept
  in `EncounterState.feelings` (`actor/emotion.py`). Each turn a separate small LLM call
  (`actor/appraise.py`, step `appraise`, no case facts) judges which way the student's
  message pushed each axis; the character's dispositions (`Character.tension` …
  `dominance`) set start values and asymmetric gains. No drift. The actor only sees
  labels ("guarded"), never numbers. The backend prints a `[feelings]` line per turn.
- The feedback module reviews the end-of-visit assessment, shown in `FeedbackTile`.
- **Never let the diagnosis reach the actor**: anything written for it goes through
  `shared.leaks` / `patient_simulation.briefing.Guard`.
- The overview is rough and **will likely change**. Do not treat it as a fixed spec.
- Live LLM calls have explicit time limits (`shared/limits.py`; the SDK default would
  wait 10 minutes and retry twice): actor call 60 s, whole turn 150 s, appraisal 20 s,
  review 120 s, one SDK retry. Override with `ACTOR_CALL_TIMEOUT`,
  `ACTOR_TURN_TIMEOUT`, `APPRAISER_TIMEOUT`, `REVIEW_TIMEOUT` (seconds). A timed-out
  turn changes no state and returns 504 ("send your message again"); a failed or slow
  appraisal counts as no change and the patient still replies.
- LLM provider: OpenAI (Responses API). The actor uses `ACTOR_MODEL` or
  `OPENAI_MODEL` (e.g. `gpt-6.2-sol`), the reviewer `REVIEW_MODEL` or `OPENAI_MODEL`.
- Planned changes:
  - The models in `shared` are placeholders. Cases will be imported from a medical
    database that follows a standard medical record format; ask which one before
    remodelling.
