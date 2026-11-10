"""Emergency-number guard, dispatch-wording guard, and the single real-emergency (112) notice.

Raksha is a simulation and must never imply that a real emergency service was contacted.
The old rule hid every emergency number. That rule was too strict for an emergency tool,
because callers must still be told to dial 112 in a real emergency.

The rule is now:
- EMERGENCY_CALL_NOTICE is the ONLY text allowed to mention an emergency number. It is
  static interface text, filled into the caller and responder pages by the server. It is
  never spoken, never sent to TTS, never produced by the LLM, and never a tel: link.
- Everywhere else (scripts, spoken replies, LLM output, generated reports), every
  occurrence of 112, 108, 100, 101 or 911, and every tel: link, is a violation.
- Anything that will be SPOKEN must also contain no wording that sounds like real help was
  sent or a real service was contacted (DISPATCH_PATTERNS), in English, Hindi or Kannada.
  Negated forms are blocked too, because a clipped or misheard TTS line can lose the negation.

tests/test_raksha.py (SimulationWordingTests) keeps its own independent copy of the dispatch
patterns and checks every script line and every page against it.
"""
from __future__ import annotations

import re
from typing import List

EMERGENCY_CALL_NOTICE = (
    "In a real emergency, call 112 now. "
    "Raksha is a simulated prototype and has not contacted any emergency service."
)

BLOCKED_EMERGENCY_NUMBERS = ("112", "108", "100", "101", "911")

# A blocked number standing on its own: not part of a longer number (1120, 2101) and not
# part of a decimal or grouped number (0.101, 1,100, 101.5). "Call 112." is still caught.
_NUMBER_RE = re.compile(r"(?<!\d)(?<!\d[.,])(?:112|108|100|101|911)(?!\d)(?![.,]\d)")
_TEL_RE = re.compile(r"tel:", re.IGNORECASE)

# Wording that could imply real emergency help was sent, in any language. Scripts mix English
# words into Hindi / Kannada lines, so every pattern is applied to every string.
DISPATCH_PATTERNS = {
    "en": (
        r"dispatch", r"assistance has been", r"help has been", r"help is (coming|on)",
        r"\bon (the|its|their) way\b", r"\b(is|are) coming\b", r"connecting you", r"been sent",
        r"\balerting\b", r"\ben route\b", r"\bnotified\b",
    ),
    "hi": (
        r"भेज", r"डिस्पैच", r"रास्ते में", r"आ रही है", r"आ रहा है", r"आ रहे हैं",
        r"जोड़ रह", r"जोड़ा जा रहा", r"कनेक्ट कर",
    ),
    "kn": (
        r"ಕಳುಹಿಸ", r"ರವಾನೆ", r"ಬರುತ್ತಿದೆ", r"ಬರುತ್ತಿದ್ದಾರೆ", r"ದಾರಿಯಲ್ಲಿ", r"ಸಂಪರ್ಕಿಸಲಾಗುತ್ತಿದೆ",
    ),
}
_DISPATCH_RES = tuple(re.compile(p, re.IGNORECASE) for pats in DISPATCH_PATTERNS.values() for p in pats)


def find_violations(text: str, allow_notice: bool = False) -> List[str]:
    """Emergency-number and tel: violations in `text` (empty list = clean).

    allow_notice=True exempts exact copies of EMERGENCY_CALL_NOTICE and nothing else:
    any other wording that mentions an emergency number is still a violation.
    """
    if not text:
        return []
    if allow_notice:
        text = text.replace(EMERGENCY_CALL_NOTICE, " ")
    found = [f"emergency number {m.group(0)!r}" for m in _NUMBER_RE.finditer(text)]
    found += ["tel: link" for _ in _TEL_RE.finditer(text)]
    return found


def is_clean(text: str, allow_notice: bool = False) -> bool:
    return not find_violations(text, allow_notice=allow_notice)


def find_dispatch_claims(text: str) -> List[str]:
    """Dispatch-sounding wording in `text` (empty list = clean)."""
    if not text:
        return []
    return [f"dispatch wording /{rx.pattern}/" for rx in _DISPATCH_RES if rx.search(text)]


def speech_violations(text: str) -> List[str]:
    """Everything that forbids `text` from being spoken. The 112 notice is never exempt."""
    return find_violations(text) + find_dispatch_claims(text)
