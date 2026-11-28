# patient_simulation

Part 2 of SoyLever: turn a ground-truth case into a simulated patient. So far this
covers the first half, **case -> actor briefing**. The actor LLM (the
`PatientResponder` that will replace `MockPatient`) comes next.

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

Tests: `uv run --package patient-simulation pytest modules/patient_simulation`.
