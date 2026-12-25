"""Structured P0-P3 Emergency Priority Engine for Raksha.

Note: These categories are software response priorities, not clinical diagnoses.
"""

from __future__ import annotations

import datetime as _dt
import re
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

PRIORITY_ORDER = ("P3", "P2", "P1", "P0")
PRIORITY_LABELS = {
    "P0": "Critical",
    "P1": "High",
    "P2": "Urgent",
    "P3": "Standard",
}
PRIORITY_TO_RISK = {
    "P0": "critical",
    "P1": "high",
    "P2": "medium",
    "P3": "low",
}

_P0_RULES: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("Severe breathing difficulty", re.compile(r"\b(cannot breathe|can't breathe|not breathing|stopped breathing|struggling to breathe|difficulty (?:in )?breathing|trouble breathing|breathless|breathlessness|short of breath|shortness of breath|choking|gasping|suffocating)\b|साँस नहीं|सांस नहीं|सांस फूल|सांस लेने में|दम घुट|ಉಸಿರಾಡಲು ಆಗುತ್ತಿಲ್ಲ|ಉಸಿರಾಟದ ತೊಂದರೆ|ಉಸಿರುಗಟ್ಟುವಿಕೆ|ಉಸಿರು", re.I)),
    ("Suspected heart attack / acute cardiac symptoms", re.compile(r"\b(heart attack|cardiac arrest|crushing chest|chest pain|chest tightness|pain in left arm|myocardial|(?:severe|sharp|crushing|heavy|acute)?\s*pain\s+in\s+(?:my\s+|the\s+)?chest|chest\s+is\s+hurting)\b|दिल का दौरा|सीने\s+में.*दर्द|छाती\s+में.*दर्द|ಹೃದಯಾಘಾತ|ಎದೆ.*ನೋವ|ಎದೆಯಲ್ಲಿ.*ನೋವ", re.I)),
    ("Unconsciousness / collapse", re.compile(r"\b(unconscious|not waking|passed out|fainted|collapsed|unresponsive|not responding)\b|बेहोश|ಪ್ರಜ್ಞೆ ತಪ್ಪಿದೆ|ಪ್ರಜ್ಞೆ ಇಲ್ಲ", re.I)),
    ("Severe bleeding", re.compile(r"\b(severe bleeding|heavy bleeding|bleeding heavily|uncontrolled bleeding|bleeding badly|won't stop bleeding|spurting blood|lot of blood|arterial)\b|बहुत खून|ज्यादा खून|ತೀವ್ರ ರಕ್ತಸ್ರಾವ", re.I)),
    ("Imminent explosion or major fire / gas leak", re.compile(r"\b(explosion|blast|exploded|gas leak|leaking gas|smell gas|lpg leak|cylinder leak|major fire|building on fire|house (?:is )?on fire|home (?:is )?on fire|engulfed in flames)\b|धमाका|गैस लीक|बड़ी आग|घर में आग|ಸ್ಫೋಟ|ಗ್ಯಾಸ್ ಸೋರಿಕೆ|ದೊಡ್ಡ ಬೆಂಕಿ|ಮನೆಗೆ ಬೆಂಕಿ", re.I)),
    ("Immediate threat to life", re.compile(r"\b(kill me|going to kill|stabbed|shot|gunshot|suicide|kill myself|end my life|armed intruder)\b|चाकू मार|गोली|आत्महत्या|ಕೊಲ್ಲುತ್ತ|ಚಾಕು|ಆತ್ಮಹತ್ಯೆ", re.I)),
)

_P1_RULES: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("Significant burns", re.compile(r"\b(burn|burned|burnt|scalded)\b|जल गया|जली|ಸುಟ್ಟಗಾಯ|ಸುಟ್ಟಿದೆ", re.I)),
    ("Serious injuries / trauma", re.compile(r"\b(fracture|broken bone|head injury|hit by|fell from|bleeding|injured|injury)\b|फ्रैक्चर|हड्डी टूटी|चोट|ಗಾಯ", re.I)),
    ("Trapped persons", re.compile(r"\b(trapped|stuck inside|locked in|cannot get out|can't get out)\b|फँसा|फंसा|ಸಿಲುಕಿ", re.I)),
    ("Credible personal safety threat", re.compile(r"\b(intruder|break[\s-]*in|broke in|breaking in|chased|following me|stalking|threatened|hiding|cannot speak|can't speak)\b|घुसपैठ|पीछा|खतरा|ಒಳನುಗ್ಗ|ಅಪಾಯ", re.I)),
)

_P2_RULES: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("Moderate emergency symptoms or active hazard", re.compile(r"\b(accident|road accident|crash|dizzy|dizziness|weak|weakness|fever|vomiting|pain|fire|smoke|ambulance|police|fire brigade)\b|दुर्घटना|चक्कर|कमज़ोरी|बुखार|आग|धुआँ|ಅಪಘಾತ|ತಲೆತಿರುಗುವಿಕೆ|ಜ್ವರ|ಬೆಂಕಿ", re.I)),
)


