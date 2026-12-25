"""Owns the caller's answers to Raksha's own pending questions.

A short yes/no reply, or a plain status question, is answered here from persisted state, without a
Groq call. Each pending topic has exactly one outcome per answer, so a "yes" always moves the
conversation forward. Anything this module does not recognise returns None and falls through to the
normal pipeline (LLM understanding, then the safety rules).

Pending topics owned here:
    scene_safety / injury_check   -> service offer (ambulance / police / fire)
    service_confirmation          -> service confirmed or declined, then location consent
    location_consent              -> ALLOW LOCATION button, or manual address
    manual_location               -> the caller's typed address is recorded
    anything_else                 -> support mode or closing
"""

from __future__ import annotations

import re
from typing import Any, Dict, Optional

from conversation.replies import t as reply_t
from safety.safety_controller import _LOC_CONFIRM_NO_RE, _LOC_CONFIRM_YES_RE

SERVICE_NAME_BY_EXT = {1: "police", 2: "ambulance", 3: "fire"}
EXT_BY_NAME = {v: k for k, v in SERVICE_NAME_BY_EXT.items()}

_SCENE_TOPICS = ("scene_safety", "injury_check")
_SERVICE_TOPICS = ("service_confirmation", "confirm_service", "service_confirm")
_CONSENT_TOPICS = ("location_consent", "gps_consent", "browser_gps_share")
_MANUAL_TOPICS = ("manual_location",)
_ANYTHING_ELSE_TOPICS = ("anything_else",)
_SERVICE_CHOICE_TOPICS = ("service_choice",)
_KNOWN_AWAITING = frozenset(
    _SCENE_TOPICS + _SERVICE_TOPICS + _CONSENT_TOPICS + _MANUAL_TOPICS + _ANYTHING_ELSE_TOPICS + _SERVICE_CHOICE_TOPICS
)
_EXT_WORDS = (
    (re.compile(r"police|पुलिस|ಪೊಲೀಸ್|polis|pulis|\b1\b", re.I), 1),
    (re.compile(r"ambulance|एम्बुलेंस|ಆಂಬುಲೆನ್ಸ್|\b2\b", re.I), 2),
    (re.compile(r"\bfire\b|फायर|फ़ायर|ಅಗ್ನಿ|ಬೆಂಕಿ|\b3\b", re.I), 3),
)


def ext_from_text(text: str) -> Optional[int]:
    """Service named (or numbered 1/2/3) in the caller's reply, else None."""
    for rx, ext in _EXT_WORDS:
        if rx.search(text or ""):
            return ext
    return None


def infer_pending_topic(reply: str) -> Optional[str]:
    """Topic of the question the bot just asked, so the next short reply can be answered from state."""
    low = (reply or "").lower()
    if "?" not in low:
        return None
    if "is this correct" in low or "location appears" in low:
        return None  # the GPS confirmation gate owns this question
    if "do you need police" in low or "which service" in low:
        return "service_choice"
    if "scene" in low and "safe" in low:
        return "scene_safety"
    if "confirm" in low or "request an ambulance" in low or "request police" in low or "request fire" in low or "want me to request" in low:
        return "service_confirmation"
    if "current location" in low or "access your location" in low or "allow location" in low:
        return "location_consent"
    if any(w in low for w in ("anurodh", "pushti", "sahayata", "request police", "request ambulance", "request fire")):
        return "service_confirmation"
    if re.search(r"(arrange|request|send|call|want)\b.{0,20}\b(police|ambulance|fire)", low):
        return "service_confirmation"
    if "where are you" in low or "landmark" in low or "street" in low:
        return "manual_location"
    if "anything else" in low:
        return "anything_else"
    return None

_EXTRA_YES = re.compile(
    r"^\s*(?:please|yes\s+please|send|bhejo|bhejiye|kar\s*do|karo|haan\s+karo|ha\s+karo|"
    r"do\s+it|go\s+ahead|ambulance|police|fire|[123])[\s.!?]*$",
    re.I,
)
_QUESTION_START = re.compile(
    r"^\s*(?:kya|kab|kaise|kahan|kitna|kitne|kyun|what|when|how|where|why|who|which|is|are|will|can)\b",
    re.I,
)
_STATUS_WORDS = re.compile(
    r"\b(?:aayegi|aayega|aayenge|aa\s+rahi|aa\s+raha|pahunchegi|pahunchega|coming|arrive|arriving|"
    r"reach|reaching|kab|when|how\s+long|kitni\s+der|kitna\s+time|eta|where|kahan|status|kahaan|"
    r"bharosa|sending|bheja|bhej)\b",
    re.I,
)
_ETA_WORDS = re.compile(r"how\s+long|kitni\s+der|kitna\s+time|\beta\b|kab|when", re.I)
_SERVICE_WORDS = re.compile(r"\b(police|ambulance|fire|madad|sahayata|help)\b", re.I)


