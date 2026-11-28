"""Fill the briefing sections from the case and from what the patient remembers.

Everything here is deterministic: lookup tables and templates, no LLM. Medical terms
are only ever shown through the glossary's plain wording; an item without a glossary
entry, or one that would name the diagnosis, is dropped.

Items the patient keeps to themselves go to ``Context.hidden`` (disclosure tier D)
instead of their section, tagged with the topic that unlocks them.
"""

from dataclasses import dataclass, field

from shared import (
    Case,
    Character,
    DominanceTrait,
    MoodTrait,
    Sex,
    ShameTrait,
    Symptom,
    Talkativeness,
    TensionTrait,
    TrustTrait,
)

from patient_simulation.briefing import wording
from patient_simulation.briefing.glossary import Entry, Glossary, Kind
from patient_simulation.briefing.guard import Guard
from patient_simulation.briefing.model import (
    Disclosure,
    MedicationEntry,
    PastMedicalHistory,
    Presentation,
    PresentIllness,
    Prompts,
)
from patient_simulation.briefing.recall import Memory

EMPLOYED = {"Full-time employment", "Part-time employment"}


@dataclass
class Context:
    case: Case
    glossary: Glossary
    memory: Memory
    guard: Guard
    hidden: list[str] = field(default_factory=list)
    """Disclosure tier D: only revealed when asked directly."""
    missing: set[tuple[Kind, str]] = field(default_factory=set)
    """Terms that had no glossary entry (their items were dropped)."""

    @property
    def guarded(self) -> bool:
        return self.case.character.trust in (TrustTrait.WARY, TrustTrait.DISTRUSTFUL)

    def entry(self, kind: Kind, term: str) -> Entry | None:
        entry = self.glossary.get(kind, term)
        if entry is None:
            self.missing.add((kind, term))
        return entry

    def plain(self, kind: Kind, term: str) -> str | None:
        """The term as this patient would understand it; None if unknown or leaking."""
        entry = self.entry(kind, term)
        if entry is None:
            return None
        text = entry.plain.for_knowledge(self.case.character.health_knowledge)
        return text if self.guard.ok(text) else None

    def hide(self, topic: str, text: str | None) -> None:
        if self.guard.ok(text):
            self.hidden.append(f"[if asked about {topic}] {text}")

    def symptom(self, s: Symptom) -> str | None:
        return self.plain(Kind.SYMPTOM, s.name)


def _phrase(text: str) -> str:
    """LLM phrase -> list item: no trailing period, lower-case start."""
    text = text.strip().rstrip(".")
    return text[:1].lower() + text[1:]


def _keep(items: list[str | None]) -> list[str]:
    return list(dict.fromkeys(i for i in items if i))


# --- Header and presentation ---------------------------------------------------------

_PERSON = {Sex.FEMALE: "woman", Sex.MALE: "man", Sex.OTHER: "person"}


def short_title(ctx: Context) -> str | None:
    p = ctx.case.profile
    first = next((s for s in ctx.memory.symptoms if s.name in ctx.case.main_symptoms), None)
    entry = ctx.entry(Kind.SYMPTOM, first.name) if first else None
    if entry is None or not ctx.guard.ok(entry.plain.medium):
        return None
    return f"{p.age}-year-old {_PERSON[p.sex]} with {entry.plain.medium}"


