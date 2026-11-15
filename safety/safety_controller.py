"""Deterministic safety controller that retains authority over Groq conversations."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple


_ETA_PATTERNS = (
    r"\bhow\s+long\b",
    r"\bhow\s+much\s+time\b",
    r"\bhow\s+many\s+minutes\b",
    r"\bwhen\s+will\b.*\b(reach|arrive|get\s+here|come|be\s+here)\b",
    r"\b(eta|arrival\s+time)\b",
    r"\bhas\s+help\s+been\s+dispatched\b",
    r"\b(is|are)\s+(help|police|ambulance|fire\s*(?:brigade|truck|service)?)\s+(dispatched|on\s+the\s+way|coming)\b",
    r"\bdispatched\b",
    r"कितनी\s+देर",
    r"कब\s+तक",
    r"पहुँच|पहुंच|आएगी|आएंगे",
    r"kitni\s+der|kab\s+tak|pahuncheg",
    r"ಎಷ್ಟು\s+ಸಮಯ",
    r"ಯಾವಾಗ\s+ಬರುತ್ತ",
    r"ತಲುಪುತ್ತ",
)
_ETA_RE = re.compile("|".join(_ETA_PATTERNS), re.I)

_INTRUDER_PATTERNS = (
    r"\bintruder\b",
    r"\bbreak[\s-]*in\b",
    r"\bbroke\s+in\b",
    r"\bbreaking\s+in\b",
    r"\bsomeone\s+(is|got)\s+(inside|in\s+my\s+house|in\s+the\s+house|at\s+the\s+door)\b",
    r"\btrying\s+to\s+(enter|get\s+in|open\s+the\s+door|break)\b",
    r"\bbanging\s+on\s+the\s+door\b",
    r"\bhiding\b",
    r"\bcan'?t\s+speak\b",
    r"\bcannot\s+speak\b",
    r"घुसपैठ|दरवाज़े\s+पर|छिपा|छिपी|बोल\s+नहीं\s+सक",
    r"ಒಳನುಗ್ಗ|ಬಾಗಿಲ|ಅಡಗ|ಮಾತನಾಡಲು\s+ಆಗುತ್ತಿಲ್ಲ",
)
_INTRUDER_RE = re.compile("|".join(_INTRUDER_PATTERNS), re.I)
_BREACH_RE = re.compile(
    r"\b(trying\s+to\s+(enter|open|break|force)|banging\s+on|at\s+the\s+door|forcing\s+the\s+door|unlocking)\b"
    r"|दरवाज़े\s+पर|दरवाज़ा\s+तोड़|ಬಾಗಿಲ",
    re.I,
)
_EXIT_RE = re.compile(r"\b(escape|exit|get\s+out|leave|run\s+out|back\s+door|window)\b|बाहर\s+निकल|ಹೊರಬರ", re.I)
_OUTDOOR_RE = re.compile(
    r"\b(?:on\s+the\s+(?:street|road|highway|footpath|sidewalk|pavement)|outside|outdoors|"
    r"not\s+inside|not\s+indoors|in\s+(?:the\s+)?open|walking\s+(?:outside|home|alone)|at\s+(?:a\s+)?bus\s+stop)\b"
    r"|बाहर|सड़क\s+पर|ಹೊರಗೆ|ರಸ್ತೆಯಲ್ಲಿ",
    re.I,
)

_HEART_ATTACK_RE = re.compile(
    r"\b(heart\s+attack|cardiac\s+arrest|crushing\s+chest|chest\s+pain|chest\s+tightness|pain\s+in\s+(?:my\s+|the\s+)?(?:left\s+arm|chest)|(?:severe|sharp|crushing|heavy|acute)?\s*pain\s+in\s+(?:my\s+|the\s+)?chest|chest\s+is\s+hurting|myocardial)\b"
    r"|दिल\s+का\s+दौरा|सीने\s+में\s+दर्द|छाती\s+में\s+दर्द|ಹೃದಯಾಘಾತ|ಎದೆ\s+ನೋವು|ಎದೆಯಲ್ಲಿ\s+ನೋವು",
    re.I,
)
_GAS_LEAK_RE = re.compile(
    r"\b(gas\s+leak|leaking\s+gas|smell\s+gas|lpg\s+leak|cylinder\s+leak|explosion|blast|exploded)\b"
    r"|गैस\s+लीक|धमाका|ಗ್ಯಾಸ್\s+ಸೋರಿಕೆ|ಸ್ಫೋಟ",
    re.I,
)
_LOC_UNKNOWN_RE = re.compile(
    r"\b(don'?t\s+know\s+(?:where\s+i\s+am|my\s+location|the\s+address|my\s+address)|"
    r"do\s+not\s+know\s+(?:where\s+i\s+am|my\s+location|the\s+address)|"
    r"no\s+idea\s+where|not\s+sure\s+(?:where|of\s+the\s+address)|i\s+am\s+lost|can'?t\s+tell\s+(?:my|the)\s+address)\b"
    r"|पता\s+नहीं|कहाँ\s+हूँ|ಎಲ್ಲಿದ್ದೇನೆ\s+ಗೊತ್ತಿಲ್ಲ|ವಿಳಾಸ\s+ಗೊತ್ತಿಲ್ಲ",
    re.I,
)

_SVC_LABELS = {
    "en": {1: "Police", 2: "Hospital / Ambulance", 3: "Fire Station"},
    "hi": {1: "पुलिस", 2: "अस्पताल / एम्बुलेंस", 3: "अग्निशमन केंद्र"},
    "kn": {1: "ಪೊಲೀಸ್", 2: "ಆಸ್ಪತ್ರೆ / ಆಂಬ್ಯುಲೆನ್ಸ್", 3: "ಅಗ್ನಿಶಾಮಕ ಕೇಂದ್ರ"},
}


def detect_eta_query(text: str) -> bool:
    """Return True if the caller is asking about arrival time or dispatch status."""
    cleaned = (text or "").strip()
    if not cleaned:
        return False
    return bool(_ETA_RE.search(cleaned))


def build_eta_response(session: Any, lang: str = "en") -> str:
    """Build a simulation-honest ETA response without altering confirmed service state."""
    lang_code = lang if lang in ("en", "hi", "kn") else "en"
    import raksha_app

    return raksha_app.line("simulated_eta", lang_code)


def detect_intruder_context(session: Any, caller_text: str) -> bool:
    """Return True ONLY when indoor hiding / intruder break-in is active (never for outdoor being-followed)."""
    cleaned = (caller_text or "").strip()
    if cleaned and _OUTDOOR_RE.search(cleaned) and not re.search(r"\b(broke\s+in|breaking\s+in|someone\s+is\s+in\s+my\s+house)\b", cleaned, re.I):
        if hasattr(session, "hiding"):
            session.hiding = False
        session.location_context = "outdoors"
        return False
    if getattr(session, "location_context", None) == "outdoors" and not (cleaned and _INTRUDER_RE.search(cleaned)):
        return False
    if getattr(session, "hiding", False):
        return True
    if cleaned and _INTRUDER_RE.search(cleaned):
        return True
    threats = getattr(session, "threats", []) or []
    return any("intruder" in str(t).lower() or "break" in str(t).lower() for t in threats)


def build_intruder_guidance(session: Any, caller_text: str, lang: str = "en") -> str:
    """Return concise, safe, situation-aware intruder guidance without weapons or confrontation."""
    lang_code = lang if lang in ("en", "hi", "kn") else "en"
    said = getattr(session, "said", set())
    cleaned = (caller_text or "").strip()

    # Ensure Police (1) is confirmed when an active intruder/threat is reported.
    if hasattr(session, "confirm_service") and 1 not in (getattr(session, "services", {}) or {}):
        session.confirm_service(1, "threat")
    if hasattr(session, "hiding"):
        session.hiding = True

    if _BREACH_RE.search(cleaned):
        key = "intruder_breach"
    elif _EXIT_RE.search(cleaned) or "intruder_shelter" in said:
        key = "intruder_exit_check"
    else:
        key = "intruder_shelter"

    said.add(key)
    if hasattr(session, "say"):
        return session.say(key)
    return (
        "Stay in a locked, concealed location. Do not approach or confront the intruder. "
        "Stay silent or use text mode if you cannot speak."
    )


def detect_heart_attack_context(caller_text: str) -> bool:
    return bool((caller_text or "").strip() and _HEART_ATTACK_RE.search(caller_text))


def build_heart_attack_guidance(session: Any, lang: str = "en") -> str:
    """Immediate protective guidance for suspected heart attack / acute cardiac emergency."""
    services = getattr(session, "services", {}) or {}
    declined = getattr(session, "declined_services", {}) or {}
    if 2 not in services and 2 not in declined and hasattr(session, "recommend_service"):
        session.recommend_service(2, reason="critical_cardiac", state="awaiting_confirmation")
        session.awaiting = "service_confirmation"
    session.risk = "critical"
    session.critical_seen = True
    confirmed_med = 2 in services
    loc_known = bool(getattr(session, "gps", None) or getattr(session, "spoken_loc", None))
    gps_denied = bool(
        getattr(session, "gps_denied", False)
        or getattr(session, "gps_status", "") == "denied"
        or "gps_denied" in (getattr(session, "flags", set()) or set())
    )
    ask_loc = (not loc_known) and (not gps_denied)

    if lang == "hi":
        base = "तुरंत आराम से बैठ जाएँ या लेट जाएँ, कोई मेहनत न करें और तंग कपड़े ढीले कर लें।"
        if confirmed_med:
            base += " इस प्रोटोटाइप में एम्बुलेंस सेवा अनुरोध दर्ज कर लिया गया है।"
        else:
            base += " तुरंत चिकित्सा सहायता की सलाह दी जाती है—क्या आप चाहेंगे कि मैं एम्बुलेंस की व्यवस्था करूँ?"
        return base + (" कृपया अपनी लोकेशन या नजदीकी लैंडमार्क भी बताएं।" if ask_loc else "")
    if lang == "kn":
        base = "ತಕ್ಷಣ ಶಾಂತವಾಗಿ ಕುಳಿತುಕೊಳ್ಳಿ, ಯಾವುದೇ ದೈಹಿಕ ಶ್ರಮ ಮಾಡಬೇಡಿ ಮತ್ತು ಬಿಗಿಯಾದ ಬಟ್ಟೆಯನ್ನು ಸಡಿಲಗೊಳಿಸಿ."
        if confirmed_med:
            base += " ಈ ಪ್ರೊಟೊಟೈಪ್‌ನಲ್ಲಿ ಆಂಬ್ಯುಲೆನ್ಸ್ ಸೇವಾ ವಿನಂತಿಯನ್ನು ದಾಖಲಿಸಲಾಗಿದೆ."
        else:
            base += " ತಕ್ಷಣದ ವೈದ್ಯಕೀಯ ಸಹಾಯ ಶಿಫಾರಸು ಮಾಡಲಾಗಿದೆ—ನಾನು ಆಂಬ್ಯುಲೆನ್ಸ್ ವ್ಯವಸ್ಥೆ ಮಾಡಲ?"
        return base + (" ದಯವಿಟ್ಟು ನಿಮ್ಮ ಸ್ಥಳ ಅಥವಾ ಹತ್ತಿರದ ಗುರುತನ್ನು ತಿಳಿಸಿ." if ask_loc else "")

    base = "Stop moving, sit down calmly in a comfortable position, rest immediately, and loosen any tight clothing around your chest or neck."
    if confirmed_med:
        base += " The ambulance service request has been recorded in this prototype."
    elif 2 not in declined:
        base += " Emergency medical care is strongly recommended—would you like me to arrange an ambulance?"
    if ask_loc:
        base += " Please also share your address or a nearby landmark."
    return base


def build_cardiac_followup_guidance(
    session: Any,
    caller_text: str,
    lang: str = "en",
    state: Optional[Dict[str, Any]] = None,
) -> Tuple[str, Optional[Dict[str, str]]]:
    """Situation-aware cardiac emergency follow-up without repetition."""
    s_data = getattr(session, "symptoms_data", {}) or {}
    answered = state.get("answered_topics", []) if isinstance(state, dict) else []

    lang_code = lang if lang in ("en", "hi", "kn") else "en"

    has_resp_ans = "breathlessness" in s_data or "breathlessness" in answered
    has_sweat_ans = "sweating" in s_data or "sweating" in answered or "radiating_pain" in s_data
    has_companion_ans = "companion" in answered or getattr(session, "companion_known", False)

    # 1. If breathlessness was answered, and sweating/radiation not yet answered
    confirmed_med = 2 in (getattr(session, "services", {}) or {})
    amb_note_hi = " इस प्रोटोटाइप में एम्बुलेंस सेवा अनुरोध दर्ज कर लिया गया है।" if confirmed_med else ""
    amb_note_kn = " ಈ ಪ್ರೊಟೊಟೈಪ್‌ನಲ್ಲಿ ಆಂಬ್ಯುಲೆನ್ಸ್ ಸೇವಾ ವಿನಂತಿಯನ್ನು ದಾಖಲಿಸಲಾಗಿದೆ." if confirmed_med else ""
    amb_note_en = " The ambulance service request has been recorded in this prototype." if confirmed_med else ""
    if has_resp_ans and not has_sweat_ans:
        is_pos = s_data.get("breathlessness") is not False
        if lang_code == "hi":
            text = (
                f"मैंने सांस लेने में कठिनाई दर्ज कर ली है। कृपया आराम से बैठें, धीमी सांस लें और बिल्कुल भी हिले-डुलें नहीं।{amb_note_hi} क्या आपको पसीना भी आ रहा है या दर्द बांह या जबड़े में फैल रहा है?"
                if is_pos else
                f"मैंने दर्ज कर लिया है कि सांस की तकलीफ नहीं है। शांत होकर आराम से बैठे रहें।{amb_note_hi} क्या आपको पसीना आ रहा है या दर्द बांह में फैल रहा है?"
            )
        elif lang_code == "kn":
            text = (
                f"ನಿಮಗೆ ಉಸಿರಾಟದ ತೊಂದರೆ ಇರುವುದನ್ನು ದಾಖಲಿಸಲಾಗಿದೆ. ದಯವಿಟ್ಟು ಆರಾಮವಾಗಿ ಕುಳಿತುಕೊಳ್ಳಿ, ನಿಧಾನವಾಗಿ ಉಸಿರಾಡಿ ಮತ್ತು ಶ್ರಮ ಮಾಡಬೇಡಿ.{amb_note_kn} ನಿಮಗೆ ಬೆವರು ಬರುತ್ತಿದೆಯೇ ಅಥವಾ ಕೈ ಅಥವಾ ದವಡೆಗೆ ನೋವು ಹರಡುತ್ತಿದೆಯೇ?"
                if is_pos else
                f"ಉಸಿರಾಟದ ತೊಂದರೆ ಇಲ್ಲ ಎಂದು ದಾಖಲಿಸಲಾಗಿದೆ. ಶಾಂತವಾಗಿ ವಿಶ್ರಾಂತಿ ಪಡೆಯಿರಿ.{amb_note_kn} ನಿಮಗೆ ಬೆವರು ಬರುತ್ತಿದೆಯೇ ಅಥವಾ ಕೈಗೆ ನೋವು ಹರಡುತ್ತಿದೆಯೇ?"
            )
        else:
            text = (
                f"I have recorded that you are experiencing breathlessness. Please sit upright or in a comfortable resting position, try to take slow breaths, and do not exert yourself.{amb_note_en} Are you also experiencing sweating or pain radiating to your arm or jaw?"
                if is_pos else
                f"I have noted that you do not have breathlessness. Keep resting calmly in a comfortable position.{amb_note_en} Are you experiencing any sweating, or pain spreading to your arm or jaw?"
            )
        nq = {"topic": "sweating_radiating", "text": "Are you also experiencing sweating or pain radiating to your arm or jaw?"}
        return text, nq

    # 2. If sweating or radiating pain was answered, check companion
    if has_sweat_ans and not has_companion_ans:
        if lang_code == "hi":
            text = f"मैंने पसीना और आपके लक्षण दर्ज कर लिए हैं। पूरी तरह शांत होकर बैठे रहें और कोई मेहनत न करें।{amb_note_hi} क्या अभी आपके साथ कोई मौजूद है?"
        elif lang_code == "kn":
            text = f"ಬೆವರು ಮತ್ತು ನಿಮ್ಮ ರೋಗಲಕ್ಷಣಗಳನ್ನು ದಾಖಲಿಸಲಾಗಿದೆ. ಶಾಂತವಾಗಿ ವಿಶ್ರಾಂತಿ ಪಡೆಯಿರಿ ಮತ್ತು ಯಾವುದೇ ಶ್ರಮ ಮಾಡಬೇಡಿ.{amb_note_kn} ನಿಮ್ಮ ಜೊತೆ ಯಾರಾದರೂ ಇದ್ದಾರೆಯೇ?"
        else:
            text = f"I have recorded the sweating and your symptoms. Keep resting completely still and stay as calm as possible.{amb_note_en} Is someone there with you right now?"
        nq = {"topic": "companion", "text": "Is someone there with you right now?"}
        return text, nq

    # 3. All cardiac assessment questions answered -> resting reassurance or confirm ambulance offer
    if not confirmed_med and 2 in (getattr(session, "recommended_services", {}) or {}):
        if hasattr(session, "awaiting"):
            session.awaiting = "service_confirmation"
        if lang_code == "hi":
            text = "धन्यवाद। शांत होकर आराम करते रहें और कोई मेहनत न करें। क्या आप चाहेंगे कि मैं एम्बुलेंस की व्यवस्था करूँ?"
        elif lang_code == "kn":
            text = "ಧನ್ಯವಾದಗಳು. ದಯವಿಟ್ಟು ಶಾಂತವಾಗಿ ವಿಶ್ರಾಂತಿ ಪಡೆಯಿರಿ. ನಾನು ನಿಮಗಾಗಿ ಆಂಬ್ಯುಲೆನ್ಸ್ ವ್ಯವಸ್ಥೆ ಮಾಡಲ?"
        else:
            text = "Thank you. Keep resting calmly without standing or exerting yourself. Would you like me to arrange an ambulance now?"
        return text, {"topic": "service_confirmation", "text": text}
    if lang_code == "hi":
        text = "धन्यवाद। शांत होकर आराम करते रहें और मेरे साथ लाइन पर बने रहें। बिल्कुल भी मेहनत न करें।"
    elif lang_code == "kn":
        text = "ಧನ್ಯವಾದಗಳು. ಶಾಂತವಾಗಿ ವಿಶ್ರಾಂತಿ ಪಡೆಯಿರಿ ಮತ್ತು ಲೈನ್‌ನಲ್ಲಿಯೇ ಇರಿ. ಯಾವುದೇ ಶ್ರಮ ಮಾಡಬೇಡಿ."
    else:
        text = "Thank you. Keep resting calmly and stay on the line with me. Do not stand up or exert yourself."
    return text, None


def detect_gas_leak_context(caller_text: str) -> bool:
    return bool((caller_text or "").strip() and _GAS_LEAK_RE.search(caller_text))


def build_gas_leak_guidance(session: Any, lang: str = "en") -> str:
    """Immediate protective guidance for gas leak / potential explosion."""
    services = getattr(session, "services", {}) or {}
    declined = getattr(session, "declined_services", {}) or {}
    last_txt = str(getattr(session, "last_caller_text", "") or "").lower()
    imminent_blast = bool(re.search(r"\b(explosion|exploded|blast|trapped|unconscious)\b|धमाका|फँस|ಸ್ಫೋಟ|ಸಿಲುಕ", last_txt))
    if imminent_blast:
        if hasattr(session, "confirm_service") and 3 not in services:
            session.confirm_service(3, "fire")
    elif 3 not in services and 3 not in declined and hasattr(session, "recommend_service"):
        session.recommend_service(3, reason="gas_leak", state="awaiting_confirmation")
        session.awaiting = "service_confirmation"
    session.risk = "critical"
    session.critical_seen = True
    confirmed_fire = 3 in (getattr(session, "services", {}) or {})
    loc_known = bool(getattr(session, "gps", None) or getattr(session, "spoken_loc", None))
    gps_denied = bool(
        getattr(session, "gps_denied", False)
        or getattr(session, "gps_status", "") == "denied"
        or "gps_denied" in (getattr(session, "flags", set()) or set())
    )
    ask_loc = (not loc_known) and (not gps_denied)

    if lang == "hi":
        base = "सभी लोग तुरंत बाहर खुली हवा में निकल जाएँ। कोई भी बिजली का स्विच, लाइटर या आग न जलाएँ और मरम्मत की कोशिश न करें।"
        if confirmed_fire:
            base += " इस प्रोटोटाइप में अग्निशमन सेवा अनुरोध दर्ज कर लिया गया है।"
        else:
            base += " क्या आप चाहेंगे कि मैं अग्निशमन सहायता की व्यवस्था करूँ?"
        return base + (" सुरक्षित बाहर पहुँचने के बाद अपनी लोकेशन या पता साझा करें।" if ask_loc else "")
    if lang == "kn":
        base = "ಎಲ್ಲರೂ ತಕ್ಷಣ ಹೊರಗೆ ತಾಜಾ ಗಾಳಿಗೆ ಹೋಗಿ. ಯಾವುದೇ ಸ್ವಿಚ್, ಲೈಟರ್ ಅಥವಾ ಬೆಂಕಿ ಹಚ್ಚಬೇಡಿ ಮತ್ತು ದುರಸ್ತಿ ಮಾಡಲು ಪ್ರಯತ್ನಿಸಬೇಡಿ."
        if confirmed_fire:
            base += " ಈ ಪ್ರೊಟೊಟೈಪ್‌ನಲ್ಲಿ ಅಗ್ನಿಶಾಮಕ ಸೇವಾ ವಿನಂತಿಯನ್ನು ದಾಖಲಿಸಲಾಗಿದೆ."
        else:
            base += " ನಾನು ಅಗ್ನಿಶಾಮಕ ಸಹಾಯವನ್ನು ವ್ಯವಸ್ಥೆ ಮಾಡಲ?"
        return base + (" ಸುರಕ್ಷಿತ ಸ್ಥಳಕ್ಕೆ ಹೋದ ನಂತರ ದಯವಿಟ್ಟು ನಿಮ್ಮ ಸ್ಥಳವನ್ನು ಹಂಚಿಕೊಳ್ಳಿ." if ask_loc else "")

    base = "Move everyone away from the area into fresh air immediately. Do not operate any electrical switches, ignite flames, or attempt repairs."
    if confirmed_fire:
        base += " The fire service request has been recorded in this prototype."
    elif 3 not in declined:
        base += " Would you like me to arrange fire emergency assistance?"
    if ask_loc:
        base += " Once you are outside and safe, please also share your location or address."
    return base


def detect_location_unknown_statement(caller_text: str) -> bool:
    return bool((caller_text or "").strip() and _LOC_UNKNOWN_RE.search(caller_text))


def is_critical_override(
    session: Any,
    deterministic_utterance: str,
    first_aid_lines: Optional[List[str]] = None,
) -> Tuple[bool, Optional[str]]:
    """Return (True, reason) when deterministic safety must supply the final response.

    Note: Having a service selected (`bool(session.services)`) does NOT trigger an override.
    """
    if getattr(session, "ended", False):
        return True, "call_ended"
    if getattr(session, "human_takeover", False):
        return True, "human_takeover"
    if getattr(session, "mental", False):
        return True, "mental_health"
    if getattr(session, "hiding", False):
        return True, "active_threat_evasion"
    first_aid_proto = (getattr(session, "first_aid", None) or [None])[0]
    if first_aid_proto == "cpr" and first_aid_lines and any(ln and ln in (deterministic_utterance or "") for ln in first_aid_lines):
        return True, "first_aid_guidance"
    if getattr(session, "risk", "") == "critical" or getattr(session, "critical_seen", False):
        # Allow conversational AI for outdoor being-followed follow-ups and conscious bleeding follow-ups.
        if getattr(session, "chased", False) and not getattr(session, "hiding", False) and not getattr(session, "injuries", None):
            return False, None
        svc_keys = set((getattr(session, "services", {}) or {}).keys())
        rec_keys = set((getattr(session, "recommended_services", {}) or {}).keys())
        prio_reason = str(getattr(session, "priority_reason", "") or "")
        facts = getattr(session, "facts", set()) or set()
        last_txt = str(getattr(session, "last_caller_text", "") or "").lower()
        fire_only = (svc_keys == {3} or (not svc_keys and 3 in rec_keys)) and not getattr(session, "injuries", None) and not getattr(session, "symptoms", None)
        fire_context = "fire" in facts or "fire" in prio_reason.lower() or any(w in last_txt for w in ("fire", "burning", "आग", "ಬೆಂಕಿ"))
        if fire_only and fire_context:
            has_blast_or_trap = any(w in last_txt for w in ("gas", "lpg", "cylinder", "explosion", "blast", "trapped", "stuck", "गैस", "धमाका", "फँस", "ಗ್ಯಾಸ್", "ಸ್ಫೋಟ", "ಸಿಲುಕ"))
            if not has_blast_or_trap:
                return False, None
        # Allow turn-2+ bleeding follow-ups & explicit confirmation/decline handling when not cardiac/cpr/gas/trapped
        injs = " ".join(str(x).lower() for x in (getattr(session, "injuries", []) or []))
        if "bleeding" in injs and "chest" not in injs and not getattr(session, "chased", False) and not getattr(session, "hiding", False):
            return False, None
        return True, "critical_emergency"

    flags = getattr(session, "flags", set()) or set()
    if "language_barrier" in flags:
        return True, "language_barrier"

    # Low STT confidence on first attempt ("please repeat") or silent call handling.
    if getattr(session, "_turn_situation", None) in ("low_stt_confidence", "silent_caller"):
        return True, str(session._turn_situation)

    return False, None


def apply_validated_extractions(
    session: Any,
    state: Dict[str, Any],
    extracted: Dict[str, Any],
    geo_mod: Any = None,
) -> None:
    """Validate and merge LLM-extracted facts into CallSession and ConversationState.

    Groq may propose facts, but Raksha validates them and never allows downgrading
    risk, removing services, or overriding critical flags.
    """
    if not isinstance(extracted, dict):
        return

    facts = state["facts"]
    answered = state["answered_topics"]

    if extracted.get("incident_type") and not facts.get("incident_type"):
        facts["incident_type"] = extracted["incident_type"]
        if "incident_type" not in answered:
            answered.append("incident_type")

    for sym in extracted.get("symptoms") or []:
        if sym not in facts["symptoms"] and len(facts["symptoms"]) < 12:
            facts["symptoms"].append(sym)
        if "symptoms" not in answered:
            answered.append("symptoms")

    for inj in extracted.get("injuries") or []:
        if inj not in facts["injuries"] and len(facts["injuries"]) < 12:
            facts["injuries"].append(inj)
        if hasattr(session, "injuries") and inj not in session.injuries and len(session.injuries) < 10:
            session.injuries.append(inj)
        if "injuries" not in answered:
            answered.append("injuries")

    for thr in extracted.get("threats") or []:
        if thr not in facts["threats"] and len(facts["threats"]) < 12:
            facts["threats"].append(thr)
        if hasattr(session, "threats") and thr not in session.threats and len(session.threats) < 10:
            session.threats.append(thr)
        if "threats" not in answered:
            answered.append("threats")

    if extracted.get("people_involved") is not None:
        facts["people_involved"] = extracted["people_involved"]
        if "people_involved" not in answered:
            answered.append("people_involved")

    if extracted.get("caller_safe") is not None:
        facts["caller_safe"] = extracted["caller_safe"]
        if "caller_safety" not in answered:
            answered.append("caller_safety")

    loc_text = extracted.get("location_text")
    if isinstance(loc_text, str) and loc_text.strip():
        loc_clean = loc_text.strip()
        try:
            from location.resolver import merge_location_into_session
            merge_location_into_session(session, getattr(session, "last_caller_text", "") or loc_clean, loc_clean)
        except Exception:
            pass
        eff = session.effective_location() if hasattr(session, "effective_location") else None
        matched_lm = (geo_mod.match_landmark(loc_clean) or geo_mod.match_area(loc_clean)) if geo_mod else None
        if matched_lm and getattr(matched_lm, "label", None):
            facts["location"] = matched_lm.label
        elif eff and getattr(eff, "label", None):
            facts["location"] = eff.label
        else:
            facts["location"] = loc_clean

        if "location" not in answered:
            answered.append("location")


_SERVICE_TO_EXT = {
    "police": 1,
    "medical": 2,
    "fire": 3,
}
_EXT_TO_FACT = {
    1: "police",
    2: "medical",
    3: "fire",
}
_CONFIRM_WORDS = ("yes", "yeah", "yep", "sure", "ok", "okay", "please", "confirm", "do it", "haan", "ha", "houdu", "ಹೌದು", "हाँ")
_NUMERIC_SERVICE_RE = re.compile(r"^\s*(?:option\s+|choice\s+|number\s+|#)?([123])[\.\s]*$", re.I)


_SERVICE_INQUIRY_RE = re.compile(
    r"(?:^\s*(?:would|do|does|should|could|will|might)\s+(?:i|we|they|he|she|one)\s+"
    r"(?:need|require|have\s+to\s+(?:call|get|go\s+to)|want)\b"
    r"|\b(?:would\s+i\s+need|do\s+i\s+need|should\s+i\s+(?:call|get|go\s+to)|"
    r"is\s+(?:an?\s+)?(?:ambulance|hospital|doctor|medical\s+(?:care|help|assistance)|police|fire)\s+needed)\b)"
)

_SERVICE_NEG_RE = re.compile(
    r"(?:\b(?:no|not|don'?t|do\s+not|never\s*mind|cancel|stop|skip|no\s+need|no\s+longer|nope|neither|nahi|mat|illa|beda)\b"
    r"|नहीं|मत|ಬೇಡ|ಇಲ್ಲ)"
)


def _detect_explicit_service_request(low: str) -> Optional[str]:
    """Return service key ONLY if caller explicitly requests/orders a service (never for a question or negation)."""
    if not low or _SERVICE_INQUIRY_RE.search(low):
        return None
    if _SERVICE_NEG_RE.search(low) and not re.search(r"\b(yes|please|send|need)\b", low):
        return None
    if re.search(
        r"\b(send|call|arrange|request|book|get|connect|select|need|want|require)\s+(?:me\s+|us\s+)?"
        r"(?:an?\s+|the\s+|some\s+)?(ambulance|hospital|medical\s+assistance|medical\s+help|paramedic|emergency\s+medical)\b"
        r"|^\s*(?:yes[\s,]+)?(?:an?\s+)?(?:ambulance|hospital)\s*(?:please|now|urgent)?\s*[!.]*$"
        r"|एम्बुलेंस\s*(?:भेज|बुला|चाहिए)|ಆಂಬುಲೆನ್ಸ್\s*(?:ಕಳಿಸಿ|ಬೇಕು)",
        low,
    ):
        if not re.search(r"\b(don'?t|do\s+not|not|no|never|cancel)\b[^.?!]{0,25}\b(ambulance|medical|hospital)\b", low):
            return "medical"
    if re.search(
        r"\b(send|call|arrange|request|get|connect|select|need|want|require)\s+(?:me\s+|us\s+)?"
        r"(?:the\s+)?(police|cops|police\s+station)\b"
        r"|^\s*(?:yes[\s,]+)?(?:the\s+)?police\s*(?:please|now|urgent)?\s*[!.]*$"
        r"|पुलिस\s*(?:भेज|बुला|चाहिए)|ಪೊಲೀಸ್\s*(?:ಕಳಿಸಿ|ಬೇಕು)",
        low,
    ):
        if not re.search(r"\b(don'?t|do\s+not|not|no|never|cancel)\b[^.?!]{0,25}\bpolice\b", low):
            return "police"
    if re.search(
        r"\b(send|call|arrange|request|get|connect|select|need|want|require)\s+(?:me\s+|us\s+)?"
        r"(?:a\s+|the\s+)?(fire\s+station|fire\s+brigade|firefighters?|fire\s+engine|fire\s+truck)\b"
        r"|^\s*(?:yes[\s,]+)?fire\s+(?:brigade|station|service|engine)\s*(?:please|now|urgent)?\s*[!.]*$",
        low,
    ):
        if not re.search(r"\b(don'?t|do\s+not|not|no|never|cancel)\b[^.?!]{0,25}\bfire\b", low):
            return "fire"
    return None


def _detect_explicit_service_decline_or_cancel(low: str) -> Optional[str]:
    """Return specific service key if caller explicitly declines or cancels that service."""
    if not low or not _SERVICE_NEG_RE.search(low):
        return None
    if _SERVICE_INQUIRY_RE.search(low) or re.search(r"\b(just\s+send\s+help|send\s+help\s+quickly)\b", low):
        return None
    if re.search(r"\b(ambulance|medical|hospital|paramedic)\b", low):
        return "medical"
    if re.search(r"\b(police|cops)\b", low):
        return "police"
    if re.search(r"\b(fire\s+station|fire\s+brigade|firefighters?|fire\s+service)\b", low):
        return "fire"
    return None


_LOC_CONSENT_ALLOW_RE = re.compile(
    r"^\s*(?:yes|yeah|yep|yup|ok|okay|sure|please|allow|go\s+ahead|fine|alright|"
    r"(?:yes[\s,]+)?(?:you\s+(?:can|may)\s+)?(?:access|use|check|get|share|see|find)\s+(?:my\s+)?location|"
    r"share(?:\s+my\s+location)?|"
    r"हाँ|हां|जी|ठीक\s*है|ले\s*सकते|देख\s*सकते|ಹೌದು|ಸರಿ|ಪಡೆಯಬಹುದು)"
    r"(?:[\s,!.]*(?:please|thank\s+you|thanks|go\s+ahead|you\s+(?:can|may)\s+(?:access|use|check)\s+(?:my\s+)?location))*"
    r"[.!?\s]*$",
    re.I,
)
_LOC_CONSENT_DENY_RE = re.compile(
    r"^\s*(?:no|nope|nah|don'?t|do\s+not|decline|refuse|never|manual|"
    r"(?:no[\s,]+)?(?:please\s+)?(?:don'?t|do\s+not)\s+(?:access|use|share)\s+(?:my\s+)?location|"
    r"नहीं|मत|ಇಲ್ಲ|ಬೇಡ)\b",
    re.I,
)
_LOC_CONFIRM_YES_RE = re.compile(
    r"^\s*(?:yes|yeah|yep|yup|ok|okay|correct|right|that'?s\s+(?:correct|right|it)|it\s+is|true|confirm|"
    r"exact|looks?\s+right|looks?\s+correct|haan|han|ha|ji|haanji|bilkul|"
    r"(?:theek|thik|sahi)(?:\s+hai)?|(?:haan|han)\s+sahi(?:\s+hai)?|sahi\s+hai|"
    r"houdu|howdu|hauda|nija|sari|sariyaagide|sariyagide|"
    r"हाँ|हां|सही\s*है|ठीक\s*है|ಹೌದು|ಸರಿಯಾಗಿದೆ|ಸರಿ)"
    r"(?:[\s,!.]*(?:it\s+is(?:\s+correct)?|that'?s\s+(?:correct|right)|correct|right|please|thank\s+you|thanks|"
    r"sahi\s+hai|hai|ji|shukriya|dhanyavad(?:aad)?|dhanyavaad))*"
    r"[.!?\s]*$",
    re.I,
)
_LOC_CONFIRM_NO_RE = re.compile(
    r"^\s*(?:no|nope|nah|wrong|incorrect|not\s+(?:correct|right)|different\s+(?:place|location|address)|"
    r"that'?s\s+(?:wrong|incorrect|not\s+right)|nahi|nahin|galat(?:\s+hai)?|sahi\s+nahi(?:\s+hai)?|"
    r"illa|illiya|beda|बिल्कुल\s*नहीं|नहीं|गलत\s*है|सही\s*नहीं|ಇಲ್ಲ|ತಪ್ಪು|ಸರಿಯಲ್ಲ)\b",
    re.I,
)
_POLITE_ACK_RE = re.compile(
    r"^\s*(?:thank\s+you(?:\s+(?:so\s+much|very\s+much|a\s+lot))?|thanks(?:\s+(?:a\s+lot|so\s+much))?|"
    r"okay\s*,?\s*thanks?|ok\s*,?\s*thank\s+you|got\s+it\s*,?\s*thanks?|alright\s*,?\s*thanks?|"
    r"धन्यवाद|शुक्रिया|ಧನ್ಯವಾದ|ಥ್ಯಾಂಕ್ಸ್)[.!?\s]*$",
    re.I,
)
_URGENT_SEND_HELP_RE = re.compile(
    r"\b(?:send\s+help|just\s+send\s+help|hurry(?:\s+up)?|quickly|as\s+soon\s+as\s+possible|asap|come\s+fast)\b"
    r"|जल्दी\s+(?:मदद|भेज)|ಬೇಗ\s+ಸಹಾಯ",
    re.I,
)


def detect_location_consent_reply(text: str) -> Optional[str]:
    """Return 'allow', 'deny', or None for a caller's reply to a GPS consent prompt."""
    cleaned = (text or "").strip()
    if not cleaned:
        return None
    if _LOC_CONSENT_DENY_RE.search(cleaned):
        return "deny"
    if _LOC_CONSENT_ALLOW_RE.match(cleaned):
        return "allow"
    return None