_VOWELS = set("aeiouAEIOU")
_KEYBOARD_RUN = re.compile(r"qwert|asdf|zxcv|qwe|asd|zxc|hjkl|jkl", re.I)
_ACK_RE = re.compile(r"\b(?:thank\s*you|thanks|thank|shukriya|dhanyavad(?:aad|aadh|a)?|dhanyavaad|dhanyavada|shukria)\b|धन्यवाद|शुक्रिया|ಧನ್ಯವಾದ", re.I)


def is_gibberish(text: str) -> bool:
    """True when the message has no recognisable word: consonant runs, keyboard mash, or no letters."""
    raw = (text or "").strip()
    if not raw or _ACK_RE.search(raw):
        return False
    if re.search(r"[\u0900-\u097F\u0C80-\u0CFF]", raw):
        return False
    words = re.findall(r"[A-Za-z]+", raw)
    if not words:
        return False
    if all(_KEYBOARD_RUN.search(w) for w in words):
        return True

    def word_ok(w: str) -> bool:
        lw = w.lower()
        if len(lw) < 2:
            return lw in ("a", "i")
        if re.search(r"[bcdfghjklmnpqrstvwxyz]{5,}", lw):
            return False
        vowel_ratio = sum(1 for ch in lw if ch in _VOWELS) / len(lw)
        return vowel_ratio >= 0.25 and not _KEYBOARD_RUN.search(lw)

    return not any(word_ok(w) for w in words)


def classify_short_reply(text: str) -> Optional[str]:
    """'yes' / 'no' for a short unambiguous reply, else None."""
    t = (text or "").strip()
    if not t or len(t.split()) > 6:
        return None
    if _LOC_CONFIRM_YES_RE.match(t) or _EXTRA_YES.match(t):
        return "yes"
    if _LOC_CONFIRM_NO_RE.match(t):
        return "no"
    return None


def _is_status_question(text: str) -> bool:
    t = (text or "").strip()
    return bool(_STATUS_WORDS.search(t) and (_SERVICE_WORDS.search(t) or t.endswith("?") or _QUESTION_START.match(t)))


def _service_ext(state: Dict[str, Any]) -> Optional[int]:
    """Service this call is about, or None when unknown. Never guessed: an unknown service is asked for."""
    ext = state.get("pending_service_ext")
    if isinstance(ext, int) and ext in SERVICE_NAME_BY_EXT:
        return ext
    facts = state.get("facts") or {}
    itype = facts.get("incident_type")
    if itype == "danger":
        return 1
    if itype == "fire":
        return 3
    if itype == "medical":
        return 2
    return None


def _choice_reply(state: Dict[str, Any], style: str) -> Dict[str, Any]:
    question = reply_t("ask_service_choice", style)
    _set_pending(state, "service_choice", question)
    return {"reply": question, "request_location_consent": False}


def _set_pending(state: Dict[str, Any], topic: str, text: str) -> None:
    state["pending_question"] = {"topic": topic, "text": text}
    asked = state.setdefault("asked_topics", [])
    if topic not in asked:
        asked.append(topic)


def _status_reply(session: Any, state: Dict[str, Any], style: str, ext: Optional[int] = None) -> str:
    ext = ext or _service_ext(state)
    if ext is None:
        return reply_t("ask_service_choice", style)
    service = SERVICE_NAME_BY_EXT.get(ext, "emergency")
    if ext in getattr(session, "services", {}) or state.get("service_confirmed_ext") == ext:
        loc = (state.get("facts") or {}).get("location") or "your location (share a landmark or tap ALLOW LOCATION)"
        resp_ack = bool(state.get("responder_acknowledged") or getattr(session, "responder_acknowledged", False))
        key = "status_acknowledged" if resp_ack else "status_recorded"
        return reply_t(key, style, service=service, loc=loc)
    return reply_t("status_not_requested", style, service=service, service_cap=service.capitalize())


def looks_like_address(text: str) -> bool:
    """A typed location must look like a place, not a question, a status request, or a situation report."""
    from safety.safety_controller import _OUTDOOR_RE

    t = (text or "").strip()
    if not t or t.endswith("?") or _QUESTION_START.match(t) or _STATUS_WORDS.search(t) or _OUTDOOR_RE.search(t):
        return False
    return len(t.split()) <= 12