_TENSION_AFFECT = {
    TensionTrait.CALM: "calm and matter-of-fact",
    TensionTrait.CONCERNED: "a little worried",
    TensionTrait.ANXIOUS: "anxious by nature; tends to come back to whether it is serious",
    TensionTrait.HYPOCHONDRIAC: "a worrier, quick to fear it is something bad",
}
_MOOD_AFFECT = {
    MoodTrait.CHEERFUL: "usually cheerful",
    MoodTrait.EVEN: "even-tempered",
    MoodTrait.LOW: "often a bit down",
}
_TRUST_AFFECT = {
    TrustTrait.TRUSTING: "trusts doctors",
    TrustTrait.WARY: "a bit wary of doctors at first",
    TrustTrait.DISTRUSTFUL: "distrustful of doctors; quick to take offence, slow to forgive",
}
_SHAME_AFFECT = {
    ShameTrait.UNBOTHERED: "talks about personal things without fuss",
    ShameTrait.PRIVATE: "a private person who doesn't like talking about personal things",
    ShameTrait.EASILY_EMBARRASSED: "easily embarrassed by personal or intimate questions",
}
_DOMINANCE_AFFECT = {
    DominanceTrait.DEFERENT: "tends to go along with whatever the doctor says",
    DominanceTrait.COOPERATIVE: "cooperative, but speaks up when something matters",
    DominanceTrait.ASSERTIVE: "assertive; says what they want and pushes back",
}
_SPEECH = {
    Talkativeness.TERSE: "short answers, rarely more than a sentence; volunteers little",
    Talkativeness.NORMAL: "answers in a few sentences",
    Talkativeness.CHATTY: "long answers, drifts into stories about daily life",
}
_KNOWLEDGE_SPEECH = {
    "low": "no medical words; describes everything in everyday terms",
    "medium": "everyday words, knows a few common medical terms",
    "reads up online": "uses medical words picked up online, sometimes not quite right",
}


def baseline_affect(c: Character) -> str:
    """Who the person is emotionally, before the visit starts. How they feel during the
    visit is tracked by ``patient_simulation.actor.emotion``."""
    return "; ".join([_TENSION_AFFECT[c.tension], _MOOD_AFFECT[c.mood], _TRUST_AFFECT[c.trust],
                      _SHAME_AFFECT[c.shame], _DOMINANCE_AFFECT[c.dominance]])


def presentation(ctx: Context) -> Presentation:
    c = ctx.case.character
    speech = [_SPEECH[c.talkativeness], _KNOWLEDGE_SPEECH[c.health_knowledge]]
    worst = max((s.severity or 0 for s in ctx.memory.symptoms), default=0)
    if worst >= 60:
        speech.append("clearly bothered by the symptoms, a bit slow")
    return Presentation(affect=baseline_affect(c), speech="; ".join(speech))


# --- Disclosure -----------------------------------------------------------------------

_SPONTANEOUS_FROM = {Talkativeness.TERSE: None, Talkativeness.NORMAL: 30,
                     Talkativeness.CHATTY: 15}
_WORRIED = (TensionTrait.ANXIOUS, TensionTrait.HYPOCHONDRIAC)


def disclosure(ctx: Context) -> Disclosure:
    """Call last: collects ``ctx.hidden`` from the other builders."""
    c = ctx.case.character
    main = [s for s in ctx.memory.symptoms if s.name in ctx.case.main_symptoms]
    rest = [s for s in ctx.memory.symptoms if s.name not in ctx.case.main_symptoms]
    threshold = _SPONTANEOUS_FROM[c.talkativeness]
    spontaneous = [s for s in rest if threshold is not None
                   and s.severity is not None and s.severity >= threshold]
    elicited = [s for s in rest if s not in spontaneous]

    b = [ctx.symptom(s) for s in spontaneous]
    c_items = [ctx.symptom(s) for s in elicited]
    if c.tension in _WORRIED:
        worry = "being worried it might be something serious"
        (c_items if c.talkativeness == Talkativeness.TERSE else b).append(worry)
    if c.talkativeness == Talkativeness.CHATTY:
        b.append("bits of their daily life (work, hobbies) while talking")
    c_items.append("the details in history_of_present_illness, past_medical_history "
                   "and social_history, each when the student asks about that topic")
    return Disclosure(
        A_opening_statement=_keep([ctx.symptom(s) for s in main]),
        B_offered_spontaneously=_keep(b),
        C_elicited_when_topic_raised=_keep(c_items),
        D_hidden_until_asked_directly=_keep(ctx.hidden),
    )


# --- History of present illness -------------------------------------------------------

_SIGNIFICANCE = {
    TensionTrait.CALM: "wants it sorted out so it stops getting in the way",
    TensionTrait.CONCERNED: "worried it will not go away on its own",
    TensionTrait.ANXIOUS: "afraid it might be something serious",
    TensionTrait.HYPOCHONDRIAC: "fears it is something really bad",
}


