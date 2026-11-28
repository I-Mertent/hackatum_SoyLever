"""What the reviewer model sees: the true diagnosis, the evidence list and the
student's assessment. The conversation itself is left out (the student reviews it)."""

from shared import Assessment, Case, Evidence

HOW = {
    "opening": "said in the opening",
    "volunteered": "volunteered",
    "asked": "asked",
    "asked_directly": "asked directly",
    "checked": "checked",
    "improvised": "made up by the patient",
    "intake": "shown on the intake form",
}


def _evidence_line(e: Evidence) -> str:
    kind = {"vital": "vital", "said": "said in the conversation, not in the case",
            "intake": "intake form"}.get(
        e.source, f"history, tier {e.tier}" if e.tier else "history")
    if e.disclosed:
        when = f"turn {e.turn}, " if e.turn else ""
        status = f"disclosed ({when}{HOW.get(e.how or '', e.how or 'yes')})"
    else:
        status = "not disclosed"
    return f"- [{e.id}] ({kind}) {e.text} -- {status}"


def render_review_input(case: Case, evidence: list[Evidence], assessment: Assessment) -> str:
    others = [i.name for i in case.active_illnesses
              if i.snomed_code != case.reason_for_visit.snomed_code]
    lines = [
        "<true_diagnosis>",
        case.reason_for_visit.name,
        "</true_diagnosis>",
        "",
        "<other_active_conditions>",
        "\n".join(f"- {name}" for name in others) or "(none)",
        "</other_active_conditions>",
        "",
        "<evidence>",
        *(_evidence_line(e) for e in evidence),
        "</evidence>",
        "",
        "<assessment>",
    ]
    for i, h in enumerate(assessment.differential, 1):
        lines.append(f"{i}. {h.diagnosis}")
        lines.append("   Findings for:")
        lines += [f"   - {f}" for f in h.findings_for] or ["   (none given)"]
        lines.append("   Findings against:")
        lines += [f"   - {f}" for f in h.findings_against] or ["   (none given)"]
    lines.append("</assessment>")
    return "\n".join(lines)
