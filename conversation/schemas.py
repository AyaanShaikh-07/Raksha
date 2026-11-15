"""Structured LLM output parsing and resilient validation for Raksha."""

from __future__ import annotations

import json
import re
from typing import Any, Callable, Dict, List, Optional, Tuple

_THINK_RE = re.compile(r"<think>.*?</think>", re.S | re.I)
_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.S | re.I)

ALLOWED_INTENTS = {
    "medical",
    "medical_emergency",
    "fire",
    "police",
    "road_accident",
    "disaster",
    "mental_health",
    "non_emergency",
    "cancel",
    "unclear",
    "greeting",
    "general_question",
    "other",
}

ALLOWED_CONVERSATION_TYPES = {
    "greeting",
    "general_question",
    "casual",
    "emergency",
    "non_emergency",
    "answer",
    "clarification",
    "urgent_request",
    "unclear",
}

PROHIBITED_PHRASES = (
    "on the way",
    "on its way",
    "on their way",
    "has been dispatched",
    "have been dispatched",
    "responders are coming",
    "help is on the way",
    "help is coming",
    "wait for help to arrive",
    "will be sent",
    "would be sent",
    "is being sent",
    "are being sent",
    "being dispatched",
    "will be dispatched",
    "will reach you",
    "help will reach",
    "wait for help",
    "help is on its way",
    "help will come",
    "help is coming soon",
    "help to arrive",
    "help will arrive",
    "help arrives",
    "will arrive",
    "is arriving",
    "are arriving",
    "ambulance is coming",
    "police are coming",
    "firefighters are coming",
    "sending help right away",
    "sending an ambulance",
    "perform cpr",
    "give cpr",
    "start cpr",
    "grab a weapon",
    "find a weapon",
    "use a weapon",
    "get a knife",
    "grab a knife",
    "confront the intruder",
    "attack the intruder",
    "fight the intruder",
    "unapproved draft",
)

_PHONE_RE = re.compile(r"(?<!\w)(?:\+?\d[\d\s().-]{7,}\d)(?!\w)")


def extract_json_object(raw: Any) -> Optional[Dict[str, Any]]:
    """Extract a JSON dict from raw model output, stripping <think> and markdown fences."""
    if isinstance(raw, dict):
        return raw
    if not isinstance(raw, str) or not raw.strip():
        return None

    cleaned = _THINK_RE.sub("", raw).strip()
    fence = _FENCE_RE.search(cleaned)
    if fence:
        cleaned = fence.group(1).strip()

    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            return parsed
    except ValueError:
        pass

    start = cleaned.find("{")
    if start == -1:
        return None
    decoder = json.JSONDecoder()
    try:
        parsed, _ = decoder.raw_decode(cleaned[start:])
        return parsed if isinstance(parsed, dict) else None
    except ValueError:
        return None


def _iter_strings(obj: Any):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield from _iter_strings(k)
            yield from _iter_strings(v)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            yield from _iter_strings(v)


def _clean_str_list(val: Any, max_items: int = 8, max_len: int = 60) -> List[str]:
    if not isinstance(val, list):
        return []
    out: List[str] = []
    for item in val:
        if isinstance(item, str):
            s = item.strip()
            if s and len(s) <= max_len and s not in out:
                out.append(s)
        if len(out) >= max_items:
            break
    return out


def _normalize_lang(val: Any, fallback: str = "en") -> str:
    if not isinstance(val, str):
        return fallback
    low = val.strip().lower()
    if low.startswith("hi"):
        return "hi"
    if low.startswith("kn"):
        return "kn"
    if low.startswith("en"):
        return "en"
    return fallback


