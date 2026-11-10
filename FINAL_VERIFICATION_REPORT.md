# Raksha: Final Verification Report

> **Simulation: not connected to real emergency services.** Raksha has not contacted or dispatched any
> real emergency responder.

**Last updated:** 10 November 2026
**Code verified:** commit `96430ba` (Phase 1) plus documentation updates
**Paths:** relative to the project folder (the folder that contains `raksha_app.py`)

## 1. Summary

| Kind of evidence | Result |
|---|---|
| Automated tests (mocked integrations) | **143 / 143 passing** (`RAKSHA_LIVE_SPEECH=0 python3 -m unittest tests.test_raksha`, about 5.6 s) |
| Internal benchmark (14 cases written by the project) | 14 / 14 passing. Internal only, not an independent evaluation. See [EVALUATION_REPORT.md](EVALUATION_REPORT.md). |
| Live Gnani verification | 6 / 6 calls succeeded on 10 November 2026 (3 Timbre TTS, 3 Prisma STT), first attempt, no retries |
| Evon (LLM fallback) | Not deployed. Tested only against mocks. |
| Real browser, microphone and speakers | Not yet tested (manual checklist in section 9) |

The three kinds of evidence are different and must not be mixed up: **mocked tests** show that the code
handles the simulated responses the tests use; the **internal benchmark** checks triage on 14 hand-written cases; the
**live verification** shows that six real calls to Gnani worked once with scripted text.

## 2. Automated tests: 143 passing

All external services (Gnani Prisma and Timbre, Evon, OpenStreetMap Overpass and Nominatim, OSRM) are
mocked. The tests need no network and no API key.

| Test class | Tests | What it covers |
|---|---:|---|
| `DemoScenarios` | 8 | End-to-end demo calls |
| `Situations` | 17 | Triage situations (fire, medical, threats, silence, prank, cancel, mental health, etc.) |
| `Geo` | 3 | Haversine distance and demo stations |
| `Api` | 1 | HTTP API flow |
| `PrismaSTTTests` | 3 | STT request building, audio validation, error handling without leaking the key |
| `TimbreTTSTests` | 2 | TTS parameters, caching |
| `EvonLLMTests` | 4 | `<think>` stripping, strict JSON, rejecting advice fields, fallback when unavailable |
| `MultilingualAndLanguageSwitchingE2ETests` | 6 | EN / HI / KN audio pipeline (mocked), mid-call language switching |
| `SafetyAndPrivacyTests` | 2 | No emergency numbers in scripts; no audio or location kept after a call |
| `PlatformUpgradePhase1To5Tests` | 6 | Modes, confidence, incident timeline, dashboard actions, reports, analytics |
| `LocationIntelligenceAndFacilityTests` | 16 | GPS / manual location, facility lookup, retries, stale results, no invented facilities |
| `SimulationWordingTests` | 9 | No wording implying real dispatch, in any language or page |
| `LiveSpeechGateAndProviderTests` | 8 | Live-speech switch enforced on the server; provider reporting; preflight never prints the key |
| `EmergencyRoutingAndMapTests` | 20 | Destination choice per scenario, OSRM routes and fallback, map script |
| `EmergencyCallNoticeAndGuardTests` | 14 | 112 notice on all pages and modes; emergency-number guard; LLM output guard |
| `ApprovedSpeechWhitelistTests` | 24 | Approved-speech whitelist, hostile input, guard order, 100 m wording, no reply lost |
| **Total** | **143** | |

## 3. Live Gnani verification (10 November 2026)

Six live calls, each made once, all successful on the first attempt, with no retries. Endpoint host for
both APIs: `api.vachana.ai` (Timbre `POST /api/v1/tts/inference`, Prisma `POST /stt/v3`), confirmed before
sending. Audio was kept in memory only. Text sent: the approved `greeting` line from `scripts.py` in each
language.

| API | Model | Voice | Language | Prisma mode | HTTP | Result |
|---|---|---|---|---|---|---|
| Timbre TTS | timbre-v2.5 | Kavin | English | n/a | 200 | Success |
| Prisma STT | prisma-v2.5 | n/a | English | `transcribe` | 200 | Success |
| Timbre TTS | timbre-v2.5 | Kavin | Hindi | n/a | 200 | Success |
| Prisma STT | prisma-v2.5 | n/a | Hindi | `transcribe` | 200 | Success |
| Timbre TTS | timbre-v2.5 | Kavin | Kannada | n/a | 200 | Success |
| Prisma STT | prisma-v2.5 | n/a | Kannada | `verbatim` | 200 | Success |

