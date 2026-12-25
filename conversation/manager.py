"""Core ConversationManager orchestrating Groq dialogue and Raksha safety control."""

from __future__ import annotations

import copy
import re
from typing import Any, Callable, Dict, List, Optional

from conversation.normalizer import normalize_caller_input
from conversation.dialogue import answer_pending, infer_pending_topic, looks_like_address
from conversation.support import support_guidance
from conversation.replies import detect_style, has_native_script, t as reply_t
from conversation.prompts import build_conversation_messages
from conversation.response_composer import compose_response
from conversation.schemas import parse_and_validate_llm_output
from conversation.state import (
    ensure_conversation_state,
    is_duplicate_submission,
    mark_topics_answered,
    record_caller_message,
    record_raksha_message,
    sync_state_from_session,
)
from llm.groq_client import GroqConversationClient
from safety.priority_engine import update_session_priority
from safety.safety_controller import (
    _OUTDOOR_RE,
    _SERVICE_INQUIRY_RE,
    _SERVICE_NEG_RE,
    _CONFIRM_WORDS,
    apply_service_decisions,
    apply_validated_extractions,
    build_eta_response,
    build_gas_leak_guidance,
    build_heart_attack_guidance,
    build_intruder_guidance,
    detect_eta_query,
    detect_gas_leak_context,
    detect_heart_attack_context,
    detect_intruder_context,
    detect_location_consent_reply,
    detect_location_unknown_statement,
    detect_polite_ack_or_urgent_followup,
    is_critical_override,
    resolve_location_confirmation_reply,
)