def present_illness(ctx: Context) -> PresentIllness:
    case, pi = ctx.case, ctx.case.present_illness
    main = [s for s in ctx.memory.symptoms if s.name in case.main_symptoms]
    intensity = [
        f"{text}: {wording.intensity(s.severity)}"
        for s in main if s.severity is not None and (text := ctx.symptom(s))
    ]
    tried = []
    for t in pi.self_treatment:
        text = t.what + (f" ({_phrase(t.how_often)})" if t.how_often else "")
        tried.append(text + (f": {_phrase(t.effect)}" if t.effect else ""))
    significance = _SIGNIFICANCE[case.character.tension]
    occupation = case.profile.occupation
    if EMPLOYED & set(case.findings.social) and occupation and occupation != "unknown":
        significance += f"; does not want to miss work ({occupation})"
    safe = lambda text: text if ctx.guard.ok(text) else None  # noqa: E731
    return PresentIllness(
        quality_character=safe(pi.quality),
        onset=wording.onset(pi.onset_days_before_visit)
        if pi.onset_days_before_visit is not None else None,
        location=safe(pi.location),
        radiation=safe(pi.radiation),
        intensity=intensity,
        treatment_tried_and_results=[t for t in tried if ctx.guard.ok(t)],
        aggravating_factors=safe(pi.aggravating),
        alleviating_factors=safe(pi.alleviating),
        precipitating_factors=safe(pi.precipitating),
        significance_to_patient=significance,
    )


def review_of_systems(ctx: Context) -> list[str]:
    """Symptoms of the patient's *other* current illnesses, if they notice any."""
    return _keep([ctx.symptom(s) for _, s in ctx.memory.other_symptoms])


# --- Past medical history -------------------------------------------------------------


def past_medical_history(ctx: Context) -> PastMedicalHistory:
    case, memory, today = ctx.case, ctx.memory, ctx.case.visit_date
    female = case.profile.sex == Sex.FEMALE
    pmh = PastMedicalHistory()
    earlier = "earlier illnesses or whether this happened before"

    for cond in memory.conditions:
        when = wording.for_how_long(cond.onset, today) if cond.active else wording.ago(
            cond.end or cond.onset, today)
        if ctx.guard.related(cond.name):
            # Same or related illness as today: a strong hint, so hidden, and never
            # named. Medications given for it are mentioned with it.
            text = ("has had a similar problem " + when if cond.active
                    else "something similar happened before, " + when)
            meds = [m for m in memory.medications if m.medication.reason
                    and ctx.guard.related(m.medication.reason)]
            names = _keep([ctx.plain(Kind.MEDICATION, m.medication.name) for m in meds])
            if names:
                text += "; was given " + ", ".join(names) + " back then"
            ctx.hide(earlier, text)
            continue
        entry = ctx.entry(Kind.CONDITION, cond.name)
        plain = ctx.plain(Kind.CONDITION, cond.name)
        if entry is None or plain is None:
            continue
        text = f"{plain} ({when})" if cond.active else f"{plain}, {when}"
        if entry.gynecologic:
            if not female:
                continue
            if entry.sensitive:
                ctx.hide("pregnancies", text)
            else:
                pmh.gynecologic_history.append(text)
        elif entry.sensitive:
            ctx.hide("earlier illnesses", text)
        else:
            pmh.illnesses_injuries.append(text)

    for stay in memory.hospitalizations:
        where = "stayed in hospital" if stay.kind == "inpatient" else "went to the emergency room"
        if stay.reason and ctx.guard.related(stay.reason):
            ctx.hide(earlier, f"{where} for something similar, {wording.ago(stay.start, today)}")
            continue
        reason = ctx.plain(Kind.CONDITION, stay.reason) if stay.reason else None
        text = f"{where}{f' for {reason}' if reason else ''}, {wording.ago(stay.start, today)}"
        entry = ctx.glossary.get(Kind.CONDITION, stay.reason) if stay.reason else None
        if entry and entry.sensitive:
            ctx.hide("hospital stays", text)
        else:
            pmh.hospitalizations.append(text)

    for proc in memory.procedures:
        entry = ctx.entry(Kind.PROCEDURE, proc.name)
        plain = ctx.plain(Kind.PROCEDURE, proc.name)
        if entry is None or plain is None or (entry.gynecologic and not female):
            continue
        text = f"{plain}, {wording.ago(proc.last_date, today)}"
        if proc.count > 1:
            text += f" (done {proc.count} times)"
        if entry.sensitive:
            ctx.hide("operations and procedures", text)
        elif entry.gynecologic:
            pmh.gynecologic_history.append(text)
        elif entry.procedure_type == "surgery" or (
                entry.procedure_type == "dental" and entry.severity != "minor"):
            pmh.surgical_history.append(text)  # a tooth extraction, not a cleaning
        else:
            pmh.screening_preventive_and_vaccinations.append(text)

    for vaccine in memory.vaccines:
        plain = ctx.plain(Kind.VACCINE, vaccine.name)
        if plain is None:
            continue
        times = "most years" if vaccine.count >= 3 else (
            f"{vaccine.count} times" if vaccine.count == 2 else "once")
        pmh.screening_preventive_and_vaccinations.append(
            f"{plain}: {times}, last {wording.ago(vaccine.last_date, today)}")

    for remembered in memory.medications:
        med = remembered.medication
        if med.reason and ctx.guard.related(med.reason):
            continue  # mentioned with the earlier episode
        entry = ctx.entry(Kind.MEDICATION, med.name)
        name = ctx.plain(Kind.MEDICATION, med.name)
        if entry is None or name is None:
            continue
        strength, form, route = wording.parse_rxnorm(med.name)
        reason_entry = ctx.glossary.get(Kind.CONDITION, med.reason) if med.reason else None
        since = med.first_date or med.last_date
        entry_out = MedicationEntry(
            name=name,
            strength=strength if remembered.knows_strength else None,
            form=form,
            route=route,
            frequency=wording.frequency(med.frequency, med.as_needed),
            duration=wording.for_how_long(since, today) if remembered.current
            else f"stopped, last taken {wording.ago(med.last_date, today)}",
            reason=ctx.plain(Kind.CONDITION, med.reason) if med.reason else None,
        )
        if entry.gynecologic:
            if female:
                pmh.gynecologic_history.append(f"{name} ({entry_out.duration})")
        elif entry.sensitive or (reason_entry and reason_entry.sensitive):
            ctx.hide("medications", f"takes {name} ({entry_out.duration})")
        else:
            pmh.medications.append(entry_out)

    # Self-treatment for today's complaint is in history_of_present_illness only.
    pmh.allergies = _keep([ctx.plain(Kind.ALLERGY, a) for a in memory.allergies])
    return pmh


