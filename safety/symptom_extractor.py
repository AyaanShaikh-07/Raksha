"""Multi-lingual deterministic symptom extraction and state management for Raksha.

Supports English, Hindi, and Kannada natural language symptom statements (both affirmative and negative).
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

_BREATHLESSNESS_AFFIRMATIVE = re.compile(
    r"\b(breathless|breathlessness|short of breath|shortness of breath|"
    r"difficulty (?:in )?breathing|trouble breathing|struggling to breathe|"
    r"cannot breathe|can't breathe|not breathing|hard to breathe|"
    r"gasping|suffocating)\b"
    r"|साँस नहीं|सांस नहीं|सांस फूल|सांस लेने में|दम घुट"
    r"|ಉಸಿರಾಡಲು ಆಗುತ್ತಿಲ್ಲ|ಉಸಿರಾಟದ ತೊಂದರೆ|ಉಸಿರುಗಟ್ಟುವಿಕೆ|ಉಸಿರು ಕಷ್ಟ",
    re.I,
)

_BREATHLESSNESS_NEGATIVE = re.compile(
    r"\b(?:no|not|neither|don'?t have|do not have)\b.*\b(?:breathless|breathlessness|breathing difficulty|short of breath|trouble breathing|difficulty breathing)\b"
    r"|\b(?:breathless|breathlessness|breathing)\b.*\b(?:is fine|is okay|no problem|normal|fine|okay)\b"
    r"|सांस ठीक|सांस की कोई दिक्कत नहीं|सांस नहीं फूल|सांस सामान्य"
    r"|ಉಸಿರಾಟದ ತೊಂದರೆ ಇಲ್ಲ|ಉಸಿರಾಟ ಸರಿಯಾಗಿದೆ|ಉಸಿರಾಟ ಸಾಮಾನ್ಯ",
    re.I,
)

_SWEATING_AFFIRMATIVE = re.compile(
    r"\b(sweat|sweating|sweaty|cold sweat|profuse sweating|perspiring|perspiration)\b"
    r"|पसीना|पसीने|बदन में पसीना"
    r"|ಬೆವರು|ಬೆವರುತ್ತ|ಮೈ ಬೆವರು",
    re.I,
)

_SWEATING_NEGATIVE = re.compile(
    r"\b(?:no|not|don'?t have|do not have)\b.*\b(?:sweat|sweating|perspiring|cold sweat)\b"
    r"|\b(?:sweat|sweating)\b.*\b(?:no|none|is not there)\b"
    r"|पसीना नहीं|पसीना नहीं आ रहा|पसीना नहीं है"
    r"|ಬೆವರುತ್ತಿಲ್ಲ|ಬೆವರು ಬರುತ್ತಿಲ್ಲ|ಬೆವರು ಇಲ್ಲ",
    re.I,
)

_RADIATING_PAIN_AFFIRMATIVE = re.compile(
    r"\b(?:pain|hurts?|spreading|radiating).*\b(?:arm|jaw|shoulder|neck|back)\b"
    r"|\b(?:left arm|jaw hurts?|pain in (?:my )?(?:left )?arm|pain in (?:my )?jaw|pain spreading to (?:my )?(?:arm|jaw))\b"
    r"|हाथ में दर्द|बांह में दर्द|जबड़े में दर्द|कंधे में दर्द|दर्द फैल"
    r"|ಕೈ ನೋವು|ಎಡಗೈ ನೋವು|ದವಡೆ ನೋವು|ಭುಜದ ನೋವು|ನೋವು ಹರಡುತ್ತ",
    re.I,
)

_RADIATING_PAIN_NEGATIVE = re.compile(
    r"\b(?:no|not)\b.*\b(?:pain in (?:arm|jaw)|spreading|radiating)\b"
    r"|\b(?:arm|jaw)\b.*\b(?:fine|okay|no pain|doesn't hurt|does not hurt)\b"
    r"|हाथ में दर्द नहीं|जबड़े में दर्द नहीं|दर्द नहीं फैल"
    r"|ಕೈಯಲ್ಲಿ ನೋವಿಲ್ಲ|ದವಡೆ ನೋವಿಲ್ಲ|ನೋವು ಹರಡುತ್ತಿಲ್ಲ",
    re.I,
)

_CHEST_PAIN_AFFIRMATIVE = re.compile(
    r"\b(chest pain|chest tightness|chest pressure|crushing chest|heavy chest|pain in (?:my )?chest|chest hurts?|heart attack|cardiac arrest|myocardial)\b"
    r"|सीने\s+में.*दर्द|छाती\s+में.*दर्द|दिल\s+का\s+दौरा"
    r"|ಎದೆ.*ನೋವ|ಎದೆಯಲ್ಲಿ.*ನೋವ|ಹೃದಯಾಘಾತ",
    re.I,
)

_CHEST_PAIN_NEGATIVE = re.compile(
    r"\b(?:no|not)\b.*\b(?:chest pain|chest tightness)\b"
    r"|सीने में दर्द नहीं|ಎದೆ ನೋವು ಇಲ್ಲ",
    re.I,
)

_DIZZINESS_AFFIRMATIVE = re.compile(
    r"\b(dizzy|dizziness|faint|fainted|fainting|lightheaded|lightheadedness|weak|weakness|passing out)\b"
    r"|चक्कर|कमज़ोरी|बेहोशी"
    r"|ತಲೆತಿರುಗುವಿಕೆ|ದೌರ್ಬಲ್ಯ",
    re.I,
)

_DIZZINESS_NEGATIVE = re.compile(
    r"\b(?:no|not)\b.*\b(?:dizzy|dizziness|faint|weak)\b"
    r"|चक्कर नहीं|ತಲೆತಿರುಗುತ್ತಿಲ್ಲ",
    re.I,
)

SYMPTOM_RULES = (
    ("breathlessness", "breathlessness", _BREATHLESSNESS_AFFIRMATIVE, _BREATHLESSNESS_NEGATIVE),
    ("sweating", "sweating", _SWEATING_AFFIRMATIVE, _SWEATING_NEGATIVE),
    ("radiating_pain", "pain radiating to arm or jaw", _RADIATING_PAIN_AFFIRMATIVE, _RADIATING_PAIN_NEGATIVE),
    ("chest_pain", "chest pain", _CHEST_PAIN_AFFIRMATIVE, _CHEST_PAIN_NEGATIVE),
    ("dizziness", "dizziness", _DIZZINESS_AFFIRMATIVE, _DIZZINESS_NEGATIVE),
)


def extract_symptoms_from_text(text: str) -> Dict[str, Optional[bool]]:
    """Analyze caller text and return mapping of symptom_key -> True (present) / False (absent)."""
    raw = (text or "").strip()
    if not raw:
        return {}

    detected: Dict[str, Optional[bool]] = {}

    for key, _label, aff_re, neg_re in SYMPTOM_RULES:
        if neg_re.search(raw):
            detected[key] = False
        elif aff_re.search(raw):
            detected[key] = True

    return detected


def update_session_symptoms(
    session: Any,
    caller_text: str,
    state: Optional[Dict[str, Any]] = None,
) -> Dict[str, Optional[bool]]:
    """Extract symptoms from caller_text, update session and conversation state.

    Preserves previously collected symptoms and facts.
    """
    detected = extract_symptoms_from_text(caller_text)
    if not detected:
        return {}

    if not hasattr(session, "symptoms") or not isinstance(session.symptoms, list):
        session.symptoms = []
    if not hasattr(session, "symptoms_data") or not isinstance(session.symptoms_data, dict):
        session.symptoms_data = {}

    facts = state.get("facts", {}) if isinstance(state, dict) else {}
    if "symptoms" not in facts or not isinstance(facts["symptoms"], list):
        facts["symptoms"] = list(session.symptoms)

    answered_topics = state.get("answered_topics", []) if isinstance(state, dict) else []

    for key, is_present in detected.items():
        session.symptoms_data[key] = is_present

        # Canonical display name
        label_map = {
            "breathlessness": "breathlessness",
            "sweating": "sweating",
            "radiating_pain": "pain radiating to arm or jaw",
            "chest_pain": "chest pain",
            "dizziness": "dizziness",
        }
        canonical_label = label_map.get(key, key)

        if is_present:
            if canonical_label not in session.symptoms:
                session.symptoms.append(canonical_label)
            if canonical_label not in facts["symptoms"]:
                facts["symptoms"].append(canonical_label)
        elif is_present is False:
            if canonical_label in session.symptoms:
                session.symptoms.remove(canonical_label)
            if canonical_label in facts["symptoms"]:
                facts["symptoms"].remove(canonical_label)

        # Mark corresponding topics as answered
        for topic in (key, "symptoms", "cardiac_symptoms"):
            if topic not in answered_topics:
                answered_topics.append(topic)

    # If severe chest pain or cardiac emergency with breathlessness or sweating -> P0
    has_chest = bool(session.symptoms_data.get("chest_pain")) or any("chest" in s for s in session.symptoms) or getattr(session, "critical_seen", False)
    has_resp = bool(session.symptoms_data.get("breathlessness")) or any("breath" in s for s in session.symptoms)

    if has_resp or (has_chest and (has_resp or session.symptoms_data.get("sweating") or session.symptoms_data.get("radiating_pain"))):
        session.risk = "critical"
        session.critical_seen = True
        session.priority_level = "P0"
        session.priority_label = "Critical"

    return detected
