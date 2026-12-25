"""Deterministic conversation-flow tests: no LLM, real API endpoints, state-driven replies.

The LLM is disabled (RAKSHA_LLM_URL blank) so every reply here comes from the dialogue layer,
the reply bank, and the safety rules. These tests fail if a reply loops, leaks banned wording,
switches script for a Roman-script caller, or ignores the caller's question.
"""

from __future__ import annotations

import os
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["RAKSHA_LLM_URL"] = " "

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import raksha_app as app_mod  # noqa: E402
from conversation.dialogue import classify_short_reply, is_gibberish  # noqa: E402

BANNED = re.compile(r"simulat|\[sim\]|prototype|dispatch", re.I)
DEVANAGARI = re.compile(r"[ऀ-ॿ]")
GPS = {"lat": 12.9716, "lng": 77.5946, "accuracy": 12.0}


class ConversationFlowTests(unittest.TestCase):
    def setUp(self):
        app_mod.set_mongo_store(None)
        app_mod._sessions.clear()
        app_mod._llm_health_cache.clear()
        app_mod.set_evon_conversation_client(None)
        app = FastAPI()
        app.include_router(app_mod.router)
        self.client = TestClient(app)

    def tearDown(self):
        app_mod._sessions.clear()

    def _start(self):
        r = self.client.post("/raksha/call/start", json={"mode": "text"})
        self.assertEqual(r.status_code, 200)
        return r.json()["call_id"]

    def _say(self, cid, text):
        r = self.client.post(f"/raksha/call/{cid}/turn", json={"text": text, "mode": "text"})
        self.assertEqual(r.status_code, 200, f"turn {text!r} returned {r.status_code}: {r.text[:200]}")
        d = r.json()
        return d.get("next_utterance") or "", d

    def _allow(self, cid):
        r = self.client.post(f"/raksha/call/{cid}/location", json={"gps": GPS})
        self.assertEqual(r.status_code, 200)
        return r.json()

    def _broken_arm_to_service(self, cid):
        self._say(cid, "I had an accident and broke my arm")
        self._say(cid, "Yes")  # scene check answered
        self._say(cid, "Yes")  # service confirmed

    # ---- classifiers -------------------------------------------------------------------------

    def test_short_reply_classifier_handles_romanized_yes_no(self):
        for text in ("haan", "theek hai", "thik hai", "sahi hai", "houdu", "ok", "Yes"):
            self.assertEqual(classify_short_reply(text), "yes", text)
        for text in ("nahi", "galat hai", "illa", "No"):
            self.assertEqual(classify_short_reply(text), "no", text)
        self.assertIsNone(classify_short_reply("ghar ke bahar koi nahi hai"))

    def test_gibberish_detector_flags_mash_but_not_words(self):
        self.assertTrue(is_gibberish("asdkjh qwe"))
        self.assertTrue(is_gibberish("qwerty zxcvb"))
        for text in ("hello", "Mujhe darr lag raha hai", "ok", "kya police aayegi", "नमस्ते", "ಹೌದು", "thank you"):
            self.assertFalse(is_gibberish(text), text)

    # ---- location: a shared location completes the request and is never asked for again --------

    def test_shared_location_completes_the_request_and_is_not_asked_again(self):
        cid = self._start()
        self._broken_arm_to_service(cid)
        self.assertIn("is recorded in Raksha", self._allow(cid)["next_utterance"])
        for text in ("Yes", "ghar ke bahar koi nahi hai", "Yes, send help now"):
            reply, _ = self._say(cid, text)
            self.assertTrue(reply, text)
            self.assertNotIn("access your current location", reply)
            self.assertNotIn("without a precise location", reply)

    def test_location_already_known_is_used_when_the_service_is_confirmed(self):
        cid = self._start()
        self._allow(cid)
        self._say(cid, "There has been a road accident and a man is bleeding heavily")
        reply, d = self._say(cid, "yes")
        self.assertIn("recorded with the location you provided", reply)
        self.assertFalse(d.get("request_location_consent"))

    # ---- safety regressions ------------------------------------------------------------------

    def test_first_aid_is_not_replaced_by_the_location_question(self):
        cid = self._start()
        reply, d = self._say(cid, "Please send an ambulance, my father collapsed and is not breathing")
        self.assertIn("flat on their back", reply)
        self.assertIn("flat on their back", d["conversation_reply"])
        self.assertIn("location", reply.lower())

    def test_intruder_guidance_is_not_replaced_by_the_location_question(self):
        reply, _ = self._say(self._start(), "call police there is an intruder in my house")
        self.assertIn("Do not approach or confront the intruder", reply)

    def test_emergency_report_is_never_saved_as_the_address(self):
        cid = self._start()
        self._allow(cid)
        reply, d = self._say(cid, "There has been a road accident and a man is bleeding heavily")
        self.assertIn("Press firmly on the wound", reply)
        self.assertEqual(d["location"]["lat"], GPS["lat"])
        self.assertNotIn("road accident", d["location"]["label"])

    def test_arrival_question_is_never_saved_as_the_address(self):
        cid = self._start()
        self._say(cid, "Please send an ambulance, my father collapsed and is not breathing")
        reply, d = self._say(cid, "How long until the ambulance arrives?")
        self.assertIn("cannot give arrival times", reply)
        self.assertNotIn("How long", str(d["location"].get("label")))

    def test_message_after_goodbye_is_answered(self):
        cid = self._start()
        self._broken_arm_to_service(cid)
        self._allow(cid)
        self.assertTrue(self._say(cid, "bye")[1]["ended"])
        reply, d = self._say(cid, "I am still bleeding")
        self.assertTrue(reply.strip())
        self.assertFalse(d["ended"])

    def test_plea_with_thanks_does_not_end_the_call(self):
        cid = self._start()
        self._broken_arm_to_service(cid)
        self._allow(cid)
        self.assertFalse(self._say(cid, "No, thank you. Just send help quickly.")[1]["ended"])

    def test_every_reply_template_has_text_and_claims_no_real_help(self):
        from conversation.replies import BANK
        for key, table in BANK.items():
            for style, text in table.items():
                self.assertTrue(text.strip(), f"{key}[{style}] is empty")
                self.assertEqual(app_mod.speech_violations(text), [], f"{key}[{style}]")

    # ---- step 2: Kya police aayegi? answered from state, no ETA ------------------------------

    def test_police_arrival_question_answered_from_state_without_eta(self):
        cid = self._start()
        self._say(cid, "Mere ghar me koi hai. Mujhe darr lag raha hai")
        reply, _ = self._say(cid, "Kya police aayegi?")
        self.assertIn("police", reply.lower())
        self.assertNotIn("minute", reply.lower())
        self.assertNotRegex(reply, r"\b\d+\s*(?:min|mins|minutes)\b")
        self.assertFalse(DEVANAGARI.search(reply))
        self.assertNotIn("anyone hurt", reply.lower())  # not the generic triage question

    def test_status_after_recorded_request_points_to_notice_and_gives_no_eta(self):
        cid = self._start()
        self._broken_arm_to_service(cid)
        self._allow(cid)
        reply, _ = self._say(cid, "How long will it take?")
        self.assertIn("emergency notice on your screen", reply)  # numbers stay in the page notice
        self.assertIn("cannot give an arrival time", reply.lower())

    # ---- step 2: acknowledgements never repeat the pending prompt verbatim -------------------

    def test_acknowledgement_answers_briefly_then_does_not_repeat_pending_prompt(self):
        cid = self._start()
        self._broken_arm_to_service(cid)
        self._allow(cid)
        first, _ = self._say(cid, "thik hai, shukriya")
        second, _ = self._say(cid, "thik hai, shukriya")
        self.assertNotEqual(first, second)
        self.assertNotEqual(second.strip(), first.strip())
        self.assertFalse(DEVANAGARI.search(first + second))

    # ---- step 2: gibberish handling ----------------------------------------------------------

    def test_gibberish_gets_clarification_not_a_triage_question(self):
        cid = self._start()
        reply, _ = self._say(cid, "asdkjh qwe")
        self.assertIn("did not understand", reply.lower())
        self.assertNotIn("anyone hurt", reply.lower())

    # ---- step 2: language lock ---------------------------------------------------------------

    def test_roman_hinglish_caller_never_gets_devanagari(self):
        cid = self._start()
        for text in (
            "Mere ghar me koi hai. Mujhe darr lag raha hai",
            "haan",
            "haan",
            "ghar ke bahar koi nahi hai",
            "Kya police aayegi?",
            "thik hai, shukriya",
        ):
            reply, _ = self._say(cid, text)
            self.assertFalse(DEVANAGARI.search(reply), f"{text!r} -> {reply!r}")

    # ---- step 2: banned wording -------------------------------------------------------------

    def test_caller_replies_never_contain_banned_wording(self):
        cid = self._start()
        self._broken_arm_to_service(cid)
        self._allow(cid)
        for text in ("Where is the ambulance?", "How long will it take?", "hello", "thank you", "asdkjh qwe"):
            reply, _ = self._say(cid, text)
            self.assertIsNone(BANNED.search(reply), f"{text!r} -> {reply!r}")

    # ---- no loops over a long support run ---------------------------------------------------

    def test_forty_support_messages_no_errors_no_identical_consecutive_replies(self):
        cid = self._start()
        self._broken_arm_to_service(cid)
        self._allow(cid)
        messages = [
            "first aid for bleeding", "where is the ambulance", "how long", "asdkjh qwe", "hello",
            "same message", "same message", "same message", "same message", "same message",
            "kya police aayegi", "thik hai, shukriya", "haan", "nahi", "ok", "thank you",
            "I am still bleeding", "is it bad", "mere ghar me koi hai", "bahar koi nahi",
            "what do I do now", "help", "hindi please", "namaste", "ಸಹಾಯ ಬೇಕು", "yes", "no",
            "ok thanks", "where is police", "status please", "any update", "hmm", "...",
            "I am safe now", "anything else", "yes", "no", "kab aayega", "ok", "bye",
        ]
        replies = []
        for text in messages:
            reply, d = self._say(cid, text)
            self.assertEqual(d.get("error"), None)
            replies.append(reply.strip())
        for a, b in zip(replies, replies[1:]):
            self.assertNotEqual(a, b, f"identical consecutive replies: {a!r}")
        self.assertEqual(len(replies), len(messages))


if __name__ == "__main__":
    unittest.main()
