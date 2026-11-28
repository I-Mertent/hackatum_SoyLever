# patient_simulation

Part 2 of SoyLever: turn a ground-truth case into a simulated patient, in two steps:
**case -> actor briefing** (`briefing/`, deterministic) and **briefing -> actor**
(`actor/`, the LLM that plays the patient; a `shared.PatientResponder`).

## Briefing

The briefing follows `patient_case.json` (repo root), a standard template for briefing
human simulated-patient actors. The actor never sees the diagnosis.

```sh
uv run build-glossary     # translate new terms of all cases (LLM, once per term)
uv run build-briefings    # cases -> briefings, deterministic, no LLM
```

Cases are read from `data/cases/`, and the briefings are written to `data/briefings/`
(repo root, git-ignored; see `shared/paths.py`).

### How a briefing is built

1. **Glossary** (`data/glossary.json`, committed): every medical term of a case has a
   neutral plain wording in three variants by health knowledge (low / medium /
   reads up online), plus severity, `memorable`, `sensitive` and `gynecologic` flags.
   Terms are translated by an LLM once (`build-glossary`). After that the file is
   read-only and can be edited by hand. A term missing from it is **dropped** from the
   briefing, never copied raw. The personal voice is added later by the actor LLM.
2. **Recall** (`recall.py`): the patient does not remember everything. Each item is
   remembered with `p = base * 0.5 ** (years / half_life) * character_factor`. The
   table is at the top of the file. Today's symptoms are remembered by severity
   (severity 0 means absent). Paperwork procedures are never remembered. The draw is
   seeded per case.
3. **Sections** (`sections.py`, `social.py`): tables and templates fill the
   template from what is remembered. Today's complaint details come from the case's
   `present_illness` (case_generation step 9).
4. **Disclosure tiers**: A = main symptoms; B = other strong symptoms (none if the
   patient is terse); C = the rest, when the topic comes up; D = only when asked
   directly: sensitive items (drugs, heavy drinking, abuse, going without food...), and
   an earlier episode of the same illness ("something similar happened before"). A
   guarded patient also keeps private items (stress, money worries) for D.
5. **Spoiler guard** (`guard.py`, `shared.leaks`): every item is checked against the
   diagnosis, its plain wording and its distinctive words ("sinusitis", but not
   "sinus"). Leaking items are dropped, and the finished briefing is checked again.

**Cuts.** Empty fields leave no key (dynamic cut). Fields that are never filled are
listed with reasons in `briefing/model.py` (static cut): non-verbal presentation (chat
only), family history (not in Synthea), physical exam (student commands), and some
social history fields that have no source data.

## Actor

```sh
export OPENAI_API_KEY=... OPENAI_MODEL=gpt-6.2-sol   # or ACTOR_MODEL for the actor only
uv run chat-patient                                 # first briefing in data/briefings/
uv run chat-patient data/briefings/<case>.json --dry-run   # show the prompt, no LLM call
```

`ActorPatient(briefing, forbidden_terms=guard_terms(case))` plays one session; the
backend creates one per new session (`backend/src/backend/cases.py`).

### How a turn works

1. **Compile** (`compile.py`, once per session): the briefing becomes a table of facts,
   each with an id (`hpi.onset`, `pmh.illnesses_injuries.2`, `D3`) and its tier. List
   items become one fact each, and a `[if asked about X]` prefix becomes the fact's
   trigger. The system prompt (`prompt.md` + the facts) is identical on every turn, so
   OpenAI caches it.
2. **Ask** (`responder.py`): the request is the system prompt, the conversation as
   plain text, and a last message with `<encounter_state>` (what was disclosed, which B
   items and patient prompts are still open, improvised details, vitals the student
   checked on the website, without results) and the student's
   words. The model must call `patient_turn` (strict schema): bookkeeping first,
   utterance last.
3. **Check** (`turn.validate`): a C or D fact needs a quote of the student's words that
   unlock it, D facts need `asked_directly`, no stage directions (chat only), and the
   spoiler guard (`shared.leaks`, same terms as the briefing). A failing reply is
   discarded and asked again once, with the errors.
4. **Fail safe**: a reply that still names the diagnosis is replaced by a neutral line
   and nothing of it is recorded. Other leftover problems are cleaned and kept in
   `state.warnings`.
5. **Apply**: the state is updated and only the utterance is streamed to the student.
   `ActorPatient.log()` keeps every turn's bookkeeping for grading.

Tokens are recorded per call under `actor_reply` and `actor_retry`.
`ACTOR_REASONING_EFFORT` (e.g. `low`) trades depth for faster replies; keep it fixed
for a session, since changing it breaks the prompt cache.

Time limits: each actor call times out after 60 s (`ACTOR_CALL_TIMEOUT`), the whole
turn after 150 s (`ACTOR_TURN_TIMEOUT`, waiting for an earlier turn included), the
appraisal after 20 s (`APPRAISER_TIMEOUT`); the clients retry once. A timed-out turn
raises `PatientTimeout` and leaves the state unchanged, so the message can simply be
sent again. A failed or slow appraisal counts as no change and the reply goes ahead.

Tests: `uv run --package patient-simulation pytest modules/patient_simulation`.