def answer_pending(session: Any, state: Dict[str, Any], caller_text: str, style: str) -> Optional[Dict[str, Any]]:
    """Return {"reply": str, "request_location_consent": bool} when this module owns the turn, else None."""
    awaiting = getattr(session, "awaiting", None)
    if awaiting == "awaiting_location_confirmation":
        return None  # the GPS address confirmation gate owns this turn
    pq = state.get("pending_question") or {}
    topic = str(pq.get("topic") or "").strip().lower() if isinstance(pq, dict) else ""
    if not topic and awaiting in _KNOWN_AWAITING:
        topic = awaiting  # the session's awaiting field names the question when no pending question was stored
    services_known = bool(getattr(session, "services", None)) or bool(state.get("service_confirmed_ext"))

    # A status question about a service is answered from state, whatever the pending question is.
    if _is_status_question(caller_text) and not classify_short_reply(caller_text) and (services_known or _SERVICE_WORDS.search(caller_text)):
        asked_ext = ext_from_text(caller_text)
        if services_known:
            if _ETA_WORDS.search(caller_text):
                reply = reply_t("eta_unknown", style) + " " + reply_t("anything_else", style)
            else:
                reply = _status_reply(session, state, style, asked_ext) + " " + reply_t("anything_else", style)
            state["pending_question"] = {"topic": "anything_else", "text": reply_t("anything_else", style)}
        else:
            question = _status_reply(session, state, style, asked_ext)
            state["pending_service_ext"] = asked_ext or _service_ext(state)
            _set_pending(state, "service_confirmation", question)
            reply = question
        return {"reply": reply, "request_location_consent": False}

    if is_gibberish(caller_text):
        reply = reply_t("gibberish_reask", style)
        if topic and isinstance(pq, dict) and pq.get("text"):
            reply = f"{reply} {pq['text']}"
        return {"reply": reply, "request_location_consent": False}

    if _ACK_RE.search(caller_text or "") and not _SERVICE_WORDS.search(caller_text or ""):
        n = int(state.get("ack_seq", 0))
        state["ack_seq"] = n + 1  # one counter per call: repeated thanks always get a different line
        ack = reply_t("ack_brief", style)
        if n == 0 and topic and isinstance(pq, dict) and pq.get("text"):
            return {"reply": f"{ack} {pq['text']}", "request_location_consent": False}
        followups = ("ack_wait", "support_reask", "ask_what_happening", "anything_else")
        return {"reply": f"{ack} {reply_t(followups[n % len(followups)], style)}", "request_location_consent": False}

    if topic in _SERVICE_CHOICE_TOPICS:
        ext = ext_from_text(caller_text)
        if ext is None and classify_short_reply(caller_text) == "yes":
            ext = _service_ext(state)
        if ext is None:
            question = reply_t("ask_service_choice", style)
            _set_pending(state, "service_choice", question)
            return {"reply": question, "request_location_consent": False}
        state["pending_service_ext"] = ext
        question = reply_t("ask_service_confirm", style, service=SERVICE_NAME_BY_EXT[ext])
        _set_pending(state, "service_confirmation", question)
        return {"reply": question, "request_location_consent": False}

    answer = classify_short_reply(caller_text)
    if topic in (_MANUAL_TOPICS + _CONSENT_TOPICS) and answer is None and looks_like_address(caller_text):
        typed = record_manual_location(session, state, caller_text, style)
        if typed:
            return {"reply": typed, "request_location_consent": False}
        return None
    if answer is None or not topic:
        return None

    if topic in _SCENE_TOPICS:
        ext = _service_ext(state)
        if ext is None:
            return _choice_reply(state, style)
        name = SERVICE_NAME_BY_EXT[ext]
        ack = reply_t("scene_safe_ack" if answer == "yes" else "scene_unsafe_ack", style)
        question = reply_t("ask_service_confirm", style, service=name)
        _set_pending(state, "service_confirmation", question)
        state["pending_service_ext"] = ext
        return {"reply": f"{ack} {question}", "request_location_consent": False}

    if topic in _SERVICE_TOPICS:
        ext = (ext_from_text(caller_text) if answer == "yes" else None) or _service_ext(state)
        if ext is None:
            return _choice_reply(state, style)
        name = SERVICE_NAME_BY_EXT[ext]
        if answer == "yes":
            session.recommend_service(ext, reason="caller_confirmed", state="awaiting_confirmation")
            session.confirm_service(ext, fact="caller_confirmed_service")
            state["service_confirmed_ext"] = ext
            state["handoff_done"] = False
            if getattr(session, "gps", None) is not None:
                # The location is already shared: never ask for it a second time.
                state["handoff_done"] = True
                state["emergency_lifecycle_state"] = "WAITING_FOR_HELP"
                state["pending_question"] = {"topic": "anything_else", "text": reply_t("anything_else", style)}
                session.awaiting = None
                return {"reply": reply_t("handoff_with_loc", style, service=name), "request_location_consent": False}
            ack = reply_t("service_recorded_ack", style, service=name)
            question = reply_t("ask_location_consent", style)
            _set_pending(state, "location_consent", question)
            session.awaiting = "location_consent"
            return {"reply": f"{ack} {question}", "request_location_consent": True}
        session.decline_service(ext, reason="caller_declined")
        state["pending_question"] = None
        return {"reply": reply_t("service_declined_ack", style, service=name), "request_location_consent": False}

    if topic in _CONSENT_TOPICS and answer == "yes" and getattr(session, "gps", None) is not None:
        # The location already arrived: continue with the request instead of asking for it again.
        session.awaiting = None
        ext = _service_ext(state)
        if getattr(session, "services", None):
            name = SERVICE_NAME_BY_EXT[sorted(session.services)[0]]
            _set_pending(state, "anything_else", reply_t("anything_else", style))
            return {"reply": reply_t("handoff_with_loc", style, service=name), "request_location_consent": False}
        if ext is None:
            return _choice_reply(state, style)
        question = reply_t("ask_service_confirm", style, service=SERVICE_NAME_BY_EXT[ext])
        _set_pending(state, "service_confirmation", question)
        state["pending_service_ext"] = ext
        return {"reply": question, "request_location_consent": False}

    if topic in _CONSENT_TOPICS:
        if answer == "yes":
            if getattr(session, "mode", None) == "voice":
                # Voice call: the page gets the location itself after this line; no button is shown.
                question = reply_t("getting_location", style)
                _set_pending(state, "browser_gps_share", question)
                session.awaiting = "browser_gps_share"
                return {"reply": question, "request_location_consent": True, "prompt_share_location_button": True}
            question = reply_t("tap_allow_location", style)
            _set_pending(state, "browser_gps_share", question)
            session.awaiting = "browser_gps_share"
            return {"reply": question, "request_location_consent": True}
        question = reply_t("location_manual_prompt", style)
        _set_pending(state, "manual_location", question)
        session.awaiting = "manual_location"
        return {"reply": question, "request_location_consent": False}

    if topic in _ANYTHING_ELSE_TOPICS:
        state["pending_question"] = None
        if answer == "yes":
            return {"reply": reply_t("support_reask", style), "request_location_consent": False}
        state["emergency_lifecycle_state"] = "INCIDENT_CLOSED"
        return {"reply": reply_t("closing_stay_safe", style), "request_location_consent": False}

    return None


