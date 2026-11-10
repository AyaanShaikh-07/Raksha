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
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from .scripts import FIRST_AID_PRIORITY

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
    "fire", "on fire", "flames", "flame", "burning", "blaze", "burning smell", "smoke", "smoky",
    "gas leak", "gas leaking", "gas is leaking", "leaking gas", "smell of gas", "gas smell",
    "cylinder", "cylinder blast", "explosion", "exploded", "blast", "building collapse",
    "building collapsed", "wall collapsed", "roof collapsed", "house collapsed", "trapped",
    "stuck inside", "rescue", "fire brigade", "fire engine",
    "आग", "aag", "aag lagi", "aag lag gayi", "dhuan", "dhuaan", "धुआं", "धुआँ", "गैस लीक", "गैस की बदबू",
    "सिलेंडर", "silendar", "विस्फोट", "धमाका", "dhamaka", "phas gaye", "fas gaye", "फँस*", "फंस*",
    "इमारत गिर*", "मकान गिर*", "jal raha", "jal rahi",
    "ಬೆಂಕಿ", "benki", "benki biddide", "benki hattide", "ಹೊಗೆ", "hoge", "ಗ್ಯಾಸ್ ಲೀಕ್", "ಸಿಲಿಂಡರ್",
    "ಸ್ಫೋಟ", "sphota", "ಸಿಕ್ಕಿಹಾಕಿ", "sikkihaak*", "ಕಟ್ಟಡ ಕುಸಿ", "kattada kusi*",
]
GAS = ["gas leak", "gas leaking", "gas is leaking", "leaking gas", "smell of gas", "gas smell", "cylinder",
       "गैस लीक", "गैस की बदबू", "सिलेंडर", "silendar", "ಗ್ಯಾಸ್ ಲೀಕ್", "ಸಿಲಿಂಡರ್"]