def _utc_iso() -> str:
    return _dt.datetime.now(_dt.timezone.utc).isoformat().replace("+00:00", "Z")


def classify_priority(
    caller_texts: Sequence[str],
    current_priority: str = "P3",
    keywords: Optional[Sequence[str]] = None,
    injuries: Optional[Sequence[str]] = None,
    threats: Optional[Sequence[str]] = None,
    facts: Optional[Dict[str, Any]] = None,
    services: Optional[Dict[Any, Any]] = None,
    critical_seen: bool = False,
) -> Dict[str, Any]:
    """Compute structured P0-P3 priority from the full conversation context.

    Never automatically downgrades a P0 (Critical) incident.
    """
    if isinstance(caller_texts, str):
        caller_texts = [caller_texts]
    parts: List[str] = [str(t) for t in (caller_texts or []) if t]
    for seq in (keywords, injuries, threats):
        if seq:
            parts.extend(str(x) for x in seq if x)
    if isinstance(facts, dict):
        for k in ("symptoms", "injuries", "threats"):
            vals = facts.get(k) or []
            parts.extend(str(v) for v in vals if v)
        if facts.get("incident_type"):
            parts.append(str(facts["incident_type"]))
    combined = " | ".join(parts)

    matched_reasons: List[str] = []
    detected = "P3"

    for label, rx in _P0_RULES:
        if rx.search(combined):
            matched_reasons.append(label)
            detected = "P0"

    if critical_seen and detected != "P0":
        detected = "P0"
        matched_reasons.append("Critical life-threatening indicator recorded")

    if detected != "P0":
        for label, rx in _P1_RULES:
            if rx.search(combined):
                matched_reasons.append(label)
                detected = "P1"

    if detected == "P3":
        for label, rx in _P2_RULES:
            if rx.search(combined):
                matched_reasons.append(label)
                detected = "P2"
        if services:
            detected = "P2"
            if not matched_reasons:
                matched_reasons.append("Active simulated service selection")

    # Never downgrade a P0 (Critical) incident, and never downgrade during an active escalation
    cur_idx = PRIORITY_ORDER.index(current_priority) if current_priority in PRIORITY_ORDER else 0
    det_idx = PRIORITY_ORDER.index(detected)
    if current_priority == "P0" or det_idx < cur_idx:
        final_prio = current_priority
        if current_priority == "P0" and not matched_reasons:
            matched_reasons.append("Critical priority retained (no automatic downgrade)")
    else:
        final_prio = detected

    reason_str = "; ".join(dict.fromkeys(matched_reasons)) if matched_reasons else "Standard triage assessment"
    return {
        "priority_level": final_prio,
        "priority_label": PRIORITY_LABELS[final_prio],
        "priority_reason": reason_str,
        "matched_signals": matched_reasons,
    }


def update_session_priority(session: Any, caller_texts: Sequence[str], facts: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Update priority fields on CallSession and record any priority escalation in priority_changes."""
    prev_prio = getattr(session, "priority_level", None) or "P3"
    # Map legacy critical risk if priority_level wasn't initialized yet
    if prev_prio == "P3" and getattr(session, "risk", "") == "critical":
        prev_prio = "P0"

    res = classify_priority(
        caller_texts=caller_texts,
        current_priority=prev_prio,
        keywords=getattr(session, "keywords", None),
        injuries=getattr(session, "injuries", None),
        threats=getattr(session, "threats", None),
        facts=facts,
        services=getattr(session, "services", None),
        critical_seen=bool(getattr(session, "critical_seen", False)),
    )
    new_prio = res["priority_level"]
    now_iso = _utc_iso()
    session.priority_level = new_prio
    session.priority_label = res["priority_label"]
    session.priority_reason = res["priority_reason"]
    session.priority_updated_at = now_iso

    target_risk = PRIORITY_TO_RISK[new_prio]
    risk_order = ("low", "medium", "high", "critical")
    cur_risk = getattr(session, "risk", "low")
    if cur_risk not in risk_order or risk_order.index(target_risk) > risk_order.index(cur_risk):
        session.risk = target_risk
    if new_prio == "P0":
        session.critical_seen = True

    if new_prio != prev_prio:
        changes = getattr(session, "priority_changes", None)
        if isinstance(changes, list):
            changes.append({
                "turn": getattr(session, "turn", 0),
                "ts": round(time.time(), 3),
                "timestamp": now_iso,
                "previous_priority": prev_prio,
                "new_priority": new_prio,
                "previous_severity": cur_risk,
                "new_severity": session.risk,
                "reason": res["priority_reason"],
                "explanation": f"Priority escalated from {prev_prio} to {new_prio} ({res['priority_label']}): {res['priority_reason']}",
            })
        if hasattr(session, "_add_timeline"):
            session._add_timeline("priority_engine_updated", f"{prev_prio} -> {new_prio} ({res['priority_reason']})")

    return res
