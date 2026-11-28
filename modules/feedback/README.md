# feedback

Feedback on the student's assessment at the end of a visit.

The student ends the visit with up to three diagnoses, most likely first, each with
findings for and against (`shared.Assessment`). One reviewer LLM call checks it:

- **Input** (`review_input.py`): the true diagnosis, the patient's other active
  conditions, the **evidence list** and the assessment. The evidence list is every
  briefing fact (from `ActorPatient.evidence()`) and every visit-day vital, each marked
  disclosed (with turn and how: volunteered, asked, asked directly, checked) or not,
  plus every detail the patient made up and said (`said.N`, the actor's
  `state.improvised`), which counts as disclosed: the student heard it.
  What the intake tile shows counts as disclosed from the start ("how: intake"): its
  age, sex and occupation (`intake.*`), the opening complaint's facts (tier A, the
  tile's reason for visit) and the briefing facts it repeats (sex, occupation).
  The conversation itself is not sent; the student reviews it themselves.
- **Output** (`shared.Review`, structured): per diagnosis, whether it is the true one,
  its plausibility, a check of every finding the student wrote, and disclosed evidence
  they left out; the vitals worth checking for this presentation (`relevant_vitals`,
  judged from what the student knew, so a normal value can count; the UI's "Relevant
  vitals checked" counts only these); a few undisclosed history items worth asking
  about; and a summary.
- Each finding gets a **status**: `disclosed` (true, learned in the visit),
  `not_elicited` (true, but never learned), `consistent_negative` (an absence the case
  confirms; whether it was asked is not known without the conversation) or `wrong`.
  And a **direction**: `correct`, `reversed` (e.g. a typical symptom listed as evidence
  against) or `irrelevant`.

**Checked by code** (`check.py`): every cited id exists; "disclosed" findings cite
disclosed evidence and "not_elicited" ones only undisclosed evidence; missed evidence
was disclosed and "worth asking" was not; relevant vitals are `vital.*` items (cleaning
  also drops repeats, and vitals from "worth asking"); one check per diagnosis and per
  finding. A
review with problems is asked again once with the problems; what remains is cleaned
and listed in `Feedback.review_issues`. The true diagnosis' rank is derived in code.

Needs `OPENAI_API_KEY` and `REVIEW_MODEL` or `OPENAI_MODEL`; optional
`REVIEW_REASONING_EFFORT`, and `REVIEW_TIMEOUT` (seconds per call, default 120; the
backend answers a timeout with 504, and `POST .../feedback` retries). Tokens are recorded under `review` and `review_retry`.

Tests: `uv run --package feedback pytest modules/feedback`.