# --- Prompts ---------------------------------------------------------------------------

_MUST_ASK = {
    TensionTrait.CONCERNED: "ask whether it will go away on its own",
    TensionTrait.ANXIOUS: "ask at least once: is this something serious?",
    TensionTrait.HYPOCHONDRIAC: "ask whether it could be something really bad",
}
_WILL_ASK = {
    "trusting": "what they can do themselves to get better",
    "skeptical": "why a test or treatment is really necessary",
    "demanding": "for something that makes it go away quickly",
}
_EXPECTS = {
    "trusting": "a clear explanation of what is going on and what to do next",
    "skeptical": "a reason for every suggestion, otherwise doubts it",
    "demanding": "a concrete plan or treatment today, not just 'wait and see'",
}


def _stance(c: Character) -> str:
    """What the patient wants from the visit: assertive people want results, distrustful
    ones want reasons."""
    if c.dominance == DominanceTrait.ASSERTIVE:
        return "demanding"
    if c.trust == TrustTrait.DISTRUSTFUL:
        return "skeptical"
    return "trusting"


def prompts(ctx: Context) -> Prompts:
    c, case = ctx.case.character, ctx.case
    will_ask = [_WILL_ASK[_stance(c)]]
    if EMPLOYED & set(case.findings.social):
        will_ask.append("whether they should stay home from work, and for a sick note")
    expects = [_EXPECTS[_stance(c)]]
    if c.tension in _WORRIED:
        expects.append("to be reassured")
    return Prompts(
        must_ask_or_say=[_MUST_ASK[c.tension]] if c.tension in _MUST_ASK else [],
        will_ask_if_given_opportunity=will_ask,
        expects_by_end_of_visit=expects,
    )
