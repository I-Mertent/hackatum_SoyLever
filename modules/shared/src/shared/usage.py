"""Count the LLM tokens a module consumes, per step.

Every LLM call in the project records its usage here (see CLAUDE.md), so each run can
report what it cost.
"""

import logging
from dataclasses import dataclass, field

log = logging.getLogger(__name__)


@dataclass
class StepUsage:
    calls: int = 0
    input_tokens: int = 0
    cached_input_tokens: int = 0
    output_tokens: int = 0
    reasoning_tokens: int = 0
    """Part of ``output_tokens``; spent on hidden reasoning by reasoning models."""

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens


@dataclass
class TokenCounter:
    steps: dict[str, StepUsage] = field(default_factory=dict)
    live: bool = False
    """Log one line per call (INFO, logger ``shared.usage``) as it is recorded, e.g. in
    the backend console."""

    def add(
        self,
        step: str,
        input_tokens: int,
        output_tokens: int,
        cached_input_tokens: int = 0,
        reasoning_tokens: int = 0,
    ) -> None:
        usage = self.steps.setdefault(step, StepUsage())
        usage.calls += 1
        usage.input_tokens += input_tokens
        usage.cached_input_tokens += cached_input_tokens
        usage.output_tokens += output_tokens
        usage.reasoning_tokens += reasoning_tokens
        if self.live:
            log.info("%s", self.call_line(step, input_tokens, output_tokens,
                                          cached_input_tokens, reasoning_tokens))

    def call_line(
        self,
        step: str,
        input_tokens: int,
        output_tokens: int,
        cached_input_tokens: int = 0,
        reasoning_tokens: int = 0,
    ) -> str:
        """One call's usage plus the running total, for live output."""
        return (
            f"[tokens] {step}: in {input_tokens:,} (cached {cached_input_tokens:,})"
            f"  out {output_tokens:,} (reasoning {reasoning_tokens:,})"
            f"  | run total {self.total.total_tokens:,}"
        )

    @property
    def total(self) -> StepUsage:
        total = StepUsage()
        for u in self.steps.values():
            total.calls += u.calls
            total.input_tokens += u.input_tokens
            total.cached_input_tokens += u.cached_input_tokens
            total.output_tokens += u.output_tokens
            total.reasoning_tokens += u.reasoning_tokens
        return total

    def summary(self) -> str:
        if not self.steps:
            return "Token usage: no LLM calls."
        rows = [*self.steps.items(), ("TOTAL", self.total)]
        width = max(len(name) for name, _ in rows)
        lines = [
            "Token usage:",
            f"  {'step':<{width}}  {'calls':>5}  {'input':>9}  {'(cached)':>9}"
            f"  {'output':>9}  {'(reasoning)':>11}  {'total':>9}",
        ]
        for name, u in rows:
            lines.append(
                f"  {name:<{width}}  {u.calls:>5}  {u.input_tokens:>9,}"
                f"  {u.cached_input_tokens:>9,}  {u.output_tokens:>9,}"
                f"  {u.reasoning_tokens:>11,}  {u.total_tokens:>9,}"
            )
        return "\n".join(lines)
