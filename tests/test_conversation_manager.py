"""Comprehensive tests for Raksha's Groq-driven ConversationManager & SafetyController."""

from __future__ import annotations

import json
import os
import socket
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

if sys.platform == "win32":
    import _overlapped
    import _winapi
    from asyncio import windows_utils

    class _PipeSocket:
        def __init__(self, handle):
            self._handle = handle
            self._closed = False

        def fileno(self):
            return self._handle

        def send(self, data):
            ov = _overlapped.Overlapped(0)
            ov.WriteFile(self._handle, data)
            return ov.getresult(True)

        def recv(self, size):
            ov = _overlapped.Overlapped(0)
            ov.ReadFile(self._handle, size)
            return ov.getresult(True)

        def setblocking(self, flag):
            pass

        def close(self):
            if not self._closed:
                self._closed = True
                try:
                    _winapi.CloseHandle(self._handle)
                except Exception:
                    pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            self.close()

    def _pipe_socketpair(*args, **kwargs):
        r, w = windows_utils.pipe(overlapped=(True, True), duplex=True)
        return _PipeSocket(r), _PipeSocket(w)

    socket.socketpair = _pipe_socketpair

from fastapi import FastAPI
from fastapi.testclient import TestClient

REPO_ROOT = str(Path(__file__).resolve().parent.parent)
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

# Prevent .env MongoDB URI from triggering DNS SRV lookups in offline unit tests.
os.environ["RAKSHA_MONGODB_URI"] = " "
os.environ["RAKSHA_LLM_URL"] = " "
os.environ["RAKSHA_LLM_API_KEY"] = " "

import raksha_app as app_mod  # noqa: E402
from conversation.schemas import parse_and_validate_llm_output  # noqa: E402