def _location_confirm_blocked_prompt(loc_label: str, lang: str = "en") -> str:
    if lang == "hi":
        return f"आगे बढ़ने से पहले कृपया पुष्टि करें: क्या आपकी लोकेशन {loc_label} सही है? कृपया 'हाँ' या 'नहीं' कहें, या अपना सही पता बताएं।"
    if lang == "kn":
        return f"ಮುಂದುವರಿಯುವ ಮೊದಲು ದಯವಿಟ್ಟು ದೃಢೀಕರಿಸಿ: ನಿಮ್ಮ ಸ್ಥಳವು {loc_label} ಸರಿಯಾಗಿದೆಯೇ? ದಯವಿಟ್ಟು 'ಹೌದು' ಅಥವಾ 'ಇಲ್ಲ' ಎಂದು ಹೇಳಿ, ಅಥವಾ ನಿಮ್ಮ ಸರಿಯಾದ ವಿಳಾಸವನ್ನು ತಿಳಿಸಿ."
    return f"Before we move on, please confirm whether your location appears to be {loc_label}. Reply Yes if it is correct, or No to share your exact address."


def _urgent_first_aid_reminder(session: Any, lang: str = "en") -> str:
    lang_code = lang if lang in ("en", "hi", "kn") else "en"
    summary_low = (
        (getattr(session, "summary", "") or "")
        + " "
        + " ".join(str(x) for x in (getattr(session, "injuries", []) or []))
        + " "
        + " ".join(str(x) for x in (getattr(session, "keywords", []) or []))
    ).lower()
    given = getattr(session, "first_aid_given", set()) or set()
    if "bleeding" in given or "bleed" in summary_low or "hemorrhag" in summary_low:
        if lang_code == "hi":
            return "साफ कपड़े से घाव पर सीधा दबाव बनाए रखें और खून से भीगी पट्टी न हटाएं।"
        if lang_code == "kn":
            return "ಸ್ವಚ್ಛವಾದ ಬಟ್ಟೆಯಿಂದ ಗಾಯದ ಮೇಲೆ ನೇರ ಒತ್ತಡವನ್ನು ಮುಂದುವರಿಸಿ ಮತ್ತು ರಕ್ತ ತೊಯ್ದ ಬಟ್ಟೆಯನ್ನು ತೆಗೆಯಬೇಡಿ."
        return "Keep applying firm direct pressure to the bleeding wound with a clean cloth and do not remove blood-soaked dressings."
    if "burns" in given or "burn" in summary_low:
        if lang_code == "hi":
            return "जले हुए हिस्से पर 20 मिनट तक ठंडा बहता पानी डालते रहें।"
        if lang_code == "kn":
            return "ಸುಟ್ಟ ಜಾಗದ ಮೇಲೆ 20 ನಿಮಿಷಗಳ ಕಾಲ ತಂಪಾದ ಹರಿಯುವ ನೀರನ್ನು ಹಾಕುತ್ತಿರಿ."
        return "Keep cooling the burn with cool running water for about 20 minutes and do not apply butter, oil, or toothpaste."
    if "chest" in summary_low or (getattr(session, "symptoms_data", {}) or {}).get("chest_pain"):
        if lang_code == "hi":
            return "शांत होकर आराम से बैठे रहें और कोई शारीरिक मेहनत न करें।"
        if lang_code == "kn":
            return "ಶಾಂತವಾಗಿ ಕುಳಿತುಕೊಂಡು ವಿಶ್ರಾಂತಿ ಪಡೆಯಿರಿ ಮತ್ತು ಯಾವುದೇ ಶ್ರಮ ಮಾಡಬೇಡಿ."
        return "Stay seated calmly, rest without exertion, and keep any tight clothing loosened."
    return ""


