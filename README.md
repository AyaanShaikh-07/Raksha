<<<<<<< HEAD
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

Status as of 10 November 2026: 196 automated tests passing (mocked integrations), 14/14 on an internal
benchmark, and one live round-trip verification of Gnani Timbre TTS and Prisma STT in all three
languages (6 calls). See [Verification report](#verification-report) and
[Test and benchmark results](#test-and-benchmark-results) below.

---

## Quick start

### Prerequisites
- Python 3.9 or newer, and `pip`.
- Internet access for `pip install` (PyPI).
- A modern browser (Chrome or Edge) for the web pages.
- No Gnani key, GPU, Evon model or MongoDB is needed to run the app or the tests. Without a key (or with
  live speech off), replies are shown as text; the browser's own voice is never used.

### Install and run (all paths relative to this folder)
Copy the whole project folder to the new computer (no `.env`, `.venv`, `*.db` or
`raksha_pending_writes.jsonl` needs to come with it), open a terminal in it, and run:
```bash
python3 --version                    # must be 3.9 or newer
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
Stop the server with `Ctrl+C`. Next time, only `source .venv/bin/activate` and `python3 raksha_app.py`
are needed. The code uses no absolute paths; it finds its pages, knowledge file and data next to
`raksha_app.py`.

Checked on 10 November 2026 by copying the project to a fresh folder, creating a new Python 3.9.6 virtual
environment, installing `requirements.txt` and running the tests there: 196 passed.

### Configuration (`.env`)
`.env` is git-ignored. Never commit it, and never put keys in any other file.
- `RAKSHA_LIVE_SPEECH` stays **off** (`false`) by default. While it is off, the server makes **no** calls to
  Gnani: `/raksha/tts` and `/raksha/call/{call_id}/audio` return `503`, and replies are shown as text only.
- To use Gnani speech, put your own key in `GNANI_API_KEY` in `.env` (the key is read only from
  environment variables or `.env`), set `RAKSHA_LIVE_SPEECH=1`, and restart. Live calls use API credits.
- `RAKSHA_LLM_URL` stays empty unless you have deployed Evon yourself (see
  [Evon deployment](#evon-deployment-not-deployed) below). Raksha works without it.
- `RAKSHA_MONGODB_URI` stays empty unless you have an Atlas cluster (see
  [Persistence](#persistence-mongodb-atlas)). Without it, incidents stay in memory.
- `RAKSHA_ENV` stays `development` on your own computer. See [Before public deployment](#before-public-deployment).

All variable names (with placeholder values only) are listed in `.env.example`:
speech `GNANI_API_KEY`, `GNANI_PRISMA_*`, `GNANI_TIMBRE_*`, `RAKSHA_LIVE_SPEECH`; Evon `RAKSHA_LLM_URL`,
`RAKSHA_LLM_MODEL`, `RAKSHA_LLM_API_KEY`, `RAKSHA_LLM_TIMEOUT`, `RAKSHA_LLM_CONNECT_TIMEOUT`, `HF_TOKEN`
(GPU host only); server `RAKSHA_HOST`, `RAKSHA_PORT`, `RAKSHA_ENV`, `RAKSHA_FORWARDED_ALLOW_IPS`; access
`RAKSHA_RESPONDER_KEY`, `RAKSHA_SECRET_KEY`, `RAKSHA_DB_PATH`, `RAKSHA_SMS_PROVIDER`; database
`RAKSHA_MONGODB_URI`, `RAKSHA_MONGODB_USERS_DB`, `RAKSHA_MONGODB_INCIDENTS_DB`, `RAKSHA_MONGODB_TIMEOUT_MS`,
`RAKSHA_EVENT_RETENTION_DAYS`, `RAKSHA_INCIDENT_RETENTION_DAYS`, `RAKSHA_PERSISTENCE_SPOOL`; knowledge
`RAKSHA_KNOWLEDGE_PATH`.

### Run the tests
```bash
RAKSHA_LIVE_SPEECH=0 python3 -m unittest tests.test_raksha
```
Expected: `Ran 196 tests` and `OK` (about 10 s). All Gnani, Evon, OpenStreetMap and OSRM calls in the tests are mocked;
the tests need no network and no key.

### Optional: check the exact Timbre request without sending it
```bash
python3 raksha_app.py preflight --lang en-IN
```
Prints the request with the key redacted; sends nothing. (`--send` makes one live, billable request and
also needs `RAKSHA_LIVE_SPEECH=1`. Note that the preflight tool is not covered by the approved-speech
whitelist; see Limitations.)

---

## Architecture

```
Browser (index.html: voice home + chat)              Browser (responder.html)
        |  JSON over HTTP                                     |
        v                                                     v
raksha_app.py  -- one Python file, in sections named after the former modules:
        routes          FastAPI router /raksha; in-memory sessions (max 500); standalone runner at the end
        engine          CallSession: per-turn triage, location, routing, incident record
        triage          rule-based classification (EN / HI / KN, negation handling)
        scripts         ALL caller-facing text (approved lines, first-aid drafts)
        llm             optional Evon classification fallback (not deployed)
        location        GPS / manual location, Haversine, OpenStreetMap facilities, OSRM routes
        incidents       duplicate flags, handover report, analytics, internal benchmark
        speech          Gnani Prisma STT + Timbre TTS clients (live only when enabled)
        safety_guard    112 notice; emergency-number, tel: and dispatch-wording checks
        approved_speech whitelist of approved spoken lines for server-side TTS
        tts_preflight   `python3 raksha_app.py preflight` (Timbre request preview)
route_map.js   map script shared by both pages (Leaflet with SVG fallback)
```

### How a turn works
1. The caller types, taps or speaks. Speech is transcribed by Gnani Prisma (when live speech is on) or by
   the browser's speech recognition.
2. `raksha_app.py` (triage section) rules classify the turn. If the rules cannot decide and `RAKSHA_LLM_URL` is set, `raksha_app.py` (llm section)
   may ask Evon for a **classification only** (strict JSON; any free text, advice, emergency number or
   `tel:` link is rejected). Evon is not deployed, so in practice the rules decide, and uncertain calls
   are flagged for a human (`needs_human`).
3. The reply is assembled **only** from approved lines in `raksha_app.py` (scripts section). No AI-generated text is ever
   spoken or shown to the caller.
4. If live speech is on, the reply is synthesised by Gnani Timbre (voice Kavin) only after it passes the
   safety guard and the approved-speech whitelist. Otherwise the reply is shown as text only, with a
   **Retry audio** button. The browser's own speech synthesis is never used.

### Speech safety
- **112 notice.** One fixed constant, `EMERGENCY_CALL_NOTICE` in `raksha_app.py` (safety_guard section):
  "In a real emergency, call 112 now. Raksha is a simulated prototype and has not contacted any emergency
  service." The server inserts it as static text into the caller page (all three modes) and the
  responder dashboard. It is never spoken, never sent to TTS, never produced by the LLM, and never a
  `tel:` link.
- **Safety guard** (`raksha_app.py` (safety_guard section)). Blocks the numbers 112, 108, 100, 101 and 911 and any `tel:` link
  everywhere except that one notice, and blocks wording that sounds like real dispatch ("help is on the
  way", Hindi and Kannada equivalents, including negated forms) in anything that will be spoken. It is a
  pattern check: it reduces risk but cannot catch every possible unsafe phrasing.
- **Approved-speech whitelist** (`raksha_app.py` (approved_speech section)). Built at start-up from `LINES`, `DISCREET_LINES`
  and `FIRST_AID` in all three languages, with each template expanded over explicitly approved values
  (place names from the fixed landmark, area and demo-station lists; distances; compass directions).
  `POST /raksha/tts` and server-side synthesis for `/turn` and `/audio` accept text only if it splits
  completely into approved lines. Checks run in this order: safety guard, whitelist, live-speech
  setting, synthesis. It checks individual lines, not their order.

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
Live calls are held **in memory** in the server process: at most `MAX_SESSIONS = 500` active calls
(sessions expire after 2 hours of inactivity; dropped-call callbacks after 30 minutes). Without MongoDB,
all incidents, analytics and callbacks are **lost when the server restarts**. With `RAKSHA_MONGODB_URI`
set, each incident and its structured events are also saved to MongoDB (see
[Persistence](#persistence-mongodb-atlas)). Caller audio is processed in memory and never written to disk.
Accounts use MongoDB when configured, otherwise a local SQLite file created the first time someone
registers.

---

## Voice conversation and Evon

**Voice loop.** Tap the microphone once to start (Raksha greets you), then tap to speak and tap again
when you finish. With `RAKSHA_LIVE_SPEECH` on, speech is transcribed by **Gnani Prisma** and replies are
spoken by **Gnani Timbre** (voice Kavin). The screen always shows the current state: Ready to listen,
Listening, Processing speech, Generating response, Speaking, Error, Conversation ended. Errors are shown,
never hidden: microphone permission denied, no microphone support, recording too short, no speech
detected, transcription failure (with the HTTP status), network errors, and audio playback blocked by
the browser (a **Play reply** button appears). There is **no browser-voice substitute for Timbre**: if
Timbre is off or fails, the reply stays on screen as text with a **Retry audio** button. With live speech
off, speech input falls back to the browser's recognition, labelled on screen.

**Conversation management.** Every turn returns `conversation` (conversation and incident IDs, guest or
registered, language, category, severity, priority, location, injuries, threats, questions already asked,
answers received, state, escalation, timestamps) and `conversation_engine`. Lifecycle:
STARTED → ACTIVE / INFORMATION_GATHERING → ESCALATED / HANDED_OVER → COMPLETED, with CANCELLED (caller
confirms they are safe) and INTERRUPTED (dropped call). Ending a conversation returns a `summary` (type,
severity, priority, location, details, guidance given, outstanding information, handover status) and
never marks the incident resolved or claims a real handover.

**Evon v3.3 (not deployed).** When `RAKSHA_LLM_URL` points to a vLLM/SGLang endpoint serving
`gnani/gnani-evon-v3.3-30B-A3B`, Evon receives the recent conversation, the structured incident and
relevant passages from the knowledge file, and returns strict JSON: intent, extracted details and
optionally the next question from four approved questions (landmark, area, incident location, what
happened). Raksha asks that question only when the rules asked none, nothing is pending, the call is
not critical, no first-aid steps are running and no human is needed; it is spoken as the approved
script line. Evon never writes caller-facing text and cannot change category, severity, routing or
first aid. Until Evon is reachable, every response is labelled `conversation_engine: rules_fallback`.
Running Evon needs a cloud GPU (80 GB class), approved access to the gated Hugging Face model, and the
server from `deploy/serve_evon.sh` (see [Evon deployment](#evon-deployment-not-deployed)).

**Speech configuration (`/config` → `speech`).** `live_enabled`: Prisma transcribes and Timbre speaks
(uses credits). `live_disabled`: no Gnani calls; replies are shown as text (`speech_output: text-only`) and
speech input uses the browser's recognition. `api_key_missing`: same, because no key is set. Browser
speech synthesis is never used (`browser_speech_synthesis: false`).

**Evon health.** `GET /raksha/evon/health` (responder-only when a responder key is set) checks
`/v1/models` on the Evon server: reachable, authorised, and serving `gnani/gnani-evon-v3.3-30B-A3B`. The
result is cached for 30 s; while Evon is unhealthy, turns use the rules immediately and report
`conversation_engine.status = evon_unavailable:<reason>`. **Evon is not deployed for this project.**

To deploy Evon (cloud GPU; not on a laptop):
1. Request and receive access to the gated model `gnani/gnani-evon-v3.3-30B-A3B` on Hugging Face with the
   account whose token you will use (a token alone does not grant access).
2. On a cloud host with a datacenter NVIDIA GPU sized from the model card, NVIDIA drivers and the
   container toolkit, set `HF_TOKEN` and a new random `EVON_API_KEY` in the host's environment, then run
   `docker compose -f deploy/docker-compose.evon.yml up -d` (or `bash deploy/serve_evon.sh vllm`). Both
   refuse to start without these two variables. See [Evon deployment](#evon-deployment-not-deployed).
3. Verify on the host: `curl -H "Authorization: Bearer $EVON_API_KEY" http://127.0.0.1:8000/v1/models`
   lists `gnani/gnani-evon-v3.3-30B-A3B` (and the same request without the header is refused).
4. The server listens on `127.0.0.1:8000` only. Put an HTTPS reverse proxy (for example Caddy or nginx with
   a real certificate) on the same host in front of it, and open only port 443 in the firewall.
5. In Raksha's `.env`: `RAKSHA_LLM_URL=https://<host>/v1/chat/completions` and `RAKSHA_LLM_API_KEY` = the
   same value as `EVON_API_KEY`; restart Raksha and check `GET /raksha/evon/health` returns `"status": "ok"`.

**Knowledge file.** `knowledge/Raksha_Emergency_Call_Handling_and_First_Aid_Knowledge.txt` is a text
extraction of the supplied PDF (17 pages, version 1.0, prepared 10 Nov 2026; the PDF itself is kept
outside this folder, in `Raksha/knowledge/`, and is not needed to run the app). The PDF's font dropped the
letter pairs fi/fl/ff/ffi/Th; they were restored and every repair was reviewed. **Final check (10 Nov
2026):** a fresh extraction of the PDF was compared with the text file: all 165 differences are those
repairs (fi 78, ffi 22, Th 14, ff 13, fl 11, dash 23, space 4), with no other wording changed and all
references present (MHA ERSS, 112.gov.in, the NERS guideline, IFRC 2025). The file is split into 56
sections, including all 26 lettered sections (A1–E…). Retrieval is keyword ranking (not semantic search)
with a small synonym list (for example "following me" → stalking, "flood" → disaster); the best sections
are passed to Evon as reference only. Checked topics and the section found: bleeding B3, choking B4,
breathing B5, chest pain B6, road accident D2, fire D1, stalking C1, flood D3 (D3 is the only disaster
section; **the document has no flood-specific content**). **Spoken first aid still comes only
from the approved scripts**, and the document itself says its first-aid content needs review by qualified
Indian medical and emergency professionals before public use.

## Persistence (MongoDB Atlas)

One Atlas cluster, two databases. Set `RAKSHA_MONGODB_URI` (and optionally the database names) in `.env`;
see `.env.example`. **No Atlas connection is configured for this project yet**: until it is, accounts use
the local SQLite file and incidents stay in memory (as before), and `/config → persistence` says
`not_configured`.

- **`raksha_users.users`**: `user_id`, `full_name`, `mobile_number_hash`, `mobile_number_masked`,
  `mobile_verified`, `registration_timestamp`, `account_status`, `location_preference`, `created_at`,
  `updated_at`. Plus `auth_sessions`, `otps` (hashed codes) and `otp_sends`, which expire automatically
  (TTL indexes). The mobile number is stored as a keyed hash and a masked form only, never in plain text.
- **`raksha_incidents.incidents`**: one document per conversation, created when the conversation starts
  and updated in place (unique `incident_id` and `conversation_id`, so retries never duplicate it). Fields:
  `incident_id`, `user_id` (registered callers) or `guest_session_id`, `conversation_id`,
  `emergency_category`, `severity`, `priority`, `incident_description`, `location`, `location_source`,
  `language`, `extracted_symptoms`, `triage_answers` (questions and turns, not free text),
  `questions_asked`, `answers_received`, `escalation_status`, `handover_status`, `incident_status`
  (`active`, `conversation_ended`, `interrupted`, `cancelled`, `handed_over`; never "resolved"),
  `conversation_engine`, `created_at`, `updated_at`, `ended_at`, `handover_summary`. Precise coordinates
  are not stored. Ended incidents expire after `RAKSHA_INCIDENT_RETENTION_DAYS` (default 180).
- **`raksha_incidents.conversation_events`**: numbered structured events (conversation started, caller
  statement received or transcribed, category identified, severity assessed, priority changed, location
  supplied, triage question asked, answer received, escalation triggered, handover prepared, responder
  review, department status, conversation ended). Caller statements are cut to 300 characters and all
  events expire after `RAKSHA_EVENT_RETENTION_DAYS` (default 30). Audio is never stored.
- **Indexes** are created automatically: unique `user_id`, `mobile_number_hash`, `incident_id`,
  `conversation_id`, (`incident_id`, `seq`); plus `incident_status`, `created_at`, `updated_at` and TTL
  indexes.
- **If Atlas is unreachable**, the call continues; each response carries `persistence.status = "queued"`
  (not saved), writes are retried in order once the database is back (checked at most every 30 s), and
  `/config` and the dashboard show the number of unsaved writes. The queue is also written to a local
  file (`RAKSHA_PERSISTENCE_SPOOL`, default `raksha_pending_writes.jsonl` next to `raksha_app.py`), so
  queued writes survive a restart and are sent when the database is back. That file holds incident data
  (no audio, no coordinates, phone numbers only hashed): it is readable by the owner only, git-ignored,
  deleted when the queue empties, and capped at 1,000 writes (further writes are counted as dropped and
  reported).
- **Database access (Atlas):** create a dedicated database user with `readWrite` on `raksha_users` and
  `raksha_incidents` only (no `atlasAdmin`), restrict the Atlas IP access list to the server's address,
  keep TLS on (the default for `mongodb+srv://`), and keep the connection string only in `.env` or a
  secret manager. Raksha never logs or returns it.
- **Callers never see responder data:** caller-facing responses drop responder names, notes, review
  details and acknowledgements; only the responder dashboard shows them.
- **Responder dashboard:** a "Stored Incidents (MongoDB)" card lists active, ended or all incidents, with
  details, events and the handover summary (`GET /raksha/incidents/stored`,
  `GET /raksha/incidents/stored/{incident_id}`; responder-only when `RAKSHA_RESPONDER_KEY` is set).


---

## Install Raksha as an app (PWA)

Raksha is an installable Progressive Web App. Browsers only offer installation over **HTTPS** (or on
`localhost` on the same computer), so other people need an HTTPS address for it, for example from a
tunnel such as ngrok or from a proper host (see [Before public deployment](#before-public-deployment)).

- **Android (Chrome):** open the HTTPS Raksha address in Chrome. Tap **Install app** in Raksha's top
  bar, or Chrome's menu (⋮) → **Install app** / **Add to Home screen**. Raksha opens full-screen
  from its icon.
- **iPhone / iPad (Safari):** open the address in **Safari**, tap **Share**, then **Add to Home Screen**,
  then **Add**. (Raksha shows this hint on iPhone. Other iOS browsers cannot install web apps.)
- **Desktop (Chrome or Edge):** click **Install app** in Raksha's top bar, or the install icon at the
  right of the address bar (Edge: ⋯ → Apps → Install this site as an app). Firefox and Safari on macOS
  do not install web apps in the same way.

What the app does offline: the service worker keeps only the static page, map script, icons and an
offline page. Calls, chat replies, incident data, account and sign-in responses, and audio are never
cached and need a connection; Raksha shows an offline banner when it cannot reach the server. The
112 notice is on every screen, including the offline page.

## Accounts, OTP and access control

**Emergency help never requires an account.** Voice, chat and discreet mode work for guests.

- **Registration (optional):** full name and an Indian mobile number (+91), verified by a 6-digit OTP.
  Profile: name, verified number (shown masked), status, location preference, change number (with a new
  OTP to the new number), log out, delete account.
- **OTP security:** codes come from a cryptographically secure generator, are stored only as salted keyed
  hashes, expire after 5 minutes, allow 5 attempts, can be resent after 60 seconds, and are capped at 5 per
  number per hour. There is no universal or demo code.
- **SMS delivery is not configured.** No SMS gateway is bundled, so sending a code returns a clear
  "not configured" error and registration cannot be completed; Raksha never pretends a code was sent.
  To enable it, connect a gateway in code with `set_sms_sender(sender)` (a function that sends the code to
  a `+91` number and raises on failure), using a DLT-registered SMS template as TRAI requires in India.
- **Data kept for registered users:** full name, a keyed hash of the mobile number plus its last 4 digits,
  location preference and session records. Stored in SQLite at `RAKSHA_DB_PATH` (default
  `raksha_accounts.db`, git-ignored). Set `RAKSHA_SECRET_KEY` so the hashes do not depend on a key stored
  in the same database.
- **Sessions and cookies:** random tokens stored only as hashes; `HttpOnly` cookies, `SameSite=Strict`
  for sign-in, and `Secure` automatically when the request arrived over HTTPS.
- **Callers' incidents:** every browser gets a device cookie and each call is bound to the device that
  started it. API clients without cookies send the `call_access_token` returned by `/call/start` in an
  `X-Raksha-Device` header.
- **Responder access:** set `RAKSHA_RESPONDER_KEY` to require responder sign-in for the dashboard, the
  incident list, callbacks, analytics and the benchmark, and to stop anyone else reading or changing a
  caller's incident. **Without it (local development) these stay open**, and the server prints a
  warning at start-up.
- **Other protections:** cross-site request refusal (Origin check), request-body validation, rate limits
  (sign-in endpoints 20 per 10 minutes per client; call starts 300 per minute), security headers (CSP,
  `X-Frame-Options`, `nosniff`, HSTS over HTTPS), `Cache-Control: no-store` on all API responses, and no
  names, numbers or codes in logs.

## Before public deployment

These are required before anyone outside your own computer uses Raksha, even through a tunnel:

1. Set `RAKSHA_ENV=production`, `RAKSHA_RESPONDER_KEY` (random, 16+ characters) and `RAKSHA_SECRET_KEY`
   (random, 32+ characters). In production, or whenever `RAKSHA_HOST` is not a local address, the server
   **refuses to start** if these are missing, if `RAKSHA_MONGODB_URI` is not TLS, or if a remote
   `RAKSHA_LLM_URL` is not https. Production mode also turns off `/docs`, `/redoc` and `/openapi.json`.
   Generate values with `python3 -c "import secrets; print(secrets.token_urlsafe(32))"`.
2. Serve it only over HTTPS. Behind a proxy or tunnel on the same machine, keep `RAKSHA_HOST=127.0.0.1`;
   the server trusts `X-Forwarded-*` headers only from `RAKSHA_FORWARDED_ALLOW_IPS` (default
   `127.0.0.1`). A tunnel such as ngrok is fine for a demo but is not permanent hosting.
3. Keep `RAKSHA_LIVE_SPEECH` off unless you accept that visitors spend your Gnani credits.
4. Connect a real SMS gateway (with DLT registration) if registration is needed.
5. Have the security and privacy controls reviewed (DPDP Act); they have been tested in this repository
   but not independently audited. Rate limits and responder sign-ins are held in memory, so run a single
   server process or move them to a shared store.
6. Keep the simulation notices: Raksha is not connected to emergency services.

---

## API endpoints (prefix `/raksha`)

Checked against the routes section of `raksha_app.py`. Request bodies are JSON unless noted.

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
| `GET` | `/raksha/manifest.webmanifest`, `/raksha/sw.js`, `/raksha/offline`, `/raksha/icons/{name}` | PWA manifest, service worker, offline page and icons (`icon-192.png`, `icon-512.png`, `maskable-512.png`, `apple-touch-icon.png`) |
| `GET` | `/raksha/auth/status` | Signed in or guest, profile if signed in, whether SMS delivery is configured |
| `POST` | `/raksha/auth/otp/request` | Send a code. `phone`, `purpose` (`signin` with `name` and `consent: true`, or `change_phone` when signed in). `503` when no SMS gateway is connected |
| `POST` | `/raksha/auth/otp/verify` | Verify. `phone`, `code` (6 digits), `purpose`. Sets the sign-in cookie |
| `POST` | `/raksha/auth/logout` | End the sign-in session |
| `GET` / `PATCH` / `DELETE` | `/raksha/profile` | View; update `name`, `location_pref` (`ask` / `manual_only`); delete with `{"confirm": "DELETE"}` |
| `POST` | `/raksha/responder/login`, `/raksha/responder/logout` | Responder sign-in with `key` (only when `RAKSHA_RESPONDER_KEY` is set) |

`GET /` on the standalone app redirects to `/raksha/`; `GET /favicon.ico` serves the icon.

---

## Feature status

| Feature | Status | Evidence or limitation |
|---|---|---|
| Rule-based triage, EN / HI / KN, romanised and code-mixed text, negation | Implemented; Tested (mocked) | Unit and scenario tests; 14/14 internal benchmark |
| Voice, Text and Discreet modes sharing one session | Implemented; Tested (mocked) | API tests; real browser use Unverified |
| Scripted replies only (no AI-generated caller text) | Implemented; Tested (mocked) | Every reply in every test checked against the whitelist |
| 112 notice on caller page (3 modes) and responder dashboard | Implemented; Tested (mocked) | Tests on served HTML; visual check in a real browser Unverified |
| Safety guard (numbers, `tel:`, dispatch wording) | Implemented; Tested (mocked) | Pattern-based; cannot catch every phrasing |
| Approved-speech whitelist for server-side TTS | Implemented; Tested (mocked) | Checks lines, not order; browser speech synthesis is never used |
| Gnani Timbre TTS (timbre-v2.5, Kavin), en / hi / kn | Tested (live) | 3 live calls on 10 Nov 2026 using the approved greeting, all HTTP 200 |
| Gnani Prisma STT (prisma-v2.5), en / hi / kn | Tested (live) | 3 live calls on 10 Nov 2026 on Timbre audio, all HTTP 200 |
| Full web app with live speech on; real microphone and speakers | Unverified | Needs a manual test in Chrome and Edge |
| Code-mixed STT, Timbre / Prisma v3.0, other voices | Unverified | Code paths exist and are mocked; never tested live |
| Evon classification fallback | Implemented; Tested (mocked); not deployed | Deployment files in `deploy/`; never run |
| Incident queue, duplicate flags, human takeover, review | Implemented; Tested (mocked) | In memory; saved to MongoDB when configured |
| Simulated department status | Implemented; Tested (mocked) | Simulated only; contacts nobody |
| Handover report (Markdown / JSON) | Implemented; Tested (mocked) | A human must pass it on; no integration with 112 |
| Real nearby facilities (OpenStreetMap), Haversine, OSRM routes | Implemented; Tested (mocked) | Public services not exercised by the tests |
| Leaflet map with SVG fallback | Implemented; Tested (mocked) | Script tested in isolation; real browser rendering Unverified |
| Analytics and internal benchmark endpoint | Implemented; Tested (mocked) | Internal benchmark only |
| Installable PWA (manifest, service worker, icons, offline page, install button) | Implemented; Tested (mocked) | Chrome reported the app installable on 10 Nov 2026 (localhost); install on real phones Unverified |
| Guest access in all modes, no sign-in gate | Implemented; Tested (mocked) | |
| Location: explain first, one-time GPS, confirm, accuracy and source, manual entry, denial handling | Implemented; Tested (mocked) | Checked in Chrome with a simulated position; real devices Unverified |
| Registration with OTP (name, +91 mobile), profile, change number, logout, delete | Implemented; Tested (mocked) | **SMS delivery not configured**: OTP lifecycle tested with a test-only sender, never with a real gateway |
| Device-bound incidents, responder sign-in, CSRF origin check, rate limits, security headers | Implemented; Tested (mocked) | Responder sign-in only when `RAKSHA_RESPONDER_KEY` is set; not independently audited |
| Voice loop: Prisma STT → rules → Timbre, states, error handling, no browser TTS | Implemented; Tested (mocked); **Tested (live)** | Live in Chrome on 10 Nov 2026: English 2 turns and Hindi 1 turn, 11 Gnani calls all HTTP 200, all replies played; caller audio came from synthetic clips, not a real microphone |
| Multi-turn conversation state, lifecycle, end summary | Implemented; Tested (mocked) | Runs on the rule-based engine |
| Evon conversation advisor (history, incident, knowledge → next approved question) | Implemented; Tested (mocked) | **Evon not deployed**; only tested against simulated endpoints |
| Knowledge-file retrieval | Implemented; Tested | Supplied file checked against the PDF; 8 topics tested; keyword-based |
| MongoDB persistence (users, incidents, ordered events), durable retry queue, stored-incident dashboard | Implemented; Tested (test double) | **Atlas not connected**; never run against a real cluster |
| Production start-up checks (secrets, TLS, docs off) | Implemented; Tested | |
| Role-based access beyond a shared responder key | Not implemented | Roadmap |

---

## Limitations

1. All emergency dispatch and responder coordination are **simulated**. Raksha has not contacted or
   dispatched any real emergency responder.
2. Without MongoDB, incident storage is **in memory only** (`MAX_SESSIONS = 500`) and is lost on restart.
3. **Evon is not deployed.** The optional LLM fallback has only been tested against mocks.
4. The 14-case multilingual benchmark is **internal**: the cases and expected answers were written by the
   project. It is not an independent evaluation.
5. The approved-speech whitelist approves **individual lines, not their order**.
6. When Timbre is off or fails, replies are **text only**; there is no spoken fallback.
7. The preflight tool (`python3 raksha_app.py preflight`, tts_preflight section) is **not covered** by the approved-speech whitelist (it calls Timbre directly; its
   default text is not an approved spoken line).
8. The dispatch-wording patterns exist in **both** the safety_guard section of `raksha_app.py` and `tests/test_raksha.py`. Any change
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
18. Responder access control is **off unless `RAKSHA_RESPONDER_KEY` is set**; without it the dashboard and
    incidents are open to anyone who can reach the server. Responders share one key (no individual accounts).
19. Real-facility lookup and routing depend on public OpenStreetMap / OSRM servers that may be slow or
    unavailable, and send the caller's coordinates to them.
20. **OTP delivery is not configured** (no SMS gateway bundled), so registration cannot be completed until one
    is connected. The OTP lifecycle is tested only with a test-only sender.
21. Rate limits and responder sign-ins are kept in memory: they reset on restart and do not work across
    several server processes. The security controls have not been independently audited.
22. PWA installation and offline behaviour were checked in desktop Chrome only; Android, iPhone and Edge
    installs are unverified.
23. The rule-based engine asks its own scripted questions; it does not reproduce the free-flowing style of
    the example in the brief (e.g. "Are you somewhere safe?"). That needs Evon, or reviewed new scripts.
24. Evon is not deployed; the conversation runs on rules alone. Knowledge retrieval is keyword-based
    with synonyms; it finds the right section for the 8 checked topics, but "someone is following me" with
    no category ranks the stalking section second, and the document has no flood-specific content.
25. The live voice test used synthetic speech fed to Chrome as microphone input; a real microphone,
    background noise, accents and phones are untested. The English turn-by-turn transcripts of that run
    were not captured (only the summary and audio playback were).
26. MongoDB Atlas is not connected (no connection string configured); persistence is tested only against an
    in-memory test double, not a real cluster. Writes queued during an outage are kept in a local file
    that holds incident data at rest (owner-only, not encrypted by Raksha; use disk encryption).
27. **Floods are not triaged.** "There is a flood and water is entering our house" stays Unclassified with
    no simulated department and is not flagged for a human. (Earthquake routes to fire and ambulance as
    high severity; landslide to fire as critical.) Fixing this needs a reviewed decision on department
    routing and on Hindi and Kannada flood words.
28. The Evon image tag `vllm/vllm-openai:v0.12.0` in `deploy/docker-compose.evon.yml` has not been checked
    against the model card; confirm a supported version before deploying.

---

## Roadmap (planned, not built)

None of the following exists today. Each is a plan only.

1. Connecting a real MongoDB Atlas cluster and an append-only audit log (planned, not implemented).
2. Further triage improvements, such as missing-information and contradiction detection (planned, not implemented).
3. Responder translation that keeps the caller's original text (planned, not implemented).
4. A larger evaluation set labelled by humans who read Hindi and Kannada (planned, not implemented).
5. Evon evaluation: rules-only versus rules plus Evon on the same held-out set (planned, not implemented).
6. Individual responder accounts and role-based access control (planned, not implemented).
7. A deployment and production-readiness review, including security and privacy (planned, not implemented).

---

## Project layout
```
raksha_app.py           all application code (FastAPI server, triage, speech, safety, location, reports)
index.html              caller page: voice home and chat (served at /raksha/)
responder.html          responder dashboard (served at /raksha/responder)
route_map.js            map script shared by both pages (served at /raksha/assets/route_map.js)
tests/test_raksha.py    196 automated tests (mocked integrations)
knowledge/              emergency call-handling and first-aid knowledge (text of the supplied PDF)
requirements.txt        runtime + test dependencies
.env.example            configuration template (copy to .env; .env is git-ignored)
deploy/                 optional Evon launch files (not deployed)
README.md               this document
```

To use Raksha inside another FastAPI app: `from raksha_app import router` and `app.include_router(router)`
(its routes are already prefixed with `/raksha`).

---

## Verification report

> **Simulation: not connected to real emergency services.** Raksha has not contacted or dispatched any
> real emergency responder.

**Last updated:** 10 November 2026
**Code verified:** commit `96430ba` (Phase 1) plus documentation updates; files later consolidated into `raksha_app.py`, `index.html`, `responder.html` and `route_map.js` without functional changes
**Paths:** relative to the project folder (the folder that contains `raksha_app.py`)

> This report is a snapshot from Phases 1–3 (143 tests). Later work (PWA, accounts, Evon advisor,
> MongoDB, production checks) is described in the sections above; the current suite has 196 tests.
> Where this report differs from the sections above, the sections above are current.

### 1. Summary

| Kind of evidence | Result |
|---|---|
| Automated tests (mocked integrations) | **143 / 143 passing** (`RAKSHA_LIVE_SPEECH=0 python3 -m unittest tests.test_raksha`, about 5.6 s) |
| Internal benchmark (14 cases written by the project) | 14 / 14 passing. Internal only, not an independent evaluation. See [Test and benchmark results](#test-and-benchmark-results). |
| Live Gnani verification | 6 / 6 calls succeeded on 10 November 2026 (3 Timbre TTS, 3 Prisma STT), first attempt, no retries |
| Evon (LLM fallback) | Not deployed. Tested only against mocks. |
| Real browser, microphone and speakers | Not yet tested (manual checklist in section 9) |

The three kinds of evidence are different and must not be mixed up: **mocked tests** show that the code
handles the simulated responses the tests use; the **internal benchmark** checks triage on 14 hand-written cases; the
**live verification** shows that six real calls to Gnani worked once with scripted text.

### 2. Automated tests: 143 passing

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

### 3. Live Gnani verification (10 November 2026)

Six live calls, each made once, all successful on the first attempt, with no retries. Endpoint host for
both APIs: `api.vachana.ai` (Timbre `POST /api/v1/tts/inference`, Prisma `POST /stt/v3`), confirmed before
sending. Audio was kept in memory only. Text sent: the approved `greeting` line from `raksha_app.py` (scripts section) in each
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

### 4. Speech integration (as implemented)

- **Prisma STT** (`raksha_app.py` (speech section), `PrismaSTT`): `POST https://api.vachana.ai/stt/v3`, multipart form with
  `language_code` (`en-IN`, `hi-IN`, `kn-IN`), `model` (`prisma-v2.5` by default), `format`
  (`transcribe` for English and Hindi, `verbatim` for Kannada, `codemix` when requested) and the WAV file.
  Audio is checked in memory (not empty, at most 10 MB and 30 s, known format) and converted to 16 kHz
  mono 16-bit; it is never written to disk.
- **Timbre TTS** (`raksha_app.py` (speech section), `TimbreTTS`): `POST https://api.vachana.ai/api/v1/tts/inference`, JSON with
  `text`, `model` (`timbre-v2.5`), `voice` (`Kavin`), `language`, `speed` (1.0), `sample_rate` (16000) and
  WAV output. Results are cached in memory by SHA-256 and served at `GET /raksha/tts/{cache_key}`.
- **Key handling:** the Gnani key is read only from environment variables or `.env`
  (`GNANI_API_KEY`, optionally `GNANI_PRISMA_API_KEY` / `GNANI_TIMBRE_API_KEY`). `.env` is git-ignored.
  `/raksha/config` reports where the key comes from, never its value. Tests check that the key never
  appears in pages, status responses, error messages or preflight output.
- **Live-speech switch:** unless `RAKSHA_LIVE_SPEECH` is `1`/`true` and a key is set, the server makes no
  Gnani calls; `/raksha/tts` and `/raksha/call/{call_id}/audio` return `503` and replies are text only.
  The caller page always shows which voice is in use.

### 5. Safety mechanisms

- **112 notice.** `EMERGENCY_CALL_NOTICE` in `raksha_app.py` (safety_guard section) is the only text allowed to mention an
  emergency number. The server inserts it as static text on the caller page (Voice, Text and Discreet
  modes) and the responder dashboard. It is not spoken, not sent to TTS, not produced by the LLM, and not
  a `tel:` link. Discreet mode shows it visually with no audio.
- **Safety guard** (`raksha_app.py` (safety_guard section)): rejects 112, 108, 100, 101, 911 (as standalone numbers) and `tel:`
  links in scripts, spoken text, LLM output and reports; rejects dispatch-sounding wording in English,
  Hindi and Kannada (negated forms included) in anything spoken. It is pattern-based and cannot catch
  every possible unsafe phrasing.
- **Approved-speech whitelist** (`raksha_app.py` (approved_speech section)): before any server-side synthesis (`POST /raksha/tts`
  and replies to `/turn` and `/audio`), the text must split completely into approved lines from
  `raksha_app.py` (scripts section), with template values limited to approved lists. Order of checks: safety guard, whitelist,
  live-speech switch, synthesis. If server-side synthesis is skipped, the reply is shown as text only. `POST /raksha/tts` refuses unknown request fields with `422`.
- **Scripted replies only.** Every caller-facing line comes from `raksha_app.py` (scripts section). The LLM (when configured)
  may only return a strict classification; responses containing advice, free text, emergency numbers or
  `tel:` links are rejected.
- **Simulated statuses.** Department statuses are always stored with "(simulated)"; the dashboard offers
  connected, acknowledged, dispatched and on-scene, all labelled simulated.

### 6. Triage, incidents and handover

- Rule-based triage (`raksha_app.py` (triage section), `raksha_app.py` (engine section)) re-evaluates category, severity, priority, injuries,
  active threat, third-party caller and confidence on every turn, in English, Hindi, Kannada, romanised
  and code-mixed text, with negation handling (for example "no fire") that still treats "not breathing"
  as an emergency.
- Unclear calls are flagged for a human (`needs_human`) rather than being treated as confidently
  classified. Evon would only be asked when rules cannot decide, and it is not deployed.
- **Duplicate flags** (`raksha_app.py` (incidents section)): two active incidents within 30 minutes that share a department (or
  category) and are within 0.6 km or name the same landmark / area are flagged as possible duplicates.
  They are never merged.
- **Human takeover, responder review, simulated department status** through the responder dashboard.
- **Handover report:** an exportable structured report (Markdown or JSON) that a human can pass on. It is
  not an integration with 112 or any dispatch system. Precise coordinates and route geometry are left out.

### 7. Location and routing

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

### 8. Storage and privacy

- All sessions, incidents, analytics and callbacks are held **in memory** in the server process:
  `MAX_SESSIONS = 500` active calls, a 2-hour inactivity timeout, and 30 minutes for dropped-call
  callbacks. **Everything is lost when the server restarts.** (At the time; MongoDB persistence was added
  later.)
- Caller audio is processed in memory and never written to disk. Ending a call clears its location and
  route from memory.

### 9. Manual tests still required

1. Start the app (see the README quick start) and open the caller page in **Chrome and Edge**.
2. In Text, Voice and Discreet modes, check the banner and the 112 notice are visible.
3. With a key and `RAKSHA_LIVE_SPEECH=1` (consumes credits): microphone permission prompt, recording,
   transcription, Timbre playback (including the WAV header issue above), interrupting playback, and the
   text-only reply with Retry audio when Gnani is off.
4. Discreet mode with a screen reader: check how the `role="alert"` banner is announced.
5. Responder dashboard: takeover, review, simulated status, Markdown and JSON report export.
6. Real facility lookup and route map with network access, including the SVG fallback with Leaflet
   blocked.
7. Native-speaker review of all Hindi and Kannada text.

### 10. Limitations

1. All emergency dispatch and responder coordination are simulated.
2. Incident storage is in memory only and is lost on restart.
3. Evon is not deployed.
4. The 14-case multilingual benchmark is internal and not an independent evaluation.
5. The approved-speech whitelist approves individual lines, not their order.
6. When Timbre is off or fails, replies are text only.
7. `raksha_app.py` (tts_preflight section) is not covered by the approved-speech whitelist.
8. Dispatch-related patterns exist in both `raksha_app.py` (safety_guard section) and the tests. Changes must be mirrored.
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
18. (At the time) no authentication or rate limiting; both were added later (see Accounts, OTP and access control).
19. Facility lookup and routing depend on public OpenStreetMap and OSRM servers.

---

## Test and benchmark results

> **Simulation: not connected to real emergency services.** All numbers below were measured by running
> the project's own code on 10 November 2026. Nothing here is an independent evaluation.

### 1. Kinds of evidence

| Kind | What it shows | What it does not show |
|---|---|---|
| Automated tests (mocked) | The code behaves as designed against simulated responses from Gnani, Evon, OpenStreetMap and OSRM | That those real services behave the same way |
| Internal benchmark (14 cases) | Triage routes the project's own 14 example calls as the project expected | Accuracy on real calls; the cases and expected answers were written by the project |
| Live Gnani verification (6 calls) | Timbre and Prisma accepted Raksha's requests and returned usable results once, for scripted text | Recognition accuracy for real callers |

### 2. Automated tests

- **Command:** `RAKSHA_LIVE_SPEECH=0 python3 -m unittest tests.test_raksha`
- **Result:** 196 tests, 0 failures, 0 errors, 0 skipped (about 10 s; 10 November 2026, final run)
- **External calls:** none; every external service is mocked.
- Breakdown by test class: see [Automated tests: 143 passing](#2-automated-tests-143-passing).

### 3. Internal benchmark (14 cases)

Run with `GET /raksha/evaluation` or `incidents.run_evaluation_suite()`. Each case is one caller turn; a
case passes when the routed simulated extensions and the reply language match the expected values
written by the project (extension 1 police, 2 ambulance, 3 fire; an empty list means "hand to a human").

**Result on 10 November 2026: 14 of 14 cases passed.** With only 14 hand-written cases, this shows the
rules handle these examples; it is not a measure of accuracy and should not be quoted as one. Latency is
the time spent in triage code on the development laptop (not network or speech time) and varies between
runs.

| Language | Cases | Passed | Average triage time (this run) |
|---|---:|---:|---:|
| English (`en`) | 6 | 6 | 0.82 ms |
| Hindi (`hi`) | 4 | 4 | 0.50 ms |
| Kannada (`kn`) | 4 | 4 | 0.52 ms |
| **All** | **14** | **14** | **0.64 ms** |

| Case | Language | Category | Mode | Expected | Actual | Result |
|---|---|---|---|---|---|---|
| `en_fire` | en | Fire / Hazard | voice | [3] | [3] | Pass |
| `en_medical_cpr` | en | Medical Emergency | voice | [2] | [2] | Pass |
| `en_multi_accident` | en | Multi-Department | text | [2, 1] | [2, 1] | Pass |
| `en_police_whisper` | en | Law Enforcement / Safety Threat | discreet | [1] | [1] | Pass |
| `en_negation` | en | Negation Guard | text | [1] | [1] | Pass |
| `en_mental_health` | en | Mental Health Crisis | text | [] (human) | [] (human) | Pass |
| `hi_fire_native` | hi | Fire / Hazard | voice | [3] | [3] | Pass |
| `hi_medical_cpr` | hi | Medical Emergency | voice | [2] | [2] | Pass |
| `hi_negation_sov` | hi | Negation Guard | text | [1] | [1] | Pass |
| `hi_roman_multi` | hi | Multi-Department | text | [2, 1] | [2, 1] | Pass |
| `kn_fire_native` | kn | Fire / Hazard | voice | [3] | [3] | Pass |
| `kn_medical_cpr` | kn | Medical Emergency | voice | [2] | [2] | Pass |
| `kn_negation_sov` | kn | Negation Guard | text | [1] | [1] | Pass |
| `kn_roman_multi` | kn | Multi-Department | text | [2, 1] | [2, 1] | Pass |

"voice" and "discreet" in this table are the session mode. The benchmark feeds text directly; no audio is
recorded or transcribed.

### 4. Live speech round trip (10 November 2026)

One approved greeting per language was synthesised by Gnani Timbre (timbre-v2.5, voice Kavin) and the
audio was transcribed by Gnani Prisma (prisma-v2.5). Six calls, all HTTP 200, first attempt, no retries.

| Language | Prisma mode | Words matched | Differences |
|---|---|---|---|
| English | `transcribe` | 29 of 29 | Case and punctuation only |
| Hindi | `transcribe` | 28 of 30 identical; 2 spelled differently | `सिमुलेटेड` → `सिम्युलेटेड`; `emergency` → `इमरजेंसी`; punctuation dropped, comma added before `आपकी` |
| Kannada | `verbatim` | 23 of 24 identical; 1 spelled differently | `ಪ್ರೊಟೊಟೈಪ್` → `ಪ್ರೋಟೋಟೈಪ್`; punctuation dropped |

These are spelling and script differences, not changes of meaning.

**This was a synthetic, scripted TTS-to-STT round-trip test using approved greetings. It does not
establish speech recognition accuracy for real callers, accents, background noise, phone-quality audio
or distressed speech.**

### 5. Not evaluated

- Real-caller speech recognition accuracy.
- Triage accuracy on real or independently labelled calls (a larger human-labelled set is on the roadmap,
  planned and not built).
- Evon (not deployed).
- Code-mixed speech, other voices and v3.0 models, live.

---

## Evon deployment (not deployed)

> **Status: NOT DEPLOYED.** Evon is an optional conversation advisor (it may choose one of four approved
> questions and helps classify unclear calls). It has never been run for this project and has only been
> tested against mocks. Raksha does not need it: with `RAKSHA_LLM_URL` empty, the rule-based triage
> decides, and calls the rules cannot classify confidently are flagged for a human rather than guessed.
> Deploying it needs approved Hugging Face access, a cloud GPU (cost) and explicit approval.
>
> Launch files: [`deploy/serve_evon.sh`](deploy/serve_evon.sh) and
> [`deploy/docker-compose.evon.yml`](deploy/docker-compose.evon.yml).

### 1. Model

- **Hugging Face repository**: `https://huggingface.co/gnani/gnani-evon-v3.3-30B-A3B` (gated).
- **Size, languages and hardware requirements**: see the model card before provisioning. Not verified by
  this project.
- **Role in Raksha**: advisor only (`raksha_app.py`, llm section). Deterministic rules always run first;
  Evon returns strict JSON and can only pick an approved question; spoken and shown text comes only from
  the approved scripts. Category, severity, routing and first aid stay with the rules. A safety hold stops
  Evon questions on critical calls, during first aid, when a human is needed, or when the reply already
  asks something. If the health check (cached 30 s) fails, the rules are used immediately.

### 2. Hardware
Do **not** download or run this model on a laptop. Use a cloud host with a datacenter NVIDIA GPU sized
from the model card. `serve_evon.sh` reads the tensor-parallel size from `EVON_TP_SIZE` (default `1`).

### 3. Secrets on the GPU host (never in this repository)
1. Open `https://huggingface.co/gnani/gnani-evon-v3.3-30B-A3B` while signed in and request access; a token
   alone does not grant access to a gated model.
2. Create a read-only token at `https://huggingface.co/settings/tokens`.
3. On the GPU host only (for example in the host's secret manager or a root-only environment file):
   ```bash
   export HF_TOKEN="<your Hugging Face read token>"
   export EVON_API_KEY="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
   ```
   Both launch files refuse to start without these. Neither value is written into any file in `deploy/`.

### 4. Launching on the GPU host
The server listens on **`127.0.0.1:8000` only** and requires `EVON_API_KEY` on every request.

- **Option A, vLLM** (default): `pip install vllm` (a version supported by the model card), then
  `bash deploy/serve_evon.sh vllm`.
- **Option B, SGLang**: `pip install sglang`, then `bash deploy/serve_evon.sh sglang`.
- **Option C, Docker Compose**: `docker compose -f deploy/docker-compose.evon.yml up -d`. The image is
  pinned to `vllm/vllm-openai:v0.12.0`; **this tag has not been checked against the model card**, so
  confirm a supported version before deploying.

Check on the host: `curl -H "Authorization: Bearer $EVON_API_KEY" http://127.0.0.1:8000/v1/models`.

### 5. HTTPS reverse proxy
Raksha must reach Evon over HTTPS. On the GPU host, run a reverse proxy (for example Caddy or nginx) with a
real certificate for your domain that forwards `https://<your-domain>/v1/` to `http://127.0.0.1:8000/v1/`.
Open only port 443 in the host firewall (never 8000). The proxy passes the `Authorization` header through,
so vLLM or SGLang still checks the API key.

### 6. Connecting Raksha
In Raksha's `.env` (copied from `.env.example`):
```ini
RAKSHA_LLM_URL=https://<your-domain>/v1/chat/completions
RAKSHA_LLM_MODEL=gnani/gnani-evon-v3.3-30B-A3B
RAKSHA_LLM_API_KEY=<same value as EVON_API_KEY>
RAKSHA_LLM_TIMEOUT=4
RAKSHA_LLM_CONNECT_TIMEOUT=2
```
Restart Raksha and, signed in as a responder, open `GET /raksha/evon/health`; it must show
`"status": "ok"`. In production mode Raksha refuses a plain `http://` Evon address unless it is on the
same machine. If the endpoint is unreachable or `RAKSHA_LLM_URL` is empty, Raksha uses its deterministic
multilingual rules and flags unclear calls for a human.
=======
# Raksha_Emergency_Assistant
An AI Powered Emergency Assistance Agent that helps you connect to the right emergency service even when you cannot speak!
>>>>>>> 58f97c6786bc3562508fd14b41be5d4d42cab3a9
