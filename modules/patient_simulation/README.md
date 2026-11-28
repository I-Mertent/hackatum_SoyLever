# patient_simulation

Part 2 of SoyLever: turns a ground-truth patient case into an **actor briefing** and has
an LLM play that patient in the chat.

```
case_generation (part 1)  ──►  translate.build_briefing  ──►  ActorBriefing
                                        ▲                          │
                                     Persona                       ▼
                                                     responder.SimulatedPatient ──► backend chat
```

**Status:** skeleton only. Every function raises `NotImplementedError` and the models
have no fields yet.

## Ground rule

The patient does **not** know their diagnosis or medical terms. They describe how they
feel in everyday language, in keeping with their character. No clinical facts may
leak from the case into the briefing or into the patient's replies.

## Layout

```
src/patient_simulation/
  briefing.py    # ActorBriefing: what the patient-actor knows (lay terms only)
  persona.py     # Persona: personality, speech style, level of worry, ...
  translate.py   # build_briefing(case, persona) -> ActorBriefing
  responder.py   # SimulatedPatient: implements shared.PatientResponder
  prompts/       # prompt templates as text files
tests/
```

## Integration points

- **Input:** the case from `case_generation`. Its model is not defined yet (Synthea
  FHIR R4 bundles for now), so `build_briefing` takes `object` until it is.
- **Output:** `SimulatedPatient` matches `shared.PatientResponder`
  (`reply(history) -> AsyncIterator[str]`). The backend uses it in place of
  `MockPatient` in `backend/src/backend/sessions.py`.

## Open questions

- LLM provider: not chosen yet.
- Fields of `ActorBriefing` and `Persona`.
- Whether `ActorBriefing` moves to `shared` once the backend needs it.

## Commands

```sh
uv sync --all-packages                          # from the repo root
uv run --package patient-simulation pytest modules/patient_simulation
```