def _pending_service_recommendation_after_location(session: Any) -> Optional[int]:
    """Return service extension (1, 2, or 3) needing confirmation after location is confirmed."""
    confirmed = getattr(session, "services", {}) or {}
    declined = getattr(session, "declined_services", {}) or {}
    recs = getattr(session, "recommended_services", {}) or {}
    for ext in (2, 3, 1):
        if ext in recs and ext not in confirmed and ext not in declined:
            return ext

    summary_low = (
        (getattr(session, "summary", "") or "")
        + " "
        + " ".join(str(x) for x in (getattr(session, "injuries", []) or []))
        + " "
        + " ".join(str(x) for x in (getattr(session, "keywords", []) or []))
        + " "
        + " ".join(str(x) for x in (getattr(session, "threats", []) or []))
        + " "
        + str(getattr(session, "situation", "") or "")
    ).lower()
    if (getattr(session, "critical_seen", False) or any(w in summary_low for w in ("bleed", "chest", "injur", "unconscious", "chok", "heart", "burn", "fractur", "seizure", "poison"))) and 2 not in confirmed and 2 not in declined:
        return 2
    if any(w in summary_low for w in ("fire", "smoke", "flames", "gas leak", "cylinder", "blast")) and 3 not in confirmed and 3 not in declined:
        return 3
    if (getattr(session, "chased", False) or any(w in summary_low for w in ("follow", "stalk", "threat", "intruder", "assault", "attack", "robbery"))) and 1 not in confirmed and 1 not in declined:
        return 1
    return None


