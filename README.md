# Raksha — Multilingual Emergency Communication, Triage & Simulated Routing Platform

> **SIMULATION ONLY — NOT CONNECTED TO REAL EMERGENCY SERVICES**
> This system is an academic / internship prototype for organizational emergency triage and simulated department routing. It does **not** dial `112` / `108` / `100` / `101` / `911`, dispatch real emergency units, or persist caller audio.

---

## Overview

**Raksha** is a safety-critical multilingual emergency communication and triage assistant supporting **English (`en-IN`)**, **Hindi (`hi-IN`)**, **Kannada (`kn-IN`)**, and code-mixed speech/text.

### Architecture & Key Capabilities
1. **Three Interaction Modes (`Voice`, `Text`, `Discreet`)** sharing the same deterministic triage session (`CallSession`):
   - **Voice Mode**: Uses Gnani **Prisma v2.5** (`prisma-v2.5`, alias `prisma-v3.0`) Speech-to-Text (`https://api.vachana.ai/stt/v3`) and **Timbre v2.5** (`timbre-v2.5`, alias `timbre-v3.0`, voice `Kavin`, speed `1.0`, WAV output) Text-to-Speech (`https://api.vachana.ai/api/v1/tts/inference`), with automatic fallback to Web Speech API (`SpeechRecognition` / `speechSynthesis`) when `RAKSHA_LIVE_SPEECH=false`.
   - **Text Mode**: Full keyboard chat interface working without microphone permission.
   - **Discreet / Silent Threat Mode**: Low-profile muted interface using ultra-short safe responses (`DISCREET_LINES`) and silent audio suppression.
2. **Deterministic Safety-First Triage (`triage.py`, `engine.py`, `scripts.py`)**:
   - Re-evaluates emergency category (`medical`, `fire`, `police`, `disaster`), severity (`1`..`5`), priority (`P1`..`P4`), injuries, active threats, third-party caller status, classification confidence, and uncertainty reasons on every turn.
   - Handles English, Hindi, and Kannada pre-negations and Dravidian/Indo-Aryan SOV post-negations (while preserving vital-sign emergencies such as `"not breathing"`, `"सांस नहीं"`, `"ಉಸಿರು ಇಲ್ಲ"`).
   - Never allows an LLM to generate unapproved first-aid or safety instructions—all caller prompts and first-aid instructions come exclusively from verified scripts in `scripts.py`.
3. **Optional Structured Classification Fallback (`llm.py`)**:
   - Integrates **Gnani Evon v3.3** (`gnani/gnani-evon-v3.3-30B-A3B`) via an OpenAI-compatible cloud GPU endpoint (`vLLM` / `SGLang` in `deploy/`), stripping `<think>...</think>` blocks and enforcing strict JSON validation.
4. **Incident Management, Responder Dashboard & Analytics (`incidents.py`, `routes.py`, `static/responder.html`)**:
   - Live multi-incident Responder Queue at `/raksha/responder`.
   - Geospatial + temporal duplicate flagging (`possible_duplicate` within `0.6 km` and `30 minutes` of the same category, without auto-merging).
   - Human operator takeover (`POST /raksha/incidents/{call_id}/takeover`), simulated department lifecycle (`notified` -> `acknowledged` -> `responding` -> `resolved`), responder review/correction, and Markdown/JSON handover report export.
   - Measured Analytics (`/raksha/analytics`) and 14-case Multilingual Evaluation Suite (`/raksha/evaluation` and `EVALUATION_REPORT.md`).

---

## Quick Start (Port `8010`)

```powershell
cd C:\Users\Asif\OneDrive\Desktop\Raksha\Internship_project
pip install -r requirements.txt
python raksha_app.py
```

By default, `raksha_app.py` binds to `127.0.0.1:8010` (`RAKSHA_PORT=8010`).

