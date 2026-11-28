"""Briefing -> the tables the actor works from, and the actor's system prompt.

The briefing (``patient_case.json`` template, built by ``briefing/``) is turned into a
table of facts. Each fact has an id (``hpi.onset``, ``pmh.illnesses_injuries.2``,
``D3``...) and a disclosure tier, so the actor can report exactly what it revealed and
the code can check it (``turn.validate``).

Input is a ``Briefing``, its ``dump()``, or any dict in the template's shape. Every
field is optional. Also accepted, because briefings use them:

- lists of strings wherever the template has a string (one fact per item);
- a leading ``[if asked about X]`` on a disclosure item, read as its trigger;
- ``changes_as_case_progresses`` as a list of strings.

Optional extensions, not produced by the briefing: ``{value, tier, unlock_when,
broad_answer}`` for any field, ``{id, content, unlock_when, broad_answer}`` for
disclosure items and ``{id, trigger, change}`` for tracked stages.
"""

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

PROMPT_PATH = Path(__file__).with_name("prompt.md")

TIERS = {"A", "B", "C", "D"}
SECTIONS = [  # (template key, id prefix, heading)
    ("history_of_present_illness", "hpi", "History of present illness"),
    ("review_of_systems", "ros", "Review of systems"),
    ("past_medical_history", "pmh", "Past medical history"),
    ("family_history", "fh", "Family history"),
    ("social_history", "sh", "Social history"),
]
DISCLOSURE_KEYS = [
    ("A_opening_statement", "A"),
    ("B_offered_spontaneously", "B"),
    ("C_elicited_when_topic_raised", "C"),
    ("D_hidden_until_asked_directly", "D"),
]
PROMPT_KEYS = [  # (template key, kind, id prefix)
    ("must_ask_or_say", "must", "M"),
    ("will_ask_if_given_opportunity", "opportunity", "O"),
    ("expects_by_end_of_visit", "expects", "E"),
]
NONVERBAL_FIELDS = ("body_language", "facial_expression", "eye_contact")
"""Chat only: kept in the template, never shown to the actor."""
PERSONA_FIELDS = {"health_literacy"}
"""Shapes how the patient talks; shown as persona, not as a fact to disclose."""
KNOWN_TOP_LEVEL = {
    "patient_case_name", "short_title", "presentation", "disclosure",
    "history_of_present_illness", "review_of_systems", "past_medical_history",
    "family_history", "social_history", "physical_exam_findings", "prompts",
}
INLINE_TRIGGER = re.compile(r"^\s*\[([^\]]+)\]\s*(.+)$", re.S)
SECTION_NAMES = tuple(key for key, _, _ in SECTIONS)


@dataclass
class Fact:
    id: str
    tier: str
    label: str
    value: str
    section: str
    unlock_when: str | None = None
    broad_answer: str | None = None


@dataclass
class PatientPrompt:
    id: str
    kind: str
    content: str
    when: str | None = None


@dataclass
class Stage:
    id: str
    trigger: str
    change: str


@dataclass
class CompiledCase:
    persona: dict[str, str]
    presentation: dict[str, str]
    facts: list[Fact]
    prompts: list[PatientPrompt]
    stages: list[Stage] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    """General notes on how the patient changes over the visit (no tracked trigger)."""
    warnings: list[str] = field(default_factory=list)

    def fact(self, fact_id: str) -> Fact | None:
        return next((f for f in self.facts if f.id == fact_id), None)

    @property
    def stage_ids(self) -> set[str]:
        return {"S0"} | {s.id for s in self.stages}


class UnplayableCase(ValueError):
    """The briefing has no complaint the patient could present."""


# --- Normalising ------------------------------------------------------------------------


def _drop_none(x: Any) -> Any:
    """None (unset optional fields) is treated exactly like a missing field."""
    if isinstance(x, dict):
        return {k: _drop_none(v) for k, v in x.items() if v is not None}
    if isinstance(x, list):
        return [_drop_none(v) for v in x if v is not None]
    return x


def normalize(briefing: Any) -> dict[str, Any]:
    """A ``Briefing`` (or any pydantic model) or a dict -> a JSON-safe dict without None."""
    if hasattr(briefing, "dump"):  # patient_simulation.briefing.Briefing
        briefing = briefing.dump()
    elif hasattr(briefing, "model_dump"):
        briefing = briefing.model_dump(mode="json", by_alias=True, exclude_none=True)
    if not isinstance(briefing, dict):
        raise TypeError(f"expected a briefing dict or model, got {type(briefing).__name__}")
    return _drop_none(json.loads(json.dumps(briefing, default=str)))


