"""Support guidance after a request is booked: knowledge-base grounded, language-locked, varied.

Used when a service is recorded and the caller keeps talking (pain, bleeding, threat, fire, fever).
Guidance comes from sections of the official knowledge base (Raksha_Emergency_Call_Handling_and_First_Aid_Knowledge):
    B3  severe bleeding         B11 fractures / severe pain       C1-C3 violence, intrusion, stalking
    D1  fire or smoke

Replies are chosen from the caller's words and the persisted state, never from a generic filler line.
Only Roman-script registers (English, Hinglish, Kanglish) are covered in this module; native-script
callers get the English guidance (see the note in the reply bank).
"""

from __future__ import annotations

import re
from typing import Dict, List, Optional, Tuple

from conversation.replies import t as reply_t

_NEGATED = re.compile(r"\b(?:not|nahi|nahin|illa|isn'?t|aren'?t|doesn'?t|don'?t|still)\b[^.?!]{0,20}\b(?:stop\w*|better|ruk\w*|band|thik|theek|fine|ok\w*)\b", re.I)
_RESOLVED = re.compile(
    r"\b(?:has stopped|have stopped|stopped|ruk gaya|ruk gayi|band ho gaya|band ho gayi|"
    r"feeling (?:much |a lot |so much )?better|feel (?:much )?better|much better|i'?m better|i am better|"
    r"i'?m fine|i am fine|i'?m okay|i am okay|i'?m ok|i am ok|safe now|theek ho|thik ho|bahut behtar|behtar|"
    r"chennagide|chennagi|olleyadu|swalpa chennagi|sari hogide|sari aagide)\b",
    re.I,
)
_RESOLVED_LINES = {
    "en": [
        "I'm glad the bleeding has stopped. Keep the cloth in place, keep still, and tell me at once if it starts again or the pain or breathing gets worse.",
        "Good that you are feeling better. Stay still and keep the dressing on.",
    ],
    "hinglish": [
        "Achha hai ki khoon ruk gaya hai. Kapda wahi rehne dein, sthir rahein, aur agar phir se bahe ya dard ya saans mein dikkat badhe to turant batayein.",
        "Achha hai ki aap behtar mehsoos kar rahe hain. Sthir rahein aur patti wahin rakhein.",
    ],
    "kanglish": [
        "Olleyadu, nimage swalpa chennagide endu kelidde. Sthiravaagiri mattu aaraamagi iri. Mattomme hecchaagi athava novu, usiru tondare baruvudaadare takshana heli.",
        "Nimage swalpa chennagide endu kelidde olleyadu. Sthiravaagiri mattu battey alliye iri. Thalegere athava raktha mattomme baruvudaadare takshana heli.",
    ],
}

