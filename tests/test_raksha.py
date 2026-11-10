"""Raksha tests. Run from repo root:  python3 -m unittest tests.test_raksha -v   (pytest also works)."""
import io
import json
import os
import socket
import struct
import sys
import unittest
import wave
from unittest.mock import MagicMock, patch

# Windows sandbox compatibility shim: asyncio.ProactorEventLoop uses socket.socketpair()
# which attempts a loopback TCP connection blocked in strict process sandboxes.
# Fall back to Windows anonymous named pipes when loopback socketpair is blocked.
if sys.platform == "win32":
    # In the Windows sandbox, socket.socketpair() loopback TCP can block,
    # so we provide a fast named-pipe socketpair implementation using asyncio.windows_utils.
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

from pathlib import Path as _Path
_REPO_ROOT = str(_Path(__file__).resolve().parent.parent)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from plugins.raksha import llm
from plugins.raksha import location as geo
from plugins.raksha import routes
from plugins.raksha import scripts
from plugins.raksha import speech
from plugins.raksha import triage
from plugins.raksha.engine import CallSession

MYSURU_GPS = {"lat": 12.3071, "lng": 76.6540, "accuracy": 18}  # near Mysore Palace, high confidence
EMERGENCY_NUMBERS = ("112", "108", "100", "101", "911")


def call(**kw):
    kw.setdefault("use_llm", False)
    return CallSession(**kw)


def exts(out):
    return [s["extension"] for s in out["services"]]


def en(key, **fmt):
    return scripts.line(key, "en", **fmt)


def make_wav_bytes(duration_sec: float = 0.5, sample_rate: int = 16000, channels: int = 1, sampwidth: int = 2) -> bytes:
    """Generate valid in-memory PCM WAV bytes for unit testing."""
    num_frames = max(1, int(duration_sec * sample_rate))
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(sampwidth)
        wf.setframerate(sample_rate)
        frame = struct.pack("<h", 500) * channels if sampwidth == 2 else b"\x80" * (channels * sampwidth)
        wf.writeframes(frame * num_frames)
    return buf.getvalue()


class DemoScenarios(unittest.TestCase):
    """Section 12: the six demo scenarios."""

    def test_1_road_accident_hospital_then_police(self):
        s = call(gps=MYSURU_GPS)
        out = s.handle_turn("There's been a road accident, a man is badly injured and bleeding")
        self.assertEqual(exts(out), [2, 1])
        self.assertEqual(out["services"][0]["priority"], 1)
        u = out["next_utterance"]
        self.assertLess(u.index(en("connect_2")), u.index(en("also_1")))
        self.assertIn(scripts.FIRST_AID["bleeding"]["en"][0], u)  # scripted line, verbatim
        self.assertEqual(out["situation"], "multiple_services")
        self.assertEqual(out["risk_level"], "critical")
        self.assertEqual(out["location"]["source"], "gps")
        self.assertEqual(out["location"]["confidence"], "high")
        self.assertTrue(out["location"]["nearest_station"].startswith("Demo Hospital"))
        # caller acknowledges -> next scripted first-aid line
        out = s.handle_turn("okay I'm doing it")
        self.assertIn(scripts.FIRST_AID["bleeding"]["en"][1], out["next_utterance"])

    def test_2_house_fire(self):
        s = call(gps=MYSURU_GPS)
        out = s.handle_turn("My house is on fire!")
        self.assertEqual(exts(out), [3])
        self.assertIn(en("connect_3"), out["next_utterance"])
        self.assertIn(en("fire_out"), out["next_utterance"])
        self.assertEqual(out["situation"], "clear_single_emergency")
        self.assertTrue(out["location"]["nearest_station"].startswith("Demo Fire Station"))

    def test_3_whispered_following_police_and_safe_place(self):
        s = call(gps=MYSURU_GPS)
        out = s.handle_turn("someone is following me", whisper=True)
        self.assertEqual(exts(out), [1])
        self.assertIn("chased", out["flags"])
        self.assertEqual(out["caller_tone"], "whispering")
        self.assertEqual(out["situation"], "being_followed")
        self.assertEqual(out["risk_level"], "critical")
        u = out["next_utterance"]
        self.assertTrue(u.startswith(en("connect_1")))  # police first, then guidance
        self.assertIn(en("safe_place"), u)
        self.assertIn("The nearest busy place I know is", u)
        self.assertIn(en("yesno_safe_place"), u)  # whispering -> yes/no only
        for q in (en("ask_landmark"), en("ask_area"), en("keep_talking")):
            self.assertNotIn(q, u)
        out = s.handle_turn("no", whisper=True)
        self.assertEqual(out["next_utterance"], en("keep_moving"))
        out = s.handle_turn("yes", whisper=True)
        self.assertIn(en("arrived_safe"), out["next_utterance"])

    def test_4_vague_call_one_question_then_route(self):
        s = call(gps=MYSURU_GPS)
        out = s.handle_turn("something's wrong, please help")
        self.assertEqual(out["services"], [])
        self.assertEqual(out["next_utterance"], en("triage_question"))
        self.assertEqual(out["situation"], "unclear")
        out = s.handle_turn("my father collapsed and he is not breathing")
        self.assertEqual(exts(out), [2])
        self.assertIn(scripts.FIRST_AID["cpr"]["en"][0], out["next_utterance"])
        self.assertEqual(out["situation"], "medical_instructions")

    def test_5_gps_denied_landmark_fallback(self):
        s = call(gps_denied=True)
        self.assertNotIn(en("using_location"), s.greeting()["next_utterance"])
        out = s.handle_turn("there's a fire in my kitchen")
        self.assertEqual(exts(out), [3])  # routed before location is known
        self.assertEqual(out["location"]["source"], "unknown")
        out = s.handle_turn("okay we are outside now")
        self.assertEqual(out["next_utterance"], en("ask_landmark"))
        out = s.handle_turn("I can see Devaraja Market")
        self.assertEqual(out["next_utterance"], en("confirm_location", place="Devaraja Market"))
        out = s.handle_turn("yes")
        loc = out["location"]
        self.assertEqual((loc["source"], loc["confidence"], loc["confirmed"]), ("landmark", "medium", True))
        self.assertTrue(loc["nearest_station"].startswith("Demo Fire Station"))
        self.assertEqual(out["next_utterance"], en("location_ok"))

    def test_5b_gps_denied_location_never_found_still_routed(self):
        s = call(gps_denied=True)
        out = s.handle_turn("my neighbour is unconscious")
        self.assertEqual(exts(out), [2])  # routed first ...
        self.assertTrue(out["next_utterance"].endswith(en("ask_landmark")))  # ... then refine location
        out = s.handle_turn("I don't know")
        self.assertEqual(out["next_utterance"], en("ask_area"))
        out = s.handle_turn("no idea")
        self.assertIn("location_unknown", out["flags"])
        self.assertEqual(out["location"]["display"], "Location unknown - dispatcher to confirm")
        self.assertEqual(exts(out), [2])

    def test_6_cannot_speak_keypad(self):
        s = call(gps=MYSURU_GPS)
        out = s.handle_turn("")
        self.assertEqual(out["next_utterance"], en("need_help_keypad"))
        self.assertEqual(out["caller_tone"], "silent")
        out = s.handle_turn(dtmf="2")
        self.assertEqual(exts(out), [2])
        self.assertIn(en("connect_2"), out["next_utterance"])
        self.assertIn("keypad", out["flags"])

    def test_6b_no_response_routes_police_silent_call(self):
        s = call(gps=MYSURU_GPS)
        s.handle_turn("")
        out = s.handle_turn("")
        self.assertEqual(exts(out), [1])
        self.assertIn("silent_call", out["flags"])
        self.assertIn("callback_flagged", out["flags"])
        self.assertEqual(out["situation"], "silent_caller")
        out = s.handle_turn("")
        self.assertFalse(out["ended"])  # never hangs up


class Situations(unittest.TestCase):
    def test_multiple_services_fire_with_injured(self):
        out = call(gps=MYSURU_GPS).handle_turn("fire in the building and two people are injured")
        self.assertEqual(exts(out), [3, 2])

    def test_assault_with_injury_police_first(self):
        out = call(gps=MYSURU_GPS).handle_turn("a man attacked me with a knife and I'm bleeding")
        self.assertEqual(exts(out), [1, 2])

    def test_mid_call_change_adds_service(self):
        s = call(gps=MYSURU_GPS)
        s.handle_turn("there is a fire in the shop")
        out = s.handle_turn("someone is hurt, he has burns")
        self.assertEqual(exts(out), [3, 2])
        self.assertEqual(out["situation"], "changed_mid_call")
        self.assertIn(en("also_2"), out["next_utterance"])

    def test_mental_health_goes_to_human_not_keyword_routing(self):
        s = call(gps=MYSURU_GPS)
        out = s.handle_turn("I don't want to live anymore, I want to hurt myself")
        self.assertTrue(out["needs_human"])
        self.assertEqual(out["situation"], "mental_health_crisis")
        self.assertEqual(out["services"], [])  # "hurt myself" is not read as an injury
        self.assertTrue(out["next_utterance"].startswith(en("mh_1")))
        out = s.handle_turn("I already took pills")
        self.assertEqual(exts(out), [2])
        self.assertEqual(out["situation"], "mental_health_crisis")

    def test_third_party_asks_incident_location_even_with_gps(self):
        s = call(gps=MYSURU_GPS)
        out = s.handle_turn("I can see a car accident on the road, people are injured")
        self.assertIn("third_party", out["flags"])
        self.assertEqual(out["next_utterance"].split(". ")[-1].strip(), en("ask_incident_location").split(". ")[-1])
        self.assertEqual(out["location"]["confidence"], "low")
        out = s.handle_turn("near the railway station")
        self.assertEqual(out["next_utterance"], en("confirm_incident_location", place="Mysuru Railway Station"))
        self.assertEqual(out["location"]["source"], "landmark")
        self.assertEqual(out["location"]["for"], "incident")

    def test_prank_then_redirect(self):
        s = call(gps=MYSURU_GPS)
        out = s.handle_turn("haha just testing you")
        self.assertEqual(out["next_utterance"], en("prank_check"))
        out = s.handle_turn("no")
        self.assertEqual(out["next_utterance"], en("non_emergency"))
        self.assertEqual(out["risk_level"], "low")
        out = s.handle_turn("wait, there is smoke coming from the kitchen")  # still ready for a real emergency
        self.assertEqual(exts(out), [3])

    def test_non_emergency_noise(self):
        out = call(gps=MYSURU_GPS).handle_turn("my neighbours are playing loud music, noise complaint")
        self.assertEqual(out["situation"], "non_emergency")
        self.assertEqual(out["services"], [])

    def test_cancel_confirms_once(self):
        s = call(gps=MYSURU_GPS)
        s.handle_turn("someone stole my bag")
        out = s.handle_turn("sorry, it's fine now")
        self.assertEqual(out["next_utterance"], en("cancel_check"))
        out = s.handle_turn("I'm not sure")
        self.assertEqual(out["next_utterance"], en("cancel_unsure"))
        self.assertIn("cancel_unconfirmed", out["flags"])
        self.assertFalse(out["ended"])

    def test_low_stt_confidence_repeat_then_safer_route(self):
        s = call(gps=MYSURU_GPS)
        out = s.handle_turn("mmh the uh", stt_confidence=0.2)
        self.assertEqual(out["next_utterance"], en("repeat_once"))
        out = s.handle_turn("uh hm", stt_confidence=0.2)
        self.assertEqual(exts(out), [1])
        self.assertTrue(out["needs_human"])

    def test_panicked_two_failed_tries_routes(self):
        s = call(gps=MYSURU_GPS)
        out = s.handle_turn("please please hurry!!")
        self.assertEqual(out["caller_tone"], "panicked")
        self.assertTrue(out["next_utterance"].startswith(en("calm")))
        s.handle_turn("oh god oh god")
        out = s.handle_turn("I can't, please!!")
        self.assertEqual(exts(out), [1])
        self.assertIn("triage_unclear", out["flags"])
        self.assertEqual(out["situation"], "panicked_incoherent")

    def test_hindi_reply_in_hindi(self):
        out = call(gps=MYSURU_GPS).handle_turn("मेरे घर में आग लगी है")
        self.assertEqual(exts(out), [3])
        self.assertEqual(out["reply_language"], "hi")
        self.assertIn(scripts.line("connect_3", "hi"), out["next_utterance"])

    def test_kannada_reply_in_kannada(self):
        out = call(gps=MYSURU_GPS).handle_turn("ನಮ್ಮ ಮನೆಗೆ ಬೆಂಕಿ ಬಿದ್ದಿದೆ")
        self.assertEqual(exts(out), [3])
        self.assertEqual(out["reply_language"], "kn")

    def test_code_mixed_hinglish(self):
        out = call(gps=MYSURU_GPS).handle_turn("bhai accident ho gaya, khoon nikal raha hai")
        self.assertEqual(exts(out), [2, 1])
        self.assertEqual(out["detected_language"], "mixed")
        self.assertEqual(out["reply_language"], "hi")

    def test_unsupported_language_escalates(self):
        out = call(gps=MYSURU_GPS).handle_turn("தயவுசெய்து உதவி செய்யுங்கள்")
        self.assertTrue(out["needs_human"])
        self.assertEqual(out["situation"], "language_barrier")

    def test_negation_does_not_add_service(self):
        out = call(gps=MYSURU_GPS).handle_turn("there is no fire but my husband is beating me")
        self.assertEqual(exts(out), [1])

    def test_call_drop_saves_callback(self):
        s = call(gps=MYSURU_GPS)
        s.handle_turn("chain snatching just happened")
        out = s.end("dropped")
        self.assertIn("callback_flagged", out["flags"])
        rec = s.callback_record()
        self.assertEqual(rec["services"], ["Police"])
        self.assertIsNotNone(rec["last_location"]["lat"])

    def test_output_schema_and_no_real_numbers(self):
        s = call(gps=MYSURU_GPS)
        outs = [s.greeting(), s.handle_turn("accident, he is bleeding"), s.handle_turn("")]
        for out in outs:
            for k in ("detected_language", "caller_tone", "situation", "services", "location", "risk_level",
                      "needs_human", "next_utterance", "flags"):
                self.assertIn(k, out)
            self.assertTrue(out["simulation"])
            for n in EMERGENCY_NUMBERS:
                self.assertNotIn(n, out["next_utterance"])


class Geo(unittest.TestCase):
    def test_haversine_palace_to_station(self):
        d = geo.haversine_km(12.3052, 76.6552, 12.3166, 76.6450)
        self.assertAlmostEqual(d, 1.69, delta=0.1)

    def test_gps_confidence_bands(self):
        self.assertEqual(geo.gps_confidence(20), "high")
        self.assertEqual(geo.gps_confidence(120), "medium")
        self.assertEqual(geo.gps_confidence(800), "low")

    def test_far_tester_gets_generated_stations(self):
        st = geo.nearest_station(28.6139, 77.2090, "police")  # far from Mysuru
        self.assertTrue(st["generated"])
        self.assertLess(st["distance_km"], 5)


