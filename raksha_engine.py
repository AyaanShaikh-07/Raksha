
# ============================================================
# RAKSHA UNIFIED CONVERSATIONAL ENGINE V3
# Medical | Police | Fire | Disaster
# Simulated routing only. No real emergency services contacted.
# ============================================================

import uuid
import json
import re

# ============================================================
# 1. SESSION STORAGE AND DEPARTMENT NUMBERS
# ============================================================

RAKSHA_SESSIONS = {}

DEPARTMENT_NUMBERS = {
    "police": 1,
    "ambulance": 2,
    "fire": 3,
    "disaster": 4
}


# ============================================================
# 2. INCIDENT RECOGNITION PATTERNS
# ============================================================

PATTERNS = {

    "breathing": [
        "difficulty breathing",
        "trouble breathing",
        "cannot breathe",
        "can't breathe",
        "struggling to breathe",
        "breathing very fast",
        "cannot speak properly",
        "shortness of breath"
    ],

    "chest_pain": [
        "chest pain",
        "pain in my chest",
        "chest feels tight",
        "pressure in my chest"
    ],

    "bleeding": [
        "bleeding heavily",
        "heavy bleeding",
        "deep cut",
        "continuous bleeding",
        "blood won't stop",
        "blood is not stopping"
    ],

    "fever": [
        "fever",
        "high temperature",
        "running a temperature"
    ],

    "headache": [
        "headache",
        "head hurts",
        "pain in my head"
    ],

    "burns": [
        "burned my hand",
        "burnt my hand",
        "hot oil spilled",
        "spilled hot oil",
        "hot water spilled",
        "boiling water",
        "hot liquid",
        "suffered a burn",
        "skin is burning",
        "burning badly",
        "burn",
        "burns",
        "burned",
        "burnt"
    ],

    "unconscious": [
        "unconscious",
        "collapsed and is not responding",
        "not responding",
        "not waking up",
        "passed out"
    ],

    "head_injury": [
        "head injury",
        "hit my head",
        "head is bleeding",
        "head trauma"
    ],

    "police": [
        "someone is following me",
        "being followed",
        "stalking me",
        "trying to break in",
        "breaking into my house",
        "break into my house",
        "someone entered my house",
        "threatening me",
        "attacking me",
        "trying to rob",
        "someone is harassing me",
        "someone is threatening us"
    ],

    "fire": [
        "there is a fire",
        "house is on fire",
        "building is on fire",
        "kitchen is on fire",
        "fire in my house",
        "fire in the building",
        "smoke is spreading",
        "smoke coming from",
        "flames coming from",
        "something is burning"
    ],

    "disaster": [
        "flood",
        "floodwater",
        "water is entering our house",
        "water entering the house",
        "earthquake",
        "building is shaking",
        "landslide",
        "cyclone",
        "natural disaster"
    ]
}


# ============================================================
# 3. INCIDENT TO DEPARTMENT MAPPING
# ============================================================

INCIDENT_DEPARTMENTS = {

    "breathing": ["ambulance"],
    "chest_pain": ["ambulance"],
    "bleeding": ["ambulance"],
    "fever": ["ambulance"],
    "headache": ["ambulance"],
    "burns": ["ambulance"],
    "unconscious": ["ambulance"],
    "head_injury": ["ambulance"],

    "police": ["police"],
    "fire": ["fire"],
    "disaster": ["disaster"]
}


# ============================================================
# 4. INCIDENT WORKFLOWS
# ============================================================