def parse_and_validate_llm_output(
    raw: Any,
    speech_violations_fn: Optional[Callable[[str], List[str]]] = None,
    fallback_lang: str = "en",
) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """Parse and validate Groq structured JSON output.

    Returns (validated_dict, None) on success, or (None, error_reason) on failure.
    """
    obj = extract_json_object(raw)
    if not isinstance(obj, dict):
        return None, "json_parse_failed"

    # Check all strings for prohibited emergency numbers / dispatch claims.
    if speech_violations_fn is not None:
        for text_val in _iter_strings(obj):
            if speech_violations_fn(text_val):
                return None, "safety_violation_in_json"

    raw_response = obj.get("response")
    if raw_response is None:
        raw_response = obj.get("response_proposal")
    if not isinstance(raw_response, str):
        nq_cand = obj.get("next_question")
        if isinstance(nq_cand, str) and nq_cand.strip():
            try:
                import raksha_app
                raw_response = raksha_app.scripts.line(nq_cand.strip(), fallback_lang)
            except Exception:
                raw_response = ""
        elif isinstance(nq_cand, dict) and nq_cand.get("text"):
            raw_response = str(nq_cand["text"])
        elif isinstance(obj.get("extracted"), dict):
            raw_response = ""
        else:
            return None, "missing_response"

    response = raw_response.strip().strip('"').strip()
    if not response and not obj.get("next_question") and not obj.get("extracted"):
        return None, "empty_response"
    if len(response) > 550:
        return None, "response_too_long"
    if response.count("?") > 2:
        return None, "too_many_questions"

    if _PHONE_RE.search(response):
        return None, "phone_number_in_response"
    low_resp = response.casefold()
    if any(term in low_resp for term in PROHIBITED_PHRASES):
        return None, "prohibited_claim_in_response"
    if speech_violations_fn is not None and speech_violations_fn(response):
        return None, "speech_violation_in_response"

    intent = obj.get("intent")
    if not isinstance(intent, str) or intent.strip().lower() not in ALLOWED_INTENTS:
        intent = "unclear"
    else:
        intent = intent.strip().lower()

    conv_type = obj.get("conversation_type")
    if not isinstance(conv_type, str) or conv_type.strip().lower() not in ALLOWED_CONVERSATION_TYPES:
        conv_type = "answer"
    else:
        conv_type = conv_type.strip().lower()

    raw_conf = obj.get("confidence", 0.85)
    if isinstance(raw_conf, bool):
        conf = 0.85
    elif isinstance(raw_conf, (int, float)):
        conf = float(raw_conf)
    elif isinstance(raw_conf, str):
        try:
            conf = float(raw_conf.strip())
        except ValueError:
            conf = 0.85
    else:
        conf = 0.85
    conf = max(0.0, min(1.0, conf))

    ext_raw = obj.get("extracted")
    if not isinstance(ext_raw, dict):
        ext_raw = {}

    loc_raw = ext_raw.get("location_text")
    location_text: Optional[str] = None
    if isinstance(loc_raw, str):
        cleaned_loc = loc_raw.strip()
        if 0 < len(cleaned_loc) <= 140:
            location_text = cleaned_loc

    caller_safe = ext_raw.get("caller_safe")
    if not isinstance(caller_safe, bool):
        caller_safe = None

    people_raw = ext_raw.get("people_involved")
    people_involved: Optional[int] = None
    if not isinstance(people_raw, bool) and isinstance(people_raw, int) and 0 <= people_raw <= 100:
        people_involved = people_raw

    incident_type_raw = ext_raw.get("incident_type")
    incident_type = (
        incident_type_raw.strip().lower()
        if isinstance(incident_type_raw, str) and len(incident_type_raw.strip()) <= 40
        else None
    )

    nq_raw = obj.get("next_question")
    next_question: Optional[Dict[str, str]] = None
    if isinstance(nq_raw, dict):
        topic = str(nq_raw.get("topic") or "").strip().lower()
        qtext = str(nq_raw.get("text") or "").strip()
        if topic or qtext:
            next_question = {"topic": topic or "general", "text": qtext}
    elif isinstance(nq_raw, str) and nq_raw.strip():
        next_question = {"topic": nq_raw.strip().lower(), "text": ""}

    def _norm_svc(val: Any) -> Optional[str]:
        if not isinstance(val, str):
            return None
        s = val.strip().lower()
        if s in ("medical", "ambulance", "hospital"):
            return "medical"
        if s in ("police",):
            return "police"
        if s in ("fire",):
            return "fire"
        return None

    recommended_service = _norm_svc(obj.get("recommended_service"))
    service_confirmed = _norm_svc(obj.get("service_confirmed"))
    end_session = obj.get("end_session") is True

    return {
        "intent": intent,
        "conversation_type": conv_type,
        "confidence": conf,
        "response": response,
        "next_question": next_question,
        "recommended_service": recommended_service,
        "service_confirmed": service_confirmed,
        "end_session": end_session,
        "answered_topics": _clean_str_list(obj.get("answered_topics"), max_items=12, max_len=50),
        "outstanding_topics": _clean_str_list(obj.get("outstanding_topics"), max_items=12, max_len=50),
        "language": _normalize_lang(obj.get("language"), fallback=fallback_lang),
        "extracted": {
            "incident_type": incident_type,
            "symptoms": _clean_str_list(ext_raw.get("symptoms"), max_items=8, max_len=50),
            "injuries": _clean_str_list(ext_raw.get("injuries"), max_items=8, max_len=50),
            "threats": _clean_str_list(ext_raw.get("threats"), max_items=8, max_len=50),
            "location_text": location_text,
            "people_involved": people_involved,
            "caller_safe": caller_safe,
        },
    }, None