def _blank(v: Any) -> bool:
    return v is None or (isinstance(v, str) and not v.strip()) or v == [] or v == {}


def _text(v: Any) -> str:
    """A string, or a list of strings joined with '; '."""
    if isinstance(v, list):
        return "; ".join(_text(x) for x in v if not _blank(x))
    return "" if v is None else str(v).strip()


def _label(key: str) -> str:
    return key.replace("_", " ").capitalize()


def _fact(fid, tier, label, value, section, unlock_when=None, broad_answer=None) -> Fact:
    if tier not in TIERS:
        raise ValueError(f"{fid}: tier must be one of A-D, got {tier!r}")
    return Fact(fid, tier, label, _text(value), section, unlock_when or None,
                broad_answer or None)


def _leaf(fid: str, label: str, v: Any, section: str, tier: str = "C") -> list[Fact]:
    """One field -> facts. A list gives one fact per item (``fid.1``, ``fid.2``...)."""
    if isinstance(v, list):
        items = [x for x in v
                 if not _blank(x) and not (isinstance(x, dict) and _blank(x.get("value")))]
        if len(items) == 1:
            return _leaf(fid, label, items[0], section, tier)
        return [f for i, x in enumerate(items, 1)
                for f in _leaf(f"{fid}.{i}", label, x, section, tier)]
    if isinstance(v, dict):
        if _blank(v.get("value")):
            return []
        return [_fact(fid, v.get("tier") or tier, label, v["value"], section,
                      v.get("unlock_when"), v.get("broad_answer"))]
    if _blank(v):
        return []
    return [_fact(fid, tier, label, v, section)]


def _items(raw: Any, prefix: str) -> list[dict[str, Any]]:
    """Disclosure items or prompts. A leading "[...]" on a string is its trigger."""
    if _blank(raw):
        return []
    out = []
    for i, it in enumerate(raw if isinstance(raw, list) else [raw], 1):
        if isinstance(it, str):
            m = INLINE_TRIGGER.match(it)
            it = {"content": m.group(2), "unlock_when": m.group(1).strip()} if m else {"content": it}
        if _blank(it.get("content")):
            continue
        out.append({**it, "content": _text(it["content"]), "id": it.get("id") or f"{prefix}{i}"})
    return out


def _is_instruction(text: str) -> bool:
    """E.g. "the details in history_of_present_illness ... when asked": meant for human
    actors, and already the default for every history field."""
    return any(name in text for name in SECTION_NAMES)


def _med_text(m: dict[str, Any]) -> str:
    s = " ".join(m[k] for k in ("name", "strength", "form", "route", "frequency") if m.get(k))
    if m.get("reason"):
        s += f", for {m['reason']}"
    if m.get("duration"):
        s += f" ({m['duration']})"
    return s


# --- Compiling --------------------------------------------------------------------------