WORKFLOWS = {

    "breathing": {
        "severity": 5,
        "urgent": True,
        "questions": [
            "Is the person conscious and able to respond?",
            "Is the breathing difficulty getting worse?"
        ]
    },

    "chest_pain": {
        "severity": 5,
        "urgent": True,
        "questions": [
            "Are there other symptoms such as sweating, faintness or difficulty breathing?",
            "When did the chest pain begin?"
        ]
    },

    "bleeding": {
        "severity": 5,
        "urgent": True,
        "questions": [
            "Have you applied firm, continuous pressure to the bleeding area?",
            "Is the bleeding slowing down?"
        ]
    },

    "unconscious": {
        "severity": 5,
        "urgent": True,
        "questions": [
            "Is the person breathing normally?",
            "Is anyone else with you who can help?"
        ]
    },

    "head_injury": {
        "severity": 4,
        "urgent": True,
        "questions": [
            "Is the person conscious and responding?",
            "Is there bleeding, vomiting or unusual confusion?"
        ]
    },

    "fever": {
        "severity": 2,
        "urgent": False,
        "questions": [
            "How high is the temperature, and how long has the person had the fever?",
            "How old is the person?",
            "Are there symptoms such as confusion, difficulty breathing, seizures or unusual drowsiness?"
        ]
    },

    "headache": {
        "severity": 1,
        "urgent": False,
        "questions": [
            "Did the headache begin suddenly and become extremely severe?",
            "Are there symptoms such as weakness, confusion or vision changes?",
            "How long have you had the headache?"
        ]
    },

    "burns": {
        "severity": 2,
        "urgent": False,
        "questions": [
            "What caused the burn?",
            "Which part of the body is affected?",
            "How large or deep does the burn appear?"
        ]
    },

    "police": {
        "severity": 4,
        "urgent": True,
        "questions": [
            "Are you somewhere safe at the moment?",
            "Is the person still nearby or threatening you?",
            "Is anyone injured?"
        ]
    },

    "fire": {
        "severity": 4,
        "urgent": True,
        "questions": [
            "Is the fire spreading?",
            "Could anyone be trapped inside?",
            "Has anyone been injured or affected by smoke?"
        ]
    },

    "disaster": {
        "severity": 4,
        "urgent": True,
        "questions": [
            "Is anyone trapped or injured?",
            "Is the situation getting worse?",
            "Are there children, elderly people or others who need assistance?"
        ]
    }
}


# ============================================================
# 5. RECOGNISE ALL INCIDENTS
# ============================================================

def recognise_incidents(message):

    text = message.lower()
    detected = []

    for incident, phrases in PATTERNS.items():

        if any(phrase in text for phrase in phrases):
            detected.append(incident)

    return detected


# ============================================================
# 6. DETERMINE DEPARTMENTS
# ============================================================

def determine_departments(incidents, message):

    departments = set()

    for incident in incidents:
        departments.update(
            INCIDENT_DEPARTMENTS.get(incident, [])
        )

    text = message.lower()

    # Potential medical assistance at a fire scene.
    if "fire" in incidents:

        trapped = any(word in text for word in [
            "trapped", "stuck inside", "unable to escape"
        ])

        injured = any(word in text for word in [
            "injured", "hurt", "unconscious",
            "not responding", "difficulty breathing"
        ])

        # Trapped alone does not automatically mean injured.
        if injured:
            departments.add("ambulance")

    # Medical assistance at a disaster scene.
    if "disaster" in incidents:

        medical_terms = [
            "injured", "hurt", "unconscious",
            "not responding", "bleeding heavily",
            "difficulty breathing"
        ]

        if any(term in text for term in medical_terms):
            departments.add("ambulance")

    return sorted(
        departments,
        key=lambda d: DEPARTMENT_NUMBERS[d]
    )


# ============================================================
# 7. NEGATION AND UNCERTAINTY CHECKS
# ============================================================

def is_uncertain_or_negative(text):

    patterns = [
        r"\bdon't know\b",
        r"\bdo not know\b",
        r"\bnot sure\b",
        r"\bunsure\b",
        r"\bmaybe\b",
        r"\bmight be\b",
        r"\bmay be\b",
        r"\bcould be\b",
        r"\bno one is injured\b",
        r"\bnobody is injured\b",
        r"\bnot injured\b",
        r"\bno injuries\b",
        r"\bnot hurt\b",
        r"\bno one is hurt\b",
        r"\bnobody is hurt\b"
    ]

    return any(
        re.search(pattern, text)
        for pattern in patterns
    )


