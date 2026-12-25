"""Style-locked caller-facing replies for Raksha.

Every caller-facing line that the conversation layer emits comes from here, keyed by
(message key, reply style). A reply style is the register the caller is speaking:

    en        English
    hinglish  Hindi written in Roman script (mixed with English)
    hi        Hindi in Devanagari script
    kanglish  Kannada written in Roman script (mixed with English)
    kn        Kannada in Kannada script

The style is locked from the caller's own messages, so a Roman-script caller never receives
Devanagari or Kannada script back. Romanized Hindi/Kannada never gets a native-script reply.
"""

from __future__ import annotations

import re
from typing import Any, Dict, Optional

STYLES = ("en", "hinglish", "hi", "kanglish", "kn")

_DEVANAGARI_RE = re.compile(r"[ऀ-ॿ]")
_KANNADA_RE = re.compile(r"[ಀ-೿]")
_TOKEN_RE = re.compile(r"[a-zA-Z']+")

# Words that signal a Roman-script register. Kept deliberately to words that are not common English.
_HINGLISH_MARKERS = frozenset({
    "mere", "mera", "meri", "mujhe", "mujhko", "ghar", "hai", "hain", "hoon", "hun", "kya",
    "nahi", "nahin", "haan", "han", "theek", "thik", "sahi", "kripya", "bahar", "koi", "madad",
    "darr", "dar", "aayegi", "aayega", "aaya", "bachao", "kaise", "kab", "kitna", "kitne", "abhi",
    "chahiye", "zarurat", "bhai", "shukriya", "dhanyavad", "karo", "karein", "karun", "batao",
    "bata", "sakta", "sakti", "kuch", "bahut", "bhut", "wala", "wali",
    "mein", "se", "ko", "ka", "ki", "ke", "aap", "aapka", "apna", "apni", "tum", "hum", "mai",
})
_KANGLISH_MARKERS = frozenset({
    "naanu", "nanu", "nanna", "nimma", "nimage", "manege", "mane", "illi", "illiye", "yaaru", "yaaraadru",
    "bandiddare", "bhaya", "beku", "beda", "houdu", "hauda", "illa", "idde", "iddene", "iddini", "ide",
    "maadi", "maadu", "barali", "bartha", "ayyo", "aagide", "aagtide", "tilisi", "otti", "bareyiri",
    "sthala", "sahaya", "vinantige", "hege", "yavaga", "yaake", "yenu", "enu", "illa", "ondu",
    "gottu", "gottilla",
})

_STYLE_TO_LANG = {"en": "en", "hinglish": "hi", "hi": "hi", "kanglish": "kn", "kn": "kn"}


def detect_style(text: str, session_lang: str = "en", previous: Optional[str] = None) -> str:
    """Return the reply style for this caller message.

    Native script always wins. Romanized text is classified by marker words; a message with no
    register evidence (e.g. "yes", "ok") keeps the previous style so the register does not flip.
    """
    raw = text or ""
    if _DEVANAGARI_RE.search(raw):
        return "hi"
    if _KANNADA_RE.search(raw):
        return "kn"
    tokens = [t.lower() for t in _TOKEN_RE.findall(raw)]
    hin = sum(1 for t in tokens if t in _HINGLISH_MARKERS)
    kan = sum(1 for t in tokens if t in _KANGLISH_MARKERS)
    if kan > hin and kan >= 1:
        return "kanglish"
    if hin > kan and hin >= 1:
        return "hinglish"
    if previous in STYLES:
        return previous
    if session_lang == "hi":
        return "hinglish"
    if session_lang == "kn":
        return "kanglish"
    return "en"


def has_native_script(text: str) -> bool:
    return bool(_DEVANAGARI_RE.search(text or "") or _KANNADA_RE.search(text or ""))