def record_manual_location(session: Any, state: Dict[str, Any], text: str, style: str) -> Optional[str]:
    """Record a typed address when the caller answers the manual-location question. Returns the reply."""
    cleaned = (text or "").strip()[:200]
    if not cleaned:
        return None
    try:
        session.update_location(manual_label=cleaned)
    except ValueError:
        return None
    # Keep the recognised landmark name next to the caller's own words.
    state.setdefault("facts", {})["location"] = (session._location_block().get("label") if hasattr(session, "_location_block") else None) or cleaned
    state["facts"]["location_confirmed"] = False
    state["pending_question"] = None
    session.awaiting = None
    ack = reply_t("location_recorded_ack", style, loc=cleaned.rstrip(" .!।"))
    confirmed = state.get("service_confirmed_ext") or next(iter(sorted(getattr(session, "services", None) or {})), None)
    if confirmed:
        name = SERVICE_NAME_BY_EXT.get(confirmed, "emergency")
        return reply_t("handoff_booked", style, service=name, loc=cleaned.rstrip(" .!।"))
    ext = _service_ext(state)
    if ext is None:
        choice = reply_t("ask_service_choice", style)
        _set_pending(state, "service_choice", choice)
        return f"{ack} {choice}"
    question = reply_t("ask_service_confirm", style, service=SERVICE_NAME_BY_EXT[ext])
    _set_pending(state, "service_confirmation", question)
    return f"{ack} {question}"