def confirmed_medical_need(answer):

    text = answer.lower()

    if is_uncertain_or_negative(text):
        return False

    patterns = [
        r"\bsomeone is injured\b",
        r"\bperson is injured\b",
        r"\bthey are injured\b",
        r"\bsomeone is hurt\b",
        r"\bperson is hurt\b",
        r"\bthey are hurt\b",
        r"\bunconscious\b",
        r"\bnot responding\b",
        r"\bdifficulty breathing\b",
        r"\bstruggling to breathe\b",
        r"\bcan't breathe\b",
        r"\bcannot breathe\b",
        r"\bnot breathing\b",
        r"\bbleeding heavily\b",
        r"\bseverely burned\b",
        r"\bseverely burnt\b"
    ]

    return any(
        re.search(pattern, text)
        for pattern in patterns
    )


# ============================================================
# 8. WARNING SIGN DETECTION
# ============================================================

WARNING_PATTERNS = {

    "fever": [
        r"\bconfused\b",
        r"\bunresponsive\b",
        r"\bseizure\b",
        r"\bnot waking\b",
        r"\bdifficulty breathing\b",
        r"\bvery drowsy\b"
    ],

    "headache": [
        r"\bworst headache\b",
        r"\bsuddenly\b",
        r"\bweakness\b",
        r"\bconfusion\b",
        r"\bvision changes\b",
        r"\bdifficulty speaking\b"
    ],

    "burns": [
        r"\bdeep\b",
        r"\blarge\b",
        r"\belectrical\b",
        r"\bchemical\b",
        r"\bface\b",
        r"\bextensive\b"
    ],

    "bleeding": [
        r"\bnot stopping\b",
        r"\bstill bleeding heavily\b",
        r"\bcontinuous bleeding\b"
    ],

    "chest_pain": [
        r"\bdifficulty breathing\b",
        r"\bfainting\b",
        r"\bfaint\b",
        r"\bheavy sweating\b"
    ],

    "breathing": [
        r"\bcannot speak\b",
        r"\bcan't speak\b",
        r"\bstruggling\b",
        r"\bunresponsive\b"
    ],

    "unconscious": [
        r"\bnot breathing normally\b",
        r"\bnot breathing\b"
    ],

    "head_injury": [
        r"\bunconscious\b",
        r"\bconfused\b",
        r"\bvomiting\b",
        r"\bseizure\b"
    ],

    "police": [
        r"\battacking\b",
        r"\bweapon\b",
        r"\bthreatening\b",
        r"\btrying to enter\b"
    ],

    "fire": [
        r"\btrapped\b",
        r"\bspreading\b",
        r"\bsmoke inhalation\b",
        r"\bunconscious\b"
    ],

    "disaster": [
        r"\btrapped\b",
        r"\bwater rising\b",
        r"\bunconscious\b",
        r"\bbuilding collapsing\b"
    ]
}



def find_warning_signs(incident, answer):

    text = answer.lower()

    patterns = WARNING_PATTERNS.get(incident, [])

    detected = []

    for pattern in patterns:

        matches = re.findall(pattern, text)

        if not matches:
            continue

        # Check negation specifically for fire-related details.
        if incident == "fire":

            if pattern == r"\bspreading\b":

                if re.search(
                    r"\b(not spreading|isn't spreading|"
                    r"is not spreading)\b",
                    text
                ):
                    continue

            if pattern == r"\btrapped\b":

                if re.search(
                    r"\b(not trapped|nobody is trapped|"
                    r"no one is trapped)\b",
                    text
                ):
                    continue

        detected.append(pattern)

    return detected


print("WARNING SIGN DETECTION UPDATED")

# ============================================================
# 9. ANSWER-AWARE QUESTION SELECTION
# ============================================================

