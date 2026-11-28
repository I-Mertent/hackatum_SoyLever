"""The student's assessment at the end of a visit, and the feedback on it.

The student ends the visit with up to three diagnoses, most likely first, each with
the findings for and against it. A reviewer model checks that against the true
diagnosis and the evidence the student could gather (``Evidence``).

``Feedback`` names the diagnosis: send it to the frontend only after the visit ended.
"""

from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

MAX_HYPOTHESES = 3


class Hypothesis(BaseModel):
    diagnosis: str
    findings_for: list[str] = Field(default_factory=list)
    findings_against: list[str] = Field(default_factory=list)

    @field_validator("diagnosis")
    @classmethod
    def _diagnosis_given(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("diagnosis is empty")
        return v.strip()

    @field_validator("findings_for", "findings_against")
    @classmethod
    def _drop_blank(cls, v: list[str]) -> list[str]:
        return [x.strip() for x in v if x.strip()]


class Assessment(BaseModel):
    differential: list[Hypothesis] = Field(min_length=1, max_length=MAX_HYPOTHESES)
    """Most likely first."""
    submitted_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class Evidence(BaseModel):
    """One thing the student could learn in the visit, and whether they did.

    Intake items are what the intake tile shows from the start (age, sex, occupation);
    history items are the actor briefing's facts (plain wording, as the patient knows
    them); vital items are the visit-day measurements; said items are details the
    patient made up during the conversation (not in the case, but the student heard
    them, so they count as true and disclosed).
    """

    id: str
    source: Literal["intake", "history", "vital", "said"]
    tier: str | None = None
    """A-D for history facts (see the actor's disclosure tiers)."""
    text: str
    disclosed: bool
    how: str | None = None
    """opening, volunteered, asked or asked_directly (history); checked (vital);
    improvised (said); intake (shown on the intake tile: intake items, the opening
    complaint's facts and briefing facts the tile repeats)."""
    turn: int | None = None
    """The patient reply that disclosed it."""


# --- Review: filled by the reviewer model (strict schema: every field required) ------

FindingStatus = Literal["disclosed", "not_elicited", "consistent_negative", "wrong"]


class FindingCheck(BaseModel):
    finding: str
    """The student's words, copied."""
    evidence_ids: list[str]
    status: FindingStatus
    """disclosed: true and learned in the visit. not_elicited: true, but never learned.
    consistent_negative: an absence the case confirms (whether it was asked is not
    known). wrong: false about this patient."""
    direction: Literal["correct", "reversed", "irrelevant"]
    """Whether it really argues for (or against) the diagnosis, as the student placed it."""
    comment: str


class MissedEvidence(BaseModel):
    evidence_id: str
    belongs: Literal["for", "against"]
    why: str


class HypothesisReview(BaseModel):
    diagnosis: str
    matches_true_diagnosis: bool
    plausibility: Literal["plausible", "possible_but_unlikely", "implausible"]
    findings_for: list[FindingCheck]
    findings_against: list[FindingCheck]
    missed_evidence: list[MissedEvidence]
    """Disclosed evidence that clearly bears on this diagnosis but was not used."""
    comment: str


class RelevantVital(BaseModel):
    evidence_id: str
    """A ``vital.*`` item: a vital a careful student should check for this presentation."""
    why: str


class WorthAsking(BaseModel):
    evidence_id: str
    """An item the student never learned."""
    why: str


class Review(BaseModel):
    hypotheses: list[HypothesisReview]
    """One per assessment diagnosis, same order."""
    relevant_vitals: list[RelevantVital]
    """Vitals worth checking for this presentation, checked or not (the reviewer's
    judgement; normal values count too, since they help rule things out)."""
    worth_asking: list[WorthAsking]
    """History items the student never learned that would have helped (not vitals)."""
    summary: str


class Feedback(BaseModel):
    diagnosis: str
    """The true diagnosis (revealed only after the visit)."""
    true_diagnosis_rank: int | None
    """1-3: where the student placed it; None if not in the differential."""
    review: Review
    evidence: list[Evidence]
    """What every evidence id in the review means."""
    review_issues: list[str] = Field(default_factory=list)
    """Inconsistencies in the review that the code found and could not fix."""
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
