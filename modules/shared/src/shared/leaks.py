"""Spoiler guard: find text that gives away the diagnosis.

The patient (and anything written for the actor LLM) must never name what the patient
suffers from. ``forbidden_terms`` lists the phrases and words that would, and
``find_leaks`` checks a text against them.

Words of the diagnosis that also appear in the allowed vocabulary (usually today's
symptom names) are not forbidden on their own: "sinus" is fine in "sinus pain", but
"sinusitis" and the full name "viral sinusitis" are not.
"""

import re
from collections.abc import Iterable

# Words in diagnosis names that say nothing about the diagnosis by themselves.
GENERIC_WORDS = {
    "acute", "chronic", "viral", "bacterial", "disorder", "disease", "finding",
    "syndrome", "history", "primary", "secondary", "recurrent", "simple", "severe",
    "mild", "moderate", "episode", "single", "with", "without", "body", "mass",
    "index", "caused", "due", "unspecified", "other", "type", "left", "right",
    "upper", "lower", "infection", "pain", "injury", "first", "degree", "second",
}
_WORD = re.compile(r"[a-z]+")


def _words(text: str) -> set[str]:
    return set(_WORD.findall(text.lower()))


def forbidden_terms(
    diagnosis: str,
    code: str = "",
    extra: Iterable[str] = (),
    allowed: Iterable[str] = (),
) -> list[str]:
    """Phrases that must not appear: the diagnosis, its code, ``extra`` phrases (e.g.
    its plain wording from the glossary) and its distinctive words (5+ letters, not
    generic, not in ``allowed``)."""
    allowed_words = set().union(*(_words(a) for a in allowed))
    terms = {diagnosis.lower(), *(e.lower() for e in extra if e)}
    if code:
        terms.add(code.lower())
    terms |= {
        w for w in _words(diagnosis)
        if len(w) >= 5 and w not in GENERIC_WORDS and w not in allowed_words
    }
    return sorted(t for t in terms if t.strip())


def find_leaks(text: str, terms: Iterable[str]) -> list[str]:
    """The forbidden terms that occur in ``text`` (whole words, case-insensitive)."""
    lower = text.lower()
    return [
        t for t in terms
        if re.search(rf"(?<![a-z0-9]){re.escape(t)}(?![a-z0-9])", lower)
    ]