# (topic, regex over the caller's words, lines per style). Lines are short, one action each.
_TOPICS: List[Tuple[str, re.Pattern, Dict[str, List[str]]]] = [
    (
        "bleeding",
        re.compile(r"bleed|blood|khoon|raktha|rakta|not stopping|won'?t stop|nahi ruk|ruk nahi|ruka\s*illa", re.I),
        {
            "en": [
                "Press firmly and continuously on the wound with a clean cloth. If blood soaks through, add another cloth on top and keep pressing. Do not keep lifting it to look.",
                "Keep the pressure on the wound. Do not use ice or pressure points to stop the bleeding. Stay as warm and comfortable as you can while help is arranged.",
            ],
            "hinglish": [
                "Saaf kapde se zakhm par zor se aur lagatar dabav dein. Kapda bhige to uske upar ek aur kapda rakhkar dabav jaari rakhein. Baar baar dekhne ke liye hataayein nahi.",
                "Zakhm par dabav banaye rakhein. Khoon rokne ke liye barf ya dabav wale bindu ka upyog na karein. Madad aane tak jitna ho sake garam aur aaram se rahein.",
            ],
            "kanglish": [
                "Swacchavaada batteyinda gaayada mele gatti dabaanavannu iri. Battey tovidare innondu battey melidi dabaanavannu muduvarisi. Matte matte nodabeda.",
                "Gaayada mele dabaanavannu ili. Raktha nillisalu manjinda athava dabaana bindugalannu balasabeda. Sahaya baruvavaregu aaraamagi, bechchaginda iri.",
            ],
        },
    ),
    (
        "pain_fracture",
        re.compile(r"\bpain|hurts?|dard|novu|tond?ar?e|can'?t handle|cannot handle|handle the pain|broke|fractur|bone|tudi|mureda|ಮುರಿ", re.I),
        {
            "en": [
                "Keep the injured part still and in a comfortable position. Do not straighten the limb or try to put a bone back.",
                "Do not move the injured part, and keep yourself as still and comfortable as you can. Stay on the line and keep the help request in mind.",
            ],
            "hinglish": [
                "Chot wale hisse ko sthir aur aaraam wali position mein rakhein. Haath ya pair seedha karne ki koshish na karein aur haddi ko andar na bithaayein.",
                "Chot wale hisse ko na hilayein. Aap bhi jitna ho sake sthir aur aaram se rahein. Madad ka anurodh yaad rakhein.",
            ],
            "kanglish": [
                "Gaayada bhaaga stiravaagi aaraamada sthitiyalli idi. Kaiyannu athava kaalannu sarisabeda, mooneyannu otthabeda.",
                "Gaayada bhaagavannu chalisabeda. Nivu kooda sthiravaagi aaraamagi iri. Sahaya vinantiyannu nenapinalli idi.",
            ],
        },
    ),
    (
        "weapon",
        re.compile(r"weapon|hathiyar|chaku|knife|gun|pistol|bandook|tamancha|ಆಯುಧ|ಚಾಕು|ಬಂದೂಕು", re.I),
        {
            "en": [
                "Do not confront them, and do not look for anything to use as a weapon. Keep away from them and move toward people or a lit, staffed place if it is safe.",
                "Stay away from the person and from any room with dangerous objects. Keep your phone ready and do not approach or challenge them.",
            ],
            "hinglish": [
                "Unse saamna na karein aur hathiyar ke roop mein koi cheez dhoondhne ki koshish na karein. Unse door rahein aur agar safe ho to logon ya roshni wali jagah ki taraf jaayein.",
                "Us vyakti se door rahein aur khatarnak cheezon wale kamre se bachein. Phone tayyar rakhein, aur unke paas ya unhe chunauti dene na jaayein.",
            ],
            "kanglish": [
                "Avarannu edurisabeda, aayudhakkagi yaavudaadru vastuvannu hudukabeda. Avara inda doora iri, safe iddare janaru athava belakina sthalakke hogi.",
                "Aa vyaktiyinda doora iri mattu apaayakaari vastugalulla koneyinda dooravirali. Phone sidhdhavagiri, avarige sawaal hakabeda athava hattirake hogabeda.",
            ],
        },
    ),
    (
        "more_people",
        re.compile(r"more people|many people|other people|group|gang|more (?:men|persons)|log hain|logon|kai log|bahut log|log aur|aur log|ond gumpu|jana", re.I),
        {
            "en": [
                "Do not stay where that group can reach you. Move toward a populated, well-lit, staffed place if you can do it safely, without approaching them.",
                "Keep your distance from the group. Head for people, lights and a staffed place, and do not go to an isolated spot or home if that would reveal where you live.",
            ],
            "hinglish": [
                "Us group ki pahunch se door rahein. Agar safe ho to logon, roshni wali aur staff wali jagah ki taraf jaayein, unki taraf bina gaye.",
                "Group se doori banaye rakhein. Logon aur roshni wali jagah ki taraf jaayein, aur sunsaan jagah ya ghar na jaayein jisse aapka pata unhe mil jaye.",
            ],
            "kanglish": [
                "Aa gumpina sampargadinda doora iri. Safe iddare janaru, belaku mattu sibbanda iruva sthalakke hogi, avara kade hogabeda.",
                "Gumpinindha doora iri. Janaru, belaku iruva sthalakke hogi, nirjana sthala athava manege hogabeda, idu nimma vilasavannu tiluvanthagabahudu.",
            ],
        },
    ),
    (
        "no_safe_place",
        re.compile(r"well-?lit|lit area|public area|safe place|no place|no area|any area|any place|can'?t find|cannot find|jagah nahi|jagah nahin|koi jagah|roshni|surakshit jagah|kahin nahi", re.I),
        {
            "en": [
                "If you cannot reach a public place, stay in the safest place you can reach: a room you can lock, with the door secured and your phone silenced. Avoid isolated streets.",
                "Keep moving only toward a place with other people if you can see one safely. If you cannot, stay quiet in a place you can lock or secure, and keep away from the entrance.",
            ],
            "hinglish": [
                "Agar public jagah nahi mil rahi, to sabse surakshit jagah par rahein jahan aap darwaza band kar sakein. Phone silent rakhein. Sunsaan galiyon se bachein.",
                "Agar kisi logon wali jagah dikh rahi ho aur safe ho, to wahan jaayein. Nahi to chup rahkar bandh kamre mein darwaze se door rahein.",
            ],
            "kanglish": [
                "Sarvajanika sthala sigadiddare, lock madabahuda suraksita koneyalli iri. Phone silent maadi. Nirjana beedigalannu thappisi.",
                "Janaru iruva sthala kaanisidare, surakshitavagiddare aalli hogi. Illadiddare, lock maadabahuda kodeyalli chup iri, baagiliginda doora iri.",
            ],
        },
    ),
    (
        "follower",
        re.compile(r"follow|peeche|pichhe|kadam|kadmo|stalk|peecha", re.I),
        {
            "en": [
                "Keep moving toward a populated, well-lit, staffed place if you can do it safely. Do not go home if that would show them where you live.",
                "Stay away from the person following you. Walk toward people and lights, and keep your phone with you and ready.",
            ],
            "hinglish": [
                "Agar safe ho to logon, roshni wali aur staff wali jagah ki taraf chalte rahein. Ghar na jaayein agar isse aapka pata unhe mil jaye.",
                "Peeche aane wale vyakti se door rahein. Logon aur roshni ki taraf chalein, aur phone apne paas tayyar rakhein.",
            ],
            "kanglish": [
                "Safe iddare, janaru, belaku mattu sibbanda iruva sthalakke hogi. Manege hogabeda, idu avarige nimma vilasa tiluvanthagabahudu.",
                "Hinde baruvavaru inda doora iri. Janara mattu belakina kade nadeyiri, phone sidhdhavaagi itkolli.",
            ],
        },
    ),
    (
        "entry_door",
        re.compile(r"door|darwaza|darwaaza|darvaza|kholne|khol|bagil|baagil|bahar aa|knock|ghus", re.I),
        {
            "en": [
                "Keep the door locked and do not open it. Stay quiet, away from the door, and silence phone sounds if it is safe.",
                "Do not open the door to anyone. Stay quiet and keep away from the entrance, in the safest room you can lock.",
            ],
            "hinglish": [
                "Darwaza band rakhein aur kisi ke liye na kholein. Chup rahein, darwaze se door rahein, aur agar safe ho to phone ki awaaz band rakhein.",
                "Kisi ke liye darwaza na kholein. Chup rahkar darwaze se door, sabse surakshit kamre mein rahein.",
            ],
            "kanglish": [
                "Baagilu bhadravaagi iri, yaarigoo tegeyabedi. Chup iri, baagilinda doora iri, phone sadda sakkagi iri.",
                "Yaarigoo baagilu tegeyabedi. Chup iri, pravesha dvaaradinda doora, lock aaguva kodeyalli iri.",
            ],
        },
    ),
    (
        "fire",
        re.compile(r"\bfire\b|\bsmoke\b|\baag\b|\bdhuan\b|\bdhuaan\b|\bdhuaa\b|\btrapped\b|\bfasa\b|\bfasi\b|\bbenki\b|ಬೆಂಕಿ|ಹೊಗೆ|\bfire in\b", re.I),
        {
            "en": [
                "If you have a safe way out, leave now and move away from the smoke and fire. Do not use the lift, and do not go back into the building.",
                "If you are trapped, move away from the smoke, close the door between you and the fire if you can, and signal for help from a window.",
            ],
            "hinglish": [
                "Agar bahar nikalne ka safe raasta hai, to abhi nikal kar dhuen aur aag se door jaayein. Lift ka upyog na karein aur building mein wapas na jaayein.",
                "Agar phasse hain, to dhuen se door rahein, agar ho sake to aag aur aapke beech ka darwaza band karein, aur khidki se madad ke liye ishara karein.",
            ],
            "kanglish": [
                "Surakshita daari iddare, eega horage hogi, hogeyinda mattu benkiyinda doora iri. Lift bedi, kattadakke matte hogabedi.",
                "Sikkikondiddare, hogeyinda doora iri, saadhyavaadare benki mattu nimma naduve baagilu mucchi, kittakiyinda sahayakke signal maadi.",
            ],
        },
    ),
    (
        "fever_comfort",
        re.compile(r"fever|bukhar|jwara|jvara|ಜ್ವರ|tumba high|high fever|tangidu|thandi|chill|ಕಾಯಿಲೆ", re.I),
        {
            "en": [
                "Rest in a comfortable position and sip water if you can. Loosen tight clothes and keep the room cool and ventilated.",
                "Keep yourself comfortable: rest, drink small amounts of water, and use a cool damp cloth on your forehead.",
            ],
            "hinglish": [
                "Aaram se let jaayein aur agar ho sake to thoda-thoda paani peete rahein. Tight kapde dheele karein aur kamra thanda aur hawadaar rakhein.",
                "Aaram karein, thoda-thoda paani peeein aur maathe par thanda geela kapda rakhein.",
            ],
            "kanglish": [
                "Aaraamagi malagi, saadhyavaadare swalpa swalpa neeru kudiyiri. Bigidada battegalannu sadilisi, kone thanda mattu gaali baruvanthe iri.",
                "Aaraamagiri, swalpa swalpa neeru kudiyiri, mattu nettiyalli thanda ole batte ittukolli.",
            ],
        },
    ),
]

