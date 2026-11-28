"""The reviewer: one LLM call per visit that checks the student's assessment.

Input: the true diagnosis, the evidence list (everything the student could have
learned, and whether they did) and the assessment. Output: a ``shared.Review``
(structured output), checked against the evidence list by code (``check.py``). A
review with problems is asked again once, with the problems; what is still wrong is
cleaned up and listed in ``Feedback.review_issues``.

Needs ``OPENAI_API_KEY`` and ``REVIEW_MODEL`` or ``OPENAI_MODEL``. Optional:
``REVIEW_REASONING_EFFORT``, and ``REVIEW_TIMEOUT`` (seconds per call, default 120; a
timeout raises ``TimeoutError``).
"""

import os
from pathlib import Path
from typing import Any

from openai import APITimeoutError
from shared import Assessment, Case, Evidence, Feedback, Review, TokenCounter
from shared.limits import CLIENT_MAX_RETRIES, seconds

from feedback.check import check_review, clean_review
from feedback.review_input import render_review_input

PROMPT = (Path(__file__).with_name("prompt.md")).read_text()
MAX_RETRIES = 1
REVIEW_TIMEOUT = 120.0
"""Seconds per review call (``REVIEW_TIMEOUT``)."""


def review_configured() -> bool:
    model = os.environ.get("REVIEW_MODEL") or os.environ.get("OPENAI_MODEL")
    return bool(os.environ.get("OPENAI_API_KEY") and model)


class Reviewer:
    def __init__(
        self,
        *,
        client: Any = None,
        model: str | None = None,
        tokens: TokenCounter | None = None,
        reasoning_effort: str | None = None,
        max_retries: int = MAX_RETRIES,
    ) -> None:
        self.model = model or os.environ.get("REVIEW_MODEL") or os.environ.get("OPENAI_MODEL")
        if not self.model:
            raise RuntimeError("Set REVIEW_MODEL or OPENAI_MODEL (e.g. gpt-6.2-sol).")
        if client is None:
            from openai import AsyncOpenAI

            client = AsyncOpenAI(max_retries=CLIENT_MAX_RETRIES)
        self.client = client
        self.timeout = seconds("REVIEW_TIMEOUT", REVIEW_TIMEOUT)
        self.tokens = tokens if tokens is not None else TokenCounter()
        self.reasoning_effort = reasoning_effort or os.environ.get("REVIEW_REASONING_EFFORT")
        self.max_retries = max_retries

    async def review(self, case: Case, evidence: list[Evidence],
                     assessment: Assessment) -> Feedback:
        text = render_review_input(case, evidence, assessment)
        note: str | None = None
        errors: list[str] = []
        review: Review | None = None
        for attempt in range(self.max_retries + 1):
            content = text if note is None else f"{text}\n\n<problems>\n{note}\n</problems>"
            review = await self._call(content, "review" if attempt == 0 else "review_retry")
            errors = check_review(review, assessment, evidence)
            if not errors:
                break
            note = ("Your previous review was rejected. Fix these problems and return the "
                    "whole review again:\n- " + "\n- ".join(errors))
        assert review is not None
        review = clean_review(review, evidence)
        rank = next((i for i, h in enumerate(review.hypotheses, 1) if h.matches_true_diagnosis),
                    None)
        return Feedback(
            diagnosis=case.reason_for_visit.name,
            true_diagnosis_rank=rank,
            review=review,
            evidence=evidence,
            review_issues=check_review(review, assessment, evidence),
        )

    async def _call(self, content: str, step: str) -> Review:
        extra = {"reasoning": {"effort": self.reasoning_effort}} if self.reasoning_effort else {}
        try:
            response = await self.client.responses.parse(
                model=self.model,
                # A developer message, not `instructions`: identical for every review, so
                # it stays cacheable (top-level instructions are never cached on GPT-6.2+).
                input=[{"role": "developer", "content": PROMPT},
                       {"role": "user", "content": content}],
                text_format=Review,
                timeout=self.timeout,
                **extra,
            )
        except APITimeoutError as e:
            raise TimeoutError("the review took too long") from e
        self._record(step, response)
        if response.output_parsed is None:
            raise RuntimeError("the reviewer model returned no review")
        return response.output_parsed

    def _record(self, step: str, response: Any) -> None:
        if (usage := getattr(response, "usage", None)) is None:
            return
        self.tokens.add(
            step,
            input_tokens=usage.input_tokens or 0,
            output_tokens=usage.output_tokens or 0,
            cached_input_tokens=getattr(usage.input_tokens_details, "cached_tokens", 0) or 0,
            reasoning_tokens=getattr(usage.output_tokens_details, "reasoning_tokens", 0) or 0,
        )
