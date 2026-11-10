# Raksha: Multilingual Emergency Triage Prototype (Simulation)

> **SIMULATION ONLY. NOT CONNECTED TO REAL EMERGENCY SERVICES.**
> Raksha is an academic / internship prototype. It never dials an emergency number, never contacts
> police, fire or ambulance services, and never dispatches anyone. Every "department", "status" and
> "routing" shown in the app is simulated. In a real emergency, call 112.

Raksha helps a caller report an emergency in **English (`en-IN`), Hindi (`hi-IN`) or Kannada (`kn-IN`)**,
including romanised and code-mixed text. It structures what the caller says (category, severity,
priority, location, injuries, threats), shows it to a responder on a dashboard, and produces a
**handover report: an exportable structured report that a human can pass on**. It is not an
integration with 112 or with any dispatch system.

Status as of 10 November 2026: 143 automated tests passing (mocked integrations), 14/14 on an internal
benchmark, and one live round-trip verification of Gnani Timbre TTS and Prisma STT in all three
languages (6 calls). See [FINAL_VERIFICATION_REPORT.md](FINAL_VERIFICATION_REPORT.md) and
[EVALUATION_REPORT.md](EVALUATION_REPORT.md).

---

## Quick start

### Prerequisites
- Python 3.9 or newer, and `pip`.
- Internet access for `pip install` (PyPI).
- A modern browser (Chrome or Edge) for the web pages.
- No Gnani key, GPU or Evon model is needed to run the app or the tests. Without a key, replies are
  spoken with the browser's own voice.

### Install and run (all paths relative to this folder)
```bash
python3 -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                 # Windows: copy .env.example .env
python3 raksha_app.py
```

Then open:
- Caller page (Voice, Text and Discreet modes): <http://127.0.0.1:8010/raksha/>
- Responder dashboard: <http://127.0.0.1:8010/raksha/responder>
- Configuration and status (no secrets): <http://127.0.0.1:8010/raksha/config>

The host and port come from `RAKSHA_HOST` (default `127.0.0.1`) and `RAKSHA_PORT` (default `8010`).
Environment variables are read when the server starts: restart it after changing `.env`.

### Configuration (`.env`)
`.env` is git-ignored. Never commit it, and never put keys in any other file.
- `RAKSHA_LIVE_SPEECH` stays **off** (`false`) by default. While it is off, the server makes **no** calls to
  Gnani: `/raksha/tts` and `/raksha/call/{call_id}/audio` return `503`, and the browser voice is used.
- To use Gnani speech, put your own key in `GNANI_API_KEY` in `.env` (the key is read only from
  environment variables or `.env`), set `RAKSHA_LIVE_SPEECH=1`, and restart. Live calls use API credits.
- `RAKSHA_LLM_URL` stays empty unless you have deployed Evon yourself (see
  [deploy/README_EVON_DEPLOY.md](deploy/README_EVON_DEPLOY.md)). Raksha works without it.

### Run the tests
```bash
RAKSHA_LIVE_SPEECH=0 python3 -m unittest tests.test_raksha
```
Expected: `Ran 143 tests` and `OK`. All Gnani, Evon, OpenStreetMap and OSRM calls in the tests are mocked;
the tests need no network and no key.

### Optional: check the exact Timbre request without sending it
```bash
python3 -m plugins.raksha.tts_preflight --lang en-IN
```
Prints the request with the key redacted; sends nothing. (`--send` makes one live, billable request and
also needs `RAKSHA_LIVE_SPEECH=1`. Note that `tts_preflight.py` is not covered by the approved-speech
whitelist; see Limitations.)

---

## Architecture

```
Browser (index.html: Voice / Text / Discreet)        Browser (responder.html)
        |  JSON over HTTP                                     |
        v                                                     v
FastAPI router /raksha  (plugins/raksha/routes.py)  --  in-memory sessions (max 500)
        |
        +-- engine.py      CallSession: per-turn triage, location, routing, incident record
        |     +-- triage.py    rule-based classification (EN / HI / KN, negation handling)
        |     +-- scripts.py   ALL caller-facing text (approved lines, first-aid drafts)
        |     +-- llm.py       optional Evon classification fallback (not deployed)
        +-- location.py    GPS / manual location, Haversine, OpenStreetMap facilities, OSRM routes
        +-- incidents.py   duplicate flags, handover report, analytics, internal benchmark
        +-- speech.py      Gnani Prisma STT + Timbre TTS clients (live only when enabled)
        +-- safety_guard.py    112 notice; emergency-number, tel: and dispatch-wording checks
        +-- approved_speech.py whitelist of approved spoken lines for server-side TTS
```