Measured latency: Timbre about 1.6 to 2.1 s per greeting; Prisma about 0.6 s. Timbre returned 16 kHz mono
16-bit WAV, about 12 to 13 s of audio per greeting (384 to 405 KB).

**Transcript differences (Prisma output compared with the greeting sent):**
- **English:** 29 of 29 words matched. Differences were limited to case and punctuation.
- **Hindi:** `सिमुलेटेड` was transcribed as `सिम्युलेटेड`; `emergency` (written in Latin letters in the
  script) was transcribed as `इमरजेंसी`; punctuation was dropped, and a comma was added before `आपकी`.
- **Kannada:** `ಪ್ರೊಟೊಟೈಪ್` was transcribed as `ಪ್ರೋಟೋಟೈಪ್`; punctuation was dropped.

These are spelling and script differences, not changes of meaning.

**This was a synthetic, scripted TTS-to-STT round-trip test using approved greetings. It does not
establish speech recognition accuracy for real callers, accents, background noise, phone-quality audio
or distressed speech.**

Finding from the live test: Timbre's WAV header reports a placeholder data length (`0xFFFFFFFF`), so a
standard WAV reader computes a wrong duration. Prisma handled the audio correctly. Browser playback of
this audio has not been verified.

## 4. Speech integration (as implemented)

- **Prisma STT** (`speech.py`, `PrismaSTT`): `POST https://api.vachana.ai/stt/v3`, multipart form with
  `language_code` (`en-IN`, `hi-IN`, `kn-IN`), `model` (`prisma-v2.5` by default), `format`
  (`transcribe` for English and Hindi, `verbatim` for Kannada, `codemix` when requested) and the WAV file.
  Audio is checked in memory (not empty, at most 10 MB and 30 s, known format) and converted to 16 kHz
  mono 16-bit; it is never written to disk.
- **Timbre TTS** (`speech.py`, `TimbreTTS`): `POST https://api.vachana.ai/api/v1/tts/inference`, JSON with
  `text`, `model` (`timbre-v2.5`), `voice` (`Kavin`), `language`, `speed` (1.0), `sample_rate` (16000) and
  WAV output. Results are cached in memory by SHA-256 and served at `GET /raksha/tts/{cache_key}`.
- **Key handling:** the Gnani key is read only from environment variables or `.env`
  (`GNANI_API_KEY`, optionally `GNANI_PRISMA_API_KEY` / `GNANI_TIMBRE_API_KEY`). `.env` is git-ignored.
  `/raksha/config` reports where the key comes from, never its value. Tests check that the key never
  appears in pages, status responses, error messages or preflight output.
- **Live-speech switch:** unless `RAKSHA_LIVE_SPEECH` is `1`/`true` and a key is set, the server makes no
  Gnani calls; `/raksha/tts` and `/raksha/call/{call_id}/audio` return `503` and the browser voice is used.
  The caller page always shows which voice is in use.

## 5. Safety mechanisms

- **112 notice.** `EMERGENCY_CALL_NOTICE` in `safety_guard.py` is the only text allowed to mention an
  emergency number. The server inserts it as static text on the caller page (Voice, Text and Discreet
  modes) and the responder dashboard. It is not spoken, not sent to TTS, not produced by the LLM, and not
  a `tel:` link. Discreet mode shows it visually with no audio.
- **Safety guard** (`safety_guard.py`): rejects 112, 108, 100, 101, 911 (as standalone numbers) and `tel:`
  links in scripts, spoken text, LLM output and reports; rejects dispatch-sounding wording in English,
  Hindi and Kannada (negated forms included) in anything spoken. It is pattern-based and cannot catch
  every possible unsafe phrasing.
- **Approved-speech whitelist** (`approved_speech.py`): before any server-side synthesis (`POST /raksha/tts`
  and replies to `/turn` and `/audio`), the text must split completely into approved lines from
  `scripts.py`, with template values limited to approved lists. Order of checks: safety guard, whitelist,
  live-speech switch, synthesis. If server-side synthesis is skipped, the reply text is kept and the
  browser voice can speak it. `POST /raksha/tts` refuses unknown request fields with `422`.
- **Scripted replies only.** Every caller-facing line comes from `scripts.py`. The LLM (when configured)
  may only return a strict classification; responses containing advice, free text, emergency numbers or
  `tel:` links are rejected.
- **Simulated statuses.** Department statuses are always stored with "(simulated)"; the dashboard offers
  connected, acknowledged, dispatched and on-scene, all labelled simulated.