- **Caller Interface (Voice / Text / Discreet)**: `http://127.0.0.1:8010/raksha/`
- **Responder & Analytics Dashboard**: `http://127.0.0.1:8010/raksha/responder`
- **System & Model Configuration Status**: `http://127.0.0.1:8010/raksha/config`

### Gnani speech (Prisma STT / Timbre TTS) and the credit guard

- `RAKSHA_LIVE_SPEECH` is enforced **server-side**. Unless it is `1`/`true` (and a key is configured), `/raksha/tts`
  and `/raksha/call/{id}/audio` return `503` without calling Gnani, and spoken replies use the browser voice.
- The caller screen always shows the voice actually in use ("Voice: Gnani Timbre …" or
  "Voice: Browser speech (fallback — reason)"). `/raksha/config` → `tts.active_provider` / `tts.fallback_reason`.
- Environment variables are read at server start: **restart the server** after changing `.env`.
- Dry-run the exact Timbre request (no network, key redacted):
  `python -m plugins.raksha.tts_preflight --lang en-IN`
- One controlled live request (consumes credits):
  `RAKSHA_LIVE_SPEECH=1 python -m plugins.raksha.tts_preflight --send --out /tmp/raksha_tts_test.wav`

### Stale server check

`/raksha/config` → `safety_wording` reports the loaded wording version and `stale: true` if `scripts.py`
changed on disk after the server started; the caller screen shows a warning banner. Restart the server if so.

---

## API Endpoints (`/raksha`)

| Method | Path | Purpose |
| :--- | :--- | :--- |
| `GET` | `/raksha/` | Caller UI (Voice, Text, and Discreet modes) |
| `GET` | `/raksha/responder` | Responder Queue, Incident Inspector & Analytics Dashboard |
| `GET` | `/raksha/config` | System status, supported languages, Gnani model config (no keys exposed) |
| `POST` | `/raksha/call/start` | Start a new incident session (`lang`, `mode`, `lat`, `lon`, `location_source`) |
| `POST` | `/raksha/call/{id}/utterance` | Process caller text/transcript turn (`text`, `stt_confidence`, `lang`, `mode`) |
| `POST` | `/raksha/call/{id}/audio` | Upload WAV audio for Gnani Prisma v2.5 STT + triage + optional Timbre v2.5 TTS |
| `POST` | `/raksha/call/{id}/location` | Update caller coordinates (`lat`, `lon`, `accuracy_m`, `location_source`) |
| `POST` | `/raksha/call/{id}/end` | End call session and return final summary |
| `GET` | `/raksha/call/{id}` | Retrieve full incident state (`incident_record` included) |
| `POST` | `/raksha/tts` | Synthesize approved `scripts.py` prompt via Timbre v2.5 (`Kavin`) |
| `GET` | `/raksha/tts/{cache_key}` | Stream cached WAV audio (`audio/wav`) for browser `<audio>` playback |
| `GET` | `/raksha/incidents` | List all active/recent incidents with duplicate flags and filters |
| `POST` | `/raksha/incidents/{id}/takeover` | Trigger human responder takeover (`operator_note`, `responder_id`) |
| `POST` | `/raksha/incidents/{id}/department` | Update simulated department status (`notified`, `acknowledged`, `responding`, `resolved`) |
| `POST` | `/raksha/incidents/{id}/review` | Apply human responder category/severity review & notes |
| `GET` | `/raksha/incidents/{id}/report` | Export incident handover report (`?format=markdown` or `?format=json`) |
| `GET` | `/raksha/analytics` | Retrieve measured session, language, latency, and triage metrics |
| `GET` | `/raksha/evaluation` | Run the 14-case multilingual benchmark suite and return measured metrics |
| `GET` | `/raksha/stations` | List simulated emergency response stations (`medical`, `fire`, `police`, `disaster`) |

---

## Running Tests

```powershell
cd C:\Users\Asif\OneDrive\Desktop\Raksha\Internship_project
python -m unittest tests.test_raksha -v
```
