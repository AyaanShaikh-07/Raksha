"""Response composer combining Groq conversational replies with Raksha safety controls."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Sequence

_DRAFT_TAG_RE = re.compile(
    r"\[(?:Unapproved draft[^\]]*|अस्वीकृत ड्राफ्ट[^\]]*|ಅನುಮೋದಿಸದ ಕರಡು[^\]]*)\]\s*",
    re.I,
)
_SVC_OFFER_QUESTION_RE = re.compile(
    r"(?:^|(?<=[.!?]\s))(?:Would you like me to (?:request|select|send|arrange|record)|"
    r"Do you want (?:me to )?(?:request|select|send|arrange|record)|Shall I (?:request|select|send|arrange|record)|"
    r"Do you need police, an ambulance, or fire services)[^?!]*\?",
    re.I,
)
_FALSE_CONFIRMED_RE = re.compile(
    r"(?:^|(?<=[.!?]\s))(?:The\s+)?(?:Ambulance|Police|Emergency|Medical|Service|Help)\s+(?:assistance|service|support|unit|response)?\s*(?:request\s+)?(?:has\s+been\s+|is\s+|also\s+)?(?:requested|connected|dispatched|sent|recorded(?:\s+in\s+this\s+prototype)?|on\s+the\s+way)[^.!?]*[.!?]|"
    r"(?:^|(?<=[.!?]\s))The\s+(?:responder\s+dashboard\s+now\s+shows\s+the\s+simulated\s+request)[^.!?]*[.!?]|"
    r"(?:^|(?<=[.!?]\s))(?:Ambulance|Police)\s+(?:connected|dispatched|requested)[^.!?]*[.!?]|"
    r"(?:^|(?<=[.!?]\s))Fire\s+(?:services|station|emergency\s+assistance)\s+(?:also\s+)?(?:requested|connected|dispatched|recorded(?:\s+in\s+this\s+prototype)?)[^.!?]*[.!?]|"
    r"(?:^|(?<=[.!?]\s))(?:एम्बुलेंस|पुलिस|दमकल|आपातकालीन)\s+सहायता\s+(?:का\s+अनुरोध\s+किया\s+गया|भेजी\s+गई|कनेक्ट)[^.!?।]*[.!?।]|"
    r"(?:^|(?<=[.!?]\s))(?:ಆಂಬುಲೆನ್ಸ್|ಪೊಲೀಸ್|ಅಗ್ನಿಶಾಮಕ)\s+(?:ಸಹಾಯ\s+ಕೋರಲಾಗಿದೆ|ಕಳುಹಿಸಲಾಗಿದೆ|ಸಂಪರ್ಕಿಸಲಾಗಿದೆ)[^.!?।]*[.!?।]",
    re.I,
)


def sanitize_caller_text(text: str) -> str:
    """Strip any internal draft labels before returning text to the caller."""
    return _DRAFT_TAG_RE.sub("", text or "").strip()


def _reconcile_service_wording(
    llm_reply: str,
    confirmed_services: Optional[Sequence[int]],
    has_new_notices: bool,
) -> str:
    """Eliminate contradictory service recommendation vs. confirmation wording."""
    cleaned = llm_reply
    confirmed_set = set(confirmed_services) if confirmed_services is not None else (
        {0} if has_new_notices else None
    )
    if confirmed_set:
        cleaned = _SVC_OFFER_QUESTION_RE.sub("", cleaned).strip()
    elif confirmed_set is not None:
        cleaned = _FALSE_CONFIRMED_RE.sub("", cleaned).strip()
    return " ".join(cleaned.split())


def compose_response(
    deterministic_utterance: str,
    advice: Optional[Dict[str, Any]],
    critical_override: bool,
    override_reason: Optional[str],
    llm_status: str,
    provider_name: str,
    new_service_notices: Optional[List[str]] = None,
    confirmed_services: Optional[Sequence[int]] = None,
) -> Dict[str, Any]:
    """Compose the single coherent caller-facing response and engine metadata."""
    det = sanitize_caller_text(deterministic_utterance)

    if critical_override:
        return {
            "final_utterance": det,
            "conversation_reply": None,
            "next_question_applied": False,
            "engine": "safety_controller",
            "provider": provider_name,
            "status": f"safety_override:{override_reason}" if override_reason else "safety_override",
            "response_source": "safety_controller",
        }

    if advice and advice.get("response"):
        llm_reply = sanitize_caller_text(advice["response"])
        prefix_parts: List[str] = []
        if new_service_notices:
            for notice in new_service_notices:
                n = sanitize_caller_text(notice)
                # Never append a second question from deterministic notices.
                if n and "?" not in n and n.casefold() not in llm_reply.casefold():
                    prefix_parts.append(n)

        llm_reply = _reconcile_service_wording(llm_reply, confirmed_services, bool(prefix_parts))
        final = " ".join(prefix_parts + ([llm_reply] if llm_reply else [])).strip() if prefix_parts else (llm_reply or det)
        has_q = bool(advice.get("next_question")) or ("?" in final)
        return {
            "final_utterance": final,
            "conversation_reply": final,
            "next_question_applied": has_q,
            "engine": provider_name,
            "provider": provider_name,
            "status": "ok",
            "response_source": "llm",
        }

    return {
        "final_utterance": det,
        "conversation_reply": None,
        "next_question_applied": False,
        "engine": "rules_fallback",
        "provider": provider_name,
        "status": llm_status,
        "response_source": "deterministic",
    }
