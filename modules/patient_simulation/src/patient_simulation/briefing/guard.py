"""Keep the diagnosis out of the briefing (uses ``shared.leaks``).

Builders call ``Guard.ok`` on every item and drop the ones that leak. ``Guard.check``
scans the finished briefing as a last safety net and raises ``BriefingLeak``.
"""

import json
from typing import Any

from shared import Case, find_leaks, forbidden_terms

from patient_simulation.briefing.glossary import Glossary, Kind


class BriefingLeak(Exception):
    pass


class Guard:
    def __init__(self, case: Case, glossary: Glossary) -> None:
        reason = case.reason_for_visit
        allowed = [s.name for s in reason.symptoms]
        for s in reason.symptoms:
            if entry := glossary.get(Kind.SYMPTOM, s.name):
                allowed += entry.plain.model_dump().values()
        # The diagnosis in plain words ("sinus infection") is forbidden too, unless the
        # phrase is part of a symptom's own wording (then it describes the symptom).
        extra = []
        if entry := glossary.get(Kind.CONDITION, reason.name):
            extra = [
                p for p in entry.plain.model_dump().values()
                if not any(find_leaks(a, [p.lower()]) for a in allowed)
            ]
        self.terms = forbidden_terms(reason.name, reason.snomed_code, extra, allowed)
        self._reason = (reason.name, reason.snomed_code)

    def ok(self, text: str | None) -> bool:
        return bool(text) and not find_leaks(text, self.terms)

    def related(self, condition_name: str) -> bool:
        """Is this (earlier or other) condition the same or a close relative of today's
        diagnosis? Judged on the raw medical name, e.g. "Chronic sinusitis"."""
        return condition_name == self._reason[0] or bool(find_leaks(condition_name, self.terms))

    def check(self, dump: dict[str, Any]) -> None:
        leaks = find_leaks(json.dumps(dump, ensure_ascii=False), self.terms)
        if leaks:
            raise BriefingLeak(f"briefing names the diagnosis: {leaks}")