ACTIVE_THREAT = [
    "attack", "attacked", "attacking", "assault", "assaulted", "beating me", "beating", "hitting me",
    "hitting", "hit me", "stab", "stabbed", "stabbing", "knife", "gun", "pistol", "weapon", "shot",
    "shooting", "firing", "going to kill", "kill me", "kill us", "threatening me", "domestic violence",
    "broke in", "breaking in", "break in", "intruder", "someone in my house", "someone is in my house",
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
    "suspicious", "fight", "fighting", "riot", "mob", "disturbance", "hit and run", "accident",
    "crash", "crashed", "collision",
    "चोरी", "chori", "चोर", "chor", "लूट*", "loot", "गायब", "gayab", "लापता", "laapata", "धमकी", "dhamki",
    "झगड़ा", "jhagda", "ladai", "लड़ाई", "durghatna", "दुर्घटना", "टक्कर", "takkar",
    "ಕಳ್ಳತನ", "kallatana", "ಕಳ್ಳ", "kalla", "ದರೋಡೆ", "darode", "ಕಾಣೆ", "kaane", "ಬೆದರಿಕೆ", "bedarike",
    "jagala", "ಜಗಳ", "ಅಪಘಾತ", "apaghata", "ಡಿಕ್ಕಿ", "dikki",
]
MEDICAL = [
    "injured", "injury", "injuries", "hurt", "bleeding", "blood", "unconscious", "not conscious",
    "fainted", "passed out", "collapsed", "not responding", "unresponsive", "not moving", "chest pain",
    "heart attack", "can't breathe", "cant breathe", "cannot breathe", "difficulty breathing",
    "breathing problem", "not breathing", "stopped breathing", "no pulse", "choking", "choked",
    "seizure", "fits", "fitting", "convulsion", "stroke", "face drooping", "poison", "poisoned",
    "swallowed", "overdose", "took pills", "too many pills", "burn", "burns", "burned", "burnt",
    "scald", "scalded", "labour", "labor pain", "in labour", "delivery", "baby is coming",
    "water broke", "pregnant", "allergic", "allergy", "swelling", "anaphylaxis", "snake bite",
    "snakebite", "dog bite", "fell down", "fell from", "fracture", "broken bone", "broken leg",
    "broken arm", "head injury", "accident", "crash", "drowning", "drowned", "electric shock",
    "electrocuted", "ambulance", "vomiting blood", "severe pain", "dying", "stabbed", "shot",
    "घायल", "ghayal", "चोट", "chot", "खून", "khoon", "बेहोश", "behosh", "सांस", "साँस", "saans",
    "दिल का दौरा", "dil ka daura", "सीने में दर्द", "seene mein dard", "seene me dard", "ज़हर", "जहर",
    "zeher", "zehar", "जल गया", "जल गई", "jal gaya", "jal gayi", "झुलस*", "मिर्गी", "mirgi", "प्रसव",
    "दुर्घटना", "durghatna", "गिर गया", "गिर गई", "gir gaya", "gir gayi", "एम्बुलेंस", "zakhmi", "ज़ख़्मी", "जख्मी",
    "ಗಾಯ", "gaaya", "gayagond*", "gaayagond*", "gayavag*", "gaayavaag*", "ರಕ್ತ", "raktha", "rakta", "ಪ್ರಜ್ಞೆ", "prajne", "ಉಸಿರು", "usiru", "ಉಸಿರಾಡು",
    "usiraad*", "ಎದೆ ನೋವು", "ede novu", "ವಿಷ", "visha", "ಸುಟ್ಟ", "sutta", "suttide", "ಹೆರಿಗೆ", "herige",
    "ಅಪಘಾತ", "apaghata", "ಕೆಳಗೆ ಬಿದ್ದ", "kelage bidda", "ಆಂಬ್ಯುಲೆನ್ಸ್", "ಮೂರ್ಛೆ", "ಹಾವು ಕಚ್ಚಿ", "haavu",
]
CRITICAL = [
    "unconscious", "not conscious", "not responding", "unresponsive", "not breathing", "stopped breathing",
    "no pulse", "choking", "can't breathe", "cant breathe", "cannot breathe", "heavy bleeding",
    "bleeding heavily", "lot of blood", "badly injured", "seriously injured", "stabbed", "shot", "gun",
    "knife", "trapped", "explosion", "exploded", "blast", "chest pain", "heart attack", "stroke",
    "overdose", "drowning", "electrocuted", "dying", "kill me", "going to kill", "kidnapped", "acid",
    "बेहोश", "behosh", "साँस नहीं", "सांस नहीं", "saans nahi", "sans nahi", "bahut khoon", "बहुत खून",
    "चाकू", "chaku", "chaaku", "goli", "गोली",
    "ಪ್ರಜ್ಞೆ ಇಲ್ಲ", "prajne illa", "ಉಸಿರಾಡುತ್ತಿಲ್ಲ", "usiraaduttilla", "ಉಸಿರು ಇಲ್ಲ", "usiru illa",
    "ತುಂಬಾ ರಕ್ತ", "tumba raktha", "tumba rakta", "ಚಾಕು",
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
    "burns": ["burn", "burns", "burned", "burnt", "scald", "scalded", "जल गया", "जल गई", "jal gaya",
              "jal gayi", "झुलस*", "ಸುಟ್ಟ", "suttide", "sutta"],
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
    "critical": CRITICAL, "mental": MENTAL, "chased": CHASED, "hiding": HIDING, "vague": VAGUE,
    "prank": PRANK, "non_emergency": NON_EMERGENCY, "cancel": CANCEL, "third_party": THIRD_PARTY,
    "safe": SAFE_ARRIVED, "ack": ACK_DONE, "yes": YES, "no": NO, "panic": PANIC, "angry": ANGRY,
    "confused": CONFUSED, "child": CHILD, "intox": INTOX,
}.items()}
_FA = {k: Lexicon(v) for k, v in FIRST_AID_TRIGGERS.items()}
_CHILD_AGE = re.compile(r"\bi(?:'m| am) (\d{1,2}) (?:years?|yrs?) old\b")


@dataclass
class Analysis:
    fire: bool = False
    gas: bool = False
    active_threat: bool = False
    police: bool = False
    medical: bool = False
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
    a.fire = bool(hits["fire"])
    a.gas = bool(_L["gas"].find(scan, negatable=True))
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