# ---------------------------------------------------------------------------
# Reply bank. Each key maps style -> template. Templates use str.format placeholders.
# ---------------------------------------------------------------------------
BANK: Dict[str, Dict[str, str]] = {
    "location_prompt": {
        "en": "Your location appears to be {loc}. Is this correct?",
        "hinglish": "Aapki location {loc} lag rahi hai. Kya yeh sahi hai?",
        "hi": "आपकी लोकेशन {loc} प्रतीत होती है। क्या यह सही है?",
        "kanglish": "Nimma sthala {loc} endu thorutide. Idu sariyagide?",
        "kn": "ನಿಮ್ಮ ಸ್ಥಳವು {loc} ಎಂದು ತೋರುತ್ತಿದೆ. ಇದು ಸರಿಯಾಗಿದೆಯೇ?",
    },
    "location_confirm_reask": {
        "en": "Please reply Yes if {loc} is correct, or No and tell me your street or landmark.",
        "hinglish": "Agar {loc} sahi hai to haan kahein, nahi to apni sadak ya landmark batayein.",
        "hi": "यदि {loc} सही है तो हाँ कहें, नहीं तो अपनी सड़क या लैंडमार्क बताएं।",
        "kanglish": "{loc} sari iddare houdu endu heli, illadiddare nimma beedi athava landmark heli.",
        "kn": "{loc} ಸರಿಯಾಗಿದ್ದರೆ ಹೌದು ಎನ್ನಿ, ಇಲ್ಲದಿದ್ದರೆ ನಿಮ್ಮ ರಸ್ತೆ ಅಥವಾ ಹೆಗ್ಗುರುತನ್ನು ತಿಳಿಸಿ.",
    },
    "location_manual_prompt": {
        "en": "Understood, that location is not right. Please tell me your street name, area, or a nearby landmark.",
        "hinglish": "Samajh gaya, woh location sahi nahi hai. Kripya apni sadak ka naam, area ya paas ka landmark batayein.",
        "hi": "समझ गया, वह लोकेशन सही नहीं है। कृपया अपनी सड़क का नाम, क्षेत्र या पास का कोई लैंडमार्क बताएं।",
        "kanglish": "Arthavaayitu, aa sthala sariyagilla. Dayavittu nimma beedi hesaru, pradesha athava hattira hegguruthanna heli.",
        "kn": "ಅರ್ಥವಾಯಿತು, ಆ ಸ್ಥಳ ಸರಿಯಾಗಿಲ್ಲ. ದಯವಿಟ್ಟು ನಿಮ್ಮ ರಸ್ತೆಯ ಹೆಸರು, ಪ್ರದೇಶ ಅಥವಾ ಹತ್ತಿರದ ಹೆಗ್ಗುರುತನ್ನು ತಿಳಿಸಿ.",
    },
    "location_confirmed": {
        "en": "Thank you, I have confirmed your location ({loc}).",
        "hinglish": "Dhanyavaad, aapki location ({loc}) confirm ho gayi hai.",
        "hi": "धन्यवाद, आपकी लोकेशन ({loc}) की पुष्टि हो गई है।",
        "kanglish": "Dhanyavada, nimma sthala ({loc}) drudhikarisalagide.",
        "kn": "ಧನ್ಯವಾದಗಳು, ನಿಮ್ಮ ಸ್ಥಳ ({loc}) ದೃಢೀಕರಿಸಲಾಗಿದೆ.",
    },
    "ask_what_happening": {
        "en": "Tell me what is happening right now.",
        "hinglish": "Abhi kya ho raha hai, mujhe batayein.",
        "hi": "अभी क्या हो रहा है, कृपया बताएं।",
        "kanglish": "Eega enu aagthide, heli.",
        "kn": "ಈಗ ಏನು ಆಗುತ್ತಿದೆ ಎಂದು ತಿಳಿಸಿ.",
    },
    "ask_location": {
        "en": "Where are you right now? Share a landmark or street, or tap ALLOW LOCATION.",
        "hinglish": "Aap abhi kahan hain? Koi landmark ya sadak batayein, ya ALLOW LOCATION dabayein.",
        "hi": "आप अभी कहाँ हैं? कोई लैंडमार्क या सड़क बताएं, या ALLOW LOCATION दबाएं।",
        "kanglish": "Nivu eega elli iddiri? Hegguruthu athava beedi heli, athava ALLOW LOCATION otti.",
        "kn": "ನೀವು ಈಗ ಎಲ್ಲಿದ್ದೀರಿ? ಹೆಗ್ಗುರುತು ಅಥವಾ ರಸ್ತೆಯನ್ನು ತಿಳಿಸಿ, ಅಥವಾ ALLOW LOCATION ಒತ್ತಿ.",
    },
    "ask_service_confirm": {
        "en": "Do you want me to request {service} assistance? Reply Yes or No.",
        "hinglish": "Kya main {service} sahayata ka anurodh karun? Haan ya nahi bataiye.",
        "hi": "क्या मैं {service} सहायता का अनुरोध करूँ? हाँ या नहीं कहें।",
        "kanglish": "Nanu {service} sahaya vinantisali? Houdu athava illa heli.",
        "kn": "ನಾನು {service} ಸಹಾಯಕ್ಕಾಗಿ ವಿನಂತಿಸಲೇ? ಹೌದು ಅಥವಾ ಇಲ್ಲ ಎನ್ನಿ.",
    },
    "ask_medical_detail": {
        "en": "Is there heavy bleeding, trouble breathing, or severe pain right now?",
        "hinglish": "Abhi zyada khoon beh raha hai, saans lene mein dikkat hai, ya tez dard hai?",
        "hi": "क्या अभी ज़्यादा खून बह रहा है, साँस लेने में दिक्कत है, या तेज़ दर्द है?",
        "kanglish": "Eega jaasti raktha haririthide, usiru thogalaagalu tondare ide, athava tiivra novu ide?",
        "kn": "ಈಗ ಹೆಚ್ಚು ರಕ್ತ ಸೋರುತ್ತಿದೆಯೇ, ಉಸಿರಾಟದಲ್ಲಿ ತೊಂದರೆ ಇದೆಯೇ, ಅಥವಾ ತೀವ್ರ ನೋವಿದೆಯೇ?",
    },
    "scene_safe_ack": {
        "en": "Thank you. Please stay where you are and try not to move the injured part.",
        "hinglish": "Shukriya. Kripya wahin rahein aur chot wale haath ko zyada na hilayein.",
        "hi": "धन्यवाद। कृपया वहीं रहें और चोट वाले हाथ को ज़्यादा न हिलाएं।",
        "kanglish": "Dhanyavada. Dayavittu illiye iri mattu gaayada kaigella jaasti alugisabeda.",
        "kn": "ಧನ್ಯವಾದ. ದಯವಿಟ್ಟು ಇದ್ದಲ್ಲೇ ಇರಿ ಮತ್ತು ಗಾಯಗೊಂಡ ಕೈಯನ್ನು ಹೆಚ್ಚು ಚಲಿಸಬೇಡಿ.",
    },
    "scene_unsafe_ack": {
        "en": "Please move to a safer spot away from traffic, but only if you can do so safely.",
        "hinglish": "Agar surakshit ho to traffic se door kisi safe jagah par jaayein.",
        "hi": "यदि सुरक्षित हो तो ट्रैफ़िक से दूर किसी सुरक्षित जगह पर जाएं।",
        "kanglish": "Surakshitavagiddare traffic inda doora suraksita sthalakke hogi.",
        "kn": "ಸುರಕ್ಷಿತವಾಗಿದ್ದರೆ ಟ್ರಾಫಿಕ್‌ನಿಂದ ದೂರದ ಸುರಕ್ಷಿತ ಸ್ಥಳಕ್ಕೆ ಹೋಗಿ.",
    },
    "service_recorded_ack": {
        "en": "Your {service} request is recorded in Raksha.",
        "hinglish": "Aapki {service} request Raksha mein record ho gayi hai.",
        "hi": "आपका {service} अनुरोध Raksha में दर्ज है।",
        "kanglish": "Nimma {service} vinanti Raksha dalli daakhalagide.",
        "kn": "ನಿಮ್ಮ {service} ವಿನಂತಿ Raksha ನಲ್ಲಿ ದಾಖಲಾಗಿದೆ.",
    },
    "ask_location_consent": {
        "en": "May Raksha access your current location to include it with your assistance request?",
        "hinglish": "Kya Raksha aapki sahayata ke liye aapki current location le sakta hai?",
        "hi": "क्या Raksha आपकी सहायता के लिए आपका वर्तमान स्थान प्राप्त कर सकता है?",
        "kanglish": "Nimma sahayakkaagi Raksha nimma prastuta sthalavannu padeyabahude?",
        "kn": "ನಿಮ್ಮ ಸಹಾಯ ವಿನಂತಿಗಾಗಿ ರಕ್ಷಾ ನಿಮ್ಮ ಪ್ರಸ್ತುತ ಸ್ಥಳವನ್ನು ಪಡೆಯಬಹುದೇ?",
    },
    "tap_allow_location": {
        "en": "Please tap ALLOW LOCATION on the screen, or type your address or a landmark.",
        "hinglish": "Kripya screen par ALLOW LOCATION dabayein, ya apna address ya landmark likhein.",
        "hi": "कृपया स्क्रीन पर ALLOW LOCATION दबाएँ, या अपना पता या लैंडमार्क लिखें।",
        "kanglish": "Dayavittu screen mele ALLOW LOCATION otti, athava nimma address/landmark bareyiri.",
        "kn": "ದಯವಿಟ್ಟು ಪರದೆಯ ಮೇಲೆ ALLOW LOCATION ಒತ್ತಿ, ಅಥವಾ ನಿಮ್ಮ ವಿಳಾಸ/ಹೆಗ್ಗುರುತನ್ನು ಬರೆಯಿರಿ.",
    },
    "service_declined_ack": {
        "en": "Okay, I will not request {service}. If your condition gets worse, tell me right away.",
        "hinglish": "Theek hai, main {service} ka anurodh nahi karunga. Haalat bigde to turant batayein.",
        "hi": "ठीक है, मैं {service} का अनुरोध नहीं करूँगा। हालत बिगड़े तो तुरंत बताएं।",
        "kanglish": "Sari, nanu {service} vinanti maadalla. Sthiti kettare takshana heli.",
        "kn": "ಸರಿ, ನಾನು {service} ವಿನಂತಿಸುವುದಿಲ್ಲ. ಸ್ಥಿತಿ ಹದಗೆಟ್ಟರೆ ತಕ್ಷಣ ತಿಳಿಸಿ.",
    },
    "location_recorded_ack": {
        "en": "Thank you, I have recorded your location as {loc}.",
        "hinglish": "Dhanyavaad, aapki location {loc} record kar li gayi hai.",
        "hi": "धन्यवाद, आपका स्थान {loc} दर्ज कर लिया गया है।",
        "kanglish": "Dhanyavada, nimma sthala {loc} endu daakhalisalagide.",
        "kn": "ಧನ್ಯವಾದ, ನಿಮ್ಮ ಸ್ಥಳ {loc} ಎಂದು ದಾಖಲಿಸಲಾಗಿದೆ.",
    },
    "closing_stay_safe": {
        "en": "Thank you. Stay safe, and tell me if anything changes.",
        "hinglish": "Shukriya. Surakshit rahein, aur kuch badle to batayein.",
        "hi": "धन्यवाद। सुरक्षित रहें, और कुछ बदले तो बताएं।",
        "kanglish": "Dhanyavada. Surakshitavagiri, mattu yaavudaadru badalaaguttare heli.",
        "kn": "ಧನ್ಯವಾದ. ಸುರಕ್ಷಿತವಾಗಿರಿ, ಏನಾದರೂ ಬದಲಾದರೆ ತಿಳಿಸಿ.",
    },
    "ask_service_choice": {
        "en": "Which service do you need: police, ambulance, or fire? You can also reply 1, 2 or 3.",
        "hinglish": "Aapko kaunsi sahayata chahiye: police, ambulance ya fire? 1, 2 ya 3 bhi likh sakte hain.",
        "hi": "आपको कौन-सी सहायता चाहिए: पुलिस, एम्बुलेंस या फायर? आप 1, 2 या 3 भी लिख सकते हैं।",
        "kanglish": "Yava sahaya beku: police, ambulance athava fire? 1, 2 athava 3 bareyabahudu.",
        "kn": "ನಿಮಗೆ ಯಾವ ಸಹಾಯ ಬೇಕು: ಪೊಲೀಸ್, ಆಂಬುಲೆನ್ಸ್ ಅಥವಾ ಅಗ್ನಿಶಾಮಕ? 1, 2 ಅಥವಾ 3 ಎಂದೂ ಬರೆಯಬಹುದು.",
    },
    "eta_unknown": {
        "en": "I cannot give an arrival time. Raksha has not contacted any emergency service. For real help, follow the emergency notice on your screen.",
        "hinglish": "Main arrival time nahi bata sakta. Raksha ne kisi emergency service se sampark nahi kiya hai. Asli madad ke liye screen par diya emergency notice follow karein.",
        "hi": "मैं पहुँचने का समय नहीं बता सकता। Raksha ने किसी आपातकालीन सेवा से संपर्क नहीं किया है। असली मदद के लिए स्क्रीन पर दिए गए आपातकालीन नोटिस का पालन करें।",
        "kanglish": "Nanu arrival time helalu aaguvudilla. Raksha yavude emergency service annu samparkisilla. Nija sahayakkaagi screen mele iruva emergency notice anusarisi.",
        "kn": "ನಾನು ಆಗಮನ ಸಮಯವನ್ನು ಹೇಳಲಾರೆ. Raksha ಯಾವುದೇ ತುರ್ತು ಸೇವೆಯನ್ನು ಸಂಪರ್ಕಿಸಿಲ್ಲ. ನಿಜವಾದ ಸಹಾಯಕ್ಕಾಗಿ ಪರದೆಯ ಮೇಲಿನ ತುರ್ತು ಸೂಚನೆಯನ್ನು ಅನುಸರಿಸಿ.",
    },
    "status_not_requested": {
        "en": "{service_cap} has not been requested yet. Reply Yes if you want me to request {service} assistance, or No.",
        "hinglish": "{service_cap} ki madad abhi request nahi hui hai. Haan bolein to main {service} sahayata ka anurodh karunga, nahi to nahi.",
        "hi": "{service_cap} की सहायता का अनुरोध अभी नहीं किया गया है। हाँ कहें तो मैं {service} सहायता का अनुरोध करूँगा, नहीं तो नहीं।",
        "kanglish": "{service_cap} sahaya inthu vinantisilla. Houdu endare {service} sahaya vinantisuttene, illadiddare illa.",
        "kn": "{service_cap} ಸಹಾಯವನ್ನು ಇನ್ನೂ ವಿನಂತಿಸಲಾಗಿಲ್ಲ. ಹೌದು ಎಂದರೆ {service} ಸಹಾಯವನ್ನು ವಿನಂತಿಸುತ್ತೇನೆ, ಇಲ್ಲದಿದ್ದರೆ ಇಲ್ಲ.",
    },
    "ack_brief": {
        "en": "Thank you.",
        "hinglish": "Shukriya.",
        "hi": "धन्यवाद।",
        "kanglish": "Dhanyavada.",
        "kn": "ಧನ್ಯವಾದ.",
    },
    "ack_wait": {
        "en": "Whenever you are ready, please answer the question above.",
        "hinglish": "Jab aap taiyar hon, upar wale sawal ka jawab dein.",
        "hi": "जब आप तैयार हों, ऊपर के प्रश्न का उत्तर दें।",
        "kanglish": "Nivu siddharaadaga, mele kelida prashnege uttara kodi.",
        "kn": "ನೀವು ಸಿದ್ಧರಾದಾಗ, ಮೇಲಿನ ಪ್ರಶ್ನೆಗೆ ಉತ್ತರಿಸಿ.",
    },
    "gibberish_reask": {
        "en": "Sorry, I did not understand that. Tell me in a few words what is happening.",
        "hinglish": "Maaf kijiye, samajh nahi aaya. Ek-do shabd mein batayein kya ho raha hai.",
        "hi": "माफ़ कीजिए, मैं समझ नहीं पाया। कुछ शब्दों में बताएं क्या हो रहा है।",
        "kanglish": "Kshamisi, arthavaagalilla. Ondu-eradu padagalalli heli enu aagthide.",
        "kn": "ಕ್ಷಮಿಸಿ, ಅರ್ಥವಾಗಲಿಲ್ಲ. ಎರಡು ಮಾತುಗಳಲ್ಲಿ ಏನಾಗುತ್ತಿದೆ ಎಂದು ತಿಳಿಸಿ.",
    },
    "handoff_with_loc": {
        "en": "Your {service} request has been recorded with the location you provided. Is there anything else you need right now?",
        "hinglish": "Aapki {service} request aapki di hui location ke saath record ho gayi hai. Kya aapko abhi aur kuch chahiye?",
        "hi": "आपका {service} अनुरोध आपके दिए गए स्थान के साथ दर्ज हो गया है। क्या आपको अभी और कुछ चाहिए?",
        "kanglish": "Nimma {service} vinanti nimma kottaa sthalada jote daakhalagide. Eega bere yavudaadru beku?",
        "kn": "ನಿಮ್ಮ {service} ವಿನಂತಿ ನೀವು ನೀಡಿದ ಸ್ಥಳದೊಂದಿಗೆ ದಾಖಲಾಗಿದೆ. ಈಗ ಬೇರೆ ಏನಾದರೂ ಬೇಕೇ?",
    },
    "handoff_no_loc": {
        "en": "Your {service} request has been recorded without a precise location. Is there anything else you need right now?",
        "hinglish": "Aapki {service} request bina sateek location ke record ho gayi hai. Kya aapko abhi aur kuch chahiye?",
        "hi": "आपका {service} अनुरोध बिना सटीक स्थान के दर्ज हो गया है। क्या आपको अभी और कुछ चाहिए?",
        "kanglish": "Nimma {service} vinanti sariyaada sthalavillade daakhalagide. Eega bere yavudaadru beku?",
        "kn": "ನಿಮ್ಮ {service} ವಿನಂತಿ ನಿಖರ ಸ್ಥಳವಿಲ್ಲದೆ ದಾಖಲಾಗಿದೆ. ಈಗ ಬೇರೆ ಏನಾದರೂ ಬೇಕೇ?",
    },
    "scene_question": {
        "en": "I'm sorry to hear that. Is the scene safe from traffic or other hazards?",
        "hinglish": "Afsos hai. Kya jagah traffic ya kisi aur khatre se surakshit hai?",
        "hi": "यह सुनकर दुख हुआ। क्या जगह ट्रैफ़िक या किसी और खतरे से सुरक्षित है?",
        "kanglish": "Kshamisi. Sthala traffic athava bere apaayadinda surakshitavaagide enu?",
        "kn": "ಕ್ಷಮಿಸಿ. ಸ್ಥಳ ಟ್ರಾಫಿಕ್ ಅಥವಾ ಬೇರೆ ಅಪಾಯದಿಂದ ಸುರಕ್ಷಿತವಾಗಿದೆಯೇ?",
    },
    "handoff_booked": {
        "en": "Your {service} request for {loc} is recorded in Raksha. For real help, follow the emergency notice on your screen. I will stay with you.",
        "hinglish": "Aapki {service} request {loc} ke liye Raksha mein record ho gayi hai. Asli madad ke liye screen par diya emergency notice follow karein. Main aapke saath hoon.",
        "hi": "{loc} के लिए आपका {service} अनुरोध Raksha में दर्ज है। असली मदद के लिए स्क्रीन पर दिए गए आपातकालीन नोटिस का पालन करें। मैं आपके साथ हूँ।",
        "kanglish": "Nimma {service} vinanti {loc} ge Raksha dalli daakhalagide. Nija sahayakkaagi screen mele iruva emergency notice anusarisi. Naanu nimma jote iddene.",
        "kn": "ನಿಮ್ಮ {service} ವಿನಂತಿ {loc} ಗಾಗಿ Raksha ನಲ್ಲಿ ದಾಖಲಾಗಿದೆ. ನಿಜವಾದ ಸಹಾಯಕ್ಕಾಗಿ ಪರದೆಯ ಮೇಲಿನ ತುರ್ತು ಸೂಚನೆಯನ್ನು ಅನುಸರಿಸಿ. ನಾನು ನಿಮ್ಮೊಂದಿಗೆ ಇದ್ದೇನೆ.",
    },
    "closing_thanks": {
        "en": "Thank you. Stay where you are and keep safe. Your {service} request is recorded in Raksha. Goodbye.",
        "hinglish": "Shukriya. Jahan hain wahin rahiye aur surakshit rahiye. Aapki {service} request Raksha mein record hai. Alvida.",
        "hi": "धन्यवाद। जहाँ हैं वहीं रहें और सुरक्षित रहें। आपका {service} अनुरोध Raksha में दर्ज है। अलविदा।",
        "kanglish": "Dhanyavada. Illiye iri mattu surakshitavagiri. Nimma {service} vinanti Raksha dalli daakhalagide. Vidaya.",
        "kn": "ಧನ್ಯವಾದ. ಇದ್ದಲ್ಲೇ ಇರಿ ಮತ್ತು ಸುರಕ್ಷಿತವಾಗಿರಿ. ನಿಮ್ಮ {service} ವಿನಂತಿ Raksha ನಲ್ಲಿ ದಾಖಲಾಗಿದೆ. ವಿದಾಯ.",
    },
    "getting_location": {
        "en": "Okay, I am getting your location now.",
        "hinglish": "Theek hai, main aapki location le raha hoon.",
        "hi": "ठीक है, मैं आपकी लोकेशन ले रहा हूँ।",
        "kanglish": "Sari, nimma sthala tegeyuttiddene.",
        "kn": "ಸರಿ, ನಿಮ್ಮ ಸ್ಥಳವನ್ನು ಪಡೆಯುತ್ತಿದ್ದೇನೆ.",
    },
    "anything_else": {
        "en": "Is there anything else you need right now?",
        "hinglish": "Kya aapko abhi aur kisi cheez ki zarurat hai?",
        "hi": "क्या आपको अभी और किसी चीज़ की ज़रूरत है?",
        "kanglish": "Nimage eega bere yava sahaya beku?",
        "kn": "ನಿಮಗೆ ಈಗ ಬೇರೆ ಯಾವುದಾದರೂ ಸಹಾಯ ಬೇಕೇ?",
    },
    "stay_safe_recorded": {
        "en": "Your {service} request has been recorded. Please stay where you are, stay safe and be patient.",
        "hinglish": "Aapki {service} request record ho gayi hai. Kripya jahan hain wahin rahein, surakshit rahein aur dhairya rakhein.",
        "hi": "आपका {service} अनुरोध दर्ज हो गया है। कृपया जहाँ हैं वहीं रहें, सुरक्षित रहें और धैर्य रखें।",
        "kanglish": "Nimma {service} vinanti daakhalagide. Dayavittu illiye iri, surakshitavagiri mattu samayama iri.",
        "kn": "ನಿಮ್ಮ {service} ವಿನಂತಿ ದಾಖಲಾಗಿದೆ. ದಯವಿಟ್ಟು ಇದ್ದಲ್ಲೇ ಇರಿ, ಸುರಕ್ಷಿತವಾಗಿರಿ ಮತ್ತು ತಾಳ್ಮೆಯಿಂದಿರಿ.",
    },
    "acknowledged_closing": {
        "en": "Your {service} request has been acknowledged on the responder dashboard. For real help, follow the emergency notice on your screen.",
        "hinglish": "Aapki {service} request responder dashboard par acknowledge ho chuki hai. Asli madad ke liye screen par diya emergency notice follow karein.",
        "hi": "आपका {service} अनुरोध रिस्पॉन्डर डैशबोर्ड पर स्वीकार कर लिया गया है। असली मदद के लिए स्क्रीन पर दिए गए आपातकालीन नोटिस का पालन करें।",
        "kanglish": "Nimma {service} vinanti responder dashboard nalli acknowledge aagide. Nija sahayakkaagi screen mele iruva emergency notice anusarisi.",
        "kn": "ನಿಮ್ಮ {service} ವಿನಂತಿಯನ್ನು ರೆಸ್ಪಾಂಡರ್ ಡ್ಯಾಶ್‌ಬೋರ್ಡ್‌ನಲ್ಲಿ ಸ್ವೀಕರಿಸಲಾಗಿದೆ. ನಿಜವಾದ ಸಹಾಯಕ್ಕಾಗಿ ಪರದೆಯ ಮೇಲಿನ ತುರ್ತು ಸೂಚನೆಯನ್ನು ಅನುಸರಿಸಿ.",
    },
    "closed": {
        "en": "Understood. This incident is now closed. Stay safe.",
        "hinglish": "Samajh gaya. Yeh incident band kar diya gaya hai. Surakshit rahein.",
        "hi": "समझ गया। यह घटना अब बंद कर दी गई है। सुरक्षित रहें।",
        "kanglish": "Arthavaayitu. Ee incident mukthaayisalaagide. Surakshitavagiri.",
        "kn": "ಅರ್ಥವಾಯಿತು. ಈ ಘಟನೆಯನ್ನು ಈಗ ಮುಚ್ಚಲಾಗಿದೆ. ಸುರಕ್ಷಿತವಾಗಿರಿ.",
    },
    "status_recorded": {
        "en": "Your {service} request for {loc} is recorded in Raksha.",
        "hinglish": "Aapki {service} request {loc} ke liye Raksha mein record hai.",
        "hi": "{loc} के लिए आपका {service} अनुरोध Raksha में दर्ज है।",
        "kanglish": "Nimma {service} vinanti {loc} ge Raksha dalli daakhalagide.",
        "kn": "ನಿಮ್ಮ {service} ವಿನಂತಿ {loc} ಗಾಗಿ Raksha ನಲ್ಲಿ ದಾಖಲಾಗಿದೆ.",
    },
    "status_acknowledged": {
        "en": "A responder has acknowledged your {service} request for {loc}. For immediate real-world help, follow the emergency notice on your screen.",
        "hinglish": "Ek responder ne {loc} ke liye aapki {service} request acknowledge ki hai. Turant asli madad ke liye screen par diya emergency notice follow karein.",
        "hi": "एक responder ने {loc} के लिए आपके {service} अनुरोध को स्वीकार किया है। तत्काल वास्तविक सहायता के लिए स्क्रीन पर दिए गए आपातकालीन नोटिस का पालन करें।",
        "kanglish": "Ondu responder {loc} ge nimma {service} vinantiyannu onggisiddaare. Takshana nija sahayakkaagi screen mele kottiruva emergency notice anusarisi.",
        "kn": "ಒಬ್ಬ responder {loc} ಗಾಗಿ ನಿಮ್ಮ {service} ವಿನಂತಿಯನ್ನು ಸ್ವೀಕರಿಸಿದ್ದಾರೆ. ತಕ್ಷಣದ ನಿಜವಾದ ಸಹಾಯಕ್ಕಾಗಿ ಪರದೆಯ ಮೇಲೆ ನೀಡಿರುವ ತುರ್ತು ಸೂಚನೆಯನ್ನು ಅನುಸರಿಸಿ.",
    },
    "gate_thanks_safe": {
        "en": "I'm glad you are safe. Is there anything else you need right now?",
        "hinglish": "Achha hai ki aap surakshit hain. Kya aapko abhi aur kuch chahiye?",
        "hi": "अच्छा है कि आप सुरक्षित हैं। क्या आपको अभी और कुछ चाहिए?",
        "kanglish": "Olleyadu nivu surakshitavagiddiri. Eega bere yavudaadru beku?",
        "kn": "ನೀವು ಸುರಕ್ಷಿತವಾಗಿರುವುದು ಸಂತೋಷ. ಈಗ ಬೇರೆ ಏನಾದರೂ ಬೇಕೇ?",
    },
    "support_reask": {
        "en": "Please tell me what you need: first aid steps, ambulance or police status, or your location.",
        "hinglish": "Kripya batayein aapko kya chahiye: first aid, ambulance ya police ki status, ya aapki location.",
        "hi": "कृपया बताएं आपको क्या चाहिए: प्राथमिक उपचार, एम्बुलेंस या पुलिस की स्थिति, या आपकी लोकेशन।",
        "kanglish": "Dayavittu nimage yenu beku heli: first aid, ambulance athava police status, athava nimma sthala.",
        "kn": "ದಯವಿಟ್ಟು ನಿಮಗೆ ಏನು ಬೇಕು ಎಂದು ತಿಳಿಸಿ: ಪ್ರಥಮ ಚಿಕಿತ್ಸೆ, ಆಂಬುಲೆನ್ಸ್ ಅಥವಾ ಪೊಲೀಸ್ ಸ್ಥಿತಿ, ಅಥವಾ ನಿಮ್ಮ ಸ್ಥಳ.",
    },
}


def t(key: str, style: str = "en", **fmt: Any) -> str:
    """Return the template for `key` in `style`, formatted. Falls back to English for that key only."""
    table = BANK[key]
    template = table.get(style) or table["en"]
    return template.format(**fmt) if fmt else template


def style_lang(style: str) -> str:
    """Map a reply style to the language code used by legacy helpers (en/hi/kn)."""
    return _STYLE_TO_LANG.get(style, "en")