def compile_briefing(briefing: Any) -> CompiledCase:
    b = normalize(briefing)
    facts: list[Fact] = []
    prompts: list[PatientPrompt] = []
    stages: list[Stage] = []
    notes: list[str] = []
    warnings: list[str] = []

    disclosure = b.get("disclosure") or {}
    for key, tier in DISCLOSURE_KEYS:
        for it in _items(disclosure.get(key), tier):
            if _is_instruction(it["content"]):
                continue
            facts.append(_fact(it["id"], tier, "Item", it["content"], "Disclosure items",
                               it.get("unlock_when"), it.get("broad_answer")))

    social = b.get("social_history") or {}
    for key, prefix, heading in SECTIONS:
        sec = b.get(key)
        if _blank(sec):
            continue
        if not isinstance(sec, dict):  # e.g. review_of_systems: a list of strings
            facts += _leaf(prefix, heading, sec, heading)
            continue
        for name, v in sec.items():
            if key == "social_history" and name in PERSONA_FIELDS:
                continue
            if key == "past_medical_history" and name == "medications":
                meds = [m if isinstance(m, dict) else {"name": m}
                        for m in (v if isinstance(v, list) else [v])]
                named = [m for m in meds if not _blank(m.get("name"))]
                for i, m in enumerate(named, 1):
                    facts.append(_fact(f"pmh.med.{i}", m.get("tier") or "C", "Medication",
                                       _med_text(m), heading, m.get("unlock_when"),
                                       m.get("broad_answer")))
                continue
            facts += _leaf(f"{prefix}.{name}", _label(name), v, heading)

    for key, kind, prefix in PROMPT_KEYS:
        for it in _items((b.get("prompts") or {}).get(key), prefix):
            prompts.append(PatientPrompt(it["id"], kind, it["content"],
                                         it.get("when") or it.get("unlock_when")))

    pres = b.get("presentation") or {}
    raw = pres.get("changes_as_case_progresses")
    for st in raw if isinstance(raw, list) else [raw]:
        if isinstance(st, dict):
            if not _blank(st.get("change")):
                stages.append(Stage(st.get("id") or f"S{len(stages) + 1}",
                                    _text(st.get("trigger")) or "as the visit goes on",
                                    _text(st["change"])))
        elif not _blank(st):
            notes.append(_text(st))

    has_opening = any(f.tier == "A" for f in facts)
    if not has_opening and not any(f.id.startswith("hpi.") for f in facts):
        raise UnplayableCase("no complaint to present: fill A_opening_statement or "
                             "history_of_present_illness")
    if not has_opening:
        warnings.append("no A_opening_statement: the patient describes the problem "
                        "from the HPI when asked")
    if _blank(b.get("patient_case_name")):
        warnings.append("no patient name: the patient will make one up")
    if _blank(b.get("short_title")):
        warnings.append("no short_title: the patient will make up an age")
    unknown = sorted(k for k in b if k not in KNOWN_TOP_LEVEL)
    if unknown:
        warnings.append(f"unknown top-level fields ignored: {unknown}")

    ids = [x.id for x in facts] + [p.id for p in prompts] + [s.id for s in stages]
    dupes = sorted({i for i in ids if ids.count(i) > 1})
    if dupes:
        raise ValueError(f"duplicate ids in briefing: {dupes}")

    # short_title is built from a guarded symptom wording (sections.short_title), so it
    # never names the diagnosis; it carries age and sex.
    persona = {"Name": _text(b.get("patient_case_name")), "Summary": _text(b.get("short_title")),
               "Health literacy": _text(social.get("health_literacy"))}
    presentation = {k: _text(v) for k, v in pres.items()
                    if k not in ("changes_as_case_progresses", *NONVERBAL_FIELDS)
                    and not _blank(_text(v))}
    return CompiledCase(
        persona={k: v for k, v in persona.items() if v},
        presentation=presentation,
        facts=facts,
        prompts=prompts,
        stages=stages,
        notes=notes,
        warnings=warnings,
    )


# --- Rendering the system prompt -----------------------------------------------------


def render_system_prompt(c: CompiledCase, template: str | None = None) -> str:
    """The actor's instructions plus the compiled case. Identical on every turn of a
    session, so it is the cached prefix of every request."""
    template = template if template is not None else PROMPT_PATH.read_text()
    patient = "\n".join(f"{k}: {v}" for k, v in c.persona.items())
    presentation = "\n".join(f"{_label(k)}: {v}" for k, v in c.presentation.items())

    progression = ["S0 (start of the visit): the presentation above."]
    progression += [f"- {n}" for n in c.notes]
    progression += [f"{s.id}: when {s.trigger[:1].lower() + s.trigger[1:].rstrip('.')} "
                    f"-> {s.change}" for s in c.stages]

    lines: list[str] = []
    current = None
    for f in c.facts:
        if f.section != current:
            current = f.section
            lines.append(f"\n## {current}")
        lines.append(f"- [{f.id}] ({f.tier}) {f.label}: {f.value}")
        if f.unlock_when:
            lines.append(f"    unlock when: {f.unlock_when}")
        if f.broad_answer:
            lines.append(f"    if asked broadly: \"{f.broad_answer}\"")

    prompts = [f"- [{p.id}] ({p.kind}) {p.content}" + (f" (when: {p.when})" if p.when else "")
               for p in c.prompts]

    return (template
            .replace("{{PATIENT}}", patient)
            .replace("{{PRESENTATION}}", presentation or "(nothing special)")
            .replace("{{PROGRESSION}}", "\n".join(progression))
            .replace("{{FACTS}}", "\n".join(lines).strip())
            .replace("{{PROMPTS}}", "\n".join(prompts) or "(none)"))