### How a turn works
1. The caller types, taps or speaks. Speech is transcribed by Gnani Prisma (when live speech is on) or by
   the browser's speech recognition.
2. `triage.py` rules classify the turn. If the rules cannot decide and `RAKSHA_LLM_URL` is set, `llm.py`
   may ask Evon for a **classification only** (strict JSON; any free text, advice, emergency number or
   `tel:` link is rejected). Evon is not deployed, so in practice the rules decide, and uncertain calls
   are flagged for a human (`needs_human`).
3. The reply is assembled **only** from approved lines in `scripts.py`. No AI-generated text is ever
   spoken or shown to the caller.
4. If live speech is on, the reply is synthesised by Gnani Timbre (voice Kavin) only after it passes the
   safety guard and the approved-speech whitelist. Otherwise the browser voice speaks it.

### Speech safety
- **112 notice.** One fixed constant, `EMERGENCY_CALL_NOTICE` in `plugins/raksha/safety_guard.py`:
  "In a real emergency, call 112 now. Raksha is a simulated prototype and has not contacted any emergency
  service." The server inserts it as static text into the caller page (all three modes) and the
  responder dashboard. It is never spoken, never sent to TTS, never produced by the LLM, and never a
  `tel:` link.
- **Safety guard** (`safety_guard.py`). Blocks the numbers 112, 108, 100, 101 and 911 and any `tel:` link
  everywhere except that one notice, and blocks wording that sounds like real dispatch ("help is on the
  way", Hindi and Kannada equivalents, including negated forms) in anything that will be spoken. It is a
  pattern check: it reduces risk but cannot catch every possible unsafe phrasing.
- **Approved-speech whitelist** (`approved_speech.py`). Built at start-up from `LINES`, `DISCREET_LINES`
  and `FIRST_AID` in all three languages, with each template expanded over explicitly approved values
  (place names from the fixed landmark, area and demo-station lists; distances; compass directions).
  `POST /raksha/tts` and server-side synthesis for `/turn` and `/audio` accept text only if it splits
  completely into approved lines. Checks run in this order: safety guard, whitelist, live-speech
  setting, synthesis. It checks individual lines, not their order, and it does not filter the browser's
  own voice.

### Location and routing
- Location comes from browser GPS (with an accuracy rating), a typed location, or a landmark / area
  named by the caller. GPS accuracy is graded and poor fixes are flagged.
- **Simulated demo stations** (named "Demo …" near Mysuru, or generated "Sim …" stations elsewhere) are
  used for simulated department routing. They are kept separate from real facilities and can never be a
  route destination.
- **Real nearby facilities** (hospitals and clinics, police stations, fire stations) are looked up from
  OpenStreetMap through the Overpass API (with a Nominatim fallback), within 10 km and expanding to 25 km
  if nothing is found. Results are sorted by Haversine straight-line distance. Overpass is retried at most
  once; on failure the last good result is kept and marked stale. Nothing is invented: if nothing is
  found, the app says so.
- **Road routes** to one selected facility come from the public OSRM server. If OSRM fails, only a dashed
  straight line is shown, labelled as such, with no travel time. Travel times are estimates without
  traffic.
- **Map.** Leaflet with OpenStreetMap tiles (loaded from cdnjs). If Leaflet cannot load, the same data is
  drawn as an SVG fallback.
- Using real facilities sends the caller's coordinates to the public Overpass and OSRM servers, and map
  tiles reveal the viewed area to the tile server. The app discloses this on the caller page.

### Storage
Everything is held **in memory** in the server process: at most `MAX_SESSIONS = 500` active calls
(sessions expire after 2 hours of inactivity; dropped-call callbacks after 30 minutes). All incidents,
analytics and callbacks are **lost when the server restarts**. There is no database. Caller audio is
processed in memory and never written to disk.

---

## API endpoints (prefix `/raksha`)

Checked against `plugins/raksha/routes.py`. Request bodies are JSON unless noted.

| Method | Path | Purpose and main fields |
|---|---|---|
| `GET` | `/raksha/` | Caller page (Voice, Text, Discreet) |
| `GET` | `/raksha/responder` | Responder dashboard |
| `GET` | `/raksha/assets/route_map.js` | Shared map script (Leaflet with SVG fallback) |
| `GET` | `/raksha/config` | Status: languages, modes, speech provider in use and why, Evon status, safety-wording version. No secrets. |
| `POST` | `/raksha/call/start` | Start a session. `gps {lat, lng, accuracy, is_demo}`, `gps_denied`, `lang_hint`, `mode` (`voice`/`text`/`discreet`). Returns `503` when 500 sessions are active. |
| `POST` | `/raksha/call/{call_id}/turn` | One caller turn. `text`, `stt_confidence`, `dtmf`, `whisper`, `lang_hint`, `mode`, `synthesize_tts` |
| `POST` | `/raksha/call/{call_id}/audio` | Audio turn: WAV upload (raw or multipart) → Prisma STT → triage → optional Timbre. Query: `lang_hint`, `whisper`, `code_mixed`, `synthesize_tts`. Returns `503` unless live speech is enabled. |
| `POST` | `/raksha/call/{call_id}/location` | Update location. `gps`, `denied`, `manual_label`, `refresh_facilities`, `radius_km` |
| `POST` | `/raksha/call/{call_id}/facilities` | Look up real nearby facilities (OpenStreetMap, OSRM). Optional `radius_km`, `max_radius_km`, `include_routes`, `force` |
| `GET` | `/raksha/call/{call_id}/facilities` | Facilities already found for this session (no new lookup) |
| `POST` | `/raksha/call/{call_id}/route` | Road route to one real facility. `osm_id` or `category` (`hospital`/`police`/`fire`), optional `role` |
| `POST` | `/raksha/call/{call_id}/end` | End the call. `reason`: `caller_hangup`, `human_takeover` or `dropped` |
| `POST` | `/raksha/tts` | Synthesise one approved reply with Timbre. Body: exactly `text`, `language`, `voice` are used by the page; unknown fields return `422`; text failing the guard or whitelist returns `400`; `503` when live speech is off |
| `GET` | `/raksha/tts/{cache_key}` | Cached WAV for the browser's audio player |
| `GET` | `/raksha/callbacks` | Dropped calls waiting for a callback (in memory, 30 minutes) |
| `GET` | `/raksha/incidents` | All active incidents, sorted by priority, with duplicate flags |
| `GET` | `/raksha/incidents/{call_id}` | One incident in full |
| `POST` | `/raksha/incidents/{call_id}/takeover` | Human takeover. `responder`, `notes` |
| `POST` | `/raksha/incidents/{call_id}/department` | Simulated department status. `extension` (1 police, 2 ambulance, 3 fire), `status`, `responder`. Every status is stored with the suffix "(simulated)". |
| `POST` | `/raksha/incidents/{call_id}/review` | Responder correction. `category`, `severity` (`low`/`medium`/`high`/`critical`), `location_label`, `notes`, `status` |
| `GET` | `/raksha/incidents/{call_id}/report` | Handover report. Query `format=markdown` or `format=json` |
| `GET` | `/raksha/analytics` | Session, language, latency and triage counters (since server start) |
| `GET` | `/raksha/evaluation` | Runs the 14-case internal benchmark and returns the results |

`GET /` on the standalone app redirects to `/raksha/`.

---

## Feature status

| Feature | Status | Evidence or limitation |
|---|---|---|
| Rule-based triage, EN / HI / KN, romanised and code-mixed text, negation | Implemented; Tested (mocked) | Unit and scenario tests; 14/14 internal benchmark |
| Voice, Text and Discreet modes sharing one session | Implemented; Tested (mocked) | API tests; real browser use Unverified |
| Scripted replies only (no AI-generated caller text) | Implemented; Tested (mocked) | Every reply in every test checked against the whitelist |
| 112 notice on caller page (3 modes) and responder dashboard | Implemented; Tested (mocked) | Tests on served HTML; visual check in a real browser Unverified |
| Safety guard (numbers, `tel:`, dispatch wording) | Implemented; Tested (mocked) | Pattern-based; cannot catch every phrasing |
| Approved-speech whitelist for server-side TTS | Implemented; Tested (mocked) | Checks lines, not order; does not filter the browser voice |
| Gnani Timbre TTS (timbre-v2.5, Kavin), en / hi / kn | Tested (live) | 3 live calls on 10 Nov 2026 using the approved greeting, all HTTP 200 |
| Gnani Prisma STT (prisma-v2.5), en / hi / kn | Tested (live) | 3 live calls on 10 Nov 2026 on Timbre audio, all HTTP 200 |
| Full web app with live speech on; real microphone and speakers | Unverified | Needs a manual test in Chrome and Edge |
| Code-mixed STT, Timbre / Prisma v3.0, other voices | Unverified | Code paths exist and are mocked; never tested live |
| Evon classification fallback | Implemented; Tested (mocked); not deployed | Deployment files in `deploy/`; never run |
| Incident queue, duplicate flags, human takeover, review | Implemented; Tested (mocked) | In memory only |
| Simulated department status | Implemented; Tested (mocked) | Simulated only; contacts nobody |
| Handover report (Markdown / JSON) | Implemented; Tested (mocked) | A human must pass it on; no integration with 112 |
| Real nearby facilities (OpenStreetMap), Haversine, OSRM routes | Implemented; Tested (mocked) | Public services not exercised by the tests |
| Leaflet map with SVG fallback | Implemented; Tested (mocked) | Script tested in isolation; real browser rendering Unverified |
| Analytics and internal benchmark endpoint | Implemented; Tested (mocked) | Internal benchmark only |
| Persistent storage, audit log | Not implemented | Roadmap |
| Authentication, role-based access, rate limiting | Not implemented | Roadmap. Do not expose the server publicly. |

---

## Limitations

1. All emergency dispatch and responder coordination are **simulated**. Raksha has not contacted or
   dispatched any real emergency responder.
2. Incident storage is **in memory only** (`MAX_SESSIONS = 500`) and is lost on restart.
3. **Evon is not deployed.** The optional LLM fallback has only been tested against mocks.
4. The 14-case multilingual benchmark is **internal**: the cases and expected answers were written by the
   project. It is not an independent evaluation.
5. The approved-speech whitelist approves **individual lines, not their order**.
6. The **browser voice is not filtered** by the server-side whitelist; when server synthesis is skipped,
   the browser speaks the server's reply text locally.
7. `tts_preflight.py` is **not covered** by the approved-speech whitelist (it calls Timbre directly; its
   default text is not an approved spoken line).
8. The dispatch-wording patterns exist in **both** `safety_guard.py` and `tests/test_raksha.py`. Any change
   must be made in both.
9. Hindi and Kannada script text, including the 100-metre wording ("सौ मीटर", "ನೂರು ಮೀಟರ್"), has **not
   been reviewed by native speakers**. First-aid lines are unapproved draft guidance.
10. The banner uses `role="alert"`, so screen readers may announce it in Discreet mode. Actual screen-reader
    behaviour needs manual testing and is unverified.
11. Timbre's WAV header reports a placeholder data length (`0xFFFFFFFF`). Browser playback of that audio
    has not been verified.
12. Real microphone recording and speaker playback in Chrome and Edge are unverified.
13. Code-mixed speech has not been tested live.
14. Timbre v3.0 and Prisma v3.0 have not been tested live.
15. Voices other than Kavin have not been tested live.
16. The full web application has not been verified with live speech enabled.
17. Real-world caller transcription accuracy (accents, noise, phone audio, distressed speech) has not been
    evaluated.
18. No authentication, authorisation or rate limiting. Run locally only.
19. Real-facility lookup and routing depend on public OpenStreetMap / OSRM servers that may be slow or
    unavailable, and send the caller's coordinates to them.

---

## Roadmap (planned, not built)

None of the following exists today. Each is a plan only.

1. Persistent incident storage and audit logs (planned, not implemented).
2. Further triage improvements, such as missing-information and contradiction detection (planned, not implemented).
3. Responder translation that keeps the caller's original text (planned, not implemented).
4. A larger evaluation set labelled by humans who read Hindi and Kannada (planned, not implemented).
5. Evon evaluation: rules-only versus rules plus Evon on the same held-out set (planned, not implemented).
6. Authentication and role-based access control (planned, not implemented).
7. A deployment and production-readiness review, including security and privacy (planned, not implemented).

---

## Project layout
```
raksha_app.py                 standalone FastAPI runner (port 8010)
requirements.txt              runtime + test dependencies
.env.example                  configuration template (copy to .env; .env is git-ignored)
plugins/raksha/               the Raksha module (see plugins/raksha/README.md)
gnani_sdk/router.py           small router wrapper used by the module
tests/test_raksha.py          143 automated tests (mocked integrations)
deploy/                       optional Evon deployment files (not deployed)
FINAL_VERIFICATION_REPORT.md  verification results, live test results, limitations
EVALUATION_REPORT.md          internal benchmark and test results
```
