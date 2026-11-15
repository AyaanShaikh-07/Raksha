"""Explicit, session-isolated conversation state management for Raksha."""

from __future__ import annotations

import re
import time
from typing import Any, Dict, List, Optional

CONVERSATION_STAGES = (
    "STARTED",
    "IDENTIFYING",
    "TRIAGING",
    "LOCATION_COLLECTION",
    "SAFETY_ASSESSMENT",
    "GUIDANCE",
    "ESCALATED",
    "HANDED_OVER",
    "COMPLETED",
    "CANCELLED",
    "INTERRUPTED",
)

EMERGENCY_LIFECYCLE_STATES = (
    "INCIDENT_REPORTED",
    "TRIAGE_IN_PROGRESS",
    "SERVICE_RECOMMENDED",
    "SERVICE_CONFIRMATION_PENDING",
    "LOCATION_PENDING",
    "LOCATION_CONFIRMED",
    "HANDOFF_COMPLETE",
    "WAITING_FOR_HELP",
    "INCIDENT_RESOLVED",
    "INCIDENT_CLOSED",
)

_WS_RE = re.compile(r"\s+")
_SHORT_CONFIRM_OR_NEG_RE = re.compile(
    r"^(?:yes|yeah|yep|sure|ok|okay|please|no|nope|nah|haan|ha|nahi|na|houdu|illa|beda|हाँ|नहीं|ಹೌದು|ಇಲ್ಲ|ಬೇಡ)[.!?\s]*$",
    re.I,
)


def normalize_text(text: str) -> str:
    return _WS_RE.sub(" ", (text or "").strip().lower())


def ensure_conversation_state(session: Any) -> Dict[str, Any]:
    """Return (or initialize) the persistent conversation state dict on CallSession."""
    state = session.__dict__.get("conversation_state_data")
    if not isinstance(state, dict):
        state = {
            "stage": "STARTED",
            "emergency_lifecycle_state": "INCIDENT_REPORTED",
            "facts": {
                "incident_type": None,
                "symptoms": [],
                "injuries": [],
                "threats": [],
                "location": None,
                "location_confirmed": None,
                "emergency_context": None,
                "caller_safe": None,
                "people_involved": None,
            },
            "answered_topics": [],
            "asked_topics": [],
            "pending_question": None,
            "conversation_history": [],
            "last_processed_turn": 0,
            "last_caller_text_norm": "",
            "last_caller_ts": 0.0,
            "last_client_turn_id": None,
            "last_turn_response": None,
        }
        session.conversation_state_data = state
    return state


def sync_state_from_session(session: Any) -> Dict[str, Any]:
    """Synchronize authoritative CallSession fields into conversation_state_data."""
    state = ensure_conversation_state(session)
    facts = state["facts"]

    # Merge deterministic symptoms, injuries, and threats into facts without losing LLM-extracted symptoms.
    for sym in getattr(session, "symptoms", []) or []:
        if sym not in facts["symptoms"] and len(facts["symptoms"]) < 12:
            facts["symptoms"].append(sym)
    if hasattr(session, "symptoms_data") and isinstance(session.symptoms_data, dict):
        facts["symptoms_data"] = dict(session.symptoms_data)
    for inj in getattr(session, "injuries", []) or []:
        if inj not in facts["injuries"] and len(facts["injuries"]) < 12:
            facts["injuries"].append(inj)
    for thr in getattr(session, "threats", []) or []:
        if thr not in facts["threats"] and len(facts["threats"]) < 12:
            facts["threats"].append(thr)

    loc = session.effective_location() if hasattr(session, "effective_location") else None
    if loc is not None and getattr(loc, "known", False) and getattr(loc, "label", None):
        if not (facts.get("location") and any(lm in str(facts["location"]) for lm in ("Railway Station", "Bus Stand", "Palace", "Market", "Zoo", "Church", "Temple"))):
            facts["location"] = getattr(session, "location_address", None) or loc.label
        facts["location_confirmed"] = bool(getattr(loc, "confirmed", False))
        if getattr(loc, "confirmed", False) and "location" not in state["answered_topics"]:
            state["answered_topics"].append("location")
    if getattr(session, "problem_summary", None) and not facts.get("emergency_context"):
        facts["emergency_context"] = session.problem_summary

    if getattr(session, "services", None) and not facts.get("incident_type"):
        if hasattr(session, "incident_category"):
            facts["incident_type"] = session.incident_category()

    # Update stage based on authoritative session lifecycle/flags.
    if getattr(session, "ended", False):
        if getattr(session, "human_takeover", False) or getattr(session, "end_reason", None) == "human_takeover":
            state["stage"] = "HANDED_OVER"
        elif getattr(session, "end_reason", None) == "dropped":
            state["stage"] = "INTERRUPTED"
        elif getattr(session, "cancel_state", None) == "safe":
            state["stage"] = "CANCELLED"
        else:
            state["stage"] = "COMPLETED"
    elif getattr(session, "human_takeover", False):
        state["stage"] = "HANDED_OVER"
    elif getattr(session, "escalated_at", None) or getattr(session, "critical_seen", False):
        state["stage"] = "ESCALATED"
    elif getattr(session, "first_aid_given", None):
        state["stage"] = "GUIDANCE"
    elif getattr(session, "turn", 0) == 0:
        state["stage"] = "STARTED"
    elif not getattr(session, "services", None):
        state["stage"] = "IDENTIFYING"
    elif not facts.get("location"):
        state["stage"] = "LOCATION_COLLECTION"
    else:
        state["stage"] = "TRIAGING"

    return state


