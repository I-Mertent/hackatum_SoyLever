"""Check the reviewer's output against the evidence list, and clean what is left.

Every evidence id the review cites is known, so code can check what the model claims:
a finding marked "disclosed" must cite an item the student actually got, missed
evidence must be something they got, and "worth asking" something they did not.
"""

from shared import Assessment, Evidence, FindingCheck, Review


def _check_finding(where: str, fc: FindingCheck, ev: dict[str, Evidence]) -> list[str]:
    errs = [f"{where}: unknown evidence id {i!r}." for i in fc.evidence_ids if i not in ev]
    known = [ev[i] for i in fc.evidence_ids if i in ev]
    if fc.status == "disclosed" and not any(e.disclosed for e in known):
        errs.append(f"{where} ({fc.finding!r}) is marked disclosed but cites no disclosed "
                    f"evidence; cite it, or use not_elicited, consistent_negative or wrong.")
    if fc.status == "not_elicited":
        if not known:
            errs.append(f"{where} ({fc.finding!r}) is marked not_elicited but cites no evidence.")
        elif any(e.disclosed for e in known):
            errs.append(f"{where} ({fc.finding!r}) is marked not_elicited but cites disclosed "
                        f"evidence; use disclosed.")
    return errs


def check_review(review: Review, assessment: Assessment, evidence: list[Evidence]) -> list[str]:
    """Problems in ``review``; empty if it is consistent with the evidence."""
    ev = {e.id: e for e in evidence}
    errs: list[str] = []
    if len(review.hypotheses) != len(assessment.differential):
        errs.append(f"the assessment has {len(assessment.differential)} diagnoses but the "
                    f"review has {len(review.hypotheses)}; review each one, in order.")
    for n, (hr, h) in enumerate(zip(review.hypotheses, assessment.differential), 1):
        for side in ("findings_for", "findings_against"):
            checks, given = getattr(hr, side), getattr(h, side)
            if len(checks) != len(given):
                errs.append(f"diagnosis {n}: the student gave {len(given)} {side} but the "
                            f"review checks {len(checks)}; check each one, in order.")
            for k, fc in enumerate(checks, 1):
                errs += _check_finding(f"diagnosis {n}, {side} {k}", fc, ev)
        for m in hr.missed_evidence:
            if m.evidence_id not in ev:
                errs.append(f"diagnosis {n}: missed_evidence cites unknown id {m.evidence_id!r}.")
            elif not ev[m.evidence_id].disclosed:
                errs.append(f"diagnosis {n}: missed_evidence {m.evidence_id!r} was never "
                            f"disclosed; it belongs in worth_asking, if anywhere.")
    for w in review.worth_asking:
        if w.evidence_id not in ev:
            errs.append(f"worth_asking cites unknown id {w.evidence_id!r}.")
        elif ev[w.evidence_id].disclosed:
            errs.append(f"worth_asking {w.evidence_id!r} was already disclosed.")
    return errs


def clean_review(review: Review, evidence: list[Evidence]) -> Review:
    """Drop what cannot be shown: unknown ids, and missed or worth-asking items on the
    wrong side of the disclosure line. Finding statuses that follow from the cited ids
    are corrected; the rest is kept as the model wrote it."""
    ev = {e.id: e for e in evidence}

    def fix(fc: FindingCheck) -> FindingCheck:
        ids = [i for i in fc.evidence_ids if i in ev]
        status = fc.status
        if status in ("disclosed", "not_elicited") and ids:
            status = "disclosed" if any(ev[i].disclosed for i in ids) else "not_elicited"
        return fc.model_copy(update={"evidence_ids": ids, "status": status})

    hypotheses = []
    for hr in review.hypotheses:
        hypotheses.append(hr.model_copy(update={
            "findings_for": [fix(fc) for fc in hr.findings_for],
            "findings_against": [fix(fc) for fc in hr.findings_against],
            "missed_evidence": [m for m in hr.missed_evidence
                                if m.evidence_id in ev and ev[m.evidence_id].disclosed],
        }))
    worth = [w for w in review.worth_asking
             if w.evidence_id in ev and not ev[w.evidence_id].disclosed]
    return review.model_copy(update={"hypotheses": hypotheses, "worth_asking": worth})