class Api(unittest.TestCase):
    def test_http_flow(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from plugins.raksha.routes import router

        app = FastAPI()
        app.include_router(router)
        c = TestClient(app)
        self.assertIn("Simulation: not connected to real emergency services", c.get("/raksha/").text)
        out = c.post("/raksha/call/start", json={"gps_denied": False}).json()
        cid = out["call_id"]
        c.post(f"/raksha/call/{cid}/location", json={"gps": MYSURU_GPS})
        out = c.post(f"/raksha/call/{cid}/turn", json={"text": "my house is on fire"}).json()
        self.assertEqual(exts(out), [3])
        out = c.post(f"/raksha/call/{cid}/end", json={"reason": "dropped"}).json()
        self.assertEqual(out["callback"]["call_id"], cid)
        self.assertEqual(c.post(f"/raksha/call/{cid}/turn", json={"text": "hi"}).status_code, 404)


class PrismaSTTTests(unittest.TestCase):
    """Category 1: Gnani Prisma v2.5 STT integration, audio validation, resampling, and error handling."""

    def test_prisma_transcribe_en_hi_kn_and_codemix(self):
        wav = make_wav_bytes(duration_sec=0.8, sample_rate=16000, channels=1)
        mock_post = MagicMock()

        cases = [
            ("en", "en-IN", "transcribe", False, "There is a fire in the building", 0.94),
            ("hi", "hi-IN", "transcribe", False, "मेरे घर में आग लगी है", 0.91),
            ("kn", "kn-IN", "verbatim", False, "ನಮ್ಮ ಮನೆಗೆ ಬೆಂಕಿ ಬಿದ್ದಿದೆ", 0.93),
            ("en-IN", "en-IN", "codemix", True, "bhai accident ho gaya bleeding hai", 0.88),
        ]
        for lang_in, expected_lang, expected_fmt, code_mixed, transcript_out, conf_out in cases:
            resp = MagicMock()
            resp.status_code = 200
            resp.headers = {"Content-Type": "application/json"}
            resp.json.return_value = {
                "transcript": transcript_out,
                "confidence": conf_out,
                "language_code": expected_lang,
            }
            mock_post.return_value = resp

            stt = speech.PrismaSTT(api_key="test_mock_key_never_real", http_post=mock_post)
            result = stt.transcribe(wav, lang=lang_in, output_format="auto", code_mixed=code_mixed)

            self.assertEqual(result["text"], transcript_out)
            self.assertEqual(result["transcript"], transcript_out)
            self.assertAlmostEqual(result["confidence"], conf_out)
            self.assertEqual(result["language"], expected_lang)
            self.assertEqual(result["format"], expected_fmt)
            self.assertEqual(result["model"], "prisma-v2.5")

            call_kwargs = mock_post.call_args[1]
            self.assertEqual(call_kwargs["data"]["language_code"], expected_lang)
            self.assertEqual(call_kwargs["data"]["format"], expected_fmt)
            self.assertIn("X-API-Key-ID", call_kwargs["headers"])
            self.assertIn("X-API-Request-ID", call_kwargs["headers"])

    def test_audio_validation_and_in_memory_resampling(self):
        # 48kHz stereo WAV -> resampled in-memory to 16kHz mono 16-bit PCM
        stereo_48k = make_wav_bytes(duration_sec=0.5, sample_rate=48000, channels=2, sampwidth=2)
        meta = speech.validate_and_prepare_audio(stereo_48k, "caller.wav")
        self.assertTrue(meta["was_resampled"])
        self.assertAlmostEqual(meta["duration_seconds"], 0.5, places=1)
        with wave.open(io.BytesIO(meta["audio_bytes"]), "rb") as wf:
            self.assertEqual(wf.getframerate(), 16000)
            self.assertEqual(wf.getnchannels(), 1)
            self.assertEqual(wf.getsampwidth(), 2)

        # Reject empty audio
        with self.assertRaises(speech.AudioValidationError):
            speech.validate_and_prepare_audio(b"", "caller.wav")

        # Reject unsupported extension
        with self.assertRaises(speech.AudioValidationError):
            speech.validate_and_prepare_audio(b"hello", "malware.exe")

        # Reject malformed WAV header
        with self.assertRaises(speech.AudioValidationError):
            speech.validate_and_prepare_audio(b"NOT_A_RIFF_FILE_1234567890", "bad.wav")

        # Reject duration > 30s
        long_wav = make_wav_bytes(duration_sec=31.0, sample_rate=8000, channels=1)
        with self.assertRaises(speech.AudioValidationError):
            speech.validate_and_prepare_audio(long_wav, "too_long.wav")

    def test_prisma_error_handling_never_leaks_api_key(self):
        wav = make_wav_bytes(duration_sec=0.4)
        secret_key = "vach_secret_test_token_do_not_leak"

        # 401 Unauthorized -> PermissionError
        mock_post = MagicMock()
        resp_401 = MagicMock(status_code=401, headers={"Content-Type": "application/json"}, text="Unauthorized")
        resp_401.json.return_value = {"message": "Unauthorized"}
        mock_post.return_value = resp_401
        stt = speech.PrismaSTT(api_key=secret_key, http_post=mock_post)
        with self.assertRaises(PermissionError) as ctx:
            stt.transcribe(wav, lang="en-IN")
        self.assertNotIn(secret_key, str(ctx.exception))

        # 429 Rate limit -> RuntimeError
        resp_429 = MagicMock(status_code=429, headers={"Content-Type": "application/json"}, text="Too many requests")
        resp_429.json.return_value = {"message": "Rate limit exceeded"}
        mock_post.return_value = resp_429
        with self.assertRaises(RuntimeError) as ctx:
            stt.transcribe(wav, lang="hi-IN")
        self.assertNotIn(secret_key, str(ctx.exception))

        # Timeout -> TimeoutError
        import requests
        mock_post.side_effect = requests.exceptions.Timeout("Request timed out")
        with self.assertRaises(TimeoutError) as ctx:
            stt.transcribe(wav, lang="kn-IN")
        self.assertNotIn(secret_key, str(ctx.exception))


class TimbreTTSTests(unittest.TestCase):
    """Category 2: Gnani Timbre v2.5 TTS integration, WAV generation, and deterministic caching."""

    def test_timbre_synthesize_en_hi_kn_and_cache(self):
        wav_out = make_wav_bytes(duration_sec=0.3, sample_rate=16000, channels=1)
        mock_post = MagicMock()
        resp = MagicMock(status_code=200, headers={"Content-Type": "audio/wav"}, content=wav_out)
        mock_post.return_value = resp

        cache = speech.TTSCache(cache_dir=None)
        tts = speech.TimbreTTS(api_key="test_mock_key_never_real", cache=cache, http_post=mock_post)

        for lang_short, expected_bcp47 in (("en", "en-IN"), ("hi", "hi-IN"), ("kn", "kn-IN")):
            line_text = scripts.line("connect_3", lang_short)
            # First call -> cache miss -> hits mock HTTP post
            res1 = tts.synthesize_with_metadata(line_text, lang=lang_short)
            self.assertFalse(res1["cached"])
            self.assertEqual(res1["audio_bytes"][:4], b"RIFF")
            self.assertEqual(res1["language"], expected_bcp47)
            self.assertEqual(res1["voice"], "Kavin")
            self.assertEqual(res1["model"], "timbre-v2.5")

            # Verify request payload matches Gnani Timbre v2.5 contract
            sent_json = mock_post.call_args[1]["json"]
            self.assertEqual(sent_json["model"], "timbre-v2.5")
            self.assertEqual(sent_json["voice"], "Kavin")
            self.assertEqual(sent_json["speed"], 1.0)
            self.assertEqual(sent_json["language"], expected_bcp47)
            self.assertEqual(sent_json["audio_config"]["container"], "wav")

            # Second call with identical parameters -> deterministic SHA-256 cache hit
            call_count_before = mock_post.call_count
            res2 = tts.synthesize_with_metadata(line_text, lang=lang_short)
            self.assertTrue(res2["cached"])
            self.assertEqual(res2["cache_key"], res1["cache_key"])
            self.assertEqual(mock_post.call_count, call_count_before)

    def test_timbre_parameter_validation(self):
        tts = speech.TimbreTTS(api_key="test_mock_key", http_post=MagicMock())
        with self.assertRaises(ValueError):
            tts.synthesize("", lang="en-IN")
        with self.assertRaises(ValueError):
            tts.synthesize("Hello", lang="ta-IN")
        with self.assertRaises(ValueError):
            tts.synthesize("Hello", lang="en-IN", voice="InvalidVoice")
        with self.assertRaises(ValueError):
            tts.synthesize("Hello", lang="en-IN", speed=3.5)


class EvonLLMTests(unittest.TestCase):
    """Categories 3, 4, 5: Gnani Evon v3.3 fallback classification, strict schema validation, and failure safety."""

    def test_evon_default_model_and_thinking_tag_stripping(self):
        self.assertEqual(llm.DEFAULT_EVON_MODEL, "gnani/gnani-evon-v3.3-30B-A3B")

        raw_with_think = (
            "<think>\nCaller says smoke is coming from the transformer outside.\n</think>\n"
            '{"services": ["fire"], "tone": "panicked", "confidence": 0.88, '
            '"active_threat": false, "mental": false, "chased": false, "hiding": false, '
            '"third_party": true, "prank": false, "non_emergency": false, "cancel": false}'
        )
        parsed = llm.validate(raw_with_think)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["services"], ["fire"])
        self.assertEqual(parsed["tone"], "panicked")
        self.assertTrue(parsed["third_party"])
        self.assertAlmostEqual(parsed["confidence"], 0.88)

    def test_evon_rejects_malformed_low_confidence_or_forbidden_advice_keys(self):
        # Non-JSON
        self.assertIsNone(llm.validate("Connect to hospital immediately and apply pressure."))
        # Confidence below 0.5 threshold
        self.assertIsNone(llm.validate({"services": ["police"], "tone": "calm", "confidence": 0.42}))
        # Boolean confidence rejected
        self.assertIsNone(llm.validate({"services": ["police"], "tone": "calm", "confidence": True}))
        # Out-of-range confidence rejected
        self.assertIsNone(llm.validate({"services": ["police"], "tone": "calm", "confidence": 1.5}))
        # Forbidden free-form generation keys (Evon must NEVER generate first-aid or spoken text)
        for forbidden_key in ("first_aid", "advice", "next_utterance", "response", "instructions", "medical_advice"):
            bad_payload = {
                "services": ["medical"],
                "tone": "panicked",
                "confidence": 0.95,
                forbidden_key: "Give the patient aspirin immediately.",
            }
            self.assertIsNone(llm.validate(bad_payload), f"Failed to reject forbidden key: {forbidden_key}")

    def test_evon_fallback_used_only_when_rules_ambiguous_and_never_overrides_rules(self):
        # 1. Ambiguous speech where rules find no service -> Evon fallback classifies as fire
        class StubEvonClient:
            def classify(self, text):
                return llm.validate({
                    "services": ["fire"],
                    "tone": "panicked",
                    "confidence": 0.85,
                    "active_threat": False, "mental": False, "chased": False, "hiding": False,
                    "third_party": False, "prank": False, "non_emergency": False, "cancel": False,
                })

        s = CallSession(gps=MYSURU_GPS, llm_client=StubEvonClient(), use_llm=True)
        out = s.handle_turn("orange glow and thick black fumes coming from the basement")
        self.assertEqual(exts(out), [3])
        self.assertIn("llm_assisted", out["flags"])
        # Utterance must still come strictly from scripts.py
        self.assertIn(en("connect_3"), out["next_utterance"])
        self.assertIn(en("fire_out"), out["next_utterance"])

        # 2. Clear rule match -> Evon is NOT called and cannot override rule priority
        called = []
        class SpyEvonClient:
            def classify(self, text):
                called.append(text)
                return llm.validate({"services": ["police"], "tone": "calm", "confidence": 0.99})

        s2 = CallSession(gps=MYSURU_GPS, llm_client=SpyEvonClient(), use_llm=True)
        out2 = s2.handle_turn("my house is on fire")
        self.assertEqual(exts(out2), [3])
        self.assertEqual(called, [])  # Rules handled it deterministically without calling Evon

    def test_evon_unavailable_falls_back_safely_to_rules_and_human_escalation(self):
        # Client whose urlopen raises TimeoutError returns None gracefully
        def failing_urlopen(*args, **kwargs):
            raise TimeoutError("Evon vLLM server unreachable")

        unreachable_client = llm.LLMClient(
            url="http://127.0.0.1:8000/v1/chat/completions",
            timeout=0.05,
            urlopen_fn=failing_urlopen,
        )
        s = CallSession(gps=MYSURU_GPS, llm_client=unreachable_client, use_llm=True)
        # Turn 1: ambiguous -> asks single triage question
        out1 = s.handle_turn("something terrible happened here")
        self.assertEqual(out1["next_utterance"], en("triage_question"))
        # Turn 2: still ambiguous -> gives triage options (1/2/3)
        out2 = s.handle_turn("I really don't know what to say")
        self.assertEqual(out2["next_utterance"], en("triage_options"))
        # Turn 3: third failed try -> escalates to Police (ext 1) + needs_human=True
        out3 = s.handle_turn("please just send someone fast")
        self.assertEqual(exts(out3), [1])
        self.assertTrue(out3["needs_human"])
        self.assertIn("triage_unclear", out3["flags"])