_LOOP_STATE_KEY = "support_variant"


_BARE_ANSWER = re.compile(r"^\s*(?:yes|no|ok|okay|yeah|nope|haan|nahi|haudu|illa|ji)[\s.!?]*$", re.I)
_BARE_LINES = {
    "en": [
        "Okay. Tell me if the pain, the bleeding or your breathing gets worse, or if anything else happens.",
        "Okay. Keep still and stay where you are. Tell me straight away if anything changes.",
    ],
    "hinglish": [
        "Theek hai. Agar dard, khoon ya saans mein dikkat badhe to turant batayein, ya kuch aur ho to bataiye.",
        "Theek hai. Sthir rahiye aur wahin rahiye. Kuch badle to turant batayein.",
    ],
    "kanglish": [
        "Sari. Novu, raktha athava usiru tondare hecchaadare athava bere yaavudaadru aadare heli.",
        "Sari. Sthiravaagiri mattu illiye iri. Yaavudaadru badalaadare takshana heli.",
    ],
}


def support_guidance(text: str, style: str, state: Dict[str, object]) -> Optional[str]:
    """Knowledge-grounded guidance for the caller's words, or None when no topic matches.

    Varies the line on repeated topics (a per-call counter) so the same topic never repeats verbatim.
    Native-script styles (hi, kn) fall back to the English guidance lines.
    """
    lang_key = style if style in ("en", "hinglish", "kanglish") else "en"
    text = text or ""
    if _RESOLVED.search(text) and not _NEGATED.search(text):
        counts = state.setdefault(_LOOP_STATE_KEY, {})
        n = int(counts.get("resolved", 0))
        counts["resolved"] = n + 1
        options = _RESOLVED_LINES.get(lang_key) or _RESOLVED_LINES["en"]
        return options[n % len(options)]
    if _BARE_ANSWER.match(text or ""):
        counts = state.setdefault(_LOOP_STATE_KEY, {})
        n = int(counts.get("bare", 0))
        counts["bare"] = n + 1
        options = _BARE_LINES.get(lang_key) or _BARE_LINES["en"]
        return options[n % len(options)]
    for topic, rx, lines in _TOPICS:
        if rx.search(text or ""):
            options = lines.get(lang_key) or lines["en"]
            counts = state.setdefault(_LOOP_STATE_KEY, {})
            n = int(counts.get(topic, 0))
            counts[topic] = n + 1
            return options[n % len(options)]
    return None


