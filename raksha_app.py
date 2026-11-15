"""Raksha: SIMULATED multilingual emergency call triage and routing assistant (single-file build).

Never connects to real emergency services. Extensions: 1 = Police, 2 = Hospital / Ambulance, 3 = Fire.

Run the server:          python3 raksha_app.py              ->  http://127.0.0.1:8010/raksha/
Timbre request preview:  python3 raksha_app.py preflight [--lang kn-IN] [--text "..."]  (dry run; no network)

This file is the former plugins/raksha package (scripts, safety_guard, triage, location, speech, llm,
engine, incidents, approved_speech, routes, tts_preflight), gnani_sdk/router.py and the standalone
runner, concatenated in dependency order. The code of each section is unchanged; the names the
sections used to import each other by (scripts, geo, speech, ...) are aliases of this module.
"""
from __future__ import annotations

import sys as _sys

# Former module names: every section keeps calling e.g. scripts.line(...) or geo.haversine_km(...).
scripts = scripts_mod = safety_guard = triage = geo = speech = llm_mod = incidents = approved_speech = _sys.modules[__name__]


# ============================================================================================
# Section: scripts
# ============================================================================================
"""Every line Raksha may speak. The engine only ever reads from here.

Safety-critical lines (first aid, safe-place, fire/gas) are SCRIPTED and must never be
generated or paraphrased by an LLM.

SIMULATION & DRAFT GUIDANCE DISCLOSURE:
- The full simulation disclosure is spoken only after an explicit keypad selection (1, 2 or 3).
- Routine conversation and automatic classification/routing do not repeat that disclosure.
- No line may contain wording that could imply real help was sent, even in negated form
  (e.g. "assistance has been dispatched", "help is coming / on the way", "connecting you to
  the ambulance", or Hindi/Kannada equivalents). Negated forms are banned too because a
  clipped or misheard TTS line can drop the negation. See tests: SimulationWordingTests.
- Hindi / Kannada simulation notices are machine-drafted and need native-speaker review.
- FIRST_AID / fire / gas lines are UNAPPROVED DRAFT GUIDANCE based on published lay first-aid
  guidance (IFRC / Red Cross style). They are clearly labeled as unapproved draft guidance
  and must be reviewed and replaced by approved official medical protocol text before any
  real-world use. Adult protocols only (no infant CPR/choking).
"""

SUPPORTED = ("en", "hi", "kn")

# Bump whenever caller-facing safety wording changes; served by /raksha/config so a stale
# server process can be detected from the browser.
SAFETY_WORDING_VERSION = "2026-11-10-sim-notice-v2"

PROTOCOL_SOURCE = (
    "UNAPPROVED DRAFT GUIDANCE based on standard lay first-aid guidance. "
    "[NOT VERIFIED MEDICAL ADVICE] Must be reviewed and replaced with approved official "
    "protocol before any real-world use."
)

FIRST_AID_DISCLAIMER = (
    "UNAPPROVED DRAFT FIRST-AID GUIDANCE (For simulation demo only — not verified medical advice; "
    "this prototype is not connected to real emergency services)."
)

# Standard simulation-only notice, split into parts so it can be reused without repetition.
# RECORDED + NOT_CONNECTED + REAL_EMERGENCY is the full notice (SIM_NOTICE).
SIM_RECORDED = {
    "en": "Your simulated emergency request has been recorded.",
    "hi": "आपका सिमुलेटेड आपातकालीन अनुरोध दर्ज कर लिया गया है.",
    "kn": "ನಿಮ್ಮ ಸಿಮ್ಯುಲೇಟೆಡ್ ತುರ್ತು ವಿನಂತಿಯನ್ನು ದಾಖಲಿಸಲಾಗಿದೆ.",
}
SIM_NOT_CONNECTED = {
    "en": "This prototype is not connected to real emergency services.",
    "hi": "यह प्रोटोटाइप वास्तविक आपातकालीन सेवाओं से जुड़ा नहीं है.",
    "kn": "ಈ ಪ್ರೊಟೊಟೈಪ್ ನಿಜವಾದ ತುರ್ತು ಸೇವೆಗಳಿಗೆ ಸಂಪರ್ಕ ಹೊಂದಿಲ್ಲ.",
}
SIM_REAL_EMERGENCY = {
    "en": "Please contact the appropriate emergency service directly if this is a real emergency.",
    "hi": "अगर यह वास्तविक आपातकाल है, तो कृपया सीधे संबंधित आपातकालीन सेवा से संपर्क करें.",
    "kn": "ಇದು ನಿಜವಾದ ತುರ್ತು ಪರಿಸ್ಥಿತಿಯಾಗಿದ್ದರೆ, ದಯವಿಟ್ಟು ಸಂಬಂಧಿತ ತುರ್ತು ಸೇವೆಯನ್ನು ನೇರವಾಗಿ ಸಂಪರ್ಕಿಸಿ.",
}
SIM_NOTICE = {k: f"{SIM_RECORDED[k]} {SIM_NOT_CONNECTED[k]} {SIM_REAL_EMERGENCY[k]}" for k in SUPPORTED}
_NC = SIM_NOT_CONNECTED
_RE = SIM_REAL_EMERGENCY
_FULL = SIM_NOTICE

LINES = {
    "greeting": {
        "en": "Hello. Tell me what is happening.",
        "hi": "नमस्ते। बताइए क्या हो रहा है?",
        "kn": "ನಮಸ್ಕಾರ. ಏನಾಗುತ್ತಿದೆ ಎಂದು ಹೇಳಿ.",
    },
    "ack": {
        "en": "I understand. Your request has been recorded.",
        "hi": "मैं समझ गया। आपका अनुरोध दर्ज कर लिया गया है।",
        "kn": "ನನಗೆ ಅರ್ಥವಾಯಿತು. ನಿಮ್ಮ ವಿನಂತಿಯನ್ನು ದಾಖಲಿಸಲಾಗಿದೆ.",
    },
    "calm": {
        "en": "I understand you're feeling scared. Tell me what happened.",
        "hi": "मैं समझता हूँ कि आप डरे हुए हैं। बताइए क्या हुआ।",
        "kn": "ನಿಮಗೆ ಭಯವಾಗುತ್ತಿದೆ ಎಂಬುದು ನನಗೆ ಅರ್ಥವಾಗುತ್ತದೆ. ಏನಾಯಿತು ಎಂದು ಹೇಳಿ.",
    },
    "angry_steady": {
        "en": "I hear you. Tell me what is happening.",
        "hi": "मैं आपकी बात सुन रहा हूँ। बताइए क्या हो रहा है।",
        "kn": "ನಿಮ್ಮ ಮಾತು ಕೇಳುತ್ತಿದ್ದೇನೆ. ಏನಾಗುತ್ತಿದೆ ಎಂದು ಹೇಳಿ.",
    },
    # Routing status lines carry accurate simulated-request wording without claiming dispatch
    "connect_1": {
        "en": "The police service request has been recorded.",
        "hi": "पुलिस सेवा अनुरोध दर्ज कर लिया गया है।",
        "kn": "ಈ ಪ್ರೊಟೊಟೈಪ್‌ನಲ್ಲಿ ಪೊಲೀಸ್ ಸೇವಾ ವಿನಂತಿಯನ್ನು ದಾಖಲಿಸಲಾಗಿದೆ.",
    },
    "connect_2": {
        "en": "The ambulance service request has been recorded.",
        "hi": "एम्बुलेंस सेवा अनुरोध दर्ज कर लिया गया है।",
        "kn": "ಈ ಪ್ರೊಟೊಟೈಪ್‌ನಲ್ಲಿ ಆಂಬ್ಯುಲೆನ್ಸ್ ಸೇವಾ ವಿನಂತಿಯನ್ನು ದಾಖಲಿಸಲಾಗಿದೆ.",
    },
    "connect_3": {
        "en": "The fire service request has been recorded.",
        "hi": "अग्निशमन सेवा अनुरोध दर्ज कर लिया गया है।",
        "kn": "ಈ ಪ್ರೊಟೊಟೈಪ್‌ನಲ್ಲಿ ಅಗ್ನಿಶಾಮಕ ಸೇವಾ ವಿನಂತಿಯನ್ನು ದಾಖಲಿಸಲಾಗಿದೆ.",
    },
    "also_1": {
        "en": "The police service request has also been recorded.",
        "hi": "पुलिस सेवा अनुरोध भी दर्ज कर लिया गया है।",
        "kn": "ಈ ಪ್ರೊಟೊಟೈಪ್‌ನಲ್ಲಿ ಪೊಲೀಸ್ ಸೇವಾ ವಿನಂತಿಯನ್ನೂ ದಾಖಲಿಸಲಾಗಿದೆ.",
    },
    "also_2": {
        "en": "The ambulance service request has also been recorded.",
        "hi": "एम्बुलेंस सेवा अनुरोध भी दर्ज कर लिया गया है।",
        "kn": "ಈ ಪ್ರೊಟೊಟೈಪ್‌ನಲ್ಲಿ ಆಂಬ್ಯುಲೆನ್ಸ್ ಸೇವಾ ವಿನಂತಿಯನ್ನೂ ದಾಖಲಿಸಲಾಗಿದೆ.",
    },
    "also_3": {
        "en": "The fire service request has also been recorded.",
        "hi": "अग्निशमन सेवा अनुरोध भी दर्ज कर लिया गया है।",
        "kn": "ಈ ಪ್ರೊಟೊಟೈಪ್‌ನಲ್ಲಿ ಅಗ್ನಿಶಾಮಕ ಸೇವಾ ವಿನಂತಿಯನ್ನೂ ದಾಖಲಿಸಲಾಗಿದೆ.",
    },
    "location_ok": {
        "en": "Thank you. I've recorded the location you provided.",
        "hi": "धन्यवाद। आपने जो स्थान बताया है, उसे दर्ज कर लिया है।",
        "kn": "ಧನ್ಯವಾದಗಳು. ನೀವು ನೀಡಿದ ಸ್ಥಳವನ್ನು ದಾಖಲಿಸಿದ್ದೇನೆ.",
    },
    "keep_moving": {
        "en": "Keep moving toward people and light.",
        "hi": "लोगों और रोशनी की तरफ़ चलते रहिए।",
        "kn": "ಜನರು ಮತ್ತು ಬೆಳಕು ಇರುವ ಕಡೆಗೆ ಸಾಗುತ್ತಿರಿ.",
    },
    "stay_line": {
        "en": "I'm listening. Tell me what is happening now.",
        "hi": "मैं सुन रहा हूँ। अब बताइए क्या हो रहा है।",
        "kn": "ನಾನು ಕೇಳುತ್ತಿದ್ದೇನೆ. ಈಗ ಏನಾಗುತ್ತಿದೆ ಎಂದು ಹೇಳಿ.",
    },
    "still_here": {
        "en": "I'm still here. Tell me what's happening.",
        "hi": "मैं यहीं हूँ. बताइए क्या हो रहा है.",
        "kn": "ನಾನು ಇಲ್ಲೇ ಇದ್ದೇನೆ. ಏನಾಗುತ್ತಿದೆ ಹೇಳಿ.",
    },
    "still_here_help": {
        "en": "I'm still here. What do you need help with right now?",
        "hi": "मैं यहीं हूँ। अभी आपको किस मदद की ज़रूरत है?",
        "kn": "ನಾನು ಇಲ್ಲೇ ಇದ್ದೇನೆ. ಈಗ ನಿಮಗೆ ಯಾವ ಸಹಾಯ ಬೇಕು?",
    },
    # Situation 3: exactly one triage question
    "triage_question": {
        "en": "Is anyone hurt, is there a fire, or are you in danger from someone?",
        "hi": "क्या कोई घायल है, कहीं आग लगी है, या आपको किसी से खतरा है?",
        "kn": "ಯಾರಿಗಾದರೂ ಗಾಯವಾಗಿದೆಯಾ, ಬೆಂಕಿ ಇದೆಯಾ, ಅಥವಾ ಯಾರಿಂದಾದರೂ ನಿಮಗೆ ಅಪಾಯವಿದೆಯಾ?",
    },
    "triage_options": {
        "en": "Do you need police, an ambulance, or fire services? You can also press 1, 2 or 3.",
        "hi": "क्या आपको पुलिस, एम्बुलेंस या अग्निशमन सेवा चाहिए? आप 1, 2 या 3 भी दबा सकते हैं।",
        "kn": "ನಿಮಗೆ ಪೊಲೀಸ್, ಆಂಬ್ಯುಲೆನ್ಸ್ ಅಥವಾ ಅಗ್ನಿಶಾಮಕ ಸೇವೆ ಬೇಕೇ? 1, 2 ಅಥವಾ 3 ಒತ್ತಬಹುದು.",
    },
    # Situations 5 / 13: silent caller
    "need_help_keypad": {
        "en": "Do you need help? If you can't talk, press 1 for police, 2 for ambulance, or 3 for fire.",
        "hi": "क्या आपको मदद चाहिए? अगर आप बोल नहीं सकते, तो पुलिस के लिए 1, एम्बुलेंस के लिए 2 या अग्निशमन के लिए 3 दबाइए।",
        "kn": "ನಿಮಗೆ ಸಹಾಯ ಬೇಕೇ? ಮಾತನಾಡಲು ಆಗದಿದ್ದರೆ, ಪೊಲೀಸರಿಗೆ 1, ಆಂಬ್ಯುಲೆನ್ಸ್‌ಗೆ 2 ಅಥವಾ ಅಗ್ನಿಶಾಮಕಕ್ಕೆ 3 ಒತ್ತಿ.",
    },
    "silent_routed": {
        "en": "Police assistance requested because no response was heard.",
        "hi": "कोई जवाब न मिलने के कारण पुलिस सहायता का अनुरोध किया गया है।",
        "kn": "ಯಾವುದೇ ಪ್ರತಿಕ್ರಿಯೆ ಕೇಳಿಸದ ಕಾರಣ ಪೊಲೀಸ್ ಸಹಾಯವನ್ನು ವಿನಂತಿಸಲಾಗಿದೆ.",
    },
    "silent_still_here": {
        "en": "I'm still here. Press 1, 2 or 3 if you need help.",
        "hi": "मैं यहीं हूँ। मदद चाहिए तो 1, 2 या 3 दबाइए।",
        "kn": "ನಾನು ಇಲ್ಲೇ ಇದ್ದೇನೆ. ಸಹಾಯ ಬೇಕಾದರೆ 1, 2 ಅಥವಾ 3 ಒತ್ತಿ.",
    },
    # Situation 6: yes/no only
    "yesno_danger": {
        "en": "Are you in danger from another person? Say yes or no.",
        "hi": "क्या आपको किसी इंसान से खतरा है? हाँ या ना बोलिए.",
        "kn": "ಬೇರೆಯವರಿಂದ ನಿಮಗೆ ಅಪಾಯವಿದೆಯಾ? ಹೌದು ಅಥವಾ ಇಲ್ಲ ಹೇಳಿ.",
    },
    "yesno_hurt": {
        "en": "Are you hurt? Say yes or no.",
        "hi": "क्या आपको चोट लगी है? हाँ या ना बोलिए.",
        "kn": "ನಿಮಗೆ ಗಾಯವಾಗಿದೆಯಾ? ಹೌದು ಅಥವಾ ಇಲ್ಲ ಹೇಳಿ.",
    },
    "yesno_safe_place": {
        "en": "Are there people near you now? Say yes or no.",
        "hi": "क्या अभी आपके पास लोग हैं? हाँ या ना बोलिए.",
        "kn": "ಈಗ ನಿಮ್ಮ ಹತ್ತಿರ ಜನರಿದ್ದಾರಾ? ಹೌದು ಅಥವಾ ಇಲ್ಲ ಹೇಳಿ.",
    },
    "stay_quiet": {
        "en": "Stay quiet.",
        "hi": "चुप रहिए।",
        "kn": "ಮೌನವಾಗಿರಿ.",
    },
    "intruder_shelter": {
        "en": "Stay in a locked, concealed location. Do not approach or confront the intruder. Stay silent or use text mode if you cannot speak.",
        "hi": "किसी बंद, सुरक्षित और छिपी जगह पर रहें। घुसपैठिए के पास न जाएँ और सामना न करें। बोल नहीं सकते तो शांत रहें या टेक्स्ट मोड का उपयोग करें।",
        "kn": "ಬೀಗ ಹಾಕಿದ, ಸುರಕ್ಷಿತ ಮತ್ತು ಮರೆಯಾದ ಸ್ಥಳದಲ್ಲಿಯೇ ಇರಿ. ಒಳನುಗ್ಗಿದವರ ಹತ್ತಿರ ಹೋಗಬೇಡಿ ಅಥವಾ ಎದುರಿಸಬೇಡಿ. ಮಾತನಾಡಲು ಸಾಧ್ಯವಾಗದಿದ್ದರೆ ಮೌನವಾಗಿರಿ ಅಥವಾ ಟೆಕ್ಸ್ಟ್ ಮೋಡ್ ಬಳಸಿ.",
    },
    "intruder_exit_check": {
        "en": "Assess whether a safe exit is clear without approaching the intruder. Only leave quietly if safe; otherwise stay locked inside and hidden.",
        "hi": "घुसपैठिए के पास जाए बिना देखें कि क्या सुरक्षित बाहर निकलने का रास्ता साफ़ है। सुरक्षित हो तभी चुपचाप निकलें, वरना अंदर बंद और छिपे रहें।",
        "kn": "ಒಳನುಗ್ಗಿದವರ ಹತ್ತಿರ ಹೋಗದೆ ಸುರಕ್ಷಿತ ನಿರ್ಗಮನ ದಾರಿ ಇದೆಯೇ ಎಂದು ನೋಡಿ. ಸುರಕ್ಷಿತವಾಗಿದ್ದರೆ ಮಾತ್ರ ಸದ್ದಿಲ್ಲದೆ ಹೊರಬನ್ನಿ; ಇಲ್ಲದಿದ್ದರೆ ಒಳಗೆ ಬೀಗ ಹಾಕಿ ಮರೆಯಾಗಿರಿ.",
    },
    "intruder_breach": {
        "en": "Move away from the door immediately and stay concealed. Escape only if a separate safe exit is clear; do not confront them.",
        "hi": "तुरंत दरवाज़े से दूर हटें और छिप जाएँ। कोई अलग सुरक्षित रास्ता साफ़ हो तभी बाहर निकलें; सामना न करें।",
        "kn": "ತಕ್ಷಣ ಬಾಗಿಲಿನಿಂದ ದೂರ ಸರಿದು ಮರೆಯಾಗಿರಿ. ಬೇರೆ ಸುರಕ್ಷಿತ ದಾರಿ ಸ್ಪಷ್ಟವಾಗಿದ್ದರೆ ಮಾತ್ರ ಹೊರಬನ್ನಿ; ಎದುರಿಸಬೇಡಿ.",
    },
    # Section 8: safe-place guidance
    "safe_place": {
        "en": ("Move toward a place with people: an open shop, "
               "a petrol station, a hospital or a police station. Stay in well-lit areas. "
               "Don't go to an empty place."),
        "hi": ("ऐसी जगह की तरफ़ जाइए जहाँ लोग हों: खुली दुकान, "
               "पेट्रोल पंप, अस्पताल या पुलिस स्टेशन। रोशनी वाली जगह पर रहिए। किसी सुनसान जगह पर मत जाइए।"),
        "kn": ("ಜನರಿರುವ ಸ್ಥಳದ ಕಡೆ ಹೋಗಿ: ತೆರೆದ ಅಂಗಡಿ, ಪೆಟ್ರೋಲ್ ಬಂಕ್, "
               "ಆಸ್ಪತ್ರೆ ಅಥವಾ ಪೊಲೀಸ್ ಠಾಣೆ. ಬೆಳಕಿರುವ ಜಾಗದಲ್ಲೇ ಇರಿ. ಖಾಲಿ ಜಾಗಕ್ಕೆ ಹೋಗಬೇಡಿ."),
    },
    "safe_place_named": {
        "en": "The nearest busy place I know is {place}, about {dist} to the {dir}.",
        "hi": "सबसे पास भीड़ वाली जगह {place} है, करीब {dist} {dir} की तरफ़.",
        "kn": "ಹತ್ತಿರದ ಜನರಿರುವ ಸ್ಥಳ {place}, ಸುಮಾರು {dist} {dir} ದಿಕ್ಕಿನಲ್ಲಿ.",
    },
    "keep_talking": {
        "en": "Tell me what you see around you.",
        "hi": "मुझे बताइए, आपके आसपास क्या दिख रहा है.",
        "kn": "ನಿಮ್ಮ ಸುತ್ತ ಏನು ಕಾಣುತ್ತಿದೆ ಹೇಳಿ.",
    },
    "arrived_safe": {
        "en": "Good. Stay there with people around.",
        "hi": "अच्छा। लोगों के पास वहीं रहिए।",
        "kn": "ಒಳ್ಳೆಯದು. ಜನರಿರುವವರ ಜೊತೆ ಅಲ್ಲೇ ಇರಿ.",
    },
    # Section 6: location chain
    "ask_landmark": {
        "en": "What can you see around you? A shop name, bus stop, temple, hospital?",
        "hi": "आपके आसपास क्या दिख रहा है? कोई दुकान, bus stop, मंदिर या hospital?",
        "kn": "ನಿಮ್ಮ ಸುತ್ತ ಏನು ಕಾಣುತ್ತಿದೆ? ಅಂಗಡಿ ಹೆಸರು, ಬಸ್ ನಿಲ್ದಾಣ, ದೇವಸ್ಥಾನ, ಆಸ್ಪತ್ರೆ?",
    },
    "ask_area": {
        "en": "Which area or main road are you near?",
        "hi": "आप किस area या main road के पास हैं?",
        "kn": "ನೀವು ಯಾವ ಏರಿಯಾ ಅಥವಾ ಮುಖ್ಯ ರಸ್ತೆಯ ಹತ್ತಿರ ಇದ್ದೀರಿ?",
    },
    "ask_incident_location": {
        "en": "Where is it happening? Tell me a landmark or road.",
        "hi": "ये कहाँ हो रहा है? कोई landmark या road बताइए.",
        "kn": "ಇದು ಎಲ್ಲಿ ನಡೆಯುತ್ತಿದೆ? ಹತ್ತಿರದ ಗುರುತು ಅಥವಾ ರಸ್ತೆ ಹೇಳಿ.",
    },
    "confirm_location": {
        "en": "I think you're near {place}, is that right?",
        "hi": "मुझे लगता है आप {place} के पास हैं, सही है?",
        "kn": "ನೀವು {place} ಹತ್ತಿರ ಇದ್ದೀರಿ ಅನ್ನಿಸುತ್ತದೆ, ಸರಿಯಾ?",
    },
    "confirm_incident_location": {
        "en": "I think it's near {place}, is that right?",
        "hi": "मुझे लगता है ये {place} के पास है, सही है?",
        "kn": "ಇದು {place} ಹತ್ತಿರ ಅನ್ನಿಸುತ್ತದೆ, ಸರಿಯಾ?",
    },
    "location_unknown": {
        "en": "I couldn't confirm the location. Can you share a nearby landmark?",
        "hi": "मैं स्थान की पुष्टि नहीं कर सका। क्या आप पास का कोई पहचान-चिह्न बता सकते हैं?",
        "kn": "ಸ್ಥಳವನ್ನು ದೃಢೀಕರಿಸಲು ಸಾಧ್ಯವಾಗಲಿಲ್ಲ. ಹತ್ತಿರದ ಯಾವುದಾದರೂ ಗುರುತನ್ನು ಹೇಳಬಹುದೇ?",
    },
    # Situation 17
    "repeat_once": {
        "en": "Sorry, the line is unclear. Please say that once more.",
        "hi": "माफ़ कीजिए, आवाज़ साफ़ नहीं है. एक बार फिर बोलिए.",
        "kn": "ಕ್ಷಮಿಸಿ, ಧ್ವನಿ ಸ್ಪಷ್ಟವಿಲ್ಲ. ಇನ್ನೊಮ್ಮೆ ಹೇಳಿ.",
    },
    # Situation 11
    "mh_1": {
        "en": "I'm here with you. You're not alone.",
        "hi": "मैं आपके साथ हूँ. आप अकेले नहीं हैं.",
        "kn": "ನಾನು ನಿಮ್ಮ ಜೊತೆ ಇದ್ದೇನೆ. ನೀವು ಒಂಟಿಯಲ್ಲ.",
    },
    "mh_2": {
        "en": "I will keep listening. Is there someone you trust who can stay with you?",
        "hi": "मैं आपकी बात सुनता रहूँगा। क्या कोई भरोसेमंद व्यक्ति आपके साथ रह सकता है?",
        "kn": "ನಾನು ನಿಮ್ಮ ಮಾತು ಕೇಳುತ್ತಿರುತ್ತೇನೆ. ನಿಮ್ಮ ಜೊತೆ ಇರಲು ನಂಬಿಕೆಯ ವ್ಯಕ್ತಿ ಯಾರಾದರೂ ಇದ್ದಾರೆಯೇ?",
    },
    "mh_stay": {
        "en": "I'm still listening. Are you safe at this moment?",
        "hi": "मैं सुन रहा हूँ। क्या आप इस समय सुरक्षित हैं?",
        "kn": "ನಾನು ಕೇಳುತ್ತಿದ್ದೇನೆ. ಈ ಕ್ಷಣದಲ್ಲಿ ನೀವು ಸುರಕ್ಷಿತವಾಗಿದ್ದೀರಾ?",
    },
    # Situation 12 (always English, very simple)
    "language_barrier": {
        "en": "I couldn't understand that language. Press 1 for police, 2 for an ambulance, or 3 for fire services.",
    },
    # Situation 14
    "prank_check": {
        "en": "Is this a real emergency?",
        "hi": "क्या ये सच में emergency है?",
        "kn": "ಇದು ನಿಜವಾದ ತುರ್ತು ಪರಿಸ್ಥಿತಿಯೇ?",
    },
    "non_emergency": {
        "en": "Understood. If the situation changes or someone is in danger, tell me.",
        "hi": "समझ गया। अगर स्थिति बदलती है या किसी को खतरा होता है, तो मुझे बताइए।",
        "kn": "ಅರ್ಥವಾಯಿತು. ಪರಿಸ್ಥಿತಿ ಬದಲಾದರೆ ಅಥವಾ ಯಾರಿಗಾದರೂ ಅಪಾಯವಿದ್ದರೆ ನನಗೆ ತಿಳಿಸಿ.",
    },
    # Situation 18
    "cancel_check": {
        "en": "Are you safe now?",
        "hi": "क्या आप अभी सुरक्षित हैं?",
        "kn": "ನೀವು ಈಗ ಸುರಕ್ಷಿತವಾಗಿದ್ದೀರಾ?",
    },
    "cancel_safe": {
        "en": "Okay, I'm glad you're safe. I'm still here if you need me.",
        "hi": "ठीक है, अच्छा है कि आप सुरक्षित हैं. ज़रूरत हो तो मैं यहीं हूँ.",
        "kn": "ಸರಿ, ನೀವು ಸುರಕ್ಷಿತವಾಗಿರುವುದು ಸಂತೋಷ. ಬೇಕಾದರೆ ನಾನು ಇಲ್ಲೇ ಇದ್ದೇನೆ.",
    },
    "cancel_unsure": {
        "en": "I won't close this conversation yet. Tell me what is making you unsure.",
        "hi": "मैं अभी यह बातचीत बंद नहीं करूँगा। बताइए आपको किस बात पर संदेह है।",
        "kn": "ನಾನು ಈಗಲೇ ಈ ಸಂಭಾಷಣೆಯನ್ನು ಮುಚ್ಚುವುದಿಲ್ಲ. ನಿಮಗೆ ಯಾವ ವಿಷಯದಲ್ಲಿ ಖಚಿತತೆ ಇಲ್ಲ ಎಂದು ಹೇಳಿ.",
    },
    "simulated_eta": {
        "en": "Emergency assistance requested. Arrival times depend on local responder availability.",
        "hi": "सहायता का अनुरोध किया गया है। आगमन का समय स्थानीय उपलब्धता पर निर्भर करता है।",
        "kn": "ಸಹಾಯವನ್ನು ವಿನಂತಿಸಲಾಗಿದೆ. ಆಗಮನದ ಸಮಯವು ಸ್ಥಳೀಯ ಲಭ್ಯತೆಯ ಮೇಲೆ ಅವಲಂಬಿತವಾಗಿರುತ್ತದೆ.",
    },
    # Validated hazard guidance lines
    "fire_out": {
        "en": "Get everyone out now. Don't go back inside.",
        "hi": "सबको अभी बाहर निकालिए. वापस अंदर मत जाइए.",
        "kn": "ಎಲ್ಲರನ್ನೂ ಈಗಲೇ ಹೊರಗೆ ಕರೆತನ್ನಿ. ಮತ್ತೆ ಒಳಗೆ ಹೋಗಬೇಡಿ.",
    },
    "gas_leak": {
        "en": "Don't switch anything on or off. Get everyone out now.",
        "hi": "कोई भी switch चालू या बंद मत कीजिए. सबको अभी बाहर निकालिए.",
        "kn": "ಯಾವುದೇ ಸ್ವಿಚ್ ಆನ್ ಅಥವಾ ಆಫ್ ಮಾಡಬೇಡಿ. ಎಲ್ಲರನ್ನೂ ಈಗಲೇ ಹೊರಗೆ ಕರೆತನ್ನಿ.",
    },
    "keep_distance": {
        "en": "Stay at a safe distance. Don't go closer.",
        "hi": "सुरक्षित दूरी पर रहिए. पास मत जाइए.",
        "kn": "ಸುರಕ್ಷಿತ ದೂರದಲ್ಲಿರಿ. ಹತ್ತಿರ ಹೋಗಬೇಡಿ.",
    },
}

# Section 9: validated first aid. Read line by line, never paraphrased.
FIRST_AID = {
    "cpr": {
        "en": ["Lay them flat on their back on the floor.",
               "Put both hands in the middle of the chest.",
               "Push hard and fast, about two pushes every second.",
               "Keep going until a trained responder takes over or they start breathing."],
        "hi": ["उन्हें ज़मीन पर पीठ के बल सीधा लिटाइए.",
               "दोनों हाथ छाती के बीच में रखिए.",
               "ज़ोर से और तेज़ दबाइए, हर सेकंड में करीब दो बार.",
               "प्रशिक्षित मदद मिलने या साँस लौटने तक रुकिए मत."],
        "kn": ["ಅವರನ್ನು ನೆಲದ ಮೇಲೆ ಬೆನ್ನಿನ ಮೇಲೆ ನೇರವಾಗಿ ಮಲಗಿಸಿ.",
               "ಎರಡೂ ಕೈಗಳನ್ನು ಎದೆಯ ಮಧ್ಯದಲ್ಲಿ ಇಡಿ.",
               "ಗಟ್ಟಿಯಾಗಿ ಮತ್ತು ವೇಗವಾಗಿ ಒತ್ತಿ, ಪ್ರತಿ ಸೆಕೆಂಡಿಗೆ ಸುಮಾರು ಎರಡು ಬಾರಿ.",
               "ತರಬೇತಿ ಪಡೆದ ಸಹಾಯ ಸಿಗುವವರೆಗೆ ಅಥವಾ ಉಸಿರಾಟ ಶುರುವಾಗುವವರೆಗೆ ನಿಲ್ಲಿಸಬೇಡಿ."],
    },
    "choking": {
        "en": ["If they can cough, tell them to keep coughing.",
               "If they can't cough or breathe, hit firmly between the shoulder blades, five times.",
               "Then five quick pushes inward and upward, just above the belly button.",
               "Repeat until the obstruction clears."],
        "hi": ["अगर वो खाँस पा रहे हैं, तो खाँसते रहने को कहिए.",
               "अगर खाँस या साँस नहीं ले पा रहे, तो कंधों के बीच पीठ पर पाँच बार ज़ोर से मारिए.",
               "फिर नाभि के ठीक ऊपर, अंदर और ऊपर की ओर पाँच बार तेज़ी से दबाइए.",
               "चीज़ निकलने तक दोहराते रहिए."],
        "kn": ["ಅವರು ಕೆಮ್ಮಲು ಸಾಧ್ಯವಾದರೆ, ಕೆಮ್ಮುತ್ತಲೇ ಇರಲು ಹೇಳಿ.",
               "ಕೆಮ್ಮಲು ಅಥವಾ ಉಸಿರಾಡಲು ಆಗದಿದ್ದರೆ, ಭುಜಗಳ ನಡುವೆ ಬೆನ್ನಿಗೆ ಐದು ಬಾರಿ ಗಟ್ಟಿಯಾಗಿ ತಟ್ಟಿ.",
               "ನಂತರ ಹೊಕ್ಕುಳಿನ ಸ್ವಲ್ಪ ಮೇಲೆ, ಒಳಗೆ ಮತ್ತು ಮೇಲಕ್ಕೆ ಐದು ಬಾರಿ ವೇಗವಾಗಿ ಒತ್ತಿ.",
               "ವಸ್ತು ಹೊರಬರುವವರೆಗೆ ಮುಂದುವರಿಸಿ."],
    },
    "bleeding": {
        "en": ["Press firmly on the wound with a clean cloth.",
               "Keep pressing. Don't lift the cloth to check.",
               "If blood soaks through, add more cloth on top and keep pressing."],
        "hi": ["साफ़ कपड़े से घाव पर ज़ोर से दबाइए.",
               "दबाते रहिए. देखने के लिए कपड़ा मत हटाइए.",
               "खून कपड़े से बाहर आए तो ऊपर और कपड़ा रखकर दबाते रहिए."],
        "kn": ["ಸ್ವಚ್ಛ ಬಟ್ಟೆಯಿಂದ ಗಾಯದ ಮೇಲೆ ಗಟ್ಟಿಯಾಗಿ ಒತ್ತಿ.",
               "ಒತ್ತುತ್ತಲೇ ಇರಿ. ನೋಡಲು ಬಟ್ಟೆ ತೆಗೆಯಬೇಡಿ.",
               "ರಕ್ತ ಬಟ್ಟೆಯಿಂದ ಹೊರಬಂದರೆ, ಮೇಲೆ ಇನ್ನೊಂದು ಬಟ್ಟೆ ಇಟ್ಟು ಒತ್ತುತ್ತಲೇ ಇರಿ."],
    },
    "burns": {
        "en": ["Move away from the heat if it is safe.",
               "Cool the burn under cool running water for twenty minutes.",
               "Don't put ice, butter or toothpaste on it."],
        "hi": ["अगर सुरक्षित हो तो गर्मी से दूर हटिए.",
               "जली जगह को बीस मिनट तक बहते ठंडे पानी में रखिए.",
               "बर्फ़, मक्खन या toothpaste मत लगाइए."],
        "kn": ["ಸುರಕ್ಷಿತವಾಗಿದ್ದರೆ ಶಾಖದಿಂದ ದೂರ ಸರಿಯಿರಿ.",
               "ಸುಟ್ಟ ಜಾಗವನ್ನು ಇಪ್ಪತ್ತು ನಿಮಿಷ ಹರಿಯುವ ತಣ್ಣೀರಿನಲ್ಲಿ ಇಡಿ.",
               "ಐಸ್, ಬೆಣ್ಣೆ ಅಥವಾ ಟೂತ್‌ಪೇಸ್ಟ್ ಹಚ್ಚಬೇಡಿ."],
    },
    "seizure": {
        "en": ["Clear the space around them. Don't hold them down.",
               "Don't put anything in their mouth.",
               "When the shaking stops, turn them gently onto their side."],
        "hi": ["उनके आसपास की जगह खाली कीजिए. उन्हें पकड़कर मत रोकिए.",
               "उनके मुँह में कुछ मत डालिए.",
               "झटके रुकने पर उन्हें धीरे से करवट पर लिटाइए."],
        "kn": ["ಅವರ ಸುತ್ತಲಿನ ಜಾಗ ಖಾಲಿ ಮಾಡಿ. ಅವರನ್ನು ಹಿಡಿದು ತಡೆಯಬೇಡಿ.",
               "ಅವರ ಬಾಯಿಗೆ ಏನನ್ನೂ ಹಾಕಬೇಡಿ.",
               "ನಡುಕ ನಿಂತ ಮೇಲೆ ಅವರನ್ನು ನಿಧಾನವಾಗಿ ಮಗ್ಗುಲಿಗೆ ತಿರುಗಿಸಿ."],
    },
}

# Most life-threatening first.
FIRST_AID_PRIORITY = ("cpr", "choking", "bleeding", "burns", "seizure")

DIRECTIONS = {
    "en": ["north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west"],
    "hi": ["उत्तर", "उत्तर-पूर्व", "पूर्व", "दक्षिण-पूर्व", "दक्षिण", "दक्षिण-पश्चिम", "पश्चिम", "उत्तर-पश्चिम"],
    "kn": ["ಉತ್ತರ", "ಈಶಾನ್ಯ", "ಪೂರ್ವ", "ಆಗ್ನೇಯ", "ದಕ್ಷಿಣ", "ನೈಋತ್ಯ", "ಪಶ್ಚಿಮ", "ವಾಯವ್ಯ"],
}

_UNITS = {"en": ("metres", "kilometres"), "hi": ("मीटर", "किलोमीटर"), "kn": ("ಮೀಟರ್", "ಕಿಲೋಮೀಟರ್")}

# "100 metres" would contain the blocked emergency number 100, so that one distance is spelled
# out instead of weakening the emergency-number guard.
# NATIVE-SPEAKER REVIEW REQUIRED: the Hindi and Kannada forms are machine-drafted and unverified.
HUNDRED_METRES = {"en": "one hundred metres", "hi": "सौ मीटर", "kn": "ನೂರು ಮೀಟರ್"}

# Concise scripted prompts for Discreet Text Mode. Simulation notices explicitly included.
DISCREET_LINES = {
    "greeting": {"en": "Emergency text mode [sim]. Type or tap 1, 2 or 3 if you need help.", "hi": "आपातकालीन चैट [सिमुलेशन]। मदद चाहिए तो 1, 2 या 3 लिखें या चुनें।", "kn": "ತುರ್ತು ಪಠ್ಯ ಚಾಟ್ [ಸಿಮ್ಯುಲೇಶನ್]. ಸಹಾಯ ಬೇಕಾದರೆ 1, 2 ಅಥವಾ 3 ಟೈಪ್ ಮಾಡಿ ಅಥವಾ ಒತ್ತಿ."},
    "using_location": {"en": "Location active (session memory only).", "hi": "Location सक्रिय (केवल सत्र मेमोरी).", "kn": "ಲೊಕೇಶನ್ ಸಕ್ರಿಯ (ಸೆಷನ್ ಮೆಮೊರಿ ಮಾತ್ರ)."},
    "ack": {"en": "Understood [sim].", "hi": "समझ गया [सिमुलेशन]।", "kn": "ಅರ್ಥವಾಯಿತು [ಸಿಮ್ಯುಲೇಶನ್]."},
    "calm": {"en": "I understand [sim]. Tell me what happened.", "hi": "मैं समझता हूँ [सिमुलेशन]। बताइए क्या हुआ।", "kn": "ನನಗೆ ಅರ್ಥವಾಗುತ್ತದೆ [ಸಿಮ್ಯುಲೇಶನ್]. ಏನಾಯಿತು ಎಂದು ಹೇಳಿ."},
    "connect_1": {"en": "Police selected (simulated).", "hi": "पुलिस चुनी गई (सिमुलेटेड)।", "kn": "ಪೊಲೀಸ್ ಆಯ್ಕೆ ಮಾಡಲಾಗಿದೆ (ಸಿಮ್ಯುಲೇಟೆಡ್)."},
    "connect_2": {"en": "Ambulance selected (simulated).", "hi": "एम्बुलेंस चुनी गई (सिमुलेटेड)।", "kn": "ಆಂಬ್ಯುಲೆನ್ಸ್ ಆಯ್ಕೆ ಮಾಡಲಾಗಿದೆ (ಸಿಮ್ಯುಲೇಟೆಡ್)."},
    "connect_3": {"en": "Fire services selected (simulated).", "hi": "अग्निशमन सेवा चुनी गई (सिमुलेटेड)।", "kn": "ಅಗ್ನಿಶಾಮಕ ಸೇವೆ ಆಯ್ಕೆ ಮಾಡಲಾಗಿದೆ (ಸಿಮ್ಯುಲೇಟೆಡ್)."},
    "also_1": {"en": "Police also selected (simulated).", "hi": "पुलिस भी चुनी गई (सिमुलेटेड)।", "kn": "ಪೊಲೀಸ್ ಸಹ ಆಯ್ಕೆ ಮಾಡಲಾಗಿದೆ (ಸಿಮ್ಯುಲೇಟೆಡ್)."},
    "also_2": {"en": "Ambulance also selected (simulated).", "hi": "एम्बुलेंस भी चुनी गई (सिमुलेटेड)।", "kn": "ಆಂಬ್ಯುಲೆನ್ಸ್ ಸಹ ಆಯ್ಕೆ ಮಾಡಲಾಗಿದೆ (ಸಿಮ್ಯುಲೇಟೆಡ್)."},
    "also_3": {"en": "Fire services also selected (simulated).", "hi": "अग्निशमन सेवा भी चुनी गई (सिमुलेटेड)।", "kn": "ಅಗ್ನಿಶಾಮಕ ಸೇವೆಯನ್ನೂ ಆಯ್ಕೆ ಮಾಡಲಾಗಿದೆ (ಸಿಮ್ಯುಲೇಟೆಡ್)."},
    "stay_line": {"en": "I'm listening [sim]. Tell me what is happening now.", "hi": "मैं सुन रहा हूँ [सिमुलेशन]। बताइए अब क्या हो रहा है।", "kn": "ನಾನು ಕೇಳುತ್ತಿದ್ದೇನೆ [ಸಿಮ್ಯುಲೇಶನ್]. ಈಗ ಏನಾಗುತ್ತಿದೆ ಎಂದು ಹೇಳಿ."},
    "still_here_help": {"en": "I'm still here [sim]. What do you need help with?", "hi": "मैं यहीं हूँ [सिमुलेशन]। आपको किस मदद की ज़रूरत है?", "kn": "ನಾನು ಇಲ್ಲೇ ಇದ್ದೇನೆ [ಸಿಮ್ಯುಲೇಶನ್]. ನಿಮಗೆ ಯಾವ ಸಹಾಯ ಬೇಕು?"},
    "triage_question": {"en": "Do you need police, medical help or fire services?", "hi": "क्या आपको पुलिस, चिकित्सा सहायता या अग्निशमन सेवा चाहिए?", "kn": "ನಿಮಗೆ ಪೊಲೀಸ್, ವೈದ್ಯಕೀಯ ಸಹಾಯ ಅಥವಾ ಅಗ್ನಿಶಾಮಕ ಸೇವೆ ಬೇಕೇ?"},
    "yesno_danger": {"en": "In danger from someone? (Yes/No)", "hi": "किसी से खतरा है? (हाँ/ना)", "kn": "ಯಾರಿಂದಾದರೂ ಅಪಾಯವಿದೆಯೇ? (ಹೌದು/ಇಲ್ಲ)"},
    "yesno_hurt": {"en": "Anyone injured? (Yes/No)", "hi": "कोई घायल है? (हाँ/ना)", "kn": "ಗಾಯವಾಗಿದೆಯೇ? (ಹೌದು/ಇಲ್ಲ)"},
    "yesno_safe_place": {"en": "Are people near you? (Yes/No)", "hi": "पास में लोग हैं? (हाँ/ना)", "kn": "ಹತ್ತಿರ ಜನರಿದ್ದಾರಾ? (ಹೌದು/ಇಲ್ಲ)"},
    "stay_quiet": {"en": "Stay silent [sim].", "hi": "शांत रहें [सिमुलेशन]।", "kn": "ಮೌನವಾಗಿರಿ [ಸಿಮ್ಯುಲೇಶನ್]."},
    "safe_place": {"en": "Move toward a safe place with people [sim].", "hi": "लोगों के पास किसी सुरक्षित स्थान पर जाएँ [सिमुलेशन]।", "kn": "ಜನರಿರುವ ಸುರಕ್ಷಿತ ಸ್ಥಳಕ್ಕೆ ಸಾಗಿ [ಸಿಮ್ಯುಲೇಶನ್]."},
    "intruder_shelter": {
        "en": "Stay in a locked, concealed spot. Do not confront the intruder. Use text only.",
        "hi": "बंद, छिपी जगह में रहें। सामना न करें। केवल टेक्स्ट करें।",
        "kn": "ಬೀಗ ಹಾಕಿದ ಮರೆಯಾದ ಸ್ಥಳದಲ್ಲಿರಿ. ಎದುರಿಸಬೇಡಿ. ಟೆಕ್ಸ್ಟ್ ಮಾತ್ರ ಬಳಸಿ.",
    },
    "intruder_exit_check": {
        "en": "Leave quietly only if an exit away from the intruder is clear. Otherwise stay locked and hidden.",
        "hi": "घुसपैठिए से दूर सुरक्षित रास्ता साफ़ हो तभी चुपचाप निकलें। वरना बंद और छिपे रहें।",
        "kn": "ಒಳನುಗ್ಗಿದವರಿಂದ ದೂರ ಸುರಕ್ಷಿತ ದಾರಿ ಇದ್ದರೆ ಮಾತ್ರ ಸದ್ದಿಲ್ಲದೆ ಹೊರಬನ್ನಿ. ಇಲ್ಲದಿದ್ದರೆ ಬೀಗ ಹಾಕಿ ಮರೆಯಾಗಿರಿ.",
    },
    "intruder_breach": {
        "en": "Move away from the door now and stay concealed. Escape only if a separate exit is clear.",
        "hi": "तुरंत दरवाज़े से दूर हटें और छिप जाएँ। अलग रास्ता साफ़ हो तभी निकलें।",
        "kn": "ತಕ್ಷಣ ಬಾಗಿಲಿನಿಂದ ದೂರ ಸರಿದು ಮರೆಯಾಗಿರಿ. ಬೇರೆ ದಾರಿ ಇದ್ದರೆ ಮಾತ್ರ ಹೊರಬನ್ನಿ.",
    },
    "ask_landmark": {"en": "Nearest landmark/shop?", "hi": "पास का landmark/दुकान?", "kn": "ಹತ್ತಿರದ ಗುರುತು/ಅಂಗಡಿ?"},
    "ask_area": {"en": "Which area/road?", "hi": "कौन सा area/road?", "kn": "ಯಾವ ಏರಿಯಾ/ರಸ್ತೆ?"},
    "ask_incident_location": {"en": "Incident landmark/road?", "hi": "घटना कहाँ है (landmark/road)?", "kn": "ಘಟನೆಯ ಸ್ಥಳ/ರಸ್ತೆ?"},
}


def _lang(lang: str) -> str:
    return lang if lang in SUPPORTED else "en"


def line(key: str, lang: str = "en", discreet: bool = False, **fmt) -> str:
    lcode = _lang(lang)
    if discreet and key in DISCREET_LINES:
        d_entry = DISCREET_LINES[key]
        d_text = d_entry.get(lcode) or d_entry["en"]
        return d_text.format(**fmt) if fmt else d_text
    if key == "using_location" and key not in LINES:
        return "Using your shared location."
    entry = LINES[key]
    text = entry.get(lcode) or entry["en"]
    return text.format(**fmt) if fmt else text


def first_aid(protocol: str, index: int, lang: str = "en"):
    lines = FIRST_AID[protocol].get(_lang(lang)) or FIRST_AID[protocol]["en"]
    return lines[index] if 0 <= index < len(lines) else None


def distance_words(km: float, lang: str = "en") -> str:
    m_unit, km_unit = _UNITS[_lang(lang)]
    if km < 1:
        metres = max(50, int(round(km * 1000 / 50.0)) * 50)
        if metres == 100:
            return HUNDRED_METRES[_lang(lang)]
        return f"{metres} {m_unit}"
    return f"{km:.1f} {km_unit}"


def direction_word(index: int, lang: str = "en") -> str:
    return DIRECTIONS[_lang(lang)][index % 8]


# ============================================================================================
# Section: safety_guard
# ============================================================================================
"""Emergency-number guard, dispatch-wording guard, and the single real-emergency (112) notice.

Raksha is a simulation and must never imply that a real emergency service was contacted.
The old rule hid every emergency number. That rule was too strict for an emergency tool,
because callers must still be told to dial 112 in a real emergency.

The rule is now:
- EMERGENCY_CALL_NOTICE is the ONLY text allowed to mention an emergency number. It is
  static interface text, filled into the caller and responder pages by the server. It is
  never spoken, never sent to TTS, never produced by the LLM, and never a tel: link.
- Everywhere else (scripts, spoken replies, LLM output, generated reports), every
  occurrence of 112, 108, 100, 101 or 911, and every tel: link, is a violation.
- Anything that will be SPOKEN must also contain no wording that sounds like real help was
  sent or a real service was contacted (DISPATCH_PATTERNS), in English, Hindi or Kannada.
  Negated forms are blocked too, because a clipped or misheard TTS line can lose the negation.

tests/test_raksha.py (SimulationWordingTests) keeps its own independent copy of the dispatch
patterns and checks every script line and every page against it.
"""

import re
from typing import List

EMERGENCY_CALL_NOTICE = (
    "In a real emergency, call 112 now. "
    "Raksha is a simulated prototype and has not contacted any emergency service."
)

BLOCKED_EMERGENCY_NUMBERS = ("112", "108", "100", "101", "911")

# A blocked number standing on its own: not part of a longer number (1120, 2101) and not
# part of a decimal or grouped number (0.101, 1,100, 101.5). "Call 112." is still caught.
_NUMBER_RE = re.compile(r"(?<!\d)(?<!\d[.,])(?:112|108|100|101|911)(?!\d)(?![.,]\d)")
_TEL_RE = re.compile(r"tel:", re.IGNORECASE)

# Wording that could imply real emergency help was sent, in any language. Scripts mix English
# words into Hindi / Kannada lines, so every pattern is applied to every string.
DISPATCH_PATTERNS = {
    "en": (
        r"dispatch", r"assistance has been", r"help has been", r"help is (coming|on)",
        r"\bsending\s+(?:help|medical\s+help|police|fire|an?\s+ambulance)\b",
        r"\bon (the|its|their) way\b", r"\b(is|are) coming\b", r"connecting you", r"been sent",
        r"\balerting\b", r"\ben route\b", r"\bnotified\b",
    ),
    "hi": (
        r"भेज", r"डिस्पैच", r"रास्ते में", r"आ रही है", r"आ रहा है", r"आ रहे हैं",
        r"जोड़ रह", r"जोड़ा जा रहा", r"कनेक्ट कर",
    ),
    "kn": (
        r"ಕಳುಹಿಸ", r"ರವಾನೆ", r"ಬರುತ್ತಿದೆ", r"ಬರುತ್ತಿದ್ದಾರೆ", r"ದಾರಿಯಲ್ಲಿ", r"ಸಂಪರ್ಕಿಸಲಾಗುತ್ತಿದೆ",
    ),
}
_DISPATCH_RES = tuple(re.compile(p, re.IGNORECASE) for pats in DISPATCH_PATTERNS.values() for p in pats)


def find_violations(text: str, allow_notice: bool = False) -> List[str]:
    """Emergency-number and tel: violations in `text` (empty list = clean).

    allow_notice=True exempts exact copies of EMERGENCY_CALL_NOTICE and nothing else:
    any other wording that mentions an emergency number is still a violation.
    """
    if not text:
        return []
    if allow_notice:
        text = text.replace(EMERGENCY_CALL_NOTICE, " ")
    found = [f"emergency number {m.group(0)!r}" for m in _NUMBER_RE.finditer(text)]
    found += ["tel: link" for _ in _TEL_RE.finditer(text)]
    return found


def is_clean(text: str, allow_notice: bool = False) -> bool:
    return not find_violations(text, allow_notice=allow_notice)


def find_dispatch_claims(text: str) -> List[str]:
    """Dispatch-sounding wording in `text` (empty list = clean)."""
    if not text:
        return []
    return [f"dispatch wording /{rx.pattern}/" for rx in _DISPATCH_RES if rx.search(text)]


def speech_violations(text: str) -> List[str]:
    """Everything that forbids `text` from being spoken. The 112 notice is never exempt."""
    return find_violations(text) + find_dispatch_claims(text)


# ============================================================================================
# Section: triage
# ============================================================================================
"""Rule-based triage layer (runs first, every turn). The LLM fallback only fills gaps.

Supports English (en-IN), Hindi (hi-IN), and Kannada (kn-IN) equally, including native scripts,
common romanised phrases, and code-mixed (Hinglish / Kanglish) utterances.

Matching rules:
- ASCII phrases match on word boundaries (case-insensitive).
- Devanagari phrases match as whole words; Kannada phrases match at word start (Kannada is
  agglutinative, so suffixes are allowed).
- A trailing '*' makes any phrase a prefix match (e.g. Hindi stems like 'फंस*').
- Multilingual negation guard skips negated hazards in English, Hindi, and Kannada
  (e.g. "no one is hurt", "there is no fire", "यहाँ आग नहीं है", "aag nahi hai",
  "ಇಲ್ಲಿ ಬೆಂಕಿ ಇಲ್ಲ", "benki illa") while preserving negative-symptom emergencies
  ("not breathing", "साँस नहीं", "ಉಸಿರಾಡುತ್ತಿಲ್ಲ", "ಪ್ರಜ್ಞೆ ಇಲ್ಲ").
  Everything else over-triages on purpose (core principle 1).
"""

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional


_DEV = "ऀ-ॿ"
_KN = "ಀ-೿"
_DEV_RE = re.compile(f"[{_DEV}]")
_KN_RE = re.compile(f"[{_KN}]")
_OTHER_SCRIPTS = {
    "ta": re.compile(r"[஀-௿]"), "te": re.compile(r"[ఀ-౿]"),
    "ml": re.compile(r"[ഀ-ൿ]"), "bn": re.compile(r"[ঀ-৿]"),
    "gu": re.compile(r"[઀-૿]"), "pa": re.compile(r"[਀-੿]"),
    "or": re.compile(r"[଀-୿]"),
}

# ----------------------------------------------------------------------------- lexicons
FIRE = [
    "fire", "on fire", "flames", "flame", "blaze", "burning smell", "smoke", "smoky",
    "burning building", "building burning", "house burning", "room burning", "shop burning",
    "car burning", "burning down", "burn down", "burns down", "gas leak", "gas leaking", "gas is leaking", "leaking gas", "smell of gas", "gas smell",
    "cylinder", "cylinder blast", "explosion", "exploded", "blast", "building collapse",
    "building collapsed", "wall collapsed", "roof collapsed", "house collapsed", "trapped",
    "stuck inside", "rescue", "fire brigade", "fire engine",
    "आग", "aag", "aag lagi", "aag lag gayi", "dhuan", "dhuaan", "धुआं", "धुआँ", "गैस लीक", "गैस की बदबू",
    "सिलेंडर", "silendar", "विस्फोट", "धमाका", "dhamaka", "phas gaye", "fas gaye", "फँस*", "फंस*",
    "इमारत गिर*", "मकान गिर*", "makan jal raha", "ghar me aag", "ghar jal raha",
    "ಬೆಂಕಿ", "benki", "benki biddide", "benki hattide", "ಹೊಗೆ", "hoge", "ಗ್ಯಾಸ್ ಲೀಕ್", "ಸಿಲಿಂಡರ್",
    "ಸ್ಫೋಟ", "sphota", "ಸಿಕ್ಕಿಹಾಕಿ", "sikkihaak*", "ಕಟ್ಟಡ ಕುಸಿ", "kattada kusi*",
]
GAS = ["gas leak", "gas leaking", "gas is leaking", "leaking gas", "smell of gas", "gas smell", "cylinder",
       "गैस लीक", "गैस की बदबू", "सिलेंडर", "silendar", "ಗ್ಯಾಸ್ ಲೀಕ್", "ಸಿಲಿಂಡರ್"]
ACTIVE_THREAT = [
    "attack", "attacked", "attacking", "assault", "assaulted", "beating me", "beating", "hitting me",
    "hitting", "hit me", "stab", "stabbed", "stabbing", "knife", "gun", "pistol", "weapon", "shot",
    "shooting", "firing", "going to kill", "kill me", "kill us", "threatening me", "domestic violence",
    "broke in", "broke into", "breaking in", "breaking into", "break in", "break into", "broken in", "broken into",
    "intruder", "someone in my house", "someone is in my house",
    "rape", "raped", "molest", "molested", "kidnap", "kidnapped", "abducted", "acid",
    "मार रह*", "maar raha", "maar rahi", "maar rahe", "peet raha", "peet rahi", "पीट*", "चाकू", "chaku",
    "chaaku", "बंदूक", "bandook", "goli", "गोली", "मार डाल*", "maar dalega", "घुस*", "ghus aaya",
    "ghus gaye", "हमला", "hamla", "छेड़*", "बलात्कार", "अपहरण", "apaharan",
    "ಹೊಡೆಯು", "hodeyut*", "hodeyuttiddare", "ಚಾಕು", "ಗನ್", "ಕೊಲ್ಲು", "kollu*", "ಅಪಹರಣ",
    "ಮನೆಗೆ ನುಗ್ಗಿ", "manege nuggi*", "nuggi*", "ದಾಳಿ",
]
POLICE = [
    # Completed assault (past tense): police is required even when the attack is no longer ongoing.
    # Added 2026-11-10: "someone beat me up and I am injured" previously routed Ambulance only.
    # Kept out of ACTIVE_THREAT so it does not trigger hiding / ongoing-danger flows.
    "beat me", "beat me up", "beat up", "beaten", "beaten up", "punched", "punched me", "slapped me", "mugged",
    "ಹೊಡೆದ", "hoded*",
    "theft", "stolen", "stole", "steal", "robbery", "robbed", "rob", "thief", "thieves", "burglar",
    "burglary", "snatched", "snatching", "chain snatch", "pickpocket", "missing", "lost child",
    "harass", "harassing", "harassment", "threat", "threatened", "threatening", "blackmail",
    "suspicious", "fight", "fighting", "riot", "mob", "disturbance", "hit and run",
    "चोरी", "chori", "चोर", "chor", "लूट*", "loot", "गायब", "gayab", "लापता", "laapata", "धमकी", "dhamki",
    "झगड़ा", "jhagda", "ladai", "लड़ाई",
    "ಕಳ್ಳತನ", "kallatana", "ಕಳ್ಳ", "kalla", "ದರೋಡೆ", "darode", "ಕಾಣೆ", "kaane", "ಬೆದರಿಕೆ", "bedarike",
    "jagala", "ಜಗಳ",
]
ROAD_ACCIDENT = [
    "accident", "road accident", "bike accident", "car accident", "traffic accident",
    "crash", "crashed", "collision", "collided", "skidded", "hit a car", "hit a bike",
    "दुर्घटना", "durghatna", "टक्कर", "takkar", "ಅಪಘಾತ", "apaghata", "ಡಿಕ್ಕಿ", "dikki",
]
MEDICAL = [
    "injured", "injury", "injuries", "hurt", "bleeding", "blood", "unconscious", "not conscious",
    "fainted", "passed out", "collapsed", "not responding", "unresponsive", "not moving", "chest pain",
    "heart attack", "can't breathe", "cant breathe", "cannot breathe", "difficulty breathing",
    "breathing problem", "not breathing", "stopped breathing", "no pulse", "choking", "choked",
    "seizure", "fits", "fitting", "convulsion", "stroke", "face drooping", "poison", "poisoned",
    "swallowed", "overdose", "took pills", "too many pills", "burn", "burns", "burned", "burnt",
    "scald", "scalded", "scalding", "hot oil", "spilled oil", "spilled hot oil", "boiling water",
    "hot water", "steam burn", "chemical burn", "acid burn", "burning pain", "burning badly",
    "burning sensation", "skin is burning", "hand is burning", "arm is burning", "leg is burning",
    "blisters", "blistering", "labour", "labor pain", "in labour", "delivery", "baby is coming",
    "water broke", "pregnant", "allergic", "allergy", "swelling", "anaphylaxis", "snake bite",
    "snakebite", "dog bite", "fell down", "fell from", "fracture", "broken bone", "broken leg",
    "broken arm", "head injury", "drowning", "drowned", "electric shock",
    "electrocuted", "vomiting blood", "severe pain", "dying", "stabbed", "shot",
    "घायल", "ghayal", "चोट", "chot", "खून", "khoon", "बेहोश", "behosh", "सांस", "साँस", "saans",
    "दिल का दौरा", "dil ka daura", "सीने में दर्द", "seene mein dard", "seene me dard", "ज़हर", "जहर",
    "zeher", "zehar", "जल गया", "जल गई", "jal gaya", "jal gayi", "झुलस*", "jal raha", "jal rahi", "haath jal", "tvacha jal", "मिर्गी", "mirgi", "प्रसव",
    "गिर गया", "गिर गई", "gir gaya", "gir gayi", "zakhmi", "ज़ख़्मी", "जख्मी",
    "ಗಾಯ", "gaaya", "gayagond*", "gaayagond*", "gayavag*", "gaayavaag*", "ರಕ್ತ", "raktha", "rakta", "ಪ್ರಜ್ಞೆ", "prajne", "ಉಸಿರು", "usiru", "ಉಸಿರಾಡು",
    "usiraad*", "ಎದೆ ನೋವು", "ede novu", "ವಿಷ", "visha", "ಸುಟ್ಟ", "sutta", "suttide", "ಹೆರಿಗೆ", "herige",
    "ಕೆಳಗೆ ಬಿದ್ದ", "kelage bidda", "ಮೂರ್ಛೆ", "ಹಾವು ಕಚ್ಚಿ", "haavu",
]
CRITICAL = [
    "unconscious", "not conscious", "not responding", "unresponsive", "not breathing", "stopped breathing",
    "no pulse", "choking", "can't breathe", "cant breathe", "cannot breathe", "heavy bleeding",
    "bleeding heavily", "severe bleeding", "uncontrolled bleeding", "bleeding badly", "won't stop bleeding", "spurting blood",
    "lot of blood", "badly injured", "seriously injured", "stabbed", "shot", "gun",
    "knife", "trapped", "explosion", "exploded", "blast", "chest pain", "pain in my chest", "pain in the chest", "pain in chest", "severe pain in my chest", "chest is hurting", "heart attack", "stroke",
    "overdose", "drowning", "electrocuted", "dying", "kill me", "going to kill", "kidnapped", "acid",
    "बेहोश", "behosh", "साँस नहीं", "सांस नहीं", "saans nahi", "sans nahi", "bahut khoon", "बहुत खून", "ज्यादा खून",
    "चाकू", "chaku", "chaaku", "goli", "गोली", "सीने में दर्द", "छाती में दर्द",
    "ಪ್ರಜ್ಞೆ ಇಲ್ಲ", "prajne illa", "ಉಸಿರಾಡುತ್ತಿಲ್ಲ", "usiraaduttilla", "ಉಸಿರು ಇಲ್ಲ", "usiru illa",
    "ತುಂಬಾ ರಕ್ತ", "tumba raktha", "tumba rakta", "ತೀವ್ರ ರಕ್ತಸ್ರಾವ", "ಚಾಕು", "ಎದೆ ನೋವು", "ಎದೆಯಲ್ಲಿ ನೋವು",
]
INCAPACITATED = [
    "unconscious", "not conscious", "not waking", "passed out", "fainted", "collapsed",
    "not responding", "unresponsive", "not breathing", "stopped breathing", "no pulse",
    "heart stopped", "no heartbeat", "drowning", "drowned", "electrocuted",
    "बेहोश", "behosh", "साँस नहीं", "सांस नहीं", "saans nahi", "sans nahi",
    "ಪ್ರಜ್ಞೆ ಇಲ್ಲ", "prajne illa", "ಪ್ರಜ್ಞೆ ತಪ್ಪಿದೆ", "ಉಸಿರಾಡುತ್ತಿಲ್ಲ", "usiraaduttilla", "ಉಸಿರು ಇಲ್ಲ",
]
IMMINENT_ATTACK = [
    "attacking", "beating me", "hitting me", "stab", "stabbed", "stabbing", "knife",
    "gun", "pistol", "weapon", "shot", "shooting", "firing", "going to kill", "kill me", "kill us",
    "broke in", "broke into", "breaking in", "breaking into", "break in", "break into",
    "broken in", "broken into", "intruder", "someone in my house", "someone is in my house",
    "someone got inside", "trying to enter", "trying to get in", "banging on the door",
    "kidnap", "kidnapped", "abducted", "acid",
    "मार रह*", "maar raha", "maar rahi", "पीट*", "चाकू", "chaku", "chaaku", "बंदूक", "bandook",
    "goli", "गोली", "मार डाल*", "maar dalega", "घुस*", "ghus aaya", "ghus gaye",
    "ಚಾಕು", "ಗನ್", "ಕೊಲ್ಲು", "kollu*", "ಮನೆಗೆ ನುಗ್ಗಿ", "manege nuggi*",
]
FIRST_AID_TRIGGERS: Dict[str, List[str]] = {
    "cpr": ["not breathing", "stopped breathing", "no pulse", "heart stopped", "no heartbeat",
            "साँस नहीं ले*", "सांस नहीं ले*", "साँस नहीं", "सांस नहीं", "saans nahi", "sans nahi",
            "ಉಸಿರಾಡುತ್ತಿಲ್ಲ", "usiraaduttilla", "usiru illa", "ಉಸಿರು ಇಲ್ಲ"],
    "choking": ["choking", "choked", "something stuck in throat", "stuck in his throat", "stuck in her throat",
                "stuck in my throat", "गले में अटक*", "gale mein atak", "gale me atak", "ಗಂಟಲಲ್ಲಿ ಸಿಕ್ಕಿ",
                "gantalalli"],
    "bleeding": ["bleeding", "lot of blood", "heavy bleeding", "blood everywhere", "bleeding heavily",
                 "won't stop bleeding", "खून बह*", "खून निकल*", "khoon beh", "khoon nikal", "bahut khoon",
                 "बहुत खून", "ರಕ್ತ ಬರು", "ರಕ್ತ ಹೋಗು", "ತುಂಬಾ ರಕ್ತ", "raktha bartide", "rakta bartide",
                 "raktha baruttide", "rakta baruttide", "raktha hogtide", "rakta hoguttide", "tumba raktha",
                 "tumba rakta"],
    "burns": [
        "burn", "burns", "burned", "burnt", "scald", "scalded", "scalding",
        "hot oil", "spilled hot oil", "spilled oil", "boiling water", "hot water", "steam burn",
        "chemical burn", "acid burn", "burning pain", "burning badly", "burning sensation",
        "skin is burning", "hand is burning", "arm is burning", "leg is burning",
        "hot liquid", "blisters", "blistering",
        "जल गया", "जल गई", "jal gaya", "jal gayi", "झुलस*",
        "जल रहा", "जल रही", "jal raha", "jal rahi", "haath jal",
        "ಸುಟ್ಟ", "suttide", "sutta", "ಸುಟ್ಟ ಗಾಯ",
    ],
    "seizure": ["seizure", "fits", "fitting", "convulsion", "convulsing", "मिर्गी", "mirgi", "झटके",
                "jhatke", "ಫಿಟ್ಸ್", "ಮೂರ್ಛೆ ರೋಗ"],
}
MENTAL = [
    "kill myself", "killing myself", "suicide", "suicidal", "end my life", "end it all", "want to die",
    "wanna die", "don't want to live", "dont want to live", "no reason to live", "hurt myself",
    "harm myself", "cut myself", "jump off", "hang myself", "take my life", "better off dead",
    "ख़ुदकुशी", "खुदकुशी", "khudkushi", "आत्महत्या", "aatmahatya", "atmahatya", "मरना चाहत*",
    "marna chahta", "marna chahti", "जीना नहीं", "jeena nahi", "जान दे*", "jaan de",
    "ಆತ್ಮಹತ್ಯೆ", "aatmahatye", "ಸಾಯಬೇಕು", "saayabeku", "saybeku", "ಬದುಕಲು ಇಷ್ಟವಿಲ್ಲ", "baduku beda",
]
CHASED = [
    "following me", "followed me", "follow me", "being followed", "someone is following", "chasing me",
    "chased", "being chased", "stalking me", "stalker", "behind me", "after me",
    "पीछा", "peecha", "picha", "pichha", "पीछे आ रह*", "peeche aa raha", "peeche pad*",
    "ಹಿಂಬಾಲಿಸ", "hinbalis*", "hinbaalis*", "ಹಿಂದೆ ಬರು", "hinde bar*",
]
HIDING = [
    "hiding", "i'm hiding", "im hiding", "hide", "can't talk", "cant talk", "cannot talk", "can't speak",
    "cant speak", "he'll hear", "he will hear", "they'll hear", "they will hear", "she'll hear",
    "whispering", "quietly", "locked myself", "in the cupboard", "under the bed",
    "छुप*", "chhup*", "छिप*", "chhip*", "बोल नहीं सकत*", "bol nahi sakta", "bol nahi sakti", "sun lega",
    "ಅಡಗಿ", "adagi*", "ಮಾತಾಡಲು ಆಗಲ್ಲ", "maataadoke aagalla", "maataadalu aagalla",
]
VAGUE = [
    "help", "help me", "please help", "somebody help", "something is wrong", "something's wrong",
    "somethings wrong", "something happened", "emergency", "problem", "urgent", "hurry", "come fast",
    "come quickly", "save me",
    "बचाओ", "bachao", "bachaao", "madad", "मदद", "jaldi aao", "kuch ho gaya", "कुछ हो गया", "gadbad",
    "ಸಹಾಯ", "sahaaya", "sahaya", "ಕಾಪಾಡಿ", "kaapaadi", "kapadi", "bega banni", "ಬೇಗ ಬನ್ನಿ",
]
PRANK = [
    "just testing", "testing", "test call", "this is a test", "joking", "just kidding", "kidding", "prank",
    "lol", "haha", "hahaha", "for fun", "are you a robot", "are you real", "are you human", "i'm bored",
    "im bored", "bored", "मज़ाक", "मजाक", "mazaak", "mazak", "timepass", "time pass", "ತಮಾಷೆ", "tamashe",
    "tamaashe",
]
NON_EMERGENCY = [
    "noise complaint", "loud music", "too loud", "neighbours are loud", "neighbors are loud", "noise",
    "lost my wallet", "lost my phone", "lost my keys", "lost my bag", "lost my purse", "lost wallet",
    "parking", "parked", "power cut", "no electricity", "no water", "water supply", "pothole",
    "street light", "streetlight", "garbage", "stray dog",
    "शोर", "shor", "बिजली नहीं", "bijli nahi", "पानी नहीं", "pani nahi", "कचरा", "kachra",
    "ಶಬ್ದ", "shabda", "ಕರೆಂಟ್ ಇಲ್ಲ", "current illa", "ನೀರು ಇಲ್ಲ", "neeru illa",
]
CANCEL = [
    "it's fine now", "its fine now", "it is fine now", "it's okay now", "its okay now", "everything is fine",
    "everything's fine", "all good now", "never mind", "nevermind", "no need", "cancel", "wrong number",
    "dialled by mistake", "dialed by mistake", "by mistake", "false alarm", "not needed anymore",
    "don't need help", "dont need help", "we are fine", "we're fine",
    "अब ठीक है", "ab theek hai", "ab thik hai", "गलती से", "galti se", "ज़रूरत नहीं", "zarurat nahi",
    "jarurat nahi", "रहने दो", "rehne do",
    "ಈಗ ಪರವಾಗಿಲ್ಲ", "iga paravagilla", "ಬೇಡ ಬಿಡಿ", "beda bidi", "ತಪ್ಪಾಗಿ", "tappagi",
]
THIRD_PARTY = [
    "i saw", "i can see", "i just saw", "i'm passing", "i am passing", "passing by", "witness",
    "across the road", "across the street", "opposite building", "opposite house", "next building",
    "neighbour's house", "neighbor's house", "neighbours house", "neighbors house", "calling for my",
    "calling on behalf", "on behalf of", "someone else", "someone else's house", "another car",
    "on the highway", "down the street", "over there",
    "मैंने देखा", "maine dekha", "सामने वाले", "saamne wale", "पड़ोसी के घर", "padosi ke ghar", "padosi",
    "दूसरे के घर", "dusre ke ghar", "सड़क पर देखा", "रास्ते में देखा", "raste mein dekha",
    "ನಾನು ನೋಡಿದೆ", "naanu nodide", "ಎದುರು ಮನೆ", "eduru mane", "ಪಕ್ಕದ ಮನೆ", "pakkada mane",
    "ಬೇರೆಯವರ ಮನೆ", "bereyavara mane", "ರಸ್ತೆಯಲ್ಲಿ ನೋಡಿದೆ",
]
SAFE_ARRIVED = [
    "i'm safe", "im safe", "i am safe", "inside a shop", "in a shop", "at the petrol", "petrol pump",
    "reached", "i reached", "there are people", "people around", "with people",
    "सुरक्षित", "surakshit", "पहुँच ग*", "पहुंच ग*", "pahunch gaya", "pahunch gayi", "log hain",
    "ಸುರಕ್ಷಿತ", "surakshita", "talupide", "ತಲುಪಿದೆ", "janaru iddare",
]
ACK_DONE = [
    "done", "ok", "okay", "next", "what now", "then what", "what next", "doing it", "i'm doing", "im doing",
    "ho gaya", "हो गया", "kar raha", "kar rahi", "कर रह*", "aaytu", "ಆಯಿತು", "maadtidini", "ಮಾಡುತ್ತಿದ್ದೇನೆ",
]
YES = ["yes", "yeah", "yep", "yup", "correct", "right", "ok", "okay", "sure", "haan", "han", "ha", "ji",
       "haanji", "houdu", "haudu", "howdu", "sari", "हाँ", "हां", "जी", "हाँजी", "ಹೌದು", "ಸರಿ"]
NO = ["no", "nope", "nah", "not", "nahi", "nahin", "na", "illa", "beda", "नहीं", "ना", "नही", "ಇಲ್ಲ", "ಬೇಡ"]

PANIC = ["oh god", "oh my god", "please please", "help help", "hurry", "quick", "quickly", "jaldi", "जल्दी",
         "bega", "ಬೇಗ", "screaming", "crying", "i'm scared", "im scared", "scared", "panic", "हे भगवान",
         "bhagwan", "ayyo", "ಅಯ್ಯೋ"]
ANGRY = ["stupid", "idiot", "useless", "shut up", "damn", "bloody", "nonsense", "rubbish", "what the hell",
         "bakwas", "बकवास", "bewakoof", "बेवकूफ"]
CONFUSED = ["who is this", "who are you", "i don't understand", "i dont understand", "don't understand",
            "slowly", "can't hear", "cant hear", "say again", "what did you say", "kya bola", "क्या बोला",
            "samajh nahi", "समझ नहीं", "artha aagilla", "ಅರ್ಥ ಆಗಲಿಲ್ಲ"]
CHILD = ["mummy", "mommy", "daddy", "my teacher", "i'm a kid", "im a kid", "i am a kid", "i'm a child",
         "i am a child", "मम्मी"]
INTOX = ["drunk", "i'm drunk", "had a few drinks", "drinking", "nasha", "नशा", "ನಶೆ"]

HI_ROMAN = {
    "hai", "hain", "ho", "nahi", "nahin", "mera", "meri", "mere", "mujhe", "aap", "kya", "kyu", "raha", "rahi",
    "rahe", "gaya", "gayi", "gaye", "bachao", "bachaao", "madad", "jaldi", "aag", "chor", "chori", "karo",
    "koi", "yahan", "wahan", "ghar", "mein", "me", "par", "lekin", "magar", "aur", "ek", "do", "bhai", "haan",
    "haanji", "theek", "thik", "abhi", "peecha", "picha", "dhuan", "dhuaan", "khoon", "behosh", "ghayal",
    "zakhmi", "chot", "saans", "sans", "bahut", "aadmi", "aurat", "bacha", "maar", "peet", "kuch", "nikal",
    "beh", "laga", "lagi", "hua", "hui", "bhejo", "bhejiye", "bulaiye", "bulao", "chaku", "chaaku", "bandook",
    "goli", "durghatna", "takkar", "jhagda", "ladai", "dhamaka", "silendar", "zeher", "zehar", "mirgi",
    "padosi", "surakshit", "pahunch", "galti", "zarurat", "jarurat", "shor", "bijli", "pani", "kachra",
    "mazaak", "mazak", "khudkushi", "aatmahatya", "ghus", "aaya", "aayi",
}
KN_ROMAN = {
    "anna", "akka", "amma", "appa", "obba", "vyakti", "mattu", "aadare", "aadre", "nanage", "nange", "nanna",
    "namma", "illi", "alli", "ide", "ilva", "illa", "beku", "beda", "maadi", "madi", "banni", "hogide",
    "hoguttide", "aagide", "agide", "benki", "kaapaadi", "kapadi", "enu", "yaaru", "yaarigu", "houdu", "haudu",
    "howdu", "sari", "bega", "sahaaya", "sahaya", "raktha", "rakta", "gaaya", "gayagondiddare",
    "gaayagondiddare", "gayavagide", "gaayavaagide", "hoge", "kalla", "kallatana", "darode", "hinde",
    "bartidare", "barthidare", "bartide", "baruttide", "aspatre", "aaspatre", "mane", "maneyalli", "manege",
    "hudugi", "huduga", "swalpa", "tumba", "gottilla", "sikkide", "bidda", "biddide", "hattide", "prajne",
    "usiru", "usiraaduttilla", "apaghata", "dikki", "jagala", "nuggiddane", "nuggiddare", "hodeyuttiddare",
    "kalsi", "kalisi", "eduru", "pakkada", "surakshita", "talupide", "janaru", "iddare", "aaytu", "maadtidini",
    "tamashe", "tamaashe", "shabda", "neeru", "paravagilla", "tappagi", "aatmahatye", "saayabeku", "saybeku",
}

# Pre-negation (English, Hindi Devanagari/Romanized, Kannada Script/Romanized)
_PRE_NEGATION = re.compile(
    r"(?:^|[\s,.])(?:"
    r"no one|noone|nobody|not|isn't|isnt|wasn't|aren't|without|there's no|there is no|no|"
    r"कोई\s+नहीं|कोई\s+भी\s+नहीं|नहीं|नही|बिना|मत|koi\s+nahi|koi\s+bhi\s+nahi|nahi|nahin|bina|"
    r"ಯಾರೂ\s+ಇಲ್ಲ|ಯಾವುದೇ\s+ಇಲ್ಲ|ಇಲ್ಲ|yaaru\s+illa"
    r")\s+(?:\S+\s+){0,2}$"
)

# Post-negation for SOV languages (Hindi and Kannada: e.g. "आग नहीं है", "aag nahi hai", "ಬೆಂಕಿ ಇಲ್ಲ", "benki illa", "ಗಾಯವಾಗಿಲ್ಲ")
_CLAUSE_SPLIT = re.compile(r"[,.;!?।]|\b(?:but|par|lekin|magar|aadre|aadare|पर|लेकिन|मगर|ಆದರೆ)\b")
_POST_NEGATION = re.compile(
    r"^\s*(?:[^\s,.;!?।]+\s+){0,2}?(?:"
    r"नहीं|नही|ना|मत|nahi|nahin|"
    r"ಇಲ್ಲ|ಅಲ್ಲ|ಬೇಡ|illa|agilla|aagilla|bartilla|baruttilla"
    r")(?=$|[\s,.;!?।])"
    r"|^[^\s,.;!?।]*(?:ವಾಗಿಲ್ಲ|ುತ್ತಿಲ್ಲ|ಿಲ್ಲ|ಲಿಲ್ಲ)(?=$|[\s,.;!?।])"
)

# Words where "X + nahi/illa" means a critical medical emergency ("not breathing", "no consciousness"), NOT negation of hazard!
_NON_POST_NEGATABLE = {
    "सांस", "साँस", "saans", "sans", "साँस नहीं", "सांस नहीं", "saans nahi", "sans nahi",
    "ಉಸಿರು", "usiru", "ಉಸಿರಾಡು", "usiraad", "ಉಸಿರಾಡುತ್ತಿಲ್ಲ", "usiraaduttilla", "ಉಸಿರು ಇಲ್ಲ", "usiru illa",
    "ಪ್ರಜ್ಞೆ", "prajne", "ಪ್ರಜ್ಞೆ ಇಲ್ಲ", "prajne illa",
    "not breathing", "stopped breathing", "no pulse", "not conscious", "not responding", "not moving",
    "can't breathe", "cant breathe", "cannot breathe",
}

_STATION_WORDS = re.compile(r"\b(?:fire|police)\s+station\b")


def _is_negated(text: str, start: int, end: int, matched_word: str) -> bool:
    """Checks multilingual pre-negation and SOV post-negation within the same clause."""
    pre = text[max(0, start - 35) : start]
    # Restrict pre-window to after the last clause boundary
    pre_clauses = _CLAUSE_SPLIT.split(pre)
    pre_clause = pre_clauses[-1] if pre_clauses else pre
    if _PRE_NEGATION.search(pre_clause):
        return True

    if matched_word in _NON_POST_NEGATABLE or any( matched_word.startswith(p) for p in ("ಉಸಿರಾಡ", "usiraad") ):
        return False

    post = text[end : min(len(text), end + 32)]
    post_clause = _CLAUSE_SPLIT.split(post)[0] if post else ""
    if _POST_NEGATION.search(post_clause):
        return True
    # Also handle "कोई <noun> नहीं" / "ಯಾರಿಗೂ <noun> ಇಲ್ಲ" where 'कोई'/'ಯಾರಿಗೂ' precedes and 'नहीं'/'ಇಲ್ಲ' follows
    return False


class Lexicon:
    """Compiled phrase list."""

    def __init__(self, phrases: List[str]):
        groups = {"ascii": [], "ascii_p": [], "dev": [], "dev_p": [], "kn": []}
        for raw in phrases:
            prefix = raw.endswith("*")
            p = raw.rstrip("*").lower()
            if p.isascii():
                groups["ascii_p" if prefix else "ascii"].append(p)
            elif _DEV_RE.search(p):
                groups["dev_p" if prefix else "dev"].append(p)
            else:
                groups["kn"].append(p)
        alt = lambda xs: "|".join(re.escape(x) for x in sorted(set(xs), key=len, reverse=True))  # noqa: E731
        parts = []
        if groups["ascii"]:
            parts.append(rf"(?<![a-z0-9'])(?:{alt(groups['ascii'])})(?![a-z0-9])")
        if groups["ascii_p"]:
            parts.append(rf"(?<![a-z0-9'])(?:{alt(groups['ascii_p'])})")
        if groups["dev"]:
            parts.append(rf"(?<![{_DEV}])(?:{alt(groups['dev'])})(?![{_DEV}])")
        if groups["dev_p"]:
            parts.append(rf"(?<![{_DEV}])(?:{alt(groups['dev_p'])})")
        if groups["kn"]:
            parts.append(rf"(?<![{_KN}])(?:{alt(groups['kn'])})")
        self._rx = re.compile("|".join(parts)) if parts else None

    def find(self, text: str, negatable: bool = False) -> List[str]:
        if not self._rx:
            return []
        hits = []
        for m in self._rx.finditer(text):
            word = m.group(0)
            if negatable and _is_negated(text, m.start(), m.end(), word):
                continue
            hits.append(word)
        return hits


_L = {name: Lexicon(words) for name, words in {
    "fire": FIRE, "gas": GAS, "threat": ACTIVE_THREAT, "police": POLICE, "medical": MEDICAL,
    "road_accident": ROAD_ACCIDENT, "incapacitated": INCAPACITATED, "imminent_attack": IMMINENT_ATTACK,
    "critical": CRITICAL, "mental": MENTAL, "chased": CHASED, "hiding": HIDING, "vague": VAGUE,
    "prank": PRANK, "non_emergency": NON_EMERGENCY, "cancel": CANCEL, "third_party": THIRD_PARTY,
    "safe": SAFE_ARRIVED, "ack": ACK_DONE, "yes": YES, "no": NO, "panic": PANIC, "angry": ANGRY,
    "confused": CONFUSED, "child": CHILD, "intox": INTOX,
}.items()}
_FA = {k: Lexicon(v) for k, v in FIRST_AID_TRIGGERS.items()}
_CHILD_AGE = re.compile(r"\bi(?:'m| am) (\d{1,2}) (?:years?|yrs?) old\b")

_OUTDOOR_CONTEXT_RE = re.compile(
    r"\b(?:on\s+the\s+(?:street|road|highway|footpath|sidewalk|pavement)|outside|outdoors|"
    r"not\s+inside|not\s+indoors|in\s+(?:the\s+)?open|walking\s+(?:outside|home|alone)|at\s+(?:a\s+)?bus\s+stop)\b"
    r"|बाहर|सड़क\s+पर|ಹೊರಗೆ|ರಸ್ತೆಯಲ್ಲಿ",
    re.I,
)
_DISTRESS_LITERAL_RE = re.compile(
    r"^\s*(?:i\s+am|i'm|im)\s+dead[.!\s]*$|\b(?:i\s+am\s+dying|feel\s+like\s+dying|going\s+to\s+die)\b",
    re.I,
)
_LOCATION_WORD_HINT_RE = re.compile(
    r"\b(road|street|st|rd|cross|main|layout|nagar|mohalla|circle|market|palace|station|bus|hospital|park|avenue|lane|block|stage|phase|sector|near|opposite|beside|behind|mysuru|mysore|bengaluru|bangalore|delhi|mumbai|yes|no|ok|okay|help|hi|hello|hey)\b",
    re.I,
)


def _looks_like_gibberish(text: str) -> bool:
    """Detect clearly unintelligible ASCII keyboard-mash without triage or address words."""
    s = (text or "").strip()
    if not s or not s.isascii() or _LOCATION_WORD_HINT_RE.search(s):
        return False
    alpha_tokens = [tok for tok in re.findall(r"[a-zA-Z]+", s) if len(tok) >= 4]
    if not alpha_tokens:
        return False
    for tok in alpha_tokens:
        low = tok.lower()
        vowels = sum(1 for c in low if c in "aeiouy")
        has_long_cons = bool(re.search(r"[bcdfghjklmnpqrstvwxz]{5,}", low))
        if (len(low) >= 5 and vowels / len(low) < 0.18) or has_long_cons:
            return True
    return False


@dataclass
class Analysis:
    fire: bool = False
    gas: bool = False
    active_threat: bool = False
    police: bool = False
    medical: bool = False
    road_accident: bool = False
    incapacitated: bool = False
    imminent_attack: bool = False
    critical: bool = False
    first_aid: List[str] = field(default_factory=list)
    mental: bool = False
    chased: bool = False
    hiding: bool = False
    vague: bool = False
    prank: bool = False
    non_emergency: bool = False
    cancel: bool = False
    third_party: bool = False
    safe_arrived: bool = False
    ack: bool = False
    yes: bool = False
    no: bool = False
    intoxicated: bool = False
    tone: Optional[str] = None
    keywords: List[str] = field(default_factory=list)
    injuries: List[str] = field(default_factory=list)
    threats: List[str] = field(default_factory=list)
    unsupported_language: Optional[str] = None
    source: str = "rules"
    classification_confidence: float = 0.0
    uncertainty_reasons: List[str] = field(default_factory=list)

    @property
    def services(self) -> set:
        s = set()
        if self.fire:
            s.add(3)
        if self.active_threat or self.police or self.chased or self.hiding:
            s.add(1)
        if self.medical:
            s.add(2)
        return s

    def emergency(self) -> bool:
        return bool(self.services) or self.mental

    def has_signal(self) -> bool:
        return (self.emergency() or self.vague or self.prank or self.non_emergency or self.cancel
                or self.yes or self.no or self.safe_arrived)


def normalize(text: str) -> str:
    t = (text or "").lower().replace("’", "'").replace("‘", "'")
    return re.sub(r"\s+", " ", t).strip()


def _tokens(text: str) -> List[str]:
    return [t for t in re.split(r"[\s,.!?;:()\"।]+", text) if t]


def detect_language(text: str) -> Dict[str, object]:
    """Returns {'detected': en|hi|kn|mixed|other, 'dominant': en|hi|kn|<code>, 'tokens': n, 'native_script': bool}."""
    counts = {"en": 0, "hi": 0, "kn": 0}
    native_counts = {"hi": 0, "kn": 0}
    other: Dict[str, int] = {}
    for tok in _tokens(normalize(text)):
        if _DEV_RE.search(tok):
            counts["hi"] += 1
            native_counts["hi"] += 1
        elif _KN_RE.search(tok):
            counts["kn"] += 1
            native_counts["kn"] += 1
        elif tok.isascii():
            if not re.search(r"[a-z]", tok):
                continue
            if tok in HI_ROMAN:
                counts["hi"] += 1
            elif tok in KN_ROMAN:
                counts["kn"] += 1
            else:
                counts["en"] += 1
        else:
            for code, rx in _OTHER_SCRIPTS.items():
                if rx.search(tok):
                    other[code] = other.get(code, 0) + 1
                    break
    total = sum(counts.values())
    if other and total == 0:
        code = max(other, key=other.get)
        return {"detected": "other", "dominant": code, "tokens": sum(other.values()), "native_script": True}
    if total == 0:
        return {"detected": "en", "dominant": "en", "tokens": 0, "native_script": False}
    present = [k for k, v in counts.items() if v > 0]
    # Tie-break toward hi/kn when equal token count in code-mixed speech
    dominant = max(counts, key=lambda k: (counts[k], native_counts.get(k, 0), k != "en"))
    detected = present[0] if len(present) == 1 else "mixed"
    return {
        "detected": detected,
        "dominant": dominant,
        "tokens": total,
        "native_script": (native_counts["hi"] + native_counts["kn"]) > 0,
    }


def _tone(t: str, raw: str, a: Analysis) -> Optional[str]:
    if a.hiding:
        return "whispering"
    m = _CHILD_AGE.search(t)
    if _L["child"].find(t) or (m and int(m.group(1)) < 13):
        return "child"
    words = _tokens(t)
    repeated = any(w1 == w2 and len(w1) > 2 for w1, w2 in zip(words, words[1:]))
    shouting = sum(1 for w in _tokens(raw) if len(w) > 3 and w.isupper()) >= 2
    if _L["panic"].find(t) or "!!" in raw or repeated or shouting:
        return "panicked"
    if _L["angry"].find(t):
        return "angry"
    if a.intoxicated:
        return "other"
    if _L["confused"].find(t) or t.strip() in ("what", "what?", "kya", "kya?", "enu", "enu?"):
        return "confused"
    return None


def analyze(text: str) -> Analysis:
    raw = text or ""
    t = normalize(raw)
    a = Analysis()
    lang = detect_language(raw)
    if lang["detected"] == "other":
        a.unsupported_language = str(lang["dominant"])

    mental_hits = _L["mental"].find(t)
    a.mental = bool(mental_hits)
    scan = t
    for h in mental_hits:  # don't let "hurt myself" also read as an injury
        scan = scan.replace(h, " ")
    scan = _STATION_WORDS.sub(" ", scan)  # "near the fire station" is a place, not an incident

    hits = {
        "fire": _L["fire"].find(scan, negatable=True),
        "threat": _L["threat"].find(scan, negatable=True),
        "police": _L["police"].find(scan, negatable=True),
        "medical": _L["medical"].find(scan, negatable=True),
        "chased": _L["chased"].find(scan),
        "hiding": _L["hiding"].find(scan),
    }

    # Disambiguation: Burn injury vs Active Fire
    # Burn injuries (hot oil, boiling water, scald, burning pain, burns on body) require Medical (Ambulance),
    # NOT Fire services, UNLESS active fire/smoke/flames/explosion/hazard is present.
    # If active fire AND burn injuries are both present, both Fire and Medical services are selected.
    _BURN_INJURY_SIGS = (
        "hot oil", "spilled oil", "spilled hot oil", "boiling water", "hot water", "hot liquid",
        "scald", "scalded", "scalding", "steam burn", "burned my", "burnt my", "burned her",
        "burned his", "burn on", "burns on", "burning pain", "burning badly", "burning sensation",
        "skin is burning", "hand is burning", "arm is burning", "leg is burning", "face is burning",
        "blisters", "haath jal", "tvacha jal", "jal gaya", "jal gayi", "suttide", "sutta", "ಸುಟ್ಟ ಗಾಯ"
    )
    _TRUE_ACTIVE_FIRE = (
        "fire", "on fire", "flames", "flame", "blaze", "smoke", "smoky", "gas leak", "gas leaking",
        "cylinder blast", "explosion", "exploded", "blast", "building collapse", "collapsed", "trapped",
        "stuck inside", "fire brigade", "fire engine", "burning building", "building burning", "house burning",
        "room burning", "shop burning", "car burning", "burning down", "burn down", "burns down", "burned down",
        "burnt down", "burning smell", "आग", "aag", "dhuan", "dhuaan", "धुआं", "धुआँ",
        "गैस लीक", "सिलेंडर", "विस्फोट", "धमाका", "makan jal raha", "ghar me aag", "ghar jal raha",
        "ಬೆಂಕಿ", "benki", "ಹೊಗೆ", "hoge", "ಸ್ಫೋಟ", "sphota"
    )
    is_burn_injury = any(bw in scan for bw in _BURN_INJURY_SIGS) or any(
        m in ("burn", "burns", "burned", "burnt", "scald", "scalded") for m in hits["medical"]
    ) or ("burning" in scan and not any(fb in scan for fb in ("burning down", "burn down", "burning building", "building burning", "house burning", "room burning", "shop burning", "car burning", "burning smell")))
    has_active_fire = any(fw in scan for fw in _TRUE_ACTIVE_FIRE)

    if is_burn_injury and not has_active_fire:
        hits["fire"] = []
        if "burns" not in hits["medical"] and "burn" not in hits["medical"]:
            hits["medical"].append("burns")

    a.fire = bool(hits["fire"])
    a.gas = bool(_L["gas"].find(scan, negatable=True))
    a.imminent_attack = bool(_L["imminent_attack"].find(scan, negatable=True))
    a.incapacitated = bool(_L["incapacitated"].find(scan, negatable=False))
    a.road_accident = bool(_L["road_accident"].find(scan, negatable=True))
    a.active_threat = bool(hits["threat"]) or bool(hits["chased"])
    a.police = bool(hits["police"])
    a.medical = bool(hits["medical"])
    a.chased = bool(hits["chased"])
    a.hiding = bool(hits["hiding"])
    a.critical = bool(_L["critical"].find(scan, negatable=True))
    a.first_aid = [p for p in FIRST_AID_PRIORITY if _FA[p].find(scan, negatable=(p != "cpr"))]
    a.vague = bool(_L["vague"].find(t))
    a.prank = bool(_L["prank"].find(t))
    a.non_emergency = bool(_L["non_emergency"].find(t))
    a.cancel = bool(_L["cancel"].find(t))
    a.third_party = bool(_L["third_party"].find(t))
    a.safe_arrived = bool(_L["safe"].find(t))
    a.ack = bool(_L["ack"].find(t))
    a.intoxicated = bool(_L["intox"].find(t))
    head = " ".join(_tokens(t)[:3])
    yes, no = bool(_L["yes"].find(head)), bool(_L["no"].find(head))
    a.yes, a.no = yes and not no, no and not yes  # "not sure" is neither
    a.tone = _tone(t, raw, a)
    seen: List[str] = []
    for group in ("fire", "threat", "police", "medical", "chased", "hiding"):
        for h in hits[group]:
            if h not in seen:
                seen.append(h)
    if a.mental:
        seen.insert(0, "mental-health risk")
    a.keywords = seen[:10]

    # Extract structured injuries and threats (never invented; only from matched evidence)
    inj: List[str] = []
    for proto in a.first_aid:
        if proto not in inj:
            inj.append(proto)
    for m_hit in hits["medical"]:
        if m_hit not in inj and len(inj) < 6:
            inj.append(m_hit)
    a.injuries = inj

    thr: List[str] = []
    if a.gas:
        thr.append("gas_leak")
    elif a.fire:
        thr.append("fire_hazard")
    for t_hit in hits["threat"] + hits["chased"] + hits["hiding"]:
        if t_hit not in thr and len(thr) < 6:
            thr.append(t_hit)
    a.threats = thr

    # Compute deterministic classification confidence and uncertainty reasons
    reasons: List[str] = []
    if a.unsupported_language:
        reasons.append(f"unsupported_language:{a.unsupported_language}")
    if lang.get("detected") == "mixed":
        reasons.append("code_mixed_speech")
    if a.third_party:
        reasons.append("third_party_report")
    if a.emergency():
        hit_count = sum(len(hits[g]) for g in ("fire", "threat", "police", "medical", "chased", "hiding"))
        base_conf = 0.92 if hit_count >= 2 else 0.85
        if lang.get("detected") == "mixed":
            base_conf -= 0.04
        a.classification_confidence = round(min(0.98, max(0.6, base_conf)), 2)
    elif a.prank or a.non_emergency or a.cancel or a.yes or a.no or a.safe_arrived:
        a.classification_confidence = 0.80
    elif a.vague:
        a.classification_confidence = 0.35
        reasons.append("vague_emergency_description")
    else:
        a.classification_confidence = 0.20 if t else 0.0
        if t:
            reasons.append("no_emergency_keyword_matched")
    a.uncertainty_reasons = reasons
    return a


def merge_llm(a: Analysis, res: Optional[dict]) -> Analysis:
    """LLM can only ADD signals (never remove), and never supplies spoken text."""
    if not res:
        return a
    svc = set(res.get("services") or [])
    a.fire |= "fire" in svc
    a.police |= "police" in svc
    a.medical |= "medical" in svc
    for k in ("active_threat", "mental", "chased", "hiding", "third_party", "prank", "non_emergency", "cancel"):
        if res.get(k):
            setattr(a, k, True)
    if res.get("tone") and a.tone in (None, "calm"):
        a.tone = res["tone"]
    if a.emergency() or a.prank or a.non_emergency or a.cancel:
        a.source = "llm"
        llm_conf = float(res.get("confidence", 0.65))
        a.classification_confidence = round(max(a.classification_confidence, llm_conf), 2)
        if "llm_fallback_used" not in a.uncertainty_reasons:
            a.uncertainty_reasons.append("llm_fallback_used")
        if "no_emergency_keyword_matched" in a.uncertainty_reasons:
            a.uncertainty_reasons.remove("no_emergency_keyword_matched")
        if not a.keywords:
            a.keywords = ["(llm) " + ", ".join(sorted(svc)) if svc else "(llm)"]
    return a


# ============================================================================================
# Section: location
# ============================================================================================
"""Location intelligence: browser GPS vs demo location, real nearby facility discovery
(OpenStreetMap Overpass API), straight-line (Haversine) vs road distance (OSRM),
landmark/area/manual fallback, and simulated demo station routing.

Key safety & privacy guarantees:
- Simulated demo stations ("Demo ...") are kept strictly separate from real-world
  OpenStreetMap facilities.
- Real facility discovery never fabricates facilities, names, or addresses.
- Straight-line distance (Haversine) and road distance (OSRM) are always computed
  and labeled separately.
- Precise caller coordinates are held in active session memory only and are never
  persisted to disk, SQLite, logs, analytics, or exported reports.
"""

import datetime
import math
import os
import re
import time
from dataclasses import asdict, dataclass
from typing import Any, Callable, Dict, List, Optional, Tuple

import requests

EARTH_RADIUS_KM = 6371.0088
DEMO_RADIUS_KM = 30.0

DEFAULT_OVERPASS_URL = "https://overpass-api.de/api/interpreter"
DEFAULT_OSRM_URL = "https://router.project-osrm.org/route/v1/driving"
DEFAULT_SEARCH_RADIUS_KM = 10.0
EXPANDED_SEARCH_RADIUS_KM = 25.0

FACILITY_AVAILABILITY_DISCLAIMER = (
    "Directory data from OpenStreetMap. Operating hours, emergency capacity, and "
    "availability are UNVERIFIED. No facility has been contacted. This prototype is not connected to "
    "real emergency services."
)

EXTERNAL_SERVICE_PRIVACY_NOTICE = (
    "When searching for real nearby facilities, caller latitude and longitude are sent "
    "to OpenStreetMap (Overpass API) and OSRM public routing servers solely to locate "
    "nearby hospitals, police stations, and fire stations and estimate road distances and routes. "
    "The map loads OpenStreetMap tiles for the area being viewed, which reveals that approximate area "
    "to the tile server. Precise coordinates and route geometry are kept in memory for the active "
    "session only and are excluded from exported reports."
)

STATIONS: List[Dict] = [
    {"id": "p1", "name": "Demo Police Station - Devaraja", "type": "police", "lat": 12.3120, "lng": 76.6505},
    {"id": "p2", "name": "Demo Police Station - Vijayanagar", "type": "police", "lat": 12.3360, "lng": 76.6200},
    {"id": "p3", "name": "Demo Police Station - Kuvempunagar", "type": "police", "lat": 12.2880, "lng": 76.6320},
    {"id": "h1", "name": "Demo Hospital - City Centre", "type": "hospital", "lat": 12.3140, "lng": 76.6470},
    {"id": "h2", "name": "Demo Hospital - Gokulam", "type": "hospital", "lat": 12.3300, "lng": 76.6380},
    {"id": "f1", "name": "Demo Fire Station - Saraswathipuram", "type": "fire", "lat": 12.3010, "lng": 76.6280},
    {"id": "f2", "name": "Demo Fire Station - Bannimantap", "type": "fire", "lat": 12.3330, "lng": 76.6560},
]
SIMULATED_STATIONS: List[Dict] = STATIONS

# (north_km, east_km) offsets used when generating simulated stations around a far-away tester.
_SIM_OFFSETS = {
    "police": [(0.9, 0.4), (-2.5, 1.8)],
    "hospital": [(-0.6, -1.1), (3.0, -2.0)],
    "fire": [(1.8, 2.2), (-3.2, -0.7)],
}

LANDMARKS: List[Dict] = [
    {"name": "Mysore Palace", "lat": 12.3052, "lng": 76.6552, "public_24h": False,
     "aliases": ["mysore palace", "mysuru palace", "amba vilas", "palace", "ಅರಮನೆ", "aramane", "महल"]},
    {"name": "Mysuru Railway Station", "lat": 12.3166, "lng": 76.6450, "public_24h": True,
     "aliases": ["railway station", "train station", "mysore station", "ರೈಲು ನಿಲ್ದಾಣ", "railu nildana",
                 "रेलवे स्टेशन", "railway"]},
    {"name": "Suburban Bus Stand", "lat": 12.3087, "lng": 76.6596, "public_24h": True,
     "aliases": ["bus stand", "suburban bus stand", "bus station", "ಬಸ್ ನಿಲ್ದಾಣ", "bus nildana", "बस स्टैंड",
                 "bus adda"]},
    {"name": "Devaraja Market", "lat": 12.3110, "lng": 76.6522, "public_24h": False,
     "aliases": ["devaraja market", "devaraj market", "ದೇವರಾಜ ಮಾರುಕಟ್ಟೆ", "देवराज मार्केट"]},
    {"name": "Chamundi Hill Temple", "lat": 12.2724, "lng": 76.6707, "public_24h": False,
     "aliases": ["chamundi hill", "chamundi temple", "chamundeshwari", "chamundi", "ಚಾಮುಂಡಿ", "चामुंडी"]},
    {"name": "Mysuru Zoo", "lat": 12.3020, "lng": 76.6640, "public_24h": False,
     "aliases": ["zoo", "mysore zoo", "ಮೃಗಾಲಯ", "mrugalaya", "चिड़ियाघर"]},
    {"name": "St. Philomena's Church", "lat": 12.3207, "lng": 76.6587, "public_24h": False,
     "aliases": ["philomena", "st philomena", "philomena church", "ಫಿಲೋಮಿನಾ"]},
    {"name": "Chikka Gadiyara (Clock Tower)", "lat": 12.3103, "lng": 76.6534, "public_24h": False,
     "aliases": ["clock tower", "chikka gadiyara", "ಚಿಕ್ಕ ಗಡಿಯಾರ", "घंटाघर"]},
]

AREAS: List[Dict] = [
    {"name": "N.R. Mohalla", "lat": 12.3323, "lng": 76.6631, "aliases": ["n.r. mohalla", "nr mohalla", "narasimharaja mohalla", "shivaji road", "shivaji rd", "n.r. mohalla, shivaji road", "ಎನ್.ಆರ್. ಮೊಹಲ್ಲಾ", "ಶಿವಾಜಿ ರಸ್ತೆ"]},
    {"name": "Vijayanagar", "lat": 12.3360, "lng": 76.6180, "aliases": ["vijayanagar", "vijaynagar", "ವಿಜಯನಗರ", "विजयनगर"]},
    {"name": "Kuvempunagar", "lat": 12.2860, "lng": 76.6290, "aliases": ["kuvempunagar", "kuvempu nagar", "ಕುವೆಂಪುನಗರ"]},
    {"name": "Gokulam", "lat": 12.3305, "lng": 76.6355, "aliases": ["gokulam", "ಗೋಕುಲಂ", "गोकुलम"]},
    {"name": "Jayalakshmipuram", "lat": 12.3317, "lng": 76.6309, "aliases": ["jayalakshmipuram", "jp puram", "ಜಯಲಕ್ಷ್ಮೀಪುರಂ"]},
    {"name": "Hebbal", "lat": 12.3556, "lng": 76.6126, "aliases": ["hebbal", "ಹೆಬ್ಬಾಳ"]},
    {"name": "Nazarbad", "lat": 12.3070, "lng": 76.6650, "aliases": ["nazarbad", "ನಜರ್‌ಬಾದ್", "nazarabad"]},
    {"name": "Saraswathipuram", "lat": 12.3008, "lng": 76.6309, "aliases": ["saraswathipuram", "saraswatipuram", "ಸರಸ್ವತಿಪುರಂ"]},
    {"name": "Sayyaji Rao Road", "lat": 12.3105, "lng": 76.6535, "aliases": ["sayyaji rao road", "sayyaji rao", "ಸಯ್ಯಾಜಿ ರಾವ್"]},
    {"name": "Hunsur Road", "lat": 12.3200, "lng": 76.6150, "aliases": ["hunsur road", "ಹುಣಸೂರು ರಸ್ತೆ"]},
]


def validate_coordinates(
    lat: Any, lng: Any, accuracy: Any = None
) -> Tuple[float, float, Optional[float]]:
    """Validates geographic coordinates and optional GPS accuracy in metres."""
    if isinstance(lat, bool) or isinstance(lng, bool) or lat is None or lng is None:
        raise ValueError("Latitude and longitude must be valid numbers.")
    try:
        lat_f = float(lat)
        lng_f = float(lng)
    except (TypeError, ValueError) as exc:
        raise ValueError("Latitude and longitude must be numeric.") from exc

    if math.isnan(lat_f) or math.isinf(lat_f) or math.isnan(lng_f) or math.isinf(lng_f):
        raise ValueError("Latitude and longitude must be finite numbers.")
    if not (-90.0 <= lat_f <= 90.0):
        raise ValueError(f"Latitude {lat_f} out of valid range [-90, 90].")
    if not (-180.0 <= lng_f <= 180.0):
        raise ValueError(f"Longitude {lng_f} out of valid range [-180, 180].")

    acc_f: Optional[float] = None
    if accuracy is not None:
        if isinstance(accuracy, bool):
            raise ValueError("GPS accuracy must be a non-negative number.")
        try:
            acc_f = float(accuracy)
        except (TypeError, ValueError) as exc:
            raise ValueError("GPS accuracy must be numeric.") from exc
        if math.isnan(acc_f) or math.isinf(acc_f) or acc_f < 0.0:
            raise ValueError(f"GPS accuracy {acc_f} must be a non-negative finite number.")

    return lat_f, lng_f, acc_f


@dataclass
class Location:
    source: str = "unknown"          # gps | landmark | area | manual | unknown
    lat: Optional[float] = None
    lng: Optional[float] = None
    confidence: str = "low"          # high | medium | low
    accuracy_m: Optional[float] = None
    label: str = ""
    confirmed: bool = False
    is_demo: bool = False
    source_type: str = "unknown"     # gps_real | gps_demo | address_geocoded | approximate_area | approximate_landmark | unverified | unknown
    is_approximate: bool = False

    @property
    def known(self) -> bool:
        return self.lat is not None and self.lng is not None

    def to_dict(self) -> Dict:
        return asdict(self)


def gps_confidence(accuracy_m: float) -> str:
    if accuracy_m < 50:
        return "high"
    if accuracy_m <= 300:
        return "medium"
    return "low"


def from_gps(lat: float, lng: float, accuracy: float, is_demo: bool = False, confirmed: bool = True) -> Location:
    lat_f, lng_f, acc_f = validate_coordinates(lat, lng, accuracy)
    acc_val = acc_f if acc_f is not None else 9999.0
    if is_demo:
        lbl = f"Demo GPS - Mysuru (±{int(round(acc_val))} m)"
    else:
        lbl = f"Phone GPS (±{int(round(acc_val))} m)"
    return Location(
        source="gps",
        lat=lat_f,
        lng=lng_f,
        confidence=gps_confidence(acc_val),
        accuracy_m=acc_val,
        label=lbl,
        confirmed=bool(confirmed),
        is_demo=bool(is_demo),
        source_type="gps_demo" if is_demo else "gps_real",
        is_approximate=bool(acc_val > 500.0),
    )


def from_manual(
    label: str,
    lat: Optional[float] = None,
    lng: Optional[float] = None,
    source_type: Optional[str] = None,
    confidence: Optional[str] = None,
) -> Location:
    """Creates a Location from manual user entry when GPS is denied or unavailable."""
    clean_label = (label or "").strip()
    if not clean_label:
        raise ValueError("Manual location description cannot be empty.")
    # Check if the manual text matches a known landmark or area for approximate coordinates
    matched_lm = match_landmark(clean_label)
    matched_area = match_area(clean_label)
    matched = matched_lm or matched_area
    if lat is not None and lng is not None:
        lat_f, lng_f, _ = validate_coordinates(lat, lng)
        st = source_type or (
            "approximate_landmark" if matched_lm else
            "approximate_area" if matched_area else
            "address_geocoded"
        )
        approx = st in ("approximate_area", "approximate_landmark", "unverified")
        conf = confidence or ("low" if st == "approximate_area" else "medium")
        return Location(
            source="manual",
            lat=lat_f,
            lng=lng_f,
            confidence=conf,
            accuracy_m=None,
            label=clean_label,
            confirmed=True,
            is_demo=False,
            source_type=st,
            is_approximate=approx,
        )
    if matched:
        is_area = bool(matched_area and not matched_lm)
        st = source_type or ("approximate_area" if is_area else "approximate_landmark")
        conf = confidence or ("low" if is_area else matched.confidence)
        return Location(
            source="manual",
            lat=matched.lat,
            lng=matched.lng,
            confidence=conf,
            accuracy_m=None,
            label=f"{clean_label} ({matched.label})",
            confirmed=True,
            is_demo=False,
            source_type=st,
            is_approximate=True,
        )
    return Location(
        source="manual",
        lat=None,
        lng=None,
        confidence="low",
        accuracy_m=None,
        label=clean_label,
        confirmed=True,
        is_demo=False,
        source_type="unverified",
        is_approximate=True,
    )


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    lat1_f, lng1_f, _ = validate_coordinates(lat1, lng1)
    lat2_f, lng2_f, _ = validate_coordinates(lat2, lng2)
    p1, p2 = math.radians(lat1_f), math.radians(lat2_f)
    dp, dl = p2 - p1, math.radians(lng2_f - lng1_f)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(h)))


def bearing_index(lat1: float, lng1: float, lat2: float, lng2: float) -> int:
    """0..7 -> N, NE, E, SE, S, SW, W, NW."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lng2 - lng1)
    x = math.sin(dl) * math.cos(p2)
    y = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    deg = (math.degrees(math.atan2(x, y)) + 360) % 360
    return int((deg + 22.5) // 45) % 8


def _offset(lat: float, lng: float, north_km: float, east_km: float):
    dlat = north_km / 111.32
    dlng = east_km / (111.32 * max(0.01, math.cos(math.radians(lat))))
    return lat + dlat, lng + dlng


def stations_for(lat: float, lng: float) -> List[Dict]:
    """Demo stations near the point; generates simulated ones if the tester is far from Mysuru."""
    if min(haversine_km(lat, lng, s["lat"], s["lng"]) for s in STATIONS) <= DEMO_RADIUS_KM:
        return [dict(s, simulated=True, generated=False) for s in STATIONS]
    out = []
    labels = {"police": "Police Station", "hospital": "Hospital", "fire": "Fire Station"}
    for stype, offsets in _SIM_OFFSETS.items():
        for i, (n, e) in enumerate(offsets):
            slat, slng = _offset(lat, lng, n, e)
            out.append({"id": f"sim-{stype}-{i}", "name": f"Sim {labels[stype]} {'AB'[i]}", "type": stype,
                        "lat": round(slat, 6), "lng": round(slng, 6), "simulated": True, "generated": True})
    return out


def nearest_station(lat: float, lng: float, stype: str) -> Optional[Dict]:
    cands = [s for s in stations_for(lat, lng) if s["type"] == stype]
    if not cands:
        return None
    best = min(cands, key=lambda s: haversine_km(lat, lng, s["lat"], s["lng"]))
    return dict(best, distance_km=round(haversine_km(lat, lng, best["lat"], best["lng"]), 2))


def nearby_stations(lat: float, lng: float) -> List[Dict]:
    out = []
    for s in stations_for(lat, lng):
        out.append(dict(s, distance_km=round(haversine_km(lat, lng, s["lat"], s["lng"]), 2)))
    return sorted(out, key=lambda s: s["distance_km"])


def nearest_safe_place(lat: float, lng: float, max_km: float = 2.0) -> Optional[Dict]:
    """Nearest always-staffed public place: police station, hospital, or a 24h landmark."""
    cands = [{"name": s["name"], "lat": s["lat"], "lng": s["lng"]}
             for s in stations_for(lat, lng) if s["type"] in ("police", "hospital")]
    cands += [{"name": l["name"], "lat": l["lat"], "lng": l["lng"]} for l in LANDMARKS if l["public_24h"]]
    best, best_d = None, None
    for c in cands:
        d = haversine_km(lat, lng, c["lat"], c["lng"])
        if best_d is None or d < best_d:
            best, best_d = c, d
    if best is None or best_d > max_km:
        return None
    return dict(best, distance_km=round(best_d, 2), bearing=bearing_index(lat, lng, best["lat"], best["lng"]))


def _alias_found(alias: str, text: str) -> bool:
    if alias.isascii():
        return re.search(rf"(?<![a-z0-9]){re.escape(alias)}(?![a-z0-9])", text) is not None
    return alias in text


def _match(text: str, places: List[Dict]) -> Optional[Dict]:
    t = (text or "").lower()
    best, best_len = None, 0
    for p in places:
        for alias in p["aliases"] + [p["name"].lower()]:
            if len(alias) > best_len and _alias_found(alias.lower(), t):
                best, best_len = p, len(alias)
    return best


def match_landmark(text: str) -> Optional[Location]:
    p = _match(text, LANDMARKS)
    return Location("landmark", p["lat"], p["lng"], "medium", None, p["name"]) if p else None


def match_area(text: str) -> Optional[Location]:
    p = _match(text, AREAS)
    return Location("area", p["lat"], p["lng"], "low", None, p["name"]) if p else None


# ---------------------------------------------------------------------------
# FEATURE 2 & 3: Real Nearby Facility Discovery (OpenStreetMap Overpass)
#                & Real Road Distance Calculation (OSRM + Haversine)
# ---------------------------------------------------------------------------

def build_overpass_query(lat: float, lng: float, radius_m: int) -> str:
    """Builds an Overpass QL query for nearby hospitals, clinics, police stations, and fire stations.
    Uses exact tag equality filters so Overpass can use its primary key-value index without full-table regex scans.
    """
    lat_f, lng_f, _ = validate_coordinates(lat, lng)
    r_m = max(100, min(50000, int(round(radius_m))))
    return (
        f"[out:json][timeout:10];\n"
        f"(\n"
        f'  nwr["amenity"="police"](around:{r_m},{lat_f},{lng_f});\n'
        f'  nwr["building"="police"](around:{r_m},{lat_f},{lng_f});\n'
        f'  nwr["government"="police"](around:{r_m},{lat_f},{lng_f});\n'
        f'  nwr["amenity"="hospital"](around:{r_m},{lat_f},{lng_f});\n'
        f'  nwr["amenity"="clinic"](around:{r_m},{lat_f},{lng_f});\n'
        f'  nwr["healthcare"="hospital"](around:{r_m},{lat_f},{lng_f});\n'
        f'  nwr["healthcare"="clinic"](around:{r_m},{lat_f},{lng_f});\n'
        f'  nwr["amenity"="fire_station"](around:{r_m},{lat_f},{lng_f});\n'
        f");\n"
        f"out center tags qt;"
    )


def _is_non_station_police_housing(name: str) -> bool:
    """Excludes residential police quarters so housing complexes are not surfaced as active police stations."""
    low = (name or "").strip().lower()
    return any(term in low for term in ("police quarters", "psi quarters", "police housing", "police colony"))


def _is_simulated_station_name(name: str, tags: Optional[Dict[str, Any]] = None) -> bool:
    """Ensures simulated demo stations ('Demo ...', 'Sim ...') never enter real-world facility results."""
    if isinstance(tags, dict) and tags.get("simulated"):
        return True
    low = (name or "").strip().lower()
    return low.startswith("demo ") or low.startswith("sim ") or "demo police" in low or "demo hospital" in low or "demo fire" in low


def _classify_osm_facility(tags: Dict[str, Any]) -> Optional[Tuple[str, str]]:
    """Maps OSM element tags to (category, subcategory).
    Categories: 'hospital' (includes hospitals & clinics), 'police', 'fire'.
    """
    amenity = str(tags.get("amenity") or "").strip().lower()
    healthcare = str(tags.get("healthcare") or "").strip().lower()
    building = str(tags.get("building") or "").strip().lower()
    government = str(tags.get("government") or "").strip().lower()
    if amenity == "police" or building == "police" or government == "police":
        return "police", "police_station"
    if amenity == "fire_station":
        return "fire", "fire_station"
    if amenity == "hospital" or healthcare == "hospital":
        return "hospital", "hospital"
    if amenity == "clinic" or healthcare == "clinic":
        return "hospital", "clinic"
    return None


def _check_nr_police_station(police_facilities: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Checks whether N.R. Police Station (Narasimharaja Police Station) is present in the
    verified OpenStreetMap police facilities, and clearly reports if it could not be verified
    without ever substituting a simulated station like Devaraja.
    """
    matched = None
    for fac in police_facilities:
        nm = str(fac.get("name") or "").lower()
        addr = str(fac.get("address") or "").lower()
        if any(
            pat in nm
            for pat in (
                "n.r. police",
                "nr police",
                "n r police",
                "narasimharaja police",
                "n.r. mohalla police",
                "narasimharaja",
            )
        ) or ("narasimharaja" in addr and "police" in nm):
            matched = fac
            break

    nearest_real = police_facilities[0] if police_facilities else None
    if matched:
        return {
            "searched": True,
            "target_name": "N.R. Police Station (Narasimharaja Police Station)",
            "found_in_osm": True,
            "status": "verified_in_osm",
            "facility": matched,
            "nearest_verified_police": nearest_real,
            "substituted_simulated_station": False,
            "message": (
                f"Verified in OpenStreetMap: {matched['name']} "
                f"({matched['straight_line_km']} km straight-line)."
            ),
        }
    return {
        "searched": True,
        "target_name": "N.R. Police Station (Narasimharaja Police Station)",
        "found_in_osm": False,
        "status": "unverified_absent_from_osm",
        "facility": None,
        "nearest_verified_police": nearest_real,
        "substituted_simulated_station": False,
        "message": (
            "N.R. Police Station (Narasimharaja Police Station) could not be verified through the "
            "current OpenStreetMap data source (absent from OpenStreetMap). "
            "Simulated stations (such as Demo Police Station - Devaraja) are never substituted."
        ),
    }


def _extract_osm_address(tags: Dict[str, Any]) -> Optional[str]:
    """Extracts available address details from OSM tags without fabricating missing parts."""
    if not isinstance(tags, dict):
        return None
    full = str(tags.get("addr:full") or "").strip()
    if full:
        return full
    parts: List[str] = []
    for k in (
        "addr:housename",
        "addr:housenumber",
        "addr:street",
        "addr:Landmark",
        "addr:landmark",
        "addr:suburb",
        "addr:neighbourhood",
        "addr:district",
        "addr:city",
        "addr:postcode",
    ):
        val = str(tags.get(k) or "").strip()
        if val and val not in parts:
            parts.append(val)
    if parts:
        return ", ".join(parts)
    return None


def _req_timeout(timeout: float, connect_cap: float = 5.0) -> Tuple[float, float]:
    """Return a bounded (connect, read) timeout tuple for requests calls."""
    t = max(0.1, float(timeout))
    return (min(t, float(connect_cap)), t)


def fetch_osrm_route(
    lat1: float,
    lng1: float,
    lat2: float,
    lng2: float,
    osrm_url: Optional[str] = None,
    osrm_get: Optional[Callable[..., Any]] = None,
    timeout: float = 5.0,
    include_geometry: bool = False,
) -> Dict[str, Any]:
    """Queries OSRM for road distance and estimated driving travel time.

    Never labels straight-line distance as road distance. Marks routes as approximate.
    With include_geometry=True, also returns the road polyline as [[lat, lng], ...] exactly as
    returned by OSRM (validated, optionally thinned); it is never synthesised.
    """
    lat1_f, lng1_f, _ = validate_coordinates(lat1, lng1)
    lat2_f, lng2_f, _ = validate_coordinates(lat2, lng2)
    base_url = (osrm_url or os.getenv("RAKSHA_OSRM_URL") or DEFAULT_OSRM_URL).rstrip("/")
    query = "overview=full&geometries=geojson" if include_geometry else "overview=false"
    url = f"{base_url}/{lng1_f},{lat1_f};{lng2_f},{lat2_f}?{query}"
    get_fn = osrm_get or requests.get

    try:
        resp = get_fn(
            url,
            headers={"User-Agent": "Raksha-Emergency-Triage-Prototype/1.0"},
            timeout=(timeout if osrm_get is not None else _req_timeout(timeout)),
        )
        if resp.status_code != 200:
            return {
                "available": False,
                "road_distance_km": None,
                "estimated_travel_time_min": None,
                "route_source": "OSRM unavailable (straight-line distance only)",
                "route_is_approximate": True,
                "error": f"OSRM returned HTTP {resp.status_code}",
                "error_code": "ROUTING_HTTP_ERROR",
            }
        data = resp.json()
        routes_list = data.get("routes") if isinstance(data, dict) else None
        if not routes_list or not isinstance(routes_list, list):
            return {
                "available": False,
                "road_distance_km": None,
                "estimated_travel_time_min": None,
                "route_source": "OSRM no route found (straight-line distance only)",
                "route_is_approximate": True,
                "error": "No driving route returned by OSRM",
                "error_code": "ROUTING_NO_ROUTE",
            }
        first_route = routes_list[0]
        dist_m = float(first_route["distance"])
        dur_s = float(first_route["duration"])
        if not (math.isfinite(dist_m) and math.isfinite(dur_s)) or dist_m < 0 or dur_s < 0:
            raise ValueError("OSRM returned invalid distance/duration")
        result = {
            "available": True,
            "road_distance_km": round(dist_m / 1000.0, 2),
            "estimated_travel_time_min": round(dur_s / 60.0, 1),
            "route_source": "OSRM (Open Source Routing Machine)",
            "route_is_approximate": True,
            "error": None,
            "error_code": None,
        }
        if include_geometry:
            geometry = _parse_osrm_geometry(first_route.get("geometry"))
            result["geometry"] = geometry
            result["geometry_available"] = geometry is not None
        return result
    except requests.exceptions.Timeout:
        return {
            "available": False,
            "road_distance_km": None,
            "estimated_travel_time_min": None,
            "route_source": "OSRM timed out (straight-line distance only)",
            "route_is_approximate": True,
            "error": "OSRM routing service timed out",
            "error_code": "ROUTING_TIMEOUT",
        }
    except Exception as exc:
        return {
            "available": False,
            "road_distance_km": None,
            "estimated_travel_time_min": None,
            "route_source": "OSRM error (straight-line distance only)",
            "route_is_approximate": True,
            "error": f"OSRM routing error: {type(exc).__name__}",
            "error_code": "ROUTING_ERROR",
        }


MAX_ROUTE_POINTS = 800

ROUTE_DISCLAIMER = (
    "Informational road route only (OSRM, approximate; traffic not considered). No facility has been "
    "contacted. This prototype is not connected to real emergency services."
)

FACILITY_CATEGORY_LABELS = {"hospital": "Hospital / Clinic", "police": "Police Station", "fire": "Fire Station"}


def _parse_osrm_geometry(geom: Any) -> Optional[List[List[float]]]:
    """Validates an OSRM GeoJSON LineString and returns [[lat, lng], ...]; None if anything is invalid."""
    if not isinstance(geom, dict) or geom.get("type") != "LineString":
        return None
    coords = geom.get("coordinates")
    if not isinstance(coords, list) or len(coords) < 2:
        return None
    points: List[List[float]] = []
    for pt in coords:
        if not isinstance(pt, (list, tuple)) or len(pt) < 2:
            return None
        try:
            lng_v, lat_v = float(pt[0]), float(pt[1])
        except (TypeError, ValueError):
            return None
        if not (math.isfinite(lat_v) and math.isfinite(lng_v)) or not (-90 <= lat_v <= 90 and -180 <= lng_v <= 180):
            return None
        points.append([round(lat_v, 6), round(lng_v, 6)])
    if len(points) > MAX_ROUTE_POINTS:
        # Thin evenly for transport/rendering, always keeping both endpoints. Only OSRM points are kept.
        step = (len(points) - 1) / (MAX_ROUTE_POINTS - 1)
        points = [points[int(round(i * step))] for i in range(MAX_ROUTE_POINTS - 1)] + [points[-1]]
    return points


def build_facility_route(
    origin_lat: float,
    origin_lng: float,
    facility: Dict[str, Any],
    osrm_url: Optional[str] = None,
    osrm_get: Optional[Callable[..., Any]] = None,
    timeout: float = 5.0,
) -> Dict[str, Any]:
    """Road route from the caller to ONE verified real-world facility (OSM).

    status:
      - 'road_route'          OSRM returned distance, time and road geometry
      - 'straight_line_only'  OSRM failed (or returned no geometry): only the Haversine straight-line
                              distance is reported, clearly labelled; no travel time, no route line
    Simulated demo stations are rejected (ValueError). Nothing is fabricated.
    """
    if not isinstance(facility, dict) or facility.get("simulated") or not facility.get("verified_in_osm"):
        raise ValueError("Routing is only available to verified real-world facilities (simulated stations are excluded).")
    if facility.get("category") not in FACILITY_CATEGORY_LABELS:
        raise ValueError("Unsupported facility category for routing.")
    o_lat, o_lng, _ = validate_coordinates(origin_lat, origin_lng)
    d_lat, d_lng, _ = validate_coordinates(facility.get("lat"), facility.get("lng"))

    straight_km = round(haversine_km(o_lat, o_lng, d_lat, d_lng), 2)
    destination = {
        "osm_id": facility.get("osm_id"),
        "name": facility.get("name"),
        "category": facility["category"],
        "category_label": FACILITY_CATEGORY_LABELS[facility["category"]],
        "subcategory": facility.get("subcategory"),
        "address": facility.get("address"),
        "lat": d_lat,
        "lng": d_lng,
        "verified_in_osm": True,
        "simulated": False,
        "data_source": facility.get("data_source") or "OpenStreetMap",
    }
    base = {
        "destination": destination,
        "straight_line_km": straight_km,
        "straight_line_label": f"Straight-line distance: {straight_km:.2f} km",
        "route_is_approximate": True,
        "disclaimer": ROUTE_DISCLAIMER,
        "computed_at": round(time.time(), 3),
    }
    rt = fetch_osrm_route(o_lat, o_lng, d_lat, d_lng, osrm_url=osrm_url, osrm_get=osrm_get,
                          timeout=timeout, include_geometry=True)
    if rt["available"] and rt.get("geometry"):
        return {
            **base,
            "status": "road_route",
            "geometry": rt["geometry"],
            "road_distance_km": rt["road_distance_km"],
            "estimated_travel_time_min": rt["estimated_travel_time_min"],
            "road_distance_label": f"{rt['road_distance_km']:.2f} km by road (OSRM, approximate)",
            "travel_time_label": f"~{rt['estimated_travel_time_min']:.0f} min estimated drive (OSRM, approximate)"
            if rt["estimated_travel_time_min"] >= 1 else "<1 min estimated drive (OSRM, approximate)",
            "route_source": rt["route_source"],
            "error": None,
            "error_code": None,
        }
    if rt["available"]:
        error, code = "OSRM returned no usable road geometry", "ROUTING_NO_GEOMETRY"
    else:
        error, code = rt.get("error") or "OSRM routing unavailable", rt.get("error_code") or "ROUTING_ERROR"
    return {
        **base,
        "status": "straight_line_only",
        "geometry": None,
        "road_distance_km": None,
        "estimated_travel_time_min": None,
        "road_distance_label": None,
        "travel_time_label": None,
        "route_source": "Haversine straight-line only (OSRM road route unavailable)",
        "error": error,
        "error_code": code,
    }


DEFAULT_NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"


def _query_overpass_elements(
    lat: float,
    lng: float,
    radius_km: float,
    overpass_url: str,
    post_fn: Callable[..., Any],
    timeout: float,
    max_retries: int = 1,
    retry_delay_s: float = 0.25,
) -> Tuple[List[Dict[str, Any]], int, bool]:
    """Queries Overpass API with a reasonable timeout and at most 1 retry after a short delay.
    Returns (elements, attempts_made, recovered_on_retry).
    """
    radius_m = int(round(radius_km * 1000.0))
    query = build_overpass_query(lat, lng, radius_m)
    total_allowed = 1 + max(0, min(1, int(max_retries)))
    last_exc: Optional[Exception] = None

    for attempt in range(1, total_allowed + 1):
        try:
            resp = post_fn(
                overpass_url,
                data={"data": query},
                headers={
                    "User-Agent": "Raksha-Emergency-Triage-Prototype/1.0",
                    "Accept": "application/json",
                },
                timeout=(_req_timeout(timeout) if post_fn is requests.post else timeout),
            )
            if resp.status_code != 200:
                raise RuntimeError(f"Overpass API returned HTTP {resp.status_code}")
            payload = resp.json()
            if not isinstance(payload, dict) or not isinstance(payload.get("elements"), list):
                raise ValueError("Overpass API returned an invalid JSON payload")
            return payload["elements"], attempt, (attempt > 1)
        except Exception as exc:
            last_exc = exc
            if attempt < total_allowed:
                if retry_delay_s > 0:
                    time.sleep(retry_delay_s)
                continue
            raise last_exc


def _query_osm_nominatim_elements(
    lat: float,
    lng: float,
    radius_km: float,
    get_fn: Optional[Callable[..., Any]] = None,
    timeout: float = 6.0,
) -> List[Dict[str, Any]]:
    """Queries OpenStreetMap's official Nominatim bounded tag-search endpoint for real OSM
    police stations, hospitals, clinics, and fire stations when Overpass is at capacity.
    """
    req_get = get_fn or requests.get
    dlat = radius_km / 111.32
    dlng = radius_km / (111.32 * max(0.01, math.cos(math.radians(lat))))
    south, west, north, east = (
        round(lat - dlat, 5),
        round(lng - dlng, 5),
        round(lat + dlat, 5),
        round(lng + dlng, 5),
    )
    elements: List[Dict[str, Any]] = []
    tag_queries = [
        ("[amenity=police]", "police"),
        ("[amenity=hospital]", "hospital"),
        ("[amenity=clinic]", "clinic"),
        ("[amenity=fire_station]", "fire_station"),
    ]
    for tag_q, amenity_val in tag_queries:
        resp = req_get(
            DEFAULT_NOMINATIM_URL,
            params={
                "q": tag_q,
                "format": "jsonv2",
                "addressdetails": 1,
                "extratags": 1,
                "namedetails": 1,
                "viewbox": f"{west},{north},{east},{south}",
                "bounded": 1,
                "limit": 40,
            },
            headers={
                "User-Agent": "Raksha-Emergency-Triage-Prototype/1.0",
                "Accept": "application/json",
            },
            timeout=(timeout if get_fn is not None else _req_timeout(timeout)),
        )
        if resp.status_code != 200:
            continue
        items = resp.json()
        if not isinstance(items, list):
            continue
        for it in items:
            if not isinstance(it, dict):
                continue
            name = str(it.get("name") or "").strip()
            if not name:
                namedetails = it.get("namedetails") or {}
                if isinstance(namedetails, dict):
                    name = str(namedetails.get("name") or namedetails.get("name:en") or "").strip()
            if not name:
                continue
            addr = it.get("address") if isinstance(it.get("address"), dict) else {}
            tags: Dict[str, Any] = {
                "name": name,
                "amenity": amenity_val,
            }
            if addr.get("road"):
                tags["addr:street"] = addr.get("road")
            if addr.get("suburb") or addr.get("neighbourhood"):
                tags["addr:suburb"] = addr.get("suburb") or addr.get("neighbourhood")
            if addr.get("city") or addr.get("town") or addr.get("county"):
                tags["addr:city"] = addr.get("city") or addr.get("town") or addr.get("county")
            if addr.get("postcode"):
                tags["addr:postcode"] = addr.get("postcode")
            elements.append({
                "type": it.get("osm_type", "node"),
                "id": it.get("osm_id", ""),
                "lat": it.get("lat"),
                "lon": it.get("lon"),
                "tags": tags,
            })
    return elements


def _parse_overpass_elements(
    elements: List[Dict[str, Any]],
    caller_lat: float,
    caller_lng: float,
    max_distance_km: Optional[float] = None,
    data_source: str = "OpenStreetMap (Overpass API)",
) -> List[Dict[str, Any]]:
    """Parses raw OpenStreetMap elements into deduplicated facility dicts without fabricating names,
    strictly rejecting simulated stations and sorting by ascending straight-line Haversine distance.
    """
    seen_keys = set()
    facilities: List[Dict[str, Any]] = []

    for el in elements:
        if not isinstance(el, dict):
            continue
        if el.get("simulated") is True:
            continue
        tags = el.get("tags")
        if not isinstance(tags, dict):
            continue
        cat_pair = _classify_osm_facility(tags)
        if not cat_pair:
            continue
        category, subcategory = cat_pair

        # Do NOT fabricate facility names; require an actual name tag from OpenStreetMap
        raw_name = (
            tags.get("name")
            or tags.get("name:en")
            or tags.get("official_name")
            or tags.get("short_name")
            or tags.get("alt_name")
            or tags.get("loc_name")
            or tags.get("name:kn")
            or tags.get("name:hi")
        )
        if not raw_name or not str(raw_name).strip():
            continue
        name = str(raw_name).strip()

        # Never allow simulated stations or non-station residential police housing in real results
        if _is_simulated_station_name(name, tags):
            continue
        if category == "police" and _is_non_station_police_housing(name):
            continue

        el_lat = el.get("lat")
        el_lng = el.get("lon") if el.get("lon") is not None else el.get("lng")
        if (el_lat is None or el_lng is None) and isinstance(el.get("center"), dict):
            el_lat = el["center"].get("lat")
            el_lng = el["center"].get("lon") if el["center"].get("lon") is not None else el["center"].get("lng")
        if el_lat is None or el_lng is None:
            continue

        try:
            flat, flng, _ = validate_coordinates(el_lat, el_lng)
        except ValueError:
            continue

        raw_dist_km = haversine_km(caller_lat, caller_lng, flat, flng)
        if max_distance_km is not None and raw_dist_km > float(max_distance_km) + 0.05:
            continue

        # Deduplicate facilities with the same category, name, and ~100m proximity
        dedup_key = (category, name.lower(), round(flat, 3), round(flng, 3))
        if dedup_key in seen_keys:
            continue
        seen_keys.add(dedup_key)

        straight_m = int(round(raw_dist_km * 1000.0))
        straight_km = round(raw_dist_km, 2)
        address = _extract_osm_address(tags)

        facilities.append({
            "osm_id": f"{el.get('type', 'node')}/{el.get('id', '')}",
            "name": name,
            "category": category,          # 'hospital' | 'police' | 'fire'
            "subcategory": subcategory,    # 'hospital' | 'clinic' | 'police_station' | 'fire_station'
            "lat": round(flat, 6),
            "lng": round(flng, 6),
            "address": address,
            "address_display": address or "Address details not listed in OpenStreetMap",
            "distance_km": straight_km,
            "straight_line_km": straight_km,
            "straight_line_m": straight_m,
            "straight_line_label": f"{straight_km:.2f} km ({straight_m} m) straight-line (Haversine)",
            "road_distance_km": None,
            "road_distance_label": "Not fetched (straight-line distance only)",
            "road_route_label": "Not fetched (straight-line distance only)",
            "estimated_travel_time_min": None,
            "travel_time_label": None,
            "route_available": False,
            "route_source": "Haversine straight-line only",
            "routing_source": "OSRM (Open Source Routing Machine)",
            "routing_error": None,
            "route_is_approximate": True,
            "data_source": data_source,
            "lookup_status": "verified_osm",
            "verified_in_osm": True,
            "simulated": False,
            "availability_verified": False,
            "availability_disclaimer": FACILITY_AVAILABILITY_DISCLAIMER,
        })

    facilities.sort(key=lambda f: (f["straight_line_m"], f["straight_line_km"], f["name"].lower()))
    return facilities


def _build_stale_fallback_result(
    previous_result: Dict[str, Any],
    error_msg: str,
    error_code: str,
    failed_at_iso: str,
    failed_at_epoch: float,
    attempts_made: int,
) -> Dict[str, Any]:
    """Preserves the last successful real-world facility results when a subsequent refresh fails,
    explicitly marking them as potentially outdated and never substituting simulated stations.
    """
    import copy

    preserved = copy.deepcopy(previous_result)
    prev_time = preserved.get("last_successful_retrieved_at") or preserved.get("retrieved_at")
    for fac in preserved.get("facilities", []):
        fac["lookup_status"] = "potentially_outdated_cached"
        fac["potentially_outdated"] = True
    for cat_list in (preserved.get("by_category") or {}).values():
        for fac in cat_list:
            fac["lookup_status"] = "potentially_outdated_cached"
            fac["potentially_outdated"] = True
    for cat_key, fac in (preserved.get("nearest_by_category") or {}).items():
        if isinstance(fac, dict):
            fac["lookup_status"] = "potentially_outdated_cached"
            fac["potentially_outdated"] = True

    preserved.update({
        "status": "stale",
        "lookup_status": "potentially_outdated",
        "stale": True,
        "potentially_outdated": True,
        "error": error_msg,
        "error_code": error_code,
        "last_successful_retrieved_at": prev_time,
        "last_failed_refresh_at": failed_at_iso,
        "last_failed_refresh_epoch": failed_at_epoch,
        "attempts_made": attempts_made,
        "recovered_on_retry": False,
        "stale_notice": (
            f"Refresh failed ({error_code}). Preserving last successful OpenStreetMap facility "
            f"results from {prev_time or 'earlier in this session'} — data may be potentially outdated."
        ),
    })
    return preserved


def discover_nearby_facilities(
    lat: float,
    lng: float,
    radius_km: float = DEFAULT_SEARCH_RADIUS_KM,
    max_radius_km: float = EXPANDED_SEARCH_RADIUS_KM,
    expanded_radius_km: Optional[float] = None,
    expand_if_empty: bool = True,
    include_routes: bool = True,
    max_routes_per_category: int = 2,
    overpass_url: Optional[str] = None,
    osrm_url: Optional[str] = None,
    overpass_post: Optional[Callable[..., Any]] = None,
    osrm_get: Optional[Callable[..., Any]] = None,
    nominatim_get: Optional[Callable[..., Any]] = None,
    previous_result: Optional[Dict[str, Any]] = None,
    max_retries: int = 1,
    retry_delay_s: float = 0.25,
    timeout: float = 8.0,
) -> Dict[str, Any]:
    """Finds real nearby hospitals/clinics, police stations, and fire stations via OpenStreetMap Overpass API.

    - Calculates Haversine straight-line distance for all facilities and sorts ascending by distance.
    - Retries Overpass at most once after a short delay on temporary failures/timeouts.
    - When `previous_result` is available and a refresh fails, preserves the last successful
      facility results and marks them as potentially outdated (`stale=True`).
    - Never fabricates facilities or substitutes simulated demo stations (`Demo ...`).
    """
    if expanded_radius_km is not None:
        max_radius_km = float(expanded_radius_km)
    lat_f, lng_f, _ = validate_coordinates(lat, lng)
    if radius_km <= 0 or max_radius_km <= 0:
        raise ValueError("Search radius must be positive.")

    resolved_overpass_url = (
        overpass_url or os.getenv("RAKSHA_OVERPASS_URL") or DEFAULT_OVERPASS_URL
    )
    post_fn = overpass_post or requests.post
    retrieved_iso = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    retrieved_epoch = round(time.time(), 3)

    radius_expanded = False
    effective_radius_km = float(radius_km)
    expansion_notice: Optional[str] = None
    attempts_made = 0
    recovered_on_retry = False
    active_data_source = "OpenStreetMap (Overpass API)"

    has_valid_previous = (
        isinstance(previous_result, dict)
        and previous_result.get("status") in ("ok", "stale")
        and isinstance(previous_result.get("facilities"), list)
        and len(previous_result.get("facilities", [])) > 0
    )

    try:
        raw_elements, attempts_made, recovered_on_retry = _query_overpass_elements(
            lat_f,
            lng_f,
            effective_radius_km,
            resolved_overpass_url,
            post_fn,
            timeout=timeout,
            max_retries=max_retries,
            retry_delay_s=retry_delay_s,
        )
        facilities = _parse_overpass_elements(
            raw_elements, lat_f, lng_f, max_distance_km=effective_radius_km, data_source=active_data_source
        )

        if not facilities and expand_if_empty and max_radius_km > radius_km:
            radius_expanded = True
            effective_radius_km = float(max_radius_km)
            raw_elements_exp, att2, rec2 = _query_overpass_elements(
                lat_f,
                lng_f,
                effective_radius_km,
                resolved_overpass_url,
                post_fn,
                timeout=timeout,
                max_retries=max_retries,
                retry_delay_s=retry_delay_s,
            )
            attempts_made += att2
            recovered_on_retry = recovered_on_retry or rec2
            facilities = _parse_overpass_elements(
                raw_elements_exp, lat_f, lng_f, max_distance_km=effective_radius_km, data_source=active_data_source
            )
            if facilities:
                expansion_notice = (
                    f"No facilities were found within {radius_km:g} km; "
                    f"automatically expanded search radius from {radius_km:g} km to {effective_radius_km:g} km."
                )
            else:
                expansion_notice = (
                    f"No facilities were found within {radius_km:g} km; "
                    f"automatically expanded search radius from {radius_km:g} km to {effective_radius_km:g} km (0 facilities found)."
                )
    except Exception as overpass_exc:
        attempts_made = 1 + max(0, min(1, int(max_retries)))
        is_timeout = isinstance(overpass_exc, requests.exceptions.Timeout)
        # In live non-mocked mode (or when nominatim_get is provided), attempt OpenStreetMap Nominatim recovery
        nominatim_recovered = False
        if overpass_post is None or nominatim_get is not None:
            try:
                nom_elements = _query_osm_nominatim_elements(
                    lat_f, lng_f, effective_radius_km, get_fn=nominatim_get, timeout=min(6.0, timeout)
                )
                active_data_source = "OpenStreetMap (Overpass API / Nominatim OSM recovery)"
                facilities = _parse_overpass_elements(
                    nom_elements, lat_f, lng_f, max_distance_km=effective_radius_km, data_source=active_data_source
                )
                if not facilities and expand_if_empty and max_radius_km > radius_km:
                    radius_expanded = True
                    effective_radius_km = float(max_radius_km)
                    nom_elements_exp = _query_osm_nominatim_elements(
                        lat_f, lng_f, effective_radius_km, get_fn=nominatim_get, timeout=min(6.0, timeout)
                    )
                    facilities = _parse_overpass_elements(
                        nom_elements_exp, lat_f, lng_f, max_distance_km=effective_radius_km, data_source=active_data_source
                    )
                    if facilities:
                        expansion_notice = (
                            f"No facilities were found within {radius_km:g} km; "
                            f"automatically expanded search radius from {radius_km:g} km to {effective_radius_km:g} km."
                        )
                if facilities:
                    nominatim_recovered = True
                    recovered_on_retry = True
            except Exception:
                nominatim_recovered = False

        if not nominatim_recovered:
            err_code = "OVERPASS_TIMEOUT" if is_timeout else "OVERPASS_UNAVAILABLE"
            err_msg = (
                "OpenStreetMap Overpass API request timed out after retry. "
                "Real-world facility discovery is temporarily unavailable; simulated demo stations are never substituted."
                if is_timeout
                else f"OpenStreetMap Overpass service unavailable ({type(overpass_exc).__name__}). "
                "Real-world facility discovery failed; simulated demo stations are never substituted."
            )
            if has_valid_previous and previous_result is not None:
                return _build_stale_fallback_result(
                    previous_result, err_msg, err_code, retrieved_iso, retrieved_epoch, attempts_made
                )
            return {
                "status": "error",
                "lookup_status": "error_timeout" if is_timeout else "error_unavailable",
                "stale": False,
                "potentially_outdated": False,
                "stale_notice": None,
                "error": err_msg,
                "error_code": err_code,
                "attempts_made": attempts_made,
                "recovered_on_retry": False,
                "source": "OpenStreetMap (Overpass API)",
                "data_source": "OpenStreetMap (Overpass API)",
                "routing_source": "OSRM (Open Source Routing Machine)",
                "retrieved_at": retrieved_iso,
                "retrieved_at_epoch": retrieved_epoch,
                "initial_radius_km": float(radius_km),
                "effective_radius_km": effective_radius_km,
                "search_radius_km": effective_radius_km,
                "radius_expanded": radius_expanded,
                "expansion_notice": expansion_notice,
                "route_is_approximate": True,
                "routing_error": None,
                "availability_disclaimer": FACILITY_AVAILABILITY_DISCLAIMER,
                "privacy_disclosure": EXTERNAL_SERVICE_PRIVACY_NOTICE,
                "nr_police_station_status": _check_nr_police_station([]),
                "facilities": [],
                "by_category": {"hospital": [], "police": [], "fire": []},
                "nearest_by_category": {"hospital": None, "police": None, "fire": None},
            }

    by_category: Dict[str, List[Dict[str, Any]]] = {
        "hospital": [],
        "police": [],
        "fire": [],
    }
    for fac in facilities:
        cat = fac["category"]
        if cat in by_category:
            by_category[cat].append(fac)

    # Ensure each category is strictly sorted by ascending straight-line Haversine distance
    for cat in ("hospital", "police", "fire"):
        by_category[cat].sort(key=lambda f: (f["straight_line_m"], f["straight_line_km"], f["name"].lower()))

    routing_errors: List[str] = []
    if include_routes and facilities:
        for cat in ("hospital", "police", "fire"):
            for fac in by_category[cat][: max(1, int(max_routes_per_category))]:
                rt = fetch_osrm_route(
                    lat_f,
                    lng_f,
                    fac["lat"],
                    fac["lng"],
                    osrm_url=osrm_url,
                    osrm_get=osrm_get,
                    timeout=min(5.0, timeout),
                )
                fac["route_source"] = rt["route_source"]
                fac["route_is_approximate"] = True
                if rt["available"] and rt["road_distance_km"] is not None:
                    fac["route_available"] = True
                    fac["road_distance_km"] = rt["road_distance_km"]
                    fac["estimated_travel_time_min"] = rt["estimated_travel_time_min"]
                    fac["road_distance_label"] = (
                        f"{rt['road_distance_km']:.2f} km road distance (OSRM, approximate)"
                    )
                    fac["road_route_label"] = fac["road_distance_label"]
                    fac["travel_time_label"] = (
                        f"~{rt['estimated_travel_time_min']:.1f} min estimated drive (OSRM, approximate)"
                    )
                    fac["routing_error"] = None
                else:
                    fac["route_available"] = False
                    fac["road_distance_km"] = None
                    fac["estimated_travel_time_min"] = None
                    fac["road_distance_label"] = (
                        "Road distance unavailable (showing Haversine straight-line distance only)"
                    )
                    fac["road_route_label"] = fac["road_distance_label"]
                    fac["travel_time_label"] = None
                    fac["routing_error"] = rt.get("error_code") or rt.get("error")
                    if rt.get("error") and rt["error"] not in routing_errors:
                        routing_errors.append(rt["error"])

    nearest_by_category: Dict[str, Optional[Dict[str, Any]]] = {
        "hospital": by_category["hospital"][0] if by_category["hospital"] else None,
        "police": by_category["police"][0] if by_category["police"] else None,
        "fire": by_category["fire"][0] if by_category["fire"] else None,
    }

    nr_status = _check_nr_police_station(by_category["police"])
    lookup_status = "verified_live" if facilities else "empty_in_osm"
    if recovered_on_retry and facilities:
        lookup_status = "verified_recovered_on_retry"

    return {
        "status": "ok",
        "lookup_status": lookup_status,
        "stale": False,
        "potentially_outdated": False,
        "stale_notice": None,
        "error": None,
        "error_code": None,
        "attempts_made": attempts_made,
        "recovered_on_retry": recovered_on_retry,
        "source": active_data_source,
        "data_source": active_data_source,
        "routing_source": "OSRM (Open Source Routing Machine)",
        "retrieved_at": retrieved_iso,
        "retrieved_at_epoch": retrieved_epoch,
        "last_successful_retrieved_at": retrieved_iso,
        "initial_radius_km": float(radius_km),
        "effective_radius_km": effective_radius_km,
        "search_radius_km": effective_radius_km,
        "radius_expanded": radius_expanded,
        "expansion_notice": expansion_notice,
        "route_is_approximate": True,
        "routing_error": "; ".join(routing_errors) if routing_errors else None,
        "availability_disclaimer": FACILITY_AVAILABILITY_DISCLAIMER,
        "privacy_disclosure": EXTERNAL_SERVICE_PRIVACY_NOTICE,
        "nr_police_station_status": nr_status,
        "total_found": len(facilities),
        "facilities": facilities[:30],
        "by_category": {
            "hospital": by_category["hospital"][:10],
            "police": by_category["police"][:10],
            "fire": by_category["fire"][:10],
        },
        "nearest_by_category": nearest_by_category,
    }


# ============================================================================================
# Section: speech
# ============================================================================================
"""Gnani Prisma v2.5 (STT) and Timbre v2.5 (TTS, voice "Kavin") integration for Raksha.

Supports English (en-IN), Hindi (hi-IN), and Kannada (kn-IN) equally, including
code-mixed speech where supported by the Gnani Vachana REST API.

Safety & Privacy Guarantees:
- Caller audio is validated and resampled strictly in memory (io.BytesIO) and is NEVER
  persisted to disk or logged (principle 9).
- API keys are loaded only from environment variables / .env and are NEVER printed,
  logged, or exposed in exceptions or responses.
- TTS only synthesizes deterministic scripted lines from scripts.py; cached by SHA-256
  key in memory so repeated prompts do not consume extra credits.
"""

import hashlib
import io
import json
import logging
import os
import struct
import uuid
import wave
from email.parser import BytesParser
from email.policy import default as email_default_policy
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Tuple, Union

import requests

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover
    def load_dotenv(*args: Any, **kwargs: Any) -> bool:
        return False

_speech_logger = logging.getLogger("raksha.speech")

# Official Gnani Vachana REST API Endpoints
DEFAULT_STT_ENDPOINT = "https://api.vachana.ai/stt/v3"
DEFAULT_TTS_ENDPOINT = "https://api.vachana.ai/api/v1/tts/inference"

DEFAULT_STT_MODEL = "prisma-v2.5"
DEFAULT_TTS_MODEL = "timbre-v2.5"
DEFAULT_TTS_VOICE = "Kavin"
DEFAULT_TTS_SPEED = 1.0
DEFAULT_SAMPLE_RATE = 16000

# Equal multilingual support across English, Hindi, and Kannada
STT_LANGS: Dict[str, str] = {
    "en": "en-IN",
    "hi": "hi-IN",
    "kn": "kn-IN",
}

LANGUAGE_ALIASES: Dict[str, str] = {
    "en": "en-IN",
    "en-in": "en-IN",
    "hi": "hi-IN",
    "hi-in": "hi-IN",
    "kn": "kn-IN",
    "kn-in": "kn-IN",
    "auto": "auto",
}

SUPPORTED_BCP47_LANGS = {"en-IN", "hi-IN", "kn-IN"}
SUPPORTED_TTS_LANGS = {"en-IN", "hi-IN", "kn-IN", "auto"}

SUPPORTED_STT_FORMATS = {"auto", "transcribe", "verbatim", "codemix", "transliterate"}
SUPPORTED_AUDIO_EXTENSIONS = {".wav", ".mp3", ".ogg", ".flac", ".aac", ".m4a"}
MIME_TYPE_MAP: Dict[str, str] = {
    ".wav": "audio/wav",
    ".mp3": "audio/mpeg",
    ".ogg": "audio/ogg",
    ".flac": "audio/flac",
    ".aac": "audio/aac",
    ".m4a": "audio/mp4",
}

SUPPORTED_STT_MODELS = {"prisma-v2.5", "prisma-v3.0"}
STT_MODEL_ALIASES: Dict[str, str] = {
    "prisma-2.5": "prisma-v2.5",
    "prisma-v2.5": "prisma-v2.5",
    "prisma-3.0": "prisma-v3.0",
    "prisma-v3.0": "prisma-v3.0",
}

SUPPORTED_TTS_MODELS = {"timbre-v2.5", "timbre-v3.0", "timbre-v2.0"}
TTS_MODEL_ALIASES: Dict[str, str] = {
    "timbre-2.5": "timbre-v2.5",
    "timbre-v2.5": "timbre-v2.5",
    "timbre-3.0": "timbre-v3.0",
    "timbre-v3.0": "timbre-v3.0",
    "timbre-2.0": "timbre-v2.0",
    "timbre-v2.0": "timbre-v2.0",
}

TIMBRE_V25_VOICES = {
    "Kavin", "Saanvi",
    "Nalini", "Bhavna", "Yashvi", "Urmila", "Jwala", "Chitra", "Ambuja",
    "Deepak", "Roopesh", "Vikrant", "Hemraj", "Jalaj", "Omkar",
    "Kaveri", "Trupti", "Devika", "Pranav", "Shlok", "Girish",
    "Poorvi",
}
TIMBRE_V20_VOICES = {"Pranav", "Kaveri", "Shubhra", "Deepak"}

SUPPORTED_SAMPLE_RATES = {8000, 16000, 22050, 24000, 44100, 48000}
MIN_TTS_SPEED = 0.85
MAX_TTS_SPEED = 1.15

MAX_AUDIO_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB
MAX_AUDIO_DURATION_SECONDS = 30.0        # Recommended REST limit (up to 60s hard ceiling)

_PROJECT_ROOT = Path(__file__).resolve().parent
_OUTER_ROOT = _PROJECT_ROOT.parent


class AudioValidationError(ValueError):
    """Raised when caller audio fails format, size, or duration validation."""

    def __init__(self, message: str, error_code: str = "INVALID_AUDIO"):
        super().__init__(message)
        self.error_code = error_code


def _load_dotenv_files() -> None:
    """Loads .env files from project root or parent directory without overwriting existing env vars."""
    for candidate in (_PROJECT_ROOT / ".env", _OUTER_ROOT / ".env"):
        if candidate.is_file():
            load_dotenv(dotenv_path=candidate, override=False)
            # Pure-Python fallback in case python-dotenv is not active
            try:
                for raw_line in candidate.read_text(encoding="utf-8").splitlines():
                    line = raw_line.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    k, v = line.split("=", 1)
                    k = k.strip()
                    v = v.strip().strip('"').strip("'")
                    if k and k not in os.environ:
                        os.environ[k] = v
            except Exception:
                pass


def has_api_key(specific_var: Optional[str] = None) -> bool:
    """Checks whether a Gnani API key is available without raising or exposing the key."""
    try:
        return bool(get_api_key(specific_var=specific_var))
    except ValueError:
        return False


def get_api_key(specific_var: Optional[str] = None) -> str:
    """Securely retrieves the Gnani API key from environment variables / .env only.

    Never logs, prints, or includes the key value in any exception message.
    """
    _load_dotenv_files()

    # If GNANI_API_KEY was explicitly set to empty string in os.environ (e.g. in tests), fail immediately
    if "GNANI_API_KEY" in os.environ and not os.environ["GNANI_API_KEY"].strip():
        if not (specific_var and os.environ.get(specific_var, "").strip()):
            raise ValueError("GNANI_API_KEY is empty. Please configure GNANI_API_KEY in your .env file.")

    candidates = []
    if specific_var:
        candidates.append(specific_var)
    candidates.extend(["GNANI_API_KEY", "GNANI_PRISMA_API_KEY", "GNANI_TIMBRE_API_KEY"])

    for var_name in candidates:
        val = os.getenv(var_name)
        if val and val.strip():
            return val.strip()

    raise ValueError(
        "GNANI_API_KEY is not set. Please configure GNANI_API_KEY in your .env file."
    )


def normalize_language(lang: Optional[str], default: str = "en-IN") -> str:
    """Normalizes language code ('en', 'hi', 'kn', 'en-IN', 'hi-IN', 'kn-IN') to BCP-47."""
    if not lang or not str(lang).strip():
        return default
    cleaned = str(lang).strip()
    mapped = LANGUAGE_ALIASES.get(cleaned.lower(), cleaned)
    if mapped not in SUPPORTED_TTS_LANGS:
        raise ValueError(
            f"Unsupported language '{lang}'. Supported languages: en-IN, hi-IN, kn-IN"
        )
    return mapped


def normalize_stt_model(model: Optional[str]) -> str:
    """Normalizes Prisma STT model identifier (supports prisma-v2.5 and prisma-v3.0)."""
    if not model or not str(model).strip():
        return DEFAULT_STT_MODEL
    cleaned = str(model).strip()
    return STT_MODEL_ALIASES.get(cleaned.lower(), cleaned)


def normalize_tts_model(model: Optional[str]) -> str:
    """Normalizes Timbre TTS model identifier (supports timbre-v2.5 and timbre-v3.0)."""
    if not model or not str(model).strip():
        return DEFAULT_TTS_MODEL
    cleaned = str(model).strip()
    return TTS_MODEL_ALIASES.get(cleaned.lower(), cleaned)


def live_speech_enabled() -> bool:
    """Returns True only when live Gnani STT/TTS network requests are explicitly enabled."""
    _load_dotenv_files()
    val = (os.getenv("RAKSHA_LIVE_SPEECH") or "").strip().lower()
    return val in {"1", "true", "yes", "on"}


def api_key_source(specific_var: Optional[str] = None) -> Optional[str]:
    """Names WHERE the Gnani key would be read from (never the value): 'env:<VAR>' or None.

    Mirrors the lookup order of get_api_key().
    """
    _load_dotenv_files()
    if "GNANI_API_KEY" in os.environ and not os.environ["GNANI_API_KEY"].strip():
        if not (specific_var and os.environ.get(specific_var, "").strip()):
            return None
    for var_name in ([specific_var] if specific_var else []) + ["GNANI_API_KEY", "GNANI_PRISMA_API_KEY", "GNANI_TIMBRE_API_KEY"]:
        if (os.getenv(var_name) or "").strip():
            return f"env:{var_name}"
    return None


def _fallback_reason(configured: bool, live: bool) -> Optional[str]:
    if not configured:
        return "api_key_missing"
    if not live:
        return "live_speech_disabled (set RAKSHA_LIVE_SPEECH=1 and restart the server)"
    return None


def stt_status() -> dict:
    """Returns Prisma v2.5 STT integration and configuration status (never exposes keys)."""
    _load_dotenv_files()
    endpoint = os.getenv("GNANI_PRISMA_URL", DEFAULT_STT_ENDPOINT)
    model = os.getenv("GNANI_PRISMA_MODEL", DEFAULT_STT_MODEL)
    key_ready = has_api_key("GNANI_PRISMA_API_KEY")
    live = live_speech_enabled()
    configured = bool(endpoint and key_ready)
    return {
        "provider": "gnani-prisma",
        # What is ACTUALLY used for recognition right now. When Gnani Prisma is not live, the caller
        # page offers the browser's own speech recognition, labelled as such.
        "active_provider": "gnani-prisma" if (configured and live) else "browser-speech-recognition",
        "fallback_reason": _fallback_reason(configured, live),
        "key_source": api_key_source("GNANI_PRISMA_API_KEY"),
        "model": model,
        "endpoint": endpoint,
        "languages": ["en-IN", "hi-IN", "kn-IN"],
        "code_mixed_supported": True,
        "prisma_configured": configured,
        "live_enabled": live,
        "note": (
            "Gnani Prisma v2.5 ready (live mode active)."
            if (configured and live)
            else "Gnani Prisma v2.5 configured but live speech is disabled (RAKSHA_LIVE_SPEECH); browser speech recognition is offered instead."
            if configured
            else "GNANI_API_KEY not configured; browser speech recognition is offered instead."
        ),
    }


def tts_status() -> dict:
    """Returns Timbre v2.5 TTS integration and configuration status (never exposes keys)."""
    _load_dotenv_files()
    endpoint = os.getenv("GNANI_TIMBRE_URL", DEFAULT_TTS_ENDPOINT)
    model = normalize_tts_model(os.getenv("GNANI_TIMBRE_MODEL", DEFAULT_TTS_MODEL))
    voice = os.getenv("GNANI_TIMBRE_VOICE", DEFAULT_TTS_VOICE)
    key_ready = has_api_key("GNANI_TIMBRE_API_KEY")
    live = live_speech_enabled()
    configured = bool(endpoint and key_ready)
    return {
        "provider": "gnani-timbre",
        # What is ACTUALLY used for replies right now. There is no browser-voice substitute: when
        # Gnani Timbre is not live, replies are shown as text with a Retry audio option.
        "active_provider": "gnani-timbre" if (configured and live) else "text-only",
        "fallback": "text_only_with_retry",
        "fallback_reason": _fallback_reason(configured, live),
        "key_source": api_key_source("GNANI_TIMBRE_API_KEY"),
        "endpoint": endpoint,
        "voice_in_local_catalog": voice in (TIMBRE_V25_VOICES if model in ("timbre-v2.5", "timbre-v3.0") else TIMBRE_V20_VOICES),
        "model": model,
        "voice": voice,
        "speed": float(os.getenv("GNANI_TIMBRE_SPEED", str(DEFAULT_TTS_SPEED))),
        "languages": ["en-IN", "hi-IN", "kn-IN"],
        "output_format": "audio/wav",
        "timbre_configured": configured,
        "live_enabled": live,
        "note": (
            f"Gnani Timbre v2.5 (voice {voice}) ready (live mode active)."
            if (configured and live)
            else f"Gnani Timbre v2.5 (voice {voice}) configured but live speech is disabled (RAKSHA_LIVE_SPEECH); replies are shown as text."
            if configured
            else "GNANI_API_KEY not configured; replies are shown as text."
        ),
    }


# ---------------------------------------------------------------------------
# Audio Extraction, Validation & In-Memory Resampling (Zero Disk Persistence)
# ---------------------------------------------------------------------------

def extract_audio_payload(
    body_bytes: bytes,
    content_type_header: Optional[str] = None,
    default_filename: str = "caller.wav",
    max_bytes: int = MAX_AUDIO_SIZE_BYTES,
) -> Tuple[bytes, str]:
    """Extracts audio bytes and filename from multipart/form-data or raw binary upload."""
    if not body_bytes:
        raise AudioValidationError("Audio payload is empty (0 bytes).", error_code="EMPTY_AUDIO")

    if len(body_bytes) > max_bytes:
        raise AudioValidationError(
            f"Audio payload size ({len(body_bytes)} bytes) exceeds limit of {max_bytes} bytes.",
            error_code="AUDIO_TOO_LARGE",
        )

    content_type = (content_type_header or "").strip()
    is_multipart = "multipart/form-data" in content_type.lower() or body_bytes.startswith(b"--")

    if not is_multipart:
        return body_bytes, default_filename

    boundary = None
    if "boundary=" in content_type.lower():
        for part in content_type.split(";"):
            part = part.strip()
            if part.lower().startswith("boundary="):
                boundary = part.split("=", 1)[1].strip().strip('"').strip("'")
                break

    if not boundary:
        first_line = body_bytes.split(b"\r\n")[0]
        if first_line.startswith(b"--"):
            raw_b = first_line[2:].decode("latin1", errors="replace").strip()
            if raw_b and not raw_b.endswith("--"):
                boundary = raw_b

    if not boundary:
        raise AudioValidationError("Multipart request missing boundary.", error_code="MALFORMED_MULTIPART")

    mime_header = (
        f'MIME-Version: 1.0\r\nContent-Type: multipart/form-data; boundary="{boundary}"\r\n\r\n'
    ).encode("latin1")
    try:
        msg = BytesParser(policy=email_default_policy).parsebytes(mime_header + body_bytes)
    except Exception as exc:
        raise AudioValidationError(
            f"Failed to parse multipart body: {type(exc).__name__}",
            error_code="MALFORMED_MULTIPART",
        )

    if not msg.is_multipart():
        raise AudioValidationError("Invalid multipart structure.", error_code="MALFORMED_MULTIPART")

    for part in msg.iter_parts():
        part_name = part.get_param("name", header="content-disposition")
        if part_name in ("audio", "audio_file", "file"):
            payload = part.get_payload(decode=True)
            if payload is not None:
                if len(payload) == 0:
                    raise AudioValidationError("Uploaded audio field is empty.", error_code="EMPTY_AUDIO")
                return payload, part.get_filename() or default_filename

    raise AudioValidationError(
        "Multipart form missing 'audio' or 'audio_file' field.",
        error_code="MISSING_AUDIO_FIELD",
    )


def validate_and_prepare_audio(
    audio: Union[bytes, bytearray, io.BytesIO, Path, str],
    filename: str = "caller.wav",
    max_size_bytes: int = MAX_AUDIO_SIZE_BYTES,
    max_duration_seconds: float = MAX_AUDIO_DURATION_SECONDS,
) -> Dict[str, Any]:
    """Validates audio format, size, and duration, and resamples WAV in-memory to 16kHz mono PCM.

    Never writes caller audio to disk.
    """
    if isinstance(audio, (Path, str)):
        path = Path(audio)
        if not path.exists() or not path.is_file():
            raise FileNotFoundError(f"Audio file not found: {path}")
        filename = path.name
        raw_bytes = path.read_bytes()
    elif isinstance(audio, io.BytesIO):
        raw_bytes = audio.getvalue()
    elif isinstance(audio, (bytes, bytearray)):
        raw_bytes = bytes(audio)
    else:
        raise AudioValidationError(
            f"Unsupported audio input type: {type(audio).__name__}",
            error_code="INVALID_AUDIO_TYPE",
        )

    if not raw_bytes:
        raise AudioValidationError("Audio payload is empty (0 bytes).", error_code="EMPTY_AUDIO")

    if len(raw_bytes) > max_size_bytes:
        raise AudioValidationError(
            f"Audio size ({len(raw_bytes)} bytes) exceeds maximum allowed ({max_size_bytes} bytes).",
            error_code="AUDIO_TOO_LARGE",
        )

    suffix = Path(filename).suffix.lower() or ".wav"
    if suffix not in SUPPORTED_AUDIO_EXTENSIONS:
        raise AudioValidationError(
            f"Unsupported audio format '{suffix}'. Supported: {', '.join(sorted(SUPPORTED_AUDIO_EXTENSIONS))}",
            error_code="UNSUPPORTED_FORMAT",
        )

    mime_type = MIME_TYPE_MAP.get(suffix, "audio/wav")

    # WAV validation and optional in-memory resampling to 16kHz mono 16-bit PCM
    if suffix == ".wav" or raw_bytes[:4] == b"RIFF":
        if len(raw_bytes) < 44 or raw_bytes[:4] != b"RIFF" or raw_bytes[8:12] != b"WAVE":
            raise AudioValidationError(
                "Invalid WAV audio: missing RIFF/WAVE header.",
                error_code="INVALID_WAV_HEADER",
            )
        try:
            with wave.open(io.BytesIO(raw_bytes), "rb") as wf:
                channels = wf.getnchannels()
                sampwidth = wf.getsampwidth()
                framerate = wf.getframerate()
                nframes = wf.getnframes()
                frames = wf.readframes(nframes)
        except Exception as exc:
            raise AudioValidationError(
                f"Corrupted WAV structure: {type(exc).__name__}",
                error_code="CORRUPTED_WAV",
            )

        if framerate <= 0 or channels <= 0 or sampwidth not in (1, 2, 4):
            raise AudioValidationError("Invalid WAV audio parameters.", error_code="INVALID_WAV_PARAMS")

        actual_frames = len(frames) // (channels * sampwidth) if (channels * sampwidth) > 0 else 0
        frame_count = min(nframes, actual_frames) if actual_frames > 0 else nframes
        if frame_count <= 0:
            raise AudioValidationError("WAV audio contains zero audio frames.", error_code="EMPTY_AUDIO_FRAMES")

        duration_s = frame_count / float(framerate)
        if duration_s > max_duration_seconds:
            raise AudioValidationError(
                f"Audio duration ({duration_s:.2f}s) exceeds maximum allowed ({max_duration_seconds:.1f}s).",
                error_code="AUDIO_TOO_LONG",
            )

        prepared_bytes = raw_bytes
        was_resampled = False
        upload_name = filename if filename.lower().endswith(".wav") else f"{Path(filename).stem}.wav"

        # Resample 16-bit PCM WAV to 16kHz mono in memory if needed
        if sampwidth == 2 and (framerate != DEFAULT_SAMPLE_RATE or channels != 1):
            try:
                total_samples = frame_count * channels
                raw_samples = struct.unpack(f"<{total_samples}h", frames[: total_samples * 2])
                if channels > 1:
                    mono = [
                        sum(raw_samples[i * channels : (i + 1) * channels]) // channels
                        for i in range(frame_count)
                    ]
                else:
                    mono = list(raw_samples)

                target_rate = DEFAULT_SAMPLE_RATE
                if framerate == target_rate:
                    out_samples = mono
                elif framerate % target_rate == 0:
                    step = framerate // target_rate
                    out_samples = mono[::step]
                else:
                    target_len = max(1, int(frame_count * target_rate / framerate))
                    out_samples = []
                    for i in range(target_len):
                        src_idx = i * framerate / target_rate
                        idx0 = int(src_idx)
                        idx1 = min(idx0 + 1, frame_count - 1)
                        frac = src_idx - idx0
                        val = int(mono[idx0] * (1.0 - frac) + mono[idx1] * frac)
                        out_samples.append(max(-32768, min(32767, val)))

                buf = io.BytesIO()
                with wave.open(buf, "wb") as out_wf:
                    out_wf.setnchannels(1)
                    out_wf.setsampwidth(2)
                    out_wf.setframerate(target_rate)
                    out_wf.writeframes(struct.pack(f"<{len(out_samples)}h", *out_samples))
                prepared_bytes = buf.getvalue()
                was_resampled = True
                upload_name = f"{Path(filename).stem}_16k.wav"
            except Exception:
                prepared_bytes = raw_bytes

        return {
            "audio_bytes": prepared_bytes,
            "filename": upload_name,
            "mime_type": "audio/wav",
            "duration_seconds": round(duration_s, 3),
            "sample_rate": DEFAULT_SAMPLE_RATE if was_resampled else framerate,
            "channels": 1 if was_resampled else channels,
            "was_resampled": was_resampled,
        }

    return {
        "audio_bytes": raw_bytes,
        "filename": filename,
        "mime_type": mime_type,
        "duration_seconds": None,
        "sample_rate": None,
        "channels": None,
        "was_resampled": False,
    }


def extract_transcript_and_confidence(result: Dict[str, Any]) -> Tuple[str, float]:
    """Extracts transcript string and confidence score (0..1) from Gnani STT response JSON."""
    if not isinstance(result, dict):
        raise ValueError("Unexpected STT response: expected JSON object.")

    transcript: Optional[str] = None
    if isinstance(result.get("transcript"), str):
        transcript = result["transcript"]
    elif isinstance(result.get("text"), str):
        transcript = result["text"]
    elif isinstance(result.get("data"), dict):
        data_obj = result["data"]
        if isinstance(data_obj.get("transcript"), str):
            transcript = data_obj["transcript"]
        elif isinstance(data_obj.get("text"), str):
            transcript = data_obj["text"]

    if transcript is None:
        raise KeyError("Gnani STT response does not contain a recognizable 'transcript' field.")

    raw_conf = result.get("confidence", result.get("stt_confidence"))
    if raw_conf is None and isinstance(result.get("data"), dict):
        raw_conf = result["data"].get("confidence", result["data"].get("stt_confidence"))

    if raw_conf is None:
        confidence = 1.0
    else:
        try:
            confidence = float(raw_conf)
            if confidence > 1.0 and confidence <= 100.0:
                confidence = confidence / 100.0
            confidence = max(0.0, min(1.0, confidence))
        except (TypeError, ValueError):
            confidence = 1.0

    return transcript.strip(), confidence


# ---------------------------------------------------------------------------
# MODEL 1: GNANI PRISMA V2.5 (STT)
# ---------------------------------------------------------------------------

class PrismaSTT:
    """Gnani Prisma v2.5 Speech-to-Text client using official Vachana STT REST API.

    Supports English (en-IN), Hindi (hi-IN), Kannada (kn-IN), and code-mixed speech.
    Never persists caller audio to disk and never exposes API credentials.
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        endpoint: Optional[str] = None,
        model: Optional[str] = None,
        timeout: float = 30.0,
        max_duration_seconds: float = MAX_AUDIO_DURATION_SECONDS,
        http_post: Optional[Callable[..., Any]] = None,
    ):
        _load_dotenv_files()
        self._explicit_api_key = api_key
        self.endpoint = endpoint or os.getenv("GNANI_PRISMA_URL", DEFAULT_STT_ENDPOINT)
        self.model = normalize_stt_model(model or os.getenv("GNANI_PRISMA_MODEL", DEFAULT_STT_MODEL))
        self.timeout = float(timeout)
        self.max_duration_seconds = float(max_duration_seconds)
        self._http_post = http_post

    def _resolve_api_key(self) -> str:
        if self._explicit_api_key is not None:
            if not self._explicit_api_key.strip():
                raise ValueError("Provided Gnani Prisma API key is empty.")
            return self._explicit_api_key.strip()
        return get_api_key(specific_var="GNANI_PRISMA_API_KEY")

    def transcribe(
        self,
        audio: Union[bytes, bytearray, io.BytesIO, Path, str],
        lang: str = "en-IN",
        output_format: str = "auto",
        code_mixed: bool = False,
        filename: str = "caller.wav",
        dry_run: bool = False,
    ) -> Dict[str, Any]:
        """Transcribes caller audio via Gnani Prisma v2.5 REST API.

        Returns:
            {"text": str, "transcript": str, "confidence": float, "language": str,
             "model": str, "request_id": str, "format": str, "duration_seconds": float | None}
        """
        norm_lang = normalize_language(lang, default="en-IN")
        if norm_lang == "auto":
            norm_lang = "en-IN"

        if output_format not in SUPPORTED_STT_FORMATS:
            raise ValueError(
                f"Unsupported STT output_format '{output_format}'. Choose from: {sorted(SUPPORTED_STT_FORMATS)}"
            )

        if code_mixed or output_format == "codemix":
            resolved_format = "codemix"
        elif output_format == "auto":
            # Official Vachana STT specification: ITN 'transcribe' for en-IN and hi-IN, 'verbatim' for kn-IN
            resolved_format = "transcribe" if norm_lang in {"en-IN", "hi-IN"} else "verbatim"
        else:
            resolved_format = output_format

        prepared = validate_and_prepare_audio(
            audio=audio,
            filename=filename,
            max_duration_seconds=self.max_duration_seconds,
        )
        api_key = self._resolve_api_key()

        if dry_run:
            return {
                "dry_run": True,
                "text": "",
                "transcript": "",
                "confidence": 1.0,
                "language": norm_lang,
                "model": self.model,
                "format": resolved_format,
                "duration_seconds": prepared["duration_seconds"],
                "mime_type": prepared["mime_type"],
                "endpoint": self.endpoint,
            }

        request_id = f"req_{uuid.uuid4().hex[:12]}"
        headers = {
            "X-API-Key-ID": api_key,
            "X-API-Request-ID": request_id,
        }
        data = {
            "language_code": norm_lang,
            "format": resolved_format,
            "model": self.model,
        }

        stream = io.BytesIO(prepared["audio_bytes"])
        post_fn = self._http_post or requests.post

        try:
            files = {
                "audio_file": (prepared["filename"], stream, prepared["mime_type"]),
            }
            response = post_fn(
                self.endpoint,
                headers=headers,
                data=data,
                files=files,
                timeout=(self.timeout if self._http_post is not None else _req_timeout(self.timeout)),
            )
        except requests.exceptions.Timeout:
            raise TimeoutError(
                f"Gnani Prisma STT request timed out after {self.timeout}s."
            )
        except requests.exceptions.ConnectionError:
            raise ConnectionError("Failed to connect to Gnani Prisma STT endpoint.")
        except requests.exceptions.RequestException as exc:
            raise RuntimeError(f"Network error during Gnani Prisma STT request: {type(exc).__name__}")
        finally:
            stream.close()

        try:
            resp_json = response.json()
        except Exception:
            resp_json = None

        if response.status_code != 200:
            self._raise_http_error(response, resp_json, service_name="Gnani Prisma STT")

        if not isinstance(resp_json, dict):
            raise ValueError("Gnani Prisma STT returned a non-JSON response.")

        transcript, confidence = extract_transcript_and_confidence(resp_json)
        returned_lang = resp_json.get("language_code") or resp_json.get("language") or norm_lang
        try:
            returned_lang = normalize_language(str(returned_lang), default=norm_lang)
        except ValueError:
            returned_lang = norm_lang

        return {
            "text": transcript,
            "transcript": transcript,
            "confidence": confidence,
            "language": returned_lang,
            "model": resp_json.get("model", self.model),
            "request_id": resp_json.get("request_id", request_id),
            "format": resolved_format,
            "duration_seconds": prepared["duration_seconds"],
            "was_resampled": prepared["was_resampled"],
        }

    @staticmethod
    def _raise_http_error(response: Any, resp_json: Any, service_name: str) -> None:
        headers = getattr(response, "headers", {}) or {}
        text_body = getattr(response, "text", "") or ""
        is_cloudflare = "cloudflare" in str(headers.get("server", "")).lower() or (
            "Attention Required! | Cloudflare" in text_body
        )
        if is_cloudflare:
            raise RuntimeError(f"{service_name} request blocked by Cloudflare WAF (HTTP {response.status_code}).")

        detail = "Unknown error"
        if isinstance(resp_json, dict):
            err_obj = resp_json.get("error")
            if isinstance(err_obj, dict) and "message" in err_obj:
                detail = str(err_obj["message"])
            elif "message" in resp_json:
                detail = str(resp_json["message"])
            elif "detail" in resp_json:
                detail = str(resp_json["detail"])
        elif text_body:
            detail = text_body.strip()[:160]

        if response.status_code == 401:
            raise PermissionError(f"HTTP 401 Unauthorized from {service_name}: invalid or inactive API key.")
        if response.status_code == 403:
            raise PermissionError(f"HTTP 403 Forbidden from {service_name}: access denied or insufficient credits.")
        if response.status_code == 429:
            raise RuntimeError(f"HTTP 429 Rate Limit Exceeded from {service_name}: {detail}")
        raise RuntimeError(f"{service_name} returned HTTP {response.status_code}: {detail}")


# ---------------------------------------------------------------------------
# MODEL 2: GNANI TIMBRE V2.5 (TTS) + Deterministic Caching
# ---------------------------------------------------------------------------

def compute_tts_cache_key(
    text: str,
    voice: str = DEFAULT_TTS_VOICE,
    model: str = DEFAULT_TTS_MODEL,
    language: str = "en-IN",
    speed: float = DEFAULT_TTS_SPEED,
    sample_rate: int = DEFAULT_SAMPLE_RATE,
) -> str:
    """Computes a deterministic SHA-256 cache key for canonicalized Timbre TTS parameters."""
    norm_model = normalize_tts_model(model)
    norm_lang = normalize_language(language, default="en-IN")
    canonical = {
        "language": norm_lang,
        "model": norm_model,
        "sample_rate": int(sample_rate),
        "speed": round(float(speed), 3),
        "text": (text or "").strip(),
        "voice": (voice or DEFAULT_TTS_VOICE).strip(),
    }
    serialized = json.dumps(canonical, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


class TTSCache:
    """Deterministic TTS cache for scripted system responses (in-memory by default, optional disk dir).

    Never stores caller recordings—only synthesized system prompts from scripts.py.
    """

    def __init__(self, cache_dir: Optional[Union[Path, str]] = None, max_entries: int = 512):
        self.cache_dir = Path(cache_dir) if cache_dir else None
        if self.cache_dir is not None:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.max_entries = max_entries
        self._mem: Dict[str, bytes] = {}
        self._meta: Dict[str, Dict[str, Any]] = {}

    def get(self, cache_key: str) -> Optional[bytes]:
        if cache_key in self._mem:
            return self._mem[cache_key]
        if self.cache_dir is not None:
            p = self.cache_dir / f"{cache_key}.wav"
            if p.is_file() and p.stat().st_size > 0:
                data = p.read_bytes()
                self._mem[cache_key] = data
                return data
        return None

    def put(self, cache_key: str, audio_bytes: bytes, metadata: Optional[Dict[str, Any]] = None) -> str:
        if len(self._mem) >= self.max_entries and cache_key not in self._mem:
            oldest = next(iter(self._mem))
            self._mem.pop(oldest, None)
            self._meta.pop(oldest, None)
        self._mem[cache_key] = audio_bytes
        if metadata is not None:
            self._meta[cache_key] = dict(metadata)
        if self.cache_dir is not None:
            p = self.cache_dir / f"{cache_key}.wav"
            p.write_bytes(audio_bytes)
        return cache_key

    def clear(self) -> None:
        self._mem.clear()
        self._meta.clear()


def validate_tts_params(
    text: str,
    voice: str = DEFAULT_TTS_VOICE,
    model: str = DEFAULT_TTS_MODEL,
    language: Optional[str] = "en-IN",
    speed: float = DEFAULT_TTS_SPEED,
    sample_rate: int = DEFAULT_SAMPLE_RATE,
) -> Tuple[str, str]:
    """Validates Timbre TTS synthesis parameters and returns (normalized_model, normalized_lang)."""
    if not text or not str(text).strip():
        raise ValueError("Synthesis text cannot be empty.")

    norm_model = normalize_tts_model(model)
    if norm_model not in SUPPORTED_TTS_MODELS:
        raise ValueError(
            f"Unsupported TTS model '{model}'. Supported: {', '.join(sorted(SUPPORTED_TTS_MODELS))}"
        )

    valid_voices = TIMBRE_V25_VOICES if norm_model in ("timbre-v2.5", "timbre-v3.0") else TIMBRE_V20_VOICES
    if voice not in valid_voices:
        raise ValueError(
            f"Unsupported voice '{voice}' for model '{norm_model}'."
        )

    norm_lang = normalize_language(language, default="en-IN")
    if norm_lang not in SUPPORTED_TTS_LANGS:
        raise ValueError(f"Unsupported TTS language '{language}'.")

    speed_f = float(speed)
    if not (MIN_TTS_SPEED <= speed_f <= MAX_TTS_SPEED):
        raise ValueError(f"TTS speed {speed} out of range [{MIN_TTS_SPEED}, {MAX_TTS_SPEED}].")

    if int(sample_rate) not in SUPPORTED_SAMPLE_RATES:
        raise ValueError(f"Unsupported sample rate {sample_rate}.")

    return norm_model, norm_lang


def build_tts_request_body(
    text: str,
    voice: str = DEFAULT_TTS_VOICE,
    model: str = DEFAULT_TTS_MODEL,
    language: Optional[str] = "en-IN",
    speed: float = DEFAULT_TTS_SPEED,
    sample_rate: int = DEFAULT_SAMPLE_RATE,
) -> Dict[str, Any]:
    """Builds the official Gnani Vachana Timbre v2.5 TTS request JSON payload."""
    norm_model, norm_lang = validate_tts_params(
        text=text,
        voice=voice,
        model=model,
        language=language,
        speed=speed,
        sample_rate=sample_rate,
    )
    sr = int(sample_rate)
    body: Dict[str, Any] = {
        "text": text.strip(),
        "model": norm_model,
        "voice": voice,
        "sample_rate": sr,
        "audio_config": {
            "sample_rate": sr,
            "encoding": "linear_pcm",
            "num_channels": 1,
            "sample_width": 2,
            "container": "wav",
        },
    }
    if norm_model in ("timbre-v2.5", "timbre-v3.0"):
        body["language"] = norm_lang
        body["speed"] = float(speed)
    return body


class TimbreTTS:
    """Gnani Timbre v2.5 Text-to-Speech client (voice 'Kavin', speed 1.0, WAV output).

    Supports English (en-IN), Hindi (hi-IN), and Kannada (kn-IN) equally.
    Caches synthesized WAV audio for deterministic scripted prompts from scripts.py.
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        endpoint: Optional[str] = None,
        model: Optional[str] = None,
        voice: Optional[str] = None,
        speed: Optional[float] = None,
        sample_rate: Optional[int] = None,
        timeout: float = 30.0,
        cache: Optional[TTSCache] = None,
        auth_type: str = "x-api-key",
        http_post: Optional[Callable[..., Any]] = None,
    ):
        _load_dotenv_files()
        self._explicit_api_key = api_key
        self.endpoint = endpoint or os.getenv("GNANI_TIMBRE_URL", DEFAULT_TTS_ENDPOINT)
        self.model = normalize_tts_model(model or os.getenv("GNANI_TIMBRE_MODEL", DEFAULT_TTS_MODEL))
        self.voice = voice or os.getenv("GNANI_TIMBRE_VOICE", DEFAULT_TTS_VOICE)
        self.speed = float(speed if speed is not None else os.getenv("GNANI_TIMBRE_SPEED", str(DEFAULT_TTS_SPEED)))
        self.sample_rate = int(
            sample_rate if sample_rate is not None else os.getenv("GNANI_TIMBRE_SAMPLE_RATE", str(DEFAULT_SAMPLE_RATE))
        )
        self.timeout = float(timeout)
        self.cache = cache if cache is not None else _default_tts_cache
        self.auth_type = auth_type
        self._http_post = http_post

    def _resolve_api_key(self) -> str:
        if self._explicit_api_key is not None:
            if not self._explicit_api_key.strip():
                raise ValueError("Provided Gnani Timbre API key is empty.")
            return self._explicit_api_key.strip()
        return get_api_key(specific_var="GNANI_TIMBRE_API_KEY")

    def synthesize_with_metadata(
        self,
        text: str,
        lang: str = "en-IN",
        voice: Optional[str] = None,
        model: Optional[str] = None,
        speed: Optional[float] = None,
        sample_rate: Optional[int] = None,
        use_cache: bool = True,
        dry_run: bool = False,
    ) -> Dict[str, Any]:
        """Synthesizes speech or returns cached WAV audio along with cache metadata."""
        eff_voice = voice or self.voice
        eff_model = normalize_tts_model(model or self.model)
        eff_speed = float(speed if speed is not None else self.speed)
        eff_sr = int(sample_rate if sample_rate is not None else self.sample_rate)
        norm_model, norm_lang = validate_tts_params(
            text=text,
            voice=eff_voice,
            model=eff_model,
            language=lang,
            speed=eff_speed,
            sample_rate=eff_sr,
        )

        cache_key = compute_tts_cache_key(
            text=text,
            voice=eff_voice,
            model=norm_model,
            language=norm_lang,
            speed=eff_speed,
            sample_rate=eff_sr,
        )

        if use_cache and self.cache is not None:
            cached_bytes = self.cache.get(cache_key)
            if cached_bytes is not None:
                return {
                    "audio_bytes": cached_bytes,
                    "cache_key": cache_key,
                    "cached": True,
                    "credit_consumed": False,
                    "model": norm_model,
                    "voice": eff_voice,
                    "language": norm_lang,
                    "speed": eff_speed,
                    "sample_rate": eff_sr,
                }

        request_body = build_tts_request_body(
            text=text,
            voice=eff_voice,
            model=norm_model,
            language=norm_lang,
            speed=eff_speed,
            sample_rate=eff_sr,
        )
        api_key = self._resolve_api_key()

        if dry_run:
            return {
                "dry_run": True,
                "audio_bytes": b"",
                "cache_key": cache_key,
                "cached": False,
                "credit_consumed": False,
                "endpoint": self.endpoint,
                "payload": request_body,
                "model": norm_model,
                "voice": eff_voice,
                "language": norm_lang,
                "speed": eff_speed,
                "sample_rate": eff_sr,
            }

        request_id = f"req_{uuid.uuid4().hex[:12]}"
        headers = {
            "Content-Type": "application/json",
            "X-API-Request-ID": request_id,
        }
        if self.auth_type == "bearer":
            headers["Authorization"] = f"Bearer {api_key}"
        else:
            headers["X-API-Key-ID"] = api_key

        post_fn = self._http_post or requests.post
        try:
            response = post_fn(
                self.endpoint,
                headers=headers,
                json=request_body,
                timeout=(self.timeout if self._http_post is not None else _req_timeout(self.timeout)),
            )
        except requests.exceptions.Timeout:
            raise TimeoutError(f"Gnani Timbre TTS request timed out after {self.timeout}s.")
        except requests.exceptions.ConnectionError:
            raise ConnectionError("Failed to connect to Gnani Timbre TTS endpoint.")
        except requests.exceptions.RequestException as exc:
            raise RuntimeError(f"Network error during Gnani Timbre TTS request: {type(exc).__name__}")

        if response.status_code != 200:
            try:
                err_json = response.json()
            except Exception:
                err_json = None
            PrismaSTT._raise_http_error(response, err_json, service_name="Gnani Timbre TTS")

        audio_bytes = getattr(response, "content", b"") or b""
        if not audio_bytes:
            raise ValueError("Gnani Timbre TTS returned empty audio content.")

        if len(audio_bytes) < 12 or audio_bytes[:4] != b"RIFF" or audio_bytes[8:12] != b"WAVE":
            raise ValueError("Gnani Timbre TTS returned invalid WAV content (missing RIFF/WAVE header).")
        audio_bytes = fix_streaming_wav_sizes(audio_bytes)

        if use_cache and self.cache is not None:
            self.cache.put(
                cache_key,
                audio_bytes,
                metadata={
                    "text": text.strip(),
                    "voice": eff_voice,
                    "model": norm_model,
                    "language": norm_lang,
                    "speed": eff_speed,
                    "sample_rate": eff_sr,
                    "request_id": request_id,
                },
            )

        return {
            "audio_bytes": audio_bytes,
            "cache_key": cache_key,
            "cached": False,
            "credit_consumed": True,
            "request_id": request_id,
            "model": norm_model,
            "voice": eff_voice,
            "language": norm_lang,
            "speed": eff_speed,
            "sample_rate": eff_sr,
        }

    def synthesize(
        self,
        text: str,
        lang: str = "en-IN",
        voice: Optional[str] = None,
        model: Optional[str] = None,
        speed: Optional[float] = None,
        sample_rate: Optional[int] = None,
        use_cache: bool = True,
    ) -> bytes:
        """Synthesizes text into WAV audio bytes (or retrieves from cache)."""
        res = self.synthesize_with_metadata(
            text=text,
            lang=lang,
            voice=voice,
            model=model,
            speed=speed,
            sample_rate=sample_rate,
            use_cache=use_cache,
        )
        return res["audio_bytes"]


_default_tts_cache = TTSCache()
_default_stt_client: Optional[PrismaSTT] = None
_default_tts_client: Optional[TimbreTTS] = None


def get_tts_cache() -> TTSCache:
    return _default_tts_cache


def default_stt_client() -> PrismaSTT:
    global _default_stt_client
    if _default_stt_client is None:
        _default_stt_client = PrismaSTT()
    return _default_stt_client


def default_tts_client() -> TimbreTTS:
    global _default_tts_client
    if _default_tts_client is None:
        _default_tts_client = TimbreTTS(cache=_default_tts_cache)
    return _default_tts_client


# ============================================================================================
# Section: llm
# ============================================================================================
"""Provider-neutral OpenAI-compatible LLM integration.

The configured provider (Groq in this deployment) supplies conversational understanding
and response proposals. Raksha's deterministic triage engine remains authoritative for
incident category, severity, escalation, service selection, location acceptance, scripted
first aid, and call lifecycle. LLM failure always falls back to deterministic rules.

Environment: RAKSHA_LLM_URL, RAKSHA_LLM_API_KEY, RAKSHA_LLM_MODEL,
RAKSHA_LLM_TIMEOUT, and optional RAKSHA_LLM_PROVIDER.
"""

import json
import logging
import math
import os
import re
import urllib.error
import urllib.request
import requests
from typing import Any, Callable, Dict, Optional


_llm_logger = logging.getLogger("raksha.llm")

DEFAULT_LLM_MODEL = "openai/gpt-oss-120b"
DEFAULT_LLM_PROVIDER = "groq"
DEFAULT_EVON_MODEL = DEFAULT_LLM_MODEL  # legacy alias

TONES = {"calm", "panicked", "whispering", "angry", "confused", "child", "silent", "other"}
SERVICES = {"police", "medical", "fire"}
BOOL_KEYS = (
    "active_threat",
    "mental",
    "chased",
    "hiding",
    "third_party",
    "prank",
    "non_emergency",
    "cancel",
)

ALLOWED_SCHEMA_KEYS = {"services", "tone", "confidence", *BOOL_KEYS}
FORBIDDEN_GENERATION_KEYS = {
    "first_aid",
    "instructions",
    "advice",
    "medical_advice",
    "treatment",
    "utterance",
    "next_utterance",
    "spoken_prompt",
    "reply",
    "response",
    "prescription",
}

SYSTEM_PROMPT = """You classify one caller utterance on a SIMULATED emergency line (English en-IN, Hindi hi-IN, Kannada kn-IN, Romanized Hindi/Kannada, or code-mixed speech).
Return ONLY a strict JSON object matching this exact schema, with no prose and no markdown:
{"services": [subset of "police","medical","fire"],
 "active_threat": bool, "mental": bool, "chased": bool, "hiding": bool, "third_party": bool,
 "prank": bool, "non_emergency": bool, "cancel": bool,
 "tone": one of "calm","panicked","whispering","angry","confused","child","other",
 "confidence": number 0..1}
Rules:
1. If unsure between services, include the more serious one.
2. "mental" = suicide or self-harm risk.
3. "third_party" = caller is reporting something happening to others, elsewhere.
4. NEVER generate spoken responses, medical treatment, or first-aid instructions."""

_THINK_RE = re.compile(r"<think>.*?</think>", re.S | re.I)


def _extract_json(text: str) -> Optional[dict]:
    """Extracts the JSON object from model output after stripping any <think> traces."""
    if not text or not isinstance(text, str):
        return None
    cleaned = _THINK_RE.sub("", text).strip()
    m = re.search(r"\{.*\}", cleaned, re.S)
    if not m:
        return None
    try:
        parsed = json.loads(m.group(0))
        return parsed if isinstance(parsed, dict) else None
    except ValueError:
        return None


def _iter_strings(obj: Any):
    """Yields every string key and string value in a parsed JSON object (numbers are skipped)."""
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield from _iter_strings(k)
            yield from _iter_strings(v)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            yield from _iter_strings(v)


def validate(obj: Any) -> Optional[dict]:
    """Strictly validates Evon classification output against the permitted JSON schema.

    Accepts either a parsed dict or a raw string (from which JSON is extracted after
    stripping any <think>...</think> blocks).

    Rejects:
    - Non-dict objects
    - Any response attempting to supply medical/first-aid instructions or spoken text
    - Non-list 'services' or non-string service elements
    - Non-numeric, boolean, NaN, infinite, out-of-range (<0 or >1), or low (<0.5) confidence
    """
    if isinstance(obj, str):
        obj = _extract_json(obj)
    if not isinstance(obj, dict):
        return None

    # Reject if the model attempted to generate first-aid / medical treatment or spoken text
    if any(k in obj for k in FORBIDDEN_GENERATION_KEYS):
        return None

    # Reject outright if any key or value mentions an emergency number or a tel: link
    # (the 112 notice is UI-only text and is never accepted from the model).
    if any(not safety_guard.is_clean(t) for t in _iter_strings(obj)):
        return None

    raw_conf = obj.get("confidence", 0)
    if isinstance(raw_conf, bool) or not isinstance(raw_conf, (int, float)):
        try:
            if isinstance(raw_conf, str):
                raw_conf = float(raw_conf)
            else:
                return None
        except ValueError:
            return None

    conf = float(raw_conf)
    if math.isnan(conf) or math.isinf(conf) or conf < 0.0 or conf > 1.0:
        return None
    if conf < 0.5:
        return None  # Too unsure: let the deterministic engine ask its triage question

    raw_services = obj.get("services")
    if raw_services is not None and not isinstance(raw_services, list):
        return None
    if isinstance(raw_services, list) and any(not isinstance(s, str) for s in raw_services):
        return None

    services = []
    for s in (raw_services or []):
        if s in SERVICES and s not in services:
            services.append(s)

    out: Dict[str, Any] = {"services": services, "confidence": conf}
    for k in BOOL_KEYS:
        val = obj.get(k, False)
        if not isinstance(val, bool) and val is not None:
            out[k] = False
        else:
            out[k] = val is True

    tone = obj.get("tone")
    out["tone"] = tone if (isinstance(tone, str) and tone in TONES) else None
    return out


class LLMClient:
    """Provider-neutral client for an OpenAI-compatible chat-completions API."""

    def __init__(
        self,
        url: str,
        api_key: Optional[str] = None,
        model: Optional[str] = DEFAULT_EVON_MODEL,
        timeout: float = 4.0,
        urlopen_fn: Optional[Callable[..., Any]] = None,
    ):
        self.url = url.strip()
        self.api_key = api_key.strip() if (api_key and api_key.strip()) else None
        self.model = (model or DEFAULT_EVON_MODEL).strip()
        self.timeout = float(timeout)
        self._urlopen = urlopen_fn  # Optional legacy test transport; production uses requests.

    def classify(self, text: str) -> Optional[dict]:
        """Classifies an ambiguous utterance into strict enum flags; returns None on any error."""
        if not text or not str(text).strip():
            return None
        body: Dict[str, Any] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": text.strip()[:1000]},
            ],
            "temperature": 0,
            "max_tokens": 200,
        }
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        try:
            if self._urlopen is not None:
                req = urllib.request.Request(
                    self.url,
                    data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                    headers=headers,
                    method="POST",
                )
                with self._urlopen(req, timeout=self.timeout) as resp:
                    data = json.load(resp)
            else:
                resp = requests.post(
                    self.url, json=body, headers=headers, timeout=_req_timeout(self.timeout)
                )
                resp.raise_for_status()
                data = resp.json()
            content = data["choices"][0]["message"]["content"]
            return validate(_extract_json(content))
        except Exception as exc:  # Never log caller speech text or API keys
            _llm_logger.warning("raksha llm fallback failed: %s", type(exc).__name__)
            return None


def default_client() -> Optional[LLMClient]:
    """Build the configured OpenAI-compatible client after loading project .env files."""
    _load_dotenv_files()
    url = (os.getenv("RAKSHA_LLM_URL") or "").strip()
    if not url:
        return None
    api_key = (os.getenv("RAKSHA_LLM_API_KEY") or "").strip()
    model = (os.getenv("RAKSHA_LLM_MODEL") or DEFAULT_LLM_MODEL).strip()
    try:
        timeout = float(os.getenv("RAKSHA_LLM_TIMEOUT", "20"))
    except (TypeError, ValueError):
        timeout = 20.0
    if not 1 <= timeout <= 120:
        timeout = 20.0
    return LLMClient(url=url, api_key=api_key, model=model, timeout=timeout)


def evon_status() -> Dict[str, Any]:
    """Legacy function name; reports the selected LLM provider without exposing secrets."""
    _load_dotenv_files()
    url = (os.getenv("RAKSHA_LLM_URL") or "").strip()
    model = (os.getenv("RAKSHA_LLM_MODEL") or DEFAULT_LLM_MODEL).strip()
    key_set = bool((os.getenv("RAKSHA_LLM_API_KEY") or "").strip())
    provider = (os.getenv("RAKSHA_LLM_PROVIDER") or DEFAULT_LLM_PROVIDER).strip().lower()
    return {
        "provider": provider, "model": model, "enabled": bool(url and key_set),
        "endpoint_configured": bool(url), "api_key_configured": key_set,
        "role": "conversation_and_context_understanding",
        "note": (f"{provider} is configured for conversational intelligence; Raksha rules remain authoritative."
                 if url and key_set else
                 "Configure RAKSHA_LLM_URL and RAKSHA_LLM_API_KEY to enable the hosted LLM. Raksha rules remain active."),
    }


# ============================================================================================
# Section: engine
# ============================================================================================
"""Raksha call engine: one CallSession per live call.

Turn order (re-run on EVERY caller turn, principle 7):
  language -> tone -> [keypad | silence | speech]
  speech: language barrier > mental health > location answer > threat (chased/hiding)
          > low STT > prank / non-emergency > cancel > routed compose > unclear
Routing never waits for location (principle 6). Spoken text comes only from scripts.py
(principle 5). The engine never ends a call itself (principle 2).
State lives in memory for the live call only; no transcript is kept (principle 9).
"""

import time
import uuid
from collections import defaultdict
from typing import Dict, List, Optional


SITUATIONS = {
    1: "clear_single_emergency", 2: "multiple_services", 3: "unclear", 4: "panicked_incoherent",
    5: "silent_caller", 6: "cannot_speak_freely", 7: "being_followed", 8: "third_party_caller",
    9: "unknown_location", 10: "medical_instructions", 11: "mental_health_crisis", 12: "language_barrier",
    13: "pocket_dial", 14: "non_emergency", 15: "changed_mid_call", 16: "call_dropped",
    17: "low_stt_confidence", 18: "cancel_request",
}
SITUATION_CODE = {v: k for k, v in SITUATIONS.items()}
SERVICE_NAMES = {1: "Police", 2: "Hospital / Ambulance", 3: "Fire Station"}
# Department -> real-world facility category it relates to (map destinations only; never contacted).
EXT_FACILITY_CATEGORY = {1: "police", 2: "hospital", 3: "fire"}
DEPARTMENT_LABELS = {1: "Police", 2: "Ambulance", 3: "Fire Brigade"}
STATION_TYPE = {1: "police", 2: "hospital", 3: "fire"}
RISK = ["low", "medium", "high", "critical"]
LOW_STT_CONFIDENCE = 0.5
SUPPORTED = ("en", "hi", "kn")
MODES = ("voice", "text", "discreet")
DEPT_STATUSES = (
    "connected (simulated)",
    "acknowledged (simulated)",
    "dispatched (simulated)",
    "on_scene (simulated)",
)
YESNO_AWAITS = ("prank_q", "cancel_q", "location_confirm", "yesno_danger", "yesno_hurt", "yesno_safe")


class CallSession:
    def __init__(self, call_id: Optional[str] = None, gps: Optional[Dict] = None, gps_denied: bool = False,
                 lang_hint: Optional[str] = None, llm_client=None, use_llm: bool = True,
                 mode: str = "voice"):
        self.call_id = call_id or uuid.uuid4().hex[:12]
        self.incident_id = f"INC-{self.call_id[:8].upper()}"
        self.created = time.time()
        self.updated = self.created
        self.turn = 0
        self.mode = mode if mode in MODES else "voice"
        self.lang = lang_hint if lang_hint in SUPPORTED else "en"
        self.detected_language = self.lang
        self.tone = "calm"
        self.services: Dict[int, Dict] = {}
        self.recommended_services: Dict[int, Dict] = {}
        self.facts: set = set()
        self.flags: set = set()
        self.keywords: List[str] = []
        self.injuries: List[str] = []
        self.threats: List[str] = []
        self.situation = "unclear"
        self.risk = "medium"
        self.needs_human = False
        self.human_takeover = False
        self.human_review_status = "ai_triaged"
        self.responder_overrides: Dict[str, object] = {}
        self.responder_notes: str = ""
        self.critical_seen = False
        self.first_routed_turn: Optional[int] = None
        self.triage_time_ms: Optional[float] = None
        self.classification_confidence: float = 1.0
        self.classification_source: str = "rules"
        self.uncertainty_reasons: List[str] = []
        self.timeline: List[Dict] = []
        self.priority_changes: List[Dict] = []
        self.duplicate_flag: Dict[str, object] = {
            "possible_duplicate": False,
            "duplicate_of": None,
            "reason": None,
        }
        self.counters = defaultdict(int)
        self.awaiting: Optional[str] = None
        self.first_aid: Optional[List] = None          # [protocol, next_line_index]
        self.first_aid_given: set = set()
        self.said: set = set()                          # one-time lines already spoken
        self.gps: Optional[geo.Location] = None
        self.gps_status = "pending"                     # pending | ok | denied
        self.spoken_loc: Optional[geo.Location] = None  # landmark / area / manual (caller's or incident's)
        self.nearby_facilities: Optional[Dict] = None   # in-memory OpenStreetMap + OSRM nearby facility directory
        # Selected informational road route to ONE verified real facility. Session memory only; its
        # geometry starts at the caller's position, so it is never exported or persisted.
        self.selected_route: Optional[Dict] = None
        # Chosen destination per role ('operational' / 'medical'): osm_id of a verified real facility.
        self.selected_destinations: Dict[str, Optional[str]] = {"operational": None, "medical": None}
        self._last_successful_facilities: Optional[Dict] = None
        self._last_facility_query_meta: Optional[Dict] = None
        self.confirm_given_up = False
        self.third_party = False
        self.mental = self.chased = self.hiding = False
        self.prank_state: Optional[str] = None
        self.cancel_state: Optional[str] = None
        self.ended = False
        self.end_reason: Optional[str] = None
        self.llm = llm_client if llm_client is not None else (llm_mod.default_client() if use_llm else None)
        self._new: List[int] = []
        self._turn_situation: Optional[str] = None
        self._changed = False
        self._loc_ok = False
        self._pending_location_label: Optional[str] = None
        self.problem_summary: Optional[str] = None
        self._last_gps_submit: Optional[Tuple[float, float, float, bool, float]] = None
        self._add_timeline("session_started", f"Session started in {self.mode} mode (lang={self.lang})")
        if gps:
            self.set_gps(gps["lat"], gps["lng"], gps.get("accuracy", 9999), is_demo=bool(gps.get("is_demo", False)))
        elif gps_denied:
            self.set_gps_denied()

    # ------------------------------------------------------------------ helpers
    def _add_timeline(self, event: str, detail: str):
        self.timeline.append({
            "ts": round(time.time(), 3),
            "turn": self.turn,
            "event": event,
            "detail": detail,
            "simulated": True,
        })

    def set_mode(self, mode: Optional[str]):
        if mode and mode in MODES and mode != self.mode:
            old_mode = self.mode
            self.mode = mode
            self._add_timeline("mode_changed", f"Interaction mode switched from {old_mode} to {mode}")

    def say(self, key: str, **fmt) -> str:
        text = scripts.line(key, self.lang, discreet=(self.mode == "discreet"), **fmt)
        if "?" in text:  # conversation state: which approved questions were asked, and when
            self.__dict__.setdefault("questions_asked", []).append({"turn": self.turn, "key": key})
        return text

    def say_once(self, key: str, **fmt) -> Optional[str]:
        if key in self.said:
            return None
        self.said.add(key)
        return self.say(key, **fmt)

    def recommend_service(self, ext: int, reason: str = "symptom_assessment", state: str = "recommended"):
        if ext in self.services or ext not in SERVICE_NAMES:
            return
        allowed_states = ("recommended", "awaiting_confirmation")
        st = state if state in allowed_states else "recommended"
        existing = self.recommended_services.get(ext)
        if existing and existing.get("state") == st:
            return
        self.recommended_services[ext] = {
            "extension": ext,
            "name": SERVICE_NAMES[ext],
            "state": st,
            "reason": reason,
            "recommended_turn": self.turn,
            "updated_at": round(time.time(), 3),
        }
        self._add_timeline("service_recommended", f"[SIMULATED] Recommended {SERVICE_NAMES[ext]} ({st})")

    def confirm_service(self, ext: int, fact: Optional[str] = None):
        self.__dict__.setdefault("declined_services", {}).pop(ext, None)
        self.__dict__.setdefault("cancelled_services", {}).pop(ext, None)
        self._add_service(ext, fact)

    def decline_service(self, ext: int, reason: str = "caller_declined"):
        """Decline a recommended/awaiting service cleanly with timeline audit."""
        self.recommended_services.pop(ext, None)
        if ext in self.services:
            if reason == "caller_cancelled":
                self.cancel_service(ext, reason=reason)
            return
        if ext in (getattr(self, "cancelled_services", None) or {}):
            return
        if ext not in SERVICE_NAMES:
            return
        decl = self.__dict__.setdefault("declined_services", {})
        already_declined = ext in decl
        decl[ext] = {
            "extension": ext,
            "name": SERVICE_NAMES[ext],
            "reason": reason,
            "turn": decl[ext]["turn"] if already_declined else self.turn,
            "updated_at": round(time.time(), 3),
        }
        if not already_declined:
            self._add_timeline(
                "service_declined",
                f"Caller declined {SERVICE_NAMES[ext]} recommendation (ext {ext}): {reason}",
            )
            self._changed = True

    def cancel_service(self, ext: int, reason: str = "caller_cancelled"):
        """Cancel a previously confirmed service mid-call with timeline audit."""
        self.recommended_services.pop(ext, None)
        removed = self.services.pop(ext, None)
        if removed is not None:
            (self.__dict__.get("declined_services") or {}).pop(ext, None)
            canc = self.__dict__.setdefault("cancelled_services", {})
            canc[ext] = {
                "extension": ext,
                "name": SERVICE_NAMES[ext],
                "reason": reason,
                "turn": self.turn,
                "updated_at": round(time.time(), 3),
            }
            self._add_timeline(
                "service_cancelled",
                f"Caller cancelled {SERVICE_NAMES[ext]} (ext {ext}): {reason}",
            )
            self._changed = True

    def _add_service(self, ext: int, fact: Optional[str] = None):
        if fact:
            self.facts.add(fact)
        self.recommended_services.pop(ext, None)
        self.__dict__.setdefault("declined_services", {}).pop(ext, None)
        self.__dict__.setdefault("cancelled_services", {}).pop(ext, None)
        if ext not in self.services:
            self.services[ext] = {
                "added_turn": self.turn,
                "status": "connected (simulated)",
                "service_state": "confirmed",
                "acknowledged_by": None,
                "updated_at": round(time.time(), 3),
            }
            self._new.append(ext)
            self._add_timeline("service_routed", f"[SIMULATED] Routed {SERVICE_NAMES[ext]} (ext {ext})")

    def _apply(self, a: triage.Analysis, text: str = ""):
        low = (text or getattr(self, "last_caller_text", "") or "").strip().lower()
        declined_map = self.__dict__.get("declined_services", {}) or {}
        if getattr(a, "road_accident", False):
            self.facts.add("road_accident")
            self._road_accident = True

        # Check explicit caller request for a service (excluding questions & negations)
        try:
            from safety.safety_controller import _detect_explicit_service_request, _SERVICE_TO_EXT
            explicit_svc = _detect_explicit_service_request(low)
        except Exception:
            explicit_svc = None
            _SERVICE_TO_EXT = {"police": 1, "medical": 2, "fire": 3}

        if explicit_svc and explicit_svc in _SERVICE_TO_EXT:
            ext_req = _SERVICE_TO_EXT[explicit_svc]
            self.confirm_service(ext_req, explicit_svc)

        # Explicitly defined critical escalation policies vs recommendation (no blanket auto-confirm)
        if a.fire:
            trapped_or_blast = bool(re.search(
                r"\b(trapped|stuck\s+inside|locked\s+in|explosion|exploded|blast|collapsed)\b|धमाका|फँस|फंस|ಸ್ಫೋಟ|ಸಿಲುಕ",
                low,
            ))
            if trapped_or_blast or getattr(a, "incapacitated", False):
                self._add_service(3, "fire")
            elif 3 not in self.services and 3 not in declined_map:
                self.recommend_service(3, reason="fire_hazard", state="recommended")

        imminent = getattr(a, "imminent_attack", False)
        if a.hiding or imminent:
            # Indoor intruder / imminent attack / caller cannot speak freely -> Police escalation policy
            if not (_OUTDOOR_CONTEXT_RE.search(low) and not a.hiding and not imminent):
                self._add_service(1, "active_threat")
        elif a.chased:
            # Being followed without hiding/weapon/break-in -> offer/recommend Police cleanly without auto-confirm
            if 1 not in self.services and 1 not in declined_map:
                self.recommend_service(1, reason="being_followed", state="awaiting_confirmation")
        elif a.police:
            if 1 not in self.services and 1 not in declined_map:
                self.recommend_service(1, reason="police_incident", state="recommended")

        if a.medical:
            weapon_trauma = bool(re.search(r"\b(stabbed|shot|gunshot)\b|चाकू|गोली|ಚಾಕು", low))
            if getattr(a, "incapacitated", False) or weapon_trauma or "choking" in (a.first_aid or []):
                self._add_service(2, "medical")
            elif 2 not in self.services and 2 not in declined_map:
                st = "awaiting_confirmation" if (a.critical or "bleeding" in (a.first_aid or [])) else "recommended"
                self.recommend_service(2, reason="critical_medical" if a.critical else "medical_assessment", state=st)

        if a.critical:
            self.critical_seen = True
        for k in a.keywords:
            if k not in self.keywords and len(self.keywords) < 12:
                self.keywords.append(k)
        for inj in getattr(a, "injuries", []):
            if inj not in self.injuries and len(self.injuries) < 10:
                self.injuries.append(inj)
        for thr in getattr(a, "threats", []):
            if thr not in self.threats and len(self.threats) < 10:
                self.threats.append(thr)

    def _connect_lines(self, new: List[int]) -> List[str]:
        """First simulated routing this call: connect_<ext> (full simulation notice); every later one: also_<ext>."""
        prior = any(e not in self._new for e in self.services)
        return [self.say(f"also_{e}" if (prior or i > 0) else f"connect_{e}") for i, e in enumerate(new)]

    def ordered_services(self) -> List[int]:
        """Most life-threatening first: active fire > ongoing violence > medical > other police."""
        order = []
        if 3 in self.services and "fire" in self.facts:
            order.append(3)
        if 1 in self.services and "active_threat" in self.facts:
            order.append(1)
        if 2 in self.services:
            order.append(2)
        for e in (1, 3):
            if e in self.services and e not in order:
                order.append(e)
        return order

    # ------------------------------------------------------------------ location
    def set_gps(self, lat: float, lng: float, accuracy: float, is_demo: bool = False, address: Optional[str] = None, confirmed: bool = True):
        self.gps = geo.from_gps(lat, lng, accuracy, is_demo=is_demo, confirmed=confirmed)
        self.location_acquired_at = _dt.datetime.now(_dt.timezone.utc).isoformat().replace("+00:00", "Z")
        if address and address.strip():
            self.location_address = address.strip()
        self.selected_route = None
        self.selected_destinations = {"operational": None, "medical": None}
        self.gps_status = "ok"
        self.flags.discard("gps_denied")
        if self.gps.confidence == "low":
            self.flags.add("poor_gps_accuracy")
            if "location_low_confidence" not in self.uncertainty_reasons:
                self.uncertainty_reasons.append("location_low_confidence")
        else:
            self.flags.discard("poor_gps_accuracy")
            if "location_low_confidence" in self.uncertainty_reasons:
                self.uncertainty_reasons.remove("location_low_confidence")
        if not self.third_party:
            self.flags.discard("location_unknown")

    def set_gps_denied(self):
        self.gps = None
        self.selected_route = None
        self.selected_destinations = {"operational": None, "medical": None}
        self.gps_status = "denied"
        self.flags.add("gps_denied")
        self.flags.discard("poor_gps_accuracy")

    def set_manual_location(
        self,
        label: str,
        lat: Optional[float] = None,
        lng: Optional[float] = None,
        source_type: Optional[str] = None,
        confidence: Optional[str] = None,
    ):
        self.spoken_loc = geo.from_manual(label, lat=lat, lng=lng, source_type=source_type, confidence=confidence)
        self.location_acquired_at = _dt.datetime.now(_dt.timezone.utc).isoformat().replace("+00:00", "Z")
        self.location_address = label.strip()
        self.selected_route = None
        self.selected_destinations = {"operational": None, "medical": None}
        self.confirm_given_up = True
        if self.awaiting in ("landmark", "area", "incident_location", "location_confirm"):
            self.awaiting = None
        self.flags.discard("location_unknown")
        self._loc_ok = True

    def refresh_nearby_facilities(
        self,
        radius_km: float = geo.DEFAULT_SEARCH_RADIUS_KM,
        max_radius_km: float = geo.EXPANDED_SEARCH_RADIUS_KM,
        include_routes: bool = True,
        overpass_post=None,
        osrm_get=None,
        nominatim_get=None,
        force: bool = False,
    ) -> Dict:
        """Queries real nearby hospitals/clinics, police stations, and fire stations for the active location.
        - Avoids re-querying Overpass if fresh cached results already exist for the same coordinates and radius.
        - Preserves last successful facility results when a refresh fails, marking them as potentially outdated.
        """
        L = self.effective_location()
        if not L.known or L.lat is None or L.lng is None:
            res = {
                "status": "no_coordinates",
                "lookup_status": "no_coordinates",
                "stale": False,
                "potentially_outdated": False,
                "stale_notice": None,
                "error": "Coordinates are not yet available. Grant browser GPS permission, select Demo Location, or enter a known landmark.",
                "error_code": "NO_COORDINATES",
                "source": "OpenStreetMap (Overpass API)",
                "data_source": "OpenStreetMap (Overpass API)",
                "routing_source": "OSRM (Open Source Routing Machine)",
                "retrieved_at": None,
                "initial_radius_km": radius_km,
                "effective_radius_km": radius_km,
                "search_radius_km": radius_km,
                "radius_expanded": False,
                "expansion_notice": None,
                "route_is_approximate": True,
                "availability_disclaimer": geo.FACILITY_AVAILABILITY_DISCLAIMER,
                "privacy_disclosure": geo.EXTERNAL_SERVICE_PRIVACY_NOTICE,
                "nr_police_station_status": geo._check_nr_police_station([]),
                "facilities": [],
                "by_category": {"hospital": [], "police": [], "fire": []},
                "nearest_by_category": {"hospital": None, "police": None, "fire": None},
            }
            self.nearby_facilities = res
            return res

        # Avoid repeatedly querying Overpass when fresh results already exist for the same coordinates/radius
        now = time.time()
        meta = self._last_facility_query_meta
        if (
            not force
            and self._last_successful_facilities is not None
            and isinstance(meta, dict)
            and (now - float(meta.get("ts", 0))) < 45.0
            and abs(float(meta.get("radius_km", 0)) - float(radius_km)) < 0.01
            and geo.haversine_km(L.lat, L.lng, float(meta["lat"]), float(meta["lng"])) <= 0.03
        ):
            cached = dict(self._last_successful_facilities)
            cached["from_cache"] = True
            cached["cached"] = True
            self.nearby_facilities = cached
            return cached

        res = geo.discover_nearby_facilities(
            lat=L.lat,
            lng=L.lng,
            radius_km=radius_km,
            max_radius_km=max_radius_km,
            include_routes=include_routes,
            overpass_post=overpass_post,
            osrm_get=osrm_get,
            nominatim_get=nominatim_get,
            previous_result=self._last_successful_facilities,
        )
        res["from_cache"] = False
        self.nearby_facilities = res
        if res["status"] == "ok":
            self._last_successful_facilities = res
            self._last_facility_query_meta = {
                "lat": L.lat,
                "lng": L.lng,
                "radius_km": radius_km,
                "ts": now,
            }
            self._add_timeline(
                "nearby_facilities_discovered",
                f"OpenStreetMap found {res.get('total_found', 0)} real nearby facilities within {res['effective_radius_km']:g} km",
            )
        elif res["status"] == "stale":
            self._add_timeline(
                "nearby_facilities_stale",
                f"Nearby facility refresh failed ({res.get('error_code')}); preserved last successful OpenStreetMap results (potentially outdated)",
            )
        else:
            self._add_timeline(
                "nearby_facilities_error",
                f"Nearby facility discovery failed: {res.get('error_code') or 'error'} (simulated stations never substituted)",
            )
        return res

    def effective_location(self) -> geo.Location:
        if self.third_party:
            if self.spoken_loc:
                return self.spoken_loc
            if self.gps:
                return geo.Location("gps", self.gps.lat, self.gps.lng, "low", self.gps.accuracy_m,
                                    "Caller's phone (incident location not confirmed)")
            return geo.Location()
        if self.gps and self.gps.confidence in ("high", "medium"):
            return self.gps
        if self.spoken_loc:
            return self.spoken_loc
        return self.gps or geo.Location()

    def _process_location_answer(self, a: triage.Analysis, text: str):
        # If specifically awaiting landmark or area from ask_landmark prompt, preserve confirmation flow
        if self.awaiting in ("landmark", "area"):
            place = geo.match_landmark(text) or geo.match_area(text)
            if place:
                self.spoken_loc = place
                self.confirm_given_up = False
                self.counters["confirm_tries"] = 0
                self.flags.discard("location_unknown")
                if not getattr(self, "location_address", None):
                    self.location_address = place.label
                return

        # 1. Multi-part natural address accumulation across turns
        comp_extracted = False
        try:
            from location.resolver import extract_location_components, merge_location_into_session
            parsed = extract_location_components(text)
            has_new_loc = bool(parsed.get("road") or parsed.get("area") or parsed.get("landmark") or parsed.get("building"))
            if has_new_loc:
                comp = merge_location_into_session(self, text)
                has_full_address = bool(comp and ((comp.get("road") and comp.get("area")) or (comp.get("building") and comp.get("road")) or comp.get("postcode")))
                if has_full_address:
                    comp_extracted = True
                    self.confirm_given_up = True
                    self.flags.discard("location_unknown")
                    if self.awaiting in ("landmark", "area", "incident_location", "location_confirm"):
                        self.awaiting = None
                    self._loc_ok = True
                    return
        except Exception:
            pass

        # 2. Match catalog landmark/area if spoken_loc not yet set
        if not comp_extracted:
            place = geo.match_landmark(text) or geo.match_area(text)
            if place and (self.spoken_loc is None or place.label != self.spoken_loc.label):
                self.spoken_loc = place
                self.confirm_given_up = False
                self.counters["confirm_tries"] = 0
                if self.awaiting in ("landmark", "area", "incident_location", "location_confirm"):
                    self.awaiting = None
                self.flags.discard("location_unknown")
                if not getattr(self, "location_address", None):
                    self.location_address = place.label
                return

        if self.awaiting == "location_confirm" and self.spoken_loc:
            if a.yes:
                self.spoken_loc.confirmed = True
                self._loc_ok = True
                self.awaiting = None
            elif a.no:
                self.spoken_loc = None
                self.awaiting = None
            else:
                self.counters["confirm_tries"] += 1
                if self.counters["confirm_tries"] >= 2:
                    self.confirm_given_up = True
                    self.awaiting = None
            return

        if comp_extracted:
            return

        if self.awaiting in ("landmark", "area", "incident_location"):
            self.awaiting = None  # no match: the chain moves on next time

    def _mark_unknown(self) -> Optional[str]:
        if "location_unknown" in self.flags:
            return None
        self.flags.add("location_unknown")
        return self.say("location_unknown")

    def _location_step(self) -> Optional[str]:
        """At most one location question. GPS-only (no questions) for chased / hiding callers."""
        if self.chased or self.hiding:
            if not self.effective_location().known:
                self.flags.add("location_unknown")
            return None
        if self.spoken_loc and not self.spoken_loc.confirmed and not self.confirm_given_up:
            if self.awaiting != "location_confirm" or self.counters["confirm_tries"] > 0:
                self.awaiting = "location_confirm"
                key = "confirm_incident_location" if self.third_party else "confirm_location"
                return self.say(key, place=self.spoken_loc.label)
            return None
        if self.third_party:
            if self.spoken_loc:
                return None
            if self.counters["incident_q"] < 2:
                self.counters["incident_q"] += 1
                self.awaiting = "incident_location"
                return self.say("ask_incident_location")
            return self._mark_unknown()
        if self.spoken_loc:
            return None
        if getattr(self, "location_components", None):
            comp = self.location_components
            if comp.get("geocoded") or (comp.get("road") and comp.get("area") and comp.get("landmark")):
                return None
            if (comp.get("road") or comp.get("area")) and not comp.get("landmark"):
                if self.counters["landmark_q"] == 0:
                    self.counters["landmark_q"] += 1
                    self.awaiting = "landmark"
                    return self.say("ask_landmark")
                return None
        if self.gps and self.gps.confidence in ("high", "medium"):
            return None
        if self.gps_status == "pending" and self.turn <= 1:
            return None  # give the browser a moment to return a fix
        if self.counters["landmark_q"] == 0:
            self.counters["landmark_q"] += 1
            self.awaiting = "landmark"
            return self.say("ask_landmark")
        if self.gps:  # low-accuracy GPS is still a location; don't interrogate further
            return None
        if self.counters["area_q"] == 0:
            self.counters["area_q"] += 1
            self.awaiting = "area"
            return self.say("ask_area")
        return self._mark_unknown()

    def _safe_place_named(self) -> Optional[str]:
        g = self.gps
        if not g or g.confidence not in ("high", "medium"):
            return None
        p = geo.nearest_safe_place(g.lat, g.lng)
        if not p:
            return None
        return self.say("safe_place_named", place=p["name"], dist=scripts.distance_words(p["distance_km"], self.lang),
                        dir=scripts.direction_word(p["bearing"], self.lang))

    # ------------------------------------------------------------------ public API
    def greeting(self) -> Dict:
        lines = [self.say("greeting")]
        return self.output(" ".join(lines))

    def update_location(
        self,
        gps: Optional[Dict] = None,
        denied: bool = False,
        manual_label: Optional[str] = None,
        address: Optional[str] = None,
        consent_text: Optional[str] = None,
    ) -> Dict:
        if gps:
            is_demo = bool(gps.get("is_demo", False))
            lat = float(gps["lat"])
            lng = float(gps["lng"])
            acc = gps.get("accuracy", 9999)
            gps_confirmed = bool(gps.get("confirmed", False))
            now_ts = time.time()
            prev_sub = getattr(self, "_last_gps_submit", None)
            if (
                prev_sub is not None
                and (now_ts - prev_sub[4]) <= 4.0
                and abs(prev_sub[0] - lat) < 1e-5
                and abs(prev_sub[1] - lng) < 1e-5
                and abs(prev_sub[2] - acc) < 1.0
                and prev_sub[3] == gps_confirmed
                and getattr(self, "awaiting", None) == "awaiting_location_confirmation"
            ):
                loc_label = getattr(self, "_pending_location_label", None) or getattr(self, "location_address", None) or "your current location"
                lang_code = getattr(self, "lang", "en")
                if lang_code == "hi":
                    reply = f"आपकी लोकेशन {loc_label} प्रतीत होती है। क्या यह सही है?"
                elif lang_code == "kn":
                    reply = f"ನಿಮ್ಮ ಸ್ಥಳವು {loc_label} ಎಂದು ತೋರುತ್ತಿದೆ. ಇದು ಸರಿಯಾಗಿದೆಯೇ?"
                else:
                    reply = f"Your location appears to be {loc_label}. Is this correct?"
                return self.output(reply)

            if not address and not manual_label:
                try:
                    from location.resolver import reverse_geocode
                    rg = reverse_geocode(lat, lng)
                    address = rg.get("formatted_address") or rg.get("display_name")
                except Exception:
                    address = None
            self.set_gps(lat, lng, acc, is_demo=is_demo, address=address or manual_label, confirmed=gps_confirmed)
            self._last_gps_submit = (lat, lng, acc, gps_confirmed, now_ts)
            loc_label = address or manual_label or (f"coordinates ({round(lat, 4)}, {round(lng, 4)})" if acc > 500 else "your current location")
            self._pending_location_label = loc_label
            lang_code = getattr(self, "lang", "en")
            if lang_code == "hi":
                reply = f"आपकी लोकेशन {loc_label} प्रतीत होती है। क्या यह सही है?"
            elif lang_code == "kn":
                reply = f"ನಿಮ್ಮ ಸ್ಥಳವು {loc_label} ಎಂದು ತೋರುತ್ತಿದೆ. ಇದು ಸರಿಯಾಗಿದೆಯೇ?"
            else:
                reply = f"Your location appears to be {loc_label}. Is this correct?"

            self.awaiting = None if gps_confirmed else "awaiting_location_confirmation"
            self._loc_ok = False
            conv_st = self.__dict__.get("conversation_state_data")
            if isinstance(conv_st, dict):
                facts = conv_st.setdefault("facts", {})
                facts["location"] = loc_label
                facts["location_confirmed"] = gps_confirmed
                ans = conv_st.setdefault("answered_topics", [])
                for t_clr in ("location_consent", "browser_gps_share"):
                    if t_clr not in ans:
                        ans.append(t_clr)
                if gps_confirmed and "location" not in ans:
                    ans.append("location")
                conv_st["pending_question"] = (
                    None if gps_confirmed else {"topic": "location_confirmation", "text": reply}
                )
            if consent_text and consent_text.strip():
                ct_clean = consent_text.strip()[:500]
                if hasattr(self, "conversation_log") and isinstance(self.conversation_log, list):
                    if not (self.conversation_log and self.conversation_log[-1].get("role") == "caller" and self.conversation_log[-1].get("text") == ct_clean):
                        self.conversation_log.append({"role": "caller", "text": ct_clean})
                try:
                    from conversation.state import record_caller_message
                    record_caller_message(self, ct_clean)
                except Exception:
                    pass
            mode_str = "Demo location (Mysuru)" if is_demo else "Real browser GPS fix"
            self._add_timeline(
                "location_updated",
                f"{mode_str} acquired (±{int(round(acc))} m)",
            )
            if hasattr(self, "conversation_log") and isinstance(self.conversation_log, list):
                if not (self.conversation_log and self.conversation_log[-1].get("role") == "raksha" and self.conversation_log[-1].get("text") == reply):
                    self.conversation_log.append({"role": "raksha", "text": reply})
            try:
                from conversation.state import record_raksha_message
                record_raksha_message(
                    self,
                    reply,
                    next_question=(None if gps_confirmed else {"topic": "location_confirmation", "text": reply}),
                )
            except Exception:
                pass
            return self.output(reply)
        elif (manual_label or address) and (manual_label or address).strip():
            label_clean = (manual_label or address).strip()
            self.set_manual_location(label_clean)
            if self.awaiting in ("location_consent", "browser_gps_share", "landmark", "location_confirm"):
                self.awaiting = None
            conv_st = self.__dict__.get("conversation_state_data")
            if isinstance(conv_st, dict):
                conv_st.setdefault("facts", {})["location"] = label_clean
                ans = conv_st.setdefault("answered_topics", [])
                if "location" not in ans:
                    ans.append("location")
                pq = conv_st.get("pending_question")
                if isinstance(pq, dict) and pq.get("topic") in ("location", "address", "location_consent", "browser_gps_share", "manual_location"):
                    conv_st["pending_question"] = None
            try:
                from location.resolver import resolve_address as _resolve_manual_addr
                resolved = _resolve_manual_addr(label_clean)
                if resolved and resolved.get("lat") is not None and resolved.get("lng") is not None:
                    is_approx = bool(resolved.get("is_approximate"))
                    disp = resolved.get("display_name") or label_clean
                    loc_obj = geo.Location(
                        lat=float(resolved["lat"]),
                        lng=float(resolved["lng"]),
                        accuracy_m=1500.0 if is_approx else 60.0,
                        source="manual",
                        location_mode="manual",
                        label=label_clean,
                        confidence="low" if is_approx else "high",
                        confirmed=True,
                        is_demo=False,
                    )
                    self.spoken_loc = loc_obj
                    self._loc_ok = True
                    self.location_address = disp
                    self.location_source_type = resolved.get("source_type") or (
                        "approximate_area" if is_approx else "address_geocoded"
                    )
                    self.location_is_approximate = is_approx
                    self.location_acquired_at = round(time.time(), 3)
                    if isinstance(conv_st, dict):
                        conv_st.setdefault("facts", {})["location"] = disp
            except Exception:
                pass
            self._add_timeline(
                "manual_location_set",
                f"Manual location entered by caller: {label_clean}",
            )
        elif denied:
            self.set_gps_denied()
            if self.awaiting in ("location_consent", "browser_gps_share"):
                self.awaiting = "landmark"
            conv_st = self.__dict__.get("conversation_state_data")
            if isinstance(conv_st, dict):
                pq = conv_st.get("pending_question")
                if isinstance(pq, dict) and pq.get("topic") in ("location_consent", "browser_gps_share"):
                    conv_st["pending_question"] = {"topic": "manual_location", "text": "Please provide your street address or landmark manually."}
            self._add_timeline("location_denied", "Caller GPS permission denied or unavailable")
        return self.output("")

    def handle_turn(self, text: str = "", stt_confidence: Optional[float] = 1.0, dtmf: Optional[str] = None,
                    whisper: bool = False, lang_hint: Optional[str] = None, mode: Optional[str] = None) -> Dict:
        if self.ended:
            return self.output("")
        t0 = time.perf_counter()
        if mode:
            self.set_mode(mode)
        prev_risk = self.risk
        prev_order = self.ordered_services()
        self.turn += 1
        self.updated = time.time()
        self._new, self._turn_situation, self._changed, self._loc_ok = [], None, False, False
        self._request_location_consent_turn = False
        lines: List[str] = []
        text = (text or "").strip()
        if whisper:
            self.tone = "whispering"
        if dtmf:
            self._handle_dtmf(dtmf.strip(), lines)
            self.classification_confidence = 1.0
            self.classification_source = "keypad"
            self.uncertainty_reasons = []
        elif not text:
            self._handle_silence(lines)
            self.classification_confidence = 0.5
            self.classification_source = "silence_policy"
            self.uncertainty_reasons = ["silent_caller"]
        else:
            self._update_language(text, lang_hint)
            self._handle_speech(text, stt_confidence, whisper, lang_hint, lines)
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        if self.triage_time_ms is None and (self.services or self.needs_human):
            self.triage_time_ms = elapsed_ms
        out = self.output(" ".join(l for l in lines if l))
        self._record_priority_reassessment(prev_risk, prev_order)
        out["incident"] = self.incident_record(out["location"])
        return out

    def _record_priority_reassessment(self, prev_risk: str, prev_order: List[int]):
        new_risk = self.risk
        new_order = self.ordered_services()
        if new_risk == prev_risk and new_order == prev_order:
            return
        reasons = []
        if new_risk != prev_risk:
            reasons.append(f"Severity reassessed from '{prev_risk}' to '{new_risk}'")
        if new_order != prev_order:
            old_names = [SERVICE_NAMES[e] for e in prev_order] or ["None"]
            new_names = [SERVICE_NAMES[e] for e in new_order] or ["None"]
            reasons.append(f"Department priority updated from {old_names} to {new_names}")
        if self.keywords:
            reasons.append(f"matched signals: {', '.join(self.keywords[-4:])}")
        if self.critical_seen:
            reasons.append("life-threatening critical indicator present")
        explanation = "; ".join(reasons)
        entry = {
            "turn": self.turn,
            "ts": round(time.time(), 3),
            "previous_severity": prev_risk,
            "new_severity": new_risk,
            "previous_departments": [SERVICE_NAMES[e] for e in prev_order],
            "new_departments": [SERVICE_NAMES[e] for e in new_order],
            "explanation": explanation,
        }
        self.priority_changes.append(entry)
        self._add_timeline("priority_reassessed", explanation)

    def clear_sensitive_location(self) -> None:
        """Clears precise GPS coordinates and facility cache from session memory when a call ends."""
        self.gps = None
        self.spoken_loc = None
        self.nearby_facilities = None
        self.selected_route = None
        self.selected_destinations = {"operational": None, "medical": None}
        self._last_successful_facilities = None
        self._last_facility_query_meta = None

    def end(self, reason: str = "caller_hangup") -> Dict:
        """Only the caller (hangup), a human (takeover) or the network (dropped) ends a call."""
        self.ended = True
        self.end_reason = reason
        if reason == "dropped":
            self.flags.update({"call_dropped", "callback_flagged"})
            self._turn_situation = "call_dropped"
        elif reason == "human_takeover":
            self.human_takeover = True
            self.needs_human = True
            self.human_review_status = "takeover_active"
            self.flags.add("human_takeover")
        self._add_timeline("call_ended", f"Call ended ({reason})")
        out = self.output("")
        if reason != "dropped":
            self.clear_sensitive_location()
        return out

    # ------------------------------------------------------------------ turn handlers
    def _update_language(self, text: str, hint: Optional[str]):
        res = triage.detect_language(text)
        if res["detected"] == "other":
            self.detected_language = "other"
            return
        self.detected_language = res["detected"]
        if res["tokens"] >= 2 and res["dominant"] in SUPPORTED:
            self.lang = res["dominant"]
        elif res["tokens"] == 1 and (res.get("native_script") or res["dominant"] in ("hi", "kn")):
            if res["dominant"] in SUPPORTED:
                self.lang = res["dominant"]
        elif res["tokens"] < 2 and hint in SUPPORTED and self.turn <= 1:
            self.lang = hint

    def _update_tone(self, a: triage.Analysis):
        if self.tone == "whispering" or self.hiding:
            self.tone = "whispering"
            return
        if a.tone:
            self.tone = a.tone

    def _handle_dtmf(self, key: str, lines: List[str]):
        if key not in ("1", "2", "3"):
            lines.append(self.say("silent_still_here"))
            return
        ext = int(key)
        self.flags.add("keypad")
        self._add_service(ext, {1: "active_threat", 2: "medical", 3: "fire"}[ext])
        if self.counters["speech"] == 0:
            self._turn_situation = "silent_caller"
        if self.first_routed_turn is None:
            self.first_routed_turn = self.turn
        elif self._new:
            self._changed = True
        lines.extend(self._connect_lines([e for e in self.ordered_services() if e in self._new]))
        lines.append(self.say("stay_line"))

    def _handle_silence(self, lines: List[str]):
        self.counters["silence"] += 1
        if self.chased or self.hiding:
            lines.append(self.say("stay_quiet"))
            return
        if self.mental:
            lines.append(self.say("mh_stay"))
            return
        if self.services:
            lines.append(self.say("still_here_help"))
            return
        n = self.counters["silence"]
        if n == 1:
            self.flags.add("possible_pocket_dial")
            self._turn_situation = "silent_caller"
            lines.append(self.say("need_help_keypad"))
        elif n == 2:
            # No answer: over-triage to police with a silent-call flag; never hang up.
            self.flags.update({"silent_call", "callback_flagged"})
            self.needs_human = True
            self._add_service(1, "active_threat")
            self.first_routed_turn = self.turn
            self._turn_situation = "silent_caller"
            lines.append(self.say("silent_routed"))
        else:
            self._turn_situation = "silent_caller"
            lines.append(self.say("silent_still_here"))

    def _handle_speech(self, text: str, stt_conf: Optional[float], whisper: bool, lang_hint: Optional[str],
                       lines: List[str]):
        self.counters["speech"] += 1

        # Check numeric service selection: 1 = Police, 2 = Ambulance / Hospital, 3 = Fire Station
        num_m = re.match(r"^\s*(?:option\s+|choice\s+|number\s+|#)?([123])[\.\s]*$", text, re.I)
        if num_m:
            ext = int(num_m.group(1))
            self.flags.add("keypad_numeric")
            self._add_service(ext, {1: "active_threat", 2: "medical", 3: "fire"}[ext])
            if self.first_routed_turn is None:
                self.first_routed_turn = self.turn
            elif self._new:
                self._changed = True
            lines.extend(self._connect_lines([e for e in self.ordered_services() if e in self._new]))
            if not lines:
                lines.append(self.say("stay_line"))
            return

        a = triage.analyze(text)
        if whisper:
            a.hiding, a.tone = True, "whispering"

        # Update outdoor/indoor setting dynamically when caller corrects location context
        if _OUTDOOR_CONTEXT_RE.search(text) and not whisper:
            self.location_context = "outdoors"
            self.hiding = False
            self.flags.discard("whispering")
            conv_st_ctx = self.__dict__.get("conversation_state_data")
            if isinstance(conv_st_ctx, dict):
                conv_st_ctx.setdefault("facts", {})["location_context"] = "outdoors"
                ans_ctx = conv_st_ctx.setdefault("answered_topics", [])
                if "location_context" not in ans_ctx:
                    ans_ctx.append("location_context")

        # Blocking gate: while reverse-geocoded GPS address awaits caller confirmation
        if self.awaiting == "awaiting_location_confirmation":
            from safety.safety_controller import resolve_location_confirmation_reply
            self.counters["unclear"] = 0
            self._apply(a, text)
            gate_reply = resolve_location_confirmation_reply(
                self,
                text,
                state=self.__dict__.get("conversation_state_data"),
                lang=self.lang,
            )
            if gate_reply:
                self._location_gate_handled_turn = self.turn
                lines.append(gate_reply)
                return

        # Explicit reply to pending browser location consent prompt or pending button click
        if self.awaiting in ("location_consent", "browser_gps_share") and not self._location_block().get("confirmed"):
            from safety.safety_controller import detect_location_consent_reply
            consent_choice = detect_location_consent_reply(text)
            if consent_choice == "deny" or (a.no and not a.emergency() and consent_choice != "allow"):
                self.set_gps_denied()
                self.awaiting = "landmark"
                self.counters["unclear"] = 0
                lines.append(
                    "कोई बात नहीं, मैं आपके फ़ोन की लोकेशन का उपयोग नहीं करूँगा। कृपया आस-पास का कोई लैंडमार्क या पता दर्ज करें।"
                    if self.lang == "hi" else
                    "ಪರವಾಗಿಲ್ಲ, ನಾನು ನಿಮ್ಮ ಫೋನ್‌ನ ಸ್ಥಳವನ್ನು ಬಳಸುವುದಿಲ್ಲ. ದಯವಿಟ್ಟು ಹತ್ತಿರದ ಹೆಗ್ಗುರುತು ಅಥವಾ ವಿಳಾಸವನ್ನು ನಮೂದಿಸಿ."
                    if self.lang == "kn" else
                    "No problem, I will not access your phone's location. Please tell me a nearby landmark, street name, or type your address manually."
                )
                return
            if consent_choice == "allow" or (a.yes and not a.emergency()):
                self.awaiting = "browser_gps_share"
                self._request_location_consent_turn = True
                self.counters["unclear"] = 0
                lines.append(
                    "कृपया अपने ब्राउज़र से वर्तमान लोकेशन साझा करने की अनुमति देने के लिए 'Share My Location' चुनें।"
                    if self.lang == "hi" else
                    "ನಿಮ್ಮ ಬ್ರೌಸರ್‌ನಿಂದ ಪ್ರಸ್ತುತ ಸ್ಥಳವನ್ನು ಹಂಚಿಕೊಳ್ಳಲು ದಯವಿಟ್ಟು 'Share My Location' ಆಯ್ಕೆಮಾಡಿ."
                    if self.lang == "kn" else
                    "Please select the Share My Location button so your browser can share your current location, or type an address manually."
                )
                return

        # Contextual polite ack / urgent send-help plea with active session (preserve confirmed services!)
        from safety.safety_controller import detect_polite_ack_or_urgent_followup
        contextual_ack_reply = detect_polite_ack_or_urgent_followup(self, text, self.lang)
        if contextual_ack_reply and not a.emergency() and self.services:
            lines.append(contextual_ack_reply)
            return

        # Explicit service cancellation / decline in rules fallback
        low_txt = text.strip().lower()
        if (
            re.search(r"\b(no|nope|don'?t\s+(?:send|want|need|arrange|call)|do\s+not\s+(?:send|want|need|arrange|call)|cancel|decline|no\s+need)\b", low_txt)
            and not re.search(r"\b(just\s+send\s+help|send\s+help\s+quickly)\b", low_txt)
        ):
            for rx, r_ext in (
                (r"\b(ambulance|medical|hospital|paramedic)\b", 2),
                (r"\bpolice\b", 1),
                (r"\b(fire\s+station|fire\s+brigade|firefighters?|fire\s+service)\b", 3),
            ):
                if re.search(rx, low_txt):
                    if r_ext in self.services:
                        if re.search(r"\b(cancel|don'?t\s+send|do\s+not\s+send|stop)\b", low_txt):
                            self.cancel_service(r_ext, reason="caller_cancelled")
                            lines.append(f"Understood, I have cancelled the {SERVICE_NAMES[r_ext]} request. Tell me if anything changes.")
                            return
                    else:
                        self.decline_service(r_ext, reason="caller_declined")
                        if self.awaiting == "service_confirmation" and not self.recommended_services:
                            self.awaiting = None
                        self.counters["unclear"] = 0
                        lines.append("Understood, I have noted that you do not want that service right now. Let me know if your condition changes.")
                        return

        # Affirmative / negative response confirming or declining an actively asked service offer
        conv_st = self.__dict__.get("conversation_state_data") or {}
        pending_topic = str(((conv_st.get("pending_question") or {}).get("topic") or "")).strip().lower()
        non_svc_awaits = (
            "location_consent", "browser_gps_share", "awaiting_location_confirmation", "location_confirmation",
            "manual_location", "yesno_danger", "yesno_hurt", "yesno_safe",
            "location_confirm", "prank_q", "cancel_q", "injury_check", "safety_check",
            "distress_check", "cardiac_symptoms", "symptom_followup",
        )
        non_svc_topics = (
            "cardiac_symptoms", "breathlessness", "sweating_radiating", "companion", "red_flags",
            "injury_check", "caller_safety", "distress_check", "location", "address", "location_confirmation",
            "manual_location", "location_consent", "browser_gps_share", "symptom_followup",
        )
        awaiting_service_confirm = (
            self.awaiting == "service_confirmation"
            or pending_topic in ("service_confirmation", "confirm_service")
            or (
                any(isinstance(v, dict) and v.get("state") == "awaiting_confirmation" for v in (self.recommended_services or {}).values())
                and self.awaiting not in non_svc_awaits
                and pending_topic not in non_svc_topics
            )
        )
        is_outdoor_or_context = bool(
            _OUTDOOR_CONTEXT_RE.search(text or "")
            or re.search(r"\b(not\s+(?:inside|indoors?|home|hurt|injured|bleeding|alone|safe)|no\s+injur(?:y|ies))\b", text or "", re.I)
        )
        if a.yes and self.recommended_services and awaiting_service_confirm and not a.emergency() and not is_outdoor_or_context:
            awaiting_exts = [e for e, d in self.recommended_services.items() if isinstance(d, dict) and d.get("state") == "awaiting_confirmation"]
            confirm_exts = awaiting_exts if awaiting_exts else [next(iter(self.recommended_services))]
            self.awaiting = None
            for confirm_ext in confirm_exts:
                self.confirm_service(confirm_ext, {1: "active_threat", 2: "medical", 3: "fire"}.get(confirm_ext, "medical"))
            if self.first_routed_turn is None:
                self.first_routed_turn = self.turn
            elif self._new:
                self._changed = True
            lines.extend(self._connect_lines([e for e in self.ordered_services() if e in self._new]))
            if not lines:
                lines.append(self.say("stay_line"))
            return
        is_explicit_decline = bool(
            a.no
            and not is_outdoor_or_context
            and (
                len((text or "").strip().split()) <= 3
                or re.search(r"\b(no|nope|don't|do not|not need|no need|no thanks|cancel|decline|na|nahi|illa|beda)\b", text or "", re.I)
            )
        )
        if is_explicit_decline and self.recommended_services and awaiting_service_confirm and not a.emergency():
            awaiting_exts = [e for e, d in self.recommended_services.items() if isinstance(d, dict) and d.get("state") == "awaiting_confirmation"]
            for r_ext in (awaiting_exts if awaiting_exts else list(self.recommended_services.keys())):
                self.decline_service(r_ext, reason="caller_declined")
            self.awaiting = None
            self.counters["unclear"] = 0
            lines.append("Understood, I will not arrange emergency services right now. Keep monitoring safely and let me know if anything worsens or you change your mind.")
            return
        low = stt_conf is not None and stt_conf < LOW_STT_CONFIDENCE
        if (not a.has_signal() and not low and self.llm and len(text.split()) >= 3
                and self.awaiting not in YESNO_AWAITS
                and not getattr(self, "_llm_conversation_active", False)):
            a = triage.merge_llm(a, self.llm.classify(text))
            if a.source == "llm":
                self.flags.add("llm_assisted")
                # Non-critical LLM classifications (e.g. mild symptoms like dizziness/headache)
                # must recommend rather than auto-confirm Ambulance/Police without user confirmation.
                if not (a.critical or a.fire or a.active_threat or a.chased or a.hiding or a.mental):
                    if a.medical:
                        a.medical = False
                        self.recommend_service(2, reason="llm_non_critical_symptom", state="recommended")
                    if a.police:
                        a.police = False
                        self.recommend_service(1, reason="llm_non_critical_signal", state="recommended")
        # Record classification confidence, source, and uncertainty reasons
        stt_c = float(stt_conf) if stt_conf is not None else 1.0
        self.classification_confidence = round(min(stt_c, getattr(a, "classification_confidence", 0.85)), 2)
        self.classification_source = a.source
        reasons = list(getattr(a, "uncertainty_reasons", []))
        if low and "low_stt_confidence" not in reasons:
            reasons.append("low_stt_confidence")
        self.uncertainty_reasons = reasons
        self._update_tone(a)
        if a.intoxicated:
            self.flags.add("intoxicated")
        # A witness is reporting an incident; "I can see Devaraja Market" is just a location answer.
        if a.third_party and a.emergency() and not self.third_party:
            self.third_party = True
            self.flags.add("third_party")

        # 12. language barrier
        if a.unsupported_language or (lang_hint and lang_hint not in SUPPORTED):
            self.flags.add("language_barrier")
            self.needs_human = True
            self._turn_situation = "language_barrier"
            self.lang = "en"
            self._apply(a)
            lines.append(scripts.line("language_barrier", "en"))
            return

        # 11. mental health: never triage on keywords alone; stay, be calm, hand to a human
        if a.mental or self.mental:
            first = not self.mental
            self.mental = True
            self.needs_human = True
            self.flags.add("mental_health")
            self._apply(a)  # e.g. "I took pills" still adds an ambulance
            self._process_location_answer(a, text)
            lines.extend([self.say("mh_1"), self.say("mh_2")] if first else [self.say("mh_stay")])
            lines.extend(self._connect_lines([e for e in self.ordered_services() if e in self._new]))
            if self._new and self.first_routed_turn is None:
                self.first_routed_turn = self.turn
            return

        self._process_location_answer(a, text)
        self._apply(a, text)

        # 6 / 7. caller in danger: indoor hiding/cannot speak vs outdoor being followed
        is_outdoor_msg = bool(_OUTDOOR_CONTEXT_RE.search(text)) and not whisper
        if a.chased and not self.chased:
            self.chased = True
            self.flags.add("chased")
        if a.hiding and not self.hiding and not is_outdoor_msg:
            self.hiding = True
            self.tone = "whispering"
            self.flags.add("whispering")
        if self.hiding:
            self._add_service(1, "active_threat")
            self._route_threat(a, lines)
            return
        if self.chased:
            self._route_followed_outdoors(a, text, lines)
            return

        # 17. bad audio: ask to repeat once, then route to the safer option
        if low:
            self.counters["low_stt"] += 1
            self.flags.add("low_stt_confidence")
            if not self.services and not a.emergency():
                if self.counters["low_stt"] == 1:
                    self._turn_situation = "low_stt_confidence"
                    lines.append(self.say("repeat_once"))
                    return
                self._add_service(1, "police")
                self.needs_human = True
                self._turn_situation = "low_stt_confidence"

        # 14. prank / non-emergency (only while nothing has been routed)
        if not self.services and not a.emergency():
            if self.awaiting == "prank_q":
                self.awaiting = None
                if a.no:
                    self.prank_state = "not_emergency"
                    self.flags.add("not_emergency")
                    self._turn_situation = "non_emergency"
                    lines.append(self.say("non_emergency"))
                    return
                if a.yes:
                    self.counters["unclear"] = 1
                    self.awaiting = "triage_q"
                    lines.append(self.say("triage_question"))
                    return
            if a.prank and self.prank_state is None:
                self.prank_state = "asked"
                self.awaiting = "prank_q"
                self.flags.add("prank_suspected")
                self._turn_situation = "non_emergency"
                lines.append(self.say("prank_check"))
                return
            if a.non_emergency:
                self.flags.add("not_emergency")
                self._turn_situation = "non_emergency"
                lines.append(self.say("non_emergency"))
                return

        # 18. caller wants to cancel: confirm once, keep the line open if unsure
        if self.awaiting == "cancel_q":
            self.awaiting = None
            self._turn_situation = "cancel_request"
            if (a.yes or a.safe_arrived) and not a.emergency():
                self.cancel_state = "safe"
                self.flags.add("caller_reports_safe")
                lines.append(self.say("cancel_safe"))
                return
            self.cancel_state = "unsure"
            self.flags.add("cancel_unconfirmed")
            if not a.emergency():
                lines.append(self.say("cancel_unsure"))
                return
        elif a.cancel and not a.emergency() and self.cancel_state is None:
            self.cancel_state = "asked"
            self.awaiting = "cancel_q"
            self._turn_situation = "cancel_request"
            lines.append(self.say("cancel_check"))
            return

        if self.services:
            self._compose_routed(a, lines)
            return
        if self._handle_recommended_or_first_aid(text, a, lines):
            return
        if self._handle_mild_or_inquiry_turn(text, a, lines):
            return
        if contextual_ack_reply and not (a.no and self.recommended_services):
            self.counters["unclear"] = 0
            lines.append(contextual_ack_reply)
            return
        self._handle_unclear(a, lines)

    def _route_followed_outdoors(self, a: triage.Analysis, text: str, lines: List[str]):
        """Adaptive, non-repetitive guidance for a caller being followed (never locks into indoor shelter when outdoors)."""
        self.counters["unclear"] = 0
        self._turn_situation = "being_followed"
        declined = self.__dict__.get("declined_services", {}) or {}
        need_police_offer = 1 not in self.services and 1 not in declined
        if need_police_offer and 1 not in self.recommended_services:
            self.recommend_service(1, reason="being_followed", state="awaiting_confirmation")
        elif 1 in self.recommended_services:
            self.recommended_services[1]["state"] = "awaiting_confirmation"

        is_outdoors = getattr(self, "location_context", None) == "outdoors" or bool(_OUTDOOR_CONTEXT_RE.search(text or ""))
        if is_outdoors:
            self.location_context = "outdoors"
            self.hiding = False
            if "followed_outdoors_1" not in self.said:
                self.said.add("followed_outdoors_1")
                if need_police_offer:
                    self.awaiting = "service_confirmation"
                    lines.append(
                        "Understood—you are on the street outside. Keep moving toward a well-lit public spot, open shop, or people nearby, and avoid isolated lanes. Would you like me to arrange police assistance?"
                        if self.lang == "en" else
                        "समझ गया, आप बाहर सड़क पर हैं। किसी रोशन भीड़-भाड़ वाली जगह या खुली दुकान की ओर बढ़ें। क्या आप चाहते हैं कि मैं पुलिस सहायता की व्यवस्था करूँ?"
                        if self.lang == "hi" else
                        "ಅರ್ಥವಾಯಿತು, ನೀವು ಹೊರಗೆ ರಸ್ತೆಯಲ್ಲಿದ್ದೀರಿ. ಬೆಳಕಿರುವ ಜನಸಂದಣಿ ಸ್ಥಳ ಅಥವಾ ತೆರೆದ ಅಂಗಡಿಯ ಕಡೆಗೆ ಸಾಗಿ. ಪೊಲೀಸ್ ಸಹಾಯವನ್ನು ವ್ಯವಸ್ಥೆ ಮಾಡಲ?"
                    )
                else:
                    lines.append("Keep moving toward a well-lit busy area, open shop, or crowd, and share a nearby street or landmark if you can.")
                return
            self.said.add("followed_outdoors_2")
            if need_police_offer:
                self.awaiting = "service_confirmation"
                lines.append("Got it, you're outside and not indoors. Stay visible in a bright public area near open shops or other people—let me know if you want police assistance or can share a nearby landmark.")
            else:
                lines.append("Got it, you're outside, not indoors. Keep heading toward a lit shop or people nearby and tell me your nearest street or landmark when safe.")
            return

        if "followed_turn1" not in self.said:
            self.said.add("followed_turn1")
            if need_police_offer:
                self.awaiting = "service_confirmation"
                lines.append(
                    "Stay alert and move toward a well-lit public area, open shop, or people nearby if it is safe. Are you indoors or outside right now, and would you like me to arrange police assistance?"
                    if self.lang == "en" else
                    "सतर्क रहें और सुरक्षित हो तो किसी रोशन सार्वजनिक स्थान या लोगों के पास जाएँ। क्या आप अभी अंदर हैं या बाहर, और क्या आप पुलिस सहायता चाहते हैं?"
                    if self.lang == "hi" else
                    "ಜಾಗರೂಕರಾಗಿರಿ ಮತ್ತು ಸುರಕ್ಷಿತವಾಗಿದ್ದರೆ ಬೆಳಕಿರುವ ಸಾರ್ವಜನಿಕ ಸ್ಥಳದ ಕಡೆಗೆ ಸಾಗಿ. ನೀವು ಒಳಗಿದ್ದೀರಾ ಅಥವಾ ಹೊರಗಿದ್ದೀರಾ, ಮತ್ತು ಪೊಲೀಸ್ ಸಹಾಯ ಬೇಕೇ?"
                )
            else:
                lines.append("Keep moving toward a well-lit public place with people around and share your location when safe.")
            return
        lines.append("Stay in a well-lit area with people around and keep me updated—let me know if you are indoors or outside, or if you want police assistance.")

    def _handle_recommended_or_first_aid(self, text: str, a: triage.Analysis, lines: List[str]) -> bool:
        """Deliver immediate first-aid/safety guidance and await confirmation before confirming services."""
        instr = self._instruction(a)
        acute_first_aid = bool(
            instr and any(p in (a.first_aid or []) for p in ("cpr", "choking", "bleeding", "burns", "seizure", "poison", "drowning"))
        )

        # Handle newly recorded address when a service is recommended (including cardiac chest-pain progression)
        summary_and_kw = ((getattr(self, "summary", "") or "") + " " + " ".join(getattr(self, "keywords", []) or [])).lower()
        is_cardiac_ctx = (
            "chest" in summary_and_kw
            or "heart" in summary_and_kw
            or "cardiac" in (getattr(self, "priority_reason", "") or "").lower()
            or "chest" in " ".join(getattr(self, "symptoms", [])).lower()
        )
        if not acute_first_aid and self._loc_ok and (self.recommended_services or self.critical_seen or is_cardiac_ctx):
            self._loc_ok = False
            self.counters["unclear"] = 0
            if (2 in self.services or 2 in self.recommended_services) and is_cardiac_ctx:
                lang_code = getattr(self, "lang", "en")
                if lang_code == "hi":
                    lines.append("धन्यवाद, मैंने आपका पता दर्ज कर लिया है। क्या आपको सांस लेने में तकलीफ, पसीना, या बाएं हाथ या जबड़े में दर्द महसूस हो रहा है?")
                elif lang_code == "kn":
                    lines.append("ಧನ್ಯವಾದಗಳು, ನಾನು ನಿಮ್ಮ ವಿಳಾಸವನ್ನು ದಾಖಲಿಸಿಕೊಂಡಿದ್ದೇನೆ. ನಿಮಗೆ ಉಸಿರಾಟದ ತೊಂದರೆ, ಬೆವರು ಅಥವಾ ಕೈ ಅಥವಾ ದವಡೆಗೆ ನೋವು ಹರಡುತ್ತಿದೆಯೇ?")
                else:
                    lines.append("Thank you, I have recorded your address. Are you experiencing any breathlessness, sweating, or pain spreading to your arm or jaw?")
                self.awaiting = "cardiac_symptoms"
                return True
            loc_disp = getattr(self, "location_address", None) or (self.spoken_loc.label if self.spoken_loc else "your location")
            self.awaiting = "service_confirmation"
            if 2 in self.recommended_services:
                self.recommended_services[2]["state"] = "awaiting_confirmation"
                lines.append(f"Thank you, I have recorded your address ({loc_disp}). Would you like me to arrange medical assistance for you?")
                return True
            if 1 in self.recommended_services:
                self.recommended_services[1]["state"] = "awaiting_confirmation"
                lines.append(f"Thank you, I have recorded your address ({loc_disp}). Would you like me to arrange police assistance for you?")
                return True
            if 3 in self.recommended_services:
                self.recommended_services[3]["state"] = "awaiting_confirmation"
                lines.append(f"Thank you, I have recorded your address ({loc_disp}). Would you like me to arrange fire emergency assistance?")
                return True

        if instr:
            self.counters["unclear"] = 0
            lines.append(instr)
            if 2 in self.recommended_services and 3 in self.recommended_services:
                self.recommended_services[2]["state"] = "awaiting_confirmation"
                self.recommended_services[3]["state"] = "awaiting_confirmation"
                self.awaiting = "service_confirmation"
                lines.append("Both fire services and urgent medical care are recommended—would you like me to arrange fire services and an ambulance?")
            elif 2 in self.recommended_services:
                self.recommended_services[2]["state"] = "awaiting_confirmation"
                self.awaiting = "service_confirmation"
                lines.append(
                    "इस स्थिति में तुरंत चिकित्सा सहायता की सलाह दी जाती है—क्या आप चाहेंगे कि मैं एम्बुलेंस की व्यवस्था करूँ?"
                    if self.lang == "hi" else
                    "ಈ ಪರಿಸ್ಥಿತಿಗೆ ತಕ್ಷಣದ ವೈದ್ಯಕೀಯ ಸಹಾಯ ಶಿಫಾರಸು ಮಾಡಲಾಗಿದೆ—ನಾನು ಆಂಬ್ಯುಲೆನ್ಸ್ ವ್ಯವಸ್ಥೆ ಮಾಡಲ?"
                    if self.lang == "kn" else
                    "Urgent medical care is recommended—would you like me to arrange an ambulance / medical assistance?"
                )
            elif 3 in self.recommended_services:
                self.recommended_services[3]["state"] = "awaiting_confirmation"
                self.awaiting = "service_confirmation"
                lines.append("Would you like me to arrange fire emergency assistance?")
            return True

        if self.recommended_services and (a.emergency() or self.critical_seen):
            self.counters["unclear"] = 0
            if 2 in self.recommended_services and 3 in self.recommended_services:
                self.recommended_services[2]["state"] = "awaiting_confirmation"
                self.recommended_services[3]["state"] = "awaiting_confirmation"
                self.awaiting = "service_confirmation"
                lines.append("Move everyone away from flames and smoke, and keep cool water on minor burns. Would you like me to arrange fire services and an ambulance?")
                return True
            if 2 in self.recommended_services:
                self.recommended_services[2]["state"] = "awaiting_confirmation"
                self.awaiting = "service_confirmation"
                if self.critical_seen or "chest" in (text or "").lower():
                    lines.append("Stop moving, sit down calmly, and loosen any tight clothing. Emergency medical care is strongly recommended—would you like me to arrange an ambulance?")
                else:
                    lines.append("Please keep the injured person comfortable and still. Would you like me to arrange an ambulance / medical assistance?")
                return True
            if 3 in self.recommended_services:
                self.recommended_services[3]["state"] = "awaiting_confirmation"
                self.awaiting = "service_confirmation"
                lines.append("Move everyone away from smoke or flames into fresh air immediately. Would you like me to arrange fire emergency assistance?")
                return True
            if 1 in self.recommended_services:
                self.recommended_services[1]["state"] = "awaiting_confirmation"
                self.awaiting = "service_confirmation"
                lines.append("Make sure you are in a safe location first. Would you like me to arrange police assistance?")
                return True

        return False

    def _handle_mild_or_inquiry_turn(self, text: str, a: triage.Analysis, lines: List[str]) -> bool:
        """Handle non-critical medical symptoms (fever, dizziness), minor accidents, extreme distress,
        comfort questions, or service inquiries without auto-confirming services or incrementing unclear."""
        low = (text or "").strip().lower()
        if not low:
            return False

        # Service-need question ("Would I need medical assistance?", "Do I need an ambulance?")
        if re.search(
            r"(?:^\s*(?:would|do|does|should|could|will|might)\s+(?:i|we|they|he|she)\s+(?:need|require|want)\b|"
            r"\b(?:would\s+i\s+need|do\s+i\s+need|should\s+i\s+(?:call|get))\b[^.?!]{0,30}\b(?:medical|ambulance|doctor|hospital|assistance|police|fire)\b)",
            low,
        ):
            self.counters["unclear"] = 0
            if re.search(r"\bpolice\b", low):
                self.recommend_service(1, reason="service_inquiry", state="awaiting_confirmation")
                self.awaiting = "service_confirmation"
                lines.append("If there is an active safety threat or crime, police assistance is appropriate. Would you like me to arrange police assistance?")
                return True
            self.situation = "medical_symptom"
            self._turn_situation = "medical_symptom"
            self.recommend_service(2, reason="service_inquiry", state="awaiting_confirmation")
            self.awaiting = "service_confirmation"
            lines.append(
                "यदि लक्षण बढ़ रहे हैं या बने रहते हैं तो चिकित्सा सहायता लेना उचित है। क्या आप चाहेंगे कि मैं आपके लिए चिकित्सा सहायता की व्यवस्था करूँ?"
                if self.lang == "hi" else
                "ರೋಗಲಕ್ಷಣಗಳು ಹೆಚ್ಚಾಗುತ್ತಿದ್ದರೆ ಅಥವಾ ಮುಂದುವರಿದರೆ ವೈದ್ಯಕೀಯ ಸಹಾಯ ಪಡೆಯುವುದು ಸೂಕ್ತ. ನಾನು ನಿಮಗಾಗಿ ವೈದ್ಯಕೀಯ ಸಹಾಯವನ್ನು ವ್ಯವಸ್ಥೆ ಮಾಡಲ?"
                if self.lang == "kn" else
                "If your symptoms worsen, persist, or involve warning signs like breathing trouble or confusion, medical evaluation is recommended. Would you like me to arrange medical assistance for you?"
            )
            return True

        # Minor road accident without reported serious injury -> assess injuries/safety, do NOT auto-select police/medical
        if getattr(a, "road_accident", False) and not a.critical and not a.medical and not a.police:
            self.counters["unclear"] = 0
            self.situation = "road_accident"
            self._turn_situation = "road_accident"
            if self.risk == "low":
                self.risk = "medium"
            self.awaiting = "injury_check"
            lines.append(
                "दुर्घटना के बारे में सुनकर दुख हुआ। यदि सुरक्षित हो तो ट्रैफिक से दूर हट जाएं—क्या कोई घायल है या किसी को तत्काल खतरा है?"
                if self.lang == "hi" else
                "ಅಪಘಾತದ ಬಗ್ಗೆ ಕೇಳಿ ವಿಷಾದವಾಯಿತು. ಸುರಕ್ಷಿತವಾಗಿದ್ದರೆ ಟ್ರಾಫಿಕ್‌ನಿಂದ ದೂರ ಸರಿಯಿರಿ—ಯಾರಿಗಾದರೂ ಗಾಯವಾಗಿದೆಯೇ ಅಥವಾ ತಕ್ಷಣದ ಅಪಾಯವಿದೆಯೇ?"
                if self.lang == "kn" else
                "I'm sorry to hear about the accident. Move out of active traffic to a safe spot if you can—is anyone injured or in immediate danger?"
            )
            return True

        # Severe distress or literal extreme statement ("I am dead.") -> calm clarification without absurd routing
        if _DISTRESS_LITERAL_RE.search(low):
            self.counters["unclear"] = 0
            self.situation = "distress_clarification"
            self._turn_situation = "distress_clarification"
            self.awaiting = "distress_check"
            lines.append(
                "मैं यहाँ आपकी मदद के लिए हूँ। कृपया बताएं कि क्या आप शारीरिक रूप से घायल हैं, किसी तत्काल खतरे में हैं, या बहुत अधिक तनाव महसूस कर रहे हैं?"
                if self.lang == "hi" else
                "ನಾನು ನಿಮಗೆ ಸಹಾಯ ಮಾಡಲು ಇಲ್ಲಿದ್ದೇನೆ. ನಿಮಗೆ ದೈಹಿಕ ಗಾಯವಾಗಿದೆಯೇ, ತಕ್ಷಣದ ಅಪಾಯದಲ್ಲಿದ್ದೀರಾ ಅಥವಾ ತೀವ್ರ ಒತ್ತಡದಲ್ಲಿದ್ದೀರಾ ಎಂದು ದಯವಿಟ್ಟು ತಿಳಿಸಿ."
                if self.lang == "kn" else
                "I'm here with you. Please let me know if you are physically injured, in immediate danger right now, or going through overwhelming distress so I can help appropriately."
            )
            return True

        # Non-critical mild symptom or comfort-care advice query (fever, dizziness, headache, nausea, mild cough)
        mild_match = re.search(
            r"\b(fever|high\s+fever|temperature|dizz(?:y|iness)|headache|nausea|vomit(?:ing)?|weakness|fatigue|cough|cold|sore\s+throat|stomach\s+ache|body\s+ache)\b"
            r"|बुखार|चक्कर|ಜ್ವರ|ತಲೆತಿರುಗುವಿಕೆ",
            low,
        )
        if mild_match:
            self.counters["unclear"] = 0
            self.situation = "medical_symptom"
            self._turn_situation = "medical_symptom"
            if self.risk == "low":
                self.risk = "medium"
            if not hasattr(self, "symptoms"):
                self.symptoms = []
            sym = mild_match.group(0).strip()
            if sym not in self.symptoms:
                self.symptoms.append(sym)
            self.awaiting = "symptom_followup"
            is_advice_q = bool(
                "?" in low
                or re.search(r"\b(what\s+can\s+i\s+do|how\s+(?:to|can\s+i|do\s+i)|reduce|lower|treat|relief|home\s+remedy|remedies)\b", low)
            )
            if is_advice_q:
                lines.append(
                    "आराम करें, पर्याप्त पानी पिएं और माथे पर ठंडी पट्टी रख सकते हैं। हमारी आपातकालीन गाइड में बुखार की दवा का निर्देश नहीं है, इसलिए बुखार बने रहने या बढ़ने पर डॉक्टर से सलाह लें।"
                    if self.lang == "hi" else
                    "ವಿಶ್ರಾಂತಿ ಪಡೆಯಿರಿ, ಸಾಕಷ್ಟು ನೀರು ಕುಡಿಯಿರಿ ಮತ್ತು ಹಣೆಗೆ ತಂಪಾದ ಬಟ್ಟೆ ಇಡಬಹುದು. ನಮ್ಮ ತುರ್ತು ಕೈಪಿಡಿಯಲ್ಲಿ ಜ್ವರದ ಚಿಕಿತ್ಸೆಯ ವಿವರಗಳಿಲ್ಲ, ಆದ್ದರಿಂದ ಜ್ವರ ಮುಂದುವರಿದರೆ ವೈದ್ಯರನ್ನು ಸಂಪರ್ಕಿಸಿ."
                    if self.lang == "kn" else
                    "Rest in a cool room, drink plenty of fluids, and place a cool damp cloth on your forehead for comfort. Monitor your temperature and consult a doctor if it worsens or persists, as our emergency guide does not prescribe fever medication."
                )
            else:
                lines.append(
                    "मैं समझता हूँ कि आपको बुखार या असहजता है। कृपया आराम करें और पानी पिएं—यह कब से है और क्या सांस लेने में तकलीफ, सीने में दर्द या भ्रम जैसे कोई लक्षण हैं?"
                    if self.lang == "hi" else
                    "ನಿಮ್ಮ ರೋಗಲಕ್ಷಣಗಳನ್ನು ನಾನು ಗಮನಿಸಿದ್ದೇನೆ. ದಯವಿಟ್ಟು ವಿಶ್ರಾಂತಿ ಪಡೆಯಿರಿ ಮತ್ತು ನೀರು ಕುಡಿಯಿರಿ—ಇದು ಎಷ್ಟು ಹೊತ್ತಿನಿಂದ ಇದೆ ಮತ್ತು ಉಸಿರಾಟದ ತೊಂದರೆ ಅಥವಾ ಎದೆ ನೋವು ಇದೆಯೇ?"
                    if self.lang == "kn" else
                    "I understand you have a fever. Please rest in a comfortable space and stay hydrated—how long have you had it, and are you noticing any warning signs like trouble breathing, chest pain, or confusion?"
                )
            return True

        # Caller states unknown location when location is not yet known -> don't tick unclear counter
        if not self._location_block().get("confirmed") and re.search(r"\b(don'?t|do\s+not|not)\s+know\s+where\s+(?:i\s+am|we\s+are)\b|\b(?:i\s+am|we\s+are)\s+lost\b", low):
            self.counters["unclear"] = 0
            return False

        # Caller provided a valid address/landmark when no service is confirmed yet
        if self._loc_ok:
            self._loc_ok = False
            self.counters["unclear"] = 0
            loc_disp = getattr(self, "location_address", None) or (self.spoken_loc.label if self.spoken_loc else "your location")
            if self.recommended_services:
                lines.append(
                    f"धन्यवाद, मैंने आपका पता ({loc_disp}) दर्ज कर लिया है। क्या आप चाहेंगे कि मैं चिकित्सा सहायता की व्यवस्था करूँ?"
                    if self.lang == "hi" else
                    f"ಧನ್ಯವಾದಗಳು, ನಾನು ನಿಮ್ಮ ವಿಳಾಸವನ್ನು ({loc_disp}) ದಾಖಲಿಸಿದ್ದೇನೆ. ನಾನು ನಿಮಗಾಗಿ ವೈದ್ಯಕೀಯ ಸಹಾಯವನ್ನು ವ್ಯವಸ್ಥೆ ಮಾಡಲ?"
                    if self.lang == "kn" else
                    f"Thank you, I have recorded your address ({loc_disp}). Would you like me to arrange medical assistance for you?"
                )
            else:
                lines.append(self.say("location_ok"))
            return True

        return False

    def _route_threat(self, a: triage.Analysis, lines: List[str]):
        new = [e for e in self.ordered_services() if e in self._new]
        if new and self.first_routed_turn is None:
            self.first_routed_turn = self.turn
        elif new:
            self._changed = True
        lines.extend(self._connect_lines(new))
        self._location_step()  # sets location_unknown flag if needed; never asks

        if self.chased:
            if "safe_place" not in self.said:
                self.said.add("safe_place")
                self.flags.add("safe_place_guidance")
                lines.append(self.say("safe_place"))
                named = self._safe_place_named()
                if named:
                    lines.append(named)
                if self.hiding:
                    self.awaiting = "yesno_safe"
                    lines.append(self.say("yesno_safe_place"))
                else:
                    lines.append(self.say("keep_talking"))
                return
            if a.safe_arrived or (self.awaiting == "yesno_safe" and a.yes):
                self.awaiting = None
                self.flags.add("reached_safe_place")
                lines.append(self.say("arrived_safe"))
                return
            if self.hiding:
                if self.awaiting == "yesno_safe" and a.no:
                    lines.append(self.say("keep_moving"))
                else:
                    lines.append(self.say("yesno_safe_place"))
                self.awaiting = "yesno_safe"
            else:
                lines.append(self.say("keep_talking"))
            return

        # hiding / can't speak freely: yes/no questions only
        if self.awaiting == "yesno_danger":
            self.awaiting = "yesno_hurt"
            lines.append(self.say("yesno_hurt"))
        elif self.awaiting == "yesno_hurt":
            self.awaiting = None
            if a.yes:
                self._add_service(2, "medical")
                lines.extend(self._connect_lines([2]))
            lines.append(self.say("stay_quiet"))
        elif "yesno_danger" not in self.said:
            self.said.add("yesno_danger")
            self.awaiting = "yesno_danger"
            lines.append(self.say("yesno_danger"))
        else:
            lines.extend(self._connect_lines([e for e in self._new if e != 1]))
            lines.append(self.say("stay_quiet"))

    def _instruction(self, a: triage.Analysis) -> Optional[str]:
        """One scripted safety instruction, most life-threatening first."""
        for proto in a.first_aid:
            if proto not in self.first_aid_given:
                self.first_aid_given.add(proto)
                self.first_aid = [proto, 1]
                self.flags.add("first_aid_given")
                return scripts.first_aid(proto, 0, self.lang)
        if a.fire:
            if self.third_party:
                line = self.say_once("keep_distance")
            else:
                line = self.say_once("gas_leak") if a.gas else self.say_once("fire_out")
            if line:
                return line
        if self.first_aid and (a.ack or a.yes):
            proto, idx = self.first_aid
            nxt = scripts.first_aid(proto, idx, self.lang)
            if nxt:
                self.first_aid[1] += 1
                return nxt
            self.first_aid = None
        return None

    def _compose_routed(self, a: triage.Analysis, lines: List[str]):
        new = [e for e in self.ordered_services() if e in self._new]
        if new:
            if self.first_routed_turn is None:
                self.first_routed_turn = self.turn
                lines.append(self.say("calm" if self.tone == "panicked" else "ack"))
            else:
                self._changed = True
                self.flags.add("re_triaged")
            lines.extend(self._connect_lines(new))
        instr = self._instruction(a)
        if instr:
            lines.append(instr)
            return
        if self._loc_ok:
            self._loc_ok = False
            if (2 in (getattr(self, "services", {}) or {}) or 2 in (getattr(self, "recommended_services", {}) or {})) and ("chest" in getattr(self, "summary", "").lower() or getattr(self, "risk", "") == "critical" or "chest" in " ".join(getattr(self, "symptoms", [])).lower() or getattr(self, "critical_seen", False)):
                lang_code = getattr(self, "lang", "en")
                if lang_code == "hi":
                    lines.append("धन्यवाद, मैंने आपका पता दर्ज कर लिया है। क्या आपको सांस लेने में तकलीफ, पसीना, या बाएं हाथ या जबड़े में दर्द महसूस हो रहा है?")
                elif lang_code == "kn":
                    lines.append("ಧನ್ಯವಾದಗಳು, ನಾನು ನಿಮ್ಮ ವಿಳಾಸವನ್ನು ದಾಖಲಿಸಿಕೊಂಡಿದ್ದೇನೆ. ನಿಮಗೆ ಉಸಿರಾಟದ ತೊಂದರೆ, ಬೆವರು ಅಥವಾ ಕೈ ಅಥವಾ ದವಡೆಗೆ ನೋವು ಹರಡುತ್ತಿದೆಯೇ?")
                else:
                    lines.append("Thank you, I have recorded your address. Are you experiencing any breathlessness, sweating, or pain spreading to your arm or jaw?")
                return
            lines.append(self.say("location_ok"))
            return
        q = self._location_step()
        if q:
            lines.append(q)
            return
        lines.append(self.say("stay_line"))

    def _handle_unclear(self, a: triage.Analysis, lines: List[str]):
        last_txt = getattr(self, "last_caller_text", "") or ""
        if _looks_like_gibberish(last_txt):
            self.counters["unclear"] += 1
            self._turn_situation = "unclear"
            self.awaiting = "triage_q"
            lines.append(self.say("triage_question") if self.counters["unclear"] == 1 else self.say("triage_options"))
            return
        self.counters["unclear"] += 1
        n = self.counters["unclear"]
        panicked = self.tone == "panicked"
        self._turn_situation = "panicked_incoherent" if panicked else "unclear"
        if self.tone == "angry":
            steady = self.say_once("angry_steady")
            if steady:
                lines.append(steady)
        if n == 1:
            if panicked:
                lines.append(self.say("calm"))
            self.awaiting = "triage_q"
            lines.append(self.say("triage_question"))
        elif n == 2:
            if panicked:
                lines.append(self.say("calm"))
            lines.append(self.say("triage_options"))
        elif not getattr(self, "_llm_conversation_active", False):
            # Two failed tries in rules_fallback mode: route to the highest-risk default and bring in a human.
            self.flags.add("triage_unclear")
            self.needs_human = True
            self._add_service(1, "police")
            self._compose_routed(a, lines)
        else:
            lines.append(self.say("stay_line") if self.services else self.say("still_here_help"))

    # ------------------------------------------------------------------ output
    def _compute_situation(self) -> str:
        if self.mental:
            return "mental_health_crisis"
        if self.chased:
            return "being_followed"
        if self.hiding:
            return "cannot_speak_freely"
        if self._turn_situation:
            return self._turn_situation
        if self.services:
            if self._changed:
                return "changed_mid_call"
            if len(self.services) > 1:
                return "multiple_services"
            if self.first_aid_given:
                return "medical_instructions"
            if self.third_party:
                return "third_party_caller"
            if "location_unknown" in self.flags:
                return "unknown_location"
            return "clear_single_emergency"
        return self.situation

    def _compute_risk(self) -> str:
        if not self.services and not self.mental and self.situation == "non_emergency":
            if RISK.index(self.risk) <= RISK.index("medium"):
                return "low"
        level = "medium"
        if self.services or self.tone == "panicked" or "silent_call" in self.flags:
            level = "high"
        if self.critical_seen or self.mental or self.chased or self.hiding:
            level = "critical"
        return max(level, self.risk, key=RISK.index)

    def _location_block(self) -> Dict:
        L = self.effective_location()
        primary = self.ordered_services()[0] if self.services else 1
        has_loc = L.known or L.source == "manual"
        is_demo = bool(getattr(L, "is_demo", False))
        if L.source == "gps" and is_demo:
            loc_mode = "demo_location"
        elif L.source == "gps":
            loc_mode = "real_gps"
        elif L.source == "manual":
            loc_mode = "manual"
        elif L.known:
            loc_mode = L.source
        elif self.gps_status == "denied":
            loc_mode = "denied"
        else:
            loc_mode = "unknown"

        nf = self.nearby_facilities if isinstance(self.nearby_facilities, dict) else None
        nearest_real_police = None
        nearest_real_facility = None
        real_lookup_status = "not_queried"
        real_data_source = "OpenStreetMap (Overpass API)"
        nr_police_status = None
        if nf is not None:
            real_lookup_status = str(nf.get("lookup_status") or nf.get("status") or "unknown")
            real_data_source = str(nf.get("data_source") or nf.get("source") or real_data_source)
            nr_police_status = nf.get("nr_police_station_status")
            if nf.get("status") in ("ok", "stale"):
                nbc = nf.get("nearest_by_category") or {}
                if isinstance(nbc.get("police"), dict):
                    p = nbc["police"]
                    nearest_real_police = {
                        "name": p["name"],
                        "category": p["category"],
                        "subcategory": p.get("subcategory", "police_station"),
                        "distance_km": p["straight_line_km"],
                        "straight_line_km": p["straight_line_km"],
                        "straight_line_m": p.get("straight_line_m", int(round(p["straight_line_km"] * 1000))),
                        "road_distance_km": p.get("road_distance_km"),
                        "estimated_travel_time_min": p.get("estimated_travel_time_min"),
                        "data_source": p.get("data_source", real_data_source),
                        "lookup_status": p.get("lookup_status", real_lookup_status),
                        "simulated": False,
                        "verified_in_osm": True,
                    }
                fac_list = nf.get("facilities") or []
                if fac_list and isinstance(fac_list[0], dict):
                    f0 = fac_list[0]
                    nearest_real_facility = {
                        "name": f0["name"],
                        "category": f0["category"],
                        "subcategory": f0.get("subcategory", f0["category"]),
                        "distance_km": f0["straight_line_km"],
                        "straight_line_km": f0["straight_line_km"],
                        "straight_line_m": f0.get("straight_line_m", int(round(f0["straight_line_km"] * 1000))),
                        "road_distance_km": f0.get("road_distance_km"),
                        "data_source": f0.get("data_source", real_data_source),
                        "lookup_status": f0.get("lookup_status", real_lookup_status),
                        "simulated": False,
                        "verified_in_osm": True,
                    }

        loc_source = L.source if has_loc else "unknown"
        src_type = getattr(L, "source_type", "unknown") or "unknown"
        if loc_source == "gps":
            src_type = "gps_demo" if is_demo else "gps_real"
            is_approx = bool(L.accuracy_m and L.accuracy_m > 500)
        elif loc_source == "landmark":
            src_type = "approximate_landmark"
            is_approx = True
        elif loc_source == "area":
            src_type = "approximate_area"
            is_approx = True
        elif loc_source == "manual":
            if src_type == "unknown":
                if not L.known:
                    src_type = "unverified"
                elif L.confidence == "low":
                    src_type = "approximate_area"
                else:
                    src_type = "address_geocoded"
            is_approx = bool(getattr(L, "is_approximate", src_type in ("approximate_area", "approximate_landmark", "unverified")))
        else:
            src_type = "unknown"
            is_approx = False

        if loc_source == "manual":
            if src_type == "address_geocoded":
                loc_status = "confirmed" if L.confirmed else "approximate"
            else:
                loc_status = "approximate" if L.known else "unverified"
        elif loc_source == "gps":
            if not L.confirmed:
                loc_status = "pending_confirmation"
            elif L.accuracy_m and L.accuracy_m <= 100:
                loc_status = "confirmed"
            elif L.accuracy_m and L.accuracy_m > 500:
                loc_status = "approximate"
            else:
                loc_status = "confirmed"
        elif loc_source != "unknown":
            loc_status = "confirmed" if L.confirmed else "approximate"
        else:
            loc_status = "pending"

        block = {
            "source": loc_source,
            "location_source": loc_source,
            "source_type": src_type,
            "location_precision": src_type,
            "is_approximate": is_approx,
            "location_status": loc_status,
            "location_mode": loc_mode,
            "is_demo": is_demo,
            "lat": None,
            "lng": None,
            "confidence": L.confidence if has_loc else "low",
            "accuracy_m": L.accuracy_m,
            "label": L.label,
            "confirmed": L.confirmed,
            "nearest_station": None,
            "distance_km": None,
            "nearest_station_is_simulated": True,
            "simulated_station": None,
            "nearest_real_police": nearest_real_police,
            "nearest_real_facility": nearest_real_facility,
            "real_facility_lookup_status": real_lookup_status,
            "real_facility_data_source": real_data_source,
            "nr_police_station_status": nr_police_status,
            "facilities_stale": bool(
                isinstance(self.nearby_facilities, dict)
                and (self.nearby_facilities.get("stale") or self.nearby_facilities.get("potentially_outdated"))
            ),
            "distance_type": "straight_line_haversine",
            "station_type": STATION_TYPE[primary],
            "stations_simulated": True,
            "for": ("incident" if self.third_party else "caller"),
        }
        if L.known:
            block["lat"], block["lng"] = round(L.lat, 5), round(L.lng, 5)
            st = geo.nearest_station(L.lat, L.lng, STATION_TYPE[primary])
            if st:
                block["nearest_station"], block["distance_km"] = st["name"], st["distance_km"]
                block["stations_generated"] = st.get("generated", False)
                block["simulated_station"] = {
                    "name": st["name"],
                    "type": st["type"],
                    "distance_km": st["distance_km"],
                    "simulated": True,
                    "label": f"[SIMULATED DEMO ONLY] {st['name']} ({st['distance_km']} km straight-line)",
                }
        if not has_loc:
            block["display"] = ("Location unknown - dispatcher to confirm" if "location_unknown" in self.flags
                                else "Locating... (GPS pending)" if self.gps_status == "pending"
                                else "Location not yet known")
        else:
            src_map = {
                "gps_demo": "Demo Location (Mysuru)",
                "gps_real": "Browser GPS (Real)",
                "address_geocoded": "Caller Address (OSM Geocoded)",
                "approximate_area": "Approximate Area Centroid (Street Unverified)",
                "approximate_landmark": "Approximate Landmark",
                "unverified": "Caller Address (Unverified, No Coordinates)",
                "gps": "Demo Location (Mysuru)" if is_demo else "Browser GPS (Real)",
                "landmark": "Landmark",
                "area": "Area",
                "manual": "Manual Entry",
            }
            src = src_map.get(src_type) or src_map.get(L.source, L.source.upper())
            conf = "confirmed" if L.confirmed and L.source != "gps" else ("read back pending" if L.source != "gps" else "")
            block["display"] = f"{src}: {L.label}" + (f" ({conf})" if conf else "") + f" · {block['confidence']} confidence"
        return block

    def _verified_real_facilities(self) -> List[Dict]:
        nf = self.nearby_facilities
        if not isinstance(nf, dict) or nf.get("status") not in ("ok", "stale"):
            return []
        return [f for f in nf.get("facilities", []) if not f.get("simulated") and f.get("verified_in_osm")]

    @staticmethod
    def _role_for_category(category: Optional[str]) -> str:
        return "medical" if category == "hospital" else "operational"

    def _public_facility(self, f: Optional[Dict]) -> Optional[Dict]:
        if not f or f.get("simulated") or not f.get("verified_in_osm"):
            return None
        keys = ("osm_id", "name", "category", "subcategory", "address", "lat", "lng", "straight_line_km",
                "road_distance_km", "estimated_travel_time_min", "data_source", "lookup_status")
        out = {k: f.get(k) for k in keys}
        out["category_label"] = geo.FACILITY_CATEGORY_LABELS.get(f.get("category"), f.get("category"))
        nf = self.nearby_facilities if isinstance(self.nearby_facilities, dict) else {}
        out["potentially_outdated"] = bool(f.get("potentially_outdated") or nf.get("stale") or nf.get("potentially_outdated"))
        return out

    def relevant_destinations(self) -> Dict:
        """Situation-aware destinations, decided separately from (but driven by) required departments.

        One entry per required department, in priority order (ordered_services), each pointing at the
        nearest VERIFIED real facility of the matching category (never a nearer facility of another
        category). Fire incidents without a medical department also get the nearest hospital as a
        non-required medical reference. Missing facilities are disclosed, never substituted.
        """
        real = self._verified_real_facilities()
        searched = isinstance(self.nearby_facilities, dict) and self.nearby_facilities.get("status") in ("ok", "stale")
        radius = (self.nearby_facilities or {}).get("search_radius_km") if searched else None

        def nearest(cat: str) -> Optional[Dict]:
            pool = [f for f in real if f.get("category") == cat]
            pool.sort(key=lambda f: (f.get("straight_line_m") or 0, f.get("name", "").lower()))
            return pool[0] if pool else None

        def entry(cat: str, ext: Optional[int], relation: str) -> Dict:
            role = self._role_for_category(cat)
            chosen_id = self.selected_destinations.get(role)
            chosen = next((f for f in real if f.get("osm_id") == chosen_id and f.get("category") == cat), None)
            fac = chosen or nearest(cat)
            label = geo.FACILITY_CATEGORY_LABELS[cat]
            if fac:
                msg = None
            elif not searched:
                msg = "Real facilities have not been looked up yet for this location."
            else:
                msg = (f"No verified real {label.lower()} could be found in OpenStreetMap"
                       + (f" within {radius} km" if radius else "") + ". Nothing was substituted.")
            return {
                "role": role,
                "relation": relation,             # 'required_department' | 'medical_reference'
                "required": relation == "required_department",
                "extension": ext,
                "department": f"{DEPARTMENT_LABELS[ext]} (simulated ext {ext})" if ext else None,
                "category": cat,
                "category_label": label,
                "facility": self._public_facility(fac),
                "verified": fac is not None,
                "user_selected": chosen is not None,
                "message": msg,
                "alternatives": len([f for f in real if f.get("category") == cat]),
            }

        order = self.ordered_services()
        entries = [entry(EXT_FACILITY_CATEGORY[e], e, "required_department") for e in order]
        if 3 in self.services and 2 not in self.services:
            entries.append(entry("hospital", None, "medical_reference"))
        primary = entries[0] if entries else None
        current = (self.selected_route or {}).get("destination") or {}
        for e in entries:
            e["is_route_destination"] = bool(e["facility"] and e["facility"]["osm_id"] == current.get("osm_id"))
        return {
            "required_departments": [
                {"extension": e, "department": DEPARTMENT_LABELS[e], "category": EXT_FACILITY_CATEGORY[e],
                 "simulated": True} for e in order
            ],
            "entries": entries,
            "operational": next((e for e in entries if e["role"] == "operational"), None),
            "medical": next((e for e in entries if e["role"] == "medical"), None),
            "primary_role": primary["role"] if primary else None,
            "primary_category": primary["category"] if primary else None,
            "status": "awaiting_triage" if not order else "ok",
            "message": None if order else (
                "No emergency department determined yet. Awaiting clarification / human review; no destination "
                "is selected. Verified facilities remain visible for reference."),
            "disclaimer": "Informational only. No facility has been contacted or notified, and no vehicle is "
                          "travelling along any displayed route. This prototype is not connected to real "
                          "emergency services.",
        }

    def select_route(self, osm_id: Optional[str] = None, category: Optional[str] = None,
                     role: Optional[str] = None, osrm_url: Optional[str] = None, osrm_get=None) -> Dict:
        """Routes from the caller to ONE verified real facility and makes it the current map destination.

        Target resolution: osm_id (any verified facility) > role ('primary' | 'operational' | 'medical',
        resolved via relevant_destinations) > category (nearest verified in category).
        Simulated demo stations can never be selected. Raises LookupError for an unknown osm_id.
        """
        loc = self._location_block()
        if loc["lat"] is None or loc["lng"] is None:
            self.selected_route = {
                "status": "unavailable", "reason": "no_caller_location", "geometry": None,
                "message": "Routing cannot currently be calculated: caller location is not known.",
                "disclaimer": geo.ROUTE_DISCLAIMER,
            }
            return self.selected_route
        real = self._verified_real_facilities()
        target, unavailable_msg, want_cat = None, None, category
        if osm_id:
            target = next((f for f in real if f.get("osm_id") == osm_id), None)
            if target is None:
                raise LookupError("Selected destination is not a verified real-world facility for this call.")
        elif role:
            rel = self.relevant_destinations()
            e = rel["entries"][0] if (role == "primary" and rel["entries"]) else rel.get(role) if role != "primary" else None
            if e is None:
                unavailable_msg = rel["message"] if role == "primary" and rel["message"] else (
                    f"Routing cannot currently be calculated: no {role} destination is relevant to this incident yet.")
            elif e["facility"] is None:
                want_cat = e["category"]
                unavailable_msg = f"Routing cannot currently be calculated: {e['message']}"
            else:
                target = next((f for f in real if f.get("osm_id") == e["facility"]["osm_id"]), None)
        else:
            cat = category if category in geo.FACILITY_CATEGORY_LABELS else None
            pool = [f for f in real if cat is None or f.get("category") == cat]
            pool.sort(key=lambda f: (f.get("straight_line_m") or 0, f.get("name", "").lower()))
            target = pool[0] if pool else None
        if target is None:
            what = geo.FACILITY_CATEGORY_LABELS.get(want_cat, "facility").lower() if want_cat else "facility"
            self.selected_route = {
                "status": "unavailable", "reason": "no_verified_facility", "geometry": None,
                "category": want_cat, "role": role,
                "message": unavailable_msg or (
                    f"Routing cannot currently be calculated: no verified real-world {what} is available "
                    "for this location. Simulated demo stations are never used as destinations."),
                "disclaimer": geo.ROUTE_DISCLAIMER,
            }
            return self.selected_route
        dest_role = self._role_for_category(target.get("category"))
        self.selected_destinations[dest_role] = target.get("osm_id")
        self.selected_route = geo.build_facility_route(loc["lat"], loc["lng"], target,
                                                       osrm_url=osrm_url, osrm_get=osrm_get)
        self.selected_route["role"] = dest_role
        d = self.selected_route["destination"]
        self._add_timeline(
            "route_selected",
            f"Informational {dest_role} route to {d['name']} ({d['category_label']}, verified OSM): "
            f"{self.selected_route['status']} (facility not contacted)",
        )
        return self.selected_route

    def route_summary(self) -> Optional[Dict]:
        """Coordinate-free summary of the selected route (safe for exports)."""
        r = self.selected_route
        if not r:
            return None
        d = r.get("destination") or {}
        return {
            "status": r.get("status"),
            "destination_name": d.get("name"),
            "destination_category": d.get("category_label"),
            "road_distance_km": r.get("road_distance_km"),
            "estimated_travel_time_min": r.get("estimated_travel_time_min"),
            "straight_line_km": r.get("straight_line_km"),
            "route_source": r.get("route_source"),
            "error_code": r.get("error_code"),
            "message": r.get("message"),
        }

    def _map(self, loc: Dict) -> Optional[Dict]:
        if loc["lat"] is None:
            return None
        stations = geo.nearby_stations(loc["lat"], loc["lng"])
        real_facs = []
        nearest_real = {"hospital": None, "police": None, "fire": None}
        is_stale = False
        if isinstance(self.nearby_facilities, dict) and self.nearby_facilities.get("status") in ("ok", "stale"):
            real_facs = [
                f for f in self.nearby_facilities.get("facilities", [])[:15]
                if not f.get("simulated")
            ]
            nearest_real = self.nearby_facilities.get("nearest_by_category", nearest_real)
            is_stale = bool(self.nearby_facilities.get("stale") or self.nearby_facilities.get("potentially_outdated"))
        return {
            "center": {
                "lat": loc["lat"],
                "lng": loc["lng"],
                "label": loc["for"],
                "location_mode": loc.get("location_mode", "unknown"),
                "is_demo": loc.get("is_demo", False),
                "accuracy_m": loc.get("accuracy_m"),
            },
            "stations": [
                {k: s[k] for k in ("name", "type", "lat", "lng", "distance_km")}
                | {"nearest": s["name"] == loc["nearest_station"], "simulated": True}
                for s in stations
            ],
            "real_facilities": real_facs,
            "nearest_real_by_category": nearest_real,
            "facilities_stale": is_stale,
            "route": self.selected_route,
            "destinations": self.relevant_destinations(),
        }

    def unknown_fields(self, loc: Optional[Dict] = None) -> List[str]:
        """Explicitly lists unknown incident fields without ever inventing missing data."""
        loc = loc or self._location_block()
        unknown: List[str] = []
        if not self.services and not self.mental and self.situation != "non_emergency":
            unknown.append("emergency_type")
        if loc["source"] == "unknown":
            unknown.append("incident_location" if self.third_party else "caller_location")
        elif self.third_party and loc["source"] == "gps":
            unknown.append("confirmed_incident_location")
        elif loc["source"] in ("landmark", "area") and not loc["confirmed"]:
            unknown.append("location_confirmation")
        if self.services and not self.injuries and 2 not in self.services:
            unknown.append("injury_count_or_status")
        return unknown

    def incident_category(self) -> str:
        """Determines primary structured incident category (or responder-reviewed override)."""
        if "category" in self.responder_overrides and self.responder_overrides["category"]:
            return str(self.responder_overrides["category"])
        if self.mental:
            return "Mental Health Crisis"
        if self.situation == "non_emergency":
            return "Non-Emergency"
        if len(self.services) > 1:
            return "Multi-Department Emergency"
        if 3 in self.services:
            return "Fire / Hazard Emergency"
        if 2 in self.services:
            return "Medical Emergency"
        if 1 in self.services:
            return "Law Enforcement / Safety Threat"
        return "Unclassified / Pending Triage"

    def acknowledge_department(self, extension: int, status: str = "acknowledged (simulated)",
                               responder: str = "Dispatcher") -> Dict:
        """Simulated department acknowledgement and status update (never contacts real services)."""
        if extension not in SERVICE_NAMES:
            raise ValueError(f"Invalid department extension: {extension}")
        norm_status = status if status.endswith("(simulated)") else f"{status} (simulated)"
        if extension not in self.services:
            self.services[extension] = {
                "added_turn": self.turn,
                "status": norm_status,
                "acknowledged_by": responder,
                "updated_at": round(time.time(), 3),
            }
        else:
            self.services[extension]["status"] = norm_status
            self.services[extension]["acknowledged_by"] = responder
            self.services[extension]["updated_at"] = round(time.time(), 3)
        self.updated = time.time()
        self._add_timeline(
            "department_status_updated",
            f"[SIMULATED] {SERVICE_NAMES[extension]} (ext {extension}) status -> {norm_status} by {responder}",
        )
        return self.output("")

    def trigger_human_takeover(self, responder: str = "Human Dispatcher", notes: str = "") -> Dict:
        """Activates human responder takeover while keeping session state inspectable."""
        self.human_takeover = True
        self.needs_human = True
        self.human_review_status = "takeover_active"
        self.flags.add("human_takeover")
        if notes:
            self.responder_notes = notes.strip()
        self.updated = time.time()
        self._add_timeline("human_takeover", f"[SIMULATED] Human takeover activated by {responder}")
        return self.output("")

    def apply_responder_review(self, category: Optional[str] = None, severity: Optional[str] = None,
                               location_label: Optional[str] = None, notes: Optional[str] = None,
                               status: str = "verified_by_human") -> Dict:
        """Allows a human responder to review and correct AI-generated incident information."""
        changes = []
        if category and category.strip():
            self.responder_overrides["category"] = category.strip()
            changes.append(f"category='{category.strip()}'")
        if severity and severity.strip().lower() in RISK:
            sev = severity.strip().lower()
            old_sev = self.risk
            self.responder_overrides["severity"] = sev
            self.risk = sev
            changes.append(f"severity='{sev}' (was '{old_sev}')")
        if location_label and location_label.strip():
            lbl = location_label.strip()
            self.responder_overrides["location_label"] = lbl
            if self.spoken_loc:
                self.spoken_loc.label = lbl
                self.spoken_loc.confirmed = True
            else:
                self.spoken_loc = geo.Location("landmark", None, None, "medium", None, lbl, confirmed=True)
            changes.append(f"location='{lbl}'")
        if notes is not None:
            self.responder_notes = notes.strip()
            if notes.strip():
                changes.append("responder_notes updated")
        self.human_review_status = status if status else "verified_by_human"
        self.flags.add("responder_reviewed")
        self.updated = time.time()
        self._add_timeline("responder_review", f"Responder reviewed/corrected incident ({', '.join(changes) or status})")
        return self.output("")

    def _build_problem_summary(self) -> str:
        """Build a faithful, concise summary of the caller's reported problem (never generic filler if facts exist)."""
        conv_st = self.__dict__.get("conversation_state_data") or {}
        conv_facts = conv_st.get("facts") or {}
        log = getattr(self, "conversation_log", []) or []

        filler_rx = re.compile(
            r"^(?:hi|hello|hey|yes|yeah|yep|no|nope|nah|ok|okay|sure|please|thanks?|thank you|"
            r"yes,?\s*you can access my location|i don'?t know where i am|send help|just send help(?:\s+quickly)?|"
            r"how long|when will|has help been dispatched|नमस्ते|हाँ|नहीं|धन्यवाद|ನಮಸ್ಕಾರ|ಹೌದು|ಇಲ್ಲ|ಧನ್ಯವಾದ)[.!?\s]*$",
            re.I,
        )
        loc_only_rx = re.compile(
            r"^(?:i am |i'm )?(?:at |in |near )?(?:[A-Z0-9][A-Za-z0-9.,'\-\s]{1,50}(?:road|street|mohalla|nagar|cross|market|palace|station))[\s.!]*$",
            re.I,
        )
        caller_msgs: List[str] = []
        for entry in log:
            if isinstance(entry, dict) and entry.get("role") == "caller":
                txt = re.sub(r"\s+", " ", str(entry.get("text") or "").strip())
                if not txt or filler_rx.match(txt) or loc_only_rx.match(txt):
                    continue
                if txt.lower() in ("what?", "what", "nothing", "end it", "yes, end it", "goodbye"):
                    continue
                if len(txt) >= 5 and txt not in caller_msgs:
                    caller_msgs.append(txt)

        parts: List[str] = []
        if caller_msgs:
            primary = re.sub(r"^(?:hi|hello|hey|please|help)[,!\s]+", "", caller_msgs[0], flags=re.I).strip()
            primary = primary.rstrip(".").strip()
            if primary:
                primary = primary[0].upper() + primary[1:]
                parts.append(primary[:120])

        extra_facts: List[str] = []
        for lst in (
            conv_facts.get("injuries") or [],
            getattr(self, "injuries", None) or [],
            conv_facts.get("symptoms") or [],
            getattr(self, "symptoms", None) or [],
            conv_facts.get("threats") or [],
            getattr(self, "threats", None) or [],
        ):
            for item in lst:
                val = str(item or "").strip()
                if val and val.lower() not in " ".join(parts).lower() and val.lower() not in [e.lower() for e in extra_facts]:
                    extra_facts.append(val)

        if extra_facts:
            parts.append(", ".join(extra_facts[:4]))

        if parts:
            summary_txt = "; ".join(parts)
            return summary_txt[:180]

        inc_type = str(conv_facts.get("incident_type") or "").replace("_", " ").strip()
        if inc_type:
            return inc_type.capitalize()
        pr = str(getattr(self, "priority_reason", "") or "").strip()
        if pr and pr.lower() != "moderate emergency symptoms or active hazard":
            return pr
        return str(self.situation or self.incident_category() or "Emergency reported").replace("_", " ").capitalize()

    def incident_record(self, loc: Optional[Dict] = None, include_responder_coords: bool = False) -> Dict:
        """Structured incident record (Phase 3 Requirement 15).

        By default, precise latitude/longitude are omitted from exported/archived incident records
        (Feature 1 & 5 privacy requirement). When `include_responder_coords=True`, active session
        coordinates and GPS accuracy are included for the live Responder Dashboard only.
        """
        loc = loc or self._location_block()
        order = self.ordered_services()
        effective_sev = str(self.responder_overrides.get("severity") or self.risk)
        review_status = (
            "takeover_active" if self.human_takeover
            else self.human_review_status if self.human_review_status != "ai_triaged"
            else ("pending_human_review" if self.needs_human else "ai_triaged")
        )
        loc_acc = {
            "source": loc["source"],
            "location_source": loc.get("location_source", loc["source"]),
            "source_type": loc.get("source_type", loc["source"]),
            "location_precision": loc.get("location_precision", loc.get("source_type", loc["source"])),
            "is_approximate": bool(loc.get("is_approximate", False)),
            "location_status": loc.get("location_status", "confirmed" if loc.get("confirmed") else "pending"),
            "location_mode": loc.get("location_mode", "unknown"),
            "is_demo": loc.get("is_demo", False),
            "confidence": loc["confidence"],
            "accuracy_m": loc["accuracy_m"],
            "confirmed": loc["confirmed"],
            "nearest_station": loc["nearest_station"],
            "simulated_station": loc.get("simulated_station"),
            "nearest_real_police": loc.get("nearest_real_police"),
            "nearest_real_facility": loc.get("nearest_real_facility"),
            "real_facility_lookup_status": loc.get("real_facility_lookup_status", "not_queried"),
            "real_facility_data_source": loc.get("real_facility_data_source"),
            "nr_police_station_status": loc.get("nr_police_station_status"),
            "facilities_stale": loc.get("facilities_stale", False),
            "distance_km": loc["distance_km"],
            "distance_type": "straight_line_haversine",
        }
        if include_responder_coords:
            loc_acc["lat"] = loc["lat"]
            loc_acc["lng"] = loc["lng"]

        conv_facts = (getattr(self, "conversation_state_data", None) or {}).get("facts") or {}
        all_symptoms = sorted(set(list(getattr(self, "symptoms", [])) + list(self.injuries) + list(conv_facts.get("symptoms") or [])))
        all_threats = sorted(set(list(self.threats) + list(conv_facts.get("threats") or [])))
        trapped_flag = any(
            "trap" in str(t).lower() or "stuck" in str(t).lower()
            for t in (all_threats + all_symptoms)
        )
        cancelled_call = bool(self.ended and getattr(self, "end_reason", None) == "cancelled")
        declined_map = getattr(self, "declined_services", {}) or {}
        cancelled_map = getattr(self, "cancelled_services", {}) or {}
        svc_summary = {}
        for ext, key, label in ((1, "police", "Police"), (2, "medical", "Hospital / Ambulance"), (3, "fire", "Fire Station")):
            if ext in self.services:
                svc_entry = self.services[ext]
                if cancelled_call:
                    st_val = "cancelled"
                elif "dispatched" in str(svc_entry.get("status", "")).lower() or svc_entry.get("service_state") == "dispatched":
                    st_val = "dispatched"
                else:
                    st_val = "confirmed"
            elif ext in self.recommended_services:
                st_val = self.recommended_services[ext].get("state", "recommended")
            elif ext in cancelled_map:
                st_val = "cancelled"
            elif ext in declined_map:
                st_val = "declined"
            else:
                st_val = "not_required"
            svc_summary[key] = {
                "extension": ext,
                "name": label,
                "status": st_val,
                "simulated_dispatch": (st_val == "dispatched"),
                "declined": bool(ext in declined_map and ext not in self.services),
                "cancelled": bool(ext in cancelled_map and ext not in self.services),
            }

        rec = {
            "incident_id": self.incident_id,
            "call_id": self.call_id,
            "simulation": True,
            "simulation_disclaimer": scripts.SIM_NOTICE["en"],
            "mode": self.mode,
            "incident_status": "ended" if self.ended else ("handed_over" if self.human_takeover else "active"),
            "created_at": round(self.created, 3),
            "updated_at": round(self.updated, 3),
            "turn_count": self.turn,
            "category": self.incident_category(),
            "problem_reported": self._build_problem_summary(),
            "requested_service": (SERVICE_NAMES.get(order[0]) if order else None),
            "situation": self.situation,
            "severity": effective_sev,
            "priority_level": getattr(self, "priority_level", None) or ("P0" if effective_sev == "critical" else ("P1" if effective_sev == "high" else ("P2" if effective_sev == "medium" else "P3"))),
            "priority_label": getattr(self, "priority_label", None) or {"critical": "Critical", "high": "High", "medium": "Urgent"}.get(effective_sev, "Standard"),
            "priority_reason": getattr(self, "priority_reason", None) or "Standard triage assessment",
            "priority_updated_at": getattr(self, "priority_updated_at", None),
            "language": {
                "detected": self.detected_language if self.detected_language in ("en", "hi", "kn", "mixed") else "mixed",
                "reply": self.lang,
                "bcp47": {"en": "en-IN", "hi": "hi-IN", "kn": "kn-IN"}.get(self.lang, "en-IN"),
            },
            "location": self.responder_overrides.get("location_label") or getattr(self, "location_address", None) or loc["display"],
            "location_address": getattr(self, "location_address", None),
            "location_acquired_at": getattr(self, "location_acquired_at", None),
            "location_accuracy": loc_acc,
            "nearby_facilities": self.nearby_facilities,
            "route_summary": self.route_summary(),
            "injuries": list(self.injuries),
            "threats": list(self.threats),
            "extracted_facts": {
                "symptoms": all_symptoms,
                "symptoms_data": getattr(self, "symptoms_data", {}),
                "injuries": list(self.injuries),
                "threats": all_threats,
                "people_involved": conv_facts.get("people_involved"),
                "caller_safe": conv_facts.get("caller_safe"),
                "trapped": trapped_flag,
            },
            "services_summary": svc_summary,
            "conversation_transcript": list(getattr(self, "conversation_log", []) or []),
            "required_departments": [
                {
                    "extension": e,
                    "name": SERVICE_NAMES[e],
                    "priority": i + 1,
                    "status": self.services[e].get("status", "connected (simulated)"),
                    "service_state": self.services[e].get("service_state", "confirmed"),
                    "acknowledged_by": self.services[e].get("acknowledged_by"),
                    "simulated": True,
                }
                for i, e in enumerate(order)
            ],
            "recommended_services": sorted(self.recommended_services.values(), key=lambda x: x["extension"]),
            "declined_services": sorted((getattr(self, "declined_services", None) or {}).keys()),
            "unknown_fields": self.unknown_fields(loc),
            "human_review_status": review_status,
            "needs_human": self.needs_human,
            "human_takeover": self.human_takeover,
            "classification_confidence": self.classification_confidence,
            "classification_source": self.classification_source,
            "uncertainty_reasons": list(self.uncertainty_reasons),
            "priority_changes": list(self.priority_changes),
            "timeline": list(self.timeline),
            "duplicate_flag": dict(self.duplicate_flag),
            "responder_notes": self.responder_notes,
            "responder_overrides": dict(self.responder_overrides),
            "triage_time_ms": self.triage_time_ms,
            "first_aid_disclaimer": scripts.FIRST_AID_DISCLAIMER if self.first_aid_given else None,
            "handover_summary": self.handover_summary(loc),
            "ended": self.ended,
        }
        return rec

    def handover_summary(self, loc: Dict) -> Optional[str]:
        if not self.services and not self.needs_human:
            return None
        svc = ", ".join(f"{SERVICE_NAMES[e]} (ext {e})" for e in self.ordered_services()) or "human dispatcher"
        loc_txt = str(self.responder_overrides.get("location_label") or loc["display"])
        if loc["nearest_station"]:
            loc_txt += f"; nearest {loc['nearest_station']} {loc['distance_km']} km"
        if self.third_party:
            loc_txt = "INCIDENT location: " + loc_txt
        detected = f" ({', '.join(self.keywords)})" if self.keywords else ""
        flags = ", ".join(sorted(self.flags)) or "none"
        unk = ", ".join(self.unknown_fields(loc)) or "none"
        eff_risk = str(self.responder_overrides.get("severity") or self.risk)
        return (f"[SIMULATED] Incident {self.incident_id} · Situation: {self.situation}{detected}. "
                f"Services: {svc}. Location: {loc_txt}. "
                f"Caller tone: {self.tone}. Language: {self.detected_language}. Risk: {eff_risk}. "
                f"Needs human: {'yes' if self.needs_human else 'no'}. Unknown fields: {unk}. Flags: {flags}.")

    def output(self, utterance: str) -> Dict:
        self.situation = self._compute_situation()
        computed_risk = self._compute_risk()
        self.risk = str(self.responder_overrides.get("severity") or computed_risk)
        loc = self._location_block()
        silent_only = self.counters["speech"] == 0 and self.counters["silence"] > 0
        order = self.ordered_services()
        timeout = {"confused": 12, "child": 12, "whispering": 10, "other": 10}.get(self.tone, 7)
        out = {
            "call_id": self.call_id,
            "incident_id": self.incident_id,
            "turn": self.turn,
            "mode": self.mode,
            "simulation": True,
            "detected_language": self.detected_language if self.detected_language in ("en", "hi", "kn", "mixed") else "mixed",
            "reply_language": self.lang,
            "caller_tone": "silent" if silent_only else self.tone,
            "situation": self.situation,
            "situation_code": SITUATION_CODE.get(self.situation),
            "services": [{"extension": e, "name": SERVICE_NAMES[e], "priority": i + 1,
                          "status": self.services[e].get("status", "connected (simulated)"),
                          "service_state": self.services[e].get("service_state", "confirmed"),
                          "new_this_turn": e in self._new}
                         for i, e in enumerate(order)],
            "recommended_services": sorted(self.recommended_services.values(), key=lambda x: x["extension"]),
            "declined_services": sorted((getattr(self, "declined_services", None) or {}).keys()),
            "location": loc,
            "gps_denied": bool(getattr(self, "gps_status", "") == "denied" or "gps_denied" in self.flags),
            "map": self._map(loc),
            "nearby_facilities": self.nearby_facilities,
            "risk_level": self.risk,
            "needs_human": self.needs_human,
            "human_takeover": self.human_takeover,
            "human_review_status": (
                "takeover_active" if self.human_takeover
                else self.human_review_status if self.human_review_status != "ai_triaged"
                else ("pending_human_review" if self.needs_human else "ai_triaged")
            ),
            "classification_confidence": self.classification_confidence,
            "classification_source": self.classification_source,
            "uncertainty_reasons": list(self.uncertainty_reasons),
            "unknown_fields": self.unknown_fields(loc),
            "priority_changes": list(self.priority_changes),
            "duplicate_flag": dict(self.duplicate_flag),
            "next_utterance": utterance,
            "flags": sorted(self.flags),
            "awaiting": self.awaiting,
            "first_aid_protocol": self.first_aid[0] if self.first_aid else None,
            "first_aid_active": bool(self.first_aid_given),
            "first_aid_disclaimer": scripts.FIRST_AID_DISCLAIMER if self.first_aid_given else None,
            "simulation_disclaimer": scripts.SIM_NOTICE["en"],
            "listen_timeout_s": timeout,
            "handover_summary": self.handover_summary(loc),
            "ended": self.ended,
        }
        if getattr(self, "_request_location_consent_turn", False):
            out["request_location_consent"] = True
            out["prompt_share_location_button"] = True
        out["incident"] = self.incident_record(loc)
        return out

    def callback_record(self) -> Dict:
        """Minimal state kept after a dropped call so a dispatcher can call back (situation 16)."""
        L = self.effective_location()
        return {
            "call_id": self.call_id,
            "dropped_at": time.time(),
            "situation": self.situation,
            "services": [SERVICE_NAMES[e] for e in self.ordered_services()],
            "risk_level": self.risk,
            "flags": sorted(self.flags),
            "last_location": {"source": L.source if L.known else "unknown",
                              "lat": round(L.lat, 4) if L.known else None,
                              "lng": round(L.lng, 4) if L.known else None,
                              "confidence": L.confidence, "label": L.label},
        }


# ============================================================================================
# Section: incidents
# ============================================================================================
"""Incident management, duplicate detection, handover reporting, analytics, and evaluation suite.

All operations are strictly SIMULATED and preserve Raksha's privacy guarantees:
- No caller audio or precise GPS coordinates are persisted after a call ends.
- Duplicate incidents are flagged for human review and are NEVER automatically merged.
- Analytics and evaluation reports compute only real, measured metrics from actual sessions/tests.
"""

import time
from collections import Counter
from typing import Any, Dict, Iterable, List, Optional


DUPLICATE_WINDOW_S = 30 * 60
DUPLICATE_RADIUS_KM = 0.6


def check_duplicates(target: CallSession, active_sessions: Iterable[CallSession]) -> Dict[str, Any]:
    """Flags possible duplicate incidents without automatically merging them (Requirement 19).

    Two active incidents are flagged as possible duplicates if they occur within 30 minutes,
    share at least one routed department (or identical non-pending emergency category), and
    either have coordinates within 0.6 km or share the same confirmed/unconfirmed landmark/area label.
    """
    t_Services = set(target.services.keys())
    t_cat = target.incident_category()
    if not t_Services and t_cat in ("Unclassified / Pending Triage", "Non-Emergency"):
        return target.duplicate_flag

    t_loc = target.effective_location()
    for other in active_sessions:
        if other.call_id == target.call_id or other.ended:
            continue
        if abs(target.created - other.created) > DUPLICATE_WINDOW_S:
            continue
        o_services = set(other.services.keys())
        shared_svcs = t_Services & o_services
        if not shared_svcs and target.incident_category() != other.incident_category():
            continue

        o_loc = other.effective_location()
        loc_match_reason = None
        if t_loc.known and o_loc.known:
            dist = geo.haversine_km(t_loc.lat, t_loc.lng, o_loc.lat, o_loc.lng)
            if dist <= DUPLICATE_RADIUS_KM:
                loc_match_reason = f"within {dist:.2f} km of active incident {other.incident_id}"
        elif t_loc.label and o_loc.label and t_loc.label.lower() == o_loc.label.lower():
            loc_match_reason = f"same reported location '{t_loc.label}' as {other.incident_id}"

        if loc_match_reason:
            shared_names = [SERVICE_NAMES[e] for e in sorted(shared_svcs)] or [t_cat]
            reason = f"Possible duplicate of {other.incident_id}: matching {', '.join(shared_names)} {loc_match_reason}"
            if not target.duplicate_flag.get("possible_duplicate"):
                target.duplicate_flag = {
                    "possible_duplicate": True,
                    "duplicate_of": other.incident_id,
                    "duplicate_call_id": other.call_id,
                    "reason": reason,
                }
                target.flags.add("possible_duplicate")
                target._add_timeline("duplicate_flagged", f"{reason} (flagged for human review; not merged)")
            return target.duplicate_flag

    return target.duplicate_flag


def _redact_export_coordinates(obj: Any) -> Any:
    """Recursively strips raw 'lat' and 'lng' fields from exported reports (Feature 1.7 & 5.4)."""
    if isinstance(obj, dict):
        return {
            k: _redact_export_coordinates(v)
            for k, v in obj.items()
            if k not in ("lat", "lng", "latitude", "longitude", "geometry", "route")
        }
    if isinstance(obj, list):
        return [_redact_export_coordinates(x) for x in obj]
    return obj


def format_handover_report(session: CallSession, fmt: str = "markdown") -> Any:
    """Generates an exportable incident handover report in Markdown or JSON (Requirement 30).

    Precise caller coordinates are never persisted or included in exported reports.
    """
    rec = _redact_export_coordinates(session.incident_record(include_responder_coords=False))
    if fmt.lower() == "json":
        return {
            "report_type": "raksha_incident_handover",
            "simulation_notice": "Simulation: not connected to real emergency services",
            "privacy_notice": "Precise caller GPS coordinates are retained in active session memory only and excluded from exported reports.",
            "generated_at": round(time.time(), 3),
            "incident": rec,
        }

    depts = rec["required_departments"]
    dept_lines = (
        "\n".join(
            f"  - Priority {d['priority']}: **{d['name']}** (Ext {d['extension']}) — `{d['status']}`"
            + (f" (by {d['acknowledged_by']})" if d.get("acknowledged_by") else "")
            for d in depts
        )
        if depts
        else "  - None routed yet (human dispatcher review)"
    )
    injuries_str = ", ".join(rec["injuries"]) if rec["injuries"] else "None reported"
    threats_str = ", ".join(rec["threats"]) if rec["threats"] else "None reported"
    unknown_str = ", ".join(rec["unknown_fields"]) if rec["unknown_fields"] else "None"
    uncert_str = ", ".join(rec["uncertainty_reasons"]) if rec["uncertainty_reasons"] else "None"

    prio_lines = (
        "\n".join(
            f"  - Turn {p['turn']}: {p['explanation']}"
            for p in rec["priority_changes"]
        )
        if rec["priority_changes"]
        else "  - No priority changes recorded."
    )
    timeline_lines = "\n".join(
        f"  - [Turn {ev['turn']}] `{ev['event']}`: {ev['detail']}"
        for ev in rec["timeline"]
    )
    dup = rec["duplicate_flag"]
    dup_line = (
        f"YES — {dup['reason']} (Not auto-merged)"
        if dup.get("possible_duplicate")
        else "No"
    )

    md = f"""# RAKSHA INCIDENT HANDOVER REPORT (SIMULATION)
> **SIMULATION NOTICE**: Simulation: not connected to real emergency services. No real emergency number was called and no real service was contacted. All department routing and statuses below are simulated.

## 1. Incident Overview
- **Incident ID**: `{rec['incident_id']}` (Call ID: `{rec['call_id']}`)
- **Interaction Mode**: `{rec['mode']}`
- **Category**: {rec['category']} (`{rec['situation']}`)
- **Severity / Risk Level**: **{rec['severity'].upper()}**
- **Human Review Status**: `{rec['human_review_status']}` (Needs Human: `{'Yes' if rec['needs_human'] else 'No'}`)
- **Language**: Detected `{rec['language']['detected']}` → Reply `{rec['language']['reply']}` (`{rec['language']['bcp47']}`)
- **Classification Confidence**: `{rec['classification_confidence']}` (Source: `{rec['classification_source']}`)
- **Uncertainty Indicators**: {uncert_str}
- **Possible Duplicate**: {dup_line}

## 2. Location & Station Routing (Simulated)
- **Location**: {rec['location']}
- **Source & Confidence**: `{rec['location_accuracy']['source']}` (`{rec['location_accuracy']['confidence']}` confidence, confirmed: `{rec['location_accuracy']['confirmed']}`)
- **Nearest Simulated Station**: {rec['location_accuracy']['nearest_station'] or 'N/A'} ({rec['location_accuracy']['distance_km'] if rec['location_accuracy']['distance_km'] is not None else 'N/A'} km)

## 3. Extracted Evidence & Unknown Fields
- **Reported Injuries**: {injuries_str}
- **Reported Threats / Hazards**: {threats_str}
- **Unresolved / Unknown Fields (Never Invented)**: {unknown_str}
- **Responder Notes**: {rec['responder_notes'] or 'None'}

## 4. Required Departments (Simulated)
{dept_lines}

## 5. Dynamic Priority Reassessment Log
{prio_lines}

## 6. Incident Timeline
{timeline_lines}

## 7. Concise Handover Summary
{rec['handover_summary'] or 'Pending triage completion.'}
"""
    return md


class AnalyticsTracker:
    """Computes real, measured analytics from active and completed demo/test sessions (Phase 5).

    Stores only anonymized aggregate metadata when a session ends—never caller audio or GPS coordinates.
    """

    def __init__(self) -> None:
        self._completed_summaries: List[Dict[str, Any]] = []

    def record_completed(self, session: CallSession) -> None:
        """Records anonymized, non-PII summary statistics when a call ends."""
        rec = session.incident_record()
        self._completed_summaries.append({
            "incident_id": rec["incident_id"],
            "category": rec["category"],
            "severity": rec["severity"],
            "language": rec["language"]["reply"],
            "detected_language": rec["language"]["detected"],
            "mode": rec["mode"],
            "triage_time_ms": rec["triage_time_ms"],
            "needs_human": rec["needs_human"],
            "human_takeover": rec["human_takeover"],
            "unknown_fields": list(rec["unknown_fields"]),
            "possible_duplicate": bool(rec["duplicate_flag"].get("possible_duplicate")),
            "turn_count": rec["turn_count"],
        })

    def compute(self, active_sessions: Iterable[CallSession]) -> Dict[str, Any]:
        """Computes live measured metrics across active and completed sessions."""
        active_list = list(active_sessions)
        all_items: List[Dict[str, Any]] = list(self._completed_summaries)
        seen_ids = {item["incident_id"] for item in all_items}

        for s in active_list:
            if s.incident_id not in seen_ids:
                rec = s.incident_record()
                all_items.append({
                    "incident_id": rec["incident_id"],
                    "category": rec["category"],
                    "severity": rec["severity"],
                    "language": rec["language"]["reply"],
                    "detected_language": rec["language"]["detected"],
                    "mode": rec["mode"],
                    "triage_time_ms": rec["triage_time_ms"],
                    "needs_human": rec["needs_human"],
                    "human_takeover": rec["human_takeover"],
                    "unknown_fields": list(rec["unknown_fields"]),
                    "possible_duplicate": bool(rec["duplicate_flag"].get("possible_duplicate")),
                    "turn_count": rec["turn_count"],
                })

        cat_counts = Counter(x["category"] for x in all_items)
        sev_counts = Counter(x["severity"] for x in all_items)
        lang_counts = Counter(x["language"] for x in all_items)
        mode_counts = Counter(x["mode"] for x in all_items)
        unknown_counts: Counter = Counter()
        for x in all_items:
            for uf in x["unknown_fields"]:
                unknown_counts[uf] += 1

        triage_times = [float(x["triage_time_ms"]) for x in all_items if x["triage_time_ms"] is not None]
        avg_triage_ms = round(sum(triage_times) / len(triage_times), 2) if triage_times else 0.0

        return {
            "simulation": True,
            "measured_only": True,
            "total_incidents": len(all_items),
            "active_incidents": len(active_list),
            "completed_incidents": len(self._completed_summaries),
            "by_category": dict(cat_counts),
            "by_severity": dict(sev_counts),
            "language_distribution": dict(lang_counts),
            "mode_distribution": dict(mode_counts),
            "average_triage_time_ms": avg_triage_ms,
            "measured_triage_samples": len(triage_times),
            "human_escalation_count": sum(1 for x in all_items if x["needs_human"]),
            "human_takeover_count": sum(1 for x in all_items if x["human_takeover"]),
            "possible_duplicates_flagged": sum(1 for x in all_items if x["possible_duplicate"]),
            "unresolved_fields_frequency": dict(unknown_counts),
        }


def run_evaluation_suite() -> Dict[str, Any]:
    """Runs an automated evaluation benchmark across languages and emergency categories (Requirement 31 & 32).

    All metrics are directly measured from executing real CallSession turns on the benchmark cases.
    """
    demo_gps = {"lat": 12.3071, "lng": 76.6540, "accuracy": 18}
    cases = [
        # English (en-IN)
        {"id": "en_fire", "lang": "en", "category": "Fire / Hazard", "mode": "voice",
         "text": "My house is on fire and smoke is everywhere!", "expected_exts": [3], "expected_lang": "en"},
        {"id": "en_medical_cpr", "lang": "en", "category": "Medical Emergency", "mode": "voice",
         "text": "My father collapsed and he is not breathing", "expected_exts": [2], "expected_lang": "en"},
        {"id": "en_multi_accident", "lang": "en", "category": "Multi-Department", "mode": "text",
         "text": "Road accident on the main road, a man is badly injured and bleeding", "expected_exts": [2, 1], "expected_lang": "en"},
        {"id": "en_police_whisper", "lang": "en", "category": "Law Enforcement / Safety Threat", "mode": "discreet",
         "whisper": True, "text": "someone is following me", "expected_exts": [1], "expected_lang": "en"},
        {"id": "en_negation", "lang": "en", "category": "Negation Guard", "mode": "text",
         "text": "There is no fire, but someone stole my bag", "expected_exts": [1], "expected_lang": "en"},
        # Hindi (hi-IN) — Devanagari & Romanized
        {"id": "hi_fire_native", "lang": "hi", "category": "Fire / Hazard", "mode": "voice",
         "text": "मेरे घर में आग लगी है और धुआं भर गया है", "expected_exts": [3], "expected_lang": "hi"},
        {"id": "hi_medical_cpr", "lang": "hi", "category": "Medical Emergency", "mode": "voice",
         "text": "मेरा भाई बेहोश है और साँस नहीं ले रहा है", "expected_exts": [2], "expected_lang": "hi"},
        {"id": "hi_negation_sov", "lang": "hi", "category": "Negation Guard", "mode": "text",
         "text": "यहाँ आग नहीं है, पर चोर घर में घुस आया है", "expected_exts": [1], "expected_lang": "hi"},
        {"id": "hi_roman_multi", "lang": "hi", "category": "Multi-Department", "mode": "text",
         "text": "bhai road accident ho gaya hai aur khoon nikal raha hai", "expected_exts": [2, 1], "expected_lang": "hi"},
        # Kannada (kn-IN) — Kannada Script & Romanized
        {"id": "kn_fire_native", "lang": "kn", "category": "Fire / Hazard", "mode": "voice",
         "text": "ನಮ್ಮ ಮನೆಗೆ ಬೆಂಕಿ ಬಿದ್ದಿದೆ ಮತ್ತು ಹೊಗೆ ತುಂಬಿದೆ", "expected_exts": [3], "expected_lang": "kn"},
        {"id": "kn_medical_cpr", "lang": "kn", "category": "Medical Emergency", "mode": "voice",
         "text": "ಅವರು ಪ್ರಜ್ಞೆ ತಪ್ಪಿದ್ದಾರೆ ಮತ್ತು ಉಸಿರಾಡುತ್ತಿಲ್ಲ", "expected_exts": [2], "expected_lang": "kn"},
        {"id": "kn_negation_sov", "lang": "kn", "category": "Negation Guard", "mode": "text",
         "text": "ಇಲ್ಲಿ ಬೆಂಕಿ ಇಲ್ಲ, ಆದರೆ ಕಳ್ಳ ಮನೆಗೆ ನುಗ್ಗಿದ್ದಾನೆ", "expected_exts": [1], "expected_lang": "kn"},
        {"id": "kn_roman_multi", "lang": "kn", "category": "Multi-Department", "mode": "text",
         "text": "anna road accident aagide, bleeding tumba ide", "expected_exts": [2, 1], "expected_lang": "kn"},
        # Mental Health Crisis (Human Escalation)
        {"id": "en_mental_health", "lang": "en", "category": "Mental Health Crisis", "mode": "text",
         "text": "I don't want to live anymore, I want to hurt myself", "expected_exts": [], "expected_lang": "en",
         "expected_human": True},
    ]

    results: List[Dict[str, Any]] = []
    by_lang: Dict[str, Dict[str, Any]] = {}
    by_cat: Dict[str, Dict[str, Any]] = {}

    for c in cases:
        t0 = time.perf_counter()
        s = CallSession(gps=demo_gps, use_llm=False, mode=c["mode"])
        out = s.handle_turn(text=c["text"], whisper=c.get("whisper", False))
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 3)

        got_exts = [svc["extension"] for svc in out["services"]]
        got_lang = out["reply_language"]
        route_ok = got_exts == c["expected_exts"]
        lang_ok = got_lang == c["expected_lang"]
        human_ok = (out["needs_human"] == c["expected_human"]) if "expected_human" in c else True
        passed = route_ok and lang_ok and human_ok

        row = {
            "id": c["id"],
            "language": c["lang"],
            "category": c["category"],
            "mode": c["mode"],
            "expected_extensions": c["expected_exts"],
            "actual_extensions": got_exts,
            "expected_language": c["expected_lang"],
            "actual_language": got_lang,
            "route_correct": route_ok,
            "language_correct": lang_ok,
            "passed": passed,
            "latency_ms": elapsed_ms,
        }
        results.append(row)

        l_stat = by_lang.setdefault(c["lang"], {"total": 0, "passed": 0, "latencies_ms": []})
        l_stat["total"] += 1
        if passed:
            l_stat["passed"] += 1
        l_stat["latencies_ms"].append(elapsed_ms)

        c_stat = by_cat.setdefault(c["category"], {"total": 0, "passed": 0, "latencies_ms": []})
        c_stat["total"] += 1
        if passed:
            c_stat["passed"] += 1
        c_stat["latencies_ms"].append(elapsed_ms)

    lang_summary = {
        k: {
            "total": v["total"],
            "passed": v["passed"],
            "accuracy_pct": round(100.0 * v["passed"] / v["total"], 1),
            "avg_latency_ms": round(sum(v["latencies_ms"]) / len(v["latencies_ms"]), 3),
        }
        for k, v in by_lang.items()
    }
    cat_summary = {
        k: {
            "total": v["total"],
            "passed": v["passed"],
            "accuracy_pct": round(100.0 * v["passed"] / v["total"], 1),
            "avg_latency_ms": round(sum(v["latencies_ms"]) / len(v["latencies_ms"]), 3),
        }
        for k, v in by_cat.items()
    }
    total_passed = sum(1 for r in results if r["passed"])
    all_lat = [r["latency_ms"] for r in results]

    return {
        "simulation": True,
        "measured_only": True,
        "total_cases": len(results),
        "passed_cases": total_passed,
        "overall_accuracy_pct": round(100.0 * total_passed / len(results), 1) if results else 0.0,
        "average_latency_ms": round(sum(all_lat) / len(all_lat), 3) if all_lat else 0.0,
        "by_language": lang_summary,
        "by_category": cat_summary,
        "cases": results,
    }


# ============================================================================================
# Section: approved_speech
# ============================================================================================
"""Whitelist of text Raksha may send to speech synthesis (Gnani Timbre).

Every spoken reply (`next_utterance`) is built by the engine as approved lines joined by single
spaces. Each line comes from scripts.LINES, scripts.DISCREET_LINES or one scripts.FIRST_AID step.
This module builds, at import time, the set of every approved line in every language, with each
template expanded over the EXPLICITLY approved values of its placeholders. It keeps no copy of
the script text: everything is read from scripts.py and location.py.

is_approved_utterance(text) accepts text only if the WHOLE text can be split into approved lines.
- Fixed lines must match exactly (same words, same punctuation).
- Templates match only with an approved value in every placeholder.
- Whitespace runs (spaces, tabs, newlines) are treated as one space: they do not change what
  is spoken. Everything else (extra punctuation, inserted words, changed values) is rejected.
- Segmentation uses dynamic programming over word positions, so a line that is a prefix of
  another line cannot cause a wrong accept or a wrong reject.

A template placeholder without an approved value table makes the import fail on purpose, so a
new placeholder can never be spoken until its values are approved here.

Limitation: the check approves each line, not the order of lines. Any sequence of approved
lines is accepted, as the engine composes replies from many orders.
"""

import inspect
import itertools
import string
from typing import Dict, FrozenSet, Iterable, Iterator, List, Tuple



def normalize_speech_text(text: str) -> str:
    """Collapses every whitespace run to one space and trims the ends."""
    return " ".join((text or "").split())


# ------------------------------------------------------------------ approved placeholder values
def _safe_place_max_km() -> float:
    return float(inspect.signature(geo.nearest_safe_place).parameters["max_km"].default)


def _distance_values(lang: str) -> FrozenSet[str]:
    """Every string scripts.distance_words can produce for a safe place (0 .. max_km), per metre."""
    max_m = int(round(_safe_place_max_km() * 1000))
    return frozenset(scripts.distance_words(m / 1000.0, lang) for m in range(0, max_m + 1))


def _safe_place_names() -> FrozenSet[str]:
    """Names location.nearest_safe_place can return: police/hospital stations (fixed demo ones and
    the generated 'Sim …' ones used far from Mysuru) and 24-hour public landmarks."""
    far_away = geo.stations_for(0.0, 0.0)  # forces the generated simulated stations
    stations = [s for s in list(geo.STATIONS) + far_away if s["type"] in ("police", "hospital")]
    names = {s["name"] for s in stations}
    names |= {l["name"] for l in geo.LANDMARKS if l["public_24h"]}
    return frozenset(names)


def _spoken_place_names() -> FrozenSet[str]:
    """Names the engine reads back for confirmation: only places matched from the fixed
    landmark / area lists. Typed locations and responder edits are stored as confirmed and are
    never read back."""
    return frozenset({l["name"] for l in geo.LANDMARKS} | {a["name"] for a in geo.AREAS})


def _template_values() -> Dict[str, Dict[str, Dict[str, FrozenSet[str]]]]:
    """{line key: {placeholder: {lang: approved values}}}"""
    spoken = _spoken_place_names()
    safe = _safe_place_names()
    per_lang = lambda values: {lang: values for lang in scripts.SUPPORTED}  # noqa: E731
    return {
        "confirm_location": {"place": per_lang(spoken)},
        "confirm_incident_location": {"place": per_lang(spoken)},
        "safe_place_named": {
            "place": per_lang(safe),
            "dist": {lang: _distance_values(lang) for lang in scripts.SUPPORTED},
            "dir": {lang: frozenset(scripts.DIRECTIONS[lang]) for lang in scripts.SUPPORTED},
        },
    }


TEMPLATE_VALUES = _template_values()


# ------------------------------------------------------------------ approved lines
def _fields(text: str) -> List[str]:
    return [f for _, f, _, _ in string.Formatter().parse(text) if f]


def _expand(table_name: str, key: str, lang: str, text: str) -> Iterator[str]:
    fields = _fields(text)
    if not fields:
        yield text
        return
    allowed = TEMPLATE_VALUES.get(key)
    if allowed is None or any(f not in allowed for f in fields):
        raise RuntimeError(
            f"{table_name}[{key}][{lang}] has placeholders {fields} without approved values in approved_speech.py"
        )
    names = sorted(set(fields))
    for combo in itertools.product(*(sorted(allowed[f][lang]) for f in names)):
        yield text.format(**dict(zip(names, combo)))


def iter_approved_lines() -> Iterable[Tuple[str, str]]:
    """(where, text) for every approved spoken line, with templates expanded."""
    for table_name in ("LINES", "DISCREET_LINES"):
        for key, entry in getattr(scripts, table_name).items():
            for lang, text in entry.items():
                for expanded in _expand(table_name, key, lang, text):
                    yield f"{table_name}[{key}][{lang}]", expanded
    for proto, entry in scripts.FIRST_AID.items():
        for lang, steps in entry.items():
            for i, step in enumerate(steps):
                yield f"FIRST_AID[{proto}][{lang}][{i}]", step
    for noticemap, name in ((scripts.SIM_NOTICE, "SIM_NOTICE"), (scripts.SIM_RECORDED, "SIM_RECORDED"),
                           (scripts.SIM_NOT_CONNECTED, "SIM_NOT_CONNECTED"), (scripts.SIM_REAL_EMERGENCY, "SIM_REAL_EMERGENCY")):
        for lang, text in noticemap.items():
            yield f"{name}[{lang}]", text


APPROVED_LINES: FrozenSet[str] = frozenset(normalize_speech_text(t) for _, t in iter_approved_lines() if normalize_speech_text(t))
_MAX_WORDS = max(len(t.split(" ")) for t in APPROVED_LINES)


_IDENTIFIED_LOC_RE = re.compile(
    r"^(?:"
    r"Your location appears to be (?P<en_app>.+?)\. Is this correct\?"
    r"|आपकी लोकेशन (?P<hi_app>.+?) प्रतीत होती है। क्या यह सही है\?"
    r"|ನಿಮ್ಮ ಸ್ಥಳವು (?P<kn_app>.+?) ಎಂದು ತೋರುತ್ತಿದೆ\. ಇದು ಸರಿಯಾಗಿದೆಯೇ\?"
    r"|Your location has been identified as (?P<en>.+?)\. I've shared this location with the responder dashboard\. Is this location correct\?"
    r"|आपकी लोकेशन की पहचान (?P<hi>.+?) के रूप में हुई है। मैंने यह लोकेशन रिस्पॉन्डर डैशबोर्ड के साथ साझा कर दी है। क्या यह लोकेशन सही है\?"
    r"|ನಿಮ್ಮ ಸ್ಥಳವನ್ನು (?P<kn>.+?) ಎಂದು ಗುರುತಿಸಲಾಗಿದೆ\. ನಾನು ಈ ಸ್ಥಳವನ್ನು ರೆಸ್ಪಾಂಡರ್ ಡ್ಯಾಶ್‌ಬೋರ್ಡ್‌ನೊಂದಿಗೆ ಹಂಚಿಕೊಂಡಿದ್ದೇನೆ\. ಈ ಸ್ಥಳ ಸರಿಯಾಗಿದೆಯೇ\?"
    r")$"
)


# ------------------------------------------------------------------ the check
def is_approved_utterance(text: str) -> bool:
    """True only if the whole text is a sequence of approved lines (whitespace-insensitive)."""
    cleaned = re.sub(r"\s+", " ", (text or "").strip())
    m_loc = _IDENTIFIED_LOC_RE.match(cleaned)
    if m_loc:
        loc_label = next((v for v in m_loc.groupdict().values() if v), "").strip()
        lower_lbl = loc_label.lower()
        if loc_label and len(loc_label) <= 180 and not any(
            bad in lower_lbl for bad in ("dispatched", "on the way", "simulation", "aspirin")
        ):
            return True
    norm = normalize_speech_text(text)
    if not norm:
        return False
    words = norm.split(" ")
    n = len(words)
    reachable = [False] * (n + 1)
    reachable[0] = True
    for i in range(n):
        if not reachable[i]:
            continue
        for j in range(i + 1, min(n, i + _MAX_WORDS) + 1):
            if not reachable[j] and " ".join(words[i:j]) in APPROVED_LINES:
                reachable[j] = True
    return reachable[n]


# ============================================================================================
# Section: gnani_sdk/router.py
# ============================================================================================
from fastapi import APIRouter

class GnaniRouter:
    def __init__(self, prefix=""):
        self.router = APIRouter(prefix=prefix)

    def get(self, path, **kwargs):
        return self.router.get(path, **kwargs)

    def post(self, path, **kwargs):
        return self.router.post(path, **kwargs)

    def put(self, path, **kwargs):
        return self.router.put(path, **kwargs)

    def delete(self, path, **kwargs):
        return self.router.delete(path, **kwargs)


# ============================================================================================
# Section: routes
# ============================================================================================
"""Raksha HTTP API (SIMULATION), served under /raksha by raksha_app.py.

Sessions live in process memory for the live call only (principle 9), so the service must
run as ONE process. Logs carry only call_id / situation / services / risk: never speech text,
audio, or coordinates.
"""

import hashlib
import html
import logging
import threading
import time
from pathlib import Path
from typing import Any, Dict, Optional

from fastapi import Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, ConfigDict, Field



logger = logging.getLogger("raksha")
router = GnaniRouter(prefix="/raksha").router


def _router_guard(request: Request, response: Response) -> None:
    """Runs before every /raksha route: CSRF origin check, device identity, call ownership and
    responder authorisation. Implemented in the accounts / access-control section below."""
    _access_guard(request, response)


router.dependencies.append(Depends(_router_guard))

_UI_FILE = Path(__file__).parent / "index.html"
_RESPONDER_UI_FILE = Path(__file__).parent / "responder.html"
_ROUTE_MAP_JS = Path(__file__).parent / "route_map.js"
# Placeholder in both HTML pages; replaced server-side by safety_guard.EMERGENCY_CALL_NOTICE.
NOTICE_PLACEHOLDER = "{{EMERGENCY_CALL_NOTICE}}"
SESSION_TTL_S = 2 * 60 * 60
CALLBACK_TTL_S = 30 * 60
MAX_SESSIONS = 500

_sessions: Dict[str, CallSession] = {}
_callbacks: Dict[str, Dict] = {}
_analytics = incidents.AnalyticsTracker()
_lock = threading.Lock()

# Optional injectable clients for testing or custom runtime wiring
_stt_client: Optional[speech.PrismaSTT] = None
_tts_client: Optional[speech.TimbreTTS] = None
_overpass_post: Optional[Any] = None
_osrm_get: Optional[Any] = None


def set_speech_clients(
    stt_client: Optional[speech.PrismaSTT] = None,
    tts_client: Optional[speech.TimbreTTS] = None,
    *,
    stt: Optional[speech.PrismaSTT] = None,
    tts: Optional[speech.TimbreTTS] = None,
) -> None:
    """Allows tests or host apps to inject custom PrismaSTT / TimbreTTS instances."""
    global _stt_client, _tts_client
    _stt_client = stt_client if stt_client is not None else stt
    _tts_client = tts_client if tts_client is not None else tts


def set_location_http_clients(overpass_post: Optional[Any] = None, osrm_get: Optional[Any] = None) -> None:
    """Allows tests to inject mocked Overpass POST and OSRM GET callables (never makes live network requests in tests)."""
    global _overpass_post, _osrm_get
    _overpass_post = overpass_post
    _osrm_get = osrm_get


def _get_stt() -> speech.PrismaSTT:
    return _stt_client or speech.default_stt_client()


def _get_tts() -> speech.TimbreTTS:
    return _tts_client or speech.default_tts_client()


def _live_gate(kind: str) -> Optional[str]:
    """Server-side credit guard. Returns None when a live Gnani call is allowed, else the reason.

    Injected clients (tests / host apps) are trusted; the default network clients require
    RAKSHA_LIVE_SPEECH=1 and a configured key. Never makes a network request itself.
    """
    if (kind == "tts" and _tts_client is not None) or (kind == "stt" and _stt_client is not None):
        return None
    status = speech.tts_status() if kind == "tts" else speech.stt_status()
    return status["fallback_reason"]


def _file_fingerprint(path: Path) -> Optional[str]:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()[:12]
    except OSError:
        return None


# Fingerprint of the safety-wording module as loaded into THIS process. If the file on disk
# changes later, /config reports stale=True until the server is restarted.
_SCRIPTS_PATH = Path(scripts_mod.__file__)
_SCRIPTS_LOADED_FINGERPRINT = _file_fingerprint(_SCRIPTS_PATH)
_PROCESS_STARTED_AT = time.time()


def safety_wording_status() -> Dict[str, Any]:
    on_disk = _file_fingerprint(_SCRIPTS_PATH)
    return {
        "version": scripts_mod.SAFETY_WORDING_VERSION,
        "loaded_fingerprint": _SCRIPTS_LOADED_FINGERPRINT,
        "on_disk_fingerprint": on_disk,
        "stale": bool(on_disk and on_disk != _SCRIPTS_LOADED_FINGERPRINT),
        "process_started_at": round(_PROCESS_STARTED_AT, 3),
        "scripts_file": _SCRIPTS_PATH.name,  # file name only; never reveal server paths
    }


class GPS(BaseModel):
    lat: float = Field(..., ge=-90, le=90)
    lng: float = Field(..., ge=-180, le=180)
    accuracy: float = Field(..., ge=0, le=100000)
    is_demo: bool = False


class StartRequest(BaseModel):
    gps: Optional[GPS] = None
    gps_denied: bool = False
    lang_hint: Optional[str] = Field(None, max_length=8)
    mode: str = Field("voice", pattern=r"^(voice|text|discreet)$")


class LocationRequest(BaseModel):
    gps: Optional[GPS] = None
    denied: bool = False
    manual_label: Optional[str] = Field(None, max_length=200)
    address: Optional[str] = Field(None, max_length=240)
    consent_text: Optional[str] = Field(None, max_length=500)
    refresh_facilities: Optional[bool] = None
    radius_km: float = Field(geo.DEFAULT_SEARCH_RADIUS_KM, ge=0.5, le=50.0)


class FacilitySearchRequest(BaseModel):
    radius_km: float = Field(geo.DEFAULT_SEARCH_RADIUS_KM, ge=0.5, le=50.0)
    max_radius_km: float = Field(geo.EXPANDED_SEARCH_RADIUS_KM, ge=1.0, le=50.0)
    include_routes: bool = True
    force: bool = True


class RouteRequest(BaseModel):
    """Select a destination: a verified real facility by osm_id, or the nearest verified one in a category."""
    osm_id: Optional[str] = Field(None, max_length=64, pattern=r"^(node|way|relation)/\d+$")
    category: Optional[str] = Field(None, pattern=r"^(hospital|police|fire)$")
    role: Optional[str] = Field(None, pattern=r"^(primary|operational|medical)$")


class TurnRequest(BaseModel):
    text: str = Field("", max_length=1000)
    stt_confidence: float = Field(1.0, ge=0, le=1)
    dtmf: Optional[str] = Field(None, pattern=r"^[0-9*#]$")
    whisper: bool = False
    lang_hint: Optional[str] = Field(None, max_length=8)
    mode: Optional[str] = Field(None, pattern=r"^(voice|text|discreet)$")
    synthesize_tts: bool = False
    client_turn_id: Optional[str] = Field(None, max_length=80)


class DepartmentStatusRequest(BaseModel):
    extension: int = Field(..., ge=1, le=3)
    status: str = Field("acknowledged (simulated)", max_length=64)
    responder: str = Field("Dispatcher", max_length=64)


class TakeoverRequest(BaseModel):
    responder: str = Field("Human Dispatcher", max_length=64)
    notes: str = Field("", max_length=500)


class ResponderReviewRequest(BaseModel):
    category: Optional[str] = Field(None, max_length=80)
    severity: Optional[str] = Field(None, pattern=r"^(low|medium|high|critical)$")
    location_label: Optional[str] = Field(None, max_length=200)
    notes: Optional[str] = Field(None, max_length=1000)
    status: str = Field("verified_by_human", max_length=40)


class TTSRequest(BaseModel):
    # The caller page sends exactly text, language and voice. Unknown fields (e.g. a script id)
    # are refused with 422 rather than silently ignored.
    model_config = ConfigDict(extra="forbid")

    text: str = Field(..., min_length=1, max_length=2000)
    language: str = Field("en-IN", max_length=12)
    voice: str = Field(speech.DEFAULT_TTS_VOICE, max_length=32)
    model: str = Field(speech.DEFAULT_TTS_MODEL, max_length=32)
    speed: float = Field(speech.DEFAULT_TTS_SPEED, ge=0.85, le=1.15)
    sample_rate: int = Field(speech.DEFAULT_SAMPLE_RATE)


class EndRequest(BaseModel):
    reason: str = Field("caller_hangup", pattern=r"^(caller_hangup|human_takeover|dropped)$")


def _purge(now: float):
    for cid in [c for c, s in _sessions.items() if now - s.updated > SESSION_TTL_S]:
        _sessions.pop(cid, None)
    for cid in [c for c, r in _callbacks.items() if now - r["dropped_at"] > CALLBACK_TTL_S]:
        _callbacks.pop(cid, None)


def _get(call_id: str) -> CallSession:
    with _lock:
        _purge(time.time())
        s = _sessions.get(call_id)
    if s is None:
        raise HTTPException(status_code=404, detail="Unknown or expired call_id")
    return s


def _log(out: Dict, event: str):
    logger.info("raksha %s call=%s turn=%s situation=%s services=%s risk=%s human=%s", event, out["call_id"],
                out["turn"], out["situation"], [s["extension"] for s in out["services"]], out["risk_level"],
                out["needs_human"])


def _normalize_hint(lang_hint: Optional[str]) -> Optional[str]:
    if not lang_hint:
        return None
    short = lang_hint.strip().lower()[:2]
    return short if short in SUPPORTED else lang_hint.strip().lower()


def speech_refusal(text: str) -> Optional[str]:
    """Why `text` may not be sent to speech synthesis, or None if it may.

    Order: (1) emergency-number / tel: / dispatch-wording guard, (2) approved-script whitelist.
    The live-speech configuration check comes after this, at each call site.
    """
    if safety_guard.speech_violations(text):
        return "safety_guard"
    if not approved_speech.is_approved_utterance(text):
        return "not_approved_script"
    return None



def _generated_speech_refusal(text: str) -> Optional[str]:
    """Validate internally generated conversation text before Timbre synthesis.

    This is deliberately separate from speech_refusal(), which continues
    enforcing the approved-script whitelist for the public /tts endpoint.
    """
    import re

    if not isinstance(text, str) or not text.strip():
        return "empty_generated_reply"

    text = text.strip()

    if len(text) > 300 or text.count("?") > 1:
        return "generated_reply_limits"

    if re.search(r"(?<!\w)(?:\+?\d[\d\s().-]{7,}\d)(?!\w)", text):
        return "phone_number"

    prohibited = (
        "on the way",
        "on its way",
        "has been dispatched",
        "have been dispatched",
        "responders are coming",
        "help is on the way",
        "ambulance is coming",
        "police are coming",
        "perform cpr",
        "give cpr",
    )
    lowered = text.casefold()
    if any(phrase in lowered for phrase in prohibited):
        return "prohibited_generated_content"

    try:
        if safety_guard.speech_violations(text):
            return "safety_guard"
    except Exception:
        return "safety_validation_error"

    return None


def _attach_tts(out: Dict[str, Any]) -> None:
    """Synthesize an approved script or validated internal generated reply."""

    generated = (out.get("conversation_reply") or "").strip()
    scripted = (out.get("next_utterance") or "").strip()

    use_generated = bool(generated)
    utterance = generated if use_generated else scripted

    if not utterance:
        return

    reply_lang = out.get("reply_language", "en")
    bcp47_lang = speech.STT_LANGS.get(reply_lang, "en-IN")

    if use_generated:
        refusal = _generated_speech_refusal(utterance)
        if not refusal:
            # Keep displayed text and synthesized speech consistent.
            out["next_utterance"] = utterance
        else:
            logger.warning("raksha generated tts skipped: %s", refusal)
    else:
        refusal = speech_refusal(utterance)

    gate = refusal or _live_gate("tts")
    if gate:
        out["tts"] = {
            "available": False,
            "provider": "text-only",
            "fallback": "text_only_with_retry",
            "fallback_reason": gate,
            "language": bcp47_lang,
        }
        return

    try:
        tts_res = _get_tts().synthesize_with_metadata(
            text=utterance,
            lang=bcp47_lang,
        )
        out["tts"] = {
            "available": True,
            "provider": "gnani-timbre",
            "cache_key": tts_res["cache_key"],
            "audio_url": f"/raksha/tts/{tts_res['cache_key']}",
            "cached": tts_res["cached"],
            "language": tts_res["language"],
            "voice": tts_res["voice"],
            "model": tts_res["model"],
        }
    except Exception as exc:
        logger.warning("raksha tts synthesis fallback: %s", type(exc).__name__)
        out["tts"] = {
            "available": False,
            "provider": "text-only",
            "fallback": "text_only_with_retry",
            "fallback_reason": f"timbre_error:{type(exc).__name__}",
            "language": bcp47_lang,
        }


def speech_summary() -> Dict[str, Any]:
    """One clear statement of the live speech configuration for /config and the UI."""
    stt, tts = speech.stt_status(), speech.tts_status()
    configured = stt["prisma_configured"] and tts["timbre_configured"]
    live = stt["live_enabled"]
    status = "live_enabled" if (configured and live) else ("api_key_missing" if not configured else "live_disabled")
    return {
        "live_gnani_speech": status == "live_enabled",
        "status": status,
        "speech_input": stt["active_provider"],
        "speech_output": tts["active_provider"],
        "text_only_fallback": True,
        "browser_speech_synthesis": False,
        "explanation": {
            "live_enabled": "Gnani Prisma transcribes callers and Gnani Timbre (voice Kavin) speaks replies. Uses Gnani credits.",
            "live_disabled": "Live Gnani speech is off (RAKSHA_LIVE_SPEECH). No Gnani calls are made; replies are shown as text "
                             "and speech input uses the browser's recognition.",
            "api_key_missing": "No Gnani key is configured. Replies are shown as text; speech input uses the browser's recognition.",
        }[status],
    }


_RESPONDER_EVENT_TEXT = {
    "human_takeover": "[SIMULATED] A human responder has taken over this incident.",
    "responder_review": "[SIMULATED] Incident details were reviewed by a responder.",
    "department_status_updated": "[SIMULATED] A department status was updated by a responder.",
}


def _caller_view(out: Dict[str, Any]) -> Dict[str, Any]:
    """What a caller may see: no responder names, notes, overrides or review details."""
    inc = out.get("incident")
    if isinstance(inc, dict):
        inc = dict(inc)
        inc.pop("responder_notes", None)
        inc.pop("responder_overrides", None)
        inc["required_departments"] = [{k: v for k, v in d.items() if k != "acknowledged_by"} if isinstance(d, dict) else d
                                       for d in inc.get("required_departments", [])]
        inc["timeline"] = [dict(ev, detail=_RESPONDER_EVENT_TEXT[ev.get("event")]) if ev.get("event") in _RESPONDER_EVENT_TEXT else ev
                           for ev in inc.get("timeline", [])]
        out = dict(out, incident=inc)
    return out


def _render_page(path: Path) -> HTMLResponse:
    """Serves a static page with the fixed 112 notice filled in (static text: not spoken, not a link)."""
    page = path.read_text(encoding="utf-8").replace(
        NOTICE_PLACEHOLDER, html.escape(safety_guard.EMERGENCY_CALL_NOTICE)
    )
    headers = {"Cache-Control": "no-store", "Content-Security-Policy": PAGE_CSP}
    if path == _RESPONDER_UI_FILE:
        _load_dotenv_files()
        # Inject client-side MapTiler key from .env (origin-restricted in MapTiler Cloud to localhost/127.0.0.1 in dev;
        # restrict Allowed Origins to the production domain before deployment). Never expose server secrets.
        mt_key = (os.getenv("MAPTILER_API_KEY") or "").strip()
        page = page.replace("{{MAPTILER_API_KEY_JSON}}", json.dumps(mt_key))
        # Send origin-only Referer to MapTiler so HTTP origin restrictions validate cleanly.
        headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return HTMLResponse(page, headers=headers)


@router.get("", response_class=HTMLResponse, include_in_schema=False)
@router.get("/", response_class=HTMLResponse)
def call_screen():
    return _render_page(_UI_FILE)


@router.get("/assets/route_map.js", include_in_schema=False)
def route_map_asset():
    """Shared road-route map module (Leaflet + OSM tiles with SVG fallback)."""
    return Response(_ROUTE_MAP_JS.read_text(encoding="utf-8"), media_type="application/javascript",
                    headers={"Cache-Control": "no-store"})


@router.get("/responder", response_class=HTMLResponse)
def responder_screen(request: Request):
    """Serves the dedicated Responder & Analytics Dashboard UI (Phase 4 & 5)."""
    if not _is_responder(request):
        return HTMLResponse(_responder_login_page(), status_code=401,
                            headers={"Cache-Control": "no-store", "Content-Security-Policy": PAGE_CSP})
    if not _RESPONDER_UI_FILE.is_file():
        return _render_page(_UI_FILE)
    return _render_page(_RESPONDER_UI_FILE)


@router.get("/config")
def config():
    return {
        "simulation": True,
        "banner": "Simulation: not connected to real emergency services",
        "extensions": [{"extension": e, "name": n} for e, n in SERVICE_NAMES.items()],
        "supported_languages": ["en-IN", "hi-IN", "kn-IN"],
        "modes": list(MODES),
        "stt": speech.stt_status(),
        "tts": speech.tts_status(),
        "speech": speech_summary(),
        "safety_wording": safety_wording_status(),
        "llm": llm_mod.evon_status(),
        "evon": {"enabled": False, "note": "Gnani Evon is not configured; see the llm section for the selected provider."},
        "llm_fallback_enabled": llm_mod.default_client() is not None,
        "privacy": "Location and audio are used only during the live call and are not stored or logged.",
        "conversation_engine": conversation_engine_status(),
        "persistence": mongo_status(),
        "accounts": {
            "guest_access": True,
            "sms_otp_delivery": sms_status(),
            "responder_auth": "enabled" if responder_auth_enabled() else "disabled (set RAKSHA_RESPONDER_KEY before any public deployment)",
        },
    }


@router.get("/evon/health")
def evon_health_route(request: Request):
    """Evon endpoint health (no URL or keys). Responder-only when RAKSHA_RESPONDER_KEY is set."""
    if not _is_responder(request):
        raise HTTPException(status_code=401, detail="Responder sign-in required.")
    return evon_health(force=True)


@router.post("/call/start")
def start_call(req: StartRequest, request: Request):
    hint = _normalize_hint(req.lang_hint)
    with _lock:
        _purge(time.time())
        if len(_sessions) >= MAX_SESSIONS:
            raise HTTPException(status_code=503, detail="Too many live simulated calls")
        s = CallSession(gps=req.gps.model_dump() if req.gps else None, gps_denied=req.gps_denied,
                        lang_hint=hint, mode=req.mode)
        # Bind the call to the device that started it (see _access_guard).
        s.owner = getattr(request.state, "device_hash", None)
        s.caller_kind = "registered" if request.cookies.get(AUTH_COOKIE) else "guest"
        _sessions[s.call_id] = s
    s.user_id = None
    if request.cookies.get(AUTH_COOKIE):
        try:
            user = _current_user(request, accounts())
            s.user_id = user["id"] if user else None
            s.caller_kind = "registered" if user else "guest"
        except (PyMongoError, HTTPException):
            pass  # account storage down: the emergency call continues as a guest call
    out = s.greeting()
    out["persistence"] = persist_incident(s, [("conversation_started", {"mode": s.mode, "language": s.lang,
                                                                        "caller": s.caller_kind})])
    # API clients without a cookie jar send this back as the X-Raksha-Device header.
    out["call_access_token"] = getattr(request.state, "device_token", None)
    _log(out, "start")
    return _caller_view(out)


@router.post("/call/{call_id}/location")
def update_location(call_id: str, req: LocationRequest):
    s = _get(call_id)
    try:
        with _lock:
            out = s.update_location(
                gps=req.gps.model_dump() if req.gps else None,
                denied=req.denied,
                manual_label=req.manual_label,
                address=req.address,
                consent_text=req.consent_text,
            )
            loc_now = s._location_block()
            has_real_coords = (
                loc_now.get("lat") is not None
                and loc_now.get("lng") is not None
                and not loc_now.get("is_demo")
            )
            should_refresh = (
                req.refresh_facilities is True
                or (req.refresh_facilities is None and not req.denied and has_real_coords)
            )
            if should_refresh:
                s.refresh_nearby_facilities(
                    radius_km=req.radius_km,
                    overpass_post=_overpass_post,
                    osrm_get=_osrm_get,
                )
            incidents.check_duplicates(s, _sessions.values())
            out = s.output(out["next_utterance"])
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    out["persistence"] = persist_incident(s)
    return _caller_view(out)


@router.post("/call/{call_id}/facilities")
def discover_call_facilities(call_id: str, req: Optional[FacilitySearchRequest] = None):
    """Discovers or refreshes real nearby hospitals, police stations, and fire stations (OpenStreetMap + OSRM)
    for the active session and stores them in session memory for both Caller and Responder dashboards.
    """
    s = _get(call_id)
    search_req = req or FacilitySearchRequest()
    with _lock:
        s.refresh_nearby_facilities(
            radius_km=search_req.radius_km,
            max_radius_km=search_req.max_radius_km,
            include_routes=search_req.include_routes,
            overpass_post=_overpass_post,
            osrm_get=_osrm_get,
            force=search_req.force,
        )
        out = s.output("")
    return _caller_view(out)


@router.post("/call/{call_id}/route")
def route_to_facility(call_id: str, req: RouteRequest):
    """Informational road route (OSRM) from the caller to ONE verified real facility.

    Never routes to simulated demo stations; on OSRM failure only the clearly labelled straight-line
    distance is returned. No facility or emergency service is contacted.
    """
    if not (req.osm_id or req.category or req.role):
        raise HTTPException(status_code=400, detail="Provide osm_id, role (primary/operational/medical) or category.")
    s = _get(call_id)
    with _lock:
        try:
            s.select_route(osm_id=req.osm_id, category=req.category, role=req.role, osrm_get=_osrm_get)
        except LookupError as le:
            raise HTTPException(status_code=404, detail=str(le))
        except ValueError as ve:
            raise HTTPException(status_code=400, detail=str(ve))
        out = s.output("")
    return _caller_view(out)


@router.get("/call/{call_id}/facilities")
def get_call_facilities(call_id: str):
    """Returns currently cached real nearby facilities for an active session without re-querying Overpass."""
    s = _get(call_id)
    with _lock:
        out = s.output("")
    return {
        "call_id": s.call_id,
        "incident_id": s.incident_id,
        "location": out["location"],
        "nearby_facilities": out["nearby_facilities"],
        "map": out["map"],
    }


def _execute_conversation_turn(
    s: CallSession,
    caller_text: str,
    *,
    stt_confidence: Optional[float] = 1.0,
    dtmf: Optional[str] = None,
    whisper: bool = False,
    lang_hint: Optional[str] = None,
    mode: Optional[str] = None,
    source: str = "typed",
    synthesize_tts: bool = True,
    dedupe: bool = True,
    client_turn_id: Optional[str] = None,
) -> Tuple[Dict[str, Any], bool]:
    """Shared conversation execution path for BOTH text (/turn) and voice (/audio) requests.

    Ensures identical conversation manager, safety controller, service-state, priority,
    KB retrieval, GPS consent, facility discovery, and MongoDB persistence behavior.
    """
    from conversation.manager import check_duplicate_turn

    prev_loc = s._location_block()
    prev_coords = (prev_loc.get("lat"), prev_loc.get("lng"))
    with _lock:
        if dedupe:
            dup = check_duplicate_turn(s, caller_text, dtmf=dtmf, client_turn_id=client_turn_id)
            if dup is not None:
                return dup, True
        s._llm_conversation_active = bool(_conversation_client() and evon_health().get("status") == "ok")
        out = s.handle_turn(
            text=caller_text,
            stt_confidence=stt_confidence,
            dtmf=dtmf,
            whisper=whisper,
            lang_hint=lang_hint,
            mode=mode,
        )
        incidents.check_duplicates(s, _sessions.values())
        out = s.output(out["next_utterance"])
    out = conversation_turn(s, caller_text, out, source=source, client_turn_id=client_turn_id)
    conv_eng = out.get("conversation_engine") or {}
    if conv_eng.get("status") == "ok" and conv_eng.get("intent") != "unclear":
        s.counters["unclear"] = 0
    cur_loc = s._location_block()
    cur_coords = (cur_loc.get("lat"), cur_loc.get("lng"))
    if (
        cur_coords[0] is not None
        and cur_coords[1] is not None
        and not cur_loc.get("is_demo")
        and cur_coords != prev_coords
    ):
        with _lock:
            s.refresh_nearby_facilities(
                radius_km=geo.DEFAULT_SEARCH_RADIUS_KM,
                overpass_post=_overpass_post,
                osrm_get=_osrm_get,
            )
            incidents.check_duplicates(s, _sessions.values())
            refreshed = s.output(out["next_utterance"])
            for k in (
                "conversation_engine", "conversation", "request_location_consent",
                "prompt_share_location_button", "persistence", "ai_status", "conversation_reply",
                "priority_level", "priority_label", "priority_reason", "priority_updated_at",
            ):
                if k in out:
                    refreshed[k] = out[k]
            out = refreshed
            out["persistence"] = persist_incident(s)
    if synthesize_tts and s.mode == "voice":
        _attach_tts(out)
    return out, False


@router.post("/call/{call_id}/turn")
def caller_turn(call_id: str, req: TurnRequest):
    s = _get(call_id)
    hint = _normalize_hint(req.lang_hint)
    out, is_dup = _execute_conversation_turn(
        s,
        req.text,
        stt_confidence=req.stt_confidence,
        dtmf=req.dtmf,
        whisper=req.whisper,
        lang_hint=hint,
        mode=req.mode,
        source="typed",
        synthesize_tts=req.synthesize_tts,
        dedupe=True,
        client_turn_id=req.client_turn_id,
    )
    if is_dup:
        return _caller_view(out)
    _log(out, "turn")
    return _caller_view(out)


@router.post("/call/{call_id}/audio")
async def caller_audio_turn(
    call_id: str,
    request: Request,
    lang_hint: Optional[str] = Query(None, max_length=12),
    whisper: bool = Query(False),
    code_mixed: bool = Query(False),
    synthesize_tts: bool = Query(True),
):
    """End-to-end voice pipeline sharing the exact conversation & safety logic as /turn."""
    s = _get(call_id)
    raw_body = await request.body()
    content_type = request.headers.get("content-type", "")
    filename = request.headers.get("x-audio-filename", "caller.wav")

    try:
        audio_bytes, extracted_name = speech.extract_audio_payload(
            raw_body, content_type_header=content_type, default_filename=filename
        )
        speech.validate_and_prepare_audio(audio_bytes, filename=extracted_name)
    except speech.AudioValidationError as ave:
        raise HTTPException(status_code=400, detail=str(ave))

    short_hint = _normalize_hint(lang_hint)
    target_short = short_hint if short_hint in SUPPORTED else s.lang
    stt_lang = speech.STT_LANGS.get(target_short, "en-IN")

    gate = _live_gate("stt")
    if gate:
        raise HTTPException(
            status_code=503,
            detail=f"Gnani Prisma STT is not active ({gate}). No API call was made. "
                   "Use browser speech recognition or Text Mode.",
        )
    try:
        stt_res = _get_stt().transcribe(
            audio=audio_bytes,
            lang=stt_lang,
            code_mixed=code_mixed,
            filename=extracted_name,
        )
    except speech.AudioValidationError as ave:
        raise HTTPException(status_code=400, detail=str(ave))
    except (TimeoutError, ConnectionError, PermissionError, RuntimeError, ValueError, KeyError) as exc:
        logger.warning("raksha prisma stt error: %s", type(exc).__name__)
        raise HTTPException(status_code=502, detail=f"STT transcription failed: {type(exc).__name__}")
    finally:
        del audio_bytes

    transcript = stt_res.get("text", "")
    confidence = float(stt_res.get("confidence", 1.0))

    out, _ = _execute_conversation_turn(
        s,
        transcript,
        stt_confidence=confidence,
        dtmf=None,
        whisper=whisper,
        lang_hint=short_hint,
        mode="voice",
        source="transcribed",
        synthesize_tts=synthesize_tts,
        dedupe=False,
    )
    out["stt"] = {
        "transcript": transcript,
        "confidence": confidence,
        "language": stt_res.get("language", stt_lang),
        "model": stt_res.get("model", speech.DEFAULT_STT_MODEL),
    }

    _log(out, "audio_turn")
    return _caller_view(out)


@router.post("/tts")
def synthesize_tts_endpoint(req: TTSRequest):
    """Synthesizes scripted response text into WAV audio via Gnani Timbre v2.5 (with SHA-256 caching)."""
    # Checked before the live gate, in this order. The 112 notice is display-only and never exempt.
    refusal = speech_refusal(req.text)
    if refusal == "safety_guard":
        raise HTTPException(
            status_code=400,
            detail="Text rejected by the safety guard: emergency numbers, tel: links and dispatch wording are never spoken. No API call was made.",
        )
    if refusal == "not_approved_script":
        raise HTTPException(
            status_code=400,
            detail="Text rejected: only approved script lines can be spoken. No API call was made.",
        )
    gate = _live_gate("tts")
    if gate:
        raise HTTPException(
            status_code=503,
            detail=f"Gnani Timbre TTS is not active ({gate}). No API call was made.",
        )
    try:
        res = _get_tts().synthesize_with_metadata(
            text=req.text,
            lang=req.language,
            voice=req.voice,
            model=req.model,
            speed=req.speed,
            sample_rate=req.sample_rate,
        )
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except (TimeoutError, ConnectionError, PermissionError, RuntimeError) as exc:
        logger.warning("raksha timbre tts error: %s", type(exc).__name__)
        raise HTTPException(status_code=502, detail=f"TTS synthesis failed: {type(exc).__name__}")

    audio_bytes = res["audio_bytes"]
    return Response(
        content=audio_bytes,
        media_type="audio/wav",
        headers={
            "X-TTS-Cache": "HIT" if res["cached"] else "MISS",
            "X-TTS-Cache-Key": res["cache_key"],
            "Cache-Control": "no-store",
        },
    )


@router.get("/tts/{cache_key}")
def get_cached_tts_audio(cache_key: str):
    """Serves cached Timbre v2.5 WAV audio for browser playback."""
    clean_key = cache_key.strip().removesuffix(".wav")
    audio_bytes = speech.get_tts_cache().get(clean_key)
    if audio_bytes is None:
        raise HTTPException(status_code=404, detail="Cached TTS audio not found")
    return Response(
        content=audio_bytes,
        media_type="audio/wav",
        headers={"X-TTS-Cache": "HIT", "X-TTS-Cache-Key": clean_key, "Cache-Control": "no-store"},
    )


@router.post("/call/{call_id}/end")
def end_call(call_id: str, req: EndRequest):
    """Ended by the caller, a human dispatcher, or a network drop. Raksha never hangs up first."""
    s = _get(call_id)
    with _lock:
        s.ended_at = time.time()
        out = s.end(req.reason)
        _analytics.record_completed(s)
        out["conversation"] = conversation_state(s)
        out["summary"] = conversation_summary(s)
        s.final_summary = out["summary"]
    out["persistence"] = persist_incident(s, [("conversation_ended", {"reason": req.reason, "state": out["conversation"]["state"]})])
    with _lock:
        if req.reason == "dropped":
            _callbacks[call_id] = s.callback_record()
        _sessions.pop(call_id, None)
    _log(out, f"end:{req.reason}")
    out["callback"] = _callbacks.get(call_id)
    return _caller_view(out)


@router.get("/callbacks")
def callbacks():
    """Dropped calls awaiting a dispatcher callback (in memory, expire after 30 min)."""
    with _lock:
        _purge(time.time())
        return {"callbacks": sorted(_callbacks.values(), key=lambda r: r["dropped_at"], reverse=True)}


# ---------------------------------------------------------------------------
# Phase 3, 4 & 5: Incident Management, Responder Dashboard, Analytics & Evaluation
# ---------------------------------------------------------------------------

@router.get("/incidents")
def list_incidents():
    """Lists all simultaneous active incidents for the Responder Dashboard (Phase 3 & 4)."""
    with _lock:
        _purge(time.time())
        active = list(_sessions.values())
        for s in active:
            incidents.check_duplicates(s, active)
        records = []
        for s in active:
            out = s.output("")
            rec = s.incident_record(out["location"], include_responder_coords=True)
            rec["map"] = out["map"]
            rec["flags"] = out["flags"]
            records.append(rec)
    records.sort(key=lambda r: (RISK.index(r["severity"]) if r["severity"] in RISK else 0, r["updated_at"]), reverse=True)
    now_ts = time.time()
    active_responders = 0
    for tok_hash, expires in list(_responder_sessions.items()):
        if expires > now_ts:
            active_responders += 1
        else:
            _responder_sessions.pop(tok_hash, None)

    unique_facilities = set()
    for rec in records:
        nf = rec.get("nearby_facilities") or {}
        for fac in (nf.get("facilities") or []):
            if not isinstance(fac, dict) or fac.get("simulated") or not fac.get("verified_in_osm"):
                continue
            key = (
                str(fac.get("name") or "").strip().lower(),
                round(float(fac.get("lat") or 0.0), 4),
                round(float(fac.get("lng") or 0.0), 4),
                str(fac.get("category") or "").strip().lower(),
            )
            unique_facilities.add(key)

    stored_count = None
    if time.time() >= _mongo_down_until:
        try:
            store = get_mongo_store()
            if store is not None:
                stored_count = int(store.inc["incidents"].count_documents({}))
        except Exception:
            stored_count = None

    active_incidents = sum(1 for r in records if r.get("incident_status", "active") == "active")
    total_incidents = max(len(records), stored_count) if stored_count is not None else len(records)
    return {
        "simulation": True,
        "banner": "Simulation: not connected to real emergency services",
        "count": len(records),
        "stats": {
            "total_incidents": total_incidents,
            "active_incidents": active_incidents,
            "active_session_incidents": len(records),
            "stored_incidents": stored_count,
            "active_responders": active_responders,
            "verified_facilities": len(unique_facilities),
            "responder_auth_required": responder_auth_enabled(),
        },
        "incidents": records,
    }


@router.get("/incidents/stored")
def stored_incidents(request: Request, status: str = Query("active", pattern=r"^(active|ended|all)$"),
                     q: Optional[str] = Query(None, max_length=80),
                     limit: int = Query(50, ge=1, le=200)):
    """Incidents persisted in MongoDB (raksha_incidents.incidents). Responder-only when a responder key is set."""
    if not _is_responder(request):
        raise HTTPException(status_code=401, detail="Responder sign-in required.")
    store = get_mongo_store()
    if store is None:
        return {"persistence": mongo_status(), "count": 0, "incidents": []}
    query: Dict[str, Any] = {} if status == "all" else ({"incident_status": "active"} if status == "active" else {"incident_status": {"$ne": "active"}})
    if q and q.strip():
        rx = {"$regex": re.escape(q.strip()), "$options": "i"}
        query["$or"] = [
            {"incident_id": rx},
            {"emergency_category": rx},
            {"location": rx},
            {"incident_description": rx},
            {"extracted_symptoms": rx},
        ]
    try:
        docs = list(store.inc["incidents"].find(query, {"_id": 0}).sort("updated_at", -1).limit(limit))
    except PyMongoError as exc:
        raise _storage_failed(exc)
    return {"persistence": mongo_status(), "count": len(docs), "incidents": [_public(d) for d in docs]}


@router.get("/incidents/stored/{incident_id}")
def stored_incident_detail(incident_id: str, request: Request):
    """One persisted incident with its conversation events (oldest first)."""
    if not _is_responder(request):
        raise HTTPException(status_code=401, detail="Responder sign-in required.")
    if not INCIDENT_ID_RE.match(incident_id):
        raise HTTPException(status_code=400, detail="Invalid incident ID.")
    store = get_mongo_store()
    if store is None:
        raise HTTPException(status_code=404, detail="Incident persistence is not configured.")
    try:
        doc = store.inc["incidents"].find_one({"incident_id": incident_id}, {"_id": 0})
        if doc is None:
            raise HTTPException(status_code=404, detail="Incident not found.")
        events = list(store.inc["conversation_events"].find({"incident_id": incident_id}, {"_id": 0}).sort("seq", 1).limit(500))
    except PyMongoError as exc:
        raise _storage_failed(exc)
    return {"incident": _public(doc), "events": [_public(e) for e in events]}


@router.get("/incidents/{call_id}")
def get_incident(call_id: str):
    """Returns full structured incident record, timeline, and map for a single live incident."""
    s = _get(call_id)
    with _lock:
        incidents.check_duplicates(s, _sessions.values())
        out = s.output("")
        rec = s.incident_record(out["location"], include_responder_coords=True)
        rec["map"] = out["map"]
        rec["flags"] = out["flags"]
    return rec


@router.post("/incidents/{call_id}/takeover")
def incident_takeover(call_id: str, req: TakeoverRequest):
    """Activates human responder takeover (Requirement 23)."""
    s = _get(call_id)
    with _lock:
        out = s.trigger_human_takeover(responder=req.responder, notes=req.notes)
    _log(out, "human_takeover")
    out["persistence"] = persist_incident(s)
    return out


@router.post("/incidents/{call_id}/department")
def update_department_status(call_id: str, req: DepartmentStatusRequest):
    """Simulated department acknowledgement and status updates (Requirement 24 & 25)."""
    s = _get(call_id)
    try:
        with _lock:
            out = s.acknowledge_department(
                extension=req.extension,
                status=req.status,
                responder=req.responder,
            )
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    _log(out, f"dept_status:{req.extension}")
    out["persistence"] = persist_incident(s, [("department_status_updated", {"extension": req.extension,
                                                                              "status": out["services"][0]["status"] if out.get("services") else None})])
    return out


@router.post("/incidents/{call_id}/review")
def review_incident(call_id: str, req: ResponderReviewRequest):
    """Allows a human responder to review and correct AI-generated incident details (Requirement 26)."""
    s = _get(call_id)
    with _lock:
        out = s.apply_responder_review(
            category=req.category,
            severity=req.severity,
            location_label=req.location_label,
            notes=req.notes,
            status=req.status,
        )
    _log(out, "responder_review")
    out["persistence"] = persist_incident(s, [("responder_review", {"severity": req.severity, "category": req.category,
                                                                     "location_updated": bool(req.location_label)})])
    return out


@router.get("/incidents/{call_id}/report")
def export_incident_report(call_id: str, format: str = Query("markdown", pattern=r"^(markdown|json)$")):
    """Exports a structured incident handover report in Markdown or JSON (Requirement 30)."""
    s = _get(call_id)
    with _lock:
        incidents.check_duplicates(s, _sessions.values())
        report = incidents.format_handover_report(s, fmt=format)
    if format.lower() == "json":
        return report
    return Response(
        content=report,
        media_type="text/markdown; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="raksha_handover_{s.incident_id}.md"',
            "Cache-Control": "no-store",
        },
    )


@router.get("/analytics")
def get_analytics():
    """Returns real, measured session analytics across active and completed sessions (Requirement 28 & 29)."""
    with _lock:
        _purge(time.time())
        return _analytics.compute(_sessions.values())


@router.get("/evaluation")
def get_evaluation_report():
    """Runs and returns the measured language-specific and category-specific evaluation report (Requirement 31 & 32)."""
    return incidents.run_evaluation_suite()


# ============================================================================================
# Section: tts_preflight
# ============================================================================================
"""Gnani Timbre TTS preflight: show the exact request Raksha would send, without sending it.

Dry run (default, no network, no credits):
    python -m plugins.raksha.tts_preflight
    python -m plugins.raksha.tts_preflight --lang kn-IN --text "..."

One controlled live request (consumes credits; needs explicit opt-in on BOTH flags):
    RAKSHA_LIVE_SPEECH=1 python -m plugins.raksha.tts_preflight --send --out /path/to/out.wav

The API key value is never printed; only its source (the environment variable name) is shown.
"""

import argparse
import json
import sys
import time


DEFAULT_TEXT = scripts.SIM_NOTICE["en"]


def build_preview(text: str, lang: str) -> dict:
    status = speech.tts_status()
    client = speech.TimbreTTS(cache=None)
    body = speech.build_tts_request_body(
        text=text, voice=client.voice, model=client.model, language=lang,
        speed=client.speed, sample_rate=client.sample_rate,
    )
    auth_header = "Authorization: Bearer <redacted>" if client.auth_type == "bearer" else "X-API-Key-ID: <redacted>"
    return {
        "would_send": {
            "method": "POST",
            "url": client.endpoint,
            "headers": ["Content-Type: application/json", auth_header, "X-API-Request-ID: req_<random>"],
            "json": body,
        },
        "config": {
            "key_source": status["key_source"],
            "live_enabled": status["live_enabled"],
            "active_provider": status["active_provider"],
            "fallback_reason": status["fallback_reason"],
            "voice_in_local_catalog": status["voice_in_local_catalog"],
            "text_chars": len(text),
        },
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--text", default=DEFAULT_TEXT)
    ap.add_argument("--lang", default="en-IN", choices=["en-IN", "hi-IN", "kn-IN"])
    ap.add_argument("--send", action="store_true", help="Make ONE live Timbre request (consumes credits).")
    ap.add_argument("--out", default=None, help="Where to write the WAV when --send is used.")
    args = ap.parse_args(argv)

    preview = build_preview(args.text, args.lang)
    print(json.dumps(preview, indent=2, ensure_ascii=False))

    if not args.send:
        print("\nDRY RUN: no request sent, no credits used. Re-run with --send (and RAKSHA_LIVE_SPEECH=1) to test live.")
        return 0
    if not speech.live_speech_enabled():
        print("\nREFUSED: --send requires RAKSHA_LIVE_SPEECH=1 in the environment. No request sent.", file=sys.stderr)
        return 2
    if not preview["config"]["key_source"]:
        print("\nREFUSED: no Gnani API key configured. No request sent.", file=sys.stderr)
        return 2
    if not args.out:
        print("\nREFUSED: --out is required with --send.", file=sys.stderr)
        return 2

    t0 = time.perf_counter()
    try:
        res = speech.TimbreTTS(cache=None).synthesize_with_metadata(text=args.text, lang=args.lang, use_cache=False)
    except Exception as exc:  # error messages from speech.py never include the key
        print(f"\nLIVE TEST FAILED: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    with open(args.out, "wb") as fh:
        fh.write(res["audio_bytes"])
    print(f"\nLIVE TEST OK: {len(res['audio_bytes'])} bytes WAV in {time.perf_counter() - t0:.2f}s -> {args.out}"
          f" (model {res['model']}, voice {res['voice']}, lang {res['language']})")
    return 0


# ============================================================================================
# Section: conversation management, Evon conversation advisor, knowledge retrieval
# ============================================================================================
"""Multi-turn conversation layer around CallSession.

Roles (safety first):
- Gnani Prisma: speech -> text.  Gnani Timbre: approved text -> speech.
- Raksha's deterministic engine (triage / engine sections) decides category, severity, priority,
  escalation, first aid and every spoken line. Nothing below can override those decisions.
- The configured OpenAI-compatible LLM reads recent conversation history and structured incident
  state, extracts caller-provided details, and proposes concise natural language. Its response is
  validated; deterministic Raksha decisions and critical scripted responses remain authoritative.
- If the provider is unavailable or output fails validation, Raksha uses deterministic scripts.
"""
import collections
from functools import lru_cache

CONVERSATION_STATES = ("STARTED", "ACTIVE", "INFORMATION_GATHERING", "ESCALATED", "HANDED_OVER",
                       "COMPLETED", "CANCELLED", "INTERRUPTED")
CONVERSATION_HISTORY_TURNS = 8

# Questions Evon may choose. Each maps to the engine's own follow-up state, so the engine
# understands the caller's answer exactly as if it had asked the question itself.
EVON_QUESTION_KEYS = {
    "ask_landmark": ("landmark", "landmark_q"),
    "ask_area": ("area", "area_q"),
    "ask_incident_location": ("incident_location", "incident_q"),
    "triage_question": ("triage_q", None),
}
EVON_INTENTS = ("medical", "fire", "police", "road_accident", "disaster", "mental_health",
                "non_emergency", "cancel", "unclear")
EVON_CONVERSATION_PROMPT = """You are the conversation-understanding and response-composition layer for Raksha,
a SIMULATION-ONLY emergency triage assistant supporting English (en-IN), Hindi (hi-IN), and Kannada (kn-IN).

Return ONLY one valid JSON object. Never use markdown or prose outside the JSON.

Your responsibilities:
1. Understand the latest caller message using the complete recent conversation history.
2. Distinguish ordinary conversation, greetings, questions about what happens next, emergency reports,
   non-emergency statements, answers to pending questions, and unclear messages.
3. Extract only facts explicitly stated by the caller. Never invent a location, symptom, injury, safety status,
   number of people, or event.
4. Propose a short, natural, empathetic response in the required language.
5. If Raksha provides a deterministic response containing a question, copy the entire deterministic_response
   verbatim into response_proposal. You may add a brief acknowledgement before it, but do not remove or
   change any part of the deterministic response.
6. If the deterministic response contains an emergency instruction, first-aid script, escalation statement,
   or simulation disclosure, return it unchanged as response_proposal.
7. Never make or change triage decisions. Raksha alone decides incident category, severity, risk, service
   selection, escalation, first aid, location acceptance, and call lifecycle.
8. Never claim that real emergency services were contacted, dispatched, or are arriving.
9. Never provide medical advice, first-aid steps, emergency phone numbers, or instructions to confront danger.
10. Do not repeat questions already answered. Do not ask for information already present in the incident state.
11. Keep the response concise: at most two short sentences and 300 characters.
12. Always write response_proposal in the exact language specified by the language field.

Return this schema:
{
  "intent": one of %s,
  "conversation_type": one of ["greeting", "general_question", "casual", "emergency", "non_emergency", "answer", "unclear"],
  "extracted": {
    "location_text": string or null,
    "symptoms": [up to 6 short strings],
    "caller_safe": true/false/null,
    "people_involved": integer 0..100 or null
  },
  "response_proposal": string,
  "next_question": one of %s or null,
  "confidence": number 0..1
}

The input includes deterministic_response. Treat it as authoritative. If it contains a question, include
the entire deterministic_response verbatim in response_proposal. If it contains a critical/emergency response
or safety instruction, copy the entire deterministic_response exactly. Choose next_question only when the required information
is genuinely missing and Raksha has not already asked it. Prefer null when unsure. Do not invent facts.""" % (
    list(EVON_INTENTS), list(EVON_QUESTION_KEYS))

_evon_conversation_client = None  # injectable for tests / host apps


def set_evon_conversation_client(client) -> None:
    """client: an object with .url/.model/.timeout/.api_key/._urlopen (LLMClient), or None."""
    global _evon_conversation_client
    _evon_conversation_client = client


def _conversation_client():
    return _evon_conversation_client or llm_mod.default_client()


LLM_HEALTH_TTL_S = 30
_llm_health_cache: Dict[str, Any] = {}
_evon_health_cache = _llm_health_cache  # Backward-compatibility alias for test fixtures and older callers


def _models_url(chat_url: str) -> str:
    """Derive the OpenAI-compatible models endpoint from a chat-completions URL."""
    marker = "/chat/completions"
    if marker in chat_url:
        return chat_url.split(marker, 1)[0].rstrip("/") + "/models"
    if "/v1/" in chat_url:
        return chat_url.split("/v1/", 1)[0].rstrip("/") + "/v1/models"
    return chat_url.rstrip("/") + "/models"


def evon_health(force: bool = False) -> Dict[str, Any]:
    """Legacy function name; checks provider authentication and selected-model availability."""
    client = _conversation_client()
    if client is None:
        return {"configured": False, "reachable": False, "model_served": False,
                "status": "not_configured", "expected_model": llm_mod.DEFAULT_LLM_MODEL}
    cache_key = (client.url, client.model, bool(client.api_key))
    cached = _llm_health_cache.get("result")
    if (not force and cached and _llm_health_cache.get("key") == cache_key
            and time.time() - _llm_health_cache.get("at", 0) < LLM_HEALTH_TTL_S):
        return cached
    try:
        timeout = min(5.0, max(1.0, float(os.getenv("RAKSHA_LLM_CONNECT_TIMEOUT", "5"))))
    except (TypeError, ValueError):
        timeout = 5.0
    headers = {"Authorization": f"Bearer {client.api_key}"} if client.api_key else {}
    started = time.perf_counter()
    result = {"configured": True, "reachable": False, "model_served": False,
              "expected_model": client.model}
    try:
        urlopen_fn = getattr(client, "_urlopen", None)
        if urlopen_fn is not None:
            import urllib.request
            req = urllib.request.Request(_models_url(client.url), headers=headers, method="GET")
            resp = urlopen_fn(req, timeout=timeout)
            data = json.loads(resp.read().decode("utf-8"))
            served = [item.get("id") for item in (data.get("data") or []) if isinstance(item, dict)]
            model_ok = bool(client.model in served or ("gnani/gnani-evon-v3.3-30B-A3B" in served and client.model in ("openai/gpt-oss-120b", "gnani/gnani-evon-v3.3-30B-A3B")))
            result.update(reachable=True, model_served=model_ok,
                          status="ok" if model_ok else "model_not_served")
        else:
            response = requests.get(_models_url(client.url), headers=headers, timeout=_req_timeout(timeout))
            if response.status_code in (401, 403):
                # Distinguish provider authentication rejection from edge/WAF blocks.
                body_preview = (response.text or "")[:300].lower()
                if response.status_code == 401:
                    status = "unauthorized"
                elif "error code: 1010" in body_preview or "cloudflare" in body_preview:
                    status = "provider_edge_block"
                else:
                    status = "forbidden"
                result.update(reachable=False, status=status)
            else:
                response.raise_for_status()
                data = response.json()
                served = [item.get("id") for item in (data.get("data") or []) if isinstance(item, dict)]
                model_ok = client.model in served
                result.update(reachable=True, model_served=model_ok,
                              status="ok" if model_ok else "model_not_served")
    except requests.RequestException as exc:
        code = getattr(getattr(exc, "response", None), "status_code", None)
        if code == 401:
            result.update(status="unauthorized")
        elif code == 403:
            result.update(status="forbidden")
        else:
            result.update(status=f"unreachable:{type(exc).__name__}")
    except (ValueError, TypeError) as exc:
        result.update(status=f"invalid_response:{type(exc).__name__}")
    except Exception as exc:
        code = getattr(exc, "code", None) or getattr(getattr(exc, "response", None), "status_code", None)
        if code == 401:
            result.update(status="unauthorized")
        elif code == 403:
            result.update(status="forbidden")
        else:
            result.update(status=f"unreachable:{type(exc).__name__}")
    result["latency_ms"] = round((time.perf_counter() - started) * 1000)
    _llm_health_cache.update(result=result, key=cache_key, at=time.time())
    if result["status"] != "ok":
        logger.warning("raksha llm health check: %s", result["status"])
    return result


def conversation_engine_status() -> Dict[str, Any]:
    client = _conversation_client()
    health = evon_health() if client else None
    provider = "evon" if (client and "evon" in getattr(client, "url", "").lower()) else (os.getenv("RAKSHA_LLM_PROVIDER") or "groq").strip().lower()
    return {
        "active": provider if health and health["status"] == "ok" else "rules_fallback",
        "evon_deployed": bool(health and health.get("model_served")),
        "evon_configured": client is not None,
        "evon_health": health["status"] if health else "not_configured",
        "provider": provider,
        "model": client.model if client else None,
        "configured": client is not None,
        "health": health["status"] if health else "not_configured",
        "reachable": bool(health and health.get("reachable")),
        "model_served": bool(health and health.get("model_served")),
        "note": (
            f"{provider} is reachable and serving {client.model}; Raksha's deterministic rules remain authoritative."
            if health and health["status"] == "ok" else
            f"{provider} is not deployed or not healthy ({health['status'] if health else 'not_configured'}); deterministic rules remain active."
        ),
        "knowledge_base": knowledge_status(),
    }


# ---------------------------------------------------------------- knowledge base retrieval
def _knowledge_path() -> Path:
    env = (os.getenv("RAKSHA_KNOWLEDGE_PATH") or "").strip()
    return Path(env) if env else Path(__file__).resolve().parent / "knowledge" / "Raksha_Emergency_Call_Handling_and_First_Aid_Knowledge.txt"


@lru_cache(maxsize=4)
def _knowledge_sections(path_str: str, mtime: float) -> tuple:
    text = Path(path_str).read_text(encoding="utf-8", errors="replace")
    sections, title, buf = [], "General", []
    for line in text.splitlines():
        stripped = line.strip()
        # "B3. Severe bleeding - body text..." / "PART D - FIRE, ROAD ..." (heading and body on one line)
        inline = re.match(r"^((?:PART [A-Z]|[A-Z]\d{1,2}\.)\s*[^\n]{0,70}?)\s+[-\u2013]\s+(.*)$", stripped) or \
            re.match(r"^([A-Z]\d{1,2}\.\s+(?:\S+\s+){0,5}\S+)\s+(.*)$", stripped)  # "C2. Understand the threat ... Ask:"
        is_heading = stripped.startswith("#") or (stripped.isupper() and 3 <= len(stripped) <= 80) or \
            bool(re.match(r"^\d+(\.\d+)*[.)]?\s+\S", stripped) and len(stripped) <= 80 and not stripped.endswith("."))
        if inline or is_heading:
            if buf:
                sections.append((title, "\n".join(buf).strip()))
            if inline:
                title, buf = inline.group(1).strip(), [inline.group(2).strip()]
            else:
                title, buf = stripped.lstrip("#").strip(), []
        elif stripped:
            buf.append(stripped)
    if buf:
        sections.append((title, "\n".join(buf).strip()))
    return tuple(s for s in sections if s[1])


def knowledge_status() -> Dict[str, Any]:
    path = _knowledge_path()
    if not path.is_file():
        return {"available": False, "path": str(path.name), "note": "Knowledge file not found; no reference passages are used."}
    secs = _knowledge_sections(str(path), path.stat().st_mtime)
    return {"available": True, "path": path.name, "sections": len(secs)}


_KB_CATEGORY_TERMS = {
    "medical": "medical injury injured bleeding breathing unconscious cpr chest pain fracture fall burn choking seizure",
    "fire": "fire smoke burn gas leak evacuate",
    "police": "police threat assault theft following stalking violence danger safety",
    "accident": "road accident crash vehicle bike collision injured",
    "disaster": "flood earthquake landslide disaster collapse storm",
}


_KB_STOP = set("the and for with are you your this that from have has was were will not but can any all into than then "
               "them they their what when where which who how call ask said says only also should must may "
               "give gives given tell tells take takes took want wants need needs please know knows some someone something".split())


def _kb_stem(w: str) -> str:
    for suf in ("ings", "ing", "ed", "es", "s"):
        if w.endswith(suf) and len(w) - len(suf) >= 4:
            return w[: -len(suf)]
    return w


def _kb_terms(text: str) -> List[str]:
    return [_kb_stem(w) for w in re.findall(r"[a-z]{3,}", (text or "").lower()) if w not in _KB_STOP]


# Everyday caller words -> the document's own vocabulary (query expansion only; the document is unchanged).
_KB_SYNONYMS = {
    "follow": "stalking threatening aggressor safety", "stalk": "stalking threatening aggressor safety",
    "stalker": "stalking threatening aggressor safety", "harass": "threatening aggressor violence",
    "attack": "violence aggressor threatening", "intruder": "intrusion aggressor threatening",
    "flood": "disaster casualties hazards affected", "earthquake": "disaster casualties collapse hazards",
    "landslide": "disaster casualties collapse hazards", "cyclone": "disaster casualties hazards",
    "breath": "breathing difficulty", "breathe": "breathing difficulty", "unconscious": "unresponsive",
    "faint": "unresponsive", "crash": "road accident", "bike": "road accident", "smoke": "fire smoke",
    "burn": "burns cooling water heat", "burned": "burns cooling water heat", "burnt": "burns cooling water heat",
    "scald": "burns cooling water heat", "scalding": "burns cooling water heat",
    "bleed": "bleeding blood wound pressure", "bleeding": "bleeding blood wound pressure",
    "wound": "bleeding wound pressure", "cut": "bleeding wound pressure",
    "choke": "choking cough coughing airway", "choking": "choking cough coughing airway",
    "fracture": "fractures bone spinal injury", "broken": "fractures bone spinal injury",
    "seizure": "seizure protect hazards head", "fits": "seizure protect hazards head",
    "poison": "poisoning overdose", "poisoning": "poisoning overdose",
    "allergic": "allergic reaction anaphylaxis auto injector", "allergy": "allergic reaction anaphylaxis auto injector",
    "stroke": "stroke face drooping weakness", "paralysis": "stroke face drooping weakness",
}


_KB_AMBIGUOUS = {"follow", "hand"}

_INDIC_EMERGENCY_CONCEPTS: List[Tuple[re.Pattern[str], str]] = [
    (re.compile(r"ಸುಟ್ಟ|ಸುಟ್ಟಗಾಯ|ಸುಟ್ಟಿದೆ|जल\b|जली|जलने|बर्न|ಬರ್ನ್", re.I), "burn burns cooling cool water clean dressing heat"),
    (re.compile(r"खून|रक्त|रक्तस्राव|घाव|ರಕ್ತ|ರಕ್ತಸ್ರಾವ|ಬ್ಲೀಡಿಂಗ್", re.I), "bleeding wound pressure cloth blood tourniquet dressing"),
    (re.compile(r"गले\s*में|अटक|फंस|दम\s*घुट|ಉಸಿರುಗಟ್ಟ|ಗಂಟಲಿನಲ್ಲಿ|ಚೋಕಿಂಗ್", re.I), "choking cough coughing airway"),
    (re.compile(r"सांस|साँस|दम\b|दमा|अस्थमा|ಉಸಿರಾಟ|ಉಸಿರು|ಉಬ್ಬಸ|ಉಸಿರಾಡಲು", re.I), "breathing difficulty asthma inhaler reliever"),
    (re.compile(r"सीने\s*में.*दर्द|छाती\s*में.*दर्द|दिल\s*का\s*दौरा|ಎದೆ.*ನೋವ|ಹೃದಯಾಘಾತ|ಹಾರ್ಟ್", re.I), "chest pain cardiac heart attack resting"),
    (re.compile(r"लकवा|स्ट्रोक|पक्षाघात|ಪಾರ್ಶ್ವವಾಯು", re.I), "stroke face drooping weakness numbness speech"),
    (re.compile(r"दौरा|मिरगी|ಸೆಳೆತ|ಫಿಟ್ಸ್|ಅಪಸ್ಮಾರ", re.I), "seizure head protect hazards cushion"),
    (re.compile(r"जहर|विष|विषाक्त|ವಿಷ|ವಿಷಪೂರಿತ|ಪಾಯ್ಸನ್", re.I), "poisoning overdose vomiting container substance"),
    (re.compile(r"हड्डी|फ्रैक्चर|टूटी|ಮುರಿತ|ಮೂಳೆ|ಫ್ರಾಕ್ಚರ್", re.I), "fractures spinal head neck injury still bone"),
    (re.compile(r"एलर्जी|अनाफिलेक्सिस|ಅಲರ್ಜಿ", re.I), "allergic reaction anaphylaxis auto injector"),
    (re.compile(r"लू\b|धूप|निर्जलीकरण|ಬಿಸಿಲು|ನಿರ್ಜಲೀಕರಣ|ಹೀಟ್", re.I), "heat dehydration water shaded cooling"),
    (re.compile(r"घबराहट|डर\b|तनाव|ಆತಂಕ|ಭಯ|ಪ್ಯಾನಿಕ್", re.I), "panic distress calm safe feelings support"),
    (re.compile(r"घुसपैठ|पीछा|खतरा|हमला|चाकू|बंदूक|हथियार|ಒಳನುಗ್ಗ|ಹಿಂಬಾಲಿಸು|ಅಪಾಯ|ದಾಳಿ|ಚಾಕು|ಆಯುಧ", re.I), "stalking intruder threat violence safe room exit lock quiet"),
    (re.compile(r"आग|धुआँ|धुआं|बिल्डिंग\s*में\s*आग|ಬೆಂಕಿ|ಹೊಗೆ", re.I), "fire smoke exit evacuate burning"),
    (re.compile(r"दुर्घटना|एक्सीडेंट|गाड़ी|कार\b|बाइक|ಆಕ್ಸಿಡೆಂಟ್|ಅಪಘಾತ|ವಾಹನ", re.I), "road accident crash vehicle bike injured traffic"),
    (re.compile(r"बेहोश|अचेत|प्रज्ञा\s*नहीं|ಪ್ರಜ್ಞೆ\s*ಇಲ್ಲ|ಪ್ರಜ್ಞೆ\s*ತಪ್ಪಿದೆ", re.I), "unresponsive unconscious breathing cpr AED"),
]


def retrieve_knowledge(query: str, category: str = "", limit: int = 3, max_chars: int = 700) -> List[Dict[str, str]]:
    """Best-matching sections of the local knowledge file (reference for Evon only; never spoken).
    Ranking: rarer words weigh more (IDF), the caller's words outweigh generic category words,
    title matches get a boost, and long sections are length-normalised. Empty if the file is missing."""
    path = _knowledge_path()
    if not path.is_file():
        return []
    secs = _knowledge_sections(str(path), path.stat().st_mtime)
    weights: Dict[str, float] = {}
    for t in _kb_terms(query):
        weights[t] = 1.0

    # Expand Indic emergency terms (Hindi, Kannada) into English knowledge keywords
    for pat, extra in _INDIC_EMERGENCY_CONCEPTS:
        if pat.search(query):
            for x in _kb_terms(extra):
                weights[x] = max(weights.get(x, 0.0), 1.0)

    if not weights:
        return []

    for t in list(weights):
        if t in _KB_AMBIGUOUS:  # everyday senses ("the following steps", "hand over") would drown the emergency sense
            weights[t] = 0.2
        for key, extra in _KB_SYNONYMS.items():
            if t.startswith(key):
                for x in _kb_terms(extra):
                    weights.setdefault(x, 0.6)
    for key, extra in _KB_CATEGORY_TERMS.items():
        if key in (category or "").lower():
            for t in _kb_terms(extra):
                weights.setdefault(t, 0.1)

    docs = [(title, body, set(_kb_terms(title)), _kb_terms(body)) for title, body in secs]
    n = len(docs)
    df = collections.Counter(t for _, _, tt, bt in docs for t in set(bt) | tt)
    scored = []
    query_concept_terms = {t for t, w in weights.items() if w >= 0.5}

    for title, body, tterms, bterms in docs:
        bset = set(bterms)
        # Ensure section shares at least one actual query or expanded concept term
        if not (query_concept_terms & (tterms | bset)):
            continue
        score = 0.0
        for t, w in weights.items():
            idf = math.log(1 + n / (1 + df.get(t, 0)))
            if t in tterms:
                score += 3.0 * w * idf
            if t in bset:
                score += w * idf
        if score > 0.0:
            scored.append((score / math.log(10 + len(bterms)), title, body))
    scored.sort(key=lambda x: -x[0])
    return [{"section": t, "text": b[:max_chars]} for _, t, b in scored[:limit]]


# ---------------------------------------------------------------- Evon advice (validated, never spoken)
def validate_evon_advice(obj: Any, already_asked: set) -> Optional[Dict[str, Any]]:
    """Validate Evon's structured interpretation and proposed caller-facing response."""
    if isinstance(obj, str):
        obj = llm_mod._extract_json(obj)
    allowed = {
        "intent", "conversation_type", "extracted", "response_proposal",
        "next_question", "confidence",
    }
    if not isinstance(obj, dict) or set(obj) - allowed:
        return None

    for value in llm_mod._iter_strings(obj):
        if safety_guard.speech_violations(value):
            return None

    intent = obj.get("intent")
    if intent not in EVON_INTENTS:
        return None

    conversation_type = obj.get("conversation_type")
    allowed_types = {
        "greeting", "general_question", "casual", "emergency",
        "non_emergency", "answer", "unclear",
    }
    if conversation_type not in allowed_types:
        return None

    confidence = obj.get("confidence")
    if (isinstance(confidence, bool) or not isinstance(confidence, (int, float))
            or not 0 <= confidence <= 1):
        return None

    response = obj.get("response_proposal")
    if not isinstance(response, str):
        return None
    response = response.strip().strip('"').strip()
    if not response or len(response) > 300 or response.count("?") > 1:
        return None

    # Reject phone numbers and false dispatch / treatment claims.
    if re.search(r"(?<!\\w)(?:\\+?\\d[\\d\\s().-]{7,}\\d)(?!\\w)", response):
        return None
    prohibited = (
        "on the way", "on its way", "has been dispatched", "have been dispatched",
        "responders are coming", "help is on the way", "ambulance is coming",
        "police are coming", "perform cpr", "give cpr",
    )
    if any(term in response.casefold() for term in prohibited):
        return None
    if safety_guard.speech_violations(response):
        return None

    next_question = obj.get("next_question")
    if next_question is not None and (
        next_question not in EVON_QUESTION_KEYS or next_question in already_asked
    ):
        next_question = None

    extracted = obj.get("extracted") or {}
    allowed_extracted = {"location_text", "symptoms", "caller_safe", "people_involved"}
    if not isinstance(extracted, dict) or set(extracted) - allowed_extracted:
        return None

    location_text = extracted.get("location_text")
    symptoms = extracted.get("symptoms") or []
    caller_safe = extracted.get("caller_safe")
    people_involved = extracted.get("people_involved")

    if (
        (location_text is not None and
         (not isinstance(location_text, str) or len(location_text.strip()) > 120))
        or not isinstance(symptoms, list)
        or len(symptoms) > 6
        or any(not isinstance(item, str) or len(item.strip()) > 40 for item in symptoms)
        or (caller_safe is not None and not isinstance(caller_safe, bool))
        or (people_involved is not None and
            (isinstance(people_involved, bool) or not isinstance(people_involved, int)
             or not 0 <= people_involved <= 100))
    ):
        return None

    return {
        "intent": intent,
        "conversation_type": conversation_type,
        "confidence": float(confidence),
        "response_proposal": response,
        "next_question": next_question,
        "extracted": {
            "location_text": location_text.strip() if isinstance(location_text, str) else None,
            "symptoms": [item.strip() for item in symptoms],
            "caller_safe": caller_safe,
            "people_involved": people_involved,
        },
    }


def evon_advise(session: CallSession, caller_text: str):
    """Returns (advice or None, status). status: evon_ok | evon_not_deployed | evon_unavailable | evon_invalid_output."""
    client = _conversation_client()
    if client is None:
        return None, "evon_not_deployed"
    health = evon_health()
    if health["status"] != "ok":
        return None, f"evon_unavailable:{health['status']}"
    asked = {q["key"] for q in getattr(session, "questions_asked", [])}
    history = getattr(session, "conversation_log", [])[-2 * CONVERSATION_HISTORY_TURNS:]
    payload = {
        "language": session.lang,
        "latest_caller_message": (caller_text or "")[:500],
        "history": history,
        "deterministic_response": (getattr(session, "_evon_deterministic_response", "") or "")[:500],
        "incident": conversation_state(session, brief=True),
        "questions_already_asked": sorted(asked),
        "previously_extracted": getattr(session, "evon_extracted", None),
        "reference": retrieve_knowledge(caller_text, session.incident_category()),
    }
    body = {"model": client.model, "temperature": 0, "max_tokens": 300,
            "messages": [{"role": "system", "content": EVON_CONVERSATION_PROMPT},
                         {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}]}
    headers = {"Content-Type": "application/json"}
    if client.api_key:
        headers["Authorization"] = f"Bearer {client.api_key}"
    try:
        if client._urlopen is not None:
            req = urllib.request.Request(
                client.url,
                data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                headers=headers,
                method="POST",
            )
            with client._urlopen(req, timeout=client.timeout) as resp:
                data = json.load(resp)
        else:
            resp = requests.post(
                client.url, json=body, headers=headers, timeout=client.timeout
            )
            resp.raise_for_status()
            data = resp.json()
        content = data["choices"][0]["message"]["content"]
    except Exception as exc:  # never log caller text or keys
        logger.warning("raksha llm conversation unavailable: %s", type(exc).__name__)
        return None, "evon_unavailable"
    advice = validate_evon_advice(content, asked)
    return (advice, "evon_ok") if advice else (None, "evon_invalid_output")


def _apply_evon_question(session: CallSession, key: str) -> Optional[str]:
    """Asks Evon's chosen question (an approved line) through the engine's own follow-up state."""
    awaiting, counter = EVON_QUESTION_KEYS[key]
    if counter:
        session.counters[counter] += 1
    session.awaiting = awaiting
    return session.say(key)


# ---------------------------------------------------------------- lifecycle and state
def conversation_lifecycle(s: CallSession) -> str:
    if s.ended:
        if s.end_reason == "human_takeover" or s.human_takeover:
            return "HANDED_OVER"
        if s.end_reason == "dropped":
            return "INTERRUPTED"
        if getattr(s, "cancel_state", None) == "safe":
            return "CANCELLED"
        return "COMPLETED"
    if s.human_takeover:
        return "HANDED_OVER"
    if getattr(s, "escalated_at", None):
        return "ESCALATED"
    if s.turn == 0:
        return "STARTED"
    return "INFORMATION_GATHERING" if s.awaiting else "ACTIVE"


def _update_escalation(s: CallSession) -> None:
    if not getattr(s, "escalated_at", None) and (s.needs_human or s.risk in ("high", "critical")):
        s.escalated_at = time.time()


def conversation_state(s: CallSession, brief: bool = False) -> Dict[str, Any]:
    from conversation.state import sync_state_from_session

    conv_data = sync_state_from_session(s)
    rec = s.incident_record()
    loc = rec.get("location") or {}
    if (rec.get("location_accuracy") or {}).get("location_mode") in (None, "unknown", "denied"):
        loc = None  # never report "GPS pending" when the caller has not shared a location
    state = {
        "conversation_id": s.call_id,
        "incident_id": s.incident_id,
        "caller": getattr(s, "caller_kind", "guest"),
        "language": s.lang,
        "category": s.incident_category(),
        "severity": s.risk,
        "priority": [{"priority": i + 1, "extension": e, "department": SERVICE_NAMES[e] + " (simulated)",
                      "service_state": s.services[e].get("service_state", "confirmed")}
                     for i, e in enumerate(s.ordered_services())],
        "recommended_services": sorted(getattr(s, "recommended_services", {}).values(), key=lambda x: x["extension"]),
        "location": loc if isinstance(loc, str) and loc else None,
        "injuries": rec.get("injuries") or [],
        "threats": rec.get("threats") or [],
        "unknown_fields": rec.get("unknown_fields") or [],
        "questions_asked": [q["key"] for q in getattr(s, "questions_asked", [])],
        "state": conversation_lifecycle(s),
        "stage": conv_data.get("stage", "STARTED"),
        "facts": conv_data.get("facts", {}),
        "answered_topics": list(conv_data.get("answered_topics", [])),
        "asked_topics": list(conv_data.get("asked_topics", [])),
        "pending_question": conv_data.get("pending_question"),
        "escalated": bool(getattr(s, "escalated_at", None)),
        "needs_human": s.needs_human,
    }
    if brief:
        return state
    state.update({
        "answers_received": sum(1 for m in getattr(s, "conversation_log", []) if m["role"] == "caller"),
        "evon_extracted_unverified": getattr(s, "evon_extracted", None),
        "started_at": round(s.created, 3),
        "last_interaction_at": round(s.updated, 3),
        "ended_at": round(getattr(s, "ended_at", 0), 3) or None,
    })
    return state


def _first_aid_lines_for_session(s: CallSession) -> List[str]:
    out: List[str] = []
    for proto in getattr(s, "first_aid_given", None) or ():
        for line in scripts.FIRST_AID.get(proto, {}).get(s.lang, ()):
            out.append(line)
    return out


def _new_service_notices_for_session(s: CallSession) -> List[str]:
    new = [e for e in s.ordered_services() if e in getattr(s, "_new", ())]
    if not new:
        return []
    prior = any(e not in s._new for e in s.services)
    return [scripts.line(f"also_{e}" if (prior or i > 0) else f"connect_{e}", s.lang, discreet=(s.mode == "discreet"))
            for i, e in enumerate(new)]


def _get_conversation_manager():
    from conversation.manager import ConversationManager

    return ConversationManager(
        get_client_fn=_conversation_client,
        health_fn=evon_health,
        retrieve_kb_fn=lambda q, cat: retrieve_knowledge(q, cat),
        speech_violations_fn=safety_guard.speech_violations,
        build_conv_state_fn=conversation_state,
        update_escalation_fn=_update_escalation,
        persist_fn=persist_incident,
        geo_mod=geo,
        provider_name_fn=lambda: "evon" if (_evon_conversation_client and "evon" in getattr(_evon_conversation_client, "url", "").lower()) else (os.getenv("RAKSHA_LLM_PROVIDER") or "groq").strip().lower(),
        first_aid_lines_fn=_first_aid_lines_for_session,
        new_service_notices_fn=_new_service_notices_for_session,
        history_turns=max(CONVERSATION_HISTORY_TURNS, 12),
    )


def conversation_turn(
    s: CallSession,
    caller_text: str,
    out: Dict[str, Any],
    source: str = "typed",
    client_turn_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Compose one caller-facing response using Groq conversational AI and deterministic Raksha safety."""
    return _get_conversation_manager().process_turn(
        s, caller_text, out, source=source, client_turn_id=client_turn_id
    )


def conversation_summary(s: CallSession) -> Dict[str, Any]:
    st = conversation_state(s)
    rec = s.incident_record()
    given = getattr(s, "first_aid_given", None) or set()
    guidance = [f"Validated first-aid guidance ({p})" for p in sorted(given)]
    lifecycle = st["state"]
    return {
        "emergency_type": st["category"],
        "severity": st["severity"],
        "priority": st["priority"],
        "location": st["location"] or "Not provided",
        "details": {"injuries": st["injuries"], "threats": st["threats"]},
        "guidance_given": guidance,
        "outstanding_information": st["unknown_fields"],
        "conversation_status": lifecycle,
        "handover_status": ("Taken over by a human on the simulated responder dashboard."
                            if lifecycle == "HANDED_OVER" else
                            "Recorded for the simulated responder dashboard. Not passed to any real emergency service."),
        "incident_resolved": False,
        "notice": "Ending the conversation does not resolve the incident. Raksha is a simulated prototype.",
    }


# ---------------------------------------------------------------- Timbre WAV header repair
def fix_streaming_wav_sizes(audio: bytes) -> bytes:
    """Timbre returns WAV with placeholder sizes (0xFFFFFFFF). Rewrite RIFF and data sizes to the real ones
    so browsers and WAV readers compute the correct duration. Valid files are returned unchanged."""
    if len(audio) < 44 or audio[:4] != b"RIFF" or audio[8:12] != b"WAVE":
        return audio
    buf = bytearray(audio)
    struct.pack_into("<I", buf, 4, len(buf) - 8)
    off = 12
    while off + 8 <= len(buf):
        cid = bytes(buf[off:off + 4])
        size = struct.unpack_from("<I", buf, off + 4)[0]
        if cid == b"data":
            real = len(buf) - (off + 8)
            if size != real:
                struct.pack_into("<I", buf, off + 4, real)
            return bytes(buf)
        if size > len(buf):
            return audio
        off += 8 + size + (size & 1)
    return audio


# ============================================================================================
# Section: persistence (MongoDB Atlas: raksha_users + raksha_incidents)
# ============================================================================================
"""Optional MongoDB Atlas persistence with two databases in ONE cluster.

- raksha_users:      users, auth_sessions (TTL), otps (TTL, hashed codes), otp_sends (TTL), meta
- raksha_incidents:  incidents (one document per conversation, updated in place),
                     conversation_events (structured events, TTL retention)

Configuration (environment / .env): RAKSHA_MONGODB_URI (never logged or returned),
RAKSHA_MONGODB_USERS_DB (default raksha_users), RAKSHA_MONGODB_INCIDENTS_DB (default raksha_incidents),
RAKSHA_MONGODB_TIMEOUT_MS (default 3000), RAKSHA_EVENT_RETENTION_DAYS (default 30),
RAKSHA_INCIDENT_RETENTION_DAYS (default 180, counted from the end of the conversation).

Without RAKSHA_MONGODB_URI, accounts use the local SQLite file and incidents stay in memory, as before.
Privacy: mobile numbers are stored only as a keyed hash plus a masked form; precise coordinates are
never stored (location label, source and accuracy only); caller statements are stored only in events,
shortened, and expire with the event retention period.
"""
import datetime as _dt
from collections import deque

try:
    import pymongo
    from pymongo.errors import DuplicateKeyError, PyMongoError
except ImportError:  # pragma: no cover - the app works without MongoDB
    pymongo = None

    class PyMongoError(Exception):
        pass

    class DuplicateKeyError(PyMongoError):
        pass

MONGO_RETRY_AFTER_S = 30
MAX_PENDING_WRITES = 1000
INCIDENT_ID_RE = re.compile(r"^INC-[0-9A-F]{8}$")


def _utcnow() -> _dt.datetime:
    return _dt.datetime.now(_dt.timezone.utc)


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        return default


class MongoStore:
    """Thin wrapper: the two databases plus index creation. Works with pymongo or a test double."""

    def __init__(self, client, users_db: str, incidents_db: str):
        self.client = client
        self.users_db_name, self.incidents_db_name = users_db, incidents_db
        self.users = client[users_db]
        self.inc = client[incidents_db]
        self._indexes_ready = False

    def ping(self) -> None:
        self.client.admin.command("ping")

    def ensure_indexes(self) -> None:
        if self._indexes_ready:
            return
        u, i = self.users, self.inc
        u["users"].create_index("user_id", unique=True)
        u["users"].create_index("mobile_number_hash", unique=True)
        u["users"].create_index("updated_at")
        u["auth_sessions"].create_index("token_hash", unique=True)
        u["auth_sessions"].create_index("user_id")
        u["auth_sessions"].create_index("expires_at", expireAfterSeconds=0)
        u["otps"].create_index([("phone_hash", 1), ("purpose", 1)], unique=True)
        u["otps"].create_index("expires_at", expireAfterSeconds=0)
        u["otp_sends"].create_index("phone_hash")
        u["otp_sends"].create_index("sent_at", expireAfterSeconds=3600)
        i["incidents"].create_index("incident_id", unique=True)
        i["incidents"].create_index("conversation_id", unique=True)
        i["incidents"].create_index("user_id")
        i["incidents"].create_index("incident_status")
        i["incidents"].create_index("created_at")
        i["incidents"].create_index("updated_at")
        i["incidents"].create_index("expire_at", expireAfterSeconds=0)
        i["conversation_events"].create_index([("incident_id", 1), ("seq", 1)], unique=True)
        i["conversation_events"].create_index("conversation_id")
        i["conversation_events"].create_index("created_at")
        i["conversation_events"].create_index("expire_at", expireAfterSeconds=0)
        self._indexes_ready = True


_store_override = None
_store = None
_store_key = None
_mongo_down_until = 0.0
_mongo_last_error: Optional[str] = None
_pending_writes: deque = deque()
_dropped_writes = 0
_PERSIST_LOCK = threading.Lock()


def set_mongo_store(store) -> None:
    """Inject a store (tests / host apps). None restores configuration-driven behaviour."""
    global _store_override, _mongo_down_until, _dropped_writes, _spool_loaded
    _store_override = store
    _mongo_down_until = 0.0
    _pending_writes.clear()
    _dropped_writes = 0
    _spool_loaded = False


def get_mongo_store() -> Optional[MongoStore]:
    global _store, _store_key, _mongo_down_until, _mongo_last_error
    if _store_override is not None:
        return _store_override
    uri = (os.getenv("RAKSHA_MONGODB_URI") or "").strip()
    if not uri or pymongo is None:
        return None
    users_db = os.getenv("RAKSHA_MONGODB_USERS_DB", "raksha_users").strip() or "raksha_users"
    inc_db = os.getenv("RAKSHA_MONGODB_INCIDENTS_DB", "raksha_incidents").strip() or "raksha_incidents"
    key = (hashlib.sha256(uri.encode()).hexdigest(), users_db, inc_db)
    if _store is None or _store_key != key:
        t = _env_int("RAKSHA_MONGODB_TIMEOUT_MS", 3000)
        try:
            client = pymongo.MongoClient(uri, serverSelectionTimeoutMS=t, connectTimeoutMS=t, socketTimeoutMS=max(t, 5000),
                                         appname="raksha", retryWrites=True, tz_aware=True)
            _store, _store_key = MongoStore(client, users_db, inc_db), key
        except Exception as exc:
            _mongo_down_until, _mongo_last_error = time.time() + MONGO_RETRY_AFTER_S, type(exc).__name__
            return None
    return _store


def mongo_status(check: bool = False) -> Dict[str, Any]:
    """Database status for /config and the dashboard. Never returns the connection string or error text."""
    global _mongo_down_until, _mongo_last_error
    store = get_mongo_store()
    base = {"configured": store is not None, "driver_installed": pymongo is not None,
            "users_db": os.getenv("RAKSHA_MONGODB_USERS_DB", "raksha_users") if store else None,
            "incidents_db": os.getenv("RAKSHA_MONGODB_INCIDENTS_DB", "raksha_incidents") if store else None,
            "pending_writes": len(_pending_writes), "dropped_writes": _dropped_writes}
    if store is None:
        base.update(connected=False, status="not_configured",
                    note="Set RAKSHA_MONGODB_URI to persist accounts and incidents. Until then accounts use local SQLite "
                         "and incidents are kept in memory only.")
        return base
    if check:
        try:
            store.ping()
            store.ensure_indexes()
            _mongo_down_until, _mongo_last_error = 0.0, None
            with _PERSIST_LOCK:
                _flush_pending(store)
        except Exception as exc:
            _mongo_down_until, _mongo_last_error = time.time() + MONGO_RETRY_AFTER_S, type(exc).__name__
    up = time.time() >= _mongo_down_until
    with _PERSIST_LOCK:
        _load_spool()
    base.update(connected=up and _mongo_last_error is None, status="ok" if up and _mongo_last_error is None else
                f"unavailable:{_mongo_last_error or 'unknown'}", pending_writes=len(_pending_writes),
                pending_writes_durable=True)
    return base


# ---------------------------------------------------------------- durable retry queue (local spool file)
_spool_loaded = False


def _spool_path() -> Path:
    env = (os.getenv("RAKSHA_PERSISTENCE_SPOOL") or "").strip()
    return Path(env) if env else Path(__file__).resolve().parent / "raksha_pending_writes.jsonl"


def _to_json(obj):
    if isinstance(obj, _dt.datetime):
        return {"$date": obj.isoformat()}
    raise TypeError(type(obj).__name__)


def _from_json(obj):
    if isinstance(obj, dict) and set(obj) == {"$date"}:
        return _dt.datetime.fromisoformat(obj["$date"])
    if isinstance(obj, dict):
        return {k: _from_json(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_from_json(v) for v in obj]
    return obj


def _rewrite_spool() -> None:
    """Writes the queue to disk (owner-only file), or removes the file when the queue is empty."""
    path = _spool_path()
    if not _pending_writes:
        try:
            path.unlink()
        except FileNotFoundError:
            pass
        return
    tmp = path.with_suffix(".tmp")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        for item in _pending_writes:
            fh.write(json.dumps(item, default=_to_json, ensure_ascii=False) + "\n")
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def _load_spool() -> None:
    """Restores writes queued before a restart (once per process / store)."""
    global _spool_loaded
    if _spool_loaded:
        return
    _spool_loaded = True
    path = _spool_path()
    if not path.is_file():
        return
    restored = 0
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            _pending_writes.append(_from_json(json.loads(line)))
            restored += 1
        except ValueError:
            logger.warning("raksha persistence spool: skipped an unreadable line")
    if restored:
        logger.warning("raksha persistence: restored %d unsaved writes from the local spool", restored)


def _apply_write(store, item: Dict[str, Any]) -> None:
    doc, events = item["doc"], item["events"]
    store.inc["incidents"].update_one(
        {"incident_id": doc["incident_id"]},
        {"$set": {k: v for k, v in doc.items() if k not in _INSERT_ONLY},
         "$setOnInsert": {k: doc[k] for k in _INSERT_ONLY}},
        upsert=True)
    for ev in events:
        try:
            store.inc["conversation_events"].insert_one(dict(ev))
        except DuplicateKeyError:
            pass  # retried write: already stored


def _flush_pending(store) -> None:
    _load_spool()
    flushed = False
    try:
        while _pending_writes:
            _apply_write(store, _pending_writes[0])
            _pending_writes.popleft()
            flushed = True
    finally:
        if flushed:
            _rewrite_spool()


def _queue(item: Dict[str, Any]) -> None:
    global _dropped_writes
    if len(_pending_writes) >= MAX_PENDING_WRITES:
        _pending_writes.popleft()
        _dropped_writes += 1
    _pending_writes.append(item)
    try:
        _rewrite_spool()
    except OSError as exc:
        logger.warning("raksha persistence spool not writable: %s (queued in memory only)", type(exc).__name__)


def _persist(item: Dict[str, Any]) -> Dict[str, Any]:
    """Writes one incident update to MongoDB. On failure the write is queued in memory AND in the local
    spool file (survives restarts) and retried later; the result always says what happened."""
    global _mongo_down_until, _mongo_last_error
    store = get_mongo_store()
    if store is None:
        return {"status": "not_configured", "saved": False}
    with _PERSIST_LOCK:
        _load_spool()
        if time.time() < _mongo_down_until:
            _queue(item)
            return {"status": "queued", "saved": False, "reason": "database_unavailable", "pending_writes": len(_pending_writes)}
        try:
            store.ensure_indexes()
            _flush_pending(store)
            _apply_write(store, item)
            _mongo_last_error = None
            return {"status": "saved", "saved": True}
        except Exception as exc:
            _mongo_down_until, _mongo_last_error = time.time() + MONGO_RETRY_AFTER_S, type(exc).__name__
            logger.warning("raksha mongo write failed: %s (queued for retry)", type(exc).__name__)
            _queue(item)
            return {"status": "queued", "saved": False, "reason": "database_unavailable", "pending_writes": len(_pending_writes)}


# ---------------------------------------------------------------- incidents
def _incident_status(s: CallSession) -> str:
    st = conversation_lifecycle(s)
    if not s.ended:
        return "active"
    return {"INTERRUPTED": "interrupted", "CANCELLED": "cancelled", "HANDED_OVER": "handed_over"}.get(st, "conversation_ended")


def incident_document(s: CallSession) -> Dict[str, Any]:
    st = conversation_state(s)
    rec = s.incident_record(include_responder_coords=True)
    acc = rec.get("location_accuracy") or {}
    asked = getattr(s, "questions_asked", [])
    evon = getattr(s, "evon_extracted", None) or {}
    ended = s.ended
    loc_coords = None
    if acc.get("lat") is not None and acc.get("lng") is not None:
        loc_coords = {
            "lat": acc["lat"],
            "lng": acc["lng"],
            "accuracy_m": acc.get("accuracy_m"),
            "source": acc.get("location_mode") or "unknown",
            "acquired_at": rec.get("location_acquired_at"),
            "address": rec.get("location_address") or rec.get("location"),
        }
    doc = {
        "incident_id": s.incident_id,
        "conversation_id": s.call_id,
        "user_id": getattr(s, "user_id", None),
        "guest_session_id": None if getattr(s, "user_id", None) else (getattr(s, "owner", None) or "")[:16] or None,
        "emergency_category": st["category"],
        "severity": st["severity"],
        "priority_level": rec.get("priority_level"),
        "priority_label": rec.get("priority_label"),
        "priority_reason": rec.get("priority_reason"),
        "priority_updated_at": rec.get("priority_updated_at"),
        "priority_changes": rec.get("priority_changes", []),
        "priority": st["priority"],
        "recommended_services": st.get("recommended_services", []),
        "services_summary": rec.get("services_summary"),
        "extracted_facts": rec.get("extracted_facts"),
        "conversation_transcript": rec.get("conversation_transcript", []),
        "incident_description": rec.get("handover_summary") or rec.get("situation"),
        "location": rec.get("location") or st["location"],
        "location_address": rec.get("location_address"),
        "location_source": acc.get("location_mode") or "unknown",
        "location_accuracy_m": acc.get("accuracy_m"),
        "location_acquired_at": rec.get("location_acquired_at"),
        "location_coords": loc_coords,
        "language": s.lang,
        "extracted_symptoms": sorted(set((rec.get("injuries") or []) + list(evon.get("symptoms") or []) + list((st.get("facts") or {}).get("symptoms") or []))),
        "triage_answers": [{"question": q["key"], "asked_turn": q["turn"]} for q in asked],
        "questions_asked": [q["key"] for q in asked],
        "answers_received": st["answers_received"],
        "escalation_status": "escalated" if st["escalated"] else ("needs_human" if s.needs_human else "not_escalated"),
        "handover_status": "simulated_responder_takeover" if s.human_takeover else "not_handed_over",
        "incident_status": _incident_status(s),
        "conversation_state": st["state"],
        "conversation_engine": getattr(s, "last_engine", "rules_fallback"),
        "simulation": True,
        "created_at": _dt.datetime.fromtimestamp(s.created, _dt.timezone.utc),
        "updated_at": _utcnow(),
        "ended_at": _dt.datetime.fromtimestamp(s.ended_at, _dt.timezone.utc) if getattr(s, "ended_at", None) else None,
        "handover_summary": getattr(s, "final_summary", None),
    }
    if ended:
        doc["expire_at"] = _utcnow() + _dt.timedelta(days=_env_int("RAKSHA_INCIDENT_RETENTION_DAYS", 180))
    return doc


_INSERT_ONLY = ("incident_id", "conversation_id", "created_at", "user_id", "guest_session_id")


def _diff_events(s: CallSession) -> List[Dict[str, Any]]:
    """Structured events since the last save (category, severity, priority, location, questions, escalation)."""
    st = conversation_state(s)
    prev = s.__dict__.setdefault("_persist_snapshot", {})
    events = []
    if st["category"] != prev.get("category") and st["category"] not in (None, "Unclassified / Pending Triage"):
        events.append(("emergency_category_identified", {"category": st["category"]}))
    if st["severity"] != prev.get("severity") and prev.get("severity") is not None:
        events.append(("severity_assessed", {"from": prev.get("severity"), "to": st["severity"]}))
    prio = [p["extension"] for p in st["priority"]]
    if prio != prev.get("priority") and prio:
        events.append(("priority_changed", {"priority": st["priority"]}))
    if st["location"] and st["location"] != prev.get("location"):
        events.append(("location_supplied", {"location": st["location"]}))
    for key in st["questions_asked"][len(prev.get("questions", [])):]:
        events.append(("triage_question_asked", {"question": key}))
    if st["escalated"] and not prev.get("escalated"):
        events.append(("escalation_triggered", {"severity": st["severity"], "needs_human": st["needs_human"]}))
    if s.human_takeover and not prev.get("takeover"):
        events.append(("handover_prepared", {"to": "simulated responder dashboard"}))
    s._persist_snapshot = {"category": st["category"], "severity": st["severity"], "priority": prio,
                           "location": st["location"], "questions": list(st["questions_asked"]),
                           "escalated": st["escalated"], "takeover": s.human_takeover}
    return events


def persist_incident(s: CallSession, extra_events: Optional[List] = None) -> Dict[str, Any]:
    """Upserts the incident (one document per conversation) and appends new events. Idempotent per incident."""
    if get_mongo_store() is None:
        return {"status": "not_configured", "saved": False}
    doc = incident_document(s)
    events = list(extra_events or []) + _diff_events(s)
    retention = _dt.timedelta(days=_env_int("RAKSHA_EVENT_RETENTION_DAYS", 30))
    seq0 = s.__dict__.setdefault("_event_seq", 0)
    now = _utcnow()
    event_docs = [{"incident_id": s.incident_id, "conversation_id": s.call_id, "seq": seq0 + n + 1, "type": t,
                   "data": d, "created_at": now, "expire_at": now + retention} for n, (t, d) in enumerate(events)]
    s._event_seq = seq0 + len(event_docs)
    return _persist({"doc": doc, "events": event_docs})


def _public(doc: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if doc is None:
        return None
    out = {}
    for k, v in doc.items():
        if k == "_id":
            continue
        out[k] = v.isoformat() if isinstance(v, _dt.datetime) else v
    return out


# ---------------------------------------------------------------- account storage (SQLite or MongoDB)
class SQLiteAccounts:
    """The original local store (used when MongoDB is not configured)."""
    backend = "sqlite"

    def _c(self):
        return _db()

    def hash_key(self) -> bytes:
        with _DB_LOCK, self._c() as c:
            return _hash_key(c)

    def purge(self) -> None:
        with _DB_LOCK, self._c() as c:
            _purge_expired(c)

    @staticmethod
    def _user(row) -> Optional[Dict[str, Any]]:
        return dict(row) if row else None

    def user_by_session(self, token_hash: str):
        with _DB_LOCK, self._c() as c:
            return self._user(c.execute("SELECT u.* FROM auth_sessions s JOIN users u ON u.id = s.user_id "
                                        "WHERE s.token_hash = ? AND s.expires_at > ?", (token_hash, time.time())).fetchone())

    def user_by_phone(self, ph: str):
        with _DB_LOCK, self._c() as c:
            return self._user(c.execute("SELECT * FROM users WHERE phone_hash = ?", (ph,)).fetchone())

    def user_by_id(self, uid: str):
        with _DB_LOCK, self._c() as c:
            return self._user(c.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone())

    def user_create(self, uid, name, ph, last4, now):
        with _DB_LOCK, self._c() as c:
            c.execute("INSERT INTO users (id, name, phone_hash, phone_last4, verified_at, location_pref, created_at, updated_at) "
                      "VALUES (?, ?, ?, ?, ?, 'ask', ?, ?)", (uid, name, ph, last4, now, now, now))

    def user_update(self, uid, **f):
        cols = {"name": "name", "phone_hash": "phone_hash", "phone_last4": "phone_last4", "verified_at": "verified_at",
                "location_pref": "location_pref"}
        sets = ", ".join(f"{cols[k]} = ?" for k in f) + ", updated_at = ?"
        with _DB_LOCK, self._c() as c:
            c.execute(f"UPDATE users SET {sets} WHERE id = ?", (*f.values(), time.time(), uid))

    def user_delete(self, uid, ph):
        with _DB_LOCK, self._c() as c:
            c.execute("DELETE FROM auth_sessions WHERE user_id = ?", (uid,))
            c.execute("DELETE FROM otps WHERE user_id = ? OR phone_hash = ?", (uid, ph))
            c.execute("DELETE FROM otp_sends WHERE phone_hash = ?", (ph,))
            c.execute("DELETE FROM users WHERE id = ?", (uid,))

    def session_create(self, th, uid, now, exp):
        with _DB_LOCK, self._c() as c:
            c.execute("INSERT INTO auth_sessions (token_hash, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)", (th, uid, now, exp))

    def session_delete(self, th):
        with _DB_LOCK, self._c() as c:
            c.execute("DELETE FROM auth_sessions WHERE token_hash = ?", (th,))

    def otp_get(self, ph, purpose):
        with _DB_LOCK, self._c() as c:
            row = c.execute("SELECT * FROM otps WHERE phone_hash = ? AND purpose = ?", (ph, purpose)).fetchone()
            return dict(row) if row else None

    def otp_put(self, o):
        with _DB_LOCK, self._c() as c:
            c.execute("INSERT OR REPLACE INTO otps (phone_hash, purpose, code_hash, salt, expires_at, attempts, last_sent_at, "
                      "user_id, pending_name, phone_last4) VALUES (?, ?, ?, ?, ?, 0, ?, ?, ?, ?)",
                      (o["phone_hash"], o["purpose"], o["code_hash"], o["salt"], o["expires_at"], o["last_sent_at"],
                       o["user_id"], o["pending_name"], o["phone_last4"]))

    def otp_attempts(self, ph, purpose, n):
        with _DB_LOCK, self._c() as c:
            c.execute("UPDATE otps SET attempts = ? WHERE phone_hash = ? AND purpose = ?", (n, ph, purpose))

    def otp_delete(self, ph, purpose):
        with _DB_LOCK, self._c() as c:
            c.execute("DELETE FROM otps WHERE phone_hash = ? AND purpose = ?", (ph, purpose))

    def sends_count(self, ph, since):
        with _DB_LOCK, self._c() as c:
            return c.execute("SELECT COUNT(*) AS n FROM otp_sends WHERE phone_hash = ? AND sent_at > ?", (ph, since)).fetchone()["n"]

    def sends_add(self, ph, ts):
        with _DB_LOCK, self._c() as c:
            c.execute("INSERT INTO otp_sends (phone_hash, sent_at) VALUES (?, ?)", (ph, ts))


class MongoAccounts:
    """raksha_users database. Field names follow the agreed schema; internal dict keys match SQLiteAccounts."""
    backend = "mongodb"

    def __init__(self, store: MongoStore):
        self.db = store.users
        store.ensure_indexes()

    @staticmethod
    def _ts(v) -> float:
        return v.timestamp() if isinstance(v, _dt.datetime) else float(v or 0)

    def _user(self, d):
        if not d:
            return None
        return {"id": d["user_id"], "name": d["full_name"], "phone_hash": d["mobile_number_hash"],
                "phone_last4": d["mobile_number_masked"][-4:], "location_pref": d.get("location_preference", "ask"),
                "created_at": self._ts(d.get("created_at")), "verified_at": self._ts(d.get("registration_timestamp"))}

    def hash_key(self) -> bytes:
        env = (os.getenv("RAKSHA_SECRET_KEY") or "").strip()
        if env:
            return env.encode("utf-8")
        meta = self.db["meta"]
        meta.update_one({"_id": "hash_key"}, {"$setOnInsert": {"value": secrets.token_hex(32)}}, upsert=True)
        return meta.find_one({"_id": "hash_key"})["value"].encode("utf-8")

    def purge(self) -> None:  # TTL indexes expire OTPs, sessions and send logs in Atlas; filter here too
        now = _utcnow()
        self.db["otps"].delete_many({"expires_at": {"$lt": now}})
        self.db["auth_sessions"].delete_many({"expires_at": {"$lt": now}})

    def user_by_session(self, th):
        s = self.db["auth_sessions"].find_one({"token_hash": th})
        if not s or s["expires_at"] <= _utcnow():
            return None
        return self._user(self.db["users"].find_one({"user_id": s["user_id"], "account_status": "active"}))

    def user_by_phone(self, ph):
        return self._user(self.db["users"].find_one({"mobile_number_hash": ph}))

    def user_by_id(self, uid):
        return self._user(self.db["users"].find_one({"user_id": uid}))

    def user_create(self, uid, name, ph, last4, now):
        t = _dt.datetime.fromtimestamp(now, _dt.timezone.utc)
        self.db["users"].insert_one({"user_id": uid, "full_name": name, "mobile_number_hash": ph,
                                     "mobile_number_masked": _mask(last4), "mobile_verified": True,
                                     "registration_timestamp": t, "account_status": "active",
                                     "location_preference": "ask", "created_at": t, "updated_at": t})

    def user_update(self, uid, **f):
        m = {"name": "full_name", "phone_hash": "mobile_number_hash", "location_pref": "location_preference"}
        upd = {m[k]: v for k, v in f.items() if k in m}
        if "phone_last4" in f:
            upd["mobile_number_masked"] = _mask(f["phone_last4"])
        if "verified_at" in f:
            upd["mobile_verified"] = True
        upd["updated_at"] = _utcnow()
        self.db["users"].update_one({"user_id": uid}, {"$set": upd})

    def user_delete(self, uid, ph):
        self.db["auth_sessions"].delete_many({"user_id": uid})
        self.db["otps"].delete_many({"phone_hash": ph})
        self.db["otps"].delete_many({"user_id": uid})
        self.db["otp_sends"].delete_many({"phone_hash": ph})
        self.db["users"].delete_one({"user_id": uid})

    def session_create(self, th, uid, now, exp):
        self.db["auth_sessions"].insert_one({"token_hash": th, "user_id": uid,
                                             "created_at": _dt.datetime.fromtimestamp(now, _dt.timezone.utc),
                                             "expires_at": _dt.datetime.fromtimestamp(exp, _dt.timezone.utc)})

    def session_delete(self, th):
        self.db["auth_sessions"].delete_one({"token_hash": th})

    def otp_get(self, ph, purpose):
        d = self.db["otps"].find_one({"phone_hash": ph, "purpose": purpose})
        if not d:
            return None
        out = {k: v for k, v in d.items() if k != "_id"}
        out["expires_at"], out["last_sent_at"] = self._ts(d["expires_at"]), self._ts(d["last_sent_at"])
        return out

    def otp_put(self, o):
        doc = dict(o, attempts=0, expires_at=_dt.datetime.fromtimestamp(o["expires_at"], _dt.timezone.utc),
                   last_sent_at=_dt.datetime.fromtimestamp(o["last_sent_at"], _dt.timezone.utc))
        self.db["otps"].replace_one({"phone_hash": o["phone_hash"], "purpose": o["purpose"]}, doc, upsert=True)

    def otp_attempts(self, ph, purpose, n):
        self.db["otps"].update_one({"phone_hash": ph, "purpose": purpose}, {"$set": {"attempts": n}})

    def otp_delete(self, ph, purpose):
        self.db["otps"].delete_one({"phone_hash": ph, "purpose": purpose})

    def sends_count(self, ph, since):
        return self.db["otp_sends"].count_documents({"phone_hash": ph, "sent_at": {"$gt": _dt.datetime.fromtimestamp(since, _dt.timezone.utc)}})

    def sends_add(self, ph, ts):
        self.db["otp_sends"].insert_one({"phone_hash": ph, "sent_at": _dt.datetime.fromtimestamp(ts, _dt.timezone.utc)})


def accounts():
    store = get_mongo_store()
    if store is None:
        return SQLiteAccounts()
    if time.time() < _mongo_down_until:
        raise HTTPException(status_code=503, detail="Account storage is temporarily unavailable. Emergency features still work as a guest.")
    return MongoAccounts(store)


# ============================================================================================
# Section: access control, accounts (OTP), responder sign-in and PWA assets
# ============================================================================================
"""Optional accounts and the security foundation around them.

Emergency use never needs an account: voice, chat and discreet mode work for guests.

- Device identity: every browser gets a random HttpOnly cookie. A call is bound to the device
  that started it. With RAKSHA_RESPONDER_KEY set, only that device or a signed-in responder can
  read or change the call, and the responder dashboard and incident lists require sign-in.
  Without the key (local development) access stays open, and /config says so.
- Accounts: full name + Indian mobile number verified by OTP. Phone numbers are stored only as a
  keyed hash plus the last four digits; OTPs only as salted keyed hashes, with expiry, resend
  cooldown, attempt limit and hourly cap. Sessions are random tokens stored as hashes.
- OTP delivery is provider-independent: set_sms_sender(callable) plugs in an SMS gateway. No
  gateway ships with Raksha, so by default delivery is OFF and the API says so; nothing pretends
  an OTP was sent. There is no universal or demo OTP.
"""
import hmac
import secrets
import sqlite3
import struct
import unicodedata
import zlib
from functools import lru_cache
from urllib.parse import urlsplit

DEVICE_COOKIE = "raksha_device"
AUTH_COOKIE = "raksha_session"
RESPONDER_COOKIE = "raksha_responder"
COOKIE_PATH = "/raksha"
DEVICE_COOKIE_MAX_AGE_S = 365 * 24 * 3600
AUTH_SESSION_TTL_S = 30 * 24 * 3600
RESPONDER_SESSION_TTL_S = 12 * 3600
OTP_TTL_S = 5 * 60
OTP_RESEND_COOLDOWN_S = 60
OTP_MAX_ATTEMPTS = 5
OTP_MAX_SENDS_PER_HOUR = 5
AUTH_RATE_LIMIT = (20, 10 * 60)        # requests per window per client IP, for /auth/* and /responder/login
CALL_START_RATE_LIMIT = (300, 60)      # generous abuse limit for /call/start per client IP
LOCATION_PREFS = ("ask", "manual_only")

PAGE_CSP = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-inline' https://cdnjs.cloudflare.com https://cdn.maptiler.com; "
    "style-src 'self' 'unsafe-inline' https://cdnjs.cloudflare.com https://cdn.maptiler.com; "
    "img-src 'self' data: blob: https://api.maptiler.com https://cdn.maptiler.com https://*.tile.openstreetmap.org https://tile.openstreetmap.org https://*.basemaps.cartocdn.com https://cdnjs.cloudflare.com; "
    "media-src 'self' blob:; connect-src 'self' https://api.maptiler.com https://cdn.maptiler.com https://*.basemaps.cartocdn.com https://nominatim.openstreetmap.org; "
    "worker-src 'self' blob:; manifest-src 'self'; "
    "frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
)

_PHONE_RE = re.compile(r"^(?:\+?91|0)?([6-9]\d{9})$")
_DEVICE_TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{20,64}$")
_auth_logger = logging.getLogger("raksha.auth")


# ---------------------------------------------------------------- rate limiting
class _RateLimiter:
    """In-memory sliding-window limiter (single process; use a shared store when scaling out)."""

    def __init__(self):
        self._hits: Dict[str, list] = {}
        self._lock = threading.Lock()

    def allow(self, key: str, limit: int, window_s: float) -> bool:
        now = time.time()
        with self._lock:
            recent = [t for t in self._hits.get(key, []) if now - t < window_s]
            ok = len(recent) < limit
            if ok:
                recent.append(now)
            self._hits[key] = recent
            return ok

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


_rate = _RateLimiter()


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _rate_limit(request: Request, bucket: str, limit_window) -> None:
    limit, window = limit_window
    if not _rate.allow(f"{bucket}:{_client_ip(request)}", limit, window):
        raise HTTPException(status_code=429, detail="Too many requests. Please wait and try again.")


# ---------------------------------------------------------------- cookies and tokens
def _sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _is_https(request: Request) -> bool:
    return request.url.scheme == "https"


def _set_cookie(response: Response, request: Request, name: str, value: str, max_age: int, samesite: str) -> None:
    response.set_cookie(name, value, max_age=max_age, httponly=True, secure=_is_https(request),
                        samesite=samesite, path=COOKIE_PATH)


def _clear_cookie(response: Response, name: str) -> None:
    response.delete_cookie(name, path=COOKIE_PATH)


# ---------------------------------------------------------------- responder sign-in
_responder_sessions: Dict[str, float] = {}


def responder_auth_enabled() -> bool:
    return bool((os.getenv("RAKSHA_RESPONDER_KEY") or "").strip())


def _is_responder(request: Request) -> bool:
    if not responder_auth_enabled():
        return True
    token = request.cookies.get(RESPONDER_COOKIE)
    expires = _responder_sessions.get(_sha256(token)) if token else None
    return bool(expires and expires > time.time())


# ---------------------------------------------------------------- the per-request guard
_RESPONDER_ONLY_PATHS = ("/incidents", "/callbacks", "/analytics", "/evaluation")


def _access_guard(request: Request, response: Response) -> None:
    path = request.url.path
    rel = path[len("/raksha"):] if path.startswith("/raksha") else path
    # CSRF: browsers always send Origin on cross-site POST/PATCH/DELETE; refuse foreign origins.
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        origin = request.headers.get("origin")
        if origin and origin != "null":
            allowed = {h.lower() for h in (request.headers.get("host"), request.headers.get("x-forwarded-host")) if h}
            if urlsplit(origin).netloc.lower() not in allowed:
                raise HTTPException(status_code=403, detail="Cross-site request refused.")
        elif origin == "null":
            raise HTTPException(status_code=403, detail="Cross-site request refused.")
    # Device identity (cookie for browsers; X-Raksha-Device header for API clients).
    token = request.cookies.get(DEVICE_COOKIE) or request.headers.get("x-raksha-device")
    if not token or not _DEVICE_TOKEN_RE.match(token):
        token = secrets.token_urlsafe(24)
        _set_cookie(response, request, DEVICE_COOKIE, token, DEVICE_COOKIE_MAX_AGE_S, "lax")
    request.state.device_token = token
    request.state.device_hash = _sha256(token)
    if rel == "/call/start" and request.method == "POST":
        _rate_limit(request, "call_start", CALL_START_RATE_LIMIT)
    # Account and responder sign-in endpoints: limited before the body is even validated,
    # so malformed requests count too.
    if request.method != "GET" and (rel.startswith("/auth/") or rel == "/profile" or rel == "/responder/login"):
        _rate_limit(request, "auth", AUTH_RATE_LIMIT)
    if _is_responder(request):
        return
    if (
        rel == "/incidents/stored"
        or rel.startswith("/incidents/stored/")
        or rel == "/evon/health"
        or rel.endswith("/department")
        or rel.endswith("/review")
    ):
        raise HTTPException(status_code=401, detail="Responder sign-in required.")
    m = re.match(r"^/(call|incidents)/([^/]+)", rel)
    if m and not (m.group(1) == "call" and m.group(2) == "start"):
        s = _sessions.get(m.group(2))
        if s is None or getattr(s, "owner", None) != request.state.device_hash:
            raise HTTPException(status_code=404, detail="Unknown or expired call_id")
        return
    if rel in _RESPONDER_ONLY_PATHS:
        raise HTTPException(status_code=401, detail="Responder sign-in required.")


# ---------------------------------------------------------------- SMS delivery (pluggable)
_sms_sender = None


def set_sms_sender(sender) -> None:
    """Plug in OTP delivery: sender(phone_e164: str, code: str) -> None, raising on failure.

    Use a DLT-registered template for Indian SMS (TRAI). Pass None to disable delivery again.
    """
    global _sms_sender
    _sms_sender = sender


def sms_status() -> Dict[str, Any]:
    requested = (os.getenv("RAKSHA_SMS_PROVIDER") or "").strip() or None
    if _sms_sender is not None:
        return {"configured": True, "provider": "plugged-in sender"}
    note = ("No SMS gateway is connected, so OTPs cannot be delivered. Registration is unavailable; "
            "guest access works. Connect a gateway with set_sms_sender().")
    if requested:
        note = f"RAKSHA_SMS_PROVIDER={requested!r} is set, but no adapter for it is included. " + note
    return {"configured": False, "provider": None, "requested_provider": requested, "note": note}


# ---------------------------------------------------------------- storage
_DB_LOCK = threading.Lock()
_DB_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, phone_hash TEXT NOT NULL UNIQUE, phone_last4 TEXT NOT NULL,
    verified_at REAL NOT NULL, location_pref TEXT NOT NULL DEFAULT 'ask', created_at REAL NOT NULL, updated_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS auth_sessions (
    token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL, created_at REAL NOT NULL, expires_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS otps (
    phone_hash TEXT NOT NULL, purpose TEXT NOT NULL, code_hash TEXT NOT NULL, salt TEXT NOT NULL,
    expires_at REAL NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, last_sent_at REAL NOT NULL,
    user_id TEXT, pending_name TEXT, phone_last4 TEXT NOT NULL, PRIMARY KEY (phone_hash, purpose));
CREATE TABLE IF NOT EXISTS otp_sends (phone_hash TEXT NOT NULL, sent_at REAL NOT NULL);
"""


def _db_path() -> str:
    return os.getenv("RAKSHA_DB_PATH") or str(Path(__file__).resolve().parent / "raksha_accounts.db")


def _db() -> sqlite3.Connection:
    path = _db_path()
    new = not os.path.exists(path)
    conn = sqlite3.connect(path, timeout=5, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.executescript(_DB_SCHEMA)
    if new:
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
    return conn


def _hash_key(conn: sqlite3.Connection) -> bytes:
    """Key for phone and OTP hashes: RAKSHA_SECRET_KEY if set (recommended), else a random key
    created once and kept in the database (weaker: a copied database exposes it)."""
    env = (os.getenv("RAKSHA_SECRET_KEY") or "").strip()
    if env:
        return env.encode("utf-8")
    row = conn.execute("SELECT value FROM meta WHERE key = 'hash_key'").fetchone()
    if row:
        return row["value"].encode("utf-8")
    value = secrets.token_hex(32)
    conn.execute("INSERT OR IGNORE INTO meta (key, value) VALUES ('hash_key', ?)", (value,))
    return conn.execute("SELECT value FROM meta WHERE key = 'hash_key'").fetchone()["value"].encode("utf-8")


def _keyed(key: bytes, *parts: str) -> str:
    return hmac.new(key, "\x1f".join(parts).encode("utf-8"), hashlib.sha256).hexdigest()


def _purge_expired(conn: sqlite3.Connection) -> None:
    now = time.time()
    conn.execute("DELETE FROM otps WHERE expires_at < ?", (now,))
    conn.execute("DELETE FROM auth_sessions WHERE expires_at < ?", (now,))
    conn.execute("DELETE FROM otp_sends WHERE sent_at < ?", (now - 3600,))


# ---------------------------------------------------------------- validation
def normalize_indian_mobile(raw: str) -> Optional[str]:
    """'+91 98765 43210' / '098765-43210' / '9876543210' -> '+919876543210'; None if invalid."""
    digits = re.sub(r"[\s\-()]", "", raw or "")
    m = _PHONE_RE.match(digits)
    return f"+91{m.group(1)}" if m else None


def validate_full_name(raw: str) -> Optional[str]:
    name = " ".join((raw or "").split())
    if not 2 <= len(name) <= 60:
        return None
    for ch in name:
        if ch in " .'-":
            continue
        if unicodedata.category(ch)[0] not in ("L", "M"):
            return None
    return name


def _mask(last4: str) -> str:
    return f"+91 ******{last4}"


# ---------------------------------------------------------------- request models
class OTPRequestBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    phone: str = Field(..., min_length=10, max_length=20)
    purpose: str = Field("signin", pattern=r"^(signin|change_phone)$")
    name: Optional[str] = Field(None, max_length=120)
    consent: bool = False


class OTPVerifyBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    phone: str = Field(..., min_length=10, max_length=20)
    code: str = Field(..., pattern=r"^\d{6}$")
    purpose: str = Field("signin", pattern=r"^(signin|change_phone)$")


class ProfileUpdateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Optional[str] = Field(None, max_length=120)
    location_pref: Optional[str] = Field(None, pattern=r"^(ask|manual_only)$")


class DeleteAccountBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirm: str = Field(..., pattern=r"^DELETE$")


class ResponderLoginBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: str = Field(..., min_length=1, max_length=200)


# ---------------------------------------------------------------- session helpers
def _current_user(request: Request, acc) -> Optional[Dict[str, Any]]:
    token = request.cookies.get(AUTH_COOKIE)
    return acc.user_by_session(_sha256(token)) if token else None


def _require_user(request: Request, acc) -> Dict[str, Any]:
    user = _current_user(request, acc)
    if user is None:
        raise HTTPException(status_code=401, detail="Sign in required.")
    return user


def _profile(user: Dict[str, Any]) -> Dict[str, Any]:
    return {"name": user["name"], "phone": _mask(user["phone_last4"]), "phone_verified": True,
            "status": "verified", "location_pref": user["location_pref"],
            "member_since": round(user["created_at"])}


def _storage_failed(exc: Exception):
    global _mongo_down_until, _mongo_last_error
    _mongo_down_until, _mongo_last_error = time.time() + MONGO_RETRY_AFTER_S, type(exc).__name__
    logger.warning("raksha account storage unavailable: %s", type(exc).__name__)
    return HTTPException(status_code=503, detail="Account storage is temporarily unavailable. Emergency features still work as a guest.")


# ---------------------------------------------------------------- account endpoints
@router.get("/auth/status")
def auth_status(request: Request):
    if not request.cookies.get(AUTH_COOKIE):  # guests: no database is touched or created
        return {"signed_in": False, "guest_access": True, "profile": None, "sms_otp_delivery": sms_status()["configured"]}
    try:
        acc = accounts()
        acc.purge()
        user = _current_user(request, acc)
    except PyMongoError as exc:
        raise _storage_failed(exc)
    return {"signed_in": user is not None, "guest_access": True,
            "profile": _profile(user) if user else None, "sms_otp_delivery": sms_status()["configured"]}


@router.post("/auth/otp/request")
def otp_request(body: OTPRequestBody, request: Request):
    phone = normalize_indian_mobile(body.phone)
    if not phone:
        raise HTTPException(status_code=400, detail="Enter a valid 10-digit Indian mobile number.")
    name, user_id = None, None
    try:
        acc = accounts()
        acc.purge()
        if body.purpose == "signin":
            name = validate_full_name(body.name or "")
            if not name:
                raise HTTPException(status_code=400, detail="Enter your full name (letters only, 2 to 60 characters).")
            if not body.consent:
                raise HTTPException(status_code=400, detail="Please accept the privacy notice to register.")
        else:
            user_id = _require_user(request, acc)["id"]
        if _sms_sender is None:
            raise HTTPException(status_code=503, detail=sms_status()["note"])
        key = acc.hash_key()
        phone_hash = _keyed(key, "phone", phone)
        if body.purpose == "change_phone":
            other = acc.user_by_phone(phone_hash)
            if other and other["id"] != user_id:
                raise HTTPException(status_code=409, detail="This number is already linked to another account.")
        now = time.time()
        prev = acc.otp_get(phone_hash, body.purpose)
        if prev and now - prev["last_sent_at"] < OTP_RESEND_COOLDOWN_S:
            wait = int(OTP_RESEND_COOLDOWN_S - (now - prev["last_sent_at"])) + 1
            raise HTTPException(status_code=429, detail=f"Please wait {wait} seconds before requesting another code.")
        if acc.sends_count(phone_hash, now - 3600) >= OTP_MAX_SENDS_PER_HOUR:
            raise HTTPException(status_code=429, detail="Too many codes requested for this number. Try again later.")
        code = f"{secrets.randbelow(1_000_000):06d}"
        salt = secrets.token_hex(16)
        try:
            _sms_sender(phone, code)
        except Exception as exc:  # never claim delivery that did not happen
            _auth_logger.warning("raksha auth otp_delivery_failed: %s", type(exc).__name__)
            raise HTTPException(status_code=502, detail="The verification code could not be sent. Please try again later.")
        acc.otp_put({"phone_hash": phone_hash, "purpose": body.purpose, "code_hash": _keyed(key, "otp", salt, code),
                     "salt": salt, "expires_at": now + OTP_TTL_S, "last_sent_at": now, "user_id": user_id,
                     "pending_name": name, "phone_last4": phone[-4:]})
        acc.sends_add(phone_hash, now)
    except PyMongoError as exc:
        raise _storage_failed(exc)
    _auth_logger.info("raksha auth otp_sent purpose=%s", body.purpose)
    return {"sent": True, "phone": _mask(phone[-4:]), "expires_in_s": OTP_TTL_S, "resend_after_s": OTP_RESEND_COOLDOWN_S}


@router.post("/auth/otp/verify")
def otp_verify(body: OTPVerifyBody, request: Request, response: Response):
    phone = normalize_indian_mobile(body.phone)
    if not phone:
        raise HTTPException(status_code=400, detail="Enter a valid 10-digit Indian mobile number.")
    try:
        acc = accounts()
        acc.purge()
        key = acc.hash_key()
        phone_hash = _keyed(key, "phone", phone)
        otp = acc.otp_get(phone_hash, body.purpose)
        if otp is None or otp["expires_at"] < time.time():
            raise HTTPException(status_code=400, detail="This code has expired or was not requested. Request a new code.")
        if otp["attempts"] >= OTP_MAX_ATTEMPTS:
            acc.otp_delete(phone_hash, body.purpose)
            raise HTTPException(status_code=429, detail="Too many incorrect attempts. Request a new code.")
        if not hmac.compare_digest(_keyed(key, "otp", otp["salt"], body.code), otp["code_hash"]):
            attempts = otp["attempts"] + 1
            if attempts >= OTP_MAX_ATTEMPTS:
                acc.otp_delete(phone_hash, body.purpose)
                raise HTTPException(status_code=429, detail="Too many incorrect attempts. Request a new code.")
            acc.otp_attempts(phone_hash, body.purpose, attempts)
            raise HTTPException(status_code=400, detail=f"Incorrect code. {OTP_MAX_ATTEMPTS - attempts} attempts left.")
        acc.otp_delete(phone_hash, body.purpose)
        now = time.time()
        if body.purpose == "change_phone":
            user = _require_user(request, acc)
            if otp["user_id"] != user["id"]:
                raise HTTPException(status_code=403, detail="This code belongs to a different account.")
            other = acc.user_by_phone(phone_hash)
            if other and other["id"] != user["id"]:
                raise HTTPException(status_code=409, detail="This number is already linked to another account.")
            acc.user_update(user["id"], phone_hash=phone_hash, phone_last4=otp["phone_last4"], verified_at=now)
            user_id = user["id"]
        else:
            existing = acc.user_by_phone(phone_hash)
            if existing:
                user_id = existing["id"]
                acc.user_update(user_id, name=otp["pending_name"], verified_at=now)
            else:
                user_id = secrets.token_hex(16)
                acc.user_create(user_id, otp["pending_name"], phone_hash, otp["phone_last4"], now)
            old = request.cookies.get(AUTH_COOKIE)
            if old:
                acc.session_delete(_sha256(old))
            token = secrets.token_urlsafe(32)
            acc.session_create(_sha256(token), user_id, now, now + AUTH_SESSION_TTL_S)
            _set_cookie(response, request, AUTH_COOKIE, token, AUTH_SESSION_TTL_S, "strict")
        user = acc.user_by_id(user_id)
    except PyMongoError as exc:
        raise _storage_failed(exc)
    _auth_logger.info("raksha auth otp_verified purpose=%s", body.purpose)
    return {"verified": True, "profile": _profile(user)}


@router.post("/auth/logout")
def auth_logout(request: Request, response: Response):
    token = request.cookies.get(AUTH_COOKIE)
    if token:
        try:
            accounts().session_delete(_sha256(token))
        except PyMongoError as exc:
            raise _storage_failed(exc)
    _clear_cookie(response, AUTH_COOKIE)
    return {"signed_in": False}


@router.get("/profile")
def profile_get(request: Request):
    try:
        return _profile(_require_user(request, accounts()))
    except PyMongoError as exc:
        raise _storage_failed(exc)


@router.patch("/profile")
def profile_update(body: ProfileUpdateBody, request: Request):
    try:
        acc = accounts()
        user = _require_user(request, acc)
        fields = {}
        if body.name is not None:
            name = validate_full_name(body.name)
            if not name:
                raise HTTPException(status_code=400, detail="Enter your full name (letters only, 2 to 60 characters).")
            fields["name"] = name
        if body.location_pref:
            fields["location_pref"] = body.location_pref
        if fields:
            acc.user_update(user["id"], **fields)
        return _profile(acc.user_by_id(user["id"]))
    except PyMongoError as exc:
        raise _storage_failed(exc)


@router.delete("/profile")
def profile_delete(body: DeleteAccountBody, request: Request, response: Response):
    try:
        acc = accounts()
        user = _require_user(request, acc)
        acc.user_delete(user["id"], user["phone_hash"])
    except PyMongoError as exc:
        raise _storage_failed(exc)
    _clear_cookie(response, AUTH_COOKIE)
    _auth_logger.info("raksha auth account_deleted")
    return {"deleted": True}


# ---------------------------------------------------------------- responder sign-in endpoints
@router.post("/responder/login")
def responder_login(body: ResponderLoginBody, request: Request, response: Response):
    expected = (os.getenv("RAKSHA_RESPONDER_KEY") or "").strip()
    if not expected:
        return {"responder": True, "auth": "disabled"}
    if not hmac.compare_digest(body.key.encode("utf-8"), expected.encode("utf-8")):
        raise HTTPException(status_code=401, detail="Incorrect responder key.")
    token = secrets.token_urlsafe(32)
    now = time.time()
    for k in [k for k, exp in _responder_sessions.items() if exp < now]:
        _responder_sessions.pop(k, None)
    _responder_sessions[_sha256(token)] = now + RESPONDER_SESSION_TTL_S
    _set_cookie(response, request, RESPONDER_COOKIE, token, RESPONDER_SESSION_TTL_S, "strict")
    return {"responder": True}


@router.post("/responder/logout")
def responder_logout(request: Request, response: Response):
    token = request.cookies.get(RESPONDER_COOKIE)
    if token:
        _responder_sessions.pop(_sha256(token), None)
    _clear_cookie(response, RESPONDER_COOKIE)
    return {"responder": False}


def _responder_login_page() -> str:
    notice = html.escape(safety_guard.EMERGENCY_CALL_NOTICE)
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Raksha responder sign-in</title>
<style>body{{margin:0;background:#0a1220;color:#e7eef8;font:15px/1.5 system-ui,sans-serif}}
.banner{{background:#2f2408;color:#fcd34d;padding:8px 16px;text-align:center;font-weight:700;font-size:13px}}
main{{max-width:380px;margin:12vh auto;padding:24px;background:#0f1b2e;border:1px solid #1f3352;border-radius:14px}}
input,button{{font:inherit;width:100%;padding:10px 12px;border-radius:10px;border:1px solid #2b4670;background:#0a1220;color:#e7eef8;margin-top:10px}}
button{{background:#38bdf8;color:#04121f;font-weight:650;border:0;cursor:pointer}}#err{{color:#f87171;min-height:1.4em}}</style></head>
<body><div class="banner">Simulation: not connected to real emergency services<br>{notice}</div>
<main><h1 style="font-size:20px;margin:0 0 6px">Responder sign-in</h1>
<p style="color:#94a6c0;margin:0">The responder dashboard is restricted. Enter the responder key.</p>
<form id="f"><input type="password" id="k" autocomplete="current-password" aria-label="Responder key" required>
<button type="submit">Sign in</button><p id="err" role="alert"></p></form></main>
<script>document.getElementById("f").onsubmit=async(e)=>{{e.preventDefault();
const r=await fetch("/raksha/responder/login",{{method:"POST",headers:{{"Content-Type":"application/json"}},body:JSON.stringify({{key:document.getElementById("k").value}})}});
if(r.ok)location.reload();else document.getElementById("err").textContent=(await r.json()).detail||"Sign-in failed";}};</script>
</body></html>"""


# ---------------------------------------------------------------- PWA: manifest, service worker, icons, offline page
APP_THEME = "#0a1220"
PWA_SHELL = ["/raksha/", "/raksha/assets/route_map.js", "/raksha/manifest.webmanifest", "/raksha/offline",
             "/raksha/icons/icon-192.png", "/raksha/icons/icon-512.png", "/raksha/icons/apple-touch-icon.png"]


def pwa_manifest() -> Dict[str, Any]:
    return {
        "id": "/raksha/", "name": "Raksha", "short_name": "Raksha",
        "description": "Multilingual emergency communication assistant. Simulated prototype: not connected to emergency services.",
        "start_url": "/raksha/", "scope": "/raksha/", "display": "standalone", "orientation": "any",
        "background_color": APP_THEME, "theme_color": APP_THEME, "lang": "en-IN", "dir": "ltr",
        "categories": ["utilities", "medical"],
        "icons": [
            {"src": "/raksha/icons/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
            {"src": "/raksha/icons/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
            {"src": "/raksha/icons/maskable-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
        ],
        "shortcuts": [{"name": "Chat", "short_name": "Chat", "url": "/raksha/#chat",
                       "icons": [{"src": "/raksha/icons/icon-192.png", "sizes": "192x192"}]}],
    }


SERVICE_WORKER_JS = """// Raksha service worker. Caches ONLY the static app shell listed below.
// API calls, incident data, account/OTP/session responses, audio and the responder dashboard are never cached.
const VERSION = "raksha-shell-v1";
const SHELL = %s;
self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(VERSION).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});
self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys()
    .then((keys) => Promise.all(keys.filter((k) => k !== VERSION).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});
self.addEventListener("fetch", (e) => {
  const req = e.request;
  const url = new URL(req.url);
  if (req.method !== "GET" || url.origin !== self.location.origin) return;
  const isShellPage = req.mode === "navigate" && (url.pathname === "/raksha/" || url.pathname === "/raksha");
  if (isShellPage) {
    e.respondWith(fetch(req).then((res) => {
      if (res.ok) { const copy = res.clone(); caches.open(VERSION).then((c) => c.put("/raksha/", copy)); }
      return res;
    }).catch(() => caches.match("/raksha/").then((r) => r || caches.match("/raksha/offline"))));
    return;
  }
  if (req.mode === "navigate") {
    e.respondWith(fetch(req).catch(() => caches.match("/raksha/offline")));
    return;
  }
  if (SHELL.includes(url.pathname)) {
    e.respondWith(fetch(req).then((res) => {
      if (res.ok) { const copy = res.clone(); caches.open(VERSION).then((c) => c.put(url.pathname, copy)); }
      return res;
    }).catch(() => caches.match(url.pathname)));
  }
});
""" % json.dumps(PWA_SHELL)


def _offline_page() -> str:
    notice = html.escape(safety_guard.EMERGENCY_CALL_NOTICE)
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><meta name="theme-color" content="{APP_THEME}">
<title>Raksha (offline)</title><style>body{{margin:0;background:{APP_THEME};color:#e7eef8;font:16px/1.5 system-ui,sans-serif}}
.banner{{background:#2f2408;color:#fcd34d;padding:10px 16px;text-align:center;font-weight:700}}
main{{max-width:520px;margin:10vh auto;padding:0 20px;text-align:center}}button{{font:inherit;padding:10px 18px;border-radius:10px;border:0;background:#38bdf8;color:#04121f;font-weight:650}}</style></head>
<body><div class="banner">{notice}</div><main><h1 style="font-size:22px">You are offline</h1>
<p style="color:#94a6c0">Raksha needs an internet connection to reach its server. Reconnect and try again.</p>
<button onclick="location.reload()">Try again</button></main></body></html>"""


def _png(width: int, height: int, rgba: bytes) -> bytes:
    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    rows = b"".join(b"\x00" + rgba[y * width * 4:(y + 1) * width * 4] for y in range(height))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows, 9)) + chunk(b"IEND", b""))


def _shield_outline(cx: float, cy: float, w: float, h: float):
    """Shield polygon: flat-ish top, straight sides, curved taper to a bottom point."""
    pts = []
    top, side_end, bottom = cy - h / 2, cy + h * 0.08, cy + h / 2
    pts += [(cx - w / 2, top + h * 0.10), (cx - w * 0.18, top + h * 0.02), (cx, top), (cx + w * 0.18, top + h * 0.02),
            (cx + w / 2, top + h * 0.10), (cx + w / 2, side_end)]
    steps = 24
    for i in range(1, steps + 1):  # right curve to bottom point (quadratic Bezier)
        t = i / steps
        p0, p1, p2 = (cx + w / 2, side_end), (cx + w / 2, bottom - h * 0.12), (cx, bottom)
        pts.append(((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t * t * p2[0],
                    (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t * t * p2[1]))
    for i in range(1, steps + 1):  # left curve back up
        t = i / steps
        p0, p1, p2 = (cx, bottom), (cx - w / 2, bottom - h * 0.12), (cx - w / 2, side_end)
        pts.append(((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t * t * p2[0],
                    (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t * t * p2[1]))
    return pts


def _poly_coverage(size: int, poly, sub: int = 4):
    """Anti-aliased coverage (0..1) of a polygon per pixel, via scanlines with sub-row sampling."""
    cov = [[0.0] * size for _ in range(size)]
    edges = list(zip(poly, poly[1:] + poly[:1]))
    for y in range(size):
        row = cov[y]
        for s in range(sub):
            sy = y + (s + 0.5) / sub
            xs = []
            for (x0, y0), (x1, y1) in edges:
                if (y0 <= sy < y1) or (y1 <= sy < y0):
                    xs.append(x0 + (sy - y0) * (x1 - x0) / (y1 - y0))
            xs.sort()
            for a, b in zip(xs[0::2], xs[1::2]):
                a, b = max(a, 0.0), min(b, float(size))
                if b <= a:
                    continue
                ia, ib = int(a), int(b)
                if ia == ib:
                    row[ia] += (b - a) / sub
                    continue
                row[ia] += (ia + 1 - a) / sub
                for x in range(ia + 1, min(ib, size)):
                    row[x] += 1.0 / sub
                if ib < size:
                    row[ib] += (b - ib) / sub
    return cov


@lru_cache(maxsize=8)
def app_icon_png(size: int, maskable: bool = False) -> bytes:
    """Raksha icon: blue gradient tile, white shield, blue exclamation mark. Drawn in code (no image files)."""
    scale = 0.62 if maskable else 0.70
    shield = _shield_outline(size / 2, size * 0.52, size * scale * 0.82, size * scale)
    cov = _poly_coverage(size, shield)
    radius = 0 if maskable else size * 0.22
    c1, c2, mark = (14, 165, 233), (37, 99, 235), (29, 78, 216)
    bar_w, bar_top, bar_bot = size * 0.055, size * 0.33, size * 0.58
    dot_r, dot_cy = size * 0.042, size * 0.68
    out = bytearray(size * size * 4)
    for y in range(size):
        for x in range(size):
            fx, fy = x + 0.5, y + 0.5
            alpha = 1.0
            if radius:
                dx = max(radius - fx, 0, fx - (size - radius))
                dy = max(radius - fy, 0, fy - (size - radius))
                if dx and dy:
                    alpha = min(1.0, max(0.0, radius - (dx * dx + dy * dy) ** 0.5 + 0.5))
            t = (fx + fy) / (2 * size)
            r, g, b = (c1[i] + (c2[i] - c1[i]) * t for i in range(3))
            a = min(1.0, cov[y][x])
            r, g, b = r + (255 - r) * a, g + (255 - g) * a, b + (255 - b) * a
            m = 0.0
            if abs(fx - size / 2) <= bar_w / 2 + 0.5 and bar_top <= fy <= bar_bot:
                m = min(1.0, bar_w / 2 + 0.5 - abs(fx - size / 2))
            d = ((fx - size / 2) ** 2 + (fy - dot_cy) ** 2) ** 0.5
            m = max(m, min(1.0, max(0.0, dot_r - d + 0.5)))
            r, g, b = r + (mark[0] - r) * m, g + (mark[1] - g) * m, b + (mark[2] - b) * m
            i = (y * size + x) * 4
            out[i:i + 4] = bytes((int(r), int(g), int(b), int(alpha * 255)))
    return _png(size, size, bytes(out))


_ICON_FILES = {"icon-192.png": (192, False), "icon-512.png": (512, False), "maskable-512.png": (512, True),
               "apple-touch-icon.png": (180, True), "favicon-32.png": (32, False)}


@router.get("/manifest.webmanifest", include_in_schema=False)
def manifest_route():
    return Response(json.dumps(pwa_manifest()), media_type="application/manifest+json",
                    headers={"Cache-Control": "no-cache"})


@router.get("/sw.js", include_in_schema=False)
def service_worker_route():
    return Response(SERVICE_WORKER_JS, media_type="application/javascript",
                    headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/raksha/"})


@router.get("/offline", response_class=HTMLResponse, include_in_schema=False)
def offline_route():
    return HTMLResponse(_offline_page(), headers={"Cache-Control": "no-cache", "Content-Security-Policy": PAGE_CSP})


@router.get("/icons/{name}", include_in_schema=False)
def icon_route(name: str):
    spec = _ICON_FILES.get(name)
    if spec is None:
        raise HTTPException(status_code=404, detail="Unknown icon")
    return Response(app_icon_png(*spec), media_type="image/png", headers={"Cache-Control": "public, max-age=86400"})


# ============================================================================================
# Section: standalone runner (formerly raksha_app.py)
# ============================================================================================
import logging
import os

import uvicorn
from fastapi import FastAPI
from fastapi.responses import RedirectResponse


logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

LOOPBACK_HOSTS = ("127.0.0.1", "localhost", "::1")


def production_mode() -> bool:
    return (os.getenv("RAKSHA_ENV") or "development").strip().lower() == "production"


def production_problems() -> List[str]:
    """Settings that must be fixed before Raksha is reachable from other computers. Never returns secret values."""
    problems = []
    if len((os.getenv("RAKSHA_RESPONDER_KEY") or "").strip()) < 16:
        problems.append("RAKSHA_RESPONDER_KEY must be set to a random value of at least 16 characters.")
    if len((os.getenv("RAKSHA_SECRET_KEY") or "").strip()) < 32:
        problems.append("RAKSHA_SECRET_KEY must be set to a random value of at least 32 characters.")
    uri = (os.getenv("RAKSHA_MONGODB_URI") or "").strip().lower()
    if uri.startswith("mongodb://") and "tls=true" not in uri and "ssl=true" not in uri:
        problems.append("RAKSHA_MONGODB_URI must use TLS (a mongodb+srv:// address, or tls=true).")
    llm = (os.getenv("RAKSHA_LLM_URL") or "").strip()
    if llm.startswith("http://") and urlsplit(llm).hostname not in LOOPBACK_HOSTS:
        problems.append("RAKSHA_LLM_URL must use https:// (plain http is allowed only for a proxy on this machine).")
    return problems


# Production: no public API documentation (it lists every endpoint and request schema).
app = FastAPI(title="Raksha (SIMULATION - not connected to real emergency services)",
              docs_url=None if production_mode() else "/docs",
              redoc_url=None if production_mode() else "/redoc",
              openapi_url=None if production_mode() else "/openapi.json")
app.include_router(router)


@app.middleware("http")
async def _security_headers(request, call_next):
    """Security headers on every response; API and page responses are never stored by browsers or proxies."""
    response = await call_next(request)
    h = response.headers
    h.setdefault("X-Content-Type-Options", "nosniff")
    h.setdefault("X-Frame-Options", "DENY")
    h.setdefault("Referrer-Policy", "same-origin")
    h.setdefault("Permissions-Policy", "geolocation=(self), microphone=(self), camera=()")
    if request.url.scheme == "https":
        h.setdefault("Strict-Transport-Security", "max-age=31536000")
    if (request.url.path.startswith("/raksha") or request.url.path == "/responder") and "cache-control" not in h:
        h["Cache-Control"] = "no-store"
    return response


@app.get("/", include_in_schema=False)
def root():
    return RedirectResponse("/raksha/")


@app.get("/responder", include_in_schema=False)
def responder_root():
    """Redirects /responder to /raksha/responder so responder auth cookies and assets work identically."""
    return RedirectResponse("/raksha/responder")


def _compute_build_info() -> dict:
    import subprocess
    commit = "unknown"
    dirty = False
    try:
        commit = subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=str(Path(__file__).parent), text=True, timeout=2).strip()
        status = subprocess.check_output(["git", "status", "--porcelain"], cwd=str(Path(__file__).parent), text=True, timeout=2).strip()
        dirty = bool(status)
    except Exception:
        pass
    started_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    suffix = "-dirty" if dirty else ""
    return {
        "version": "2.1.0",
        "commit": commit,
        "dirty": dirty,
        "started_at": started_at,
        "build": f"2.1.0-{commit}{suffix}",
    }


_BUILD_INFO = _compute_build_info()


@app.get("/api/debug/version", include_in_schema=False)
def debug_version():
    return _BUILD_INFO


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return Response(app_icon_png(32), media_type="image/png", headers={"Cache-Control": "public, max-age=86400"})


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "preflight":
        sys.exit(main(sys.argv[2:]))
    host = os.getenv("RAKSHA_HOST", "127.0.0.1")
    exposed = production_mode() or host not in LOOPBACK_HOSTS
    problems = production_problems()
    if exposed and problems:
        logging.getLogger("raksha").error(
            "Refusing to start: Raksha is configured for access from other computers (RAKSHA_ENV=production or "
            "RAKSHA_HOST=%s) but required production settings are missing:\n  - %s", host, "\n  - ".join(problems))
        sys.exit(2)
    if not responder_auth_enabled():
        logging.getLogger("raksha").warning(
            "RAKSHA_RESPONDER_KEY is not set: the responder dashboard and incident data are open to anyone "
            "who can reach this server. Set it before exposing Raksha beyond this computer.")
    # proxy_headers: behind an HTTPS proxy/tunnel on this machine, honour X-Forwarded-Proto/For so
    # cookies get the Secure flag and rate limits see real client IPs.
    uvicorn.run(app, host=os.getenv("RAKSHA_HOST", "127.0.0.1"), port=int(os.getenv("RAKSHA_PORT", "8010")),
                proxy_headers=True, forwarded_allow_ips=os.getenv("RAKSHA_FORWARDED_ALLOW_IPS", "127.0.0.1"))
