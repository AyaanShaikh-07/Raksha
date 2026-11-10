"""Whitelist of text Raksha may send to speech synthesis (Gnani Timbre).

Every spoken reply (`next_utterance`) is built by the engine as approved lines joined by single
spaces. Each line comes from scripts.LINES, scripts.DISCREET_LINES or one scripts.FIRST_AID step.
This module builds, at import time, the set of every approved line in every language, with each
template expanded over the EXPLICITLY approved values of its placeholders. It keeps no copy of
the script text: everything is read from scripts.py and location.py.

is_approved_utterance(text) accepts text only if the WHOLE text can be split into approved lines.
- Fixed lines must match exactly (same words, same punctuation).
- Templates match only with an approved value in every placeholder.
- Whitespace runs (spaces, tabs, newlines) are treated as one space: they do not change what
  is spoken. Everything else (extra punctuation, inserted words, changed values) is rejected.
- Segmentation uses dynamic programming over word positions, so a line that is a prefix of
  another line cannot cause a wrong accept or a wrong reject.

A template placeholder without an approved value table makes the import fail on purpose, so a
new placeholder can never be spoken until its values are approved here.

Limitation: the check approves each line, not the order of lines. Any sequence of approved
lines is accepted, as the engine composes replies from many orders.
"""
from __future__ import annotations

import inspect
import itertools
import string
from typing import Dict, FrozenSet, Iterable, Iterator, List, Tuple

from . import location as geo
from . import scripts


def normalize(text: str) -> str:
    """Collapses every whitespace run to one space and trims the ends."""
    return " ".join((text or "").split())


# ------------------------------------------------------------------ approved placeholder values
def _safe_place_max_km() -> float:
    return float(inspect.signature(geo.nearest_safe_place).parameters["max_km"].default)


def _distance_values(lang: str) -> FrozenSet[str]:
    """Every string scripts.distance_words can produce for a safe place (0 .. max_km), per metre."""
    max_m = int(round(_safe_place_max_km() * 1000))
    return frozenset(scripts.distance_words(m / 1000.0, lang) for m in range(0, max_m + 1))


def _safe_place_names() -> FrozenSet[str]:
    """Names location.nearest_safe_place can return: police/hospital stations (fixed demo ones and
    the generated 'Sim …' ones used far from Mysuru) and 24-hour public landmarks."""
    far_away = geo.stations_for(0.0, 0.0)  # forces the generated simulated stations
    stations = [s for s in list(geo.STATIONS) + far_away if s["type"] in ("police", "hospital")]
    names = {s["name"] for s in stations}
    names |= {l["name"] for l in geo.LANDMARKS if l["public_24h"]}
    return frozenset(names)


def _spoken_place_names() -> FrozenSet[str]:
    """Names the engine reads back for confirmation: only places matched from the fixed
    landmark / area lists. Typed locations and responder edits are stored as confirmed and are
    never read back."""
    return frozenset({l["name"] for l in geo.LANDMARKS} | {a["name"] for a in geo.AREAS})


def _template_values() -> Dict[str, Dict[str, Dict[str, FrozenSet[str]]]]:
    """{line key: {placeholder: {lang: approved values}}}"""
    spoken = _spoken_place_names()
    safe = _safe_place_names()
    per_lang = lambda values: {lang: values for lang in scripts.SUPPORTED}  # noqa: E731
    return {
        "confirm_location": {"place": per_lang(spoken)},
        "confirm_incident_location": {"place": per_lang(spoken)},
        "safe_place_named": {
            "place": per_lang(safe),
            "dist": {lang: _distance_values(lang) for lang in scripts.SUPPORTED},
            "dir": {lang: frozenset(scripts.DIRECTIONS[lang]) for lang in scripts.SUPPORTED},
        },
    }


TEMPLATE_VALUES = _template_values()


# ------------------------------------------------------------------ approved lines
def _fields(text: str) -> List[str]:
    return [f for _, f, _, _ in string.Formatter().parse(text) if f]


def _expand(table_name: str, key: str, lang: str, text: str) -> Iterator[str]:
    fields = _fields(text)
    if not fields:
        yield text
        return
    allowed = TEMPLATE_VALUES.get(key)
    if allowed is None or any(f not in allowed for f in fields):
        raise RuntimeError(
            f"{table_name}[{key}][{lang}] has placeholders {fields} without approved values in approved_speech.py"
        )
    names = sorted(set(fields))
    for combo in itertools.product(*(sorted(allowed[f][lang]) for f in names)):
        yield text.format(**dict(zip(names, combo)))


def iter_approved_lines() -> Iterable[Tuple[str, str]]:
    """(where, text) for every approved spoken line, with templates expanded."""
    for table_name in ("LINES", "DISCREET_LINES"):
        for key, entry in getattr(scripts, table_name).items():
            for lang, text in entry.items():
                for expanded in _expand(table_name, key, lang, text):
                    yield f"{table_name}[{key}][{lang}]", expanded
    for proto, entry in scripts.FIRST_AID.items():
        for lang, steps in entry.items():
            for i, step in enumerate(steps):
                yield f"FIRST_AID[{proto}][{lang}][{i}]", step


APPROVED_LINES: FrozenSet[str] = frozenset(normalize(t) for _, t in iter_approved_lines() if normalize(t))
_MAX_WORDS = max(len(t.split(" ")) for t in APPROVED_LINES)


# ------------------------------------------------------------------ the check
def is_approved_utterance(text: str) -> bool:
    """True only if the whole text is a sequence of approved lines (whitespace-insensitive)."""
    norm = normalize(text)
    if not norm:
        return False
    words = norm.split(" ")
    n = len(words)
    reachable = [False] * (n + 1)
    reachable[0] = True
    for i in range(n):
        if not reachable[i]:
            continue
        for j in range(i + 1, min(n, i + _MAX_WORDS) + 1):
            if not reachable[j] and " ".join(words[i:j]) in APPROVED_LINES:
                reachable[j] = True
    return reachable[n]