def has_guidance_topic(text: str) -> bool:
    return any(rx.search(text or "") for _, rx, _ in _TOPICS)


_CLOSING = re.compile(
    r"\b(?:i will|i'?ll|i am going to|i'?m going to|will|going to)\s+wait\b"
    r"|\bwait(?:ing)?\s+for\s+(?:the\s+|a\s+)?(?:ambulance|police|fire|help)\b"
    r"|\b(?:bye|goodbye|good bye|alvida|vidaya)\b",
    re.I,
)


_THANKS = re.compile(r"\b(?:thank you|thanks|thank u|thankyou|dhanyavad\w*|shukriya)\b", re.I)


# "No, thank you. Just send help quickly." is a plea, not a goodbye.
_STILL_NEEDS_HELP = re.compile(
    r"\b(?:send|help|hurry|quick\w*|fast|hurt|pain|bleed\w*|breath\w*|still|madad|jaldi|sahaya|bega)\b", re.I
)


def is_closing_message(text: str) -> bool:
    """A goodbye, a 'I will wait', or a short thank-you. Only used once a request is booked."""
    t = text or ""
    if _CLOSING.search(t) and not re.search(r"\b(?:hurt|pain|bleed\w*|breath\w*)\b", t, re.I):
        return True
    return (
        bool(_THANKS.search(t)) and "?" not in t and len(t.split()) <= 4 and not _STILL_NEEDS_HELP.search(t)
    )