def resolve_location_confirmation_reply(
    session: Any,
    caller_text: str,
    state: Optional[Dict[str, Any]] = None,
    lang: str = "en",
) -> Optional[str]:
    """Handle caller turn while awaiting GPS address confirmation. Returns reply or None if not awaiting."""
    if getattr(session, "awaiting", None) != "awaiting_location_confirmation":
        return None

    lang_code = lang if lang in ("en", "hi", "kn") else "en"
    cleaned = (caller_text or "").strip()
    gps_obj = getattr(session, "gps", None)
    loc_label = getattr(session, "_pending_location_label", None) or getattr(session, "location_address", None) or (getattr(gps_obj, "label", None) if gps_obj else None) or "your current location"

    # Check if caller directly supplies a corrected street/landmark in this reply (never match questions)
    corrected_addr = False
    is_question_turn = bool(
        cleaned.endswith("?")
        or re.match(r"^\s*(?:how|what|when|where|why|who|which|can|could|will|would|is|are|do|does|has|have|kya|kab|kaise|kahan|kitna|kitne|kyun|kaun|aayegi|aayega)\b", cleaned, re.I)
    )
    if cleaned and not is_question_turn and not _LOC_CONFIRM_YES_RE.match(cleaned):
        try:
            import raksha_app as _ra
            from location.resolver import extract_location_components
            comps = extract_location_components(cleaned)
            place = _ra.geo.match_landmark(cleaned) or _ra.geo.match_area(cleaned)
            if place or comps.get("road") or comps.get("area") or comps.get("landmark"):
                corrected_addr = True
        except Exception:
            corrected_addr = False

    if corrected_addr:
        session.gps = None
        session.gps_status = "denied"
        session.location_address = None
        if hasattr(session, "set_manual_location"):
            session.set_manual_location(cleaned)
        session.awaiting = None
        session._loc_ok = False
        try:
            from location.resolver import resolve_address
            resolved = resolve_address(cleaned)
            if resolved and resolved.get("lat") is not None and resolved.get("lng") is not None and session.spoken_loc:
                session.spoken_loc.lat = float(resolved["lat"])
                session.spoken_loc.lng = float(resolved["lng"])
                is_approx = bool(resolved.get("is_approximate"))
                session.spoken_loc.accuracy_m = 1500.0 if is_approx else 60.0
                session.spoken_loc.source_type = resolved.get("source_type") or ("approximate_area" if is_approx else "address_geocoded")
                session.spoken_loc.is_approximate = is_approx
                session.spoken_loc.confidence = "low" if is_approx else "high"
                disp = resolved.get("display_name") or cleaned
                session.location_address = disp
        except Exception:
            pass
        new_lbl = getattr(session, "location_address", None) or cleaned
        if isinstance(state, dict):
            facts = state.setdefault("facts", {})
            facts["location"] = new_lbl
            facts["location_confirmed"] = True
            ans = state.setdefault("answered_topics", [])
            for top in ("location", "location_confirmation"):
                if top not in ans:
                    ans.append(top)
            state["pending_question"] = None
        if hasattr(session, "_add_timeline"):
            session._add_timeline("location_corrected", f"Caller corrected address to: {new_lbl}")
        ext_next = _pending_service_recommendation_after_location(session)
        if ext_next is not None and hasattr(session, "recommend_service"):
            session.recommend_service(ext_next, reason="post_location_assessment", state="awaiting_confirmation")
            session.awaiting = "service_confirmation"
            svc_q = _post_location_service_question(session, new_lbl, ext_next, lang_code, confirmed_prefix=True)
            if isinstance(state, dict):
                state["pending_question"] = {"topic": "service_confirmation", "text": svc_q}
                if "service_confirmation" not in state.setdefault("asked_topics", []):
                    state["asked_topics"].append("service_confirmation")
            return svc_q
        if lang_code == "hi":
            return f"धन्यवाद, मैंने आपका सही पता ({new_lbl}) दर्ज कर लिया है। कृपया बताएं अभी मुख्य समस्या क्या है?"
        if lang_code == "kn":
            return f"ಧನ್ಯವಾದಗಳು, ನಿಮ್ಮ ಸರಿಯಾದ ವಿಳಾಸವನ್ನು ({new_lbl}) ದಾಖಲಿಸಿದ್ದೇನೆ. ಈಗ ಮುಖ್ಯ ಸಮಸ್ಯೆ ಏನು ಎಂದು ತಿಳಿಸಿ."
        return f"Thank you, I have updated your location to {new_lbl}. What emergency assistance do you need right now?"

    if _LOC_CONFIRM_NO_RE.search(cleaned) and not _LOC_CONFIRM_YES_RE.match(cleaned):
        session.gps = None
        session.gps_status = "denied"
        session.location_address = None
        session.awaiting = "manual_location"
        session._loc_ok = False
        if isinstance(state, dict):
            facts = state.setdefault("facts", {})
            facts["location"] = None
            facts["location_confirmed"] = False
            q_txt = (
                "समझ गया, वह लोकेशन सही नहीं है। कृपया अपनी सड़क का नाम, क्षेत्र या पास का कोई लैंडमार्क बताएं।"
                if lang_code == "hi" else
                "ಅರ್ಥವಾಯಿತು, ಆ ಸ್ಥಳ ಸರಿಯಾಗಿಲ್ಲ. ದಯವಿಟ್ಟು ನಿಮ್ಮ ರಸ್ತೆಯ ಹೆಸರು, ಪ್ರದೇಶ ಅಥವಾ ಹತ್ತಿರದ ಹೆಗ್ಗುರುತನ್ನು ತಿಳಿಸಿ."
                if lang_code == "kn" else
                "Understood, that location is not right. Please tell me your street name, area, or a nearby landmark manually."
            )
            state["pending_question"] = {"topic": "manual_location", "text": q_txt}
            return q_txt
        return "Understood, that location is not right. Please tell me your street name, area, or a nearby landmark manually."

    if _LOC_CONFIRM_YES_RE.match(cleaned):
        if gps_obj is not None:
            gps_obj.confirmed = True
        session.location_address = loc_label
        session.awaiting = None
        session._loc_ok = False
        if hasattr(session, "_add_timeline"):
            session._add_timeline("location_confirmed", f"Caller confirmed GPS address: {loc_label}")
        if isinstance(state, dict):
            facts = state.setdefault("facts", {})
            facts["location"] = loc_label
            facts["location_confirmed"] = True
            ans = state.setdefault("answered_topics", [])
            for top in ("location", "location_confirmation"):
                if top not in ans:
                    ans.append(top)
            state["pending_question"] = None
        ext_next = _pending_service_recommendation_after_location(session)
        if ext_next is not None and hasattr(session, "recommend_service"):
            session.recommend_service(ext_next, reason="post_location_assessment", state="awaiting_confirmation")
            session.awaiting = "service_confirmation"
            svc_q = _post_location_service_question(session, loc_label, ext_next, lang_code, confirmed_prefix=True)
            if isinstance(state, dict):
                state["pending_question"] = {"topic": "service_confirmation", "text": svc_q}
                if "service_confirmation" not in state.setdefault("asked_topics", []):
                    state["asked_topics"].append("service_confirmation")
            return svc_q
        if getattr(session, "services", None):
            aid = _urgent_first_aid_reminder(session, lang_code)
            if lang_code == "hi":
                return f"धन्यवाद, आपकी लोकेशन ({loc_label}) की पुष्टि हो गई है।{' ' + aid if aid else ''}".strip()
            if lang_code == "kn":
                return f"ಧನ್ಯವಾದಗಳು, ನಿಮ್ಮ ಸ್ಥಳ ({loc_label}) ದೃಢೀಕರಿಸಲಾಗಿದೆ.{' ' + aid if aid else ''}".strip()
            return f"Thank you, I have confirmed your location ({loc_label}).{' ' + aid if aid else ''}".strip()
        if lang_code == "hi":
            return f"धन्यवाद, आपकी लोकेशन ({loc_label}) की पुष्टि हो गई है। कृपया बताएं कि अभी क्या आपातकालीन स्थिति है?"
        if lang_code == "kn":
            return f"ಧನ್ಯವಾದಗಳು, ನಿಮ್ಮ ಸ್ಥಳ ({loc_label}) ದೃಢೀಕರಿಸಲಾಗಿದೆ. ಈಗ ಯಾವ ತುರ್ತು ಪರಿಸ್ಥಿತಿ ಇದೆ ಎಂದು ತಿಳಿಸಿ?"
        return f"Thank you, I have confirmed your location ({loc_label}). Tell me what emergency help you need right now."

    # Neither yes nor no. A question is answered by the normal pipeline, and the gate releases so
    # the caller is never stuck. A statement gets one re-ask in the caller's own style; if the next
    # reply is still unresolved, the captured location is kept and the conversation moves on.
    attempts = int(state.get("loc_confirm_reasks", 0)) if isinstance(state, dict) else 0
    if is_question_turn or attempts >= 1:
        session.awaiting = None
        session._loc_ok = False
        if isinstance(state, dict):
            state.setdefault("facts", {})["location"] = loc_label
            state["facts"]["location_confirmed"] = False
            state["loc_confirm_reasks"] = 0
            state["pending_question"] = None
        return None
    if hasattr(session, "counters"):
        session.counters["unclear"] = 0
    from conversation.replies import t as _t
    style = (state.get("reply_style") if isinstance(state, dict) else None) or {"hi": "hi", "kn": "kn"}.get(lang_code, "en")
    prompt = _t("location_confirm_reask", style, loc=loc_label)
    if isinstance(state, dict):
        state["loc_confirm_reasks"] = attempts + 1
        state["pending_question"] = {"topic": "location_confirmation", "text": prompt}
    aid = _urgent_first_aid_reminder(session, lang_code)
    return f"{aid} {prompt}".strip() if aid else prompt