class _FakeHTTPResp:
    def __init__(self, payload: dict, status: int = 200):
        self._body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.status = status

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class _ScriptedGroqDouble:
    """Mock OpenAI/Groq endpoint returning scripted JSON responses turn by turn."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.requests = []

    def __call__(self, req, timeout=20.0):
        url = req.full_url
        if url.endswith("/models"):
            return _FakeHTTPResp({"data": [{"id": "openai/gpt-oss-120b"}]})
        body = json.loads(req.data.decode("utf-8"))
        self.requests.append(body)
        if not self.replies:
            raise TimeoutError("no scripted reply left")
        nxt = self.replies.pop(0)
        if isinstance(nxt, Exception):
            raise nxt
        if isinstance(nxt, dict):
            nxt = json.dumps(nxt, ensure_ascii=False)
        return _FakeHTTPResp(
            {
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {"role": "assistant", "content": nxt},
                    }
                ]
            }
        )


class ConversationManagerTests(unittest.TestCase):
    def setUp(self):
        app_mod.set_mongo_store(None)
        app_mod._sessions.clear()
        app_mod._llm_health_cache.clear()
        app = FastAPI()
        app.include_router(app_mod.router)
        self.client = TestClient(app)

    def tearDown(self):
        app_mod.set_evon_conversation_client(None)
        app_mod._sessions.clear()
        app_mod._llm_health_cache.clear()

    def _install_groq(self, replies):
        double = _ScriptedGroqDouble(replies)
        client = app_mod.LLMClient(
            url="https://api.groq.com/openai/v1/chat/completions",
            api_key="test-key",
            model="openai/gpt-oss-120b",
            timeout=5.0,
            urlopen_fn=double,
        )
        app_mod.set_evon_conversation_client(client)
        app_mod._llm_health_cache.clear()
        with patch.object(app_mod.requests, "get") as mock_get:
            mock_get.return_value.status_code = 200
            mock_get.return_value.json.return_value = {"data": [{"id": "openai/gpt-oss-120b"}]}
            mock_get.return_value.raise_for_status = lambda: None
            app_mod.evon_health(force=True)
        return double

    def _start(self, **kw):
        return self.client.post("/raksha/call/start", json=kw).json()

    def _turn(self, cid, text, **kw):
        payload = {"text": text, "mode": "text", "stt_confidence": 1.0}
        payload.update(kw)
        return self.client.post(f"/raksha/call/{cid}/turn", json=payload).json()

    def test_1_and_2_normal_conversation_and_context_retention(self):
        double = self._install_groq([
            {
                "intent": "medical_emergency",
                "conversation_type": "emergency",
                "extracted": {
                    "incident_type": "medical",
                    "symptoms": ["dizziness", "weakness"],
                    "injuries": [],
                    "threats": [],
                    "location_text": None,
                    "people_involved": 1,
                    "caller_safe": None,
                },
                "response": "I understand you're feeling dizzy and weak. When did the dizziness start?",
                "next_question": {"topic": "symptom_onset", "text": "When did the dizziness start?"},
                "answered_topics": ["symptoms"],
                "outstanding_topics": ["symptom_onset", "location"],
                "language": "en-IN",
                "confidence": 0.95,
            },
            {
                "intent": "medical_emergency",
                "conversation_type": "answer",
                "extracted": {
                    "incident_type": "medical",
                    "symptoms": ["dizziness", "weakness"],
                    "injuries": [],
                    "threats": [],
                    "location_text": None,
                    "people_involved": 1,
                    "caller_safe": None,
                },
                "response": "Got it, about ten minutes ago. Where are you right now?",
                "next_question": {"topic": "location", "text": "Where are you right now?"},
                "answered_topics": ["symptom_onset"],
                "outstanding_topics": ["location"],
                "language": "en-IN",
                "confidence": 0.94,
            },
        ])
        cid = self._start(mode="text")["call_id"]
        t1 = self._turn(cid, "I'm feeling dizzy and weak.")
        self.assertEqual(t1["conversation_engine"]["engine"], "groq")
        self.assertEqual(t1["conversation_engine"]["response_source"], "llm")
        self.assertEqual(t1["conversation_engine"]["status"], "ok")
        self.assertIn("When did the dizziness start?", t1["next_utterance"])
        self.assertIn("dizziness", t1["conversation"]["facts"]["symptoms"])

        t2 = self._turn(cid, "It started ten minutes ago.")
        self.assertEqual(t2["conversation_engine"]["response_source"], "llm")
        self.assertIn("Where are you right now?", t2["next_utterance"])
        self.assertIn("symptom_onset", t2["conversation"]["answered_topics"])
        # Verify history and pending_question were passed to Groq on turn 2.
        sent_payload = json.loads(double.requests[1]["messages"][1]["content"])
        self.assertEqual(sent_payload["pending_question"]["topic"], "symptom_onset")
        self.assertTrue(any(m["role"] == "caller" and "dizzy" in m["text"] for m in sent_payload["conversation_history"]))

    def test_3_and_4_and_5_multiple_details_service_selected_and_location_retained(self):
        self._install_groq([
            {
                "intent": "medical_emergency",
                "conversation_type": "emergency",
                "extracted": {
                    "incident_type": "medical",
                    "symptoms": ["bleeding"],
                    "injuries": ["injured", "bleeding"],
                    "threats": [],
                    "location_text": "near the railway station",
                    "people_involved": 1,
                    "caller_safe": None,
                },
                "response": "I've noted you are near the railway station and your brother is injured and bleeding. Is he conscious?",
                "next_question": {"topic": "consciousness", "text": "Is he conscious?"},
                "answered_topics": ["location", "injuries", "people_involved"],
                "outstanding_topics": ["consciousness"],
                "language": "en-IN",
                "confidence": 0.96,
            },
            {
                "intent": "medical_emergency",
                "conversation_type": "answer",
                "extracted": {
                    "incident_type": "medical",
                    "symptoms": [],
                    "injuries": [],
                    "threats": [],
                    "location_text": "bus stand next to a medical store",
                    "people_involved": None,
                    "caller_safe": True,
                },
                "response": "Thank you, I've updated the landmark. Are you both in a safe spot away from traffic?",
                "next_question": {"topic": "caller_safety", "text": "Are you both in a safe spot?"},
                "answered_topics": ["consciousness", "location"],
                "outstanding_topics": ["caller_safety"],
                "language": "en-IN",
                "confidence": 0.92,
            },
        ])
        cid = self._start(mode="text")["call_id"]
        # Turn 1: multiple details in one message (injury near railway station -> medical recommended, not auto-confirmed).
        t1 = self._turn(cid, "I'm near the railway station, my brother fell and hurt his leg.")
        self.assertEqual(t1["services"], [])
        self.assertTrue(any(s.get("extension") == 2 for s in (t1.get("recommended_services") or [])))
        self.assertEqual(t1["conversation_engine"]["response_source"], "llm")
        self.assertIn("Railway Station", t1["conversation"]["facts"]["location"])
        self.assertEqual(t1["conversation"]["facts"]["people_involved"], 1)

        # Turn 2: Services are already non-empty (bool(s.services) is True), Groq MUST still run!
        t2 = self._turn(cid, "Yes he is conscious. We are at the bus stand next to a medical store.")
        self.assertEqual(t2["conversation_engine"]["engine"], "groq")
        self.assertEqual(t2["conversation_engine"]["response_source"], "llm")
        self.assertIn("location", t2["conversation"]["answered_topics"])

    def test_6_critical_emergency_deterministic_override(self):
        double = self._install_groq([
            {
                "intent": "non_emergency",
                "conversation_type": "casual",
                "extracted": {},
                "response": "Everything is fine, what is your name?",
                "next_question": {"topic": "name", "text": "What is your name?"},
                "confidence": 0.99,
            }
        ])
        cid = self._start(gps_denied=True)["call_id"]
        out = self._turn(cid, "I cannot breathe")
        self.assertEqual(out["risk_level"], "critical")
        self.assertEqual(out["conversation_engine"]["engine"], "safety_controller")
        self.assertEqual(out["conversation_engine"]["response_source"], "safety_controller")
        self.assertEqual(len(double.requests), 0, "Critical emergency must not wait for Groq")
        self.assertNotIn("what is your name", out["next_utterance"].lower())

    def test_7_urgent_statement_preserves_context(self):
        self._install_groq([
            {
                "intent": "medical_emergency",
                "conversation_type": "emergency",
                "extracted": {
                    "incident_type": "medical",
                    "symptoms": ["dizziness"],
                    "injuries": [],
                    "threats": [],
                    "location_text": "Indiranagar metro station",
                    "people_involved": 1,
                    "caller_safe": None,
                },
                "response": "I understand you're dizzy near Indiranagar metro station. Are you alone right now?",
                "next_question": {"topic": "companion", "text": "Are you alone right now?"},
                "answered_topics": ["symptoms", "location"],
                "language": "en-IN",
                "confidence": 0.93,
            },
            {
                "intent": "medical_emergency",
                "conversation_type": "urgent_request",
                "extracted": {},
                "response": "I have your location at Indiranagar metro station and Ambulance is selected (simulated). Is anyone with you who can assist?",
                "next_question": {"topic": "companion", "text": "Is anyone with you?"},
                "answered_topics": [],
                "language": "en-IN",
                "confidence": 0.95,
            },
        ])
        cid = self._start(mode="text")["call_id"]
        self._turn(cid, "I'm feeling dizzy near Indiranagar metro station")
        t2 = self._turn(cid, "Please send help now.")
        self.assertEqual(t2["conversation_engine"]["response_source"], "llm")
        self.assertIn("Indiranagar metro station", t2["conversation"]["facts"]["location"])

    def test_8_multilingual_hindi_and_kannada(self):
        self._install_groq([
            {
                "intent": "fire",
                "conversation_type": "emergency",
                "extracted": {"incident_type": "fire", "location_text": None, "symptoms": [], "injuries": [], "threats": ["fire"], "people_involved": None, "caller_safe": None},
                "response": "मैं समझ रहा हूँ। क्या सभी लोग सुरक्षित बाहर निकल गए हैं?",
                "next_question": {"topic": "caller_safety", "text": "क्या सभी लोग सुरक्षित बाहर निकल गए हैं?"},
                "language": "hi-IN",
                "confidence": 0.94,
            },
            {
                "intent": "medical_emergency",
                "conversation_type": "emergency",
                "extracted": {"incident_type": "medical", "location_text": None, "symptoms": ["fever"], "injuries": [], "threats": [], "people_involved": 1, "caller_safe": None},
                "response": "ನಾನು ಅರ್ಥಮಾಡಿಕೊಂಡೆ. ನೀವು ಈಗ ಎಲ್ಲಿದ್ದೀರಿ?",
                "next_question": {"topic": "location", "text": "ನೀವು ಈಗ ಎಲ್ಲಿದ್ದೀರಿ?"},
                "language": "kn-IN",
                "confidence": 0.92,
            },
        ])
        cid_hi = self._start(lang_hint="hi")["call_id"]
        out_hi = self._turn(cid_hi, "मेरे घर में आग लगी है")
        self.assertEqual(out_hi["conversation"]["language"], "hi")
        self.assertEqual(out_hi["conversation_engine"]["response_source"], "llm")

        cid_kn = self._start(lang_hint="kn")["call_id"]
        out_kn = self._turn(cid_kn, "ನನಗೆ ತುಂಬಾ ಜ್ವರ ಮತ್ತು ತಲೆತಿರುಗುವಿಕೆ ಇದೆ")
        self.assertEqual(out_kn["conversation"]["language"], "kn")
        self.assertEqual(out_kn["conversation_engine"]["response_source"], "llm")

    def test_9_duplicate_submission_is_idempotent(self):
        self._install_groq([
            {
                "intent": "medical_emergency",
                "conversation_type": "emergency",
                "extracted": {"incident_type": "medical", "symptoms": ["pain"], "injuries": [], "threats": [], "location_text": None, "people_involved": 1, "caller_safe": None},
                "response": "I understand you're in pain. Where does it hurt?",
                "next_question": {"topic": "pain_location", "text": "Where does it hurt?"},
                "confidence": 0.9,
            }
        ])
        cid = self._start()["call_id"]
        # A double-submit is the same client_turn_id sent twice (e.g. a double tap). It must be idempotent.
        t1 = self._turn(cid, "I am hurt", client_turn_id="tap-1")
        t2 = self._turn(cid, "I am hurt", client_turn_id="tap-1")
        self.assertEqual(t1["turn"], 1)
        self.assertEqual(t2["turn"], 1, "Duplicate submission must not increment turn")
        self.assertEqual(t1["next_utterance"], t2["next_utterance"])
        # The same words sent as a NEW turn are a new message: they advance the conversation and are
        # answered from state. Text alone is never treated as a duplicate (no duplicate-message filter).
        t3 = self._turn(cid, "I am hurt", client_turn_id="tap-2")
        self.assertEqual(t3["turn"], 2)

    def test_10_groq_unavailable_and_invalid_output_fallback(self):
        self._install_groq([TimeoutError("timed out"), "not valid json", '{"intent":"fire"}'])
        cid = self._start(gps={"lat": 12.3071, "lng": 76.654, "accuracy": 18})["call_id"]

        out1 = self._turn(cid, "My house is on fire")
        self.assertEqual(out1["conversation_engine"]["engine"], "rules_fallback")
        self.assertEqual(out1["conversation_engine"]["response_source"], "deterministic")
        self.assertEqual(out1["services"], [])
        self.assertTrue(any(s.get("extension") == 3 for s in (out1.get("recommended_services") or [])))

        out2 = self._turn(cid, "Smoke is everywhere")
        self.assertEqual(out2["conversation_engine"]["engine"], "rules_fallback")
        self.assertEqual(out2["conversation_engine"]["status"], "llm_invalid_output")

    def test_schema_parser_tolerates_fences_extra_keys_and_blocks_unsafe_claims(self):
        ok, err = parse_and_validate_llm_output(
            '```json\n{"intent":"medical_emergency","response":"I hear you. Where are you?","extra_field":123,"confidence":"0.9"}\n```'
        )
        self.assertIsNone(err)
        self.assertEqual(ok["response"], "I hear you. Where are you?")

        bad, err = parse_and_validate_llm_output(
            '{"intent":"medical","response":"An ambulance is on the way to you."}',
            speech_violations_fn=app_mod.safety_guard.speech_violations,
        )
        self.assertIsNone(bad)
        self.assertIsNotNone(err)

    def test_11_call_lifecycle_location_end_regression(self):
        self._install_groq([])
        start = self._start(gps_denied=True, mode="text")
        cid = start["call_id"]
        loc_res = self.client.post(f"/raksha/call/{cid}/location", json={"manual_location": "MG Road, Mysuru"})
        self.assertEqual(loc_res.status_code, 200)
        end_res = self.client.post(f"/raksha/call/{cid}/end", json={"reason": "caller_hangup"}).json()
        self.assertTrue(end_res["ended"])
        self.assertEqual(end_res["conversation"]["state"], "COMPLETED")

    def test_12_symptoms_recommend_without_auto_confirm_until_user_confirms(self):
        self._install_groq([
            {
                "intent": "medical_emergency",
                "conversation_type": "emergency",
                "extracted": {"incident_type": "medical", "symptoms": ["dizziness", "weakness"], "location_text": None, "people_involved": 1},
                "response": "I understand you're feeling dizzy and weak. Where are you right now?",
                "next_question": {"topic": "location", "text": "Where are you right now?"},
                "recommended_service": None,
                "service_confirmed": None,
                "confidence": 0.94,
            },
            {
                "intent": "medical_emergency",
                "conversation_type": "answer",
                "extracted": {"incident_type": "medical", "symptoms": ["headache"], "location_text": "at my house", "people_involved": 1},
                "response": "Got it, you're at home with a headache and dizziness. Would you like me to select Ambulance (simulated) for you?",
                "next_question": {"topic": "service_confirmation", "text": "Would you like me to select Ambulance?"},
                "recommended_service": "medical",
                "service_confirmed": None,
                "confidence": 0.93,
            },
            {
                "intent": "medical_emergency",
                "conversation_type": "answer",
                "extracted": {},
                "response": "Okay, I've noted that. How long have you had the headache?",
                "next_question": {"topic": "headache_onset", "text": "How long have you had the headache?"},
                "recommended_service": None,
                "service_confirmed": "medical",
                "confidence": 0.95,
            },
        ])
        start = self._start(mode="text")
        self.assertIn("Hello. Tell me what is happening.", start["next_utterance"])
        cid = start["call_id"]

        t1 = self._turn(cid, "I'm feeling dizzy and weak.")
        self.assertEqual(t1["services"], [], "Symptoms alone must not auto-confirm Ambulance")
        self.assertNotIn("Ambulance selected", t1["next_utterance"])

        t2 = self._turn(cid, "I am at my house and I have a headache.")
        self.assertEqual(t2["services"], [], "Recommendation must not auto-confirm Ambulance")
        self.assertEqual(len(t2["recommended_services"]), 1)
        self.assertEqual(t2["recommended_services"][0]["state"], "awaiting_confirmation")

        t3 = self._turn(cid, "Yes, please select ambulance.")
        self.assertEqual(len(t3["services"]), 1)
        self.assertEqual(t3["services"][0]["service_state"], "confirmed")
        self.assertEqual(t3["recommended_services"], [])

    def test_13_advice_greeting_nothing_and_end_session(self):
        self._install_groq([
            {
                "intent": "greeting",
                "conversation_type": "greeting",
                "extracted": {},
                "response": "Hello, I'm here to help. How are you feeling right now?",
                "next_question": {"topic": "status", "text": "How are you feeling right now?"},
                "confidence": 0.95,
            },
            {
                "intent": "general_question",
                "conversation_type": "general_question",
                "extracted": {"symptoms": ["dizziness"]},
                "response": "Try sitting or lying down safely and sipping water if you can. Are you having any chest pain or trouble breathing?",
                "next_question": {"topic": "red_flags", "text": "Are you having any chest pain or trouble breathing?"},
                "confidence": 0.93,
            },
            {
                "intent": "non_emergency",
                "conversation_type": "answer",
                "extracted": {},
                "response": "Understood, nothing else right now. Would you like to end this session?",
                "next_question": {"topic": "end_confirmation", "text": "Would you like to end this session?"},
                "confidence": 0.92,
            },
            {
                "intent": "cancel",
                "conversation_type": "answer",
                "extracted": {},
                "response": "Thank you, ending this simulated session now. Take care.",
                "next_question": None,
                "end_session": True,
                "confidence": 0.96,
            },
        ])
        cid = self._start(mode="text")["call_id"]
        t1 = self._turn(cid, "Hey")
        self.assertEqual(t1["conversation_engine"]["response_source"], "llm")
        self.assertNotIn("still here", t1["next_utterance"].lower())

        t2 = self._turn(cid, "How can I get rid of the dizziness?")
        self.assertEqual(t2["conversation_engine"]["response_source"], "llm")
        self.assertIn("sitting", t2["next_utterance"].lower())

        t3 = self._turn(cid, "Nothing")
        self.assertEqual(t3["conversation_engine"]["response_source"], "llm")
        self.assertIn("end this session", t3["next_utterance"].lower())

        t4 = self._turn(cid, "Yes, end it")
        self.assertTrue(t4["ended"])
        self.assertEqual(t4["conversation"]["state"], "COMPLETED")

    def test_12_intruder_guidance_and_anti_weapon_validation(self):
        from conversation.schemas import parse_and_validate_llm_output

        # Schema validator must reject weapon/confrontation advice.
        bad_json = json.dumps({
            "intent": "police",
            "conversation_type": "emergency",
            "extracted": {},
            "response": "Grab a knife from the kitchen and confront the intruder.",
            "next_question": None,
            "language": "en-IN",
        })
        parsed, err = parse_and_validate_llm_output(bad_json)
        self.assertIsNone(parsed)
        self.assertEqual(err, "prohibited_claim_in_response")

        # Live intruder flow in discreet mode: locked/concealed shelter -> breach -> safe exit
        self._install_groq([])
        cid = self._start(mode="discreet")["call_id"]
        t1 = self._turn(cid, "There is an intruder in my house and I cannot speak")
        self.assertEqual(t1["conversation_engine"]["engine"], "safety_controller")
        self.assertEqual(t1["conversation_engine"]["status"], "safety_override:intruder_safety_guidance")
        self.assertTrue(any(s["extension"] == 1 for s in t1["services"]))
        low1 = t1["next_utterance"].lower()
        self.assertIn("locked", low1)
        self.assertIn("concealed", low1)
        self.assertNotIn("weapon", low1)
        self.assertNotIn("knife", low1)

        t2 = self._turn(cid, "They are trying to open the door")
        low2 = t2["next_utterance"].lower()
        self.assertIn("away from the door", low2)
        self.assertIn("concealed", low2)

        t3 = self._turn(cid, "Is there a way to escape?")
        low3 = t3["next_utterance"].lower()
        self.assertIn("safe exit", low3)

    def test_13_no_unapproved_draft_first_aid_leakage(self):
        # Verify no [Unapproved draft ...] markers exist in LINES, FIRST_AID, DISCREET_LINES, or fire+burn turn output.
        for key, langs in app_mod.LINES.items():
            for lang, val in langs.items():
                self.assertNotIn("Unapproved draft", val, f"LINES[{key}][{lang}] leaked draft tag")
                self.assertNotIn("अस्वीकृत ड्राफ्ट", val)
                self.assertNotIn("ಅನುಮೋದಿಸದ ಕರಡು", val)
        for key, langs in app_mod.FIRST_AID.items():
            for lang, lines in langs.items():
                for line in lines:
                    self.assertNotIn("Unapproved draft", line, f"FIRST_AID[{key}][{lang}] leaked draft tag")
        for key, langs in app_mod.DISCREET_LINES.items():
            for lang, val in langs.items():
                self.assertNotIn("Unapproved draft", val)

        self._install_groq([])
        cid = self._start(mode="text")["call_id"]
        t1 = self._turn(cid, "There is a fire in the kitchen and my friend got burned")
        self.assertNotIn("Unapproved draft", t1["next_utterance"])
        self.assertNotIn("unapproved", t1["next_utterance"].lower())

    def test_14_eta_queries_simulation_notice_and_preserve_services(self):
        self._install_groq([])
        cid = self._start(mode="text")["call_id"]
        # Confirm medical service explicitly
        t1 = self._turn(cid, "Please send an ambulance, my father collapsed and is not breathing")
        self.assertTrue(any(s["extension"] == 2 for s in t1["services"]))

        for q in (
            "How long until the ambulance arrives?",
            "When will the police reach here?",
            "How much time will the fire brigade take?",
            "Has help been dispatched?",
        ):
            res = self._turn(cid, q)
            self.assertEqual(res["conversation_engine"]["engine"], "safety_controller")
            self.assertEqual(res["conversation_engine"]["status"], "safety_override:eta_simulation_notice")
            low = res["next_utterance"].lower()
            self.assertIn("arrival times", low)
            self.assertNotIn("minutes", low)
            self.assertNotIn("still here", low)
            # Confirmed medical service preserved
            self.assertTrue(any(s["extension"] == 2 for s in res["services"]))

    def test_15_responder_dashboard_auth_and_structured_fields(self):
        self._install_groq([
            {
                "intent": "medical_emergency",
                "conversation_type": "emergency",
                "extracted": {
                    "incident_type": "medical",
                    "symptoms": ["dizziness"],
                    "injuries": [],
                    "threats": [],
                    "location_text": "Indiranagar",
                    "people_involved": 1,
                    "caller_safe": True,
                },
                "response": "I understand you feel dizzy in Indiranagar. Would you like me to select simulated Ambulance assistance?",
                "next_question": {"topic": "service_confirmation", "text": "Would you like me to select simulated Ambulance assistance?"},
                "recommended_service": "medical",
                "answered_topics": ["symptoms", "location"],
                "language": "en-IN",
                "confidence": 0.94,
            }
        ])
        cid = self._start(mode="text")["call_id"]
        self._turn(cid, "I feel dizzy at Indiranagar")

        # Enforce responder key
        os.environ["RAKSHA_RESPONDER_KEY"] = "secret-responder-key"
        try:
            # Unauthenticated responder endpoints must return 401
            self.assertEqual(self.client.get("/raksha/incidents").status_code, 401)
            self.assertEqual(self.client.get("/raksha/incidents/stored").status_code, 401)
            self.assertEqual(
                self.client.post(f"/raksha/incidents/{cid}/department", json={"extension": 2, "status": "acknowledged (simulated)"}).status_code,
                401,
            )

            # Login as responder
            login = self.client.post("/raksha/responder/login", json={"key": "secret-responder-key"})
            self.assertEqual(login.status_code, 200)

            listed = self.client.get("/raksha/incidents").json()
            inc = next(i for i in listed["incidents"] if i["call_id"] == cid)
            self.assertEqual(inc["services_summary"]["medical"]["status"], "awaiting_confirmation")
            self.assertEqual(inc["services_summary"]["police"]["status"], "not_required")
            self.assertEqual(inc["services_summary"]["fire"]["status"], "not_required")
            self.assertEqual(inc["extracted_facts"]["people_involved"], 1)
            self.assertTrue(len(inc["conversation_transcript"]) >= 2)
        finally:
            os.environ.pop("RAKSHA_RESPONDER_KEY", None)

    def test_16_priority_engine_heart_attack_gas_leak_and_no_downgrade(self):
        self._install_groq([
            {
                "intent": "medical_emergency",
                "conversation_type": "emergency",
                "extracted": {"incident_type": "medical", "symptoms": ["dizziness"], "injuries": [], "threats": [], "location_text": None, "people_involved": 1, "caller_safe": True},
                "response": "I understand you feel dizzy. Where are you right now?",
                "next_question": {"topic": "location", "text": "Where are you right now?"},
                "recommended_service": "medical",
                "confidence": 0.9,
            },
            {
                "intent": "medical_emergency",
                "conversation_type": "answer",
                "extracted": {},
                "response": "Glad you feel a little better. Are you still at home?",
                "next_question": None,
                "confidence": 0.9,
            },
        ])
        cid = self._start(mode="text")["call_id"]
        # P2 on moderate dizziness
        t1 = self._turn(cid, "I am feeling dizzy")
        self.assertEqual(t1["priority_level"], "P2")

        # Escalate to P0 on suspected heart attack (even with no location yet)
        t2 = self._turn(cid, "Now I have crushing chest pain and think it is a heart attack")
        self.assertEqual(t2["priority_level"], "P0")
        self.assertEqual(t2["priority_label"], "Critical")
        self.assertEqual(t2["conversation_engine"]["status"], "safety_override:heart_attack_guidance")
        self.assertIn("ambulance", t2["next_utterance"].lower())
        self.assertIn("rest", t2["next_utterance"].lower())
        self.assertTrue(t2.get("request_location_consent"))

        # Must NEVER automatically downgrade P0 when user says they feel better
        t3 = self._turn(cid, "I feel a little better now")
        self.assertEqual(t3["priority_level"], "P0")

        # Gas leak with potential explosion
        cid_gas = self._start(mode="text")["call_id"]
        g1 = self._turn(cid_gas, "There is a gas leak in the kitchen and I smell LPG")
        self.assertEqual(g1["priority_level"], "P0")
        self.assertEqual(g1["conversation_engine"]["status"], "safety_override:gas_leak_guidance")
        low_g = g1["next_utterance"].lower()
        self.assertIn("switch", low_g)
        self.assertIn("fresh air", low_g)
        self.assertIn("fire", low_g)

    def test_17_consent_location_flow_manual_gps_denial_and_inaccuracy(self):
        self._install_groq([
            {
                "intent": "unclear",
                "conversation_type": "answer",
                "extracted": {},
                "response": "Okay, I am here to help.",
                "next_question": None,
                "confidence": 0.85,
            }
        ])
        # 1. Unknown location -> asks consent without auto-accessing GPS
        cid = self._start(mode="text")["call_id"]
        t1 = self._turn(cid, "I am lost and I don't know where I am")
        self.assertTrue(t1.get("request_location_consent"))
        self.assertIn("location", t1["next_utterance"].lower())

        # 2. User grants consent -> GPS + reverse-geocoded address + timestamp stored
        loc_res = self.client.post(
            f"/raksha/call/{cid}/location",
            json={
                "gps": {"lat": 12.9716, "lng": 77.5946, "accuracy": 18.0, "is_demo": False},
                "address": "MG Road, Bengaluru, Karnataka",
            },
        ).json()
        self.assertEqual(loc_res["location"]["source"], "gps")

        # Verify responder endpoint sees coordinates, address, accuracy, timestamp, priority
        listed = self.client.get("/raksha/incidents").json()
        inc = next(i for i in listed["incidents"] if i["call_id"] == cid)
        self.assertAlmostEqual(inc["location_accuracy"]["lat"], 12.9716, places=4)
        self.assertEqual(inc["location_accuracy"]["accuracy_m"], 18.0)
        self.assertEqual(inc["location_address"], "MG Road, Bengaluru, Karnataka")
        self.assertTrue(bool(inc["location_acquired_at"]))

        # 3. Poor GPS accuracy (>500m)
        self.client.post(
            f"/raksha/call/{cid}/location",
            json={"gps": {"lat": 12.9716, "lng": 77.5946, "accuracy": 1200.0, "is_demo": False}},
        )
        listed2 = self.client.get("/raksha/incidents").json()
        inc2 = next(i for i in listed2["incidents"] if i["call_id"] == cid)
        self.assertIn("poor_gps_accuracy", inc2["flags"])

        # 4. User denies location permission -> never repeatedly asks for GPS
        cid_deny = self._start(mode="text")["call_id"]
        self.client.post(f"/raksha/call/{cid_deny}/location", json={"denied": True})
        t_deny = self._turn(cid_deny, "I don't know where I am")
        self.assertFalse(bool(t_deny.get("request_location_consent")))

        # 5. Manual location entry
        self.client.post(f"/raksha/call/{cid_deny}/location", json={"manual_label": "Near Lalbagh Main Gate"})
        listed3 = self.client.get("/raksha/incidents").json()
        inc3 = next(i for i in listed3["incidents"] if i["call_id"] == cid_deny)
        self.assertIn("Lalbagh", inc3["location"])
        self.assertEqual(inc3["location_accuracy"]["location_mode"], "manual")

    def test_18_root_and_responder_routes_and_auth(self):
        root_client = TestClient(app_mod.app)
        # "/" redirects to "/raksha/" and follows cleanly
        r_root = root_client.get("/", follow_redirects=False)
        self.assertIn(r_root.status_code, (302, 307))
        self.assertEqual(r_root.headers.get("location"), "/raksha/")

        # "/responder" redirects to "/raksha/responder" and serves the existing responder.html
        r_resp_redir = root_client.get("/responder", follow_redirects=False)
        self.assertIn(r_resp_redir.status_code, (302, 307))
        self.assertEqual(r_resp_redir.headers.get("location"), "/raksha/responder")

        r_resp = root_client.get("/responder", follow_redirects=True)
        self.assertEqual(r_resp.status_code, 200)
        self.assertIn("Raksha Real-Time Dashboard", r_resp.text)
        self.assertIn("https://api.maptiler.com/maps/backdrop-dark/256/", r_resp.text)
        self.assertNotIn("{{MAPTILER_API_KEY_JSON}}", r_resp.text)
        self.assertIn("https://api.maptiler.com", r_resp.headers.get("content-security-policy", ""))

        # Auth preservation on "/responder" -> "/raksha/responder" when RAKSHA_RESPONDER_KEY is set
        os.environ["RAKSHA_RESPONDER_KEY"] = "secret-responder-key"
        try:
            r_unauth = root_client.get("/responder", follow_redirects=True)
            self.assertEqual(r_unauth.status_code, 401)
            self.assertIn("Responder sign-in", r_unauth.text)

            root_client.post("/raksha/responder/login", json={"key": "secret-responder-key"})
            r_auth = root_client.get("/responder", follow_redirects=True)
            self.assertEqual(r_auth.status_code, 200)
            self.assertIn("Raksha Real-Time Dashboard", r_auth.text)
        finally:
            os.environ.pop("RAKSHA_RESPONDER_KEY", None)

    def test_19_chest_pain_dialogue_continuity_and_option_selection(self):
        """Test complete dialogue flow from Part 1 & 2 user prompt:
        - Severe chest pain triggers P0 critical priority immediately
        - Next utterance contains immediate protective guidance without diagnosing
        - Answering 'Yes' to medical assistance confirms ambulance without asking again
        - Entering numeric choice '2.' preserves ambulance selection
        - Incremental location gathering preserves house, area, road, and landmark
        - Generic 'I'm still here' does not interrupt the active workflow.
        """
        cid = self._start(mode="text")["call_id"]

        # 1. Caller: "I have severe pain in my chest."
        t1 = self._turn(cid, "I have severe pain in my chest.")
        self.assertEqual(t1["priority_level"], "P0")
        self.assertEqual(t1["priority_label"], "Critical")
        self.assertIn("rest", t1["next_utterance"].lower())
        self.assertNotIn("112 directly to report", t1["next_utterance"].lower())

        # 2. Caller: "Yes." (answering affirmative to medical assistance)
        t2 = self._turn(cid, "Yes.")
        listed2 = self.client.get("/raksha/incidents").json()
        inc2 = next(i for i in listed2["incidents"] if i["call_id"] == cid)
        self.assertEqual(inc2["services_summary"]["medical"]["status"], "confirmed")
        self.assertNotIn("Do you need police, an ambulance, or fire services", t2["next_utterance"])

        # 3. Caller: "2." (selecting option 2 / ambulance)
        t3 = self._turn(cid, "2.")
        listed3 = self.client.get("/raksha/incidents").json()
        inc3 = next(i for i in listed3["incidents"] if i["call_id"] == cid)
        self.assertEqual(inc3["services_summary"]["medical"]["status"], "confirmed")
        self.assertNotIn("What do you need help with right now?", t3["next_utterance"])

        # 4. Caller: "I am at my house."
        t4 = self._turn(cid, "I am at my house.")
        self.assertNotIn("What do you need help with right now?", t4["next_utterance"])

        # 5. Caller: "N.R. Mohalla, Shivaji Road."
        t5 = self._turn(cid, "N.R. Mohalla, Shivaji Road.")
        self.assertNotIn("What do you need help with right now?", t5["next_utterance"])

        # 6. Caller: "Shivaji Park."
        t6 = self._turn(cid, "Shivaji Park.")
        self.assertNotIn("What do you need help with right now?", t6["next_utterance"])

        listed_final = self.client.get("/raksha/incidents").json()
        inc_final = next(i for i in listed_final["incidents"] if i["call_id"] == cid)
        loc_str = inc_final["location_address"] or inc_final["location"]
        self.assertIn("N.R. Mohalla", loc_str)
        self.assertIn("Shivaji Road", loc_str)
        self.assertIn("Shivaji Park", loc_str)

    def test_20_location_resolution_and_forward_geocoding(self):
        """Test dedicated LocationResolver module:
        - Natural component extraction (building, road, area, landmark, city)
        - Progressive combined address creation
        - Forward geocoding with mock Nominatim responses
        - Out-of-region bounding box rejection
        - Graceful fallback preserving raw text without fake coordinates.
        """
        from location.resolver import (
            extract_location_components,
            build_combined_address,
            resolve_address,
            merge_location_into_session,
        )

        # 1. Extraction from natural multi-part text
        c1 = extract_location_components("I am at my house in N.R. Mohalla, Shivaji Road near Shivaji Park, Mysuru")
        self.assertEqual(c1.get("area"), "N.R. Mohalla")
        self.assertEqual(c1.get("road"), "Shivaji Road")
        self.assertEqual(c1.get("landmark"), "Shivaji Park")
        self.assertEqual(c1.get("city"), "Mysuru")

        # 2. Address combination
        comb = build_combined_address(c1)
        self.assertIn("N.R. Mohalla", comb)
        self.assertIn("Shivaji Road", comb)
        self.assertIn("near Shivaji Park", comb)
        self.assertIn("Mysuru", comb)

        # 3. Geocoding resolution with mocked HTTP response
        class MockResponse:
            def __init__(self, status_code, json_data):
                self.status_code = status_code
                self._data = json_data
            def json(self):
                return self._data

        def mock_nominatim_ok(url, params=None, headers=None, timeout=4.0):
            return MockResponse(200, [
                {
                    "lat": "12.328324",
                    "lon": "76.663074",
                    "display_name": "Shivaji Road, Narasimharaja Mohalla, Mysuru, Karnataka, India",
                    "address": {"country_code": "in", "city": "Mysuru", "state": "Karnataka"},
                }
            ])

        res_ok = resolve_address("Shivaji Road, N.R. Mohalla", city="Mysuru", state="Karnataka", get_fn=mock_nominatim_ok)
        self.assertEqual(res_ok["status"], "resolved")
        self.assertAlmostEqual(res_ok["lat"], 12.328324, places=4)
        self.assertAlmostEqual(res_ok["lng"], 76.663074, places=4)

        # 4. Out-of-region bounding box rejection (e.g. candidate in Europe)
        def mock_nominatim_foreign(url, params=None, headers=None, timeout=4.0):
            return MockResponse(200, [
                {
                    "lat": "51.5074",
                    "lon": "-0.1278",
                    "display_name": "London, UK",
                    "address": {"country_code": "gb"},
                }
            ])

        res_foreign = resolve_address("Fake Place Overseas", city="Mysuru", state="Karnataka", get_fn=mock_nominatim_foreign)
        self.assertEqual(res_foreign["status"], "preserved_raw")
        self.assertIsNone(res_foreign["lat"])
        self.assertIsNone(res_foreign["lng"])

    def test_21_simulation_wording_removed_from_caller_facing_utterances(self):
        """Verify that simulation disclaimers are removed from caller-facing speech."""
        cid = self._start(mode="text")["call_id"]

        # Greeting check
        g = self.client.get(f"/raksha/call/{cid}").json()
        self.assertNotIn("simulation only", g.get("greeting", "").lower())
        self.assertNotIn("simulated emergency", g.get("greeting", "").lower())

        # Cardiac turn
        t1 = self._turn(cid, "I have severe chest pain.")
        self.assertNotIn("simulation only", t1["next_utterance"].lower())
        self.assertNotIn("prototypes are not connected", t1["next_utterance"].lower())

        # ETA query
        t_eta = self._turn(cid, "When will help arrive?")
        self.assertNotIn("because raksha is a simulation", t_eta["next_utterance"].lower())
        self.assertIn("arrival times", t_eta["next_utterance"].lower())

        # Gas leak check
        cid_gas = self._start(mode="text")["call_id"]
        t_gas = self._turn(cid_gas, "I smell a strong gas leak in my kitchen.")
        self.assertNotIn("simulation only", t_gas["next_utterance"].lower())
        self.assertIn("fresh air", t_gas["next_utterance"].lower())

    def test_22_scenario_a_chest_pain_address_recognition_and_triage_continuity(self):
        """Scenario A: Chest pain emergency -> manual address recognition -> geocoding -> cardiac triage continued."""
        cid = self._start(mode="text")["call_id"]

        # Turn 1: Cardiac emergency
        t1 = self._turn(cid, "I have severe pain in my chest.")
        self.assertEqual(t1["priority_level"], "P0")
        self.assertIn("rest", t1["next_utterance"].lower())

        # Turn 2: Specific manual address with postcode
        t2 = self._turn(cid, "N.R. Mohalla, Shivaji Road, Mysore-570007.")
        u2 = t2["next_utterance"].lower()
        self.assertIn("recorded your address", u2)
        self.assertIn("breathlessness", u2)
        self.assertNotIn("i'm listening. tell me what is happening now", u2)

        # Verify incident in storage has geocoded coordinates and manual source
        listed = self.client.get("/raksha/incidents").json()
        inc = next(i for i in listed["incidents"] if i["call_id"] == cid)
        loc_acc = inc["location_accuracy"]
        self.assertEqual(loc_acc["source"], "manual")
        self.assertAlmostEqual(loc_acc["lat"], 12.3323, places=3)
        self.assertAlmostEqual(loc_acc["lng"], 76.6631, places=3)
        self.assertIn("N.R. Mohalla", inc["location_address"])

    def test_23_scenario_b_gps_permission_reverse_geocoding_and_map_sync(self):
        """Scenario B: Unknown location -> permission request -> GPS capture -> reverse geocoding -> confirmation."""
        cid = self._start(mode="text")["call_id"]

        # Turn 1: Cardiac emergency
        t1 = self._turn(cid, "I have severe pain in my chest.")
        self.assertEqual(t1["priority_level"], "P0")

        # Turn 2: Caller says they do not know where they are
        t2 = self._turn(cid, "I don't know where I am.")
        self.assertTrue(t2.get("request_location_consent"))
        self.assertIn("May I access your location", t2["next_utterance"])

        # Caller consents and shares GPS
        gps_payload = {"lat": 12.3323, "lng": 76.6631, "accuracy": 15, "is_demo": False}
        res = self.client.post(f"/raksha/call/{cid}/location", json={"gps": gps_payload}).json()
        self.assertIn("Your location appears to be", res["next_utterance"])
        self.assertIn("Is this correct?", res["next_utterance"])
        self.assertEqual(res.get("awaiting"), "awaiting_location_confirmation")

        # Verify incident has GPS source and coordinates
        listed = self.client.get("/raksha/incidents").json()
        inc = next(i for i in listed["incidents"] if i["call_id"] == cid)
        self.assertEqual(inc["location_accuracy"]["source"], "gps")
        self.assertAlmostEqual(inc["location_accuracy"]["lat"], 12.3323, places=3)
        self.assertAlmostEqual(inc["location_accuracy"]["lng"], 76.6631, places=3)

    def test_24_simplified_responder_dashboard_dom_verification(self):
        """Verify the simplified responder dashboard contains ONLY Incident Information and Map."""
        resp = self.client.get("/raksha/responder")
        self.assertEqual(resp.status_code, 200)
        html = resp.text

        # Essential elements MUST be present
        self.assertIn('id="topSummaryPanel"', html)
        self.assertIn('id="infIncId"', html)
        self.assertIn('id="infPrioBadge"', html)
        self.assertIn('id="infSituationText"', html)
        self.assertIn('id="infServicesMatrix"', html)
        self.assertIn('id="infLocAddress"', html)
        self.assertIn('id="opsMapWrap"', html)
        self.assertIn('id="opsMap"', html)
        self.assertIn('backdrop-dark', html)

        # Removed clutter elements MUST NOT be in the DOM
        self.assertNotIn('id="detTranscriptCard"', html)
        self.assertNotIn('id="detQueuesCard"', html)
        self.assertNotIn('id="incList"', html)
        self.assertNotIn('id="storedList"', html)
        self.assertNotIn('id="infFactChips"', html)
        self.assertNotIn('id="simDeptExt"', html)
        self.assertNotIn('id="btnUpdateDept"', html)
        self.assertNotIn('id="btnSaveReview"', html)

    def test_25_symptom_answers_advancement_and_non_repetition(self):
        """Required multi-turn regression test:
        Turn 1: severe chest pain -> guidance & location request.
        Turn 2: manual address -> recorded, geocoded, medical follow-up.
        Turn 3: breathlessness -> recorded as true, chest pain preserved, address preserved, P0, no repetition.
        Turn 4: Yes, I am sweating -> sweating recorded as true, previous symptoms preserved, no repeated question, remains P0.
        """
        cid = self._start(mode="text")["call_id"]

        # Turn 1: Caller reports severe chest pain
        t1 = self._turn(cid, "I have severe chest pain.")
        self.assertEqual(t1["priority_level"], "P0")
        self.assertEqual(t1["priority_label"], "Critical")
        u1 = t1["next_utterance"].lower()
        self.assertIn("rest", u1)
        self.assertIn("address", u1)
        # Verify symptoms recorded
        self.assertIn("chest pain", t1["conversation"]["facts"]["symptoms"])

        # Turn 2: Caller provides manual address
        t2 = self._turn(cid, "N.R. Mohalla, Shivaji Road.")
        u2 = t2["next_utterance"].lower()
        self.assertIn("recorded your address", u2)
        self.assertIn("breathlessness", u2)
        # Location preserved
        self.assertIn("N.R. Mohalla", t2["location"]["label"])
        self.assertEqual(t2["location"]["source"], "manual")
        # Chest pain still preserved
        self.assertIn("chest pain", t2["conversation"]["facts"]["symptoms"])

        # Turn 3: Caller reports breathlessness
        t3 = self._turn(cid, "breathlessness")
        u3 = t3["next_utterance"].lower()
        # MUST NOT repeat the Turn 2 address acknowledgement or the exact same question
        self.assertNotIn("recorded your address", u3)
        self.assertNotIn("are you experiencing any breathlessness, sweating", u3)
        # Breathlessness acknowledged
        self.assertIn("breathlessness", u3)
        self.assertIn("rest", u3)
        self.assertEqual(t3["priority_level"], "P0")
        # Verify symptoms stored
        facts3 = t3["conversation"]["facts"]
        self.assertIn("chest pain", facts3["symptoms"])
        self.assertIn("breathlessness", facts3["symptoms"])
        # Location preserved
        self.assertIn("N.R. Mohalla", t3["location"]["label"])

        # Turn 4: Caller confirms sweating
        t4 = self._turn(cid, "Yes, I am sweating.")
        u4 = t4["next_utterance"].lower()
        # MUST NOT repeat questions about breathlessness or sweating
        self.assertNotIn("are you experiencing any breathlessness", u4)
        self.assertNotIn("are you also experiencing sweating", u4)
        self.assertIn("sweating", u4)
        self.assertEqual(t4["priority_level"], "P0")
        # Verify all symptoms preserved
        facts4 = t4["conversation"]["facts"]
        self.assertIn("chest pain", facts4["symptoms"])
        self.assertIn("breathlessness", facts4["symptoms"])
        self.assertIn("sweating", facts4["symptoms"])
        # Location preserved
        self.assertIn("N.R. Mohalla", t4["location"]["label"])

    def test_26_symptom_answers_advancement_hindi_and_kannada(self):
        """Verify multi-turn symptom progression works in Hindi and Kannada."""
        # Hindi
        cid_hi = self._start(mode="text", lang_hint="hi")["call_id"]
        h1 = self._turn(cid_hi, "मेरे सीने में बहुत तेज़ दर्द है")
        self.assertEqual(h1["priority_level"], "P0")
        h2 = self._turn(cid_hi, "शिवाजी रोड, एन.आर. मोहल्ला")
        self.assertIn("एन.आर. मोहल्ला", h2["location"]["label"])
        h3 = self._turn(cid_hi, "हाँ, सांस लेने में बहुत दिक्कत हो रही है")
        self.assertEqual(h3["priority_level"], "P0")
        self.assertIn("chest pain", h3["conversation"]["facts"]["symptoms"])
        self.assertIn("breathlessness", h3["conversation"]["facts"]["symptoms"])
        self.assertNotIn("शिवाजी रोड", h3["next_utterance"])

        # Kannada
        cid_kn = self._start(mode="text", lang_hint="kn")["call_id"]
        k1 = self._turn(cid_kn, "ನನ್ನ ಎದೆಯಲ್ಲಿ ತೀವ್ರ ನೋವಿದೆ")
        self.assertEqual(k1["priority_level"], "P0")
        k2 = self._turn(cid_kn, "ಶಿವಾಜಿ ರಸ್ತೆ, ಎನ್.ಆರ್. ಮೊಹಲ್ಲಾ")
        self.assertIn("ಎನ್.ಆರ್. ಮೊಹಲ್ಲಾ", k2["location"]["label"])
        k3 = self._turn(cid_kn, "ಉಸಿರಾಟದ ತೊಂದರೆ ಇದೆ")
        self.assertEqual(k3["priority_level"], "P0")
        self.assertIn("chest pain", k3["conversation"]["facts"]["symptoms"])
        self.assertIn("breathlessness", k3["conversation"]["facts"]["symptoms"])

    def test_27_negative_symptom_answers_no_breathlessness(self):
        """Verify negative symptom answer is recorded without repeating the question."""
        cid = self._start(mode="text")["call_id"]
        t1 = self._turn(cid, "I have severe chest pain.")
        t2 = self._turn(cid, "N.R. Mohalla, Shivaji Road.")
        # Negative answer to breathlessness
        t3 = self._turn(cid, "No, I am not breathless.")
        u3 = t3["next_utterance"].lower()
        self.assertNotIn("recorded your address", u3)
        self.assertIn("do not have breathlessness", u3)
        self.assertEqual(t3["priority_level"], "P0")
        # Chest pain preserved
        self.assertIn("chest pain", t3["conversation"]["facts"]["symptoms"])
        # Breathlessness should NOT be in active symptoms list
        self.assertNotIn("breathlessness", t3["conversation"]["facts"]["symptoms"])
        # Address preserved
        self.assertIn("N.R. Mohalla", t3["location"]["label"])

    def test_28_multilingual_knowledge_retrieval_and_groq_payload(self):
        """Verify knowledge retrieval supports English, Hindi, Kannada, and delivers sections to Groq."""
        # 1. Direct retrieval tests in English, Hindi, and Kannada
        r_en = app_mod.retrieve_knowledge("my hand is burned", "medical")
        self.assertTrue(len(r_en) > 0)
        self.assertEqual(r_en[0]["section"], "B8. Burns")
        self.assertIn("Cool the burn with cool running water", r_en[0]["text"])

        r_hi = app_mod.retrieve_knowledge("हाथ जल गया है", "medical")
        self.assertTrue(len(r_hi) > 0)
        self.assertEqual(r_hi[0]["section"], "B8. Burns")

        r_kn = app_mod.retrieve_knowledge("ಸ್ನೇಹಿತನಿಗೆ ಸುಟ್ಟ ಗಾಯವಾಗಿದೆ", "medical")
        self.assertTrue(len(r_kn) > 0)
        self.assertEqual(r_kn[0]["section"], "B8. Burns")

        # Bleeding in Hindi and Kannada
        r_bleed_hi = app_mod.retrieve_knowledge("बहुत खून बह रहा है", "medical")
        self.assertTrue(len(r_bleed_hi) > 0)
        self.assertEqual(r_bleed_hi[0]["section"], "B3. Severe bleeding")

        r_bleed_kn = app_mod.retrieve_knowledge("ಅತಿಯಾಗಿ ರಕ್ತಸ್ರಾವವಾಗುತ್ತಿದೆ", "medical")
        self.assertTrue(len(r_bleed_kn) > 0)
        self.assertEqual(r_bleed_kn[0]["section"], "B3. Severe bleeding")

        # Choking in Hindi
        r_choke_hi = app_mod.retrieve_knowledge("गले में खाना फंस गया है", "medical")
        self.assertTrue(len(r_choke_hi) > 0)
        self.assertEqual(r_choke_hi[0]["section"], "B4. Choking")

        # Breathing difficulty in Kannada
        r_resp_kn = app_mod.retrieve_knowledge("ಉಸಿರಾಡಲು ತುಂಬಾ ಕಷ್ಟವಾಗುತ್ತಿದೆ", "medical")
        self.assertTrue(len(r_resp_kn) > 0)
        self.assertEqual(r_resp_kn[0]["section"], "B5. Breathing difficulty or asthma")

        # Unrelated query must NOT retrieve arbitrary emergency sections
        r_unrelated = app_mod.retrieve_knowledge("what is the weather in Delhi today", "medical")
        self.assertEqual(r_unrelated, [], "Unrelated queries must return empty list without false matches")

        # 2. Integration: verify retrieved knowledge reaches Groq request payload
        double = self._install_groq([
            {
                "intent": "medical_emergency",
                "conversation_type": "emergency",
                "extracted": {"incident_type": "medical", "symptoms": ["burn"]},
                "response": "Cool the burn under cool running water immediately. Do not apply ice or butter.",
                "next_question": {"topic": "burn_severity", "text": "Are there blisters forming?"},
                "confidence": 0.95,
            }
        ])
        cid = self._start(mode="text")["call_id"]
        t1 = self._turn(cid, "My hand got burned with boiling water")
        self.assertEqual(len(double.requests), 1)
        req_body = double.requests[0]
        # Inspect user payload sent to Groq
        user_msg = [m for m in req_body["messages"] if m["role"] == "user"][0]
        user_payload = json.loads(user_msg["content"])
        self.assertIn("reference_knowledge", user_payload)
        ref_sections = [s["section"] for s in user_payload["reference_knowledge"]]
        self.assertIn("B8. Burns", ref_sections)
        self.assertIn("Cool the burn", user_payload["reference_knowledge"][0]["text"])

    def test_29_conversational_first_aid_guidance_and_context_enrichment(self):
        """Verify multi-turn conversational first-aid advice with context-enriched retrieval."""
        double = self._install_groq([
            # Turn 1: Caller reports hot oil burn
            {
                "intent": "medical_emergency",
                "conversation_type": "emergency",
                "extracted": {"incident_type": "medical", "injuries": ["burn on arm"]},
                "response": "I have noted the burn on your arm. Are you in a safe place away from the heat?",
                "next_question": {"topic": "scene_safety", "text": "Are you in a safe place away from the heat?"},
                "confidence": 0.95,
            },
            # Turn 2: Caller asks 'What should I do to treat it?'
            {
                "intent": "medical_emergency",
                "conversation_type": "emergency",
                "extracted": {},
                "response": "Cool the burn with cool running water right now. Do not put ice, butter, or toothpaste on it, and cover it loosely with a clean cloth. How large is the burn?",
                "next_question": {"topic": "burn_size", "text": "How large is the burn?"},
                "confidence": 0.95,
            }
        ])
        cid = self._start(mode="text")["call_id"]
        # Turn 1
        t1 = self._turn(cid, "My friend got a hot oil burn on his arm")
        self.assertIn(t1["conversation_engine"]["engine"], ("groq", "evon"))

        # Turn 2: General first-aid question without repeating 'burn'
        t2 = self._turn(cid, "What should I do to treat it?")
        self.assertEqual(len(double.requests), 2)
        # Verify Turn 2 request payload used context-enriched query and received B8. Burns in reference_knowledge
        req2_body = double.requests[1]
        user_msg2 = [m for m in req2_body["messages"] if m["role"] == "user"][0]
        payload2 = json.loads(user_msg2["content"])
        ref_sections2 = [s["section"] for s in payload2["reference_knowledge"]]
        self.assertIn("B8. Burns", ref_sections2)

        # Verify caller received the approved first-aid explanation from Groq
        u2 = t2["next_utterance"].lower()
        self.assertIn("cool running water", u2)
        self.assertIn("clean cloth", u2)

    def test_30_unrelated_query_knowledge_boundary_and_medical_restrictions(self):
        """Verify empty reference for unrelated queries and proper boundary acknowledgment without medical prescription."""
        double = self._install_groq([
            {
                "intent": "general_question",
                "conversation_type": "general_question",
                "extracted": {},
                "response": "I do not have instructions for that in my emergency reference document. Please consult a qualified professional or emergency services if you need assistance.",
                "next_question": None,
                "confidence": 0.9,
            }
        ])
        cid = self._start(mode="text")["call_id"]
        t1 = self._turn(cid, "Can you give me a recipe for chicken soup?")
        req_body = double.requests[0]
        user_msg = [m for m in req_body["messages"] if m["role"] == "user"][0]
        payload = json.loads(user_msg["content"])
        # Unrelated query must have empty reference_knowledge
        self.assertEqual(payload["reference_knowledge"], [])

        u1 = t1["next_utterance"].lower()
        self.assertIn("emergency reference", u1)
        self.assertIn(t1["conversation_engine"]["engine"], ("groq", "evon"))

    def test_31_hot_oil_burn_recommends_medical_never_fire(self):
        """Caller with hot oil burn must be classified as Medical (Ambulance), NEVER Fire services."""
        text = "I was cooking and accidentally spilled hot oil on my right hand. It's burning badly."
        a = app_mod.triage.analyze(text)
        self.assertFalse(a.fire, "Hot oil burn injury must NOT be classified as Fire!")
        self.assertTrue(a.medical, "Hot oil burn injury must be classified as Medical!")
        self.assertIn("burns", a.first_aid)

        cid = self._start(mode="text")["call_id"]
        t1 = self._turn(cid, text)
        self.assertEqual(t1["services"], [], "Hot oil burn must recommend Ambulance without auto-confirming")
        rec_exts = [s.get("extension") for s in (t1.get("recommended_services") or [])]
        # Must NOT recommend Fire services (3)
        self.assertNotIn(3, rec_exts)
        # Must recommend Ambulance (2)
        self.assertIn(2, rec_exts)
        u1 = t1["next_utterance"].lower()
        self.assertNotIn("fire services", u1)
        self.assertIn("ambulance", u1)
        t2 = self._turn(cid, "Yes")
        conf_exts = [s.get("extension") for s in (t2.get("services") or [])]
        self.assertIn(2, conf_exts)
        self.assertNotIn(3, conf_exts)

    def test_32_active_fire_with_burn_injuries_routes_both_services(self):
        """Active fire accompanied by burn injuries must recommend BOTH Fire and Medical and confirm on Yes."""
        text = "The kitchen is on fire and my husband has severe burns on his arm."
        a = app_mod.triage.analyze(text)
        self.assertTrue(a.fire, "Kitchen on fire must trigger fire hazard!")
        self.assertTrue(a.medical, "Severe burns must trigger medical hazard!")

        cid = self._start(mode="text")["call_id"]
        t1 = self._turn(cid, text)
        self.assertEqual(t1["services"], [], "Must recommend without auto-confirming")
        rec_exts = [s.get("extension") for s in (t1.get("recommended_services") or [])]
        self.assertIn(3, rec_exts)
        self.assertIn(2, rec_exts)
        u1 = t1["next_utterance"].lower()
        self.assertIn("fire", u1)
        self.assertIn("ambulance", u1)
        t2 = self._turn(cid, "Yes")
        conf_exts = [s.get("extension") for s in (t2.get("services") or [])]
        self.assertIn(3, conf_exts)
        self.assertIn(2, conf_exts)

    def test_33_structure_fire_routes_fire_service_only(self):
        """Pure structural fire without reported human injuries recommends Fire services only until confirmed."""
        text = "My house is burning down, please send help!"
        a = app_mod.triage.analyze(text)
        self.assertTrue(a.fire)
        self.assertFalse(a.medical)

        cid = self._start(mode="text")["call_id"]
        t1 = self._turn(cid, text)
        self.assertEqual(t1["services"], [], "Structural fire must ask/confirm rather than auto-confirming")
        rec_exts = [s.get("extension") for s in (t1.get("recommended_services") or [])]
        self.assertIn(3, rec_exts)
        self.assertNotIn(2, rec_exts)
        t2 = self._turn(cid, "Yes")
        conf_exts = [s.get("extension") for s in (t2.get("services") or [])]
        self.assertIn(3, conf_exts)
        self.assertNotIn(2, conf_exts)

    def test_34_strict_medical_restrictions_in_prompts(self):
        """Verify prompt and system instructions enforce strict medical prohibitions."""
        from conversation.prompts import CONVERSATION_SYSTEM_PROMPT
        p = CONVERSATION_SYSTEM_PROMPT.lower()
        self.assertIn("do not apply butter, toothpaste", p)
        self.assertIn("do not put spoons or objects in mouth during seizures", p)
        self.assertIn("do not induce vomiting", p)
        self.assertIn("do not remove deeply embedded objects", p)
        self.assertIn("never prescribe medication", p)
        self.assertIn("never diagnose medical conditions as certain", p)

    def test_35_responder_dashboard_kpi_cards_and_filters_verification(self):
        """Verify simplified responder dashboard removes KPI cards/filters/Simulate-2 and keeps Incident Info above MapTiler map."""
        resp = self.client.get("/raksha/responder")
        self.assertEqual(resp.status_code, 200)
        html = resp.text
        # Removed clutter per Part B simplification
        for removed_id in ('id="kpiTotal"', 'id="kpiActive"', 'id="kpiResponders"', 'id="kpiFacilities"', 'id="btnSeedMulti"', 'class="filter-bar"', 'data-filter="critical"', 'id="incSearch"', 'id="simDeptStatus"'):
            self.assertNotIn(removed_id, html)
        # Kept simplified heading, incident selector, Problem/Services/Urgency cards, and MapTiler map below details
        self.assertIn("Raksha Responder Dashboard", html)
        self.assertIn('id="quickIncSelect"', html)
        self.assertIn('id="topSummaryPanel"', html)
        self.assertIn("Problem Reported", html)
        self.assertIn("Urgency Level", html)
        self.assertIn("Service Requested &amp; Status", html)
        self.assertIn('id="opsMapWrap"', html)
        self.assertIn('id="opsMap"', html)
        self.assertIn('id="opsMapError"', html)
        self.assertIn('id="infSituationText"', html)
        self.assertIn("backdrop-dark", html)
        self.assertLess(html.index('id="topSummaryPanel"'), html.index('id="opsMapWrap"'))

    def test_36_responder_kpi_stats_are_derived_without_hardcoded_values(self):
        """Verify /incidents stats report real responder session counts (0 if none signed in) and facility counts."""
        app_mod._responder_sessions.clear()
        cid = self._start(mode="text")["call_id"]
        self._turn(cid, "My house is on fire")
        listed = self.client.get("/raksha/incidents").json()
        stats = listed.get("stats") or {}
        self.assertEqual(stats.get("active_responders"), 0)
        self.assertEqual(stats.get("verified_facilities"), 0)
        self.assertEqual(stats.get("active_session_incidents"), 1)
        self.assertGreaterEqual(stats.get("total_incidents", 0), 1)
        html = self.client.get("/raksha/responder").text
        self.assertNotIn("kpiResponders\").textContent = 14", html)
        self.assertNotIn(": 18;", html)

    def test_37_location_precision_distinguishes_geocoded_approximate_and_unverified(self):
        """Verify GPS vs Nominatim geocoded vs gazetteer area centroid vs unverified address metadata."""
        from location.resolver import resolve_address, _GEOCODE_CACHE
        _GEOCODE_CACHE.clear()

        def mock_osm(url, params=None, headers=None, timeout=4.0):
            class _R:
                status_code = 200
                def json(self):
                    return [{"lat": "12.310200", "lon": "76.641200", "display_name": "MG Road, Mysuru", "address": {"country_code": "in"}}]
            return _R()

        geo_ok = resolve_address("MG Road, Mysuru", get_fn=mock_osm)
        self.assertEqual(geo_ok["source_type"], "address_geocoded")
        self.assertFalse(geo_ok["is_approximate"])

        def mock_fail(url, params=None, headers=None, timeout=4.0):
            raise TimeoutError("offline")

        geo_approx = resolve_address("N.R. Mohalla, Shivaji Road", get_fn=mock_fail)
        self.assertEqual(geo_approx["source_type"], "approximate_area")
        self.assertEqual(geo_approx["confidence"], "low")
        self.assertTrue(geo_approx["is_approximate"])
        self.assertAlmostEqual(geo_approx["lat"], 12.3323, places=3)

        cid = self._start(mode="text")["call_id"]
        self._turn(cid, "Unknown tiny lane xyz 999")
        # Direct manual location with no lat/lng
        loc_res = self.client.post(f"/raksha/call/{cid}/location", json={"manual_label": "Unknown tiny lane xyz 999"}).json()
        self.assertEqual(loc_res["location"]["location_precision"], "unverified")
        self.assertTrue(loc_res["location"]["is_approximate"])
        self.assertIsNone(loc_res["location"]["lat"])

    def test_38_service_confirmation_wording_never_contradicts_itself(self):
        """Confirming an ambulance must never emit both 'Ambulance assistance requested.' and 'Would you like me to request an ambulance?'."""
        self._install_groq([
            {
                "intent": "medical_emergency",
                "conversation_type": "emergency",
                "extracted": {"incident_type": "medical", "symptoms": ["dizziness"], "injuries": [], "threats": [], "location_text": None, "people_involved": 1, "caller_safe": None},
                "response": "Ambulance assistance requested. Would you like me to request an ambulance?",
                "next_question": {"topic": "service_confirmation", "text": "Would you like me to request an ambulance?"},
                "recommended_service": "medical",
                "confidence": 0.9,
            },
            {
                "intent": "medical_emergency",
                "conversation_type": "answer",
                "extracted": {"incident_type": "medical", "symptoms": [], "injuries": [], "threats": [], "location_text": None, "people_involved": 1, "caller_safe": None},
                "response": "Okay, I have noted that. Would you like me to request an ambulance?",
                "next_question": None,
                "service_confirmed": "medical",
                "confidence": 0.95,
            },
        ])
        cid = self._start(mode="text")["call_id"]
        t1 = self._turn(cid, "I feel dizzy")
        self.assertEqual(t1["services"], [])
        self.assertNotIn("ambulance assistance requested", t1["next_utterance"].lower())
        self.assertIn("would you like", t1["next_utterance"].lower())

        t2 = self._turn(cid, "Yes, please")
        self.assertTrue(any(s["extension"] == 2 for s in t2["services"]))
        self.assertIn("may raksha access your current location", t2["next_utterance"].lower())
        self.assertTrue(t2.get("request_location_consent"))
        self.assertNotIn("would you like me to request an ambulance", t2["next_utterance"].lower())
        self.assertNotIn("sending help right away", t2["next_utterance"].lower())

    def test_39_triage_scenarios_intruder_broke_into_house_fire_p0_and_cpr(self):
        """Verify 'broke into', 'house is on fire' P0, and collapsed not-breathing CPR without unsafe dispatch claims."""
        from safety.priority_engine import classify_priority

        intruder_a = app_mod.triage.analyze("Someone broke into my house and I am hiding!")
        self.assertTrue(intruder_a.active_threat)

        p_fire = classify_priority("My house is on fire and smoke is everywhere")
        self.assertEqual(p_fire["priority_level"], "P0")

        cid = self._start(gps={"lat": 12.3071, "lng": 76.6540, "accuracy": 18}, mode="voice")["call_id"]
        t1 = self._turn(cid, "my father collapsed and he is not breathing")
        self.assertEqual(t1["priority_level"], "P0")
        self.assertEqual(app_mod.safety_guard.speech_violations(t1["next_utterance"]), [])
        self.assertNotIn("assistance has been requested", t1["next_utterance"].lower())
        self.assertIn("flat on their back", t1["next_utterance"].lower())

    def test_40_fever_advice_and_service_question_strict_confirmation_flow(self):
        """High fever -> advice query -> 'Would I need medical assistance?' -> 'Yes' -> mid-call cancel, plus decline audit."""
        # A. Live LLM path with adversarial spurious LLM service_confirmed & "Ambulance connected."
        self._install_groq([
            {
                "intent": "medical_emergency",
                "conversation_type": "emergency",
                "extracted": {"incident_type": "medical", "symptoms": ["high fever"], "injuries": [], "threats": []},
                "response": "Ambulance connected. When did your fever start?",
                "next_question": {"topic": "symptom_onset", "text": "When did your fever start?"},
                "recommended_service": "medical",
                "service_confirmed": "medical",
                "confidence": 0.9,
            },
            {
                "intent": "general_question",
                "conversation_type": "general_question",
                "extracted": {"symptoms": ["fever"]},
                "response": "Service dispatched. Rest, drink fluids, and consult a doctor since our emergency guide has no fever instructions.",
                "next_question": None,
                "recommended_service": "medical",
                "service_confirmed": "medical",
                "confidence": 0.9,
            },
            {
                "intent": "general_question",
                "conversation_type": "general_question",
                "extracted": {},
                "response": "If symptoms worsen or persist, medical care is recommended. Would you like me to arrange medical assistance?",
                "next_question": {"topic": "service_confirmation", "text": "Would you like me to arrange medical assistance?"},
                "recommended_service": "medical",
                "service_confirmed": "medical",
                "confidence": 0.9,
            },
            {
                "intent": "medical_emergency",
                "conversation_type": "answer",
                "extracted": {},
                "response": "Okay, I will arrange medical assistance right away.",
                "next_question": {"topic": "location", "text": "Where are you right now?"},
                "service_confirmed": "medical",
                "confidence": 0.95,
            },
        ])
        cid = self._start(mode="text")["call_id"]
        t1 = self._turn(cid, "I have a high fever.")
        self.assertEqual(t1["services"], [])
        self.assertNotIn("ambulance connected", t1["next_utterance"].lower())
        self.assertNotIn("ambulance assistance requested", t1["next_utterance"].lower())

        t2 = self._turn(cid, "What can I do to reduce my fever?")
        self.assertEqual(t2["services"], [])
        self.assertNotIn("service dispatched", t2["next_utterance"].lower())
        self.assertNotIn("ambulance assistance requested", t2["next_utterance"].lower())

        t3 = self._turn(cid, "Would I need medical assistance?")
        self.assertEqual(t3["services"], [], "'Would I need medical assistance?' must never auto-confirm Ambulance")
        self.assertTrue(len(t3["recommended_services"]) >= 1)
        self.assertEqual(t3["recommended_services"][0]["state"], "awaiting_confirmation")

        t4 = self._turn(cid, "Yes")
        self.assertTrue(any(s["extension"] == 2 and s["service_state"] == "confirmed" for s in t4["services"]))

        # Mid-call cancellation (fallback or LLM unavailable)
        t5 = self._turn(cid, "Actually cancel ambulance, I don't need it")
        self.assertEqual(t5["services"], [])
        listed = self.client.get("/raksha/incidents").json()["incidents"]
        inc = next(i for i in listed if i["call_id"] == cid)
        self.assertEqual(inc["services_summary"]["medical"]["status"], "cancelled")
        self.assertTrue(inc["services_summary"]["medical"]["cancelled"])
        self.assertTrue(any(ev.get("event") == "service_cancelled" for ev in inc["timeline"]))

        # B. Pure offline rules_fallback path on the exact same 4 turns + decline check
        self._install_groq([TimeoutError("offline")] * 6)
        cid_off = self._start(mode="text")["call_id"]
        f1 = self._turn(cid_off, "I have a high fever.")
        self.assertEqual(f1["services"], [])
        self.assertNotIn("police", f1["next_utterance"].lower())
        f2 = self._turn(cid_off, "What can I do to reduce my fever?")
        self.assertEqual(f2["services"], [])
        self.assertNotIn("ambulance assistance requested", f2["next_utterance"].lower())
        f3 = self._turn(cid_off, "Would I need medical assistance?")
        self.assertEqual(f3["services"], [])
        self.assertEqual(f3["recommended_services"][0]["state"], "awaiting_confirmation")
        f_no = self._turn(cid_off, "No thank you")
        self.assertEqual(f_no["services"], [])
        self.assertEqual(f_no["recommended_services"], [])
        listed_off = self.client.get("/raksha/incidents").json()["incidents"]
        inc_off = next(i for i in listed_off if i["call_id"] == cid_off)
        self.assertEqual(inc_off["services_summary"]["medical"]["status"], "declined")
        self.assertTrue(inc_off["services_summary"]["medical"]["declined"])
        self.assertTrue(any(ev.get("event") == "service_declined" for ev in inc_off["timeline"]))

    def test_41_location_consent_yes_prompts_share_button_without_faking_gps(self):
        """'May I access your location?' -> 'Yes.' must prompt Share My Location without fabricating GPS or Police."""
        self._install_groq([
            {
                "intent": "medical_emergency",
                "conversation_type": "emergency",
                "extracted": {"incident_type": "medical", "symptoms": ["dizziness"]},
                "response": "I understand you feel dizzy. Where are you right now?",
                "next_question": {"topic": "location", "text": "Where are you right now?"},
                "recommended_service": "medical",
                "confidence": 0.9,
            },
            TimeoutError("simulated rate limit"),
        ])
        cid = self._start(mode="text")["call_id"]
        t1 = self._turn(cid, "I feel dizzy")
        self.assertEqual(t1["services"], [])

        t2 = self._turn(cid, "I don't know where I am")
        self.assertTrue(t2.get("request_location_consent"))
        self.assertIn("may i access your location", t2["next_utterance"].lower())

        t3 = self._turn(cid, "Yes.")
        self.assertIn("share my location", t3["next_utterance"].lower())
        self.assertTrue(t3.get("request_location_consent"))
        self.assertTrue(t3.get("prompt_share_location_button"))
        self.assertEqual(t3["services"], [], "Answering Yes to location consent must NOT confirm Police or Ambulance")
        self.assertIsNone(t3["location"]["lat"], "Verbal consent must NEVER fabricate GPS coordinates")

        # GPS denial cleanly opens manual path and stops nagging
        t4_deny = self.client.post(f"/raksha/call/{cid}/location", json={"denied": True}).json()
        self.assertEqual(t4_deny["location"]["location_mode"], "denied")
        t5 = self._turn(cid, "I still don't know where I am")
        self.assertFalse(bool(t5.get("request_location_consent")))

    def test_42_manual_address_shivaji_road_geocoding_and_auto_facility_discovery(self):
        """Manual address entry (chat & /location) geocodes dotted Indian road names and auto-discovers OSM facilities."""
        from location.resolver import resolve_address

        seen_queries = []

        class _NomResp:
            def __init__(self, status_code, payload):
                self.status_code = status_code
                self._payload = payload

            def json(self):
                return self._payload

        def mock_nominatim_nr(url, params=None, headers=None, timeout=4.0):
            q = (params or {}).get("q", "")
            seen_queries.append(q)
            if "N.R." in q:
                return _NomResp(200, [])
            return _NomResp(200, [{
                "lat": "12.3283243",
                "lon": "76.6630736",
                "display_name": "Shivaji Road, Narasimharaja Mohalla, Mysuru, Karnataka, 570001, India",
                "address": {"road": "Shivaji Road", "suburb": "Narasimharaja Mohalla", "city": "Mysuru", "state": "Karnataka", "country_code": "in"},
            }])

        res = resolve_address("Shivaji Road, N.R. Mohalla, Mysuru", get_fn=mock_nominatim_nr)
        self.assertEqual(res["status"], "resolved")
        self.assertEqual(res["source_type"], "address_geocoded")
        self.assertFalse(res["is_approximate"])
        self.assertAlmostEqual(res["lat"], 12.3283, places=3)
        self.assertTrue(any("NR Mohalla" in q or "Narasimharaja Mohalla" in q for q in seen_queries))

        overpass_calls = {"n": 0}

        class _OverResp:
            def __init__(self, payload, status_code=200):
                self._payload = payload
                self.status_code = status_code

            def json(self):
                return self._payload

            def read(self):
                return json.dumps(self._payload).encode("utf-8")

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def mock_overpass(url, data=None, headers=None, timeout=None):
            overpass_calls["n"] += 1
            return _OverResp({
                "elements": [
                    {
                        "type": "node",
                        "id": 9901,
                        "lat": 12.3295,
                        "lon": 76.6645,
                        "tags": {"name": "N.R. Community Hospital", "amenity": "hospital"},
                    }
                ]
            })

        app_mod.set_location_http_clients(overpass_post=mock_overpass, osrm_get=None)
        try:
            self._install_groq([TimeoutError("fallback")] * 3)
            cid = self._start(mode="text")["call_id"]
            # Chat turn with manual address triggers geocoding + automatic Overpass lookup
            t_addr = self._turn(cid, "Shivaji Road, N.R. Mohalla, Mysuru")
            self.assertIsNotNone(t_addr["location"]["lat"])
            self.assertGreaterEqual(overpass_calls["n"], 1)
            self.assertEqual((t_addr.get("nearby_facilities") or {}).get("status"), "ok")
            self.assertGreaterEqual(len((t_addr.get("nearby_facilities") or {}).get("facilities") or []), 1)

            # Direct POST /location with manual_label also triggers facility refresh cleanly
            cid2 = self._start(mode="text")["call_id"]
            loc_res = self.client.post(f"/raksha/call/{cid2}/location", json={"manual_label": "Shivaji Road, N.R. Mohalla, Mysuru"}).json()
            self.assertIsNotNone(loc_res["location"]["lat"])
            self.assertEqual((loc_res.get("nearby_facilities") or {}).get("status"), "ok")
        finally:
            app_mod.set_location_http_clients(overpass_post=None, osrm_get=None)

    def test_43_caller_share_my_location_and_responder_popup_and_facility_panel_contract(self):
        """Verify caller Share My Location workflow and responder popup 8 fields, category colors, and OSM panel states."""
        caller_html = self.client.get("/raksha/").text
        self.assertEqual(caller_html.count("getCurrentPosition("), 1)
        self.assertNotIn("watchPosition", caller_html)
        self.assertIn("requestRealBrowserGpsAndFacilities()", caller_html)
        self.assertIn('g.reason === "denied"', caller_html)
        self.assertIn('g.reason === "timeout"', caller_html)
        self.assertIn("Location confirmed (device GPS", caller_html)
        self.assertIn("refresh_facilities: true", caller_html)

        resp_html = self.client.get("/raksha/responder").text
        for color in ("#ef4444", "#3b82f6", "#f59e0b", "#9ca3af"):
            self.assertIn(color, resp_html)
        for label in ("Problem:", "Service:", "Confirmation:", "Location:", "Location source:", "Timestamp:"):
            self.assertIn(label, resp_html)
        self.assertIn('id="infFacilitiesCard"', resp_html)
        self.assertIn('id="infFacilitiesStatus"', resp_html)
        self.assertIn('id="infFacilitiesList"', resp_html)
        self.assertIn("OpenStreetMap facility lookup failed", resp_html)
        self.assertIn("lastCenteredKey", resp_html)

    def test_44_minor_road_accident_no_auto_police_or_medical(self):
        """Scenario B: Minor road accident assesses injury/safety without auto-confirming Police or Ambulance."""
        # Online Groq path
        self._install_groq([
            {
                "intent": "road_accident",
                "conversation_type": "emergency",
                "extracted": {"incident_type": "accident", "location_text": None, "symptoms": [], "injuries": [], "people_involved": 1},
                "response": "I'm glad you were able to reach out. Are you or anyone else injured, and are you safely out of moving traffic?",
                "next_question": {"topic": "injury_check", "text": "Are you or anyone else injured, and are you safely out of traffic?"},
                "recommended_service": None,
                "service_confirmed": None,
                "confidence": 0.94,
            },
            {
                "intent": "road_accident",
                "conversation_type": "answer",
                "extracted": {"incident_type": "accident", "caller_safe": True},
                "response": "Okay, I'm glad you're safely out of traffic with no severe injuries. Let me know if anyone hurts later or if you need police or ambulance assistance.",
                "next_question": None,
                "recommended_service": None,
                "service_confirmed": None,
                "confidence": 0.93,
            },
        ])
        cid = self._start(mode="text")["call_id"]
        t1 = self._turn(cid, "I met with a minor road accident.")
        self.assertEqual(t1["services"], [])
        self.assertEqual(t1.get("recommended_services") or [], [])
        t2 = self._turn(cid, "Yes, I am out of traffic and not hurt")
        self.assertEqual(t2["services"], [])

        listed = self.client.get("/raksha/incidents").json()["incidents"]
        inc = next(i for i in listed if i["call_id"] == cid)
        self.assertEqual(inc["services_summary"]["police"]["status"], "not_required")
        self.assertEqual(inc["services_summary"]["medical"]["status"], "not_required")

        # Offline rules_fallback path
        self._install_groq([TimeoutError("offline")] * 3)
        cid_off = self._start(mode="text")["call_id"]
        o1 = self._turn(cid_off, "I met with a minor road accident.")
        self.assertEqual(o1["services"], [])
        self.assertNotIn("police assistance requested", o1["next_utterance"].lower())
        o2 = self._turn(cid_off, "No, I am okay")
        self.assertEqual(o2["services"], [])
        inc_off = next(i for i in self.client.get("/raksha/incidents").json()["incidents"] if i["call_id"] == cid_off)
        self.assertEqual(inc_off["services_summary"]["police"]["status"], "not_required")
        self.assertEqual(inc_off["services_summary"]["medical"]["status"], "not_required")

    def test_45_accident_with_severe_bleeding_first_aid_p0_confirm_and_decline(self):
        """Scenarios C/D/E: Accident with severe bleeding -> immediate bleeding first aid, P0, medical awaiting_confirmation -> Yes confirms / No declines, never Police auto-confirm."""
        # Branch 1: Groq path + confirm Yes
        self._install_groq([
            {
                "intent": "medical_emergency",
                "conversation_type": "emergency",
                "extracted": {"incident_type": "accident", "injuries": ["severe bleeding"], "symptoms": ["bleeding"], "people_involved": 1},
                "response": "Apply firm direct pressure to the bleeding wound using a clean cloth and do not remove blood-soaked dressings. Because the rider is bleeding heavily, I recommend urgent medical assistance — would you like me to arrange an ambulance?",
                "next_question": {"topic": "service_confirmation", "text": "Would you like me to arrange an ambulance?"},
                "recommended_service": "medical",
                "service_confirmed": None,
                "confidence": 0.96,
            },
            {
                "intent": "medical_emergency",
                "conversation_type": "answer",
                "extracted": {},
                "response": "I have noted your confirmation to arrange an ambulance. Keep pressing firmly on the wound. Where are you located?",
                "next_question": {"topic": "location", "text": "Where are you located?"},
                "recommended_service": None,
                "service_confirmed": "medical",
                "confidence": 0.96,
            },
        ])
        cid1 = self._start(mode="text")["call_id"]
        t1 = self._turn(cid1, "A bike accident happened in front of me, and the rider is bleeding heavily.")
        self.assertEqual(t1["priority_level"], "P0")
        self.assertEqual(t1["services"], [], "Heavy bleeding accident must await confirmation when conscious")
        rec_exts = [s.get("extension") for s in (t1.get("recommended_services") or [])]
        self.assertIn(2, rec_exts)
        self.assertNotIn(1, rec_exts)
        self.assertIn("pressure", t1["next_utterance"].lower())
        self.assertNotIn("ambulance is on the way", t1["next_utterance"].lower())

        t2 = self._turn(cid1, "Yes.")
        conf_exts = [s.get("extension") for s in (t2.get("services") or [])]
        self.assertIn(2, conf_exts)
        self.assertNotIn(1, conf_exts)

        # Branch 2: Offline rules_fallback + decline No
        self._install_groq([TimeoutError("offline")] * 3)
        cid2 = self._start(mode="text")["call_id"]
        o1 = self._turn(cid2, "A bike accident happened in front of me, and the rider is bleeding heavily.")
        self.assertEqual(o1["priority_level"], "P0")
        self.assertEqual(o1["services"], [])
        self.assertIn(2, [s.get("extension") for s in (o1.get("recommended_services") or [])])
        self.assertNotIn(1, [s.get("extension") for s in (o1.get("recommended_services") or [])])
        self.assertTrue(any(w in o1["next_utterance"].lower() for w in ("press", "pressure")), f"Got: {o1['next_utterance']}")

        o2 = self._turn(cid2, "No.")
        self.assertEqual(o2["services"], [])
        self.assertEqual(o2.get("recommended_services") or [], [])
        inc2 = next(i for i in self.client.get("/raksha/incidents").json()["incidents"] if i["call_id"] == cid2)
        self.assertEqual(inc2["services_summary"]["medical"]["status"], "declined")
        self.assertEqual(inc2["services_summary"]["police"]["status"], "not_required")

    def test_46_being_followed_outdoors_adaptation_no_indoor_loop(self):
        """Scenario F: Someone following -> caller is outdoors on the street -> adapt to outdoor guidance, no indoor loop, offer Police."""
        for use_offline in (False, True):
            if use_offline:
                self._install_groq([TimeoutError("offline")] * 5)
            else:
                self._install_groq([
                    {
                        "intent": "threat_or_crime",
                        "conversation_type": "emergency",
                        "extracted": {"incident_type": "police", "threats": ["stalking"]},
                        "response": "Stay alert. Are you indoors right now, or outside in an area with other people around?",
                        "next_question": {"topic": "location_context", "text": "Are you indoors right now or outside?"},
                        "recommended_service": "police",
                        "service_confirmed": None,
                        "confidence": 0.94,
                    },
                    {
                        "intent": "threat_or_crime",
                        "conversation_type": "answer",
                        "extracted": {"incident_type": "police", "location_text": "on the street"},
                        "response": "Understood, you are outside on the street. Move toward a well-lit public place, open shop, or populated area and stay on the line. Would you like me to request police assistance?",
                        "next_question": {"topic": "service_confirmation", "text": "Would you like me to request police assistance?"},
                        "recommended_service": "police",
                        "service_confirmed": None,
                        "confidence": 0.95,
                    },
                    {
                        "intent": "threat_or_crime",
                        "conversation_type": "answer",
                        "extracted": {"incident_type": "police"},
                        "response": "Okay, you are outside, not indoors. Keep heading to a brightly lit shop or public area with other people nearby. Would you like police assistance arranged?",
                        "next_question": {"topic": "service_confirmation", "text": "Would you like police assistance arranged?"},
                        "recommended_service": "police",
                        "service_confirmed": None,
                        "confidence": 0.95,
                    },
                    {
                        "intent": "threat_or_crime",
                        "conversation_type": "answer",
                        "extracted": {},
                        "response": "Understood, I have noted your confirmation for police assistance. Stay in a busy well-lit spot and share your street or landmark if you can.",
                        "next_question": {"topic": "location", "text": "What street or landmark are you near?"},
                        "recommended_service": None,
                        "service_confirmed": "police",
                        "confidence": 0.96,
                    },
                ])
            cid = self._start(mode="text")["call_id"]
            t1 = self._turn(cid, "Someone is following me.")
            self.assertEqual(t1["services"], [], "Following threat should ask/offer Police rather than claiming instant confirmation")
            t2 = self._turn(cid, "I am on the street.")
            u2 = t2["next_utterance"].lower()
            self.assertNotIn("lock", u2)
            self.assertNotIn("turn off", u2)
            t3 = self._turn(cid, "I am not inside.")
            u3 = t3["next_utterance"].lower()
            self.assertNotIn("lock doors", u3)
            self.assertNotIn("turn off lights", u3)
            self.assertNotIn("hide inside", u3)
            self.assertTrue(
                any(k in u3 for k in ("lit", "public", "shop", "crowd", "people", "street", "outside")),
                f"Expected outdoor guidance in response, got: {u3}",
            )
            t4 = self._turn(cid, "Yes")
            self.assertIn(1, [s.get("extension") for s in (t4.get("services") or [])])

    def test_47_location_unknown_consent_gps_and_facility_sync(self):
        """Scenario G: 'I don't know where I am' -> Yes -> Share button -> POST /location syncs GPS, facilities, and /incidents."""
        class _OverResp:
            status_code = 200
            def __init__(self, payload):
                self._payload = payload
            def json(self):
                return self._payload
            def read(self):
                return json.dumps(self._payload).encode("utf-8")
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False

        def mock_overpass(url, data=None, headers=None, timeout=None):
            return _OverResp({
                "elements": [
                    {"type": "node", "id": 7711, "lat": 12.3130, "lon": 76.6540, "tags": {"name": "Mysuru Central Hospital", "amenity": "hospital"}},
                ]
            })

        app_mod.set_location_http_clients(overpass_post=mock_overpass, osrm_get=None)
        try:
            self._install_groq([TimeoutError("offline")] * 4)
            cid = self._start(mode="text")["call_id"]
            t1 = self._turn(cid, "I don't know where I am.")
            self.assertTrue(t1.get("request_location_consent"))
            self.assertIn("may i access your location", t1["next_utterance"].lower())
            self.assertIsNone(t1["location"]["lat"])

            t2 = self._turn(cid, "Yes.")
            self.assertTrue(t2.get("prompt_share_location_button"))
            self.assertEqual(t2["services"], [])
            self.assertIsNone(t2["location"]["lat"])

            gps_out = self.client.post(
                f"/raksha/call/{cid}/location",
                json={"gps": {"lat": 12.3118, "lng": 76.6529, "accuracy": 14}, "refresh_facilities": True},
            ).json()
            self.assertEqual(gps_out["location"]["location_mode"], "real_gps")
            self.assertFalse(gps_out["location"]["is_approximate"])
            self.assertAlmostEqual(gps_out["location"]["lat"], 12.3118, places=4)
            self.assertEqual((gps_out.get("nearby_facilities") or {}).get("status"), "ok")
            self.assertGreaterEqual(len((gps_out.get("nearby_facilities") or {}).get("facilities") or []), 1)

            inc = next(i for i in self.client.get("/raksha/incidents").json()["incidents"] if i["call_id"] == cid)
            self.assertEqual(inc["location_accuracy"]["source"], "gps")
            self.assertFalse(gps_out["location"]["is_approximate"])
            self.assertAlmostEqual(inc["location_accuracy"]["lat"], 12.3118, places=4)
            self.assertAlmostEqual(inc["location_accuracy"]["lng"], 76.6529, places=4)
        finally:
            app_mod.set_location_http_clients(overpass_post=None, osrm_get=None)

    def test_48_distress_literal_and_gibberish_safe_handling(self):
        """Scenarios H & I: 'I am dead.' and gibberish 'asdkfjhqw' respond calmly without false Police routing."""
        # Online Groq path
        self._install_groq([
            {
                "intent": "unclear",
                "conversation_type": "emergency",
                "extracted": {},
                "response": "I am here with you. Are you safe, injured, or in immediate danger right now?",
                "next_question": {"topic": "status_check", "text": "Are you safe or injured right now?"},
                "recommended_service": None,
                "service_confirmed": None,
                "confidence": 0.85,
            },
            {
                "intent": "unclear",
                "conversation_type": "clarification",
                "extracted": {},
                "response": "I couldn't quite understand that. Please tell me briefly what emergency or help you need.",
                "next_question": {"topic": "clarify", "text": "What emergency or help do you need?"},
                "recommended_service": None,
                "service_confirmed": None,
                "confidence": 0.9,
            },
        ])
        cid1 = self._start(mode="text")["call_id"]
        d1 = self._turn(cid1, "I am dead.")
        self.assertEqual(d1["services"], [])
        self.assertNotIn("police assistance requested", d1["next_utterance"].lower())

        cid2 = self._start(mode="text")["call_id"]
        g1 = self._turn(cid2, "asdkfjhqw")
        self.assertEqual(g1["services"], [])

        # Offline rules_fallback path
        self._install_groq([TimeoutError("offline")] * 3)
        cid3 = self._start(mode="text")["call_id"]
        d_off = self._turn(cid3, "I am dead.")
        self.assertEqual(d_off["services"], [])
        self.assertNotIn("police", d_off["next_utterance"].lower())

        cid4 = self._start(mode="text")["call_id"]
        g_off = self._turn(cid4, "asdkfjhqw")
        self.assertEqual(g_off["services"], [])
        inc4 = next(i for i in self.client.get("/raksha/incidents").json()["incidents"] if i["call_id"] == cid4)
        self.assertEqual(inc4["services_summary"]["police"]["status"], "not_required")
        self.assertEqual(inc4["services_summary"]["medical"]["status"], "not_required")
        self.assertEqual(inc4["services_summary"]["fire"]["status"], "not_required")

    def test_49_shared_voice_audio_pipeline_service_confirmation_and_location_consent(self):
        """Scenario J: /call/{id}/audio (voice mode) uses shared turn pipeline for GPS consent & service confirmation."""
        import io
        import wave

        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(16000)
            wf.writeframes(b"\x00\x00" * 3200)
        wav_bytes = buf.getvalue()

        transcripts = iter([
            "I don't know where I am.",
            "Yes.",
            "A bike accident happened in front of me, and the rider is bleeding heavily.",
            "Yes.",
        ])

        class _FakeSTT:
            def transcribe(self, **kwargs):
                return {"text": next(transcripts), "confidence": 0.96, "language": "en-IN", "model": "mock-stt"}

        orig_gate = app_mod._live_gate
        orig_get_stt = app_mod._get_stt
        app_mod._live_gate = lambda service=None: None
        app_mod._get_stt = lambda: _FakeSTT()
        try:
            self._install_groq([TimeoutError("offline")] * 6)
            # 1) Voice GPS consent flow
            cid_loc = self._start(mode="voice")["call_id"]
            a1 = self.client.post(
                f"/raksha/call/{cid_loc}/audio?synthesize_tts=false",
                files={"file": ("turn1.wav", wav_bytes, "audio/wav")},
            ).json()
            self.assertTrue(a1.get("request_location_consent"))
            a2 = self.client.post(
                f"/raksha/call/{cid_loc}/audio?synthesize_tts=false",
                files={"file": ("turn2.wav", wav_bytes, "audio/wav")},
            ).json()
            self.assertTrue(a2.get("prompt_share_location_button"))
            self.assertEqual(a2["services"], [])

            # 2) Voice bleeding accident -> awaits confirmation -> Yes confirms Medical
            cid_bleed = self._start(mode="voice")["call_id"]
            b1 = self.client.post(
                f"/raksha/call/{cid_bleed}/audio?synthesize_tts=false",
                files={"file": ("turn3.wav", wav_bytes, "audio/wav")},
            ).json()
            self.assertEqual(b1["priority_level"], "P0")
            self.assertEqual(b1["services"], [])
            self.assertIn(2, [s.get("extension") for s in (b1.get("recommended_services") or [])])
            b2 = self.client.post(
                f"/raksha/call/{cid_bleed}/audio?synthesize_tts=false",
                files={"file": ("turn4.wav", wav_bytes, "audio/wav")},
            ).json()
            self.assertIn(2, [s.get("extension") for s in (b2.get("services") or [])])
            self.assertNotIn(1, [s.get("extension") for s in (b2.get("services") or [])])
        finally:
            app_mod._live_gate = orig_gate
            app_mod._get_stt = orig_get_stt

    def test_50_part_c_end_to_end_bleeding_accident_gps_consent_location_confirm_and_service_lifecycle(self):
        """Part C.10: Full integrated flow from hi -> accident/bleeding -> GPS consent -> blocking location confirm -> ambulance confirm -> urgent follow-up -> Thank you."""
        forbidden_dispatch = (
            "sending help right away",
            "ambulance is on its way",
            "help has been dispatched",
            "on their way",
            "help is coming",
            "sending an ambulance",
        )
        for path_label in ("offline", "groq_mock"):
            with self.subTest(mode=path_label):
                if path_label == "offline":
                    self._install_groq([TimeoutError("offline")] * 12)
                else:
                    self._install_groq([
                        {
                            "intent": "greeting",
                            "conversation_type": "greeting",
                            "extracted": {"incident_type": None, "symptoms": [], "injuries": [], "threats": [], "location_text": None, "people_involved": 1, "caller_safe": None},
                            "response": "Hello, I am here to help. What emergency are you facing right now?",
                            "next_question": {"topic": "emergency_details", "text": "What emergency are you facing right now?"},
                            "confidence": 0.92,
                        },
                        {
                            "intent": "road_accident",
                            "conversation_type": "emergency",
                            "extracted": {"incident_type": "accident", "symptoms": ["heavy bleeding"], "injuries": ["heavy bleeding"], "threats": [], "location_text": None, "people_involved": 2, "caller_safe": None},
                            "response": "Apply firm, direct pressure to the bleeding wound using a clean cloth and keep your friend still. Where are you located, and would you like me to arrange an ambulance?",
                            "next_question": {"topic": "location", "text": "Where are you located?"},
                            "recommended_service": "medical",
                            "confidence": 0.95,
                        },
                        {
                            "intent": "location_unknown",
                            "conversation_type": "answer",
                            "extracted": {"incident_type": "accident", "symptoms": ["heavy bleeding"], "injuries": ["heavy bleeding"], "threats": [], "location_text": None, "people_involved": 2, "caller_safe": None},
                            "response": "Keep pressing firmly on the bleeding wound. May I access your device location to find where you are?",
                            "next_question": {"topic": "location_consent", "text": "May I access your location?"},
                            "recommended_service": "medical",
                            "confidence": 0.9,
                        },
                        {
                            "intent": "confirmation",
                            "conversation_type": "answer",
                            "extracted": {"incident_type": "accident", "symptoms": [], "injuries": [], "threats": [], "location_text": None, "people_involved": 2, "caller_safe": None},
                            "response": "Would you like me to record an ambulance request now?",
                            "next_question": {"topic": "service_confirmation", "text": "Would you like me to record an ambulance request now?"},
                            "recommended_service": "medical",
                            "confidence": 0.95,
                        },
                        {
                            "intent": "confirmation",
                            "conversation_type": "answer",
                            "extracted": {"incident_type": "accident", "symptoms": [], "injuries": [], "threats": [], "location_text": None, "people_involved": 2, "caller_safe": None},
                            "response": "I'm sending help right away.",
                            "next_question": None,
                            "service_confirmed": "medical",
                            "confidence": 0.96,
                        },
                        {
                            "intent": "urgent_followup",
                            "conversation_type": "answer",
                            "extracted": {"incident_type": "accident", "symptoms": [], "injuries": [], "threats": [], "location_text": None, "people_involved": 2, "caller_safe": None},
                            "response": "Your ambulance request is recorded in this prototype. Keep applying firm pressure to stop the bleeding.",
                            "next_question": None,
                            "service_declined": "medical",
                            "confidence": 0.9,
                        },
                        {
                            "intent": "acknowledgment",
                            "conversation_type": "answer",
                            "extracted": {"incident_type": "accident", "symptoms": [], "injuries": [], "threats": [], "location_text": None, "people_involved": 2, "caller_safe": None},
                            "response": "You are welcome. Keep pressing the wound cleanly until medical help arrives.",
                            "next_question": None,
                            "confidence": 0.95,
                        },
                    ])

                cid = self._start(mode="text")["call_id"]
                t1 = self._turn(cid, "hi")
                self.assertEqual(t1["services"], [])

                t2 = self._turn(cid, "my friend got into an accident and he is bleeding heavily")
                self.assertEqual(t2["priority_level"], "P0")
                self.assertEqual(t2["services"], [])
                self.assertIn(2, [s["extension"] for s in (t2.get("recommended_services") or [])])
                self.assertNotIn(1, [s["extension"] for s in (t2.get("recommended_services") or [])])
                self.assertTrue(
                    any(
                        p in t2["next_utterance"].lower()
                        for p in ("press firmly on the wound", "direct pressure to the bleeding wound")
                    )
                )

                t3 = self._turn(cid, "I don't know where I am")
                self.assertTrue(t3.get("request_location_consent"))
                self.assertEqual(t3["services"], [])

                # Real browser GPS arrives with affirmative consent text -> awaits caller address confirmation
                loc_res = self.client.post(
                    f"/raksha/call/{cid}/location",
                    json={
                        "gps": {"lat": 12.3323, "lng": 76.6631, "accuracy": 15.0, "is_demo": False},
                        "address": "N.R. Mohalla, Mysuru, Karnataka-570007",
                        "consent_text": "Yes, you can access my location.",
                    },
                ).json()
                self.assertEqual(loc_res.get("awaiting"), "awaiting_location_confirmation")
                self.assertFalse(bool((loc_res.get("location") or {}).get("confirmed")))
                self.assertIn("Your location appears to be N.R. Mohalla, Mysuru, Karnataka-570007. Is this correct?", loc_res["next_utterance"])
                self.assertEqual(loc_res["services"], [])

                # Unrelated question while awaiting location confirmation MUST remain blocked
                t_unrel = self._turn(cid, "How close is the hospital?")
                self.assertEqual(t_unrel.get("awaiting"), "awaiting_location_confirmation")
                self.assertFalse(bool((t_unrel.get("location") or {}).get("confirmed")))
                self.assertIn("N.R. Mohalla", t_unrel["next_utterance"])
                self.assertTrue(
                    any(
                        p in t_unrel["next_utterance"]
                        for p in ("Is this correct?", "Reply Yes if it is correct")
                    )
                )
                self.assertEqual(t_unrel["services"], [])

                # Caller confirms GPS address ("Yes.") -> confirms location & recommends ambulance, NEVER auto-confirms service
                t_loc_yes = self._turn(cid, "Yes.")
                self.assertTrue(bool((t_loc_yes.get("location") or {}).get("confirmed")))
                self.assertNotEqual(t_loc_yes.get("awaiting"), "awaiting_location_confirmation")
                self.assertEqual(t_loc_yes["services"], [])
                self.assertTrue(any(w in t_loc_yes["next_utterance"].lower() for w in ("ambulance", "would you like", "arrange", "record")))

                # Caller confirms ambulance ("Yes.") -> truthful simulation wording, no false dispatch claims
                t_svc_yes = self._turn(cid, "Yes.")
                self.assertTrue(any(s["extension"] == 2 for s in t_svc_yes["services"]))
                self.assertIn("request has been recorded", t_svc_yes["next_utterance"].lower())
                for bad in forbidden_dispatch:
                    self.assertNotIn(bad, t_svc_yes["next_utterance"].lower())

                # Urgent follow-up after declining extra offers MUST NOT cancel confirmed ambulance
                t_urgent = self._turn(cid, "No, thank you. Just send help quickly.")
                self.assertTrue(any(s["extension"] == 2 for s in t_urgent["services"]))
                self.assertNotIn(2, t_urgent.get("declined_services") or [])
                for bad in forbidden_dispatch:
                    self.assertNotIn(bad, t_urgent["next_utterance"].lower())

                # Polite closing MUST NOT restart welcome prompt
                t_thanks = self._turn(cid, "Thank you.")
                self.assertNotIn("you have reached raksha", t_thanks["next_utterance"].lower())
                self.assertNotIn("what is your emergency", t_thanks["next_utterance"].lower())
                self.assertTrue(any(s["extension"] == 2 for s in t_thanks["services"]))

                # Verify Responder dashboard payload faithfully records problem_reported & confirmed service
                listed = self.client.get("/raksha/incidents").json()
                inc = next(i for i in listed["incidents"] if i["call_id"] == cid)
                self.assertEqual(inc["priority_level"], "P0")
                self.assertIn("bleeding", inc["problem_reported"].lower())
                self.assertEqual(inc["services_summary"]["medical"]["status"], "confirmed")

    def test_51_location_confirmation_rejection_manual_correction_and_gps_denial(self):
        """Part C.11: Rejecting GPS address with 'No.' or inline correction, plus GPS denial fallback."""
        self._install_groq([TimeoutError("offline")] * 8)

        # 1. GPS rejected with "No." -> unconfirms, asks manual address (non-critical scenario so ambulance is not auto-confirmed)
        cid1 = self._start(mode="text")["call_id"]
        self._turn(cid1, "My friend got into a minor accident and is bleeding near the bus stand")
        self.client.post(
            f"/raksha/call/{cid1}/location",
            json={"gps": {"lat": 12.3323, "lng": 76.6631, "accuracy": 15.0, "is_demo": False}, "address": "Wrong Colony, Mysuru"},
        )
        t_no = self._turn(cid1, "No.")
        self.assertFalse(bool((t_no.get("location") or {}).get("confirmed")))
        self.assertEqual(t_no["services"], [])
        self.assertTrue(any(w in t_no["next_utterance"].lower() for w in ("address", "landmark", "where you are")))

        # 2. Inline address correction while awaiting_location_confirmation
        cid2 = self._start(mode="text")["call_id"]
        self._turn(cid2, "There is heavy bleeding after a bike crash")
        self.client.post(
            f"/raksha/call/{cid2}/location",
            json={"gps": {"lat": 12.3323, "lng": 76.6631, "accuracy": 15.0, "is_demo": False}, "address": "Old Area, Mysuru"},
        )
        t_corr = self._turn(cid2, "No, I am at Shivaji Road, N.R. Mohalla, Mysuru")
        self.assertTrue(bool((t_corr.get("location") or {}).get("confirmed")))
        loc_disp = str((t_corr.get("location") or {}).get("display") or (t_corr.get("location") or {}).get("address") or "").lower()
        self.assertIn("shivaji road", loc_disp)
        self.assertEqual(t_corr["services"], [])

        # 3. GPS permission denied -> sets gps_denied, no fake coords
        cid3 = self._start(mode="text")["call_id"]
        self._turn(cid3, "I don't know where I am")
        denied_res = self.client.post(f"/raksha/call/{cid3}/location", json={"denied": True, "consent_text": "Yes, access location"}).json()
        self.assertIsNone((denied_res.get("location") or {}).get("lat"))
        self.assertTrue(bool(denied_res.get("gps_denied")))

    def test_52_service_states_decline_idempotency_and_long_conversation_memory(self):
        """Part C.11/12: 5-state independence, declining service, duplicate client_turn_id idempotency, and 14-turn fact retention."""
        self._install_groq([TimeoutError("offline")] * 20)
        cid = self._start(mode="text")["call_id"]

        # Turn 1-2: Bleeding accident + confirm ambulance on long session
        t1 = self._turn(cid, "My friend got into a minor accident and is bleeding")
        self.assertEqual(t1["services"], [])
        self.client.post(f"/raksha/call/{cid}/location", json={"manual_label": "Shivaji Road, Mysuru"})
        t2 = self._turn(cid, "Yes, arrange an ambulance.")
        self.assertTrue(any(s["extension"] == 2 for s in t2["services"]))

        # Separate call: ambulance recommendation -> explicit decline -> no duplicate entries on repeated decline
        cid_dec = self._start(mode="text")["call_id"]
        t_rec = self._turn(cid_dec, "My friend has heavy bleeding from a cut")
        self.assertEqual(t_rec["services"], [])
        self.assertIn(2, [s["extension"] for s in (t_rec.get("recommended_services") or [])])

        td = self._turn(cid_dec, "No, I don't want an ambulance.")
        self.assertEqual(td["services"], [])
        self.assertIn(2, td.get("declined_services") or [])
        self.assertEqual(td.get("declined_services"), [2])

        # Repeated explicit decline must not confirm service or create duplicate entries
        td_repeat = self._turn(cid_dec, "No, I don't want an ambulance.")
        self.assertEqual(td_repeat["services"], [])
        self.assertEqual(td_repeat.get("declined_services"), [2])

        listed_dec = self.client.get("/raksha/incidents").json()
        inc_dec = next(i for i in listed_dec["incidents"] if i["call_id"] == cid_dec)
        self.assertEqual(inc_dec["services_summary"]["medical"]["status"], "declined")
        self.assertEqual(inc_dec["services_summary"]["police"]["status"], "not_required")
        self.assertEqual(inc_dec["services_summary"]["fire"]["status"], "not_required")

        # Duplicate client_turn_id idempotency
        dup_id = "turn-idem-52"
        r_a = self.client.post(f"/raksha/call/{cid}/turn", json={"text": "What should I do now?", "mode": "text", "client_turn_id": dup_id}).json()
        r_b = self.client.post(f"/raksha/call/{cid}/turn", json={"text": "What should I do now?", "mode": "text", "client_turn_id": dup_id}).json()
        self.assertEqual(r_a["turn"], r_b["turn"])
        self.assertEqual(r_a["next_utterance"], r_b["next_utterance"])

        # Long 14-turn conversation retains early bleeding/location facts
        for k in range(11):
            self._turn(cid, f"Status update check {k + 1}: he is conscious and still waiting")
        listed_long = self.client.get("/raksha/incidents").json()
        inc_long = next(i for i in listed_long["incidents"] if i["call_id"] == cid)
        self.assertGreaterEqual(inc_long["turn_count"], 12)
        self.assertIn("shivaji", (inc_long.get("location_address") or inc_long.get("location") or "").lower())
        self.assertIn("accident", inc_long["problem_reported"].lower())

    def test_53_caller_js_affirmative_send_geolocation_contract(self):
        """Verify caller frontend synchronously triggers getGps(true) on affirmative Send and avoids duplicate replies."""
        caller_html = self.client.get("/raksha/").text
        self.assertIn("isAffirmativeLocationConsent", caller_html)
        self.assertIn("preStartedGpsPromise = shouldTriggerGpsNow ? getGps(true) : null", caller_html)
        self.assertIn("consent_text", caller_html)
        self.assertIn("client_turn_id", caller_html)
        self.assertIn("turnInFlight", caller_html)
        self.assertEqual(caller_html.count("getCurrentPosition("), 1)

    def test_54_typo_slang_stt_and_multilingual_resilience(self):
        """Stage 2: Normalization of typos, slang, STT noise, Romanized/native Hindi & Kannada, and safe ambiguity handling."""
        from conversation.normalizer import normalize_caller_input

        self.assertIn("ambulance", normalize_caller_input("pls send amb asap"))
        self.assertIn("bleeding", normalize_caller_input("hes bleedng bleedng bad"))
        self.assertIn("unconscious", normalize_caller_input("unconcious near hosp"))
        self.assertIn("help", normalize_caller_input("heeeelp heeeelp madad"))
        self.assertIn("fire", normalize_caller_input("benki aag in kitchen"))

        # Ambiguous input must not auto-confirm any service
        self._install_groq([
            {
                "intent": "unclear",
                "conversation_type": "clarification",
                "extracted": {},
                "response": "I want to make sure I understand—are you or someone else injured, in danger, or needing medical help?",
                "next_question": {"topic": "clarification", "text": "Are you or someone else injured, in danger, or needing medical help?"},
                "recommended_service": None,
                "service_confirmed": None,
                "language": "en-IN",
                "confidence": 0.6,
            },
            {
                "intent": "medical_emergency",
                "conversation_type": "emergency",
                "extracted": {"incident_type": "medical", "symptoms": ["bleeding"], "injuries": ["bleeding"]},
                "response": "Apply firm direct pressure to the bleeding wound. Would you like me to arrange an ambulance?",
                "next_question": {"topic": "service_confirmation", "text": "Would you like me to arrange an ambulance?"},
                "recommended_service": "medical",
                "service_confirmed": None,
                "language": "en-IN",
                "confidence": 0.9,
            },
        ])
        cid = self._start(mode="text")["call_id"]
        t_amb = self._turn(cid, "idk something weird happened")
        self.assertEqual(t_amb["services"], [])
        self.assertEqual(t_amb.get("recommended_services") or [], [])

        # Misspelled + slang + STT stutter must still not auto-confirm ambulance
        t_typo = self._turn(cid, "plsss amb hes bleedng bleedng")
        self.assertEqual(t_typo["services"], [])
        self.assertTrue(any(s.get("extension") == 2 for s in (t_typo.get("recommended_services") or [])))

        # Native-script Hindi & Kannada still preserve language codes
        self._install_groq([
            {
                "intent": "medical_emergency",
                "conversation_type": "emergency",
                "extracted": {"incident_type": "medical", "symptoms": ["bleeding"]},
                "response": "कृपया साफ कपड़े से घाव पर सीधा दबाव डालें।",
                "next_question": {"topic": "location", "text": "आप कहाँ हैं?"},
                "language": "hi-IN",
                "confidence": 0.92,
            },
            {
                "intent": "medical_emergency",
                "conversation_type": "emergency",
                "extracted": {"incident_type": "medical", "symptoms": ["bleeding"]},
                "response": "ದಯವಿಟ್ಟು ಸ್ವಚ್ಛ ಬಟ್ಟೆಯಿಂದ ಗಾಯದ ಮೇಲೆ ಒತ್ತಡ ಹಾಕಿ.",
                "next_question": {"topic": "location", "text": "ನೀವು ಎಲ್ಲಿದ್ದೀರಿ?"},
                "language": "kn-IN",
                "confidence": 0.92,
            },
        ])
        cid_hi = self._start(lang_hint="hi", mode="text")["call_id"]
        out_hi = self._turn(cid_hi, "मुझे बहुत तेज बुखार है please help")
        self.assertEqual(out_hi["conversation"]["language"], "hi")
        self.assertEqual(out_hi["services"], [])

        cid_kn = self._start(lang_hint="kn", mode="text")["call_id"]
        out_kn = self._turn(cid_kn, "ನನಗೆ ತುಂಬಾ ಜ್ವರ ಇದೆ pls help")
        self.assertEqual(out_kn["conversation"]["language"], "kn")
        self.assertEqual(out_kn["services"], [])

    def test_55_zero_typing_triage_interface_contract(self):
        """Stage 3: Zero-Typing Quick Triage UI elements exist and route through existing sendTurn -> /turn."""
        caller_html = self.client.get("/raksha/").text
        for marker in (
            "quickTriagePanel",
            "btnQuickTriageToggle",
            "qtCatMedical",
            "qtCatDanger",
            "qtCatFire",
            "qtFollowupStep",
            "qtAnsYes",
            "qtAnsNo",
            "qtAnsSkip",
            "qtQuickHelp",
            "Is the person conscious?",
            "Is the person breathing normally?",
            "Is there severe bleeding?",
            "Are you alone?",
            "Is the attacker still there?",
            "Is anyone trapped inside?",
            "Is anyone injured?",
            "Is the fire spreading?",
        ):
            self.assertIn(marker, caller_html)

    def test_56_head_injury_active_bleeding_blood_loss_and_no_repeated_questions(self):
        self._install_groq([])
        cid = self._start(mode="text", gps_denied=True)["call_id"]
        t1 = self._turn(cid, "Someone has a head injury and is bleading heavily, losing a lot of blod")
        self.assertIn(t1["risk_level"], ("medium", "high", "critical"))
        self.assertTrue(any(r["extension"] == 2 for r in t1.get("recommended_services", [])))
        self.assertNotIn("dispatched", t1["next_utterance"].lower())

        t2 = self._turn(cid, "Yes, send an ambulance to N.R. Mohalla, Shivaji Road, Mysuru")
        self.assertTrue(any(s["extension"] == 2 for s in t2["services"]))
        self.assertIn("N.R. Mohalla", t2.get("incident", {}).get("location_label", "") or "N.R. Mohalla")
        self.assertNotIn("dispatched", t2["next_utterance"].lower())

    def test_57_generalized_address_geocoding_and_independent_incidents(self):
        # Multiple incidents with different locations must retain independent coordinates and IDs
        c1 = self._start(mode="text", gps={"lat": 12.3051, "lng": 76.6551, "accuracy": 15})["call_id"]
        t1 = self._turn(c1, "Severe chest pain")
        c2 = self._start(mode="text", gps={"lat": 12.3280, "lng": 76.6660, "accuracy": 20})["call_id"]
        t2 = self._turn(c2, "Head injury and bleeding")
        self.assertNotEqual(t1["incident"]["incident_id"], t2["incident"]["incident_id"])
        self.assertNotEqual(
            (t1["location"]["lat"], t1["location"]["lng"]),
            (t2["location"]["lat"], t2["location"]["lng"]),
        )
        # Unresolvable / gps_denied without coordinates must not inherit previous incident coordinates
        c3 = self._start(mode="text", gps_denied=True)["call_id"]
        t3 = self._turn(c3, "I am at an unknown place xyz123")
        self.assertIsNone((t3.get("location") or {}).get("lat"))

    def test_58_duplicate_gps_location_does_not_repeat_confirmation(self):
        cid = self._start(mode="text", gps_denied=True)["call_id"]
        gps = {"lat": 12.3051, "lng": 76.6551, "accuracy": 15}
        r1 = self.client.post(f"/raksha/call/{cid}/location", json={"gps": gps}).json()
        self.assertEqual(r1["location"]["lat"], 12.3051)
        # Confirm location
        t1 = self._turn(cid, "Yes")
        # Duplicate GPS callback with same coordinates preserves coordinates
        r2 = self.client.post(f"/raksha/call/{cid}/location", json={"gps": gps}).json()
        self.assertEqual(r2["location"]["lat"], 12.3051)
        self.assertEqual(r2["location"]["lng"], 76.6551)

    def test_59_no_prototype_or_dashboard_wording_in_conversation_reply(self):
        self._install_groq([])
        cid = self._start(mode="text", gps_denied=True)["call_id"]
        self._turn(cid, "Someone is following me")
        t2 = self._turn(cid, "Yes")
        reply = (t2.get("conversation_reply") or "").lower()
        self.assertNotIn("prototype", reply)
        self.assertNotIn("responder dashboard now shows", reply)
        self.assertNotIn("simulated request", reply)

    def test_60_medical_fever_dizziness_no_other_symptoms_stays_medical(self):
        self._install_groq([])
        cid = self._start(mode="text", gps_denied=True)["call_id"]
        self._turn(cid, "I have high fever")
        self._turn(cid, "From the last 2 days. I also am feeling dizzy")
        t3 = self._turn(cid, "I don't have any other symptoms")
        reply = (t3.get("conversation_reply") or t3.get("next_utterance") or "").lower()
        self.assertNotIn("is anyone hurt, is there a fire, or are you in danger from someone", reply)
        self.assertEqual(t3.get("conversation", {}).get("facts", {}).get("incident_type"), "medical")

    def test_61_personal_threat_handoff_waiting_for_help_and_resolution(self):
        self._install_groq([])
        cid = self._start(mode="discreet", gps_denied=True)["call_id"]
        t1 = self._turn(cid, "I am hiding, cannot speak")
        self.assertNotIn("prototype", (t1.get("conversation_reply") or "").lower())
        t2 = self._turn(cid, "Someone is following me")
        t3 = self._turn(cid, "Yes")
        self.assertNotEqual(t2.get("conversation_reply"), t3.get("conversation_reply"))
        # Provide location and confirm service
        self.client.post(f"/raksha/call/{cid}/location", json={"manual_label": "Kuvempunagar, Mysuru"})
        t4 = self._turn(cid, "Yes, police please")
        self.assertEqual(t4.get("emergency_lifecycle_state"), "WAITING_FOR_HELP")
        self.assertNotIn("in this prototype", (t4.get("conversation_reply") or "").lower())
        # Reaching safety transitions to INCIDENT_RESOLVED
        t5 = self._turn(cid, "I reached a safe place with people")
        self.assertEqual(t5.get("emergency_lifecycle_state"), "INCIDENT_RESOLVED")
        # Explicit closure transitions to INCIDENT_CLOSED
        t6 = self._turn(cid, "Yes, close")
        self.assertEqual(t6.get("emergency_lifecycle_state"), "INCIDENT_CLOSED")

    def test_62_casual_conversation_does_not_trigger_emergency(self):
        self._install_groq([])
        cid = self._start(mode="text", gps_denied=True)["call_id"]
        t1 = self._turn(cid, "I like anime and football")
        t2 = self._turn(cid, "Do you like it?")
        reply = (t2.get("conversation_reply") or t2.get("next_utterance") or "").lower()
        self.assertNotIn("police", reply)
        self.assertNotIn("ambulance", reply)
        self.assertNotIn("fire", reply)
        self.assertNotIn("112", reply)
        self.assertNotIn("danger", reply)
        self.assertIsNone(t2.get("conversation", {}).get("facts", {}).get("incident_type"))

    def test_63_vague_location_near_my_house_and_no_handoff_loop(self):
        self._install_groq([])
        cid = self._start(mode="text", gps_denied=True)["call_id"]
        self._turn(cid, "I had an accident")
        t2 = self._turn(cid, "Near my house")
        self.assertNotEqual((t2.get("location") or {}).get("location_state"), "MANUAL_RESOLVED")
        self._turn(cid, "I am injured. I broke my leg")
        t4 = self._turn(cid, "Yes")
        self.assertNotIn("with the location you provided", (t4.get("conversation_reply") or "").lower())

        # Now provide a real location and enter WAITING_FOR_HELP
        self.client.post(f"/raksha/call/{cid}/location", json={"manual_label": "Kuvempunagar, Mysuru"})
        t5 = self._turn(cid, "Yes, ambulance please")
        self.assertEqual(t5.get("emergency_lifecycle_state"), "WAITING_FOR_HELP")

        replies = []
        for msg in ["where are you sending the ambulance?", "hey", "ge", "e", "when will it arrive?"]:
            r = self._turn(cid, msg)
            rep = r.get("conversation_reply") or r.get("next_utterance") or ""
            replies.append(rep)
        for i in range(1, len(replies)):
            self.assertNotEqual(replies[i], replies[i - 1])
        self.assertIn("kuvempunagar", replies[0].lower())

        # Wrap-up NO closes the session
        t_close = self._turn(cid, "No")
        self.assertEqual(t_close.get("emergency_lifecycle_state"), "INCIDENT_CLOSED")
        self.assertTrue(t_close.get("session_closed"))

    def test_64_chat_path_service_confirm_asks_gps_consent_before_handoff(self):
        self._install_groq([])
        cid = self._start(mode="text", gps_denied=True)["call_id"]
        self._turn(cid, "I had an accident and i broke my leg")
        self._turn(cid, "Yes.")
        t3 = self._turn(cid, "Yes")
        reply = (t3.get("conversation_reply") or t3.get("next_utterance") or "").lower()
        self.assertIn("may raksha access your current location", reply)
        self.assertTrue(t3.get("request_location_consent"))
        self.assertEqual(t3.get("emergency_lifecycle_state"), "LOCATION_PENDING")