## 6. Triage, incidents and handover

- Rule-based triage (`triage.py`, `engine.py`) re-evaluates category, severity, priority, injuries,
  active threat, third-party caller and confidence on every turn, in English, Hindi, Kannada, romanised
  and code-mixed text, with negation handling (for example "no fire") that still treats "not breathing"
  as an emergency.
- Unclear calls are flagged for a human (`needs_human`) rather than being treated as confidently
  classified. Evon would only be asked when rules cannot decide, and it is not deployed.
- **Duplicate flags** (`incidents.py`): two active incidents within 30 minutes that share a department (or
  category) and are within 0.6 km or name the same landmark / area are flagged as possible duplicates.
  They are never merged.
- **Human takeover, responder review, simulated department status** through the responder dashboard.
- **Handover report:** an exportable structured report (Markdown or JSON) that a human can pass on. It is
  not an integration with 112 or any dispatch system. Precise coordinates and route geometry are left out.

## 7. Location and routing

- Location from browser GPS (accuracy graded; poor fixes flagged), a typed location, or a landmark / area
  named by the caller. Invalid coordinates are rejected.
- **Simulated demo stations** ("Demo …" near Mysuru, generated "Sim …" elsewhere) are used for simulated
  routing only and are never shown as real facilities or used as route destinations.
- **Real facilities** from OpenStreetMap (Overpass API, Nominatim fallback) within 10 km, expanding to
  25 km if none are found; sorted by Haversine distance. Overpass is retried once at most; on failure the
  last good result is kept and marked stale. No facility, name or address is ever invented.
- **Road routes** from the public OSRM server to one selected facility. If OSRM fails, only a labelled
  straight line is drawn and no travel time is given. Travel times are estimates without traffic.
- **Map:** Leaflet with OpenStreetMap tiles; SVG fallback when Leaflet cannot load.
- Real-facility lookup sends caller coordinates to public OpenStreetMap and OSRM servers; the caller page
  discloses this.

## 8. Storage and privacy

- All sessions, incidents, analytics and callbacks are held **in memory** in the server process:
  `MAX_SESSIONS = 500` active calls, a 2-hour inactivity timeout, and 30 minutes for dropped-call
  callbacks. **Everything is lost when the server restarts.** There is no database.
- Caller audio is processed in memory and never written to disk. Ending a call clears its location and
  route from memory.

## 9. Manual tests still required

1. Start the app (see the README quick start) and open the caller page in **Chrome and Edge**.
2. In Text, Voice and Discreet modes, check the banner and the 112 notice are visible.
3. With a key and `RAKSHA_LIVE_SPEECH=1` (consumes credits): microphone permission prompt, recording,
   transcription, Timbre playback (including the WAV header issue above), interrupting playback, and the
   browser-voice fallback when Gnani is off.
4. Discreet mode with a screen reader: check how the `role="alert"` banner is announced.
5. Responder dashboard: takeover, review, simulated status, Markdown and JSON report export.
6. Real facility lookup and route map with network access, including the SVG fallback with Leaflet
   blocked.
7. Native-speaker review of all Hindi and Kannada text.

## 10. Limitations

1. All emergency dispatch and responder coordination are simulated.
2. Incident storage is in memory only and is lost on restart.
3. Evon is not deployed.
4. The 14-case multilingual benchmark is internal and not an independent evaluation.
5. The approved-speech whitelist approves individual lines, not their order.
6. Browser voice speech is not filtered by the server-side whitelist on the client.
7. `tts_preflight.py` is not covered by the approved-speech whitelist.
8. Dispatch-related patterns exist in both `safety_guard.py` and the tests. Changes must be mirrored.
9. Hindi and Kannada script text, including the 100-metre wording, has not been reviewed by native
   speakers.
10. The Discreet-mode banner uses `role="alert"`. Screen-reader announcement behaviour requires manual
    testing and remains unverified.
11. Timbre's WAV header reports a placeholder data length (`0xFFFFFFFF`). Browser playback has not been
    verified.
12. Real microphone recording and speaker playback in Chrome and Edge remain unverified.
13. Code-mixed speech has not been tested live.
14. Timbre v3.0 and Prisma v3.0 have not been tested live.
15. Other voices have not been tested live.
16. The full web application has not been verified with live speech enabled.
17. Real-world caller transcription accuracy has not been evaluated.
18. No authentication, authorisation or rate limiting; run locally only.
19. Facility lookup and routing depend on public OpenStreetMap and OSRM servers.