def _post_location_service_question(
    session: Any,
    loc_label: str,
    ext: int,
    lang_code: str,
    confirmed_prefix: bool = True,
) -> str:
    prefix_en = f"Thank you, I have confirmed your location ({loc_label}). " if confirmed_prefix else ""
    prefix_hi = f"धन्यवाद, आपकी लोकेशन ({loc_label}) की पुष्टि हो गई है। " if confirmed_prefix else ""
    prefix_kn = f"ಧನ್ಯವಾದಗಳು, ನಿಮ್ಮ ಸ್ಥಳ ({loc_label}) ದೃಢೀಕರಿಸಲಾಗಿದೆ. " if confirmed_prefix else ""
    if ext == 2:
        if lang_code == "hi":
            return f"{prefix_hi}गंभीर चिकित्सा स्थिति के कारण एम्बुलेंस सेवा की सलाह दी जाती है—क्या मैं इस प्रोटोटाइप में एम्बुलेंस सेवा का अनुरोध दर्ज करूँ?"
        if lang_code == "kn":
            return f"{prefix_kn}ಗಂಭೀರ ವೈದ್ಯಕೀಯ ಪರಿಸ್ಥಿತಿಯ ಕಾರಣ ಆಂಬ್ಯುಲೆನ್ಸ್ ಸೇವೆ ಶಿಫಾರಸು ಮಾಡಲಾಗಿದೆ—ಈ ಪ್ರೊಟೊಟೈಪ್‌ನಲ್ಲಿ ಆಂಬ್ಯುಲೆನ್ಸ್ ವಿನಂತಿಯನ್ನು ದಾಖಲಿಸಬೇಕೇ?"
        return f"{prefix_en}Because urgent medical care is recommended for this situation, would you like me to record an ambulance service request in this prototype?"
    if ext == 3:
        if lang_code == "hi":
            return f"{prefix_hi}क्या आप चाहते हैं कि मैं इस प्रोटोटाइप में अग्निशमन सेवा का अनुरोध दर्ज करूँ?"
        if lang_code == "kn":
            return f"{prefix_kn}ಈ ಪ್ರೊಟೊಟೈಪ್‌ನಲ್ಲಿ ಅಗ್ನಿಶಾಮಕ ಸೇವಾ ವಿನಂತಿಯನ್ನು ದಾಖಲಿಸಬೇಕೇ?"
        return f"{prefix_en}Would you like me to record a fire service request in this prototype?"
    if lang_code == "hi":
        return f"{prefix_hi}क्या आप चाहते हैं कि मैं इस प्रोटोटाइप में पुलिस सेवा का अनुरोध दर्ज करूँ?"
    if lang_code == "kn":
        return f"{prefix_kn}ಈ ಪ್ರೊಟೊಟೈಪ್‌ನಲ್ಲಿ ಪೊಲೀಸ್ ಸೇವಾ ವಿನಂತಿಯನ್ನು ದಾಖಲಿಸಬೇಕೇ?"
    return f"{prefix_en}Would you like me to record a police service request in this prototype?"


