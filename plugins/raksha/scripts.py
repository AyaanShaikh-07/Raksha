"""Every line Raksha may speak. The engine only ever reads from here.

Safety-critical lines (first aid, safe-place, fire/gas) are SCRIPTED and must never be
generated or paraphrased by an LLM.

SIMULATION & DRAFT GUIDANCE DISCLOSURE:
- Every routing, acknowledgement and status message explicitly states that routing is
  SIMULATED and that this prototype is NOT connected to real emergency services.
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
from __future__ import annotations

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
        "en": f"Simulated emergency assistant. {_NC['en']} {_RE['en']} What is your emergency?",
        "hi": f"सिमुलेटेड आपातकालीन सहायक. {_NC['hi']} {_RE['hi']} आपकी emergency क्या है?",
        "kn": f"ಸಿಮ್ಯುಲೇಟೆಡ್ ತುರ್ತು ಸಹಾಯಕ. {_NC['kn']} {_RE['kn']} ನಿಮ್ಮ ತುರ್ತು ಪರಿಸ್ಥಿತಿ ಏನು?",
    },
    "using_location": {
        "en": "Location is used in session memory only to find nearby facilities.",
        "hi": "आस-पास की सुविधाएँ खोजने के लिए आपकी location केवल इस सत्र में उपयोग की जा रही है.",
        "kn": "ಹತ್ತಿರದ ಸೌಲಭ್ಯಗಳನ್ನು ಹುಡುಕಲು ನಿಮ್ಮ ಲೊಕೇಶನ್ ಅನ್ನು ಈ ಸೆಷನ್‌ನಲ್ಲಿ ಮಾತ್ರ ಬಳಸಲಾಗುತ್ತಿದೆ.",
    },
    "ack": {
        "en": "I understand. This is a simulation only.",
        "hi": "मैं समझ गया. यह केवल एक सिमुलेशन है.",
        "kn": "ಅರ್ಥವಾಯಿತು. ಇದು ಕೇವಲ ಸಿಮ್ಯುಲೇಶನ್.",
    },
    "calm": {
        "en": "I'm here with you. This is a simulation only.",
        "hi": "मैं यहीं हूँ. यह केवल एक सिमुलेशन है.",
        "kn": "ನಾನು ಇಲ್ಲೇ ಇದ್ದೇನೆ. ಇದು ಕೇವಲ ಸಿಮ್ಯುಲೇಶನ್.",
    },
    "angry_steady": {
        "en": "I'm here to assist with this simulated triage.",
        "hi": "मैं इस सिमुलेटेड ट्रायज में आपकी सहायता के लिए हूँ.",
        "kn": "ಈ ಸಿಮ್ಯುಲೇಟೆಡ್ ಟ್ರಯಾಜ್‌ನಲ್ಲಿ ನಿಮಗೆ ಸಹಾಯ ಮಾಡಲು ನಾನು ಇಲ್ಲಿದ್ದೇನೆ.",
    },
    # First routing of a call carries the full simulation notice (spoken at most once per call).
    "connect_1": {
        "en": f"Simulated routing only: police selected on simulated extension 1. {_FULL['en']}",
        "hi": f"केवल सिमुलेटेड रूटिंग: सिमुलेटेड extension 1 पर police चुनी गई है. {_FULL['hi']}",
        "kn": f"ಸಿಮ್ಯುಲೇಟೆಡ್ ರೂಟಿಂಗ್ ಮಾತ್ರ: ಸಿಮ್ಯುಲೇಟೆಡ್ ಎಕ್ಸ್‌ಟೆನ್ಶನ್ 1 ರಲ್ಲಿ ಪೊಲೀಸ್ ಆಯ್ಕೆ ಮಾಡಲಾಗಿದೆ. {_FULL['kn']}",
    },
    "connect_2": {
        "en": f"Simulated routing only: ambulance selected on simulated extension 2. {_FULL['en']}",
        "hi": f"केवल सिमुलेटेड रूटिंग: सिमुलेटेड extension 2 पर ambulance चुनी गई है. {_FULL['hi']}",
        "kn": f"ಸಿಮ್ಯುಲೇಟೆಡ್ ರೂಟಿಂಗ್ ಮಾತ್ರ: ಸಿಮ್ಯುಲೇಟೆಡ್ ಎಕ್ಸ್‌ಟೆನ್ಶನ್ 2 ರಲ್ಲಿ ಆಂಬ್ಯುಲೆನ್ಸ್ ಆಯ್ಕೆ ಮಾಡಲಾಗಿದೆ. {_FULL['kn']}",
    },
    "connect_3": {
        "en": f"Simulated routing only: fire station selected on simulated extension 3. {_FULL['en']}",
        "hi": f"केवल सिमुलेटेड रूटिंग: सिमुलेटेड extension 3 पर fire station चुना गया है. {_FULL['hi']}",
        "kn": f"ಸಿಮ್ಯುಲೇಟೆಡ್ ರೂಟಿಂಗ್ ಮಾತ್ರ: ಸಿಮ್ಯುಲೇಟೆಡ್ ಎಕ್ಸ್‌ಟೆನ್ಶನ್ 3 ರಲ್ಲಿ ಅಗ್ನಿಶಾಮಕ ದಳ ಆಯ್ಕೆ ಮಾಡಲಾಗಿದೆ. {_FULL['kn']}",
    },
    "also_1": {
        "en": f"Simulated routing only: police also selected on simulated extension 1. {_NC['en']}",
        "hi": f"केवल सिमुलेटेड रूटिंग: सिमुलेटेड extension 1 पर police भी चुनी गई है. {_NC['hi']}",
        "kn": f"ಸಿಮ್ಯುಲೇಟೆಡ್ ರೂಟಿಂಗ್ ಮಾತ್ರ: ಸಿಮ್ಯುಲೇಟೆಡ್ ಎಕ್ಸ್‌ಟೆನ್ಶನ್ 1 ರಲ್ಲಿ ಪೊಲೀಸ್ ಸಹ ಆಯ್ಕೆ ಮಾಡಲಾಗಿದೆ. {_NC['kn']}",
    },
    "also_2": {
        "en": f"Simulated routing only: ambulance also selected on simulated extension 2. {_NC['en']}",
        "hi": f"केवल सिमुलेटेड रूटिंग: सिमुलेटेड extension 2 पर ambulance भी चुनी गई है. {_NC['hi']}",
        "kn": f"ಸಿಮ್ಯುಲೇಟೆಡ್ ರೂಟಿಂಗ್ ಮಾತ್ರ: ಸಿಮ್ಯುಲೇಟೆಡ್ ಎಕ್ಸ್‌ಟೆನ್ಶನ್ 2 ರಲ್ಲಿ ಆಂಬ್ಯುಲೆನ್ಸ್ ಸಹ ಆಯ್ಕೆ ಮಾಡಲಾಗಿದೆ. {_NC['kn']}",
    },
    "also_3": {
        "en": f"Simulated routing only: fire station also selected on simulated extension 3. {_NC['en']}",
        "hi": f"केवल सिमुलेटेड रूटिंग: सिमुलेटेड extension 3 पर fire station भी चुना गया है. {_NC['hi']}",
        "kn": f"ಸಿಮ್ಯುಲೇಟೆಡ್ ರೂಟಿಂಗ್ ಮಾತ್ರ: ಸಿಮ್ಯುಲೇಟೆಡ್ ಎಕ್ಸ್‌ಟೆನ್ಶನ್ 3 ರಲ್ಲಿ ಅಗ್ನಿಶಾಮಕ ದಳ ಸಹ ಆಯ್ಕೆ ಮಾಡಲಾಗಿದೆ. {_NC['kn']}",
    },
    "location_ok": {
        "en": f"Thank you, location recorded for this simulation only. {_NC['en']}",
        "hi": f"धन्यवाद, केवल इस सिमुलेशन के लिए स्थान दर्ज कर लिया गया है. {_NC['hi']}",
        "kn": f"ಧನ್ಯವಾದ, ಈ ಸಿಮ್ಯುಲೇಶನ್‌ಗಾಗಿ ಮಾತ್ರ ಸ್ಥಳವನ್ನು ದಾಖಲಿಸಲಾಗಿದೆ. {_NC['kn']}",
    },
    "keep_moving": {
        "en": f"Keep moving toward people and light. Police routing is simulated only. {_NC['en']}",
        "hi": f"लोगों और रोशनी की तरफ़ चलते रहिए. Police रूटिंग केवल सिमुलेटेड है. {_NC['hi']}",
        "kn": f"ಜನ ಮತ್ತು ಬೆಳಕಿನ ಕಡೆ ಹೋಗುತ್ತಲೇ ಇರಿ. ಪೊಲೀಸ್ ರೂಟಿಂಗ್ ಸಿಮ್ಯುಲೇಟೆಡ್ ಮಾತ್ರ. {_NC['kn']}",
    },
    "stay_line": {
        "en": f"This simulated session remains open. {_RE['en']}",
        "hi": f"यह सिमुलेटेड सत्र खुला है. {_RE['hi']}",
        "kn": f"ಈ ಸಿಮ್ಯುಲೇಟೆಡ್ ಸೆಷನ್ ತೆರೆದಿದೆ. {_RE['kn']}",
    },
    "still_here": {
        "en": "I'm still here. Tell me what's happening.",
        "hi": "मैं यहीं हूँ. बताइए क्या हो रहा है.",
        "kn": "ನಾನು ಇಲ್ಲೇ ಇದ್ದೇನೆ. ಏನಾಗುತ್ತಿದೆ ಹೇಳಿ.",
    },
    "still_here_help": {
        "en": f"I'm still here in this simulated session. {_NC['en']} {_RE['en']}",
        "hi": f"मैं इस सिमुलेटेड सत्र में यहीं हूँ. {_NC['hi']} {_RE['hi']}",
        "kn": f"ನಾನು ಈ ಸಿಮ್ಯುಲೇಟೆಡ್ ಸೆಷನ್‌ನಲ್ಲಿ ಇಲ್ಲೇ ಇದ್ದೇನೆ. {_NC['kn']} {_RE['kn']}",
    },
    # Situation 3: exactly one triage question
    "triage_question": {
        "en": "Is anyone hurt, is there a fire, or are you in danger from someone?",
        "hi": "क्या कोई घायल है, कहीं आग लगी है, या आपको किसी से खतरा है?",
        "kn": "ಯಾರಿಗಾದರೂ ಗಾಯವಾಗಿದೆಯಾ, ಬೆಂಕಿ ಇದೆಯಾ, ಅಥವಾ ಯಾರಿಂದಾದರೂ ನಿಮಗೆ ಅಪಾಯವಿದೆಯಾ?",
    },
    "triage_options": {
        "en": "Simulated police, ambulance, or fire? You can also press 1, 2 or 3.",
        "hi": "सिमुलेटेड police, ambulance, या fire? आप 1, 2 या 3 भी दबा सकते हैं.",
        "kn": "ಸಿಮ್ಯುಲೇಟೆಡ್ ಪೊಲೀಸ್, ಆಂಬ್ಯುಲೆನ್ಸ್, ಅಥವಾ ಅಗ್ನಿಶಾಮಕ? 1, 2 ಅಥವಾ 3 ಒತ್ತಬಹುದು.",
    },
    # Situations 5 / 13: silent caller
    "need_help_keypad": {
        "en": "Do you need help? In this simulation, if you can't talk, press 1 for police, 2 for ambulance, 3 for fire.",
        "hi": "क्या आपको मदद चाहिए? इस सिमुलेशन में अगर बोल नहीं सकते, तो police के लिए 1, ambulance के लिए 2, fire के लिए 3 दबाइए.",
        "kn": "ನಿಮಗೆ ಸಹಾಯ ಬೇಕೆ? ಈ ಸಿಮ್ಯುಲೇಶನ್‌ನಲ್ಲಿ ಮಾತನಾಡಲು ಆಗದಿದ್ದರೆ, ಪೊಲೀಸ್‌ಗೆ 1, ಆಂಬ್ಯುಲೆನ್ಸ್‌ಗೆ 2, ಅಗ್ನಿಶಾಮಕಕ್ಕೆ 3 ಒತ್ತಿ.",
    },
    "silent_routed": {
        "en": f"Simulated silent-call routing only: police selected on simulated extension 1. {_FULL['en']}",
        "hi": f"केवल सिमुलेटेड साइलेंट-कॉल रूटिंग: सिमुलेटेड extension 1 पर police चुनी गई है. {_FULL['hi']}",
        "kn": f"ಸಿಮ್ಯುಲೇಟೆಡ್ ಸೈಲೆಂಟ್-ಕಾಲ್ ರೂಟಿಂಗ್ ಮಾತ್ರ: ಸಿಮ್ಯುಲೇಟೆಡ್ ಎಕ್ಸ್‌ಟೆನ್ಶನ್ 1 ರಲ್ಲಿ ಪೊಲೀಸ್ ಆಯ್ಕೆ ಮಾಡಲಾಗಿದೆ. {_FULL['kn']}",
    },
    "silent_still_here": {
        "en": "I'm still here (simulation). Press 1, 2 or 3 if you need simulated routing.",
        "hi": "मैं यहीं हूँ (सिमुलेशन). सिमुलेटेड रूटिंग के लिए 1, 2 या 3 दबाइए.",
        "kn": "ನಾನು ಇಲ್ಲೇ ಇದ್ದೇನೆ (ಸಿಮ್ಯುಲೇಶನ್). ಸಿಮ್ಯುಲೇಟೆಡ್ ರೂಟಿಂಗ್‌ಗಾಗಿ 1, 2 ಅಥವಾ 3 ಒತ್ತಿ.",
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
        "en": f"Simulated police routing only. {_NC['en']} {_RE['en']} Stay quiet.",
        "hi": f"केवल सिमुलेटेड police रूटिंग. {_NC['hi']} {_RE['hi']} चुप रहिए.",
        "kn": f"ಸಿಮ್ಯುಲೇಟೆಡ್ ಪೊಲೀಸ್ ರೂಟಿಂಗ್ ಮಾತ್ರ. {_NC['kn']} {_RE['kn']} ಮೌನವಾಗಿರಿ.",
    },
    # Section 8: safe-place guidance (scripted, with explicit simulation notice)
    "safe_place": {
        "en": ("[Unapproved draft safety guidance] Police routing is simulated only. " + _NC["en"] + " "
               "Move toward a place with people: an open shop, a petrol station, a hospital or a "
               "police station. Stay in well-lit areas. Don't go to an empty place."),
        "hi": ("[अस्वीकृत ड्राफ्ट सुरक्षा मार्गदर्शन] Police रूटिंग केवल सिमुलेटेड है. " + _NC["hi"] + " "
               "ऐसी जगह की तरफ़ जाइए जहाँ लोग हों: खुली दुकान, petrol pump, hospital या police station. "
               "रोशनी वाली जगह पर रहिए. किसी सुनसान जगह पर मत जाइए."),
        "kn": ("[ಅನುಮೋದಿಸದ ಕರಡು ಸುರಕ್ಷತಾ ಮಾರ್ಗದರ್ಶನ] ಪೊಲೀಸ್ ರೂಟಿಂಗ್ ಸಿಮ್ಯುಲೇಟೆಡ್ ಮಾತ್ರ. " + _NC["kn"] + " "
               "ಜನರಿರುವ ಸ್ಥಳದ ಕಡೆ ಹೋಗಿ: ತೆರೆದ ಅಂಗಡಿ, ಪೆಟ್ರೋಲ್ ಬಂಕ್, ಆಸ್ಪತ್ರೆ ಅಥವಾ ಪೊಲೀಸ್ ಠಾಣೆ. "
               "ಬೆಳಕಿರುವ ಜಾಗದಲ್ಲೇ ಇರಿ. ಖಾಲಿ ಜಾಗಕ್ಕೆ ಹೋಗಬೇಡಿ."),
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
        "en": f"Good. Stay there with people around. This is a simulation only. {_NC['en']} {_RE['en']}",
        "hi": f"बहुत अच्छा. लोगों के पास वहीं रहिए. यह केवल एक सिमुलेशन है. {_NC['hi']} {_RE['hi']}",
        "kn": f"ಒಳ್ಳೆಯದು. ಜನರ ಜೊತೆ ಅಲ್ಲೇ ಇರಿ. ಇದು ಕೇವಲ ಸಿಮ್ಯುಲೇಶನ್. {_NC['kn']} {_RE['kn']}",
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
        "en": f"Location could not be confirmed. Simulated routing only. {_NC['en']} {_RE['en']}",
        "hi": f"स्थान की पुष्टि नहीं हो सकी. केवल सिमुलेटेड रूटिंग. {_NC['hi']} {_RE['hi']}",
        "kn": f"ಸ್ಥಳವನ್ನು ದೃಢೀಕರಿಸಲು ಸಾಧ್ಯವಾಗಲಿಲ್ಲ. ಸಿಮ್ಯುಲೇಟೆಡ್ ರೂಟಿಂಗ್ ಮಾತ್ರ. {_NC['kn']} {_RE['kn']}",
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
        "en": f"This simulated session is flagged for simulated human review. {_NC['en']} {_RE['en']}",
        "hi": f"इस सिमुलेटेड सत्र को सिमुलेटेड मानवीय समीक्षा के लिए चिह्नित किया गया है. {_NC['hi']} {_RE['hi']}",
        "kn": f"ಈ ಸಿಮ್ಯುಲೇಟೆಡ್ ಸೆಷನ್ ಅನ್ನು ಸಿಮ್ಯುಲೇಟೆಡ್ ಮಾನವ ಪರಿಶೀಲನೆಗೆ ಗುರುತಿಸಲಾಗಿದೆ. {_NC['kn']} {_RE['kn']}",
    },
    "mh_stay": {
        "en": "I'm right here with you in this simulated session. Human review is flagged.",
        "hi": "मैं इस सिमुलेटेड सत्र में आपके साथ हूँ. मानवीय समीक्षा चिह्नित है.",
        "kn": "ಈ ಸಿಮ್ಯುಲೇಟೆಡ್ ಸೆಷನ್‌ನಲ್ಲಿ ನಾನು ನಿಮ್ಮ ಜೊತೆ ಇದ್ದೇನೆ. ಮಾನವ ಪರಿಶೀಲನೆಗೆ ಗುರುತಿಸಲಾಗಿದೆ.",
    },
    # Situation 12 (always English, very simple)
    "language_barrier": {
        "en": "Simulation only. Not connected to real emergency services. Press 1 police, 2 ambulance, 3 fire.",
    },
    # Situation 14
    "prank_check": {
        "en": "Is this a real emergency?",
        "hi": "क्या ये सच में emergency है?",
        "kn": "ಇದು ನಿಜವಾದ ತುರ್ತು ಪರಿಸ್ಥಿತಿಯೇ?",
    },
    "non_emergency": {
        "en": "This simulated line is for emergency triage demos. I'm here if anything changes.",
        "hi": "यह सिमुलेटेड लाइन आपातकालीन ट्रायज डेमो के लिए है. कुछ बदले तो मैं यहीं हूँ.",
        "kn": "ಈ ಸಿಮ್ಯುಲೇಟೆಡ್ ಲೈನ್ ತುರ್ತು ಟ್ರಯಾಜ್ ಡೆಮೊಗಾಗಿ ಇದೆ. ಏನಾದರೂ ಬದಲಾದರೆ ನಾನು ಇಲ್ಲೇ ಇದ್ದೇನೆ.",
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
        "en": f"I'll keep this simulated line open. Routing is simulated only. {_NC['en']} {_RE['en']}",
        "hi": f"मैं यह सिमुलेटेड line खुली रखूँगा. रूटिंग केवल सिमुलेटेड है. {_NC['hi']} {_RE['hi']}",
        "kn": f"ನಾನು ಈ ಸಿಮ್ಯುಲೇಟೆಡ್ ಲೈನ್ ತೆರೆದಿಡುತ್ತೇನೆ. ರೂಟಿಂಗ್ ಸಿಮ್ಯುಲೇಟೆಡ್ ಮಾತ್ರ. {_NC['kn']} {_RE['kn']}",
    },
    # Scripted hazard lines [UNAPPROVED DRAFT GUIDANCE]
    "fire_out": {
        "en": "[Unapproved draft guidance] Get everyone out now. Don't go back inside.",
        "hi": "[अस्वीकृत ड्राफ्ट मार्गदर्शन] सबको अभी बाहर निकालिए. वापस अंदर मत जाइए.",
        "kn": "[ಅನುಮೋದಿಸದ ಕರಡು ಮಾರ್ಗದರ್ಶನ] ಎಲ್ಲರನ್ನೂ ಈಗಲೇ ಹೊರಗೆ ಕರೆತನ್ನಿ. ಮತ್ತೆ ಒಳಗೆ ಹೋಗಬೇಡಿ.",
    },
    "gas_leak": {
        "en": "[Unapproved draft guidance] Don't switch anything on or off. Get everyone out now.",
        "hi": "[अस्वीकृत ड्राफ्ट मार्गदर्शन] कोई भी switch चालू या बंद मत कीजिए. सबको अभी बाहर निकालिए.",
        "kn": "[ಅನುಮೋದಿಸದ ಕರಡು ಮಾರ್ಗದರ್ಶನ] ಯಾವುದೇ ಸ್ವಿಚ್ ಆನ್ ಅಥವಾ ಆಫ್ ಮಾಡಬೇಡಿ. ಎಲ್ಲರನ್ನೂ ಈಗಲೇ ಹೊರಗೆ ಕರೆತನ್ನಿ.",
    },
    "keep_distance": {
        "en": "[Unapproved draft guidance] Stay at a safe distance. Don't go closer.",
        "hi": "[अस्वीकृत ड्राफ्ट मार्गदर्शन] सुरक्षित दूरी पर रहिए. पास मत जाइए.",
        "kn": "[ಅನುಮೋದಿಸದ ಕರಡು ಮಾರ್ಗದರ್ಶನ] ಸುರಕ್ಷಿತ ದೂರದಲ್ಲಿರಿ. ಹತ್ತಿರ ಹೋಗಬೇಡಿ.",
    },
}

# Section 9: first aid. Read line by line, never paraphrased.
# Clearly labeled as UNAPPROVED DRAFT GUIDANCE (Feature 6). Never invent medical instructions.
FIRST_AID = {
    "cpr": {
        "en": ["[Unapproved draft first-aid guidance] Lay them flat on their back on the floor.",
               "[Unapproved draft first-aid guidance] Put both hands in the middle of the chest.",
               "[Unapproved draft first-aid guidance] Push hard and fast, about two pushes every second.",
               "[Unapproved draft first-aid guidance] Keep going until a trained responder takes over or they start breathing."],
        "hi": ["[अस्वीकृत ड्राफ्ट प्राथमिक उपचार] उन्हें ज़मीन पर पीठ के बल सीधा लिटाइए.",
               "[अस्वीकृत ड्राफ्ट प्राथमिक उपचार] दोनों हाथ छाती के बीच में रखिए.",
               "[अस्वीकृत ड्राफ्ट प्राथमिक उपचार] ज़ोर से और तेज़ दबाइए, हर सेकंड में करीब दो बार.",
               "[अस्वीकृत ड्राफ्ट प्राथमिक उपचार] प्रशिक्षित मदद मिलने या साँस लौटने तक रुकिए मत."],
        "kn": ["[ಅನುಮೋದಿಸದ ಕರಡು ಪ್ರಥಮ ಚಿಕಿತ್ಸೆ] ಅವರನ್ನು ನೆಲದ ಮೇಲೆ ಬೆನ್ನಿನ ಮೇಲೆ ನೇರವಾಗಿ ಮಲಗಿಸಿ.",
               "[ಅನುಮೋದಿಸದ ಕರಡು ಪ್ರಥಮ ಚಿಕಿತ್ಸೆ] ಎರಡೂ ಕೈಗಳನ್ನು ಎದೆಯ ಮಧ್ಯದಲ್ಲಿ ಇಡಿ.",
               "[ಅನುಮೋದಿಸದ ಕರಡು ಪ್ರಥಮ ಚಿಕಿತ್ಸೆ] ಗಟ್ಟಿಯಾಗಿ ಮತ್ತು ವೇಗವಾಗಿ ಒತ್ತಿ, ಪ್ರತಿ ಸೆಕೆಂಡಿಗೆ ಸುಮಾರು ಎರಡು ಬಾರಿ.",
               "[ಅನುಮೋದಿಸದ ಕರಡು ಪ್ರಥಮ ಚಿಕಿತ್ಸೆ] ತರಬೇತಿ ಪಡೆದ ಸಹಾಯ ಸಿಗುವವರೆಗೆ ಅಥವಾ ಉಸಿರಾಟ ಶುರುವಾಗುವವರೆಗೆ ನಿಲ್ಲಿಸಬೇಡಿ."],
    },
    "choking": {
        "en": ["[Unapproved draft first-aid guidance] If they can cough, tell them to keep coughing.",
               "[Unapproved draft first-aid guidance] If they can't cough or breathe, hit firmly between the shoulder blades, five times.",
               "[Unapproved draft first-aid guidance] Then five quick pushes inward and upward, just above the belly button.",
               "[Unapproved draft first-aid guidance] Repeat until the obstruction clears."],
        "hi": ["[अस्वीकृत ड्राफ्ट प्राथमिक उपचार] अगर वो खाँस पा रहे हैं, तो खाँसते रहने को कहिए.",
               "[अस्वीकृत ड्राफ्ट प्राथमिक उपचार] अगर खाँस या साँस नहीं ले पा रहे, तो कंधों के बीच पीठ पर पाँच बार ज़ोर से मारिए.",
               "[अस्वीकृत ड्राफ्ट प्राथमिक उपचार] फिर नाभि के ठीक ऊपर, अंदर और ऊपर की ओर पाँच बार तेज़ी से दबाइए.",
               "[अस्वीकृत ड्राफ्ट प्राथमिक उपचार] चीज़ निकलने तक दोहराते रहिए."],
        "kn": ["[ಅನುಮೋದಿಸದ ಕರಡು ಪ್ರಥಮ ಚಿಕಿತ್ಸೆ] ಅವರು ಕೆಮ್ಮಲು ಸಾಧ್ಯವಾದರೆ, ಕೆಮ್ಮುತ್ತಲೇ ಇರಲು ಹೇಳಿ.",
               "[ಅನುಮೋದಿಸದ ಕರಡು ಪ್ರಥಮ ಚಿಕಿತ್ಸೆ] ಕೆಮ್ಮಲು ಅಥವಾ ಉಸಿರಾಡಲು ಆಗದಿದ್ದರೆ, ಭುಜಗಳ ನಡುವೆ ಬೆನ್ನಿಗೆ ಐದು ಬಾರಿ ಗಟ್ಟಿಯಾಗಿ ತಟ್ಟಿ.",
               "[ಅನುಮೋದಿಸದ ಕರಡು ಪ್ರಥಮ ಚಿಕಿತ್ಸೆ] ನಂತರ ಹೊಕ್ಕುಳಿನ ಸ್ವಲ್ಪ ಮೇಲೆ, ಒಳಗೆ ಮತ್ತು ಮೇಲಕ್ಕೆ ಐದು ಬಾರಿ ವೇಗವಾಗಿ ಒತ್ತಿ.",
               "[ಅನುಮೋದಿಸದ ಕರಡು ಪ್ರಥಮ ಚಿಕಿತ್ಸೆ] ವಸ್ತು ಹೊರಬರುವವರೆಗೆ ಮುಂದುವರಿಸಿ."],
    },
    "bleeding": {
        "en": ["[Unapproved draft first-aid guidance] Press firmly on the wound with a clean cloth.",
               "[Unapproved draft first-aid guidance] Keep pressing. Don't lift the cloth to check.",
               "[Unapproved draft first-aid guidance] If blood soaks through, add more cloth on top and keep pressing."],
        "hi": ["[अस्वीकृत ड्राफ्ट प्राथमिक उपचार] साफ़ कपड़े से घाव पर ज़ोर से दबाइए.",
               "[अस्वीकृत ड्राफ्ट प्राथमिक उपचार] दबाते रहिए. देखने के लिए कपड़ा मत हटाइए.",
               "[अस्वीकृत ड्राफ्ट प्राथमिक उपचार] खून कपड़े से बाहर आए तो ऊपर और कपड़ा रखकर दबाते रहिए."],
        "kn": ["[ಅನುಮೋದಿಸದ ಕರಡು ಪ್ರಥಮ ಚಿಕಿತ್ಸೆ] ಸ್ವಚ್ಛ ಬಟ್ಟೆಯಿಂದ ಗಾಯದ ಮೇಲೆ ಗಟ್ಟಿಯಾಗಿ ಒತ್ತಿ.",
               "[ಅನುಮೋದಿಸದ ಕರಡು ಪ್ರಥಮ ಚಿಕಿತ್ಸೆ] ಒತ್ತುತ್ತಲೇ ಇರಿ. ನೋಡಲು ಬಟ್ಟೆ ತೆಗೆಯಬೇಡಿ.",
               "[ಅನುಮೋದಿಸದ ಕರಡು ಪ್ರಥಮ ಚಿಕಿತ್ಸೆ] ರಕ್ತ ಬಟ್ಟೆಯಿಂದ ಹೊರಬಂದರೆ, ಮೇಲೆ ಇನ್ನೊಂದು ಬಟ್ಟೆ ಇಟ್ಟು ಒತ್ತುತ್ತಲೇ ಇರಿ."],
    },
    "burns": {
        "en": ["[Unapproved draft first-aid guidance] Move away from the heat if it is safe.",
               "[Unapproved draft first-aid guidance] Cool the burn under cool running water for twenty minutes.",
               "[Unapproved draft first-aid guidance] Don't put ice, butter or toothpaste on it."],
        "hi": ["[अस्वीकृत ड्राफ्ट प्राथमिक उपचार] अगर सुरक्षित हो तो गर्मी से दूर हटिए.",
               "[अस्वीकृत ड्राफ्ट प्राथमिक उपचार] जली जगह को बीस मिनट तक बहते ठंडे पानी में रखिए.",
               "[अस्वीकृत ड्राफ्ट प्राथमिक उपचार] बर्फ़, मक्खन या toothpaste मत लगाइए."],
        "kn": ["[ಅನುಮೋದಿಸದ ಕರಡು ಪ್ರಥಮ ಚಿಕಿತ್ಸೆ] ಸುರಕ್ಷಿತವಾಗಿದ್ದರೆ ಶಾಖದಿಂದ ದೂರ ಸರಿಯಿರಿ.",
               "[ಅನುಮೋದಿಸದ ಕರಡು ಪ್ರಥಮ ಚಿಕಿತ್ಸೆ] ಸುಟ್ಟ ಜಾಗವನ್ನು ಇಪ್ಪತ್ತು ನಿಮಿಷ ಹರಿಯುವ ತಣ್ಣೀರಿನಲ್ಲಿ ಇಡಿ.",
               "[ಅನುಮೋದಿಸದ ಕರಡು ಪ್ರಥಮ ಚಿಕಿತ್ಸೆ] ಐಸ್, ಬೆಣ್ಣೆ ಅಥವಾ ಟೂತ್‌ಪೇಸ್ಟ್ ಹಚ್ಚಬೇಡಿ."],
    },
    "seizure": {
        "en": ["[Unapproved draft first-aid guidance] Clear the space around them. Don't hold them down.",
               "[Unapproved draft first-aid guidance] Don't put anything in their mouth.",
               "[Unapproved draft first-aid guidance] When the shaking stops, turn them gently onto their side."],
        "hi": ["[अस्वीकृत ड्राफ्ट प्राथमिक उपचार] उनके आसपास की जगह खाली कीजिए. उन्हें पकड़कर मत रोकिए.",
               "[अस्वीकृत ड्राफ्ट प्राथमिक उपचार] उनके मुँह में कुछ मत डालिए.",
               "[अस्वीकृत ड्राफ्ट प्राथमिक उपचार] झटके रुकने पर उन्हें धीरे से करवट पर लिटाइए."],
        "kn": ["[ಅನುಮೋದಿಸದ ಕರಡು ಪ್ರಥಮ ಚಿಕಿತ್ಸೆ] ಅವರ ಸುತ್ತಲಿನ ಜಾಗ ಖಾಲಿ ಮಾಡಿ. ಅವರನ್ನು ಹಿಡಿದು ತಡೆಯಬೇಡಿ.",
               "[ಅನುಮೋದಿಸದ ಕರಡು ಪ್ರಥಮ ಚಿಕಿತ್ಸೆ] ಅವರ ಬಾಯಿಗೆ ಏನನ್ನೂ ಹಾಕಬೇಡಿ.",
               "[ಅನುಮೋದಿಸದ ಕರಡು ಪ್ರಥಮ ಚಿಕಿತ್ಸೆ] ನಡುಕ ನಿಂತ ಮೇಲೆ ಅವರನ್ನು ನಿಧಾನವಾಗಿ ಮಗ್ಗುಲಿಗೆ ತಿರುಗಿಸಿ."],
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

# Concise scripted prompts for Discreet Text Mode (explicitly stating simulated routing; not connected to real services)
DISCREET_LINES = {
    "greeting": {"en": "[Sim] Emergency text mode. Not connected to real emergency services. If real, contact emergency services directly. Type or tap 1/2/3.", "hi": "[Sim] आपातकालीन चैट. वास्तविक आपातकालीन सेवाओं से जुड़ा नहीं. वास्तविक आपातकाल हो तो सीधे आपातकालीन सेवा से संपर्क करें. लिखें या 1/2/3 चुनें.", "kn": "[Sim] ತುರ್ತು ಚಾಟ್. ನಿಜವಾದ ತುರ್ತು ಸೇವೆಗಳಿಗೆ ಸಂಪರ್ಕವಿಲ್ಲ. ನಿಜವಾದ ತುರ್ತು ಪರಿಸ್ಥಿತಿಯಾದರೆ ನೇರವಾಗಿ ತುರ್ತು ಸೇವೆಯನ್ನು ಸಂಪರ್ಕಿಸಿ. ಟೈಪ್ ಮಾಡಿ ಅಥವಾ 1/2/3 ಒತ್ತಿ."},
    "using_location": {"en": "Location active (session memory only).", "hi": "Location सक्रिय (केवल सत्र मेमोरी).", "kn": "ಲೊಕೇಶನ್ ಸಕ್ರಿಯ (ಸೆಷನ್ ಮೆಮೊರಿ ಮಾತ್ರ)."},
    "ack": {"en": "[Simulation only] Noted.", "hi": "[केवल सिमुलेशन] नोट किया.", "kn": "[ಸಿಮ್ಯುಲೇಶನ್ ಮಾತ್ರ] ಗಮನಿಸಲಾಗಿದೆ."},
    "calm": {"en": "[Simulation only] Here with you.", "hi": "[केवल सिमुलेशन] हम साथ हैं.", "kn": "[ಸಿಮ್ಯುಲೇಶನ್ ಮಾತ್ರ] ಜೊತೆಗಿದ್ದೇವೆ."},
    "connect_1": {"en": "[Sim Only] Ext 1 Police selected. Simulated request recorded; not connected to real emergency services. If real, contact emergency services directly.", "hi": "[Sim Only] Ext 1 Police चुनी गई. सिमुलेटेड अनुरोध दर्ज; वास्तविक आपातकालीन सेवाओं से जुड़ा नहीं. वास्तविक आपातकाल हो तो सीधे आपातकालीन सेवा से संपर्क करें.", "kn": "[Sim Only] Ext 1 ಪೊಲೀಸ್ ಆಯ್ಕೆ. ಸಿಮ್ಯುಲೇಟೆಡ್ ವಿನಂತಿ ದಾಖಲಾಗಿದೆ; ನಿಜವಾದ ತುರ್ತು ಸೇವೆಗಳಿಗೆ ಸಂಪರ್ಕವಿಲ್ಲ. ನಿಜವಾದ ತುರ್ತು ಪರಿಸ್ಥಿತಿಯಾದರೆ ನೇರವಾಗಿ ತುರ್ತು ಸೇವೆಯನ್ನು ಸಂಪರ್ಕಿಸಿ."},
    "connect_2": {"en": "[Sim Only] Ext 2 Ambulance selected. Simulated request recorded; not connected to real emergency services. If real, contact emergency services directly.", "hi": "[Sim Only] Ext 2 Ambulance चुनी गई. सिमुलेटेड अनुरोध दर्ज; वास्तविक आपातकालीन सेवाओं से जुड़ा नहीं. वास्तविक आपातकाल हो तो सीधे आपातकालीन सेवा से संपर्क करें.", "kn": "[Sim Only] Ext 2 ಆಂಬ್ಯುಲೆನ್ಸ್ ಆಯ್ಕೆ. ಸಿಮ್ಯುಲೇಟೆಡ್ ವಿನಂತಿ ದಾಖಲಾಗಿದೆ; ನಿಜವಾದ ತುರ್ತು ಸೇವೆಗಳಿಗೆ ಸಂಪರ್ಕವಿಲ್ಲ. ನಿಜವಾದ ತುರ್ತು ಪರಿಸ್ಥಿತಿಯಾದರೆ ನೇರವಾಗಿ ತುರ್ತು ಸೇವೆಯನ್ನು ಸಂಪರ್ಕಿಸಿ."},
    "connect_3": {"en": "[Sim Only] Ext 3 Fire selected. Simulated request recorded; not connected to real emergency services. If real, contact emergency services directly.", "hi": "[Sim Only] Ext 3 Fire चुनी गई. सिमुलेटेड अनुरोध दर्ज; वास्तविक आपातकालीन सेवाओं से जुड़ा नहीं. वास्तविक आपातकाल हो तो सीधे आपातकालीन सेवा से संपर्क करें.", "kn": "[Sim Only] Ext 3 ಅಗ್ನಿಶಾಮಕ ಆಯ್ಕೆ. ಸಿಮ್ಯುಲೇಟೆಡ್ ವಿನಂತಿ ದಾಖಲಾಗಿದೆ; ನಿಜವಾದ ತುರ್ತು ಸೇವೆಗಳಿಗೆ ಸಂಪರ್ಕವಿಲ್ಲ. ನಿಜವಾದ ತುರ್ತು ಪರಿಸ್ಥಿತಿಯಾದರೆ ನೇರವಾಗಿ ತುರ್ತು ಸೇವೆಯನ್ನು ಸಂಪರ್ಕಿಸಿ."},
    "also_1": {"en": "[Sim Only] +Ext 1 Police also selected (not connected to real emergency services).", "hi": "[Sim Only] +Ext 1 Police भी चुनी गई (वास्तविक आपातकालीन सेवाओं से जुड़ा नहीं).", "kn": "[Sim Only] +Ext 1 ಪೊಲೀಸ್ ಸಹ ಆಯ್ಕೆ (ನಿಜವಾದ ತುರ್ತು ಸೇವೆಗಳಿಗೆ ಸಂಪರ್ಕವಿಲ್ಲ)."},
    "also_2": {"en": "[Sim Only] +Ext 2 Ambulance also selected (not connected to real emergency services).", "hi": "[Sim Only] +Ext 2 Ambulance भी चुनी गई (वास्तविक आपातकालीन सेवाओं से जुड़ा नहीं).", "kn": "[Sim Only] +Ext 2 ಆಂಬ್ಯುಲೆನ್ಸ್ ಸಹ ಆಯ್ಕೆ (ನಿಜವಾದ ತುರ್ತು ಸೇವೆಗಳಿಗೆ ಸಂಪರ್ಕವಿಲ್ಲ)."},
    "also_3": {"en": "[Sim Only] +Ext 3 Fire also selected (not connected to real emergency services).", "hi": "[Sim Only] +Ext 3 Fire भी चुनी गई (वास्तविक आपातकालीन सेवाओं से जुड़ा नहीं).", "kn": "[Sim Only] +Ext 3 ಅಗ್ನಿಶಾಮಕ ಸಹ ಆಯ್ಕೆ (ನಿಜವಾದ ತುರ್ತು ಸೇವೆಗಳಿಗೆ ಸಂಪರ್ಕವಿಲ್ಲ)."},
    "stay_line": {"en": "Simulated session open. If real, contact emergency services directly.", "hi": "सिमुलेटेड सत्र खुला है. वास्तविक आपातकाल हो तो सीधे आपातकालीन सेवा से संपर्क करें.", "kn": "ಸಿಮ್ಯುಲೇಟೆಡ್ ಸೆಷನ್ ತೆರೆದಿದೆ. ನಿಜವಾದ ತುರ್ತು ಪರಿಸ್ಥಿತಿಯಾದರೆ ನೇರವಾಗಿ ತುರ್ತು ಸೇವೆಯನ್ನು ಸಂಪರ್ಕಿಸಿ."},
    "still_here_help": {"en": "Simulated session (not connected to real emergency services).", "hi": "सिमुलेटेड सत्र (वास्तविक आपातकालीन सेवाओं से जुड़ा नहीं).", "kn": "ಸಿಮ್ಯುಲೇಟೆಡ್ ಸೆಷನ್ (ನಿಜವಾದ ತುರ್ತು ಸೇವೆಗಳಿಗೆ ಸಂಪರ್ಕವಿಲ್ಲ)."},
    "triage_question": {"en": "1=Police, 2=Medical, 3=Fire? (Simulated)", "hi": "1=Police, 2=Medical, 3=Fire? (सिमुलेटेड)", "kn": "1=ಪೊಲೀಸ್, 2=ಆಂಬ್ಯುಲೆನ್ಸ್, 3=ಅಗ್ನಿಶಾಮಕ? (ಸಿಮ್ಯುಲೇಟೆಡ್)"},
    "yesno_danger": {"en": "In danger from someone? (Yes/No)", "hi": "किसी से खतरा है? (हाँ/ना)", "kn": "ಯಾರಿಂದಾದರೂ ಅಪಾಯವಿದೆಯೇ? (ಹೌದು/ಇಲ್ಲ)"},
    "yesno_hurt": {"en": "Anyone injured? (Yes/No)", "hi": "कोई घायल है? (हाँ/ना)", "kn": "ಗಾಯವಾಗಿದೆಯೇ? (ಹೌದು/ಇಲ್ಲ)"},
    "yesno_safe_place": {"en": "Are people near you? (Yes/No)", "hi": "पास में लोग हैं? (हाँ/ना)", "kn": "ಹತ್ತಿರ ಜನರಿದ್ದಾರಾ? (ಹೌದು/ಇಲ್ಲ)"},
    "stay_quiet": {"en": "[Sim Only — not connected to real police] If real, contact emergency services directly. Stay silent.", "hi": "[Sim Only — वास्तविक पुलिस से जुड़ा नहीं] वास्तविक आपातकाल हो तो सीधे आपातकालीन सेवा से संपर्क करें. शांत रहें.", "kn": "[Sim Only — ನಿಜವಾದ ಪೊಲೀಸರಿಗೆ ಸಂಪರ್ಕವಿಲ್ಲ] ನಿಜವಾದ ತುರ್ತು ಪರಿಸ್ಥಿತಿಯಾದರೆ ನೇರವಾಗಿ ತುರ್ತು ಸೇವೆಯನ್ನು ಸಂಪರ್ಕಿಸಿ. ಮೌನವಾಗಿರಿ."},
    "safe_place": {"en": "[Draft guidance / Sim only] Move to a lit, busy area.", "hi": "[ड्राफ्ट / केवल सिमुलेशन] रोशनी और भीड़ वाली जगह जाएँ.", "kn": "[ಕರಡು / ಸಿಮ್ಯುಲೇಶನ್ ಮಾತ್ರ] ಜನರಿರುವ ಬೆಳಕಿನ ಜಾಗಕ್ಕೆ ಹೋಗಿ."},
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