def get_next_question(session):

    caller_text = " ".join(
        session["key_details"]
    ).lower()

    while session["question_index"] < len(session["questions"]):

        question = session["questions"][
            session["question_index"]
        ]

        session["question_index"] += 1

        # Skip questions already answered in the conversation.
        if (
            "spreading" in question.lower()
            and re.search(
                r"\bfire is spreading\b|\bfire spreading\b",
                caller_text
            )
        ):
            continue

        if (
            "trapped" in question.lower()
            and session.get("person_trapped", False)
        ):
            continue

        if (
            "injured" in question.lower()
            and session.get("person_injured", False)
        ):
            continue

        if (
            "conscious" in question.lower()
            and session.get("person_unconscious", False)
        ):
            continue

        return question

    return None


# ============================================================
# 10. SIMULATED DISPATCH
# ============================================================

def record_simulated_dispatch(session):

    if session["simulated_dispatch"]:
        return "The simulated request has already been recorded."

    session["simulated_dispatch"] = True

    session["dispatch_status"] = (
        "SIMULATED_REQUEST_RECORDED"
    )

    session["status"] = "SIMULATED_DISPATCHED"

    department_names = ", ".join(
        session["departments"]
    )

    return (
        "Your location has been recorded. "
        "The simulated request has been recorded for "
        + department_names
        + ". I will continue assisting you."
    )


# ============================================================
# 11. START A NEW CONVERSATION
# ============================================================

def start_raksha_v3(message):

    incidents = recognise_incidents(message)

    if not incidents:

        return {
            "error": "Incident not recognised",
            "response": "Can you describe what is happening?"
        }

    departments = determine_departments(
        incidents,
        message
    )

    # Choose primary incident by priority.
    priority = [
        "unconscious",
        "breathing",
        "chest_pain",
        "bleeding",
        "head_injury",
        "fire",
        "police",
        "disaster",
        "burns",
        "fever",
        "headache"
    ]

    primary = next(
        (item for item in priority if item in incidents),
        incidents[0]
    )

    severity = max(
        WORKFLOWS[i]["severity"]
        for i in incidents
    )

    urgent = any(
        WORKFLOWS[i]["urgent"]
        for i in incidents
    )

    session_id = str(uuid.uuid4())[:8]

    session = {

        "session_id": session_id,
        "incidents": incidents,
        "primary_incident": primary,

        "departments": departments,

        "routing_numbers": [
            DEPARTMENT_NUMBERS[d]
            for d in departments
        ],

        "severity": severity,
        "immediate_escalation": urgent,

        "location": None,
        "location_confirmed": False,

        "simulated_dispatch": False,
        "dispatch_status": "NOT_READY",

        "status": "ASSESSING",

        "questions": list(
            WORKFLOWS[primary]["questions"]
        ),

        "question_index": 0,

        "person_trapped": False,
        "person_injured": False,
        "person_unconscious": False,

        "conversation": [
            {"role": "user", "message": message}
        ],

        "key_details": [message]
    }

    RAKSHA_SESSIONS[session_id] = session

    # Extract details already mentioned in initial message.
    text = message.lower()

    if re.search(
        r"\b(trapped|stuck inside|unable to escape)\b",
        text
    ):
        session["person_trapped"] = True

    if confirmed_medical_need(message):
        session["person_injured"] = True

    if re.search(
        r"\bunconscious\b|\bnot responding\b",
        text
    ):
        session["person_unconscious"] = True

    if urgent:

        session["status"] = "AWAITING_LOCATION"

        response = (
            "I have identified a situation that may need "
            "urgent assistance. Can you share your current "
            "location or a nearby landmark?"
        )

    else:

        response = get_next_question(session)

    session["conversation"].append({
        "role": "raksha",
        "message": response
    })

    return {
        "session_id": session_id,
        "incidents": incidents,
        "departments": departments,
        "routing_numbers": session["routing_numbers"],
        "severity": severity,
        "response": response,
        "status": session["status"]
    }


# ============================================================
# 12. PROCESS CALLER RESPONSE
# ============================================================

