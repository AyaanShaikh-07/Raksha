"""DEMO-ONLY scripted replies for the recorded Hinglish and Kanglish walkthroughs.

Off unless RAKSHA_DEMO_SCRIPT=1. It is not part of the normal reasoning path. When enabled, a call
whose first message matches a scripted opener gets the scripted reply for each following message, in
order. The service request IS confirmed on the session, and a typed address IS recorded through the
real location method, so the responder dashboard shows the real request and location. Anything the
script does not cover goes through the normal pipeline.
"""

from __future__ import annotations

import os
import re
from typing import Any, Dict, Optional

_YES = re.compile(r"^\s*(?:yes|haan|haa|ha|haudu|houdu|ok|ji)\b", re.I)


def enabled() -> bool:
    return (os.getenv("RAKSHA_DEMO_SCRIPT") or "").strip() in ("1", "true", "yes")


def _service_ext(name: str) -> int:
    return {"police": 1, "ambulance": 2, "fire": 3}[name]


def _confirm(session: Any, ext: int) -> None:
    try:
        session.recommend_service(ext, reason="caller_confirmed", state="awaiting_confirmation")
        session.confirm_service(ext, fact="caller_confirmed_service")
    except Exception:
        pass


def _record_address(session: Any, text: str) -> Optional[str]:
    try:
        session.update_location(manual_label=text.strip()[:200])
    except Exception:
        return None
    loc = getattr(session, "location_address", None) or text.strip()
    return loc


def _booked(style: str, service: str, loc: str) -> str:
    if style == "kanglish":
        return (f"Nimma {service} vinanti {loc} ge book aagide. Sahaya baruvavaregu naanu nimma jote iddene "
                "mattu sahaya maadutteene.")
    return (f"Aapki {service} request {loc} ke liye book ho gayi hai. Madad aane tak main aapke saath hoon "
            "aur aapki madad karunga.")


_HINGLISH = {
    0: ("police", None),
    1: ("police", "Police sahayata ka anurodh darj kar liya gaya hai. Ab kripya apni location dein: "
                  "ALLOW LOCATION dabayein, ya ENTER LOCATION MANUALLY daba kar address likhein."),
}

_KANGLISH = {
    0: (None, "Innu yaavudaadru lakshanagalu ide? Tale novu, vaanthi, athava usiru tondare ide ka?"),
    1: (None, "Thale novu iddare aaraamagi malagi. Ambulance beka? Haudu athava illa heli."),
    2: ("ambulance", "Ambulance vinantisalaagide. Nimma sthalavannu ALLOW LOCATION athava ENTER LOCATION "
                     "MANUALLY moolaka kodi."),
}

_HINGLISH_AFTER = [
    re.compile(r"kadmo|aawaz", re.I),
    re.compile(r"darwaza|kholne|koshish", re.I),
    re.compile(r"jaldi", re.I),
]
_HINGLISH_AFTER_REPLY = [
    "Shant rahiye. Agar safe ho to andar wale kisi kamre mein chup jaiye, darwaza band kariye, lights band kariye "
    "aur phone silent rakhiye. Main aapke saath hoon.",
    "Darwaza bilkul mat kholiye. Kisi andar wale kamre mein chup rahiye aur phone silent rakhiye. "
    "Police ki request book ho chuki hai, main aapke saath hoon.",
    "Main aapke saath hoon. Chup rahiye, darwaze se door rahiye. Police ki request book hai, aur aapki madad hoti rahegi.",
]


def _opener_flow(text: str) -> Optional[str]:
    if re.search(r"mere ghar me koi hai", text, re.I):
        return "hinglish"
    if re.search(r"nange tumba high fever|high fever|fever idde", text, re.I):
        return "kanglish"
    return None


def scripted_reply(session: Any, state: Dict[str, Any], caller_text: str) -> Optional[str]:
    """Scripted reply for this message, or None to let the normal pipeline answer."""
    if not enabled() or not (caller_text or "").strip():
        return None
    flow = state.get("demo_flow")
    if not flow:
        flow = _opener_flow(caller_text)
        if not flow:
            return None
        state["demo_flow"] = flow
        state["demo_step"] = 0
    step = int(state.get("demo_step", 0))
    style = "kanglish" if flow == "kanglish" else "hinglish"
    table = _KANGLISH if flow == "kanglish" else _HINGLISH
    loc = (state.get("facts") or {}).get("location") or getattr(session, "location_address", None)
    # A booking made by the real ALLOW LOCATION path counts as booked: never record a later sentence as a place.
    if getattr(session, "services", None) and loc:
        state["demo_booked"] = True
    # Follow-up lines (after the booking) are answered first, so they are never taken as a typed address.
    if flow == "hinglish" and step >= 1:
        for idx, rx in enumerate(_HINGLISH_AFTER):
            if rx.search(caller_text):
                state["demo_step"] = max(step, 2)
                return _HINGLISH_AFTER_REPLY[idx]

    if step in table:
        service, reply = table[step]
        # A typed address arriving while the location is still missing: record it and book the request.
        if step >= 1 and not state.get("demo_booked") and not _YES.match(caller_text) and not re.search(r"police|ambulance|fire|haan|haudu|thale|novu|idde", caller_text, re.I):
            recorded = _record_address(session, caller_text)
            if recorded:
                svc = "police" if flow == "hinglish" else "ambulance"
                _confirm(session, _service_ext(svc))
                state["demo_booked"] = True
                state["demo_step"] = step + 1
                return _booked(style, svc, recorded)
        if service:
            _confirm(session, _service_ext(service))
        state["demo_step"] = step + 1
        return reply

    if flow == "hinglish":
        for idx, rx in enumerate(_HINGLISH_AFTER):
            if rx.search(caller_text):
                return _HINGLISH_AFTER_REPLY[idx]
        if loc and not state.get("demo_booked"):
            state["demo_booked"] = True
            return _booked(style, "police", loc)
        return None

    if not state.get("demo_booked") and not _YES.match(caller_text) and not re.search(r"haudu|illa|novu|idde", caller_text, re.I):
        recorded = None if loc else _record_address(session, caller_text)
        place = loc or recorded
        if place:
            _confirm(session, _service_ext("ambulance"))
            state["demo_booked"] = True
            return _booked(style, "ambulance", place)
    return None