def detect_polite_ack_or_urgent_followup(
    session: Any,
    caller_text: str,
    lang: str = "en",
) -> Optional[str]:
    """Handle 'No, thank you. Just send help quickly.' or 'Thank you.' without losing confirmed state."""
    cleaned = (caller_text or "").strip()
    if not cleaned:
        return None
    lang_code = lang if lang in ("en", "hi", "kn") else "en"
    services = getattr(session, "services", {}) or {}
    has_ctx = bool(
        services
        or getattr(session, "recommended_services", None)
        or getattr(session, "injuries", None)
        or getattr(session, "symptoms", None)
        or getattr(session, "threats", None)
        or getattr(session, "turn", 0) > 1
    )
    if not has_ctx:
        return None

    svc_names = []
    if 2 in services:
        svc_names.append("ambulance")
    if 1 in services:
        svc_names.append("police")
    if 3 in services:
        svc_names.append("fire")
    svc_phrase = ", ".join(svc_names) if svc_names else "emergency"
    aid = _urgent_first_aid_reminder(session, lang_code)

    if _URGENT_SEND_HELP_RE.search(cleaned):
        if services:
            if lang_code == "hi":
                msg = f"समझ गया—इस प्रोटोटाइप में आपका {svc_phrase} सेवा अनुरोध और पुष्टि की गई लोकेशन पहले से रिस्पॉन्डर डैशबोर्ड पर दर्ज हैं।"
                return f"{msg} {aid}".strip() if aid else msg
            if lang_code == "kn":
                msg = f"ಅರ್ಥವಾಯಿತು—ಈ ಪ್ರೊಟೊಟೈಪ್‌ನಲ್ಲಿ ನಿಮ್ಮ {svc_phrase} ಸೇವಾ ವಿನಂತಿ ಮತ್ತು ದೃಢೀಕೃತ ಸ್ಥಳವನ್ನು ಈಗಾಗಲೇ ರೆಸ್ಪಾಂಡರ್ ಡ್ಯಾಶ್‌ಬೋರ್ಡ್‌ನಲ್ಲಿ ದಾಖಲಿಸಲಾಗಿದೆ."
                return f"{msg} {aid}".strip() if aid else msg
            msg = f"Understood. Your {svc_phrase} service request and confirmed details remain recorded in Raksha."
            return f"{msg} {aid}".strip() if aid else msg

    if _POLITE_ACK_RE.match(cleaned):
        if hasattr(session, "counters"):
            session.counters["unclear"] = 0
        if services:
            if lang_code == "hi":
                msg = f"आपका स्वागत है। आपका सिमुलेटेड {svc_phrase} अनुरोध और लोकेशन रिस्पॉन्डर डैशबोर्ड पर दर्ज हैं—यदि कुछ बदले या आप यह सत्र समाप्त करना चाहें तो बताएं।"
                return f"{msg} {aid}".strip() if aid else msg
            if lang_code == "kn":
                msg = f"ಧನ್ಯವಾದಗಳು, ಪರವಾಗಿಲ್ಲ. ನಿಮ್ಮ ಸಿಮ್ಯುಲೇಟೆಡ್ {svc_phrase} ವಿನಂತಿ ಮತ್ತು ಸ್ಥಳವು ರೆಸ್ಪಾಂಡರ್ ಡ್ಯಾಶ್‌ಬೋರ್ಡ್‌ನಲ್ಲಿ ದಾಖಲಾಗಿದೆ—ಏನಾದರೂ ಬದಲಾದರೆ ಅಥವಾ ಸೆಷನ್ ಮುಗಿಸಲು ಬಯಸಿದರೆ ತಿಳಿಸಿ."
                return f"{msg} {aid}".strip() if aid else msg
            msg = f"You're welcome. Your {svc_phrase} request remains recorded in Raksha. Tell me if anything changes."
            return f"{msg} {aid}".strip() if aid else msg
        if lang_code == "hi":
            return "आपका स्वागत है। मैं यहीं हूँ—कृपया बताएं कि यदि कुछ बदलता है या आपको अतिरिक्त सहायता चाहिए।"
        if lang_code == "kn":
            return "ಪರವಾಗಿಲ್ಲ, ನಾನು ಇಲ್ಲೇ ಇದ್ದೇನೆ—ಏನಾದರೂ ಬದಲಾದರೆ ಅಥವಾ ಹೆಚ್ಚಿನ ಸಹಾಯ ಬೇಕಾದರೆ ತಿಳಿಸಿ."
        return "You're welcome. Tell me if anything changes, or what help you need next."
    return None