class MultilingualAndLanguageSwitchingE2ETests(unittest.TestCase):
    """Category 6: Equal support for English (en-IN), Hindi (hi-IN), and Kannada (kn-IN),
    including native scripts, Romanized phrases, negations, code-mixing, and mid-call language switching."""

    def setUp(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient

        self.app = FastAPI()
        self.app.include_router(routes.router)
        self.client = TestClient(self.app)
        self.sample_wav = make_wav_bytes(duration_sec=0.4, sample_rate=16000, channels=1)

    def tearDown(self):
        routes.set_speech_clients(stt_client=None, tts_client=None)

    def _configure_mock_speech(self, transcript: str, lang_code: str, confidence: float = 0.92):
        mock_stt = MagicMock()
        mock_stt.transcribe.return_value = {
            "text": transcript,
            "transcript": transcript,
            "confidence": confidence,
            "language": lang_code,
            "model": "prisma-v2.5",
            "duration_seconds": 0.4,
        }
        cache = speech. get_tts_cache()
        cache.clear()
        mock_tts_post = MagicMock()
        mock_tts_post.return_value = MagicMock(
            status_code=200,
            headers={"Content-Type": "audio/wav"},
            content=self.sample_wav,
        )
        mock_tts = speech.TimbreTTS(api_key="test_mock_key", cache=cache, http_post=mock_tts_post)
        routes.set_speech_clients(stt_client=mock_stt, tts_client=mock_tts)
        return mock_stt, mock_tts

    def test_e2e_english_audio_pipeline(self):
        mock_stt, _ = self._configure_mock_speech(
            "There has been a road accident and a man is bleeding heavily", "en-IN"
        )
        start = self.client.post("/raksha/call/start", json={"gps_denied": False}).json()
        cid = start["call_id"]
        self.client.post(f"/raksha/call/{cid}/location", json={"gps": MYSURU_GPS})

        resp = self.client.post(
            f"/raksha/call/{cid}/audio?lang_hint=en-IN&synthesize_tts=true",
            files={"audio": ("caller.wav", self.sample_wav, "audio/wav")},
        )
        self.assertEqual(resp.status_code, 200)
        out = resp.json()
        self.assertEqual(out["reply_language"], "en")
        self.assertEqual(exts(out), [2, 1])
        self.assertIn(scripts.FIRST_AID["bleeding"]["en"][0], out["next_utterance"])
        self.assertEqual(out["tts"]["language"], "en-IN")
        self.assertEqual(out["tts"]["voice"], "Kavin")
        audio_res = self.client.get(out["tts"]["audio_url"])
        self.assertEqual(audio_res.status_code, 200)
        self.assertEqual(audio_res.content[:4], b"RIFF")

    def test_e2e_hindi_audio_pipeline_native_and_romanized(self):
        mock_stt, _ = self._configure_mock_speech(
            "मेरे घर में आग लगी है और धुआं भर गया है", "hi-IN"
        )
        start = self.client.post("/raksha/call/start", json={"gps_denied": False}).json()
        cid = start["call_id"]
        self.client.post(f"/raksha/call/{cid}/location", json={"gps": MYSURU_GPS})

        resp = self.client.post(
            f"/raksha/call/{cid}/audio?lang_hint=hi-IN&synthesize_tts=true",
            files={"audio": ("caller_hi.wav", self.sample_wav, "audio/wav")},
        )
        self.assertEqual(resp.status_code, 200)
        out = resp.json()
        self.assertEqual(out["reply_language"], "hi")
        self.assertEqual(exts(out), [3])
        self.assertIn(scripts.line("connect_3", "hi"), out["next_utterance"])
        self.assertIn(scripts.line("fire_out", "hi"), out["next_utterance"])
        self.assertEqual(out["tts"]["language"], "hi-IN")

        # Romanized Hindi turn
        out_rom = self.client.post(
            f"/raksha/call/{cid}/turn",
            json={"text": "ek aadmi zakhmi hai aur khoon beh raha hai"},
        ).json()
        self.assertEqual(out_rom["reply_language"], "hi")
        self.assertEqual(exts(out_rom), [3, 2])
        self.assertIn(scripts.line("also_2", "hi"), out_rom["next_utterance"])

    def test_e2e_kannada_audio_pipeline_native_and_romanized(self):
        mock_stt, _ = self._configure_mock_speech(
            "ನಮ್ಮ ಮನೆಗೆ ಬೆಂಕಿ ಬಿದ್ದಿದೆ, ಹೊಗೆ ತುಂಬಿದೆ", "kn-IN"
        )
        start = self.client.post("/raksha/call/start", json={"gps_denied": False}).json()
        cid = start["call_id"]
        self.client.post(f"/raksha/call/{cid}/location", json={"gps": MYSURU_GPS})

        resp = self.client.post(
            f"/raksha/call/{cid}/audio?lang_hint=kn-IN&synthesize_tts=true",
            files={"audio": ("caller_kn.wav", self.sample_wav, "audio/wav")},
        )
        self.assertEqual(resp.status_code, 200)
        out = resp.json()
        self.assertEqual(out["reply_language"], "kn")
        self.assertEqual(exts(out), [3])
        self.assertIn(scripts.line("connect_3", "kn"), out["next_utterance"])
        self.assertIn(scripts.line("fire_out", "kn"), out["next_utterance"])
        self.assertEqual(out["tts"]["language"], "kn-IN")

        # Romanized Kannada turn
        out_rom = self.client.post(
            f"/raksha/call/{cid}/turn",
            json={"text": "obba vyakti gayagondiddare mattu rakta baruttide"},
        ).json()
        self.assertEqual(out_rom["reply_language"], "kn")
        self.assertEqual(exts(out_rom), [3, 2])
        self.assertIn(scripts.line("also_2", "kn"), out_rom["next_utterance"])

    def test_mid_call_language_switching_all_three_languages(self):
        s = call(gps=MYSURU_GPS)
        # Turn 1: Caller starts in English -> English response
        out1 = s.handle_turn("something is wrong here, please help")
        self.assertEqual(out1["reply_language"], "en")
        self.assertEqual(out1["next_utterance"], scripts.line("triage_question", "en"))

        # Turn 2: Caller switches to Hindi -> Raksha switches reply_language to Hindi
        out2 = s.handle_turn("मेरे घर में आग लगी है")
        self.assertEqual(out2["reply_language"], "hi")
        self.assertEqual(exts(out2), [3])
        self.assertIn(scripts.line("connect_3", "hi"), out2["next_utterance"])

        # Turn 2b: Caller says 1-word ASCII "yes" -> maintains Hindi language
        out2b = s.handle_turn("yes")
        self.assertEqual(out2b["reply_language"], "hi")

        # Turn 3: Caller switches to Kannada -> Raksha switches reply_language to Kannada
        out3 = s.handle_turn("ಒಬ್ಬ ವ್ಯಕ್ತಿಗೆ ಗಾಯವಾಗಿದೆ ಮತ್ತು ರಕ್ತ ಬರುತ್ತಿದೆ")
        self.assertEqual(out3["reply_language"], "kn")
        self.assertEqual(exts(out3), [3, 2])
        self.assertIn(scripts.line("also_2", "kn"), out3["next_utterance"])

        # Turn 4: Caller switches back to English -> Raksha switches reply_language to English
        # (Ordered services: active fire (3) > active threat (1) > medical (2))
        out4 = s.handle_turn("The thief also has a knife and is attacking people outside")
        self.assertEqual(out4["reply_language"], "en")
        self.assertEqual(exts(out4), [3, 1, 2])
        self.assertIn(scripts.line("also_1", "en"), out4["next_utterance"])

    def test_multilingual_negations_and_vital_sign_exceptions(self):
        # Hindi SOV post-negation: "आग नहीं है" must NOT trigger Fire, only Police for "चोर"
        out_hi = call(gps=MYSURU_GPS).handle_turn("यहाँ आग नहीं है, पर चोर घर में घुस आया है")
        self.assertEqual(exts(out_hi), [1])
        self.assertEqual(out_hi["reply_language"], "hi")

        # Romanized Hindi post-negation: "aag nahi hai" must NOT trigger Fire
        out_hi_rom = call(gps=MYSURU_GPS).handle_turn("yahan aag nahi hai par chor ghar mein ghus aaya hai")
        self.assertEqual(exts(out_hi_rom), [1])
        self.assertEqual(out_hi_rom["reply_language"], "hi")

        # Kannada SOV post-negation: "ಬೆಂಕಿ ಇಲ್ಲ" must NOT trigger Fire, only Police for "ಕಳ್ಳ"
        out_kn = call(gps=MYSURU_GPS).handle_turn("ಇಲ್ಲಿ ಬೆಂಕಿ ಇಲ್ಲ, ಆದರೆ ಕಳ್ಳ ಮನೆಗೆ ನುಗ್ಗಿದ್ದಾನೆ")
        self.assertEqual(exts(out_kn), [1])
        self.assertEqual(out_kn["reply_language"], "kn")

        # Romanized Kannada post-negation: "benki illa" must NOT trigger Fire
        out_kn_rom = call(gps=MYSURU_GPS).handle_turn("illi benki illa aadare kalla manege nuggiddane")
        self.assertEqual(exts(out_kn_rom), [1])
        self.assertEqual(out_kn_rom["reply_language"], "kn")

        # Vital-sign negation exceptions: "साँस नहीं" / "ಉಸಿರಾಡುತ್ತಿಲ್ಲ" / "ಉಸಿರು ಇಲ್ಲ" MUST trigger Hospital + CPR
        out_cpr_hi = call(gps=MYSURU_GPS).handle_turn("मेरा भाई बेहोश है और साँस नहीं ले रहा है")
        self.assertEqual(exts(out_cpr_hi), [2])
        self.assertEqual(out_cpr_hi["first_aid_protocol"], "cpr")
        self.assertEqual(out_cpr_hi["risk_level"], "critical")
        self.assertIn(scripts.FIRST_AID["cpr"]["hi"][0], out_cpr_hi["next_utterance"])

        out_cpr_kn = call(gps=MYSURU_GPS).handle_turn("ಅವರು ಪ್ರಜ್ಞೆ ತಪ್ಪಿದ್ದಾರೆ ಮತ್ತು ಉಸಿರಾಡುತ್ತಿಲ್ಲ")
        self.assertEqual(exts(out_cpr_kn), [2])
        self.assertEqual(out_cpr_kn["first_aid_protocol"], "cpr")
        self.assertEqual(out_cpr_kn["risk_level"], "critical")
        self.assertIn(scripts.FIRST_AID["cpr"]["kn"][0], out_cpr_kn["next_utterance"])

    def test_code_mixed_kanglish(self):
        out = call(gps=MYSURU_GPS).handle_turn("anna road accident aagide, bleeding tumba ide")
        self.assertEqual(exts(out), [2, 1])
        self.assertEqual(out["detected_language"], "mixed")
        self.assertEqual(out["reply_language"], "kn")


class SafetyAndPrivacyTests(unittest.TestCase):
    """Categories 7, 9, 10: Scripted safety responses, zero audio/GPS persistence, and no real emergency calls."""

    def test_no_real_emergency_numbers_in_any_script_language(self):
        for lang in ("en", "hi", "kn"):
            for key, table in scripts.LINES.items():
                text = table.get(lang, "")
                for num in EMERGENCY_NUMBERS:
                    self.assertNotIn(num, text, f"Emergency number {num} found in LINES[{key}][{lang}]")
            for protocol, table in scripts.FIRST_AID.items():
                for step in table.get(lang, []):
                    for num in EMERGENCY_NUMBERS:
                        self.assertNotIn(num, step, f"Emergency number {num} found in FIRST_AID[{protocol}][{lang}]")

    def test_no_audio_or_location_persisted_after_call_end(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient

        app = FastAPI()
        app.include_router(routes.router)
        c = TestClient(app)

        start = c.post("/raksha/call/start", json={"gps_denied": False}).json()
        cid = start["call_id"]
        c.post(f"/raksha/call/{cid}/location", json={"gps": MYSURU_GPS})
        c.post(f"/raksha/call/{cid}/turn", json={"text": "my house is on fire"})
        end_res = c.post(f"/raksha/call/{cid}/end", json={"reason": "caller_hangup"}).json()
        self.assertTrue(end_res["ended"])
        # Normal call end does not retain callback GPS record
        self.assertIsNone(end_res["callback"])
        # Session is purged from memory
        self.assertNotIn(cid, routes._sessions)


class PlatformUpgradePhase1To5Tests(unittest.TestCase):
    """Comprehensive tests for Phases 1–5 of the Raksha platform upgrade."""

    def setUp(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient

        self.app = FastAPI()
        self.app.include_router(routes.router)
        self.client = TestClient(self.app)
        routes._sessions.clear()

    def tearDown(self):
        routes._sessions.clear()
        routes.set_speech_clients(stt_client=None, tts_client=None)

    def test_phase1_voice_text_and_discreet_modes_share_session_and_triage(self):
        # Start in Text Mode (no microphone required, TTS muted)
        start = self.client.post(
            "/raksha/call/start",
            json={"gps": MYSURU_GPS, "lang_hint": "en", "mode": "text"},
        ).json()
        cid = start["call_id"]
        self.assertEqual(start["mode"], "text")

        # Turn 1 in Text Mode -> routes Fire Station
        out1 = self.client.post(
            f"/raksha/call/{cid}/turn",
            json={"text": "There is a fire in our office kitchen", "mode": "text"},
        ).json()
        self.assertEqual(exts(out1), [3])
        self.assertEqual(out1["mode"], "text")

        # Switch to Discreet Text Mode mid-call -> concise scripted responses in active language
        out2 = self.client.post(
            f"/raksha/call/{cid}/turn",
            json={"text": "मेरे हाथ में चोट लगी है और खून बह रहा है", "mode": "discreet"},
        ).json()
        self.assertEqual(out2["mode"], "discreet")
        self.assertEqual(out2["reply_language"], "hi")
        self.assertEqual(exts(out2), [3, 2])
        self.assertIn(scripts.DISCREET_LINES["also_2"]["hi"], out2["next_utterance"])

    def test_phase1_prisma_and_timbre_v25_and_v30_model_support(self):
        self.assertEqual(speech.normalize_stt_model("prisma-v2.5"), "prisma-v2.5")
        self.assertEqual(speech.normalize_stt_model("prisma-3.0"), "prisma-v3.0")
        self.assertEqual(speech.normalize_tts_model("timbre-v2.5"), "timbre-v2.5")
        self.assertEqual(speech.normalize_tts_model("timbre-3.0"), "timbre-v3.0")
        body_v3 = speech.build_tts_request_body("This prototype is not connected to real emergency services.", voice="Kavin", model="timbre-3.0", language="en-IN")
        self.assertEqual(body_v3["model"], "timbre-v3.0")
        self.assertEqual(body_v3["language"], "en-IN")

    def test_phase2_confidence_uncertainty_and_no_invented_fields(self):
        s = call(gps_denied=True)
        # Vague turn -> low classification confidence + vague_emergency_description uncertainty + unknown_fields
        out1 = s.handle_turn("something happened, please help quickly")
        self.assertLessEqual(out1["classification_confidence"], 0.5)
        self.assertIn("vague_emergency_description", out1["uncertainty_reasons"])
        self.assertIn("emergency_type", out1["unknown_fields"])
        self.assertIn("caller_location", out1["unknown_fields"])
        self.assertEqual(out1["incident"]["injuries"], [])
        self.assertEqual(out1["incident"]["threats"], [])

        # Clear emergency turn -> high classification confidence, extracts injuries/threats without inventing location
        out2 = s.handle_turn("a man attacked me with a knife and I am bleeding")
        self.assertGreaterEqual(out2["classification_confidence"], 0.85)
        self.assertIn("bleeding", out2["incident"]["injuries"])
        self.assertIn("knife", out2["incident"]["threats"])
        self.assertIn("caller_location", out2["unknown_fields"])

    def test_phase3_structured_incident_timeline_priority_reassessment_and_duplicate_flagging(self):
        # Incident 1: Fire near Mysore Palace
        c1 = self.client.post("/raksha/call/start", json={"gps": MYSURU_GPS, "mode": "voice"}).json()
        cid1 = c1["call_id"]
        out1 = self.client.post(f"/raksha/call/{cid1}/turn", json={"text": "There is a fire in the shop"}).json()
        inc1 = out1["incident"]
        self.assertTrue(inc1["incident_id"].startswith("INC-"))
        self.assertEqual(inc1["category"], "Fire / Hazard Emergency")
        self.assertEqual(inc1["severity"], "high")
        self.assertTrue(len(inc1["priority_changes"]) >= 1)
        self.assertIn("Department priority updated", inc1["priority_changes"][0]["explanation"])

        # Turn 2 on Incident 1: Critical injury reported -> priority reassessment logged with explanation
        out1_t2 = self.client.post(
            f"/raksha/call/{cid1}/turn",
            json={"text": "Someone is unconscious and not breathing!"},
        ).json()
        self.assertEqual(out1_t2["risk_level"], "critical")
        self.assertEqual(exts(out1_t2), [3, 2])
        self.assertGreaterEqual(len(out1_t2["priority_changes"]), 2)
        self.assertIn("critical", out1_t2["priority_changes"][-1]["new_severity"])

        # Incident 2: Simultaneous fire report 30m away -> flagged as possible_duplicate without merging
        nearby_gps = {"lat": 12.3073, "lng": 76.6542, "accuracy": 20}
        c2 = self.client.post("/raksha/call/start", json={"gps": nearby_gps, "mode": "text"}).json()
        cid2 = c2["call_id"]
        out2 = self.client.post(f"/raksha/call/{cid2}/turn", json={"text": "मेरे पास दुकान में आग लगी है"}).json()
        self.assertTrue(out2["duplicate_flag"]["possible_duplicate"])
        self.assertEqual(out2["duplicate_flag"]["duplicate_of"], inc1["incident_id"])
        self.assertIn("possible_duplicate", out2["flags"])

        # Both incidents remain separate in /raksha/incidents
        inc_list = self.client.get("/raksha/incidents").json()
        self.assertEqual(inc_list["count"], 2)

    def test_phase4_responder_dashboard_takeover_simulated_dept_and_review(self):
        # Verify responder UI loads with simulation banner
        ui_res = self.client.get("/raksha/responder")
        self.assertEqual(ui_res.status_code, 200)
        self.assertIn("Simulation: not connected to real emergency services", ui_res.text)

        c = self.client.post("/raksha/call/start", json={"gps": MYSURU_GPS, "mode": "text"}).json()
        cid = c["call_id"]
        self.client.post(f"/raksha/call/{cid}/turn", json={"text": "My house is on fire"})

        # Simulated department acknowledgement & dispatch status update
        dept_out = self.client.post(
            f"/raksha/incidents/{cid}/department",
            json={"extension": 3, "status": "dispatched (simulated)", "responder": "Unit-3 Sim"},
        ).json()
        self.assertEqual(dept_out["services"][0]["status"], "dispatched (simulated)")

        # Responder review & correction of AI-generated fields
        rev_out = self.client.post(
            f"/raksha/incidents/{cid}/review",
            json={
                "category": "Confirmed Commercial Fire",
                "severity": "critical",
                "location_label": "Devaraja Market North Gate",
                "notes": "Verified via CCTV simulation",
                "status": "verified_by_human",
            },
        ).json()
        self.assertEqual(rev_out["risk_level"], "critical")
        self.assertEqual(rev_out["human_review_status"], "verified_by_human")
        self.assertEqual(rev_out["incident"]["category"], "Confirmed Commercial Fire")
        self.assertEqual(rev_out["incident"]["location"], "Devaraja Market North Gate")

        # Human takeover
        tk_out = self.client.post(
            f"/raksha/incidents/{cid}/takeover",
            json={"responder": "Dispatcher Rao", "notes": "Taking over voice line"},
        ).json()
        self.assertTrue(tk_out["human_takeover"])
        self.assertEqual(tk_out["human_review_status"], "takeover_active")

    def test_phase5_analytics_exportable_reports_and_measured_evaluation(self):
        c = self.client.post("/raksha/call/start", json={"gps": MYSURU_GPS, "mode": "voice"}).json()
        cid = c["call_id"]
        self.client.post(f"/raksha/call/{cid}/turn", json={"text": "My house is on fire!"})

        # Export Markdown & JSON handover reports
        md_res = self.client.get(f"/raksha/incidents/{cid}/report?format=markdown")
        self.assertEqual(md_res.status_code, 200)
        self.assertIn("RAKSHA INCIDENT HANDOVER REPORT (SIMULATION)", md_res.text)
        self.assertIn("Simulation: not connected to real emergency services", md_res.text)

        json_res = self.client.get(f"/raksha/incidents/{cid}/report?format=json").json()
        self.assertEqual(json_res["report_type"], "raksha_incident_handover")
        self.assertEqual(json_res["incident"]["call_id"], cid)

        # Analytics endpoint returns measured session metrics
        an = self.client.get("/raksha/analytics").json()
        self.assertTrue(an["measured_only"])
        self.assertGreaterEqual(an["total_incidents"], 1)
        self.assertIn("Fire / Hazard Emergency", an["by_category"])

        # Automated benchmark evaluation endpoint runs all 14 multilingual & category cases
        ev = self.client.get("/raksha/evaluation").json()
        self.assertTrue(ev["measured_only"])
        self.assertEqual(ev["total_cases"], 14)
        self.assertEqual(ev["passed_cases"], 14)
        self.assertEqual(ev["overall_accuracy_pct"], 100.0)
        for lang in ("en", "hi", "kn"):
            self.assertEqual(ev["by_language"][lang]["accuracy_pct"], 100.0)


class LocationIntelligenceAndFacilityTests(unittest.TestCase):
    """Feature 7: Mocked unit and integration tests for real browser GPS, Overpass facility discovery,
    OSRM road routing, Haversine straight-line distance, error handling, and coordinate privacy.
    Zero live network requests are made during these automated tests.
    """

    def setUp(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient

        self.app = FastAPI()
        self.app.include_router(routes.router)
        self.client = TestClient(self.app)
        routes._sessions.clear()
        routes.set_location_http_clients(overpass_post=None, osrm_get=None)

    def tearDown(self):
        routes._sessions.clear()
        routes.set_location_http_clients(overpass_post=None, osrm_get=None)

    @staticmethod
    def _mock_response(payload: dict, status_code: int = 200):
        class _Resp:
            def __init__(self, data, code):
                self._data = data
                self.status_code = code

            def json(self):
                return self._data

        return _Resp(payload, status_code)

    def test_1_gps_permission_granted_real_vs_demo_distinction(self):
        # Real browser GPS (is_demo=False)
        start = self.client.post(
            "/raksha/call/start",
            json={"gps": {"lat": 12.9716, "lng": 77.5946, "accuracy": 14.0, "is_demo": False}},
        ).json()
        cid = start["call_id"]
        loc = start["location"]
        self.assertEqual(loc["source"], "gps")
        self.assertEqual(loc["confidence"], "high")
        self.assertFalse(loc["is_demo"])
        self.assertEqual(loc["location_mode"], "real_gps")
        self.assertIn("Browser GPS (Real)", loc["display"])

        # Responder endpoint (/raksha/incidents/{cid}) includes lat/lng + accuracy_m for responder view
        resp_inc = self.client.get(f"/raksha/incidents/{cid}").json()
        la = resp_inc["location_accuracy"]
        self.assertAlmostEqual(la["lat"], 12.9716, places=4)
        self.assertAlmostEqual(la["lng"], 77.5946, places=4)
        self.assertEqual(la["accuracy_m"], 14.0)
        self.assertEqual(la["location_mode"], "real_gps")

        # Demo location (is_demo=True) is clearly distinguished from real GPS
        demo_out = self.client.post(
            f"/raksha/call/{cid}/location",
            json={"gps": {"lat": 12.3071, "lng": 76.6540, "accuracy": 25.0, "is_demo": True}},
        ).json()
        self.assertTrue(demo_out["location"]["is_demo"])
        self.assertEqual(demo_out["location"]["location_mode"], "demo_location")
        self.assertIn("Demo Location", demo_out["location"]["display"])

    def test_2_gps_permission_denied_and_manual_location_fallback(self):
        start = self.client.post("/raksha/call/start", json={"gps_denied": True}).json()
        cid = start["call_id"]
        self.assertIn("gps_denied", start["flags"])
        self.assertEqual(start["location"]["location_mode"], "denied")

        # Provide manual location entry via /call/{id}/location
        manual_out = self.client.post(
            f"/raksha/call/{cid}/location",
            json={"manual_label": "Near MG Road Metro Station Gate 2"},
        ).json()
        self.assertEqual(manual_out["location"]["source"], "manual")
        self.assertEqual(manual_out["location"]["location_mode"], "manual")
        self.assertIn("MG Road Metro Station Gate 2", manual_out["location"]["display"])
        self.assertNotIn("caller_location", manual_out["unknown_fields"])

    def test_3_poor_gps_accuracy_flagged(self):
        start = self.client.post(
            "/raksha/call/start",
            json={"gps": {"lat": 12.3071, "lng": 76.6540, "accuracy": 850.0, "is_demo": False}},
        ).json()
        self.assertEqual(start["location"]["confidence"], "low")
        self.assertEqual(start["location"]["accuracy_m"], 850)
        self.assertIn("poor_gps_accuracy", start["flags"])
        self.assertIn("location_low_confidence", start["uncertainty_reasons"])

    def test_4_no_nearby_facilities_expands_radius_and_never_fabricates(self):
        calls = []

        def fake_overpass(url, data=None, timeout=None, headers=None):
            calls.append(data.get("data", ""))
            return self._mock_response({"elements": []}, 200)

        def fake_osrm(url, timeout=None, headers=None):
            raise AssertionError("OSRM should not be called when 0 facilities exist")

        res = geo.discover_nearby_facilities(
            12.3071,
            76.6540,
            radius_km=10.0,
            expanded_radius_km=25.0,
            overpass_post=fake_overpass,
            osrm_get=fake_osrm,
        )
        # Queried initial 10 km (10000 m), found 0, expanded to 25 km (25000 m)
        self.assertEqual(len(calls), 2)
        self.assertIn("around:10000,", calls[0])
        self.assertIn("around:25000,", calls[1])
        self.assertEqual(res["status"], "ok")
        self.assertTrue(res["radius_expanded"])
        self.assertEqual(res["search_radius_km"], 25.0)
        self.assertIn("expanded search radius from 10 km to 25 km", res["expansion_notice"])
        # Zero fabricated facilities
        self.assertEqual(res["facilities"], [])
        self.assertIsNone(res["nearest_by_category"]["hospital"])
        self.assertIsNone(res["nearest_by_category"]["police"])
        self.assertIsNone(res["nearest_by_category"]["fire"])

    def test_5_multiple_nearby_facilities_parsed_and_categorized(self):
        overpass_payload = {
            "elements": [
                {
                    "type": "node",
                    "id": 101,
                    "lat": 12.3110,
                    "lon": 76.6520,
                    "tags": {
                        "name": "Test City General Hospital",
                        "amenity": "hospital",
                        "addr:street": "Irwin Road",
                        "addr:city": "Mysuru",
                    },
                },
                {
                    "type": "way",
                    "id": 102,
                    "center": {"lat": 12.3200, "lon": 76.6600},
                    "tags": {
                        "name": "Test Community Clinic",
                        "amenity": "clinic",
                        "addr:suburb": "Mandi Mohalla",
                    },
                },
                {
                    "type": "node",
                    "id": 201,
                    "lat": 12.3085,
                    "lon": 76.6555,
                    "tags": {
                        "name": "Devaraja Traffic Police Station",
                        "amenity": "police",
                        "addr:city": "Mysuru",
                    },
                },
                {
                    "type": "node",
                    "id": 301,
                    "lat": 12.3150,
                    "lon": 76.6400,
                    "tags": {
                        "name": "Saraswathipuram Fire & Emergency Station",
                        "amenity": "fire_station",
                    },
                },
            ]
        }

        def fake_overpass(url, data=None, timeout=None, headers=None):
            return self._mock_response(overpass_payload, 200)

        def fake_osrm(url, timeout=None, headers=None):
            return self._mock_response(
                {"code": "Ok", "routes": [{"distance": 1420.0, "duration": 210.0}]},
                200,
            )

        routes.set_location_http_clients(overpass_post=fake_overpass, osrm_get=fake_osrm)
        start = self.client.post(
            "/raksha/call/start",
            json={"gps": {"lat": 12.3071, "lng": 76.6540, "accuracy": 15.0, "is_demo": False}},
        ).json()
        cid = start["call_id"]
        fac_res = self.client.post(f"/raksha/call/{cid}/facilities", json={"radius_km": 10.0}).json()
        nf = fac_res["nearby_facilities"]
        self.assertEqual(nf["status"], "ok")
        self.assertFalse(nf["radius_expanded"])
        self.assertEqual(len(nf["facilities"]), 4)

        nearest = nf["nearest_by_category"]
        self.assertEqual(nearest["hospital"]["name"], "Test City General Hospital")
        self.assertIn("Irwin Road", nearest["hospital"]["address"])
        self.assertEqual(nearest["police"]["name"], "Devaraja Traffic Police Station")
        self.assertEqual(nearest["fire"]["name"], "Saraswathipuram Fire & Emergency Station")

        # Map includes both real_facilities and separate simulated stations
        self.assertEqual(len(fac_res["map"]["real_facilities"]), 4)
        self.assertGreaterEqual(len(fac_res["map"]["stations"]), 1)

    def test_6_overpass_service_timeout_retains_demo_functionality(self):
        import requests

        def timeout_overpass(url, data=None, timeout=None, headers=None):
            raise requests.exceptions.Timeout("Overpass gateway timed out")

        routes.set_location_http_clients(overpass_post=timeout_overpass, osrm_get=None)
        start = self.client.post("/raksha/call/start", json={"gps": MYSURU_GPS}).json()
        cid = start["call_id"]
        fac_res = self.client.post(f"/raksha/call/{cid}/facilities", json={"radius_km": 10.0}).json()
        nf = fac_res["nearby_facilities"]
        self.assertEqual(nf["status"], "error")
        self.assertEqual(nf["error_code"], "OVERPASS_TIMEOUT")
        self.assertEqual(nf["facilities"], [])
        # Existing simulated station functionality remains intact
        self.assertIsNotNone(fac_res["location"]["nearest_station"])
        self.assertGreater(len(fac_res["map"]["stations"]), 0)

    def test_7_routing_service_timeout_falls_back_to_straight_line_only(self):
        import requests

        overpass_payload = {
            "elements": [
                {
                    "type": "node",
                    "id": 501,
                    "lat": 12.3120,
                    "lon": 76.6580,
                    "tags": {"name": "KR Hospital", "amenity": "hospital"},
                }
            ]
        }

        def fake_overpass(url, data=None, timeout=None, headers=None):
            return self._mock_response(overpass_payload, 200)

        def timeout_osrm(url, timeout=None, headers=None):
            raise requests.exceptions.Timeout("OSRM routing timed out")

        res = geo.discover_nearby_facilities(
            12.3071,
            76.6540,
            overpass_post=fake_overpass,
            osrm_get=timeout_osrm,
        )
        self.assertEqual(res["status"], "ok")
        hosp = res["nearest_by_category"]["hospital"]
        self.assertIsNotNone(hosp)
        self.assertEqual(hosp["name"], "KR Hospital")
        self.assertGreater(hosp["straight_line_km"], 0)
        self.assertFalse(hosp["route_available"])
        self.assertIsNone(hosp["road_distance_km"])
        self.assertIsNone(hosp["estimated_travel_time_min"])
        self.assertEqual(hosp["routing_error"], "ROUTING_TIMEOUT")

    def test_8_invalid_coordinates_rejected(self):
        # Out-of-bounds latitude / longitude, NaN, Inf, negative accuracy
        for bad_lat, bad_lng, bad_acc in [
            (95.0, 76.6, 10.0),
            (-91.0, 76.6, 10.0),
            (12.3, 185.0, 10.0),
            (12.3, -181.0, 10.0),
            (float("nan"), 76.6, 10.0),
            (12.3, float("inf"), 10.0),
            (12.3, 76.6, -5.0),
        ]:
            with self.assertRaises(ValueError):
                geo.validate_coordinates(bad_lat, bad_lng, bad_acc)

        # Route endpoint returns HTTP 400 or 422 on out-of-range coordinates
        start = self.client.post("/raksha/call/start", json={"gps_denied": True}).json()
        cid = start["call_id"]
        bad_resp = self.client.post(
            f"/raksha/call/{cid}/location",
            json={"gps": {"lat": 105.0, "lng": 76.65, "accuracy": 15.0}},
        )
        self.assertIn(bad_resp.status_code, (400, 422))

    def test_9_accurate_haversine_calculations(self):
        # Identical point -> 0.0 km
        self.assertAlmostEqual(geo.haversine_km(12.3071, 76.6540, 12.3071, 76.6540), 0.0, places=6)
        # 1 degree of latitude along a meridian is ~111.195 km (mean Earth radius 6371 km)
        d_lat = geo.haversine_km(12.0, 76.0, 13.0, 76.0)
        self.assertAlmostEqual(d_lat, 111.195, delta=0.05)
        # Mysuru Palace (12.3052, 76.6552) to Bengaluru MG Road (12.9756, 77.6066) ~ 127.4 km straight-line
        d_mys_blr = geo.haversine_km(12.3052, 76.6552, 12.9756, 77.6066)
        self.assertTrue(126.0 <= d_mys_blr <= 129.0, f"Unexpected Haversine distance: {d_mys_blr}")

    def test_10_road_distance_vs_straight_line_distance_labeled_separately(self):
        overpass_payload = {
            "elements": [
                {
                    "type": "node",
                    "id": 701,
                    "lat": 12.3150,
                    "lon": 76.6620,
                    "tags": {"name": "Apollo BGS Hospital", "amenity": "hospital"},
                }
            ]
        }

        def fake_overpass(url, data=None, timeout=None, headers=None):
            return self._mock_response(overpass_payload, 200)

        def fake_osrm(url, timeout=None, headers=None):
            # 2,450 meters driving distance, 330 seconds (5.5 min)
            return self._mock_response(
                {"code": "Ok", "routes": [{"distance": 2450.0, "duration": 330.0}]},
                200,
            )

        res = geo.discover_nearby_facilities(
            12.3071,
            76.6540,
            overpass_post=fake_overpass,
            osrm_get=fake_osrm,
        )
        hosp = res["nearest_by_category"]["hospital"]
        self.assertAlmostEqual(hosp["straight_line_km"], 1.24, delta=0.1)
        self.assertEqual(hosp["road_distance_km"], 2.45)
        self.assertGreater(hosp["road_distance_km"], hosp["straight_line_km"])
        self.assertEqual(hosp["estimated_travel_time_min"], 5.5)
        self.assertTrue(hosp["route_is_approximate"])
        self.assertIn("straight-line (Haversine)", hosp["straight_line_label"])
        self.assertIn("road distance", hosp["road_route_label"])
        self.assertIn("approximate", hosp["road_route_label"])
        self.assertEqual(res["source"], "OpenStreetMap (Overpass API)")
        self.assertEqual(res["routing_source"], "OSRM (Open Source Routing Machine)")
        self.assertTrue(res["retrieved_at"].endswith("Z"))
        self.assertIn("UNVERIFIED", res["availability_disclaimer"])
        self.assertIn("No facility has been contacted", res["availability_disclaimer"])
        self.assertIn("not connected to real emergency services", res["availability_disclaimer"])
        self.assertNotIn("dispatched", res["availability_disclaimer"])

    def test_11_privacy_coordinate_retention_and_simulated_message_wording(self):
        # 1. Start call with real GPS coordinates
        secret_gps = {"lat": 13.01234, "lng": 77.54321, "accuracy": 12.0, "is_demo": False}
        start = self.client.post("/raksha/call/start", json={"gps": secret_gps}).json()
        cid = start["call_id"]
        self.client.post(f"/raksha/call/{cid}/turn", json={"text": "Someone is unconscious and not breathing"})

        # 2. Exported Markdown and JSON handover reports must NEVER contain raw lat/lng coordinates
        md_text = self.client.get(f"/raksha/incidents/{cid}/report?format=markdown").text
        self.assertNotIn("13.01234", md_text)
        self.assertNotIn("77.54321", md_text)

        json_rep = self.client.get(f"/raksha/incidents/{cid}/report?format=json").json()
        json_str = str(json_rep)
        self.assertNotIn("13.01234", json_str)
        self.assertNotIn("77.54321", json_str)

        # 3. Analytics endpoint must NEVER contain raw lat/lng coordinates
        an_str = str(self.client.get("/raksha/analytics").json())
        self.assertNotIn("13.01234", an_str)
        self.assertNotIn("77.54321", an_str)

        # 4. Ending the call clears sensitive coordinates from the session object and removes the active session
        session_obj = routes._sessions[cid]
        end_out = self.client.post(f"/raksha/call/{cid}/end", json={"reason": "caller_hangup"}).json()
        self.assertTrue(end_out["ended"])
        self.assertIsNone(session_obj.gps)
        self.assertIsNone(session_obj.nearby_facilities)
        self.assertNotIn(cid, routes._sessions)

        # 5. Verify scripts.py never claims real dispatch ("Help is coming" / "Connecting you to the ambulance on extension 2")
        # and labels all first-aid steps as unapproved draft guidance across EN, HI, KN
        for lang in ("en", "hi", "kn"):
            for key in ("connect_1", "connect_2", "connect_3", "also_1", "also_2", "also_3", "keep_talking"):
                msg = scripts.line(key, lang)
                self.assertNotIn("Help is coming", msg)
            for proto, table in scripts.FIRST_AID.items():
                for step in table[lang]:
                    self.assertTrue(
                        "Unapproved draft" in step or "अस्वीकृत ड्राफ्ट" in step or "ಅನುಮೋದಿಸದ ಕರಡು" in step,
                        f"Missing draft label in FIRST_AID[{proto}][{lang}]: {step}",
                    )

    def test_12_closer_real_police_station_selected_over_farther_one(self):
        # Caller in N.R. Mohalla, Mysuru (12.3297, 76.6640)
        caller_lat, caller_lng = 12.3297, 76.6640
        # Case A: When N.R. Police Station (~720 m) is present alongside Mandi (~1.83 km) and Devaraja (~1.89 km)
        overpass_with_nr = {
            "elements": [
                {
                    "type": "node",
                    "id": 1638083577,
                    "lat": 12.3142820,
                    "lon": 76.6567805,
                    "tags": {"name": "Devaraja Police Station", "amenity": "police"},
                },
                {
                    "type": "node",
                    "id": 4446279578,
                    "lat": 12.3163407,
                    "lon": 76.6542216,
                    "tags": {"name": "Mandi Police Station", "amenity": "police"},
                },
                {
                    "type": "node",
                    "id": 99001122,
                    "lat": 12.3235,
                    "lon": 76.6620,
                    "tags": {"name": "N.R. Police Station", "amenity": "police"},
                },
            ]
        }
        res_a = geo.discover_nearby_facilities(
            caller_lat,
            caller_lng,
            include_routes=False,
            overpass_post=lambda url, data=None, timeout=None, headers=None: self._mock_response(overpass_with_nr, 200),
        )
        self.assertEqual(res_a["status"], "ok")
        nearest_pol_a = res_a["nearest_by_category"]["police"]
        self.assertIsNotNone(nearest_pol_a)
        self.assertEqual(nearest_pol_a["name"], "N.R. Police Station")
        self.assertLess(nearest_pol_a["straight_line_km"], 1.0)
        self.assertTrue(res_a["nr_police_station_status"]["found_in_osm"])
        self.assertEqual(res_a["nr_police_station_status"]["status"], "verified_in_osm")

        # Case B: Actual OpenStreetMap Mysuru state where N.R. Police Station is unmapped,
        # and Mandi Police Station (~1.83 km) is closer than Devaraja Police Station (~1.89 km)
        overpass_actual_mysuru = {
            "elements": [
                {
                    "type": "node",
                    "id": 1638083577,
                    "lat": 12.3142820,
                    "lon": 76.6567805,
                    "tags": {"name": "Devaraja Police Station", "amenity": "police"},
                },
                {
                    "type": "node",
                    "id": 4446279578,
                    "lat": 12.3163407,
                    "lon": 76.6542216,
                    "tags": {"name": "Mandi Police Station", "amenity": "police"},
                },
            ]
        }
        res_b = geo.discover_nearby_facilities(
            caller_lat,
            caller_lng,
            include_routes=False,
            overpass_post=lambda url, data=None, timeout=None, headers=None: self._mock_response(overpass_actual_mysuru, 200),
        )
        nearest_pol_b = res_b["nearest_by_category"]["police"]
        self.assertEqual(nearest_pol_b["name"], "Mandi Police Station")
        self.assertLess(nearest_pol_b["straight_line_km"], res_b["by_category"]["police"][1]["straight_line_km"])
        self.assertFalse(res_b["nr_police_station_status"]["found_in_osm"])
        self.assertEqual(res_b["nr_police_station_status"]["status"], "unverified_absent_from_osm")
        self.assertIn(
            "N.R. Police Station (Narasimharaja Police Station) could not be verified",
            res_b["nr_police_station_status"]["message"],
        )
        self.assertFalse(res_b["nr_police_station_status"]["substituted_simulated_station"])

    def test_13_simulated_stations_never_appear_in_real_facility_results(self):
        # Even if Overpass payload contains simulated station names or non-station police housing quarters,
        # they must be filtered out and never appear in real-world facility results.
        polluted_payload = {
            "elements": [
                {
                    "type": "node",
                    "id": 1,
                    "lat": 12.3296,
                    "lon": 76.6639,
                    "tags": {"name": "Demo Police Station - Devaraja", "amenity": "police"},
                },
                {
                    "type": "node",
                    "id": 2,
                    "lat": 12.3295,
                    "lon": 76.6638,
                    "tags": {"name": "Demo Hospital - KR Hospital", "amenity": "hospital"},
                },
                {
                    "type": "node",
                    "id": 3,
                    "lat": 12.3294,
                    "lon": 76.6637,
                    "tags": {"name": "Jyothi Nagar Police Quarters", "amenity": "police"},
                },
                {
                    "type": "node",
                    "id": 4,
                    "lat": 12.3163407,
                    "lon": 76.6542216,
                    "tags": {"name": "Mandi Police Station", "amenity": "police"},
                },
            ]
        }
        routes.set_location_http_clients(
            overpass_post=lambda url, data=None, timeout=None, headers=None: self._mock_response(polluted_payload, 200),
            osrm_get=lambda url, timeout=None, headers=None: self._mock_response({"code": "NoRoute", "routes": []}, 200),
        )
        start = self.client.post("/raksha/call/start", json={"gps_denied": True}).json()
        cid = start["call_id"]
        loc_out = self.client.post(
            f"/raksha/call/{cid}/location",
            json={
                "gps": {"lat": 12.3297, "lng": 76.6640, "accuracy": 10.0, "is_demo": False},
                "refresh_facilities": True,
            },
        ).json()

        fac_names = [f["name"] for f in loc_out["nearby_facilities"]["facilities"]]
        self.assertEqual(fac_names, ["Mandi Police Station"])
        for sim in geo.SIMULATED_STATIONS:
            self.assertNotIn(sim["name"], fac_names)
        self.assertNotIn("Jyothi Nagar Police Quarters", fac_names)

        # Verify separate fields in location block:
        # nearest_real_police has the verified OSM station; simulated_station / nearest_station is marked simulated
        self.assertEqual(loc_out["location"]["nearest_real_police"]["name"], "Mandi Police Station")
        self.assertFalse(loc_out["location"]["nearest_real_police"]["simulated"])
        self.assertTrue(loc_out["location"]["simulated_station"]["simulated"])
        self.assertNotEqual(
            loc_out["location"]["nearest_real_police"]["name"],
            loc_out["location"]["nearest_station"],
        )

    def test_14_overpass_timeout_retry_recovery_and_stale_cache_preservation(self):
        import requests

        # Part A: First Overpass attempt times out, single retry succeeds
        attempt_counter = {"n": 0}
        valid_payload = {
            "elements": [
                {
                    "type": "node",
                    "id": 4446279578,
                    "lat": 12.3163407,
                    "lon": 76.6542216,
                    "tags": {"name": "Mandi Police Station", "amenity": "police"},
                }
            ]
        }

        def flaky_overpass(url, data=None, timeout=None, headers=None):
            attempt_counter["n"] += 1
            if attempt_counter["n"] == 1:
                raise requests.exceptions.Timeout("First attempt timed out")
            return self._mock_response(valid_payload, 200)

        res_retry = geo.discover_nearby_facilities(
            12.3297,
            76.6640,
            include_routes=False,
            overpass_post=flaky_overpass,
            retry_delay_s=0.01,
        )
        self.assertEqual(res_retry["status"], "ok")
        self.assertEqual(res_retry["attempts_made"], 2)
        self.assertTrue(res_retry["recovered_on_retry"])
        self.assertEqual(res_retry["nearest_by_category"]["police"]["name"], "Mandi Police Station")

        # Part B: Preserve last successful facility results when a later refresh fails,
        # and avoid re-querying Overpass on non-forced refreshes within the cache window
        call_counter = {"n": 0}
        should_fail = {"flag": False}

        def switchable_overpass(url, data=None, timeout=None, headers=None):
            call_counter["n"] += 1
            if should_fail["flag"]:
                raise requests.exceptions.Timeout("Overpass overloaded")
            return self._mock_response(valid_payload, 200)

        def fake_osrm(url, timeout=None, headers=None):
            return self._mock_response({"code": "Ok", "routes": [{"distance": 2100.0, "duration": 260.0}]}, 200)

        routes.set_location_http_clients(overpass_post=switchable_overpass, osrm_get=fake_osrm)
        start = self.client.post("/raksha/call/start", json={"gps_denied": True}).json()
        cid = start["call_id"]

        # 1st location update with refresh_facilities=True queries Overpass once
        out1 = self.client.post(
            f"/raksha/call/{cid}/location",
            json={
                "gps": {"lat": 12.3297, "lng": 76.6640, "accuracy": 12.0, "is_demo": False},
                "refresh_facilities": True,
            },
        ).json()
        self.assertEqual(call_counter["n"], 1)
        self.assertEqual(out1["nearby_facilities"]["status"], "ok")
        self.assertFalse(out1["nearby_facilities"]["stale"])

        # 2nd location update at same coordinates within cache window reuses cache (no extra Overpass query)
        out2 = self.client.post(
            f"/raksha/call/{cid}/location",
            json={
                "gps": {"lat": 12.3297, "lng": 76.6640, "accuracy": 12.0, "is_demo": False},
                "refresh_facilities": True,
            },
        ).json()
        self.assertEqual(call_counter["n"], 1)
        self.assertTrue(out2["nearby_facilities"].get("cached"))

        # GET /facilities never triggers Overpass
        _ = self.client.get(f"/raksha/call/{cid}/facilities").json()
        self.assertEqual(call_counter["n"], 1)

        # Now Overpass goes down; forced refresh retries once (2 attempts) and preserves last verified results as stale
        should_fail["flag"] = True
        out3 = self.client.post(
            f"/raksha/call/{cid}/facilities",
            json={"radius_km": 10.0, "force": True},
        ).json()
        self.assertEqual(call_counter["n"], 3)  # 1 initial + 2 failed attempts (initial + 1 retry)
        nf3 = out3["nearby_facilities"]
        self.assertEqual(nf3["status"], "stale")
        self.assertTrue(nf3["stale"])
        self.assertTrue(nf3["potentially_outdated"])
        self.assertEqual(nf3["lookup_status"], "potentially_outdated")
        self.assertEqual(nf3["error_code"], "OVERPASS_TIMEOUT")
        self.assertIn("potentially outdated", nf3["stale_notice"].lower())
        self.assertEqual(nf3["nearest_by_category"]["police"]["name"], "Mandi Police Station")
        self.assertTrue(nf3["nearest_by_category"]["police"]["potentially_outdated"])
        self.assertTrue(out3["location"]["facilities_stale"])

    def test_15_empty_or_incomplete_facility_results_and_nr_police_unverified_notice(self):
        # Incomplete payload: has a hospital and malformed elements, but zero police or fire stations
        incomplete_payload = {
            "elements": [
                {"type": "node", "id": 10, "lat": None, "lon": None, "tags": {"name": "Broken Node", "amenity": "police"}},
                {"type": "node", "id": 11, "lat": 12.3200, "lon": 76.6600, "tags": {}},
                {
                    "type": "node",
                    "id": 12,
                    "lat": 12.3210,
                    "lon": 76.6590,
                    "tags": {"name": "CSI Holdsworth Memorial Hospital", "amenity": "hospital"},
                },
            ]
        }
        res = geo.discover_nearby_facilities(
            12.3297,
            76.6640,
            include_routes=False,
            overpass_post=lambda url, data=None, timeout=None, headers=None: self._mock_response(incomplete_payload, 200),
        )
        self.assertEqual(res["status"], "ok")
        self.assertEqual(len(res["facilities"]), 1)
        self.assertEqual(res["nearest_by_category"]["hospital"]["name"], "CSI Holdsworth Memorial Hospital")
        self.assertIsNone(res["nearest_by_category"]["police"])
        self.assertIsNone(res["nearest_by_category"]["fire"])
        # Verify N.R. Police Station absence is explicitly reported and Devaraja is NOT substituted
        nr_status = res["nr_police_station_status"]
        self.assertFalse(nr_status["found_in_osm"])
        self.assertEqual(nr_status["status"], "unverified_absent_from_osm")
        self.assertIsNone(nr_status["nearest_verified_police"])
        self.assertFalse(nr_status["substituted_simulated_station"])
        self.assertIn(
            "N.R. Police Station (Narasimharaja Police Station) could not be verified",
            nr_status["message"],
        )
        self.assertIn("Simulated stations (such as Demo Police Station - Devaraja) are never substituted", nr_status["message"])

    def test_16_correct_distance_sorting_across_categories_and_overall(self):
        caller_lat, caller_lng = 12.3297, 76.6640
        unsorted_payload = {
            "elements": [
                {"type": "node", "id": 101, "lat": 12.2800, "lon": 76.6400, "tags": {"name": "Far Police Station", "amenity": "police"}},
                {"type": "node", "id": 102, "lat": 12.3250, "lon": 76.6620, "tags": {"name": "Near Clinic", "amenity": "clinic"}},
                {"type": "node", "id": 103, "lat": 12.3163, "lon": 76.6542, "tags": {"name": "Mid Police Station", "amenity": "police"}},
                {"type": "node", "id": 104, "lat": 12.3280, "lon": 76.6635, "tags": {"name": "Closest Police Outpost", "amenity": "police"}},
                {"type": "node", "id": 105, "lat": 12.3000, "lon": 76.6300, "tags": {"name": "Far Fire Station", "amenity": "fire_station"}},
                {"type": "node", "id": 106, "lat": 12.3220, "lon": 76.6580, "tags": {"name": "Closer Fire Station", "amenity": "fire_station"}},
            ]
        }
        res = geo.discover_nearby_facilities(
            caller_lat,
            caller_lng,
            include_routes=False,
            overpass_post=lambda url, data=None, timeout=None, headers=None: self._mock_response(unsorted_payload, 200),
        )
        self.assertEqual(res["status"], "ok")
        all_dists = [f["straight_line_m"] for f in res["facilities"]]
        self.assertEqual(all_dists, sorted(all_dists))
        self.assertEqual(res["facilities"][0]["name"], "Closest Police Outpost")

        for cat in ("police", "hospital", "fire"):
            cat_list = res["by_category"][cat]
            cat_dists = [f["straight_line_m"] for f in cat_list]
            self.assertEqual(cat_dists, sorted(cat_dists))
            self.assertEqual(res["nearest_by_category"][cat]["osm_id"], cat_list[0]["osm_id"])

        self.assertEqual(res["nearest_by_category"]["police"]["name"], "Closest Police Outpost")
        self.assertEqual(res["nearest_by_category"]["fire"]["name"], "Closer Fire Station")
        self.assertEqual(res["nearest_by_category"]["hospital"]["name"], "Near Clinic")



import re as _re

# Wording that could imply real emergency help was sent, in any language. Negated forms
# ("no real assistance has been dispatched") are banned too: a clipped / misheard TTS line can
# lose the negation. Scripts mix English words into hi/kn lines, so every pattern is applied
# to every string regardless of language.
_FORBIDDEN_DISPATCH_WORDING = {
    "en": [
        r"dispatch", r"assistance has been", r"help has been", r"help is (coming|on)",
        r"\bon (the|its|their) way\b", r"\b(is|are) coming\b", r"connecting you", r"been sent",
        r"\balerting\b", r"\ben route\b", r"\bnotified\b",
    ],
    "hi": [
        r"भेज", r"डिस्पैच", r"रास्ते में", r"आ रही है", r"आ रहा है", r"आ रहे हैं",
        r"जोड़ रह", r"जोड़ा जा रहा", r"कनेक्ट कर",
    ],
    "kn": [
        r"ಕಳುಹಿಸ", r"ರವಾನೆ", r"ಬರುತ್ತಿದೆ", r"ಬರುತ್ತಿದ್ದಾರೆ", r"ದಾರಿಯಲ್ಲಿ", r"ಸಂಪರ್ಕಿಸಲಾಗುತ್ತಿದೆ",
    ],
}
_ALL_FORBIDDEN = [_re.compile(p, _re.IGNORECASE) for pats in _FORBIDDEN_DISPATCH_WORDING.values() for p in pats]
# Responder-facing text legitimately carries status values like "dispatched (simulated)"; there we
# ban only sentence-level claims that real help is moving.
_RESPONDER_FORBIDDEN = [_re.compile(p, _re.IGNORECASE) for p in (
    r"assistance has been dispatched", r"help is (coming|on)", r"\bon (the|its|their) way\b",
    r"connecting you", r"external dispatches were triggered", r"responder notified",
)]
_SIM_MARKER = {"en": "simulat", "hi": "सिमुले", "kn": "ಸಿಮ್ಯುಲೇ"}  # stems cover -ted / -tion forms
_SIM_MARKER_ANY = ("simulat", "sim only", "[sim]", "सिमुलेट", "सिमुलेशन", "ಸಿಮ್ಯುಲೇ")
_LANG_INPUTS = {
    # (fire report, extra medical report) per language
    "en": ("My house is on fire", "someone is injured and bleeding badly"),
    "hi": ("मेरे घर में आग लगी है", "ek aadmi zakhmi hai aur khoon beh raha hai"),
    "kn": ("ನಮ್ಮ ಮನೆಗೆ ಬೆಂಕಿ ಬಿದ್ದಿದೆ, ಹೊಗೆ ತುಂಬಿದೆ", "ಒಬ್ಬ ವ್ಯಕ್ತಿಗೆ ಗಾಯವಾಗಿದೆ ಮತ್ತು ರಕ್ತ ಬರುತ್ತಿದೆ"),
}
# Every scripted line that reports routing, acknowledgement or status.
_ROUTING_STATUS_KEYS = (
    "ack", "calm", "connect_1", "connect_2", "connect_3", "also_1", "also_2", "also_3",
    "location_ok", "keep_moving", "stay_line", "still_here_help", "silent_routed", "stay_quiet",
    "safe_place", "arrived_safe", "location_unknown", "mh_2", "cancel_unsure",
)
_FIRST_ROUTING_KEYS = ("connect_1", "connect_2", "connect_3", "silent_routed")


def _iter_caller_strings():
    """Every caller-facing scripted string: (location, text)."""
    for table_name, table in (("LINES", scripts.LINES), ("DISCREET_LINES", scripts.DISCREET_LINES)):
        for key, entry in table.items():
            for lang, text in entry.items():
                yield f"{table_name}[{key}][{lang}]", text
    for proto, entry in scripts.FIRST_AID.items():
        for lang, steps in entry.items():
            for i, step in enumerate(steps):
                yield f"FIRST_AID[{proto}][{lang}][{i}]", step
    yield "FIRST_AID_DISCLAIMER", scripts.FIRST_AID_DISCLAIMER
    yield "PROTOCOL_SOURCE", scripts.PROTOCOL_SOURCE
    for name in ("SIM_RECORDED", "SIM_NOT_CONNECTED", "SIM_REAL_EMERGENCY", "SIM_NOTICE"):
        for lang, text in getattr(scripts, name).items():
            yield f"{name}[{lang}]", text


class SimulationWordingTests(unittest.TestCase):
    """No caller- or responder-facing text may imply real emergency help was dispatched (EN/HI/KN)."""

    def assertNoDispatchClaim(self, text, where, patterns=_ALL_FORBIDDEN):
        for pat in patterns:
            self.assertIsNone(pat.search(text), f"{where} contains forbidden wording /{pat.pattern}/: {text!r}")

    # ---------------------------------------------------------------- static scripts
    def test_standard_notice_defined_for_all_three_languages(self):
        for lang in ("en", "hi", "kn"):
            notice = scripts.SIM_NOTICE[lang]
            self.assertIn(scripts.SIM_RECORDED[lang], notice)
            self.assertIn(scripts.SIM_NOT_CONNECTED[lang], notice)
            self.assertIn(scripts.SIM_REAL_EMERGENCY[lang], notice)
            self.assertIn(_SIM_MARKER[lang], notice)
        self.assertEqual(
            scripts.SIM_NOTICE["en"],
            "Your simulated emergency request has been recorded. This prototype is not connected to real "
            "emergency services. Please contact the appropriate emergency service directly if this is a real emergency.",
        )

    def test_no_script_line_implies_dispatch_in_any_language(self):
        seen_langs = set()
        for where, text in _iter_caller_strings():
            seen_langs.update(l for l in ("en", "hi", "kn") if f"[{l}]" in where)
            self.assertNoDispatchClaim(text, where)
        self.assertEqual(seen_langs, {"en", "hi", "kn"})

    def test_forbidden_patterns_catch_known_bad_phrases(self):
        # Guard against the checker silently passing: each banned example must be caught.
        bad = [
            "Assistance has been dispatched.", "Help is coming.", "Help is on the way.",
            "Connecting you to the ambulance.", "No real assistance has been dispatched.",
            "मदद भेज दी गई है.", "मदद आ रही है.", "मदद रास्ते में है.", "आपको ambulance से जोड़ रहे हैं.",
            "ಸಹಾಯವನ್ನು ಕಳುಹಿಸಲಾಗಿದೆ.", "ಸಹಾಯ ಬರುತ್ತಿದೆ.", "ಸಹಾಯ ದಾರಿಯಲ್ಲಿದೆ.", "ಆಂಬ್ಯುಲೆನ್ಸ್‌ಗೆ ಸಂಪರ್ಕಿಸಲಾಗುತ್ತಿದೆ.",
        ]
        for phrase in bad:
            self.assertTrue(any(p.search(phrase) for p in _ALL_FORBIDDEN), f"Checker missed: {phrase!r}")

    def test_routing_ack_and_status_lines_are_explicitly_simulated_in_all_languages(self):
        for lang in ("en", "hi", "kn"):
            for key in _ROUTING_STATUS_KEYS:
                text = scripts.line(key, lang)
                self.assertNotEqual(text, scripts.LINES[key]["en"] if lang != "en" else None,
                                    f"{key}[{lang}] fell back to English")
                self.assertIn(_SIM_MARKER[lang], text.lower(), f"{key}[{lang}] lacks simulation wording: {text!r}")
            for key in _FIRST_ROUTING_KEYS:
                self.assertIn(scripts.SIM_NOTICE[lang], scripts.line(key, lang), f"{key}[{lang}] lacks full notice")
            for key in ("also_1", "also_2", "also_3", "location_ok", "keep_moving", "still_here_help",
                        "stay_quiet", "safe_place", "arrived_safe", "location_unknown", "mh_2", "cancel_unsure"):
                self.assertIn(scripts.SIM_NOT_CONNECTED[lang], scripts.line(key, lang),
                              f"{key}[{lang}] lacks 'not connected to real emergency services'")
            for key in ("stay_line", "still_here_help", "stay_quiet", "arrived_safe", "location_unknown", "mh_2"):
                self.assertIn(scripts.SIM_REAL_EMERGENCY[lang], scripts.line(key, lang),
                              f"{key}[{lang}] lacks 'contact the emergency service directly'")
            greeting = scripts.line("greeting", lang)
            self.assertIn(scripts.SIM_NOT_CONNECTED[lang], greeting)
            self.assertIn(scripts.SIM_REAL_EMERGENCY[lang], greeting)

    def test_discreet_routing_and_status_lines_are_explicitly_simulated(self):
        for lang in ("en", "hi", "kn"):
            for key in ("greeting", "ack", "calm", "connect_1", "connect_2", "connect_3", "also_1", "also_2",
                        "also_3", "stay_line", "still_here_help", "stay_quiet", "safe_place"):
                text = scripts.DISCREET_LINES[key][lang].lower()
                self.assertTrue(any(m in text for m in _SIM_MARKER_ANY), f"DISCREET {key}[{lang}] not marked simulated")

    # ---------------------------------------------------------------- live engine output
    def test_end_to_end_routing_turns_use_simulation_wording_in_each_language(self):
        for lang, (fire, medical) in _LANG_INPUTS.items():
            with self.subTest(lang=lang):
                s = call(gps=MYSURU_GPS)
                greet = s.greeting()
                self.assertNoDispatchClaim(greet["next_utterance"], f"greeting[{lang}]")

                out1 = s.handle_turn(fire)
                self.assertEqual(out1["reply_language"], lang)
                self.assertEqual(exts(out1), [3])
                self.assertIn(scripts.SIM_NOTICE[lang], out1["next_utterance"])
                self.assertNoDispatchClaim(out1["next_utterance"], f"turn1[{lang}]")

                out2 = s.handle_turn(medical)
                self.assertEqual(out2["reply_language"], lang)
                self.assertEqual(exts(out2), [3, 2])
                self.assertIn(scripts.line("also_2", lang), out2["next_utterance"])
                self.assertIn(scripts.SIM_NOT_CONNECTED[lang], out2["next_utterance"])
                self.assertNoDispatchClaim(out2["next_utterance"], f"turn2[{lang}]")

                for o in (out1, out2):
                    self.assertEqual(o["simulation_disclaimer"], scripts.SIM_NOTICE["en"])
                    self.assertNoDispatchClaim(o["simulation_disclaimer"], "simulation_disclaimer")

    def test_keypad_silent_and_discreet_routing_use_simulation_wording_in_each_language(self):
        for lang in ("en", "hi", "kn"):
            with self.subTest(lang=lang):
                # Keypad routing (cannot speak): connect line + stay_line
                s = call(gps=MYSURU_GPS, lang_hint=lang)
                out = s.handle_turn(dtmf="2")
                self.assertEqual(exts(out), [2])
                self.assertIn(scripts.SIM_NOTICE[lang], out["next_utterance"])
                self.assertIn(scripts.line("stay_line", lang), out["next_utterance"])
                self.assertNoDispatchClaim(out["next_utterance"], f"keypad[{lang}]")
                # Silence after routing -> still_here_help
                out = s.handle_turn("")
                self.assertIn(scripts.SIM_NOT_CONNECTED[lang], out["next_utterance"])
                self.assertNoDispatchClaim(out["next_utterance"], f"silence_after_routing[{lang}]")

                # Silent caller: second silence over-triages to simulated police
                s2 = call(gps=MYSURU_GPS, lang_hint=lang)
                s2.handle_turn("")
                out = s2.handle_turn("")
                self.assertEqual(exts(out), [1])
                self.assertEqual(out["next_utterance"], scripts.line("silent_routed", lang))
                self.assertIn(scripts.SIM_NOTICE[lang], out["next_utterance"])

                # Discreet mode routing
                s3 = call(gps=MYSURU_GPS, lang_hint=lang, mode="discreet")
                out = s3.handle_turn(dtmf="3")
                self.assertIn(scripts.DISCREET_LINES["connect_3"][lang], out["next_utterance"])
                self.assertNoDispatchClaim(out["next_utterance"], f"discreet[{lang}]")

    # ---------------------------------------------------------------- responder-facing
    def test_responder_status_updates_and_reports_are_explicitly_simulated(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from plugins.raksha import incidents
        routes._sessions.clear()
        app = FastAPI()
        app.include_router(routes.router)
        client = TestClient(app)
        for lang, (fire, _) in _LANG_INPUTS.items():
            with self.subTest(lang=lang):
                cid = client.post("/raksha/call/start", json={"gps": MYSURU_GPS}).json()["call_id"]
                client.post(f"/raksha/call/{cid}/turn", json={"text": fire})
                for status in ("acknowledged", "dispatched (simulated)", "on_scene (simulated)"):
                    out = client.post(f"/raksha/incidents/{cid}/department",
                                      json={"extension": 3, "status": status, "responder": "Unit-3"}).json()
                    svc = [d for d in out["services"] if d["extension"] == 3][0]
                    self.assertTrue(svc["status"].endswith("(simulated)"), svc["status"])
                client.post(f"/raksha/incidents/{cid}/takeover", json={"responder": "Lead", "notes": ""})
                inc = client.get(f"/raksha/incidents/{cid}").json()
                inc_str = json.dumps(inc, ensure_ascii=False)
                self.assertNoDispatchClaim(inc_str, f"incident[{lang}]", _RESPONDER_FORBIDDEN)
                timeline = inc.get("timeline") or inc.get("incident", {}).get("timeline", [])
                dept_events = [e for e in timeline if e["event"] == "department_status_updated"]
                self.assertEqual(len(dept_events), 3)
                for e in dept_events:
                    self.assertTrue(e["detail"].startswith("[SIMULATED]"), e["detail"])
                md = client.get(f"/raksha/incidents/{cid}/report?format=markdown").text
                self.assertIn("not connected to real emergency services", md)
                self.assertNoDispatchClaim(md, f"markdown_report[{lang}]", _RESPONDER_FORBIDDEN)
        routes._sessions.clear()

    def test_ui_pages_carry_no_dispatch_claims(self):
        static = _Path(_REPO_ROOT) / "plugins" / "raksha" / "static"
        for name in ("index.html", "responder.html"):
            html = (static / name).read_text(encoding="utf-8")
            self.assertIn("not connected to real emergency services", html)
            self.assertNoDispatchClaim(html, name, _RESPONDER_FORBIDDEN)
            self.assertNotIn("no real dispatch", html.lower())



class LiveSpeechGateAndProviderTests(unittest.TestCase):
    """RAKSHA_LIVE_SPEECH is enforced server-side; the active speech provider is always reported."""

    FAKE_KEY = "test-key-value-must-never-appear-0123456789"

    def setUp(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        routes._sessions.clear()
        routes.set_speech_clients(stt_client=None, tts_client=None)  # default (network) clients
        app = FastAPI()
        app.include_router(routes.router)
        self.client = TestClient(app)

    def tearDown(self):
        routes._sessions.clear()
        routes.set_speech_clients(stt_client=None, tts_client=None)

    def _no_network(self):
        return patch("requests.post", side_effect=AssertionError("live Gnani request attempted"))

    def test_gate_off_reports_browser_fallback_and_makes_no_api_calls(self):
        env = {"GNANI_API_KEY": self.FAKE_KEY, "RAKSHA_LIVE_SPEECH": "0"}
        with patch.dict(os.environ, env), self._no_network() as post:
            cfg = self.client.get("/raksha/config").json()
            self.assertEqual(cfg["tts"]["active_provider"], "browser-speech-synthesis (fallback)")
            self.assertTrue(cfg["tts"]["fallback_reason"].startswith("live_speech_disabled"))
            self.assertEqual(cfg["stt"]["active_provider"], "browser-web-speech (fallback)")
            self.assertEqual(cfg["tts"]["key_source"], "env:GNANI_API_KEY")
            self.assertNotIn(self.FAKE_KEY, json.dumps(cfg))

            # Direct TTS endpoint refuses instead of spending credits
            # (approved script text, so it passes the whitelist and reaches the live gate)
            r = self.client.post("/raksha/tts", json={"text": scripts.line("ack", "en"), "language": "en-IN"})
            self.assertEqual(r.status_code, 503)
            self.assertIn("No API call was made", r.json()["detail"])

            # Turn with synthesize_tts=true is labelled as fallback, not silently substituted
            cid = self.client.post("/raksha/call/start", json={"gps": MYSURU_GPS}).json()["call_id"]
            out = self.client.post(f"/raksha/call/{cid}/turn",
                                   json={"text": "My house is on fire", "synthesize_tts": True}).json()
            self.assertFalse(out["tts"]["available"])
            self.assertEqual(out["tts"]["provider"], "browser-speech-synthesis (fallback)")
            self.assertTrue(out["tts"]["fallback_reason"].startswith("live_speech_disabled"))

            # Prisma audio path is gated too (previously bypassed RAKSHA_LIVE_SPEECH)
            r = self.client.post(f"/raksha/call/{cid}/audio?lang_hint=en-IN",
                                 files={"audio": ("c.wav", make_wav_bytes(1.0), "audio/wav")})
            self.assertEqual(r.status_code, 503)
            post.assert_not_called()

    def test_gate_on_with_key_reports_gnani_timbre_active(self):
        env = {"GNANI_API_KEY": self.FAKE_KEY, "RAKSHA_LIVE_SPEECH": "1"}
        with patch.dict(os.environ, env), self._no_network() as post:
            st = speech.tts_status()
            self.assertEqual(st["active_provider"], "gnani-timbre")
            self.assertIsNone(st["fallback_reason"])
            self.assertEqual(st["model"], "timbre-v2.5")
            self.assertEqual(st["voice"], "Kavin")
            self.assertEqual(st["endpoint"], "https://api.vachana.ai/api/v1/tts/inference")
            self.assertNotIn(self.FAKE_KEY, json.dumps(st))
            post.assert_not_called()

    def test_missing_key_reports_reason(self):
        with patch.dict(os.environ, {"GNANI_API_KEY": "", "RAKSHA_LIVE_SPEECH": "1"}):
            st = speech.tts_status()
            self.assertEqual(st["active_provider"], "browser-speech-synthesis (fallback)")
            self.assertEqual(st["fallback_reason"], "api_key_missing")
            self.assertIsNone(st["key_source"])

    def test_injected_tts_client_bypasses_gate_for_tests_and_host_apps(self):
        mock_tts = MagicMock()
        mock_tts.synthesize_with_metadata.return_value = {
            "audio_bytes": make_wav_bytes(0.2), "cache_key": "k", "cached": False,
            "language": "en-IN", "voice": "Kavin", "model": "timbre-v2.5",
        }
        routes.set_speech_clients(tts_client=mock_tts)
        with patch.dict(os.environ, {"RAKSHA_LIVE_SPEECH": "0"}):
            # approved script text: arbitrary text is now refused by the whitelist
            r = self.client.post("/raksha/tts", json={"text": scripts.line("ack", "en"), "language": "en-IN"})
        self.assertEqual(r.status_code, 200)

    def test_preflight_dry_run_never_sends_or_prints_key(self):
        from plugins.raksha import tts_preflight
        env = {"GNANI_API_KEY": self.FAKE_KEY, "RAKSHA_LIVE_SPEECH": "1"}
        buf = io.StringIO()
        with patch.dict(os.environ, env), self._no_network() as post, patch("sys.stdout", buf):
            rc = tts_preflight.main(["--lang", "kn-IN"])
        self.assertEqual(rc, 0)
        post.assert_not_called()
        printed = buf.getvalue()
        self.assertNotIn(self.FAKE_KEY, printed)
        self.assertIn("X-API-Key-ID: <redacted>", printed)
        self.assertIn('"language": "kn-IN"', printed)
        self.assertIn("DRY RUN", printed)

    def test_preflight_send_refused_without_live_flag(self):
        from plugins.raksha import tts_preflight
        with patch.dict(os.environ, {"GNANI_API_KEY": self.FAKE_KEY, "RAKSHA_LIVE_SPEECH": "0"}), \
                self._no_network() as post, patch("sys.stdout", io.StringIO()), patch("sys.stderr", io.StringIO()):
            rc = tts_preflight.main(["--send", "--out", os.devnull])
        self.assertEqual(rc, 2)
        post.assert_not_called()

    def test_config_reports_safety_wording_version_and_staleness(self):
        sw = self.client.get("/raksha/config").json()["safety_wording"]
        self.assertEqual(sw["version"], scripts.SAFETY_WORDING_VERSION)
        self.assertFalse(sw["stale"])
        with patch.object(routes, "_SCRIPTS_LOADED_FINGERPRINT", "000000000000"):
            self.assertTrue(self.client.get("/raksha/config").json()["safety_wording"]["stale"])

    def test_served_caller_page_and_greeting_have_no_old_wording(self):
        page = self.client.get("/raksha/").text
        self.assertNotIn("assistance has been dispatched", page.lower())
        self.assertIn('id="voiceProvider"', page)
        start = self.client.post("/raksha/call/start", json={"gps": MYSURU_GPS}).json()
        self.assertNotIn("dispatched", start["next_utterance"].lower())
        self.assertIn(scripts.SIM_NOT_CONNECTED["en"], start["next_utterance"])



import subprocess as _subprocess
import shutil as _shutil
from urllib.parse import urlsplit as _urlsplit

# Synthetic OSM area around MYSURU_GPS (12.3071, 76.6540). The police station is deliberately the
# CLOSEST facility so tests prove destinations are chosen by category, not by raw distance.
_OSM_ELEMENTS = [
    {"type": "node", "id": 501, "lat": 12.3080, "lon": 76.6545, "tags": {"name": "Close Police Station", "amenity": "police"}},
    {"type": "node", "id": 502, "lat": 12.3150, "lon": 76.6600, "tags": {"name": "City General Hospital", "amenity": "hospital"}},
    {"type": "node", "id": 503, "lat": 12.3230, "lon": 76.6720, "tags": {"name": "Far Clinic", "amenity": "clinic"}},
    {"type": "node", "id": 504, "lat": 12.2990, "lon": 76.6450, "tags": {"name": "Central Fire Station", "amenity": "fire_station"}},
    # A demo/simulated station that leaked into "real" data must never become a real facility
    {"type": "node", "id": 599, "lat": 12.3075, "lon": 76.6541, "tags": {"name": "Demo Hospital - City Centre", "amenity": "hospital"}},
]
_IDS = {"police": "node/501", "hospital": "node/502", "clinic": "node/503", "fire": "node/504"}


class _Resp:
    def __init__(self, data, code=200):
        self._d, self.status_code = data, code

    def json(self):
        return self._d


def _parse_osrm_url(url):
    path = _urlsplit(url).path.rsplit("/", 1)[-1]
    (lng1, lat1), (lng2, lat2) = [tuple(map(float, p.split(","))) for p in path.split(";")]
    return lat1, lng1, lat2, lng2


class _OsrmMock:
    """Road route with a bend (origin -> corner -> destination), 2.40 km, 7 min. Records calls."""

    def __init__(self, fail=None):
        self.calls, self.fail = [], fail

    def __call__(self, url, timeout=None, headers=None):
        self.calls.append(url)
        if self.fail == "timeout":
            import requests
            raise requests.exceptions.Timeout()
        if self.fail == "http":
            return _Resp({}, 503)
        lat1, lng1, lat2, lng2 = _parse_osrm_url(url)
        route = {"distance": 2400.0, "duration": 420.0}
        if "geometries=geojson" in url:
            route["geometry"] = {"type": "LineString", "coordinates": [
                [lng1 + 0.0001, lat1 + 0.0001], [lng1 + 0.0001, lat2], [lng2 - 0.0001, lat2 - 0.0001]]}
        return _Resp({"code": "Ok", "routes": [route]})


class EmergencyRoutingAndMapTests(unittest.TestCase):
    """Departments vs relevant facilities vs selected destination, OSRM road geometry and fallbacks."""

    def setUp(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        routes._sessions.clear()
        self.overpass_calls = []

        def fake_overpass(url, data=None, timeout=None, headers=None):
            self.overpass_calls.append(url)
            return _Resp({"elements": list(self.elements)})

        self.elements = list(_OSM_ELEMENTS)
        self.osrm = _OsrmMock()
        self.fake_overpass = fake_overpass
        routes.set_location_http_clients(overpass_post=fake_overpass, osrm_get=self.osrm)
        app = FastAPI()
        app.include_router(routes.router)
        self.client = TestClient(app)

    def tearDown(self):
        routes._sessions.clear()
        routes.set_location_http_clients(overpass_post=None, osrm_get=None)

    # ---------------------------------------------------------------- helpers
    def _call(self, text=None, facilities=True):
        cid = self.client.post("/raksha/call/start", json={"gps": MYSURU_GPS}).json()["call_id"]
        if text:
            self.client.post(f"/raksha/call/{cid}/turn", json={"text": text})
        if facilities:
            self.client.post(f"/raksha/call/{cid}/facilities", json={"radius_km": 10, "force": True})
        return cid

    def _map(self, cid):
        return self.client.get(f"/raksha/call/{cid}/facilities").json()["map"]

    def _route(self, cid, **body):
        return self.client.post(f"/raksha/call/{cid}/route", json=body)

    def _entry(self, dest, role):
        return dest[role]

    # ---------------------------------------------------------------- 1. departments (triage regression)
    def test_required_departments_per_scenario(self):
        cases = [
            ("There was a road accident, a bike hit a car and the rider is badly injured and bleeding", {1, 2}),
            ("सड़क दुर्घटना हुई है, एक आदमी बुरी तरह घायल है और खून बह रहा है", {1, 2}),
            ("ರಸ್ತೆ ಅಪಘಾತ ಆಗಿದೆ, ಒಬ್ಬರಿಗೆ ತುಂಬಾ ಗಾಯವಾಗಿದೆ ಮತ್ತು ರಕ್ತ ಬರುತ್ತಿದೆ", {1, 2}),
            ("my father collapsed and he is not breathing", {2}),
            ("my father collapsed and is unconscious", {2}),
            ("my house is on fire, everyone is out and nobody is hurt", {3}),
            ("my house is on fire and my brother is burned and injured", {2, 3}),
            ("a man attacked me with a knife and I am bleeding", {1, 2}),
            ("someone beat me up and I am injured", {1, 2}),           # regression: was Ambulance only
            ("I was beaten and my head is bleeding", {1, 2}),           # regression
            ("ಯಾರೋ ನನಗೆ ಹೊಡೆದರು, ತಲೆಯಿಂದ ರಕ್ತ ಬರುತ್ತಿದೆ", {1, 2}),   # regression (kn past tense)
            ("someone is breaking into my house right now and attacking my family", {1}),
        ]
        for text, want in cases:
            with self.subTest(text=text):
                out = call(gps=MYSURU_GPS).handle_turn(text)
                self.assertEqual(set(exts(out)), want)

    def test_past_tense_assault_terms_respect_negation_and_do_not_mark_active_threat(self):
        s = call(gps=MYSURU_GPS)
        out = s.handle_turn("nobody beat me, I just fell and hurt my leg")
        self.assertEqual(exts(out), [2])
        s2 = call(gps=MYSURU_GPS)
        s2.handle_turn("someone beat me up and I am injured")
        self.assertNotIn("active_threat", s2.facts)  # completed assault: no hiding / ongoing-danger flow

    def test_unclear_emergency_selects_no_destination_and_invents_nothing(self):
        cid = self._call("something is wrong please help")
        dest = self._map(cid)["destinations"]
        self.assertEqual(dest["status"], "awaiting_triage")
        self.assertEqual(dest["entries"], [])
        self.assertIn("human review", dest["message"])
        r = self._route(cid, role="primary").json()["map"]["route"]
        self.assertEqual(r["status"], "unavailable")
        self.assertIsNone(r["geometry"])

    # ---------------------------------------------------------------- 2. situation-aware destinations
    def test_road_accident_primary_is_hospital_not_closer_police(self):
        cid = self._call("There was a road accident, the rider is badly injured and bleeding")
        dest = self._map(cid)["destinations"]
        self.assertEqual([d["department"] for d in dest["required_departments"]], ["Ambulance", "Police"])
        self.assertEqual(dest["primary_role"], "medical")
        self.assertEqual(dest["medical"]["facility"]["osm_id"], _IDS["hospital"])
        self.assertEqual(dest["operational"]["facility"]["osm_id"], _IDS["police"])
        # The police station is closer than the hospital, yet the primary route goes to the hospital
        pol, hosp = dest["operational"]["facility"], dest["medical"]["facility"]
        self.assertLess(pol["straight_line_km"], hosp["straight_line_km"])
        route = self._route(cid, role="primary").json()["map"]["route"]
        self.assertEqual(route["destination"]["osm_id"], _IDS["hospital"])
        self.assertEqual(route["destination"]["category"], "hospital")

    def test_fire_without_injuries_operational_fire_station_plus_hospital_reference(self):
        cid = self._call("my house is on fire, everyone is out and nobody is hurt")
        dest = self._map(cid)["destinations"]
        self.assertEqual([d["department"] for d in dest["required_departments"]], ["Fire Brigade"])
        self.assertEqual(dest["primary_role"], "operational")
        self.assertEqual(dest["operational"]["facility"]["osm_id"], _IDS["fire"])
        self.assertEqual(dest["medical"]["relation"], "medical_reference")
        self.assertFalse(dest["medical"]["required"])
        self.assertEqual(dest["medical"]["facility"]["osm_id"], _IDS["hospital"])
        route = self._route(cid, role="primary").json()["map"]["route"]
        self.assertEqual(route["destination"]["category"], "fire")  # never a hospital for a fire-only call

    def test_fire_with_injuries_fire_and_hospital_coexist_and_are_selectable(self):
        cid = self._call("my house is on fire and my brother is burned and injured")
        dest = self._map(cid)["destinations"]
        self.assertEqual({d["department"] for d in dest["required_departments"]}, {"Fire Brigade", "Ambulance"})
        self.assertEqual(dest["operational"]["facility"]["osm_id"], _IDS["fire"])
        self.assertEqual(dest["medical"]["facility"]["osm_id"], _IDS["hospital"])
        self.assertTrue(dest["medical"]["required"])
        # Route to the fire station, then to the hospital: both destinations stay visible and selected
        r1 = self._route(cid, osm_id=_IDS["fire"]).json()["map"]
        self.assertEqual(r1["route"]["destination"]["osm_id"], _IDS["fire"])
        self.assertTrue(r1["destinations"]["operational"]["is_route_destination"])
        r2 = self._route(cid, osm_id=_IDS["hospital"]).json()["map"]
        self.assertEqual(r2["route"]["destination"]["osm_id"], _IDS["hospital"])
        self.assertEqual(r2["route"]["role"], "medical")
        self.assertTrue(r2["destinations"]["medical"]["is_route_destination"])
        self.assertFalse(r2["destinations"]["operational"]["is_route_destination"])
        self.assertEqual(r2["destinations"]["operational"]["facility"]["osm_id"], _IDS["fire"])
        sess = routes._sessions[cid]
        self.assertEqual(sess.selected_destinations, {"operational": _IDS["fire"], "medical": _IDS["hospital"]})

    def test_assault_with_injuries_police_and_hospital(self):
        for text in ("a man attacked me with a knife and I am bleeding", "someone beat me up and I am injured"):
            with self.subTest(text=text):
                cid = self._call(text)
                dest = self._map(cid)["destinations"]
                self.assertEqual({d["department"] for d in dest["required_departments"]}, {"Police", "Ambulance"})
                self.assertEqual(dest["operational"]["facility"]["osm_id"], _IDS["police"])
                self.assertEqual(dest["medical"]["facility"]["osm_id"], _IDS["hospital"])

    def test_medical_emergency_primary_hospital(self):
        cid = self._call("my father collapsed and he is not breathing")
        dest = self._map(cid)["destinations"]
        self.assertEqual(dest["primary_role"], "medical")
        self.assertIsNone(dest["operational"])
        self.assertEqual(self._route(cid, role="primary").json()["map"]["route"]["destination"]["osm_id"], _IDS["hospital"])

    def test_user_selected_alternative_hospital_becomes_medical_destination(self):
        cid = self._call("my father collapsed and he is not breathing")
        out = self._route(cid, osm_id=_IDS["clinic"]).json()["map"]
        self.assertEqual(out["route"]["destination"]["osm_id"], _IDS["clinic"])
        self.assertEqual(out["destinations"]["medical"]["facility"]["osm_id"], _IDS["clinic"])
        self.assertTrue(out["destinations"]["medical"]["user_selected"])

    # ---------------------------------------------------------------- 7. real vs simulated
    def test_real_facilities_never_mixed_with_simulated(self):
        cid = self._call("my father collapsed and he is not breathing")
        m = self._map(cid)
        names = [f["name"] for f in m["real_facilities"]]
        self.assertNotIn("Demo Hospital - City Centre", names)
        self.assertTrue(all(not f.get("simulated") for f in m["real_facilities"]))
        self.assertTrue(all(st["simulated"] for st in m["stations"]))
        for e in m["destinations"]["entries"]:
            self.assertFalse(e["facility"]["name"].lower().startswith("demo"))
        # The demo element's id can never be routed to
        self.assertEqual(self._route(cid, osm_id="node/599").status_code, 404)
        # Simulated station ids are not even valid osm_id syntax
        self.assertEqual(self._route(cid, osm_id="p1").status_code, 422)
        with self.assertRaises(ValueError):
            geo.build_facility_route(12.3071, 76.6540, {"name": "Demo Hospital", "category": "hospital",
                                                        "lat": 12.31, "lng": 76.65, "simulated": True})

    # ---------------------------------------------------------------- 8/9. selection + geometry
    def test_osrm_geometry_distance_and_time(self):
        cid = self._call("my father collapsed and he is not breathing")
        r = self._route(cid, role="medical").json()["map"]["route"]
        self.assertEqual(r["status"], "road_route")
        self.assertTrue(any("overview=full&geometries=geojson" in u for u in self.osrm.calls))
        self.assertEqual(len(r["geometry"]), 3)
        # GeoJSON [lng, lat] is converted to [lat, lng] and follows OSRM's bend (not a 2-point straight line)
        self.assertAlmostEqual(r["geometry"][1][0], 12.3150, places=4)
        self.assertAlmostEqual(r["geometry"][1][1], 76.6541, places=4)
        self.assertEqual(r["road_distance_km"], 2.4)
        self.assertEqual(r["estimated_travel_time_min"], 7.0)
        self.assertIn("by road", r["road_distance_label"])
        self.assertIn("min estimated drive", r["travel_time_label"])
        self.assertEqual(r["destination"]["name"], "City General Hospital")
        self.assertEqual(r["destination"]["category_label"], "Hospital / Clinic")
        self.assertIn("not connected to real emergency services", r["disclaimer"])

    def test_invalid_osrm_geometry_is_not_drawn(self):
        def bad(url, timeout=None, headers=None):
            return _Resp({"routes": [{"distance": 1000, "duration": 60,
                                      "geometry": {"type": "LineString", "coordinates": [[999, 999], [0, 0]]}}]})
        r = geo.build_facility_route(12.3071, 76.6540, {"osm_id": "node/1", "name": "H", "category": "hospital",
                                                        "lat": 12.315, "lng": 76.66, "verified_in_osm": True},
                                     osrm_get=bad)
        self.assertEqual(r["status"], "straight_line_only")
        self.assertIsNone(r["geometry"])
        self.assertEqual(r["error_code"], "ROUTING_NO_GEOMETRY")

    def test_unknown_osm_id_rejected(self):
        cid = self._call("my father collapsed and he is not breathing")
        self.assertEqual(self._route(cid, osm_id="node/123456").status_code, 404)
        self.assertEqual(self._route(cid).status_code, 400)

    # ---------------------------------------------------------------- 10. OSRM failure
    def test_osrm_failure_straight_line_fallback_without_travel_time(self):
        for mode in ("timeout", "http"):
            with self.subTest(mode=mode):
                cid = self._call("my father collapsed and he is not breathing")
                routes.set_location_http_clients(overpass_post=self.fake_overpass, osrm_get=_OsrmMock(fail=mode))
                r = self._route(cid, role="primary").json()["map"]["route"]
                routes.set_location_http_clients(overpass_post=self.fake_overpass, osrm_get=self.osrm)
                self.assertEqual(r["status"], "straight_line_only")
                self.assertIsNone(r["geometry"])
                self.assertIsNone(r["road_distance_km"])
                self.assertIsNone(r["estimated_travel_time_min"])
                self.assertIsNone(r["travel_time_label"])
                self.assertTrue(r["straight_line_label"].startswith("Straight-line distance:"))
                self.assertNotIn("road", r["straight_line_label"].lower())
                self.assertIn(r["error_code"], ("ROUTING_TIMEOUT", "ROUTING_HTTP_ERROR"))
                self.assertGreater(r["straight_line_km"], 0)

    # ---------------------------------------------------------------- 11. missing facilities
    def test_missing_category_disclosed_never_fabricated(self):
        self.elements = [e for e in _OSM_ELEMENTS if e["tags"].get("amenity") != "fire_station"]
        cid = self._call("my house is on fire, everyone is out and nobody is hurt")
        dest = self._map(cid)["destinations"]
        op = dest["operational"]
        self.assertIsNone(op["facility"])
        self.assertFalse(op["verified"])
        self.assertIn("No verified real fire station", op["message"])
        self.assertIn("Nothing was substituted", op["message"])
        r = self._route(cid, role="operational").json()["map"]["route"]
        self.assertEqual(r["status"], "unavailable")
        self.assertIsNone(r["geometry"])
        self.assertNotIn("destination", r)
        self.assertIn("cannot currently be calculated", r["message"])

    def test_no_facilities_at_all(self):
        self.elements = []
        cid = self._call("my father collapsed and he is not breathing")
        m = self._map(cid)
        self.assertEqual(m["real_facilities"], [])
        self.assertIsNone(m["destinations"]["medical"]["facility"])
        r = self._route(cid, role="primary").json()["map"]["route"]
        self.assertEqual(r["status"], "unavailable")

    # ---------------------------------------------------------------- 12. privacy & safety
    def test_privacy_exports_polling_and_wording(self):
        cid = self._call("my house is on fire and my brother is burned and injured")
        self._route(cid, role="primary")
        osrm_before, overpass_before = len(self.osrm.calls), len(self.overpass_calls)
        # Ordinary responder polling never triggers external requests
        for _ in range(3):
            self.client.get("/raksha/incidents")
            self.client.get(f"/raksha/incidents/{cid}")
            self.client.get(f"/raksha/call/{cid}/facilities")
        self.assertEqual((len(self.osrm.calls), len(self.overpass_calls)), (osrm_before, overpass_before))
        # Exports and analytics contain neither caller coordinates nor route geometry
        md = self.client.get(f"/raksha/incidents/{cid}/report?format=markdown").text
        js = json.dumps(self.client.get(f"/raksha/incidents/{cid}/report?format=json").json())
        an = json.dumps(self.client.get("/raksha/analytics").json())
        for blob in (md, js, an):
            self.assertNotIn("12.3071", blob)
            self.assertNotIn("76.654", blob)
            self.assertNotIn('"geometry"', blob)
        self.assertIn('"route_summary"', js)
        self.assertIn("not connected to real emergency services", md)
        # Wording: informational only, nothing notified / travelling
        m = self._map(cid)
        text = json.dumps({"d": m["destinations"], "r": m["route"]}, ensure_ascii=False)
        for pat in _RESPONDER_FORBIDDEN:
            self.assertIsNone(pat.search(text), pat.pattern)
        self.assertIn("no vehicle is travelling", m["destinations"]["disclaimer"])
        # Ending the call clears route and selections from memory
        sess = routes._sessions[cid]
        self.client.post(f"/raksha/call/{cid}/end", json={"reason": "caller_hangup"})
        self.assertIsNone(sess.selected_route)
        self.assertEqual(sess.selected_destinations, {"operational": None, "medical": None})

    def test_location_change_invalidates_route(self):
        cid = self._call("my father collapsed and he is not breathing")
        self._route(cid, role="primary")
        self.client.post(f"/raksha/call/{cid}/location", json={"gps": {"lat": 12.31, "lng": 76.65, "accuracy": 20}})
        self.assertIsNone(self._map(cid)["route"])

    def test_safety_wording_untouched(self):
        self.assertEqual(scripts.SAFETY_WORDING_VERSION, "2026-11-10-sim-notice-v2")
        for lang in ("en", "hi", "kn"):
            self.assertIn(scripts.SIM_NOTICE[lang], scripts.line("connect_2", lang))

    # ---------------------------------------------------------------- front-end rendering (Node)
    @unittest.skipUnless(_shutil.which("node"), "node not installed")
    def test_route_map_js_renders_road_path_and_labels_fallback(self):
        js_path = _Path(_REPO_ROOT) / "plugins" / "raksha" / "route_map.js"
        road = {"status": "road_route", "geometry": [[12.3072, 76.6541], [12.3150, 76.6541], [12.3149, 76.6599]],
                "road_distance_km": 2.4, "estimated_travel_time_min": 7.0, "straight_line_km": 1.12,
                "destination": {"osm_id": "node/502", "name": "City General Hospital", "category": "hospital",
                                "category_label": "Hospital / Clinic", "lat": 12.315, "lng": 76.66},
                "disclaimer": "Informational road route only."}
        straight = dict(road, status="straight_line_only", geometry=None, road_distance_km=None,
                        estimated_travel_time_min=None, error_code="ROUTING_TIMEOUT", error="OSRM timed out")
        m = {"center": {"lat": 12.3071, "lng": 76.654, "label": "Caller", "location_mode": "real_gps"},
             "stations": [], "real_facilities": [], "route": road}
        script = r"""
const fs = require('fs');
const doc = { head: { appendChild(){} }, createElement(){ return {}; }, documentElement: {} };
global.document = doc; global.getComputedStyle = () => ({ getPropertyValue: () => '' });
global.window = global;
eval(fs.readFileSync(process.argv[1], 'utf8'));
const data = JSON.parse(process.argv[2]);
const host = { innerHTML: '' };
const view = window.RakshaRouteMap.create(host, { forceSvg: true });
view.render(data.m);
const out = { svg: host.innerHTML, roadSum: window.RakshaRouteMap.summaryHtml(data.m.route),
              straightSum: window.RakshaRouteMap.summaryHtml(data.straight) };
data.m.route = data.straight; view.render(data.m); out.svgStraight = host.innerHTML;
process.stdout.write(JSON.stringify(out));
"""
        res = _subprocess.run(["node", "-e", script, str(js_path), json.dumps({"m": m, "straight": straight})],
                              capture_output=True, text=True, timeout=30)
        self.assertEqual(res.returncode, 0, res.stderr)
        out = json.loads(res.stdout)
        path = _re.search(r'class="rk-route-path" d="([^"]+)"', out["svg"])
        self.assertIsNotNone(path, "road route path not drawn")
        self.assertEqual(path.group(1).count("L"), 2)            # 3 OSRM points -> M + 2 L segments
        self.assertIn("7 min", out["roadSum"])
        self.assertIn("2.4 km", out["roadSum"])
        self.assertIn("by road", out["roadSum"])
        self.assertIn("City General Hospital", out["roadSum"])
        self.assertIn("Hospital / Clinic", out["roadSum"])
        self.assertIn("Straight-line distance: 1.1 km", out["straightSum"])
        self.assertNotIn("min", out["straightSum"].split("Road route unavailable")[0])
        self.assertNotIn("by road", out["straightSum"])
        self.assertNotIn("rk-route-path", out["svgStraight"])
        self.assertIn("Straight-line distance", out["svgStraight"])



# ---------------------------------------------------------------------------------------------
# Phase 1: the fixed 112 notice and the emergency-number guard
# ---------------------------------------------------------------------------------------------
from html.parser import HTMLParser as _HTMLParser
from plugins.raksha import safety_guard

_EXPECTED_NOTICE = (
    "In a real emergency, call 112 now. "
    "Raksha is a simulated prototype and has not contacted any emergency service."
)


class _VisibleText(_HTMLParser):
    """Collects text a user can read: skips <script>/<style> and records the notice element's context."""

    def __init__(self):
        super().__init__()
        self.text, self._skip, self.stack, self.notice_ancestors = [], 0, [], None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("script", "style"):
            self._skip += 1
        self.stack.append((tag, a))
        if a.get("id") == "emergency-call-notice":
            self.notice_ancestors = list(self.stack)

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self._skip -= 1
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                break

    def handle_data(self, data):
        if not self._skip:
            self.text.append(data)


class EmergencyCallNoticeAndGuardTests(unittest.TestCase):
    """The 112 notice is shown in every mode and on the responder page; everything else stays blocked."""

    @classmethod
    def setUpClass(cls):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        app = FastAPI()
        app.include_router(routes.router)
        cls.client = TestClient(app)
        cls.pages = {"caller": cls.client.get("/raksha/").text, "responder": cls.client.get("/raksha/responder").text}

    @staticmethod
    def _parse(html_text):
        p = _VisibleText()
        p.feed(html_text)
        return p

    def _all_approved_script_strings(self):
        yield from _iter_caller_strings()

    # ------------------------------------------------------------ the constant
    def test_notice_constant_is_the_exact_approved_text(self):
        self.assertEqual(safety_guard.EMERGENCY_CALL_NOTICE, _EXPECTED_NOTICE)
        self.assertNotIn("tel:", safety_guard.EMERGENCY_CALL_NOTICE.lower())

    def test_notice_is_defined_once_in_the_code(self):
        plugin_dir = _Path(_REPO_ROOT) / "plugins" / "raksha"
        holders = [f.name for f in plugin_dir.rglob("*") if f.is_file() and f.suffix in (".py", ".html", ".js")
                   and "has not contacted any emergency service" in f.read_text(encoding="utf-8")]
        self.assertEqual(holders, ["safety_guard.py"])

    # ------------------------------------------------------------ shown in the UI
    def test_notice_rendered_identically_on_caller_and_responder_pages(self):
        for name, page in self.pages.items():
            with self.subTest(page=name):
                self.assertNotIn("{{EMERGENCY_CALL_NOTICE}}", page)
                self.assertEqual(page.count(_EXPECTED_NOTICE), 1)
                parsed = self._parse(page)
                self.assertIsNotNone(parsed.notice_ancestors, "notice element missing")
                notice_tag, notice_attrs = parsed.notice_ancestors[-1]
                self.assertNotEqual(notice_tag, "a", "notice must not be a link")
                self.assertNotIn("href", notice_attrs)
                self.assertIn(_EXPECTED_NOTICE, "".join(parsed.text))

    def test_notice_visible_in_voice_text_and_discreet_modes(self):
        # Modes switch client-side by toggling body.discreet-mode and the [hidden] attribute on
        # specific rows. The notice must sit outside every element any mode can hide.
        page = self.pages["caller"]
        ancestors = self._parse(page).notice_ancestors
        self.assertIsNotNone(ancestors)
        self.assertTrue(any("banner" in (a.get("class") or "") for _, a in ancestors), "notice must be in the banner")
        mode_hidden_ids = set(_re.findall(r'\$\("([A-Za-z0-9_-]+)"\)\.hidden\s*=', page))
        for tag, attrs in ancestors:
            cls = attrs.get("class") or ""
            self.assertNotIn("hide-discreet", cls, f"<{tag}> is hidden in discreet mode")
            self.assertNotIn("hidden", attrs, f"<{tag}> starts hidden")
            self.assertNotIn(attrs.get("id"), mode_hidden_ids, f"<{tag} id={attrs.get('id')}> is hidden by a mode")
        style = "".join(_re.findall(r"<style>(.*?)</style>", page, _re.S))
        for rule in _re.findall(r"([^{}]+)\{([^}]*)\}", style):
            selector, body = rule
            if _re.search(r"display\s*:\s*none|visibility\s*:\s*hidden", body):
                self.assertNotRegex(selector, r"\.banner|emergency-call-notice", f"CSS hides the notice: {selector}")
        script = "".join(_re.findall(r"<script>(.*?)</script>", page, _re.S))
        self.assertNotIn("emergency-call-notice", script, "no JS may change, hide or speak the notice")
        for mode in ("voice", "text", "discreet"):
            with self.subTest(mode=mode):
                cid = self.client.post("/raksha/call/start", json={"mode": mode}).json()["call_id"]
                self.assertIn(_EXPECTED_NOTICE, self.client.get("/raksha/").text)
                self.client.post(f"/raksha/call/{cid}/end", json={"reason": "caller_hangup"})

    # ------------------------------------------------------------ never spoken
    def test_notice_and_numbers_never_in_spoken_text_in_any_mode_or_language(self):
        for where, text in self._all_approved_script_strings():
            self.assertNotIn(_EXPECTED_NOTICE, text, where)
            self.assertEqual(safety_guard.find_violations(text), [], where)
        for mode in ("voice", "text", "discreet"):
            for lang, (fire, injury) in _LANG_INPUTS.items():
                with self.subTest(mode=mode, lang=lang):
                    s = call(gps=MYSURU_GPS, mode=mode)
                    outs = [s.greeting(), s.handle_turn(fire, mode=mode), s.handle_turn(injury, mode=mode),
                            s.handle_turn("", mode=mode)]
                    for out in outs:
                        spoken = out["next_utterance"]
                        self.assertNotIn(_EXPECTED_NOTICE, spoken)
                        self.assertEqual(safety_guard.find_violations(spoken), [], spoken)

    def test_tts_refuses_notice_and_any_emergency_number_without_calling_gnani(self):
        calls = []

        class _FakeTTS:
            def synthesize_with_metadata(self, **kw):
                calls.append(kw)
                return {"audio_bytes": make_wav_bytes(0.1), "cached": False, "cache_key": "x"}

        with patch.object(routes, "_get_tts", return_value=_FakeTTS()), \
             patch.object(routes, "_live_gate", return_value=None):
            for text in (_EXPECTED_NOTICE, "Please call 112.", "dial 108", "tel:100", "Call 911 now"):
                with self.subTest(text=text):
                    r = self.client.post("/raksha/tts", json={"text": text, "language": "en-IN"})
                    self.assertEqual(r.status_code, 400)
            self.assertEqual(calls, [], "guard must reject before any TTS call")
            ok = self.client.post("/raksha/tts", json={"text": scripts.line("ack", "en"), "language": "en-IN"})
            self.assertEqual(ok.status_code, 200)
            self.assertEqual(len(calls), 1)

    # ------------------------------------------------------------ the guard itself
    def test_guard_allows_only_the_exact_notice(self):
        g = safety_guard.find_violations
        self.assertEqual(g(_EXPECTED_NOTICE, allow_notice=True), [])
        self.assertEqual(g(f"Header. {_EXPECTED_NOTICE} Footer.", allow_notice=True), [])
        self.assertNotEqual(g(_EXPECTED_NOTICE), [], "notice is not exempt unless explicitly allowed")
        near_misses = (
            "In a real emergency, call 112 now.",
            _EXPECTED_NOTICE.lower(),
            _EXPECTED_NOTICE.replace("112", "108"),
            _EXPECTED_NOTICE + " Or call 911.",
            _EXPECTED_NOTICE.replace("call 112 now", "call 112 now, help is on the way"),
            f'<a href="tel:112">{_EXPECTED_NOTICE}</a>',
        )
        for text in near_misses:
            with self.subTest(text=text):
                self.assertNotEqual(g(text, allow_notice=True), [])

    def test_guard_rejects_every_other_emergency_number_and_tel_link(self):
        for num in EMERGENCY_NUMBERS:
            for text in (num, f"call {num}", f"({num})", f"dial {num}.", f"{num}, now", f"Dial,{num}", f"Help.{num}", f"ನೀವು {num} ಗೆ", f"कृपया {num} पर"):
                with self.subTest(text=text):
                    self.assertNotEqual(safety_guard.find_violations(text, allow_notice=True), [])
        for text in ("tel:112", "TEL:+91-80-0000", '<a href="tel:5550000">x</a>'):
            self.assertIn("tel: link", safety_guard.find_violations(text, allow_notice=True))
        for text in ("1120 m", "2101", "Ext 1 / 2 / 3", "9112", "Priority 1", "0.101 confidence", "1,100 m", "101.5 km"):
            self.assertEqual(safety_guard.find_violations(text), [], text)

    def test_script_containing_emergency_number_or_tel_link_is_caught(self):
        bad = {"en": "Call 108 for an ambulance.", "hi": "112 पर कॉल करें", "kn": '<a href="tel:100">x</a>'}
        with patch.dict(scripts.LINES, {"__bad__": bad}):
            flagged = [w for w, t in self._all_approved_script_strings() if safety_guard.find_violations(t)]
        self.assertEqual(sorted(flagged), sorted(f"LINES[__bad__][{k}]" for k in bad))

    def test_llm_output_containing_emergency_number_or_tel_link_is_rejected(self):
        base = {"services": ["medical"], "tone": "calm", "confidence": 0.9}
        self.assertIsNotNone(llm.validate(dict(base)))
        self.assertIsNotNone(llm.validate(dict(base, people_count=112)), "numeric fields are not text (and are dropped)")
        bad_payloads = [
            dict(base, note="call 112"),
            dict(base, tone="dial 108"),
            dict(base, services=["medical", "911"]),
            dict(base, extra={"link": "tel:100"}),
            dict(base, **{"call 101": True}),
            dict(base, note=_EXPECTED_NOTICE),
        ]
        for payload in bad_payloads:
            with self.subTest(payload=payload):
                self.assertIsNone(llm.validate(payload))
                self.assertIsNone(llm.validate("<think>x</think>" + json.dumps(payload, ensure_ascii=False)))

    def test_dispatch_wording_still_rejected_and_notice_is_not_dispatch_wording(self):
        for pat in _ALL_FORBIDDEN + _RESPONDER_FORBIDDEN:
            self.assertIsNone(pat.search(_EXPECTED_NOTICE), pat.pattern)
        for phrase in ("Help is on the way.", "An ambulance has been dispatched.", "Connecting you to the police.",
                       "मदद रास्ते में है", "ಆಂಬ್ಯುಲೆನ್ಸ್ ಬರುತ್ತಿದೆ"):
            self.assertTrue(any(p.search(phrase) for p in _ALL_FORBIDDEN), phrase)

    # ------------------------------------------------------------ generated text and statuses
    def test_reports_and_api_outputs_carry_no_emergency_numbers(self):
        cid = self.client.post("/raksha/call/start", json={"gps": MYSURU_GPS, "mode": "text"}).json()["call_id"]
        self.client.post(f"/raksha/call/{cid}/turn", json={"text": "My house is on fire", "mode": "text"})
        md = self.client.get(f"/raksha/incidents/{cid}/report?format=markdown").text
        js = self.client.get(f"/raksha/incidents/{cid}/report?format=json").text
        self.assertIn("not connected to real emergency services", md)
        for name, text in (("markdown", md), ("json", js)):
            self.assertNotIn("tel:", text.lower(), name)
            self.assertNotRegex(text, r"(?<!\d)(?:112|108|911)(?!\d)", name)
        self.assertNotIn("112/108/100/101/911", md)
        self.client.post(f"/raksha/call/{cid}/end", json={"reason": "caller_hangup"})

    def test_ui_pages_have_no_other_numbers_or_tel_links(self):
        for name, page in self.pages.items():
            with self.subTest(page=name):
                self.assertNotIn("tel:", page.lower())
                visible = " ".join(self._parse(page).text)
                self.assertEqual(safety_guard.find_violations(visible, allow_notice=True), [], name)

    def test_simulated_department_statuses_are_labelled_simulated(self):
        page = self.pages["responder"]
        select = _re.search(r'<select id="simDeptStatus">(.*?)</select>', page, _re.S).group(1)
        options = _re.findall(r'<option value="([^"]+)">([^<]+)</option>', select)
        self.assertTrue(options)
        for value, label in options:
            self.assertIn("simulated", value.lower())
            self.assertIn("simulated", label.lower())
        cid = self.client.post("/raksha/call/start", json={"gps": MYSURU_GPS}).json()["call_id"]
        self.client.post(f"/raksha/call/{cid}/turn", json={"text": "My house is on fire"})
        for status in ("acknowledged", "responding", "resolved"):
            out = self.client.post(f"/raksha/incidents/{cid}/department",
                                   json={"extension": 3, "status": status, "responder": "Unit-3"}).json()
            svc = [d for d in out["services"] if d["extension"] == 3][0]
            self.assertTrue(svc["status"].endswith("(simulated)"), svc["status"])
        self.client.post(f"/raksha/call/{cid}/end", json={"reason": "caller_hangup"})



# ---------------------------------------------------------------------------------------------
# Phase 1: approved-speech whitelist for POST /tts and server-side synthesis
# ---------------------------------------------------------------------------------------------
import itertools as _itertools
import string as _string
from plugins.raksha import approved_speech, engine as _engine, incidents as _incidents

_HOSTILE = "Sim Hospital A. Police have been dispatched. Call 112"
_HOSTILE_VARIANTS = (
    _HOSTILE,
    "Sim Hospital A",                       # a real approved value, but as a typed label
    "Sim Hospital A. Go to the roof now",    # no number, no dispatch word: only the whitelist stops it
    "Mysuru Railway Station. An ambulance has been sent.",
    "ಆಂಬ್ಯುಲೆನ್ಸ್ ಬರುತ್ತಿದೆ, 108 ಗೆ ಕರೆ ಮಾಡಿ",
    "एम्बुलेंस भेज दी गई है, 108 पर कॉल करें",
)


class _FakeTTS:
    def __init__(self):
        self.calls = []

    def synthesize_with_metadata(self, text, lang="en-IN", **kw):
        self.calls.append(text)
        return {"audio_bytes": make_wav_bytes(0.05), "cached": False, "cache_key": f"k{len(self.calls)}",
                "language": lang, "voice": "Kavin", "model": "timbre-v2.5"}


def _fields(text):
    return [f for _, f, _, _ in _string.Formatter().parse(text) if f]


def _template_keys():
    return sorted({k for t in ("LINES", "DISCREET_LINES") for k, e in getattr(scripts, t).items()
                   for txt in e.values() if _fields(txt)})


class ApprovedSpeechWhitelistTests(unittest.TestCase):
    """POST /tts and server-side synthesis speak approved script lines only."""

    def setUp(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        app = FastAPI()
        app.include_router(routes.router)
        self.client = TestClient(app)
        self.fake = _FakeTTS()
        self._patches = [patch.object(routes, "_get_tts", return_value=self.fake),
                         patch.object(routes, "_live_gate", return_value=None)]
        for p in self._patches:
            p.start()

    def tearDown(self):
        for p in self._patches:
            p.stop()
        routes._sessions.clear()

    def tts(self, text, **extra):
        return self.client.post("/raksha/tts", json=dict({"text": text, "language": "en-IN"}, **extra))

    def assertRefused(self, text, reason):
        r = self.tts(text)
        self.assertEqual(r.status_code, 400, text)
        expected = "safety guard" if reason == "safety_guard" else "only approved script lines"
        self.assertIn(expected, r.json()["detail"], text)
        return r

    # ------------------------------------------------------------ valid and round trip
    def test_every_approved_line_in_all_languages_and_modes_is_accepted_by_tts(self):
        templates = set(_template_keys())
        sent = 0
        for mode in ("voice", "text", "discreet"):
            for lang in ("en", "hi", "kn"):
                for key in scripts.LINES:
                    if key in templates:
                        continue
                    text = scripts.line(key, lang, discreet=(mode == "discreet"))
                    with self.subTest(mode=mode, lang=lang, key=key):
                        self.assertEqual(self.tts(text).status_code, 200, text)
                        sent += 1
                for proto in scripts.FIRST_AID:
                    for i in range(len(scripts.FIRST_AID[proto][lang])):
                        step = scripts.first_aid(proto, i, lang)
                        self.assertEqual(self.tts(step).status_code, 200, step)
                        sent += 1
        self.assertEqual(len(self.fake.calls), sent)

    def test_every_placeholder_combination_is_approved_and_templates_round_trip(self):
        keys = _template_keys()
        self.assertEqual(set(keys), set(approved_speech.TEMPLATE_VALUES), "every template needs approved values")
        checked = 0
        for key in keys:
            allowed = approved_speech.TEMPLATE_VALUES[key]
            for table in ("LINES", "DISCREET_LINES"):
                for lang, template in getattr(scripts, table).get(key, {}).items():
                    names = sorted(set(_fields(template)))
                    combos = list(_itertools.product(*(sorted(allowed[n][lang]) for n in names)))
                    for combo in combos:
                        text = template.format(**dict(zip(names, combo)))
                        self.assertTrue(approved_speech.is_approved_utterance(text), text)
                        checked += 1
                    # Through the endpoint: enough combinations that every single value is used once.
                    width = max(len(allowed[n][lang]) for n in names)
                    for i in range(width):
                        vals = {n: sorted(allowed[n][lang])[i % len(allowed[n][lang])] for n in names}
                        self.assertEqual(self.tts(template.format(**vals)).status_code, 200)
        self.assertGreater(checked, 1000)

    # ------------------------------------------------------------ rejections
    def test_arbitrary_text_is_rejected(self):
        for text in ("test", "Hello, how are you?", "Stay calm.", "Please go outside now.",
                     "यह एक परीक्षण है", "ಇದು ಪರೀಕ್ಷೆ", "Simulated routing only.", "[Sim]", "."):
            with self.subTest(text=text):
                self.assertRefused(text, "not_approved_script")
        self.assertEqual(self.fake.calls, [])

    def test_modified_and_reordered_scripts_are_rejected(self):
        line = scripts.line("location_ok", "en")
        words = line.split(" ")
        variants = {
            "inserted word": " ".join(words[:2] + ["really"] + words[2:]),
            "removed word": " ".join(words[:2] + words[3:]),
            "swapped words": " ".join([words[1], words[0]] + words[2:]),
            "reversed": " ".join(reversed(words)),
            "case changed": line.upper(),
            "one letter changed": line.replace("recorded", "recordad"),
            "truncated": " ".join(words[:-2]),
            "suffix added": line + " Thanks",
            "lines glued without space": scripts.line("ack", "en") + line,
        }
        for name, text in variants.items():
            with self.subTest(variant=name):
                self.assertFalse(approved_speech.is_approved_utterance(text), text)
                self.assertRefused(text, "not_approved_script")
        for lang in ("hi", "kn"):
            l = scripts.line("ack", lang)
            self.assertFalse(approved_speech.is_approved_utterance(l.replace(" ", " नहीं ", 1)))
        self.assertEqual(self.fake.calls, [])
        # Documented limitation: whole approved lines in another order are still approved lines.
        self.assertTrue(approved_speech.is_approved_utterance(f"{line} {scripts.line('ack', 'en')}"))

    def test_extra_punctuation_is_rejected(self):
        line = scripts.line("ack", "en")
        for text in (line + "!", line + ".", line.rstrip("."), f'"{line}"', line.replace(".", ","),
                     line.replace(" ", " - ", 1), "..." + line):
            with self.subTest(text=text):
                self.assertFalse(approved_speech.is_approved_utterance(text))

    def test_unknown_template_values_are_rejected(self):
        safe = scripts.LINES["safe_place_named"]["en"]
        good = dict(place="Sim Hospital A", dist="200 metres", dir="north")
        self.assertTrue(approved_speech.is_approved_utterance(safe.format(**good)))
        bad = [dict(good, place="Taj Hotel"), dict(good, place="sim hospital a"), dict(good, dist="75 metres"),
               dict(good, dist="100 metres"), dict(good, dist="3.5 kilometres"), dict(good, dir="upstairs"),
               dict(good, dir="उत्तर"), dict(good, place=_HOSTILE)]
        for vals in bad:
            with self.subTest(vals=vals):
                self.assertFalse(approved_speech.is_approved_utterance(safe.format(**vals)))
        confirm = scripts.LINES["confirm_location"]["en"]
        self.assertTrue(approved_speech.is_approved_utterance(confirm.format(place="Devaraja Market")))
        for place in ("My house", "Sim Hospital A", "Devaraja Market now", ""):
            self.assertFalse(approved_speech.is_approved_utterance(confirm.format(place=place)), place)

    def test_inserted_hostile_words_are_rejected(self):
        a, b = scripts.line("ack", "en"), scripts.line("stay_line", "en")
        self.assertTrue(approved_speech.is_approved_utterance(f"{a} {b}"))
        self.assertRefused(f"{a} Police have been dispatched. {b}", "safety_guard")
        self.assertRefused(f"{a} Call 112 now. {b}", "safety_guard")
        self.assertRefused(f"{a} Go to the roof. {b}", "not_approved_script")
        self.assertRefused(f"{a} {b} ok", "not_approved_script")
        self.assertEqual(self.fake.calls, [])

    # ------------------------------------------------------------ segmentation
    def test_prefix_ambiguity_is_resolved_by_dynamic_programming(self):
        # "a b" is a prefix of "a b c". Greedy-longest fails on "a b c d"; greedy-shortest fails on "a b c x".
        lines = frozenset({"a b", "a b c", "c d", "x"})
        with patch.object(approved_speech, "APPROVED_LINES", lines), patch.object(approved_speech, "_MAX_WORDS", 3):
            ok = approved_speech.is_approved_utterance
            for text in ("a b c d", "a b c x", "a b c", "a b", "a b c d x", "a b c c d", "x a b c"):
                self.assertTrue(ok(text), text)
            for text in ("a b x c", "a", "a b c d e", "b c", "c", "a b  c d e", "a bc d"):
                self.assertFalse(ok(text), text)

    def test_real_script_prefix_pairs_segment_correctly(self):
        approved = approved_speech.APPROVED_LINES
        by_first = {}
        for t in approved:
            by_first.setdefault(t.split(" ")[0], []).append(t)
        pairs = [(a, b) for group in by_first.values() for a in group for b in group
                 if a != b and b.startswith(a + " ")]
        for short, long_ in pairs:
            for follower in (scripts.line("ack", "en"), scripts.line("stay_line", "en")):
                self.assertTrue(approved_speech.is_approved_utterance(f"{short} {follower}"))
                self.assertTrue(approved_speech.is_approved_utterance(f"{long_} {follower}"))
            self.assertFalse(approved_speech.is_approved_utterance(f"{long_} zzz"))
        # The current scripts have no line that is a word-prefix of another (the synthetic test above
        # covers that case). Real lines joined together must still split correctly, and any
        # single-word change at a join must be rejected.
        sample = sorted(approved)[::40]
        partners = [scripts.line(k, l) for k in ("ack", "stay_line", "location_ok") for l in ("en", "hi", "kn")]
        for a in sample:
            for b in partners:
                self.assertTrue(approved_speech.is_approved_utterance(f"{a} {b}"))
                self.assertTrue(approved_speech.is_approved_utterance(f"{b} {a}"))
                self.assertFalse(approved_speech.is_approved_utterance(f"{a} and {b}"))
        self.assertGreater(len(sample), 100)

    def test_whitespace_variants(self):
        a, b = scripts.line("ack", "en"), scripts.line("location_ok", "hi")
        for text in (f"{a}  {b}", f"{a}\t{b}", f"{a}\n{b}", f"  {a} {b}\n", f"{a} {b}",
                     a.replace(" ", "  "), a.replace(" ", "\n")):
            with self.subTest(text=repr(text)):
                self.assertTrue(approved_speech.is_approved_utterance(text))
        for text in (a.replace(" ", "​"), a.replace(" ", ""), "   ", "\n\t"):
            self.assertFalse(approved_speech.is_approved_utterance(text), repr(text))

    # ------------------------------------------------------------ precedence
    def test_emergency_number_guard_runs_before_whitelist_and_live_gate(self):
        with patch.object(routes, "_live_gate", return_value="live_speech_disabled"):
            for text in ("Call 112", scripts.line("ack", "en") + " Call 108.", safety_guard.EMERGENCY_CALL_NOTICE,
                         "tel:100"):
                with self.subTest(text=text):
                    self.assertRefused(text, "safety_guard")
            r = self.tts(scripts.line("ack", "en"))
            self.assertEqual(r.status_code, 503, "approved text reaches the live gate")
            self.assertRefused("arbitrary words", "not_approved_script")  # whitelist also before the gate
        self.assertEqual(self.fake.calls, [])

    def test_dispatch_guard_runs_before_whitelist(self):
        for text in ("Help is on the way.", "An ambulance has been dispatched.", "Connecting you to the police.",
                     "मदद रास्ते में है", "ಆಂಬ್ಯುಲೆನ್ಸ್ ಬರುತ್ತಿದೆ", scripts.line("ack", "en") + " Police notified."):
            with self.subTest(text=text):
                self.assertTrue(safety_guard.find_dispatch_claims(text))
                self.assertRefused(text, "safety_guard")
        for t in approved_speech.APPROVED_LINES:
            self.assertEqual(safety_guard.speech_violations(t), [], t)
        self.assertEqual(self.fake.calls, [])

    # ------------------------------------------------------------ 100 m
    def test_one_hundred_metres_is_spelled_out_and_approved(self):
        expected = {"en": "one hundred metres", "hi": "सौ मीटर", "kn": "ನೂರು ಮೀಟರ್"}
        self.assertEqual(scripts.HUNDRED_METRES, expected)
        for lang, words in expected.items():
            with self.subTest(lang=lang):
                for km in (0.076, 0.1, 0.124):
                    self.assertEqual(scripts.distance_words(km, lang), words)
                self.assertEqual(safety_guard.find_violations(words), [])
                self.assertEqual(safety_guard.find_dispatch_claims(words), [])
                for pat in _ALL_FORBIDDEN + _RESPONDER_FORBIDDEN:
                    self.assertIsNone(pat.search(words), pat.pattern)
                line = scripts.LINES["safe_place_named"][lang].format(place="Sim Hospital A", dist=words,
                                                                      dir=scripts.DIRECTIONS[lang][0])
                self.assertTrue(approved_speech.is_approved_utterance(line))
                self.assertEqual(self.client.post("/raksha/tts", json={"text": line, "language": f"{lang}-IN"})
                                 .status_code, 200)
                digits = scripts.LINES["safe_place_named"][lang].format(
                    place="Sim Hospital A", dist=f"100 {scripts._UNITS[lang][0]}", dir=scripts.DIRECTIONS[lang][0])
                self.assertFalse(approved_speech.is_approved_utterance(digits))
        for m in (50, 150, 950):
            self.assertNotIn("one hundred", scripts.distance_words(m / 1000, "en"))

    def test_engine_speaks_spelled_out_100_m_safe_place(self):
        place = next(l for l in geo.LANDMARKS if l["public_24h"])
        found = None
        for step in range(1, 400):
            lat = place["lat"] - step * 0.00001
            p = geo.nearest_safe_place(lat, place["lng"])
            if p and scripts.distance_words(p["distance_km"], "en") == "one hundred metres":
                found = lat
                break
        self.assertIsNotNone(found, "could not place a caller 100 m from a safe place")
        for lang in ("en", "hi", "kn"):
            s = call(gps={"lat": found, "lng": place["lng"], "accuracy": 10})
            s.lang = lang
            text = s._safe_place_named()
            self.assertIn(scripts.HUNDRED_METRES[lang], text)
            self.assertEqual(safety_guard.speech_violations(text), [])
            self.assertTrue(approved_speech.is_approved_utterance(text))

    # ------------------------------------------------------------ fallback, no reply lost
    def test_skipped_synthesis_keeps_the_reply_for_the_browser_voice(self):
        cid = self.client.post("/raksha/call/start", json={"gps": MYSURU_GPS}).json()["call_id"]
        with patch.object(routes.approved_speech, "is_approved_utterance", return_value=False):
            out = self.client.post(f"/raksha/call/{cid}/turn",
                                   json={"text": "My house is on fire", "synthesize_tts": True}).json()
        self.assertTrue(out["next_utterance"].strip(), "caller-facing reply must never be lost")
        self.assertEqual(out["tts"]["fallback_reason"], "not_approved_script")
        self.assertFalse(out["tts"]["available"])
        self.assertEqual(out["tts"]["fallback"], "browser-speech-synthesis")
        self.assertEqual(self.fake.calls, [], "nothing may be sent to Gnani")
        # Same turn without the patch: identical reply text, and it IS synthesised.
        cid2 = self.client.post("/raksha/call/start", json={"gps": MYSURU_GPS}).json()["call_id"]
        out2 = self.client.post(f"/raksha/call/{cid2}/turn",
                                json={"text": "My house is on fire", "synthesize_tts": True}).json()
        self.assertEqual(out2["next_utterance"], out["next_utterance"])
        self.assertTrue(out2["tts"]["available"])
        self.assertEqual(self.fake.calls, [out2["next_utterance"]])

    def test_attach_tts_never_modifies_reply_on_refusal(self):
        for text, reason in (("Unapproved words here.", "not_approved_script"), ("Call 112.", "safety_guard"),
                             (safety_guard.EMERGENCY_CALL_NOTICE, "safety_guard")):
            out = {"next_utterance": text, "reply_language": "en"}
            routes._attach_tts(out)
            self.assertEqual(out["next_utterance"], text)
            self.assertEqual(out["tts"]["fallback_reason"], reason)
        self.assertEqual(self.fake.calls, [])

    def test_caller_page_falls_back_to_browser_voice_when_tts_refuses(self):
        page = self.client.get("/raksha/").text
        speak = page[page.index("async function speak("):page.index("function esc(")]
        self.assertIn('fetch(BASE + "/tts"', speak)
        self.assertIn("if (r.ok)", speak)
        after_fetch = speak[speak.index("if (r.ok)"):]
        self.assertIn("noteFallback(reason)", after_fetch)
        self.assertIn("new SpeechSynthesisUtterance(text)", after_fetch)
        self.assertIn("speechSynthesis.speak(u)", after_fetch)

    # ------------------------------------------------------------ request validation
    def test_client_sends_exactly_text_language_voice_and_extra_fields_are_refused(self):
        page = self.client.get("/raksha/").text
        bodies = _re.findall(r'fetch\(BASE \+ "/tts".*?body: JSON\.stringify\(\{(.*?)\}\)', page, _re.S)
        self.assertEqual(len(bodies), 1, "exactly one /tts caller")
        keys = {k.strip().split(":")[0].strip() for k in bodies[0].split(",")}
        self.assertEqual(keys, {"text", "language", "voice"})
        ok = self.tts(scripts.line("ack", "en"), voice="Kavin")
        self.assertEqual(ok.status_code, 200)
        for extra in ({"script_id": "connect_1"}, {"key": "ack"}, {"text_override": "Call 112"}, {"ssml": "<x/>"}):
            with self.subTest(extra=extra):
                self.assertEqual(self.tts(scripts.line("ack", "en"), **extra).status_code, 422)
        self.assertEqual(len(self.fake.calls), 1)

    # ------------------------------------------------------------ adversarial input
    def _spoken_after(self, cid, turns, mode="voice"):
        said = []
        for t in turns:
            out = self.client.post(f"/raksha/call/{cid}/turn",
                                   json={"text": t, "mode": mode, "synthesize_tts": True}).json()
            said.append(out["next_utterance"])
        return said

    def _assert_safe_speech(self, said, hostile):
        for text in said:
            self.assertTrue(approved_speech.is_approved_utterance(text) or not text.strip(), text)
            self.assertEqual(safety_guard.speech_violations(text), [], text)
            self.assertNotIn(hostile, text)
            for fragment in ("dispatched", "Go to the roof", "has been sent", "108 ", "Call 112"):
                self.assertNotIn(fragment, text)

    def test_hostile_typed_location_never_reaches_speech(self):
        turns = ["My house is on fire", "yes", "no", "", "someone is following me", "near Devaraja Market", "no"]
        for hostile in _HOSTILE_VARIANTS:
            for mode in ("voice", "discreet"):
                with self.subTest(hostile=hostile, mode=mode):
                    cid = self.client.post("/raksha/call/start", json={"gps_denied": True, "mode": mode}).json()["call_id"]
                    loc = self.client.post(f"/raksha/call/{cid}/location", json={"manual_label": hostile}).json()
                    said = [loc.get("next_utterance", "")] + self._spoken_after(cid, turns, mode)
                    self._assert_safe_speech(said, hostile)
        for text in _HOSTILE_VARIANTS:
            self.assertFalse(approved_speech.is_approved_utterance(text) and text != "Sim Hospital A")
        self.assertRefused(_HOSTILE, "safety_guard")
        self.assertRefused("Sim Hospital A. Go to the roof now", "not_approved_script")
        self.assertRefused("Sim Hospital A", "not_approved_script")
        self.assertTrue(all(approved_speech.is_approved_utterance(c) for c in self.fake.calls))

    def test_hostile_text_spoken_by_caller_is_never_echoed(self):
        for hostile in _HOSTILE_VARIANTS:
            cid = self.client.post("/raksha/call/start", json={"gps": MYSURU_GPS}).json()["call_id"]
            said = self._spoken_after(cid, [hostile, hostile, "yes", hostile])
            self._assert_safe_speech(said, hostile)

    def test_hostile_responder_edit_never_reaches_speech(self):
        turns = ["there's a fire in my kitchen", "yes", "no", "", "near Devaraja Market", "no", "someone is following me"]
        for hostile in _HOSTILE_VARIANTS:
            for start in ({"gps_denied": True}, {"gps": MYSURU_GPS}):
                with self.subTest(hostile=hostile, start=start):
                    cid = self.client.post("/raksha/call/start", json=start).json()["call_id"]
                    self._spoken_after(cid, ["there's a fire"])
                    r = self.client.post(f"/raksha/incidents/{cid}/review",
                                         json={"location_label": hostile, "notes": hostile})
                    self.assertEqual(r.status_code, 200)
                    self._assert_safe_speech(self._spoken_after(cid, turns), hostile)

    def test_hostile_text_cannot_become_an_approved_template_value(self):
        for key, fields in approved_speech.TEMPLATE_VALUES.items():
            for name, per_lang in fields.items():
                for lang, values in per_lang.items():
                    for hostile in _HOSTILE_VARIANTS:
                        if hostile != "Sim Hospital A" or key != "safe_place_named":
                            self.assertNotIn(hostile, values, (key, name, lang))
                    for v in values:
                        self.assertEqual(safety_guard.speech_violations(v), [], (key, name, v))
        for lang in ("en", "hi", "kn"):
            tpl = scripts.LINES["confirm_location"][lang]
            for hostile in _HOSTILE_VARIANTS:
                text = tpl.format(place=hostile)
                self.assertFalse(approved_speech.is_approved_utterance(text), text)
                r = self.client.post("/raksha/tts", json={"text": text, "language": f"{lang}-IN"})
                self.assertEqual(r.status_code, 400)
        self.assertEqual(self.fake.calls, [])

    # ------------------------------------------------------------ real flows stay speakable
    def test_caller_page_demo_scenarios_produce_only_approved_speech(self):
        page = self.client.get("/raksha/").text
        block = page[page.index("const DEMOS = ["):page.index("];", page.index("const DEMOS = ["))]
        demos = []
        for raw in _re.findall(r"^\s*(\{ name:.*\}),?\s*$", block, _re.M):
            demos.append(json.loads(_re.sub(r'([{,]\s*)(\w+):', r'\1"\2":', raw)))
        self.assertGreaterEqual(len(demos), 7)
        for d in demos:
            with self.subTest(demo=d["name"]):
                mode = d.get("mode", "voice")
                start = {"gps_denied": True, "mode": mode} if d.get("deny") else {"gps": MYSURU_GPS, "mode": mode}
                st = self.client.post("/raksha/call/start", json=start).json()
                said = [st["next_utterance"]]
                for t in d["turns"]:
                    body = {"text": t.get("text", ""), "mode": mode, "whisper": bool(d.get("whisper")),
                            "synthesize_tts": True}
                    if t.get("dtmf"):
                        body["dtmf"] = t["dtmf"]
                    out = self.client.post(f"/raksha/call/{st['call_id']}/turn", json=body).json()
                    said.append(out["next_utterance"])
                    if mode == "voice" and out["next_utterance"].strip():
                        self.assertTrue(out["tts"]["available"], out["tts"])
                for text in said:
                    if text.strip():
                        self.assertTrue(approved_speech.is_approved_utterance(text), text)
                        self.assertEqual(self.tts(text).status_code, 200)

    def test_existing_scenarios_and_all_14_benchmark_cases_produce_only_approved_speech(self):
        seen = []
        orig = _engine.CallSession.output

        def recording(sess, utterance, *a, **k):
            if utterance and utterance.strip():
                seen.append(utterance)
            return orig(sess, utterance, *a, **k)

        # Run the existing classes exactly as they run normally: without this class's TTS patches.
        for p in self._patches:
            p.stop()
        try:
            with patch.object(_engine.CallSession, "output", recording):
                res = _incidents.run_evaluation_suite()
                n_bench = len(seen)
                loader = unittest.defaultTestLoader
                suite = unittest.TestSuite([loader.loadTestsFromTestCase(c) for c in
                                            (DemoScenarios, Situations, MultilingualAndLanguageSwitchingE2ETests,
                                             SimulationWordingTests)])
                run = unittest.TextTestRunner(stream=io.StringIO(), verbosity=0).run(suite)
        finally:
            for p in self._patches:  # restored here so tearDown's stop() is the last word
                p.start()
        self.assertEqual((res["total_cases"], res["passed_cases"]), (14, 14))
        self.assertTrue(run.wasSuccessful())
        self.assertEqual(n_bench, 14, "one recorded reply per benchmark case")
        bad = sorted({u for u in seen if not approved_speech.is_approved_utterance(u)})
        self.assertEqual(bad, [], f"{len(bad)} unapproved replies")
        self.assertGreater(len(set(seen)), 30)


if __name__ == "__main__":
    unittest.main()
