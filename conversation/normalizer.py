"""Lightweight text normalization for typos, slang, STT noise, and code-switching."""

from __future__ import annotations

import re
from typing import Dict

_ELONGATED_RE = re.compile(r"([a-zA-Z])\1{2,}")
_REPEATED_WORD_RE = re.compile(r"\b([a-zA-Z\u0900-\u097F\u0C80-\u0CFF']{2,})(?:\s+\1\b)+", re.I)
_MULTISPACE_RE = re.compile(r"\s+")

# Compact, high-signal normalization map for common emergency typos, abbreviations,
# STT artifacts, and Romanized Hindi/Kannada tokens.
_TOKEN_MAP: Dict[str, str] = {
    "pls": "please",
    "plz": "please",
    "plss": "please",
    "thx": "thanks",
    "ty": "thank you",
    "asap": "quickly",
    "rn": "right now",
    "idk": "i do not know",
    "dunno": "i do not know",
    "cant": "cannot",
    "dont": "do not",
    "wont": "will not",
    "im": "i am",
    "hes": "he is",
    "shes": "she is",
    "amb": "ambulance",
    "ambulnce": "ambulance",
    "ambulence": "ambulance",
    "ambulans": "ambulance",
    "hosp": "hospital",
    "accidnt": "accident",
    "accdnt": "accident",
    "axident": "accident",
    "bleedng": "bleeding",
    "bleding": "bleeding",
    "blod": "blood",
    "chokng": "choking",
    "brethng": "breathing",
    "breathin": "breathing",
    "brething": "breathing",
    "unconcious": "unconscious",
    "unconscous": "unconscious",
    "faintd": "fainted",
    "fnted": "fainted",
    "intrdr": "intruder",
    "burglr": "intruder",
    "robery": "robbery",
    "smke": "smoke",
    "burng": "burning",
    "fr": "fire",
    "fyr": "fire",
    "hlp": "help",
    "halp": "help",
    "madad": "help",
    "bachao": "help",
    "sahaya": "help",
    "aag": "fire",
    "benki": "fire",
    "khoon": "bleeding",
    "rakta": "bleeding",
    "behosh": "unconscious",
    "prajne": "conscious",
    "saans": "breathing",
    "usiru": "breathing",
    "chor": "intruder",
    "kalla": "intruder",
    "polic": "police",
    "polce": "police",
}


def normalize_caller_input(text: str) -> str:
    """Return a normalized interpretation of caller text while leaving the original intact."""
    raw = (text or "").strip()
    if not raw:
        return ""
    # Collapse 3+ repeated letters (e.g., "heeeelp" -> "heelp", "plsss" -> "plss")
    cleaned = _ELONGATED_RE.sub(r"\1\1", raw)
    # Collapse consecutive repeated words from STT stutters ("help help help" -> "help")
    cleaned = _REPEATED_WORD_RE.sub(r"\1", cleaned)

    tokens = cleaned.split()
    out_tokens = []
    for tok in tokens:
        m = re.match(r"^([^a-zA-Z\u0900-\u097F\u0C80-\u0CFF']*)([a-zA-Z\u0900-\u097F\u0C80-\u0CFF']+)([^a-zA-Z\u0900-\u097F\u0C80-\u0CFF']*)$", tok)
        if not m:
            out_tokens.append(tok)
            continue
        lead, core, trail = m.groups()
        low = core.lower()
        mapped = _TOKEN_MAP.get(low)
        if mapped is None and len(low) > 3 and low.endswith("ee") and low[:-1] in _TOKEN_MAP:
            mapped = _TOKEN_MAP[low[:-1]]
        elif mapped is None and low == "heelp":
            mapped = "help"
        out_tokens.append(f"{lead}{mapped if mapped is not None else core}{trail}")

    return _MULTISPACE_RE.sub(" ", " ".join(out_tokens)).strip()