def apply_service_decisions(
    session: Any,
    state: Dict[str, Any],
    advice: Dict[str, Any],
    caller_text: str,
) -> None:
    """Apply LLM service recommendation, numeric option, or user confirmation safely.

    Non-critical symptoms only recommend a service (`recommended` / `awaiting_confirmation`)
    and never auto-confirm without user confirmation or an explicit request.
    Questions like 'Would I need medical assistance?' or location-consent/confirmation 'Yes'
    never confirm an ambulance. Explicit declines/cancellations update state with timeline audit trail.
    """
    if not isinstance(advice, dict):
        advice = {}
    if getattr(session, "cancel_state", None) == "confirmed":
        return

    confirmed = None
    llm_confirmed = advice.get("service_confirmed")
    recommended = advice.get("recommended_service")
    nq = advice.get("next_question") or {}
    nq_topic = (nq.get("topic") or "").strip().lower() if isinstance(nq, dict) else ""
    nq_text = (nq.get("text") or "").strip().lower() if isinstance(nq, dict) else ""
    low = (caller_text or "").strip().lower()

    pending = state.get("pending_question")
    pending_text = (pending.get("text") or "").lower() if isinstance(pending, dict) else ""
    pending_topic = (pending.get("topic") or "").strip().lower() if isinstance(pending, dict) else ""
    session_awaiting = (getattr(session, "awaiting", None) or "").strip().lower()
    location_consent_active = (
        pending_topic in ("location_consent", "browser_gps_share", "location_confirmation", "manual_location")
        or session_awaiting in ("location_consent", "browser_gps_share", "awaiting_location_confirmation", "location_confirmation", "manual_location")
    )

    # 0. Explicit service-specific decline or cancellation ("don't send ambulance", "cancel ambulance")
    explicit_neg_svc = _detect_explicit_service_decline_or_cancel(low)
    if explicit_neg_svc and explicit_neg_svc in _SERVICE_TO_EXT:
        ext_neg = _SERVICE_TO_EXT[explicit_neg_svc]
        if ext_neg in getattr(session, "services", {}) and hasattr(session, "cancel_service"):
            if re.search(r"\b(cancel|don'?t\s+send|do\s+not\s+send|stop)\b", low):
                session.cancel_service(ext_neg, reason="caller_cancelled")
        elif hasattr(session, "decline_service"):
            session.decline_service(ext_neg, reason="caller_declined")
            if getattr(session, "awaiting", None) == "service_confirmation" and not getattr(session, "recommended_services", None):
                session.awaiting = None
        advice["service_confirmed"] = None
        if advice.get("recommended_service") == explicit_neg_svc:
            advice["recommended_service"] = None
        if pending_topic in ("service_confirmation", "confirm_service"):
            state["pending_question"] = None
        return

    # If a service is already confirmed and caller urges fast help ("No, thank you. Just send help quickly."),
    # never decline or clear existing confirmed services.
    if getattr(session, "services", None) and _URGENT_SEND_HELP_RE.search(low):
        advice["service_confirmed"] = None
        return

    # 1. Direct numeric service selection (1 = Police, 2 = Hospital/Ambulance, 3 = Fire)
    num_match = _NUMERIC_SERVICE_RE.match(low)
    if num_match:
        ext_num = int(num_match.group(1))
        confirmed = _EXT_TO_FACT.get(ext_num)

    # 2. Explicit positive service request (never matches "Would I need medical assistance?" or location confirmation)
    if not confirmed and not location_consent_active:
        confirmed = _detect_explicit_service_request(low)

    # 3. Affirmation or decline to previous service question or recommendation
    tokens = re.findall(r"[a-zA-Z\u0900-\u097F\u0C80-\u0CFF']+", low)
    is_negative_reply = bool(
        not confirmed
        and not _SERVICE_INQUIRY_RE.search(low)
        and not _URGENT_SEND_HELP_RE.search(low)
        and any(w in tokens or low == w for w in ("no", "nope", "nah", "nahi", "illa", "beda", "नहीं", "ಇಲ್ಲ", "ಬೇಡ"))
    )
    pending_is_service_confirm = (
        pending_topic in ("service_confirmation", "confirm_service")
        or session_awaiting == "service_confirmation"
        or (
            any(k in pending_text for k in ("arrange", "request", "send", "would you like", "record"))
            and any(k in pending_text for k in ("ambulance", "medical assistance", "medical help", "police", "fire"))
        )
    )
    non_svc_topics = (
        "cardiac_symptoms", "red_flags", "breathlessness", "location", "address", "safety",
        "injury_check", "caller_safety", "distress_check", "symptom_followup", "location_context",
        "location_confirmation", "manual_location", "location_consent", "browser_gps_share",
    )
    if (
        is_negative_reply
        and not location_consent_active
        and pending_topic not in non_svc_topics
        and (pending_is_service_confirm or (getattr(session, "recommended_services", None) and session_awaiting not in non_svc_topics))
    ):
        for ext_rec in list(getattr(session, "recommended_services", {}).keys()):
            if hasattr(session, "decline_service"):
                session.decline_service(ext_rec, reason="caller_declined")
        advice["service_confirmed"] = None
        advice["recommended_service"] = None
        state["pending_question"] = None
        return

    is_affirmative = bool(
        not _SERVICE_INQUIRY_RE.search(low)
        and not _SERVICE_NEG_RE.search(low)
        and any(w in tokens or low == w for w in _CONFIRM_WORDS)
    )
    if not confirmed and is_affirmative and not location_consent_active and pending_is_service_confirm and pending_topic not in non_svc_topics:
        rec_map = getattr(session, "recommended_services", None) or {}
        if rec_map:
            awaiting_exts = [e for e, d in rec_map.items() if isinstance(d, dict) and d.get("state") == "awaiting_confirmation"]
            first_ext = awaiting_exts[0] if awaiting_exts else next(iter(rec_map))
            confirmed = _EXT_TO_FACT.get(first_ext)
        elif "medical" in pending_topic or "ambulance" in pending_topic or "medical assistance" in pending_text or "ambulance" in pending_text:
            confirmed = "medical"
        elif "police" in pending_topic or "police" in pending_text:
            confirmed = "police"
        elif "fire" in pending_topic or "fire" in pending_text:
            confirmed = "fire"

    if confirmed and confirmed in _SERVICE_TO_EXT:
        ext = _SERVICE_TO_EXT[confirmed]
        if hasattr(session, "confirm_service"):
            session.confirm_service(ext, _EXT_TO_FACT[ext])
        if getattr(session, "awaiting", None) == "service_confirmation":
            session.awaiting = None
        if pending_topic in ("service_confirmation", "confirm_service"):
            state["pending_question"] = None
        return

    # Downgrade spurious LLM service_confirmed when caller neither explicitly requested nor affirmed
    if llm_confirmed and llm_confirmed in _SERVICE_TO_EXT:
        if not recommended:
            recommended = llm_confirmed
        advice["service_confirmed"] = None

    # Do not let LLM recommend services on unclear gibberish, extreme literal distress, minor accident without injury, or non-inquiry fever comfort turns
    intent = (advice.get("intent") or "").strip().lower()
    if intent in ("unclear", "greeting") or getattr(session, "situation", "") == "distress_clarification":
        recommended = None
        advice["recommended_service"] = None
    elif re.search(r"^\s*(?:i\s+met\s+with\s+a\s+minor|minor\s+road\s+accident)", low) and not re.search(r"\b(bleed|injur|hurt|pain|unconscious|hit\s+and\s+run)\b", low):
        recommended = None
        advice["recommended_service"] = None

    if recommended and recommended in _SERVICE_TO_EXT:
        ext = _SERVICE_TO_EXT[recommended]
        if ext in getattr(session, "declined_services", {}):
            return
        asks_service_confirm = (
            nq_topic in ("service_confirmation", "confirm_service")
            or any(
                k in (nq_text or (advice.get("response") or "").lower())
                for k in (
                    "would you like me to arrange", "would you like me to request", "would you like me to record",
                    "should i request", "want me to arrange", "want me to connect", "select ambulance", "select simulated",
                )
            )
        )
        if ext not in getattr(session, "services", {}) and hasattr(session, "recommend_service"):
            svc_state = "awaiting_confirmation" if asks_service_confirm else "recommended"
            session.recommend_service(ext, reason="llm_recommendation", state=svc_state)
            if asks_service_confirm:
                session.awaiting = "service_confirmation"