def reply_raksha_v3(session_id, answer):

    if session_id not in RAKSHA_SESSIONS:
        return {"error": "Session not found"}

    session = RAKSHA_SESSIONS[session_id]
    incident = session["primary_incident"]

    text = answer.lower().strip()

    session["conversation"].append({
        "role": "user",
        "message": answer
    })

    session["key_details"].append(answer)

    # --------------------------------------------
    # UPDATE INCIDENT DETAILS
    # --------------------------------------------

    if re.search(
        r"\b(trapped|stuck inside|unable to escape)\b",
        text
    ):
        session["person_trapped"] = True

    if re.search(
        r"\bunconscious\b|\bnot responding\b",
        text
    ):
        session["person_unconscious"] = True

    if confirmed_medical_need(answer):
        session["person_injured"] = True

    # --------------------------------------------
    # ADD AMBULANCE WHEN MEDICAL NEED IS CONFIRMED
    # --------------------------------------------

    if confirmed_medical_need(answer):

        if "ambulance" not in session["departments"]:
            session["departments"].append("ambulance")

        session["departments"].sort(
            key=lambda d: DEPARTMENT_NUMBERS[d]
        )

        session["routing_numbers"] = [
            DEPARTMENT_NUMBERS[d]
            for d in session["departments"]
        ]

    # --------------------------------------------
    # LOCATION COLLECTION
    # --------------------------------------------

    if session["status"] == "AWAITING_LOCATION":

        if len(answer.strip()) < 3:

            response = (
                "Please provide a more specific address "
                "or nearby landmark."
            )

        else:

            session["location"] = answer.strip()
            session["location_confirmed"] = True

            response = record_simulated_dispatch(session)

            # Ask the next unanswered question.
            next_question = get_next_question(session)

            if next_question:
                response += "\n" + next_question

    # --------------------------------------------
    # FOLLOW-UP CONVERSATION
    # --------------------------------------------

    else:

        warning_signs = find_warning_signs(
            incident,
            answer
        )

        if warning_signs:

            session["severity"] = 5
            session["immediate_escalation"] = True

        next_question = get_next_question(session)

        if next_question:

            response = next_question

        else:

            response = (
                "Thank you. I have updated the incident record. "
                "You can continue sharing information if anything changes."
            )

    session["conversation"].append({
        "role": "raksha",
        "message": response
    })

    return {
        "session_id": session_id,
        "response": response,
        "incidents": session["incidents"],
        "departments": session["departments"],
        "routing_numbers": session["routing_numbers"],
        "severity": session["severity"],
        "location": session["location"],
        "person_trapped": session["person_trapped"],
        "person_injured": session["person_injured"],
        "person_unconscious": session["person_unconscious"],
        "simulated_dispatch": session["simulated_dispatch"],
        "dispatch_status": session["dispatch_status"],
        "status": session["status"]
    }


# ============================================================
# 13. INCIDENT RECORD FOR RESPONDER DASHBOARD
# ============================================================

def get_raksha_record_v3(session_id):

    if session_id not in RAKSHA_SESSIONS:
        return {"error": "Session not found"}

    session = RAKSHA_SESSIONS[session_id]

    return {

        "session_id": session["session_id"],

        "incidents": session["incidents"],
        "primary_incident": session["primary_incident"],

        "departments": session["departments"],
        "routing_numbers": session["routing_numbers"],

        "severity": session["severity"],
        "immediate_escalation": session["immediate_escalation"],

        "location": session["location"],

        "person_trapped": session["person_trapped"],
        "person_injured": session["person_injured"],
        "person_unconscious": session["person_unconscious"],

        "simulated_dispatch": session["simulated_dispatch"],
        "dispatch_status": session["dispatch_status"],

        "status": session["status"],

        "key_details": session["key_details"],
        "conversation": session["conversation"]
    }


print("RAKSHA UNIFIED CONVERSATIONAL ENGINE V3 READY")
print("Departments: Police | Ambulance | Fire | Disaster")
print("Routing: 1 | 2 | 3 | 4")
print("Mode: SIMULATION ONLY")