def is_duplicate_submission(session: Any, caller_text: str, window_s: float = 5.0, client_turn_id: Optional[str] = None) -> bool:
    """Detect accidental double-submission of the exact same non-empty message or turn id."""
    state = ensure_conversation_state(session)
    if client_turn_id and state.get("last_client_turn_id") == client_turn_id and state.get("last_turn_response") is not None:
        return True
    norm = normalize_text(caller_text)
    if not norm or _SHORT_CONFIRM_OR_NEG_RE.match(norm):
        return False
    now = time.time()
    if (
        state.get("last_caller_text_norm") == norm
        and (now - float(state.get("last_caller_ts") or 0.0)) <= window_s
        and state.get("last_turn_response") is not None
    ):
        return True
    return False


def record_caller_message(session: Any, caller_text: str, max_history_items: int = 36) -> None:
    state = ensure_conversation_state(session)
    cleaned = (caller_text or "").strip()[:500]
    if not cleaned:
        return
    state["last_caller_text_norm"] = normalize_text(cleaned)
    state["last_caller_ts"] = time.time()
    hist: List[Dict[str, Any]] = state["conversation_history"]
    hist.append({"role": "caller", "text": cleaned, "turn": getattr(session, "turn", 0)})
    if len(hist) > max_history_items:
        del hist[:-max_history_items]


def record_raksha_message(
    session: Any,
    reply_text: str,
    next_question: Optional[Dict[str, str]] = None,
    max_history_items: int = 36,
) -> None:
    state = ensure_conversation_state(session)
    cleaned = (reply_text or "").strip()[:500]
    if cleaned:
        hist: List[Dict[str, Any]] = state["conversation_history"]
        hist.append({"role": "raksha", "text": cleaned, "turn": getattr(session, "turn", 0)})
        if len(hist) > max_history_items:
            del hist[:-max_history_items]

    if next_question and next_question.get("topic"):
        topic = next_question["topic"]
        state["pending_question"] = next_question
        if topic not in state["asked_topics"]:
            state["asked_topics"].append(topic)
    else:
        state["pending_question"] = None

    state["last_processed_turn"] = getattr(session, "turn", 0)


def mark_topics_answered(state: Dict[str, Any], topics: List[str]) -> None:
    answered = state["answered_topics"]
    for t in topics:
        t_clean = (t or "").strip().lower()
        if t_clean and t_clean not in answered:
            answered.append(t_clean)
    pending = state.get("pending_question")
    if isinstance(pending, dict) and pending.get("topic") in answered:
        state["pending_question"] = None
