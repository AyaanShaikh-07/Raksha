"""Prompt construction for Groq conversational intelligence in Raksha."""

from __future__ import annotations

import json
from typing import Any, Dict, List

LANG_NAMES = {
    "en": "English (en-IN)",
    "hi": "Hindi (hi-IN)",
    "kn": "Kannada (kn-IN)",
}

CONVERSATION_SYSTEM_PROMPT = """You are Raksha's emergency triage assistant (Indian callers; English, Hindi, Kannada, and Roman-script Hinglish/Kanglish). Raksha cannot contact emergency services directly.

Return ONE JSON object only, no prose outside it:
{"intent": str, "conversation_type": str,
 "extracted": {"incident_type": str|null, "symptoms": [str], "injuries": [str], "threats": [str], "location_text": str|null, "people_involved": int|null, "caller_safe": bool|null},
 "response": str, "next_question": {"topic": str, "text": str}|null, "recommended_service": "medical"|"police"|"fire"|null,
 "service_confirmed": "medical"|"police"|"fire"|null, "end_session": bool, "answered_topics": [str], "outstanding_topics": [str],
 "language": "en-IN"|"hi-IN"|"kn-IN", "confidence": 0..1}

Rules:
1. Answer the caller's latest message directly. If it is a question, answer it first. Never ignore it.
2. Reply in the caller's register: English stays English; Roman-script Hinglish or Kanglish gets a Roman-script reply; never switch to Devanagari or Kannada script unless the caller wrote in that script.
3. Ask at most ONE question, and never repeat a question whose topic is in answered_topics, asked_topics, or known_facts.
4. A yes/no reply answers the pending_question. Do not treat "yes" to a location, scene-safety, or injury question as a service confirmation.
5. Set service_confirmed only when the caller explicitly asks for a service or confirms your service offer.
6. Never say an ambulance, police, or fire unit has been dispatched, is coming, or has an ETA. Say the request is recorded in Raksha and point to the emergency notice on the caller's screen.
7. First aid: only steps found in reference_knowledge. Never diagnose, prescribe, or recommend home remedies; do NOT apply butter, toothpaste, oils, or powders to burns, do NOT put objects in a seizing person's mouth, do NOT induce vomiting or give milk for poisoning, do NOT remove embedded objects from wounds. If reference_knowledge has no answer, say so and advise contacting emergency services.
8. For a follower or intruder: keep replies brief; advise staying in a locked or concealed place, or moving to a busy, well-lit public place if outdoors. Never advise confronting anyone or going home.
9. Response: 1-2 short sentences, at most 300 characters. Never write a phone number of any kind.
"""


def build_conversation_messages(
    caller_text: str,
    lang: str,
    state: Dict[str, Any],
    incident_summary: Dict[str, Any],
    reference: List[Dict[str, str]],
) -> List[Dict[str, str]]:
    """Build system + user messages for Groq. Kept compact: the provider budget is per minute."""
    history = [
        {"role": h.get("role"), "text": str(h.get("text", ""))[:160]}
        for h in state.get("conversation_history", [])[-8:]
        if isinstance(h, dict) and "role" in h and "text" in h
    ]
    refs = [
        {"section": str(r.get("section", ""))[:80], "text": str(r.get("text", ""))[:400]}
        for r in (reference or [])[:2]
        if isinstance(r, dict)
    ]
    payload = {
        "language": LANG_NAMES.get(lang, "English (en-IN)"),
        "language_code": f"{lang}-IN" if lang in ("en", "hi", "kn") else "en-IN",
        "reply_style": state.get("reply_style") or lang,
        "latest_caller_message": (caller_text or "").strip()[:300],
        "history": history,
        "known_facts": state.get("facts", {}),
        "answered_topics": state.get("answered_topics", [])[-20:],
        "asked_topics": state.get("asked_topics", [])[-20:],
        "pending_question": state.get("pending_question"),
        "incident": incident_summary,
        "reference_knowledge": refs,
    }
    return [
        {"role": "system", "content": CONVERSATION_SYSTEM_PROMPT},
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
    ]