def check_duplicate_turn(
    session: Any,
    caller_text: Optional[str],
    dtmf: Optional[str] = None,
    client_turn_id: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Return cached turn output if the caller accidentally double-submitted the exact same message."""
    if dtmf or not caller_text or not caller_text.strip():
        return None
    if is_duplicate_submission(session, caller_text, client_turn_id=client_turn_id):
        state = ensure_conversation_state(session)
        cached = state.get("last_turn_response")
        if isinstance(cached, dict):
            return copy.deepcopy(cached)
    return None


def invoke_groq_conversation(
    client: Any,
    session: Any,
    caller_text: str,
    state: Dict[str, Any],
    incident_summary: Dict[str, Any],
    reference: List[Dict[str, str]],
    speech_violations_fn: Callable[[str], List[str]],
) -> tuple[Optional[Dict[str, Any]], str, Dict[str, Any]]:
    """Call Groq and validate its structured JSON output with safe diagnostics."""
    if client is None:
        return None, "llm_not_deployed", {"configured": False}

    messages = build_conversation_messages(
        caller_text=caller_text,
        lang=getattr(session, "lang", "en"),
        state=state,
        incident_summary=incident_summary,
        reference=reference,
    )

    groq_client = GroqConversationClient(
        url=client.url,
        api_key=getattr(client, "api_key", None),
        model=getattr(client, "model", "openai/gpt-oss-120b"),
        timeout=getattr(client, "timeout", 20.0),
        urlopen_fn=getattr(client, "_urlopen", None),
    )

    res = groq_client.chat(messages=messages, max_tokens=700, temperature=0.2, json_mode=True)
    diag: Dict[str, Any] = {
        "http_status": res.http_status,
        "finish_reason": res.finish_reason,
        "content_empty": res.content_empty,
        "model": res.model,
        "latency_ms": res.latency_ms,
        "json_parsed": False,
        "validation_error": res.error,
    }

    if not res.ok:
        # Fallback: if reasoning model put JSON in reasoning when content was empty
        if res.reasoning:
            advice, err = parse_and_validate_llm_output(
                res.reasoning,
                speech_violations_fn=speech_violations_fn,
                fallback_lang=getattr(session, "lang", "en"),
            )
            if advice is not None:
                diag["json_parsed"] = True
                diag["validation_error"] = None
                return advice, "ok", diag
        status = "llm_unavailable" if (res.error or "").startswith(("http_", "request_")) else "llm_invalid_output"
        return None, status, diag

    advice, err = parse_and_validate_llm_output(
        res.content,
        speech_violations_fn=speech_violations_fn,
        fallback_lang=getattr(session, "lang", "en"),
    )
    if advice is None:
        diag["validation_error"] = err
        return None, "llm_invalid_output", diag

    diag["json_parsed"] = True
    diag["validation_error"] = None
    return advice, "ok", diag


_SERVICE_NAME_BY_EXT = {1: "police", 2: "ambulance", 3: "fire"}


def _svc_display(x: Any) -> str:
    """Human name for a confirmed service. Services are keyed by integer extension."""
    if isinstance(x, bool):
        return "emergency"
    if isinstance(x, int):
        return _SERVICE_NAME_BY_EXT.get(x, str(x))
    if isinstance(x, dict):
        return str(x.get("name") or x.get("service") or _SERVICE_NAME_BY_EXT.get(x.get("extension"), "emergency"))
    return str(x)


def _next_distinct_reply(state: Dict[str, Any], style: str, last_bot: str, has_resolved_loc: bool) -> str:
    """Return a content-bearing reply that differs from the previous Raksha message.

    Candidates: the pending question, the missing-location question, the open support question.
    The style lock applies to every candidate.
    """
    candidates: List[str] = []
    pq = state.get("pending_question")
    if isinstance(pq, dict) and pq.get("text"):
        candidates.append(str(pq["text"]))
    if not has_resolved_loc:
        candidates.append(reply_t("ask_location", style))
    candidates.append(reply_t("anything_else", style))
    candidates.append(reply_t("support_reask", style))
    for c in candidates:
        if not c or c.strip() == last_bot.strip():
            continue
        if style in ("hinglish", "kanglish") and has_native_script(c):
            continue
        return c
    return reply_t("ask_what_happening", style)


# Evacuation instructions (fire / gas), in the three supported languages.
_EVACUATION_RE = re.compile(r"get everyone out|सबको अभी बाहर|ಎಲ್ಲರನ್ನೂ ಈಗಲೇ ಹೊರಗೆ", re.I)

# Overrides whose text tells the caller what to do right now (CPR, evacuation, hiding, ...).
_SAFETY_GUIDANCE_REASONS = frozenset({
    "first_aid_guidance", "heart_attack_guidance", "cardiac_triage_guidance",
    "gas_leak_guidance", "intruder_safety_guidance",
})


class ConversationManager:
    """Coordinates Layer 1-4 processing for each caller turn."""

    def __init__(
        self,
        get_client_fn: Callable[[], Any],
        health_fn: Callable[[], Dict[str, Any]],
        retrieve_kb_fn: Callable[[str, str], List[Dict[str, str]]],
        speech_violations_fn: Callable[[str], List[str]],
        build_conv_state_fn: Callable[[Any, bool], Dict[str, Any]],
        update_escalation_fn: Callable[[Any], None],
        persist_fn: Callable[[Any, List], Dict[str, Any]],
        geo_mod: Any,
        provider_name_fn: Callable[[], str],
        first_aid_lines_fn: Callable[[Any], List[str]],
        new_service_notices_fn: Callable[[Any], List[str]],
        history_turns: int = 8,
    ) -> None:
        self._get_client = get_client_fn
        self._health = health_fn
        self._retrieve_kb = retrieve_kb_fn
        self._speech_violations = speech_violations_fn
        self._build_conv_state = build_conv_state_fn
        self._update_escalation = update_escalation_fn
        self._persist = persist_fn
        self._geo = geo_mod
        self._provider_name = provider_name_fn
        self._first_aid_lines = first_aid_lines_fn
        self._new_service_notices = new_service_notices_fn
        self._history_turns = history_turns

    def process_turn(
        self,
        session: Any,
        caller_text: str,
        out: Dict[str, Any],
        source: str = "typed",
        client_turn_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        state = sync_state_from_session(session)
        if client_turn_id:
            state["last_client_turn_id"] = client_turn_id
        log = session.__dict__.setdefault("conversation_log", [])

        cleaned_caller = (caller_text or "").strip()
        normalized_caller = normalize_caller_input(cleaned_caller)
        style = detect_style(cleaned_caller, getattr(session, "lang", "en"), previous=state.get("reply_style"))
        state["reply_style"] = style
        session.reply_style = style
        if cleaned_caller:
            state["last_original_text"] = cleaned_caller[:500]
            state["last_normalized_text"] = normalized_caller[:500]
            log.append({"role": "caller", "text": cleaned_caller[:500]})
            record_caller_message(session, cleaned_caller)
            try:
                from safety.symptom_extractor import update_session_symptoms
                update_session_symptoms(session, normalized_caller or cleaned_caller, state=state)
            except Exception:
                pass
            if _OUTDOOR_RE.search(cleaned_caller):
                state.setdefault("facts", {})["location_context"] = "outdoors"
                mark_topics_answered(state, ["location_context"])
                session.location_context = "outdoors"
                session.hiding = False
                pq_cur = state.get("pending_question")
                if isinstance(pq_cur, dict) and pq_cur.get("topic") in ("location_context", "caller_safety", "safe_location"):
                    state["pending_question"] = None

        # Goodbye after a request is booked: say thank you and end the call.
        from conversation.support import is_closing_message
        if cleaned_caller and getattr(session, "services", None) and is_closing_message(cleaned_caller) and not getattr(session, "ended", False):
            primary = _svc_display(sorted(session.services.keys())[0])
            already_closed = state.get("emergency_lifecycle_state") == "INCIDENT_CLOSED"
            closing = reply_t("closed" if already_closed else "closing_thanks", style, **({} if already_closed else {"service": primary}))
            # Unlike a hang-up, a goodbye keeps the location and can be reopened by the next message.
            session.ended, session.end_reason = True, "caller_goodbye"
            state["pending_question"] = None
            out["next_utterance"] = closing
            out["conversation_reply"] = closing
            out["ended"] = True
            record_raksha_message(session, closing, next_question=None)
            log.append({"role": "raksha", "text": closing[:500]})
            out["emergency_lifecycle_state"] = "INCIDENT_CLOSED"
            state["emergency_lifecycle_state"] = "INCIDENT_CLOSED"
            out["conversation"] = self._build_conv_state(session, False)
            out["conversation_engine"] = {"engine": "closing", "provider": "deterministic", "status": "ok", "response_source": "closing", "next_question_applied": False, "llm_question_applied": None, "evon_question_applied": None, "diagnostics": {}}
            out["persistence"] = self._persist(session, [])
            state["last_turn_response"] = copy.deepcopy(out)
            return out

        # DEMO-ONLY scripted replies (RAKSHA_DEMO_SCRIPT=1). Off by default; see conversation/demo_script.py.
        from conversation.demo_script import scripted_reply as _demo_reply
        demo_text = _demo_reply(session, state, cleaned_caller) if cleaned_caller else None
        if demo_text is not None:
            refreshed = session.output(demo_text) if hasattr(session, "output") else {}
            for k in ("location", "services", "recommended_services", "risk_level", "situation", "incident", "awaiting"):
                if k in refreshed:
                    out[k] = refreshed[k]
            out["next_utterance"] = demo_text
            out["conversation_reply"] = demo_text
            record_raksha_message(session, demo_text, next_question=None)
            log.append({"role": "raksha", "text": demo_text[:500]})
            out["emergency_lifecycle_state"] = state.get("emergency_lifecycle_state", "INCIDENT_REPORTED")
            out["conversation"] = self._build_conv_state(session, False)
            out["conversation_engine"] = {
                "engine": "demo_script", "provider": "demo", "status": "ok", "response_source": "demo_script",
                "next_question_applied": False, "llm_question_applied": None, "evon_question_applied": None,
                "diagnostics": {},
            }
            session.last_engine = "demo_script"
            out["persistence"] = self._persist(session, [])
            state["last_turn_response"] = copy.deepcopy(out)
            return out

        all_caller_texts = [m.get("text", "") for m in log if m.get("role") == "caller"]
        update_session_priority(session, all_caller_texts, facts=state.get("facts"))

        deterministic_utterance = (out.get("next_utterance") or "").strip()
        first_aid_lines = self._first_aid_lines(session)
        critical_override, override_reason = is_critical_override(
            session, deterministic_utterance, first_aid_lines=first_aid_lines
        )

        # Blocking gate: while GPS reverse-geocoded address awaits caller confirmation, do not advance conversation or confirm services
        if (
            cleaned_caller
            and getattr(session, "_location_gate_handled_turn", None) == getattr(session, "turn", None)
            and override_reason not in ("call_ended", "human_takeover")
        ):
            critical_override = True
            override_reason = "location_confirmation_gate"
            if hasattr(session, "output"):
                refreshed = session.output(deterministic_utterance)
                for k in ("location", "services", "recommended_services", "declined_services", "risk_level", "situation", "incident", "awaiting"):
                    if k in refreshed:
                        out[k] = refreshed[k]
        elif (
            cleaned_caller
            and getattr(session, "awaiting", None) == "awaiting_location_confirmation"
            and override_reason not in ("call_ended", "human_takeover")
        ):
            loc_confirm_reply = resolve_location_confirmation_reply(
                session,
                cleaned_caller,
                state=state,
                lang=getattr(session, "lang", "en"),
            )
            if loc_confirm_reply:
                deterministic_utterance = loc_confirm_reply
                critical_override = True
                override_reason = "location_confirmation_gate"
                if hasattr(session, "output"):
                    refreshed = session.output(deterministic_utterance)
                    for k in ("location", "services", "recommended_services", "declined_services", "risk_level", "situation", "incident", "awaiting"):
                        if k in refreshed:
                            out[k] = refreshed[k]

        # Preserve deterministic confirmation/decline when caller just answered service_confirmation
        prev_pq_topic = str(((state.get("pending_question") or {}).get("topic") or "")).strip().lower()
        low_clean = cleaned_caller.lower()
        if (
            not critical_override
            and prev_pq_topic in ("service_confirmation", "confirm_service")
            and not _SERVICE_INQUIRY_RE.search(low_clean)
            and (
                any(w in re.findall(r"[a-zA-Z\u0900-\u097F\u0C80-\u0CFF']+", low_clean) for w in _CONFIRM_WORDS)
                or bool(_SERVICE_NEG_RE.search(low_clean))
            )
            and any(ph in deterministic_utterance.lower() for ph in ("recorded in Raksha", "requested", "will not arrange", "not want that service"))
        ):
            critical_override = True
            override_reason = "service_confirmation_reply"
            state["pending_question"] = None
        elif (
            not critical_override
            and cleaned_caller
            and getattr(session, "services", None)
            and not detect_eta_query(cleaned_caller)
        ):
            ctx_ack = detect_polite_ack_or_urgent_followup(session, cleaned_caller, getattr(session, "lang", "en"))
            if ctx_ack:
                deterministic_utterance = ctx_ack
                critical_override = True
                override_reason = "contextual_followup_preserve"

        # Consent-based location prompt flag when caller does not know their location
        loc_known = bool(getattr(session, "gps", None) or getattr(session, "spoken_loc", None))
        gps_denied = bool(
            getattr(session, "gps_denied", False)
            or getattr(session, "gps_status", "") == "denied"
            or "gps_denied" in (getattr(session, "flags", set()) or set())
        )
        ask_loc_consent = (
            cleaned_caller
            and not loc_known
            and not gps_denied
            and getattr(session, "awaiting", None) != "awaiting_location_confirmation"
            and detect_location_unknown_statement(cleaned_caller)
        )
        if ask_loc_consent:
            out["request_location_consent"] = True

        # Raksha's own pending question owns short yes/no answers and status questions: answered from
        # persisted state, with no LLM call, so one answer always has one outcome.
        if (
            cleaned_caller
            and not critical_override
            and not getattr(session, "ended", False)
            and override_reason not in ("call_ended", "human_takeover", "first_aid_guidance", "location_confirmation_gate")
        ):
            pending_out = answer_pending(session, state, cleaned_caller, style)
            if pending_out is not None:
                deterministic_utterance = pending_out["reply"]
                critical_override = True
                override_reason = "pending_answer"
                if pending_out.get("request_location_consent"):
                    state["emergency_lifecycle_state"] = "LOCATION_PENDING" if getattr(session, "services", None) else state.get("emergency_lifecycle_state")
                    out["request_location_consent"] = True
                if pending_out.get("prompt_share_location_button"):
                    out["prompt_share_location_button"] = True
                if hasattr(session, "output"):
                    refreshed = session.output(deterministic_utterance)
                    for k in ("location", "services", "recommended_services", "risk_level", "situation", "incident", "awaiting"):
                        if k in refreshed:
                            out[k] = refreshed[k]

        # Deterministic ETA & dispatch-status handling (never invent an ETA)
        if (
            cleaned_caller
            and override_reason not in (
                "call_ended",
                "human_takeover",
                "first_aid_guidance",
                "location_confirmation_gate",
                "service_confirmation_reply",
                "pending_answer",
            )
            and detect_eta_query(cleaned_caller)
        ):
            deterministic_utterance = build_eta_response(session, getattr(session, "lang", "en"))
            critical_override = True
            override_reason = "eta_simulation_notice"
        # Caller replies to previous location consent request ("May I access your location?" -> "Yes, you can access my location." / "No")
        # or repeats affirmative/negative while Share My Location button is awaited
        elif (
            not critical_override
            and (
                ((state.get("pending_question") or {}).get("topic") in ("location_consent", "browser_gps_share"))
                or getattr(session, "awaiting", None) in ("location_consent", "browser_gps_share")
            )
            and not loc_known
            and not gps_denied
            and override_reason not in ("call_ended", "human_takeover", "first_aid_guidance")
            and not getattr(session, "_loc_ok", False)
            and detect_location_consent_reply(cleaned_caller) in ("allow", "deny")
        ):
            lang_code = getattr(session, "lang", "en")
            is_denial = detect_location_consent_reply(cleaned_caller) == "deny"
            if hasattr(session, "counters"):
                session.counters["unclear"] = 0
            if is_denial:
                if hasattr(session, "set_gps_denied"):
                    session.set_gps_denied()
                session.awaiting = "landmark"
                if lang_code == "hi":
                    deterministic_utterance = "कोई बात नहीं, मैं आपके फ़ोन की लोकेशन का उपयोग नहीं करूँगा। कृपया आस-पास का कोई लैंडमार्क, सड़क का नाम बताएं या मैन्युअल रूप से पता दर्ज करें।"
                elif lang_code == "kn":
                    deterministic_utterance = "ಪರವಾಗಿಲ್ಲ, ನಾನು ನಿಮ್ಮ ಫೋನ್‌ನ ಸ್ಥಳವನ್ನು ಬಳಸುವುದಿಲ್ಲ. ದಯವಿಟ್ಟು ಹತ್ತಿರದ ಹೆಗ್ಗುರುತು, ರಸ್ತೆಯ ಹೆಸರು ತಿಳಿಸಿ ಅಥವಾ ವಿಳಾಸವನ್ನು ಟೈಪ್ ಮಾಡಿ."
                else:
                    deterministic_utterance = "No problem, I will not access your phone's location. Please tell me a nearby landmark, street name, or type your address manually."
                state["pending_question"] = {"topic": "manual_location", "text": deterministic_utterance}
                override_reason = "location_consent_declined"
            else:
                session.awaiting = "browser_gps_share"
                if lang_code == "hi":
                    deterministic_utterance = "कृपया अपने ब्राउज़र से वर्तमान लोकेशन साझा करने की अनुमति देने के लिए 'Share My Location' चुनें।"
                elif lang_code == "kn":
                    deterministic_utterance = "ನಿಮ್ಮ ಬ್ರೌಸರ್‌ನಿಂದ ಪ್ರಸ್ತುತ ಸ್ಥಳವನ್ನು ಹಂಚಿಕೊಳ್ಳಲು ದಯವಿಟ್ಟು 'Share My Location' ಆಯ್ಕೆಮಾಡಿ."
                else:
                    deterministic_utterance = "Please select Share My Location to allow your browser to provide your current location."
                if getattr(session, "mode", None) == "voice":
                    deterministic_utterance = reply_t("getting_location", style)
                state["pending_question"] = {"topic": "browser_gps_share", "text": deterministic_utterance}
                override_reason = "location_consent_prompt_button"
                out["request_location_consent"] = True
                out["prompt_share_location_button"] = True
            critical_override = True

        # Caller states they do not know their location -> ask permission for device location
        elif (
            ask_loc_consent
            and override_reason not in ("call_ended", "human_takeover", "first_aid_guidance", "pending_answer")
        ):
            lang_code = getattr(session, "lang", "en")
            if lang_code == "hi":
                deterministic_utterance = "कोई बात नहीं। मैं यह पता लगाने के लिए आपके फ़ोन की लोकेशन का उपयोग कर सकता हूँ कि आप कहाँ हैं। क्या मुझे आपकी लोकेशन देखने की अनुमति है?"
            elif lang_code == "kn":
                deterministic_utterance = "ಪರವಾಗಿಲ್ಲ. ನೀವು ಎಲ್ಲಿದ್ದೀರಿ ಎಂದು ತಿಳಿಯಲು ನಾನು ನಿಮ್ಮ ಫೋನ್‌ನ ಸ್ಥಳವನ್ನು ಬಳಸಬಹುದು. ನಾನು ನಿಮ್ಮ ಸ್ಥಳವನ್ನು ಪ್ರವೇಶಿಸಬಹುದೇ?"
            else:
                deterministic_utterance = "That's okay. I can use your phone's location to identify where you are. May I access your location?"
            if hasattr(session, "counters"):
                session.counters["unclear"] = 0
            session.awaiting = "location_consent"
            state["pending_question"] = {"topic": "location_consent", "text": deterministic_utterance}
            critical_override = True
            override_reason = "location_consent_request"
            out["request_location_consent"] = True
        # Suspected heart attack / acute cardiac emergency
        elif (
            cleaned_caller
            and override_reason not in ("call_ended", "human_takeover", "first_aid_guidance", "mental_health")
            and detect_heart_attack_context(cleaned_caller)
            and not loc_known
        ):
            deterministic_utterance = build_heart_attack_guidance(session, getattr(session, "lang", "en"))
            critical_override = True
            override_reason = "heart_attack_guidance"
            if not loc_known and not gps_denied:
                out["request_location_consent"] = True
            if hasattr(session, "output"):
                refreshed = session.output(deterministic_utterance)
                for k in ("location", "services", "recommended_services", "risk_level", "situation", "incident"):
                    if k in refreshed:
                        out[k] = refreshed[k]
        # Cardiac emergency progression when location is known and follow-up answers are received
        elif (
            cleaned_caller
            and loc_known
            and not (getattr(session, "first_aid", None) and session.first_aid[0] == "cpr")
            and not (first_aid_lines and any(ln and ln in deterministic_utterance for ln in first_aid_lines))
            and (
                detect_heart_attack_context(cleaned_caller)
                or bool((getattr(session, "symptoms_data", {}) or {}).get("chest_pain"))
                or any("chest" in str(s).lower() for s in getattr(session, "symptoms", []))
                or "cardiac_symptoms" in state.get("asked_topics", [])
            )
            and (2 in (getattr(session, "services", {}) or {}) or 2 in (getattr(session, "recommended_services", {}) or {}) or any("chest" in str(s).lower() for s in getattr(session, "symptoms", [])))
            and override_reason not in ("call_ended", "human_takeover", "first_aid_guidance", "mental_health", "eta_simulation_notice")
            and (
                getattr(session, "symptoms_data", {})
                or "cardiac_symptoms" in state.get("asked_topics", [])
                or any(t in state.get("answered_topics", []) for t in ("cardiac_symptoms", "breathlessness", "sweating", "radiating_pain"))
            )
        ):
            # If the deterministic utterance already acknowledged recording the address/location on this turn,
            # preserve that acknowledgement and register cardiac_symptoms as asked.
            if any(ph in deterministic_utterance.lower() for ph in ("recorded your address", "recorded the location", "दर्ज कर लिया", "ದಾಖಲಿಸಿಕೊಂಡಿದ್ದೇನೆ", "ದಾಖಲಿಸಿದ್ದೇನೆ")):
                state["pending_question"] = {"topic": "cardiac_symptoms", "text": deterministic_utterance}
                if "cardiac_symptoms" not in state.get("asked_topics", []):
                    state.setdefault("asked_topics", []).append("cardiac_symptoms")
            else:
                from safety.safety_controller import build_cardiac_followup_guidance
                guidance, nq = build_cardiac_followup_guidance(session, cleaned_caller, getattr(session, "lang", "en"), state=state)
                if guidance:
                    deterministic_utterance = guidance
                    critical_override = True
                    override_reason = "cardiac_triage_guidance"
                    if nq and nq.get("topic"):
                        state["pending_question"] = nq
                        if nq["topic"] not in state["asked_topics"]:
                            state["asked_topics"].append(nq["topic"])
                    if hasattr(session, "output"):
                        refreshed = session.output(deterministic_utterance)
                        for k in ("location", "services", "recommended_services", "risk_level", "situation", "incident"):
                            if k in refreshed:
                                out[k] = refreshed[k]
        # Gas leak / potential explosion
        elif (
            cleaned_caller
            and override_reason not in ("call_ended", "human_takeover", "first_aid_guidance", "mental_health")
            and detect_gas_leak_context(cleaned_caller)
        ):
            deterministic_utterance = build_gas_leak_guidance(session, getattr(session, "lang", "en"))
            critical_override = True
            override_reason = "gas_leak_guidance"
            if not loc_known and not gps_denied:
                out["request_location_consent"] = True
            if hasattr(session, "output"):
                refreshed = session.output(deterministic_utterance)
                for k in ("location", "services", "recommended_services", "risk_level", "situation", "incident"):
                    if k in refreshed:
                        out[k] = refreshed[k]
        # Concise, safe intruder / personal-threat guidance (never suggest weapons or confrontation)
        elif (
            cleaned_caller
            and override_reason not in ("call_ended", "human_takeover", "first_aid_guidance", "mental_health")
            and detect_intruder_context(session, cleaned_caller)
        ):
            guidance = build_intruder_guidance(session, cleaned_caller, getattr(session, "lang", "en"))
            notices = [n for n in self._new_service_notices(session) if n and n not in guidance]
            deterministic_utterance = " ".join(notices + [guidance]).strip() if notices else guidance
            critical_override = True
            override_reason = "intruder_safety_guidance"
            if hasattr(session, "output"):
                refreshed = session.output(deterministic_utterance)
                for k in ("location", "services", "recommended_services", "risk_level", "situation", "incident"):
                    if k in refreshed:
                        out[k] = refreshed[k]

        # After a request is booked, the caller's words get knowledge-base guidance (pain, bleeding, threat,
        # fire, fever). This is grounded in the official PDF sections and never repeats a line verbatim.
        life_now = state.get("emergency_lifecycle_state")
        if (
            cleaned_caller
            and not critical_override
            and (life_now == "WAITING_FOR_HELP" or getattr(session, "services", None))
            and not getattr(session, "ended", False)
        ):
            guidance = support_guidance(cleaned_caller, style, state)
            if guidance:
                deterministic_utterance = guidance
                critical_override = True
                override_reason = "support_guidance"

        provider_name = self._provider_name()
        advice: Optional[Dict[str, Any]] = None
        llm_status = "no_caller_text"
        diagnostics: Dict[str, Any] = {}

        if not critical_override and cleaned_caller:
            client = self._get_client()
            if client is None:
                llm_status = "llm_not_deployed"
            else:
                health = self._health()
                if health.get("status") != "ok":
                    pfx = "evon_unavailable" if getattr(self, "_provider_name", lambda: "")() == "evon" else "llm_unavailable"
                    llm_status = f"{pfx}:{health.get('status')}"
                else:
                    brief_state = self._build_conv_state(session, True)
                    # Context-enriched query for knowledge retrieval (preserves previous symptoms/injuries)
                    context_query = normalized_caller or cleaned_caller
                    facts = state.get("facts", {}) if isinstance(state, dict) else {}
                    extra_terms: List[str] = []
                    for k in ("symptoms", "injuries", "threats"):
                        for val in (facts.get(k, []) or []):
                            if val and str(val).lower() not in context_query.lower():
                                extra_terms.append(str(val))
                    if extra_terms:
                        context_query = f"{cleaned_caller} {' '.join(extra_terms[:4])}"
                    reference = self._retrieve_kb(context_query, session.incident_category())
                    advice, llm_status, diagnostics = invoke_groq_conversation(
                        client=client,
                        session=session,
                        caller_text=cleaned_caller,
                        state=state,
                        incident_summary=brief_state,
                        reference=reference,
                        speech_violations_fn=self._speech_violations,
                    )

        if advice is not None:
            session.evon_extracted = advice["extracted"]
            apply_validated_extractions(session, state, advice["extracted"], geo_mod=self._geo)
            apply_service_decisions(session, state, advice, cleaned_caller)
            # Keep session.awaiting aligned with the validated next_question topic
            nq_cur = advice.get("next_question") or {}
            nq_cur_topic = (nq_cur.get("topic") or "").strip().lower() if isinstance(nq_cur, dict) else ""
            if nq_cur_topic in ("service_confirmation", "confirm_service") and getattr(session, "recommended_services", None):
                session.awaiting = "service_confirmation"
            elif nq_cur_topic in ("injury_check", "symptom_followup", "distress_check", "location_context", "cardiac_symptoms"):
                if getattr(session, "awaiting", None) in ("service_confirmation", None, ""):
                    session.awaiting = nq_cur_topic
            # Guard against indoor-shelter suggestions when caller explicitly clarified they are outdoors
            resp_txt = str(advice.get("response") or "")
            if (state.get("facts") or {}).get("location_context") == "outdoors" and re.search(
                r"\b(lock\s+the\s+door|locked\s+room|hide\s+in(?:side)?|stay\s+inside|concealed\s+room)\b", resp_txt, re.I
            ):
                advice["response"] = (
                    "Understood—you're outside on the street, not indoors. Do not worry. Keep moving toward a well-lit public space, "
                    "open shop, or people nearby, and let me know if you want police assistance or can share a landmark."
                )
            elif not (getattr(session, "services", {}) or {}) and re.search(
                r"\b(?:ambulance|police|fire\s*(?:brigade|service|truck)?)[^.?!]{0,45}\b(?:dispatched|on\s+the\s+way|on\s+its\s+way|has\s+been\s+requested|requested)\b",
                resp_txt,
                re.I,
            ):
                cleaned_resp = re.sub(
                    r"[^.?!]*(?:ambulance|police|fire)[^.?!]*(?:dispatched|on\s+the\s+way|on\s+its\s+way|requested)[^.?!]*[.?!]?",
                    "",
                    resp_txt,
                    flags=re.I,
                ).strip()
                advice["response"] = cleaned_resp or deterministic_utterance
            # Guard against resetting the welcome greeting or false dispatch phrasing on established calls
            if getattr(session, "turn", 0) > 1 and (
                re.search(r"\b(?:hello\.?\s*tell\s+me\s+what\s+is\s+happening|sending\s+help\s+right\s+away)\b", str(advice.get("response") or ""), re.I)
            ):
                ctx_reply = detect_polite_ack_or_urgent_followup(session, cleaned_caller, getattr(session, "lang", "en"))
                if ctx_reply:
                    advice["response"] = ctx_reply
            mark_topics_answered(state, advice.get("answered_topics") or [])
            update_session_priority(session, all_caller_texts, facts=state.get("facts"))
            # Refresh out location/services/incident with validated extracted facts.
            if hasattr(session, "output"):
                refreshed = session.output(deterministic_utterance)
                for k in ("location", "services", "recommended_services", "risk_level", "situation", "incident", "awaiting"):
                    if k in refreshed:
                        out[k] = refreshed[k]

        prio_info = update_session_priority(session, all_caller_texts, facts=state.get("facts"))
        out["priority_level"] = prio_info["priority_level"]
        out["priority_label"] = prio_info["priority_label"]
        out["priority_reason"] = prio_info["priority_reason"]
        out["priority_updated_at"] = getattr(session, "priority_updated_at", None)

        if advice is not None and advice.get("end_session") and not critical_override and not getattr(session, "ended", False):
            end_out = session.end("caller_hangup")
            for k in ("ended", "location", "services", "recommended_services", "risk_level", "incident"):
                if k in end_out:
                    out[k] = end_out[k]

        new_notices = self._new_service_notices(session) if not critical_override else []
        confirmed_services = sorted((getattr(session, "services", {}) or {}).keys())
        composed = compose_response(
            deterministic_utterance=deterministic_utterance,
            advice=advice,
            critical_override=critical_override,
            override_reason=override_reason,
            llm_status=llm_status,
            provider_name=provider_name,
            new_service_notices=new_notices,
            confirmed_services=confirmed_services,
        )

        final_utterance = composed["final_utterance"]
        if not critical_override and composed.get("response_source") != "llm" and cleaned_caller:
            ctx_fallback = detect_polite_ack_or_urgent_followup(session, cleaned_caller, getattr(session, "lang", "en"))
            if ctx_fallback and not new_notices:
                final_utterance = ctx_fallback
                composed["final_utterance"] = final_utterance
                composed["conversation_reply"] = final_utterance
        evon_q_applied = None
        if provider_name == "evon" and advice is not None:
            nq = advice.get("next_question")
            topic = None
            if isinstance(nq, dict):
                topic = nq.get("topic")
            elif isinstance(nq, str):
                topic = nq.strip()

            asked_topics = set(state.get("asked_topics", [])) | {q["key"] for q in getattr(session, "questions_asked", [])}
            if topic and topic not in asked_topics:
                try:
                    import raksha_app
                    q_line = raksha_app.scripts.line(topic, getattr(session, "lang", "en"))
                    final_utterance = f"{deterministic_utterance} {q_line}".strip() if deterministic_utterance else q_line
                    evon_q_applied = topic
                    session.__dict__.setdefault("questions_asked", []).append({"turn": session.turn, "key": topic})
                    if topic not in state["asked_topics"]:
                        state["asked_topics"].append(topic)
                except Exception:
                    evon_q_applied = None
            else:
                evon_q_applied = None

            composed["engine"] = "evon"
            composed["provider"] = "evon"
            composed["status"] = "ok"
            composed["response_source"] = "llm"
            composed["next_question_applied"] = bool(evon_q_applied)
            composed["final_utterance"] = final_utterance

        def _sanitize_caller_reply(text: str) -> str:
            """Remove internal prototype/simulation/dashboard wording from caller-facing replies."""
            s = str(text or "").strip()
            if not s:
                return s
            replacements = (
                ("The police service request has been recorded in Raksha.", "Understood. I have recorded your request for police assistance."),
                ("The ambulance service request has been recorded in Raksha.", "Understood. I have recorded your request for an ambulance."),
                ("The fire service request has been recorded in Raksha.", "Understood. I have recorded your request for fire assistance."),
                ("The responder dashboard now shows the request.", ""),
                ("in Raksha.", "."),
                ("in Raksha", ""),
                ("Police assistance will be arranged.", ""),
            )
            for old, new in replacements:
                s = s.replace(old, new)
            s = re.sub(r"\s{2,}", " ", s).strip()
            s = re.sub(r"\s+\.", ".", s)
            return s


        out["deterministic_utterance"] = deterministic_utterance
        out["next_utterance"] = final_utterance
        raw_conv_reply = composed["conversation_reply"] or final_utterance
        sanitized_reply = _sanitize_caller_reply(raw_conv_reply)
        is_medical_ctx = (
            state.get("facts", {}).get("incident_type") == "medical"
            or bool(getattr(session, "symptoms", None))
            or any((r.get("extension") == 2 if isinstance(r, dict) else r == 2) for r in (getattr(session, "recommended_services", None) or []))
            or any((s.get("extension") == 2 if isinstance(s, dict) else s == 2) for s in (getattr(session, "services", None) or []))
        )
        if is_medical_ctx and not state.get("facts", {}).get("incident_type"):
            state.setdefault("facts", {})["incident_type"] = "medical"
        if (
            is_medical_ctx
            and "is anyone hurt, is there a fire, or are you in danger from someone?" in sanitized_reply.lower()
        ):
            sanitized_reply = reply_t("ask_medical_detail", style)
            final_utterance = sanitized_reply
            out["next_utterance"] = final_utterance
        loc_info = out.get("location") or {}
        loc_state = str(loc_info.get("location_state") or "")
        has_resolved_loc = bool(
            loc_state in ("CONFIRMED_GPS", "MANUAL_RESOLVED")
            or (loc_info.get("confirmed") and loc_info.get("lat") is not None)
            or (getattr(session, "gps", None) is not None and getattr(session, "awaiting", None) != "awaiting_location_confirmation")
        )
        # Replies answered from state (pending_answer) keep their reply and pending question:
        # the legacy lifecycle rules below must not rewrite them.
        if override_reason not in ("pending_answer", "support_guidance", "eta_simulation_notice"):
            # Explicit 10-state emergency lifecycle & WAITING_FOR_HELP / duplicate-response protection
            low_caller = (cleaned_caller or "").lower().strip()
            loc_info = out.get("location") or {}
            loc_state = str(loc_info.get("location_state") or "")
            # Vague phrases like "near my house" must never count as a resolved location
            if any(v in low_caller for v in ("near my house", "near home", "around here", "somewhere near")):
                has_resolved_loc = False
                if isinstance(loc_info, dict):
                    loc_info["location_state"] = "MANUAL_NEEDS_CLARIFICATION"
            cur_life = state.get("emergency_lifecycle_state") or "INCIDENT_REPORTED"
            svc_names = [
                (str(s.get("name") or s.get("service") or "").lower() if isinstance(s, dict) else ("police" if s == 1 else "ambulance" if s == 2 else "fire" if s == 3 else ""))
                for s in (confirmed_services or [])
            ]
            primary_svc = "police" if any("police" in n for n in svc_names) else ("fire" if any("fire" in n for n in svc_names) else ("ambulance" if svc_names else ""))
            svc_label = "police assistance" if primary_svc == "police" else ("fire assistance" if primary_svc == "fire" else "ambulance")
            resp_ack = bool(getattr(session, "responder_acknowledged", False) or state.get("responder_acknowledged"))

            has_new_service_this_turn = bool(getattr(session, "_new", None))
            is_symptom_answer = any(
                w in low_caller for w in ("sweating", "breathless", "chest pain", "fever", "dizzy", "bleeding")
            )
            is_explicit_service_confirm = any(
                w in low_caller for w in ("yes", "confirm", "police", "ambulance", "fire", "हाँ", "ಹೌದು", "haan", "houdu", "zarurat", "chahiye", "beku")
            )

            if cur_life == "WAITING_FOR_HELP" and not has_new_service_this_turn:
                pq = state.get("pending_question") or {}
                pq_type = pq.get("type") if isinstance(pq, dict) else None
                if any(p in low_caller for p in ("close", "end session", "resolved", "everything is fine")) or (
                    low_caller in ("no", "nope", "nothing", "nah", "नहीं", "ಇಲ್ಲ")
                ):
                    state["emergency_lifecycle_state"] = "INCIDENT_CLOSED"
                    state["pending_question"] = None
                    out["session_closed"] = True
                    if resp_ack:
                        sanitized_reply = f"Your {svc_label} request has been acknowledged on the responder dashboard. For real help, follow the emergency notice on your screen. Take care."
                    else:
                        sanitized_reply = f"Your {svc_label} request has been recorded. Please stay where you are, stay safe and be patient. Take care."
                elif pq_type == "anything_else" and low_caller in ("yes", "yeah", "yep", "हाँ", "ಹೌದು"):
                    state["pending_question"] = None
                    sanitized_reply = reply_t("support_reask", style)
                elif any(p in low_caller for p in ("reached a safe place", "i am safe", "safe now", "help arrived", "police arrived", "ambulance arrived")):
                    state["emergency_lifecycle_state"] = "INCIDENT_RESOLVED"
                    state["pending_question"] = {"type": "anything_else", "topic": "anything_else"}
                    sanitized_reply = reply_t("gate_thanks_safe", style)
                elif any(w in low_caller for w in ("where", "when", "sending", "arrive", "coming", "eta", "status", "how long")):
                    loc_desc = loc_info.get("label") if has_resolved_loc and loc_info.get("label") else "your location (share a landmark or tap ALLOW LOCATION)"
                    status_key = "status_acknowledged" if resp_ack else "status_recorded"
                    sanitized_reply = reply_t(status_key, style, service=primary_svc or "emergency", loc=loc_desc) + " " + reply_t("anything_else", style)
                    state["pending_question"] = {"type": "anything_else", "topic": "anything_else"}
                elif any(w in low_caller for w in ("bleeding", "worse", "unconscious", "intruder", "fire", "weapon", "danger", "pain")):
                    state["emergency_lifecycle_state"] = "TRIAGE_IN_PROGRESS"
                    state["handoff_done"] = False
                else:
                    # Varied non-repeating acknowledgement for greetings, gibberish, or short inputs
                    gibberish_count = int(state.get("waiting_gibberish_count") or 0) + 1
                    state["waiting_gibberish_count"] = gibberish_count
                    if gibberish_count >= 3 and gibberish_count % 3 == 0:
                        sanitized_reply = "Are you okay? Tap YES if you still need help, NO if you're fine."
                    else:
                        sanitized_reply = reply_t("support_reask", style)
                        state["pending_question"] = {"type": "anything_else", "topic": "anything_else"}
                final_utterance = sanitized_reply
                out["next_utterance"] = final_utterance
            elif cur_life == "INCIDENT_RESOLVED":
                if any(p in low_caller for p in ("yes", "close", "end", "ok", "no")):
                    state["emergency_lifecycle_state"] = "INCIDENT_CLOSED"
                    out["session_closed"] = True
                    sanitized_reply = "Understood. This incident is now closed. Stay safe."
                    final_utterance = sanitized_reply
                    out["next_utterance"] = final_utterance
            elif (
                confirmed_services
                and (has_resolved_loc or state.get("location_skipped"))
                and not state.get("handoff_done")
                and not is_symptom_answer
                and (is_explicit_service_confirm or (override_reason != "intruder_safety_guidance" and getattr(session, "turn", 0) >= 2))
            ):
                state["handoff_done"] = True
                state["emergency_lifecycle_state"] = "WAITING_FOR_HELP"
                state["pending_question"] = {"type": "anything_else", "topic": "anything_else"}
                if has_resolved_loc:
                    sanitized_reply = reply_t("handoff_with_loc", style, service=primary_svc or "emergency")
                else:
                    sanitized_reply = reply_t("handoff_no_loc", style, service=primary_svc or "emergency")
                final_utterance = sanitized_reply
                out["next_utterance"] = final_utterance
            elif confirmed_services and not has_resolved_loc and not state.get("location_skipped"):
                state["emergency_lifecycle_state"] = "LOCATION_PENDING"
                _ps = state.get("pending_script")
                _pq_type = (state.get("pending_question") or {}).get("type") if isinstance(state.get("pending_question"), dict) else None
                if state.get("gps_consent_asked") and low_caller in ("yes", "haan", "हाँ", "ಹೌದು", "houdu", "ok"):
                    out["request_location_consent"] = True
                    _yc = state.get("gps_consent_yes_count", 0) + 1
                    state["gps_consent_yes_count"] = _yc
                    if _yc >= 2:
                        out["highlight_allow_location"] = True
                    if _ps == "hinglish":
                        sanitized_reply = (
                            "Neeche chamakte ALLOW LOCATION button ko dabayein ya apna address likhein."
                            if _yc >= 2 else
                            "Kripya screen par ALLOW LOCATION dabayein ya apna address/landmark likhein."
                        )
                    elif _ps == "hi":
                        sanitized_reply = "कृपया स्क्रीन पर ALLOW LOCATION दबाएँ या अपना पता/लैंडमार्क लिखें।"
                    elif _ps == "kn":
                        sanitized_reply = "ದಯವಿಟ್ಟು ಪರದೆಯ ಮೇಲೆ ALLOW LOCATION ಒತ್ತಿ ಅಥವಾ ನಿಮ್ಮ ವಿಳಾಸ/ಲ್ಯಾಂಡ್‌ಮಾರ್ಕ್ ಬರೆಯಿರಿ."
                    elif _ps == "kanglish":
                        sanitized_reply = "Dayavittu screen mele ALLOW LOCATION otti athava nimma address/landmark bareyiri."
                    else:
                        sanitized_reply = (
                            "Tap the highlighted ALLOW LOCATION button below, or type your street/landmark."
                            if _yc >= 2 else
                            "Please tap ALLOW LOCATION on the screen or type your address or landmark."
                        )
                    final_utterance = sanitized_reply
                    out["next_utterance"] = final_utterance
                elif state.get("gps_consent_asked") and cleaned_caller and "[silence]" not in low_caller and low_caller not in ("no", "nahi", "illa", "नहीं", "ಇಲ್ಲ") and looks_like_address(cleaned_caller):
                    loc_res = session.update_location(manual_label=cleaned_caller)
                    if isinstance(loc_res, dict) and loc_res.get("location"):
                        out["location"] = loc_res["location"]
                    state["emergency_lifecycle_state"] = "WAITING_FOR_HELP"
                    state["handoff_done"] = True
                    _svc_for_booking = primary_svc or "emergency"
                    sanitized_reply = reply_t("handoff_booked", style, service=_svc_for_booking, loc=cleaned_caller)
                    final_utterance = sanitized_reply
                    out["next_utterance"] = final_utterance
                elif (is_explicit_service_confirm or (not critical_override and "service request has been recorded" in sanitized_reply.lower())):
                    state["gps_consent_asked"] = True
                    state["pending_question"] = {"type": "gps_consent", "topic": "gps_consent"}
                    out["request_location_consent"] = True
                    if _ps == "hinglish":
                        sanitized_reply = "Kya Raksha aapki sahayata ke liye aapka current location le sakta hai?"
                    elif _ps == "hi":
                        sanitized_reply = "क्या रक्शा आपकी सहायता के लिए आपका वर्तमान स्थान (लोकेशन) प्राप्त कर सकता है?"
                    elif _ps == "kn":
                        sanitized_reply = "ನಿಮ್ಮ ಸಹಾಯ ವಿನಂತಿಗಾಗಿ ರಕ್ಷಾ ನಿಮ್ಮ ಪ್ರಸ್ತುತ ಸ್ಥಳವನ್ನು ಪಡೆಯಬಹುದೇ?"
                    else:
                        sanitized_reply = "May Raksha access your current location to include it with your assistance request?"
                    final_utterance = sanitized_reply
                    out["next_utterance"] = final_utterance
            elif getattr(session, "recommended_services", None):
                state["emergency_lifecycle_state"] = "SERVICE_CONFIRMATION_PENDING"
            elif state.get("facts", {}).get("incident_type") or getattr(session, "symptoms", None):
                state["emergency_lifecycle_state"] = "TRIAGE_IN_PROGRESS"

            # Duplicate-response protection for repeated intruder/hiding instruction
            prev_bot_msgs = [m.get("text", "") for m in log if m.get("role") == "raksha"]
            if prev_bot_msgs and sanitized_reply and sanitized_reply.strip() == prev_bot_msgs[-1].strip():
                low_rep = sanitized_reply.lower()
                if "stay locked" in low_rep or "leave quietly" in low_rep:
                    sanitized_reply = reply_t("ask_location", style)
                    final_utterance = sanitized_reply
                    out["next_utterance"] = final_utterance

            # Deterministic emergency fallback when Groq is unavailable and clear emergency keywords are present
            _active_inc_type = state.get("facts", {}).get("incident_type") or getattr(session, "incident_type", None)
            _active_svc = out.get("service_needed") or getattr(session, "service_needed", None)
            if (
                not _active_inc_type
                and not _active_svc
                and any(kw in low_caller for kw in ("mere ghar", "ghar me koi", "madad ki zarurat", "koi ghus", "bachao", "darr lag", "nanna mane", "manege yaaro", "sahaya beku", "bhaya", "मदद", "घर में कोई", "बचाओ", "ಮನೆಗೆ", "ಸಹಾಯ", "ಯಾರೋ"))
            ):
                state.setdefault("facts", {})["incident_type"] = "danger"
                state["emergency_lifecycle_state"] = "TRIAGE_IN_PROGRESS"
                state["awaiting_police_confirm"] = True
                if any(0x0C80 <= ord(ch) <= 0x0CFF for ch in (cleaned_caller or "")):
                    state["pending_script"] = "kn"
                    sanitized_reply = "ದಯವಿಟ್ಟು ಸುರಕ್ಷಿತ ಮತ್ತು ಬಾಗಿಲು ಹಾಕಿದ ಕೋಣೆಯಲ್ಲಿರಿ. ಒಳನುಗ್ಗಿದವರನ್ನು ಎದುರಿಸಬೇಡಿ. ಪೊಲೀಸ್ ಸಹಾಯವನ್ನು ವಿನಂತಿಸಲೇ? ದೃಢೀಕರಿಸಿ."
                elif any(kw in low_caller for kw in ("nanna mane", "manege yaaro", "sahaya beku", "bhaya")):
                    state["pending_script"] = "kanglish"
                    sanitized_reply = "Dayavittu surakshita mattu baagilu haakida koneyalliri. Olanuggidavarannu edurisabedi. Police sahayavannu vinantisale? Drudhikarisi."
                elif any(0x0900 <= ord(ch) <= 0x097F for ch in (cleaned_caller or "")):
                    state["pending_script"] = "hi"
                    sanitized_reply = "कृपया सुरक्षित और बंद कमरे में रहें। किसी का सामना न करें। क्या मैं पुलिस सहायता का अनुरोध करूँ? कृपया पुष्टि करें।"
                else:
                    state["pending_script"] = "hinglish"
                    sanitized_reply = "Kripya surakshit aur band kamre mein rahein. Kisi ka saamna na karein. Kya main police sahayata ka anurodh karun? Kripya pushti karein."
                final_utterance = sanitized_reply
                out["next_utterance"] = final_utterance
            elif not _active_inc_type and not _active_svc and any(
                kw in low_caller for kw in ("accident", "broke my", "broken", "injured", "injury", "bleeding", "unconscious", "breathing", "chest pain", "dard", "chot", "khoon", "behosh", "दर्द", "चोट", "खून", "ಅಪಘಾತ", "ರಕ್ತ", "ನೋವು")
            ):
                state.setdefault("facts", {})["incident_type"] = "medical"
                state["emergency_lifecycle_state"] = "TRIAGE_IN_PROGRESS"
                if not state.get("scene_safety_asked"):
                    state["scene_safety_asked"] = True
                    sanitized_reply = reply_t("scene_question", style)
                else:
                    sanitized_reply = reply_t("ask_service_confirm", style, service="ambulance")
                    state["pending_service_ext"] = 2
                final_utterance = sanitized_reply
                out["next_utterance"] = final_utterance

            # Fire-context guard: never reset an active fire conversation to the generic category question
            is_fire_ctx = (
                state.get("facts", {}).get("incident_type") == "fire"
                or any(r == 3 or (isinstance(r, dict) and r.get("extension") == 3) for r in (getattr(session, "recommended_services", None) or []))
                or any(w in low_caller for w in ("fire", "trapped", "smoke", "burning"))
            )
            if is_fire_ctx and "is anyone hurt, is there a fire, or are you in danger from someone?" in sanitized_reply.lower():
                state.setdefault("facts", {})["incident_type"] = "fire"
                sanitized_reply = reply_t("ask_service_confirm", style, service="fire")
                state["pending_service_ext"] = 3
                final_utterance = sanitized_reply
                out["next_utterance"] = final_utterance

            # Casual / non-emergency guard: if no emergency category or service is active and the
            # fallback asks for Police/Ambulance/Fire, keep the conversation casual and helpful.
            _active_inc_type = state.get("facts", {}).get("incident_type") or getattr(session, "incident_type", None)
            if not _active_inc_type and not _active_svc and sanitized_reply and "police, an ambulance, or fire" in sanitized_reply.lower():
                sanitized_reply = "I'm here if you want to chat, or let me know anytime if you need help."
                final_utterance = sanitized_reply
                out["next_utterance"] = final_utterance

            # Script-lock guard: if caller started in Hinglish/Kanglish, never emit Devanagari/Kannada or English fallbacks
            # A keypad press (1/2/3) has no text but is an answer, not silence.
            if getattr(session, "classification_source", None) != "keypad" and ("[silence]" in low_caller or not low_caller) and (state.get("gps_consent_asked") or state.get("pending_question")):
                if state.get("silence_reprompted"):
                    sanitized_reply = ""
                else:
                    state["silence_reprompted"] = True
                    sanitized_reply = reply_t("ask_location", style)
                final_utterance = sanitized_reply
                out["next_utterance"] = final_utterance
            elif cleaned_caller and "[silence]" not in low_caller:
                state["silence_reprompted"] = False

            _svcs = confirmed_services or state.get("recommended_services") or getattr(session, "recommended_services", None) or []
            if any(k in low_caller for k in ("where is the ambulance", "where is ambulance", "where is the police", "where is the fire", "how long")) or re.search(r"\beta\b", low_caller) or (_svcs and any(k in low_caller for k in ("where is", "status", "coming", "arrived"))):
                loc_info = state.get("location") or {}
                loc_text = loc_info.get("label") or (state.get("facts") or {}).get("location") or "your location (share a landmark or tap ALLOW LOCATION)"
                resp_ack = bool(state.get("responder_acknowledged") or getattr(session, "responder_acknowledged", False))
                status_key = "status_acknowledged" if resp_ack else "status_recorded"
                sanitized_reply = reply_t(status_key, style, service=primary_svc or "emergency", loc=loc_text) + " " + reply_t("anything_else", style)
                state["pending_question"] = {"type": "anything_else", "topic": "anything_else"}
                final_utterance = sanitized_reply
                out["next_utterance"] = final_utterance
                out["conversation_reply"] = sanitized_reply

            if any(k in low_caller for k in ("no people", "nobody here", "driving", "in a car", "in my car", "being followed")) and ("will not arrange" in (sanitized_reply or "").lower() or "not want that service" in (sanitized_reply or "").lower()):
                sanitized_reply = (
                    "Do not stop in an isolated place and do not drive home. Keep your doors locked, "
                    "drive to the nearest police station or a busy, well-lit public place. "
                    "Would you like me to request police assistance?"
                )
                final_utterance = sanitized_reply
                out["next_utterance"] = final_utterance
                state["pending_question"] = {"type": "service_confirm", "topic": "service_confirmation"}

            if style in ("hinglish", "kanglish") and sanitized_reply and has_native_script(sanitized_reply):
                new_exts = getattr(session, "_new", None) or []
                if new_exts:
                    sanitized_reply = reply_t("service_recorded_ack", style, service=_svc_display(new_exts[-1]))
                else:
                    sanitized_reply = reply_t("ask_location" if not has_resolved_loc else "anything_else", style)
                final_utterance = sanitized_reply
                out["next_utterance"] = final_utterance

        # Life-saving instructions given this turn must never be replaced by a follow-up question.
        if (
            (override_reason in _SAFETY_GUIDANCE_REASONS or _EVACUATION_RE.search(deterministic_utterance or ""))
            and deterministic_utterance
            and sanitized_reply != _sanitize_caller_reply(deterministic_utterance)
            and deterministic_utterance not in (sanitized_reply or "")
        ):
            guidance_text = deterministic_utterance
            if "?" in (sanitized_reply or ""):  # one question per reply: keep the follow-up's question
                guidance_text = " ".join(p for p in re.split(r"(?<=[.!?।])\s+", guidance_text) if "?" not in p)
            sanitized_reply = f"{guidance_text} {sanitized_reply or ''}".strip()
            final_utterance = sanitized_reply
            out["next_utterance"] = final_utterance

        last_bot = next((m.get("text", "") for m in reversed(log) if m.get("role") == "raksha"), None)
        if sanitized_reply and last_bot and sanitized_reply.strip() == last_bot.strip() and override_reason != "eta_simulation_notice":
            location_known = has_resolved_loc or bool((state.get("facts") or {}).get("location"))
            sanitized_reply = _next_distinct_reply(state, style, last_bot, location_known)
            final_utterance = sanitized_reply
            out["next_utterance"] = final_utterance

        out["emergency_lifecycle_state"] = state.get("emergency_lifecycle_state", "INCIDENT_REPORTED")
        if out["emergency_lifecycle_state"] == "INCIDENT_CLOSED":
            out["session_closed"] = True
        if sanitized_reply:
            out["conversation_reply"] = sanitized_reply
        else:
            out.pop("conversation_reply", None)

        if final_utterance:
            log.append({"role": "raksha", "text": final_utterance[:500]})
        keep_log = max(4 * self._history_turns, 48)
        del log[:-keep_log]

        nq = (
            advice.get("next_question")
            if (advice and not critical_override)
            else (
                state.get("pending_question")
                if override_reason in (
                    "pending_answer",
                    "location_confirmation_gate",
                    "location_consent_declined",
                    "location_consent_prompt_button",
                    "location_consent_request",
                    "cardiac_triage_guidance",
                )
                else None
            )
        )
        if nq is None and final_utterance:
            inferred = infer_pending_topic(final_utterance)
            if inferred:
                nq = {"topic": inferred, "text": final_utterance}
                # The service a question asks about is the one a "yes" confirms.
                low_q = final_utterance.lower()
                if inferred in ("service_confirmation", "service_choice"):
                    if "police" in low_q:
                        state["pending_service_ext"] = 1
                    elif "fire" in low_q:
                        state["pending_service_ext"] = 3
                    elif "ambulance" in low_q:
                        state["pending_service_ext"] = 2
        record_raksha_message(session, final_utterance, next_question=nq)

        self._update_escalation(session)
        sync_state_from_session(session)

        out["conversation"] = self._build_conv_state(session, False)
        out["conversation_engine"] = {
            "engine": composed["engine"],
            "provider": composed["provider"],
            "status": composed["status"],
            "response_source": composed["response_source"],
            "next_question_applied": composed["next_question_applied"],
            "llm_question_applied": (nq.get("topic") if isinstance(nq, dict) else None),
            "evon_question_applied": evon_q_applied if provider_name == "evon" else (composed.get("next_question_applied") or None),
            "diagnostics": diagnostics,
        }
        session.last_engine = composed["engine"]

        events = [
            (
                "caller_statement_" + ("transcribed" if source == "transcribed" else "received"),
                {"text": cleaned_caller[:300], "turn": session.turn},
            )
        ] if cleaned_caller else []
        if final_utterance:
            events.append(
                (
                    "raksha_reply",
                    {"text": final_utterance[:300], "turn": session.turn, "engine": composed["engine"]},
                )
            )
        events.append(
            (
                "caller_answer_received" if out["conversation"].get("questions_asked") else "turn_processed",
                {"turn": session.turn, "state": out["conversation"].get("state")},
            )
        )
        # Any reply that asks for the location must show the ALLOW LOCATION / ENTER LOCATION buttons.
        if final_utterance and re.search(r"ALLOW LOCATION", final_utterance, re.I):
            out["request_location_consent"] = True
            out["prompt_share_location_button"] = True
        out["persistence"] = self._persist(session, events)
        state["last_turn_response"] = copy.deepcopy(out)
        return out
