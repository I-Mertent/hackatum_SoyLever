"""Deterministic wording: time phrases, frequencies, severities, medication labels."""

import re
from datetime import date


def _about(n: int, unit: str) -> str:
    return f"about a {unit}" if n == 1 else f"about {n} {unit}s"


def ago(day: date, today: date) -> str:
    """'a few weeks ago', 'about 3 months ago', 'about 5 years ago'."""
    days = (today - day).days
    if days < 60:
        return "a few weeks ago"
    if days < 365:
        return _about(round(days / 30), "month") + " ago"
    return _about(round(days / 365.25), "year") + " ago"


def for_how_long(since: date, today: date) -> str:
    """'for a few weeks', 'for about 2 years'."""
    days = (today - since).days
    if days < 60:
        return "for a few weeks"
    if days < 365:
        return "for " + _about(round(days / 30), "month")
    return "for " + _about(round(days / 365.25), "year")


def onset(days: int) -> str:
    if days == 0:
        return "today"
    if days == 1:
        return "yesterday"
    if days < 7:
        return f"{days} days ago"
    if days <= 10:
        return "about a week ago"
    if days < 56:
        return f"about {round(days / 7)} weeks ago"
    return _about(round(days / 30), "month") + " ago"


def intensity(severity: int) -> str:
    """Synthea severity 0-100 -> a word plus a 0-10 number."""
    n = max(1, round(severity / 10))
    word = "mild" if n <= 3 else "moderate" if n <= 5 else "quite bad" if n <= 7 else "severe"
    return f"{word}, about {n}/10 if asked for a number"


_TIMES = {1: "once", 2: "twice"}
_FREQUENCY = re.compile(r"^(\d+)x per (?:(\d+(?:\.\d+)?) )?(\w+?)s?$")


def frequency(text: str | None, as_needed: bool) -> str | None:
    """'1x per day' -> 'once a day'; '2x per 3 days' -> 'twice every 3 days'."""
    if as_needed:
        return "only when needed"
    if not text or not (m := _FREQUENCY.match(text)):
        return None
    times = _TIMES.get(int(m[1]), f"{m[1]} times")
    if m[2]:
        return f"{times} every {m[2]} {m[3]}s"
    return f"{times} {'an' if m[3] == 'hour' else 'a'} {m[3]}"


_STRENGTH = re.compile(
    r"\d+(?:\.\d+)?\s*(?:MG|MCG|UNT|MEQ|ML|%)(?:/(?:ML|HR|ACTUAT|MG))?", re.IGNORECASE
)
# (substring of the RxNorm display, plain form); first match wins, so specific first.
_FORMS = [
    ("Dry Powder Inhaler", "inhaler"),
    ("Metered Dose Inhaler", "inhaler"),
    ("Inhalation", "inhaler"),
    ("Inhaler", "inhaler"),
    ("Chewable", "chewable tablet"),
    ("Extended Release Oral Tablet", "slow-release tablet"),
    ("Extended Release Oral Capsule", "slow-release capsule"),
    ("Tablet", "tablet"),
    ("Capsule", "capsule"),
    ("Oral Solution", "liquid"),
    ("Oral Suspension", "liquid"),
    ("Auto-Injector", "injection pen"),
    ("Prefilled Syringe", "injection"),
    ("Injectable", "injection"),
    ("Injection", "injection"),
    ("Topical Cream", "cream"),
    ("Topical Ointment", "ointment"),
    ("Transdermal", "patch"),
    ("Nasal Spray", "nasal spray"),
    ("Vaginal Ring", "vaginal ring"),
    ("Intrauterine", "coil (IUD)"),
    ("Implant", "implant"),
]
_ROUTES = [
    ("Oral", "by mouth"),
    ("Chewable", "by mouth"),
    ("Inhal", "breathed in"),
    ("Inject", "injection"),
    ("Syringe", "injection"),
    ("Topical", "on the skin"),
    ("Transdermal", "on the skin"),
    ("Nasal", "in the nose"),
    ("Vaginal", "vaginal"),
    ("Intrauterine", "in the womb"),
    ("Implant", "under the skin"),
]


def parse_rxnorm(display: str) -> tuple[str | None, str | None, str | None]:
    """'Simvastatin 10 MG Oral Tablet' -> ('10 mg', 'tablet', 'by mouth')."""
    strengths = [s.lower() for s in _STRENGTH.findall(display)]
    strength = " / ".join(strengths) or None
    form = next((f for key, f in _FORMS if key.lower() in display.lower()), None)
    route = next((r for key, r in _ROUTES if key.lower() in display.lower()), None)
    return strength, form, route
