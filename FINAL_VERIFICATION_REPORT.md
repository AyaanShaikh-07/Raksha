# RAKSHA — Final Integration & Pre-Submission Verification Report

**Project Root**: `C:\Users\Asif\OneDrive\Desktop\Raksha\Internship_project`  
**Verification Date**: November 9, 2026  
**Automated Test Suite Status**: **52 / 52 tests passing** (`0.475s`)  
**Multilingual Benchmark Status**: **14 / 14 cases passing** (`100.0%` category, priority, negation, and language accuracy; `3.597 ms` avg triage latency)  
**Live API Calls Executed**: **0** (strictly gated pending explicit user approval; zero API credits consumed)

---

## Part 1: 12-Point Verification Audit

### 1. Gnani Prisma v2.5 Speech-to-Text (`plugins/raksha/speech.py`)
- **Client Implementation**: `PrismaSTT` in `plugins/raksha/speech.py`
- **Official Endpoint**: `https://api.vachana.ai/stt/v3` (override via `GNANI_PRISMA_URL`)
- **Model Identifier**: `prisma-v2.5` by default (`normalize_stt_model()` also supports `prisma-v3.0`, `v2.5`, `v3.0` via `GNANI_PRISMA_MODEL`)
- **Request Format**: HTTP `POST` `multipart/form-data`:
  - Headers: `X-API-Key-ID: <GNANI_API_KEY>`, `X-API-Request-ID: req_<12-hex-uuid>`
  - Form Fields (`data`):
    - `language_code`: `en-IN` | `hi-IN` | `kn-IN`
    - `format`: `"transcribe"` for `en-IN` and `hi-IN` (ITN enabled), `"verbatim"` for `kn-IN`, or `"codemix"` when `code_mixed=True` / `output_format="codemix"`
    - `model`: `"prisma-v2.5"` (or `"prisma-v3.0"`)
  - File Upload (`files`): `audio_file: (filename, io.BytesIO(prepared_wav_bytes), "audio/wav")`
- **Audio Validation & In-Memory Resampling (`validate_and_prepare_audio`)**:
  - Enforces non-empty audio, max payload size (`10 MB`), max duration (`<= 30.0s`), magic-byte detection (`RIFF/WAVE`, `ID3/MP3`, `fLaC`, `OggS`, `EBML/WebM`), and in-memory stereo/48kHz-to-16kHz mono 16-bit PCM WAV resampling. Zero caller recordings are ever written to disk.
- **Environment Variables & Credential Status**:
  - `GNANI_API_KEY` (or `GNANI_PRISMA_API_KEY`) resolves only from environment variables or a local `.env` file (git-ignored). The former plaintext key-file fallback was removed on 10 Nov 2026 and the key was rotated.
  - Live network calls are gated by `RAKSHA_LIVE_SPEECH=false` by default so no credits are consumed without approval.

### 2. Gnani Timbre v2.5 Text-to-Speech (`plugins/raksha/speech.py`)
- **Client Implementation**: `TimbreTTS` and `TTSCache` in `plugins/raksha/speech.py`
- **Official Endpoint**: `https://api.vachana.ai/api/v1/tts/inference` (override via `GNANI_TIMBRE_URL`)
- **Model & Voice Configuration**:
  - `model`: `"timbre-v2.5"` (default; `normalize_tts_model()` also supports `"timbre-v3.0"`)
  - `voice`: `"Kavin"` (override via `GNANI_TIMBRE_VOICE`)
  - `speed`: `1.0` (validated range `0.5` .. `2.0`)
  - `sample_rate`: `16000` Hz
  - `language`: `"en-IN"` | `"hi-IN"` | `"kn-IN"`
  - `audio_config`: `{"sample_rate": 16000, "encoding": "linear_pcm", "num_channels": 1, "sample_width": 2, "container": "wav"}`
- **Audio Output & Browser Playback Wiring**:
  - Validates returned WAV/PCM bytes or base64 JSON `audio_content`, wraps raw PCM in a canonical RIFF/WAVE header (`ensure_wav_container`) if needed, caches deterministically by SHA-256 (`compute_tts_cache_key`), and serves `audio/wav` via `GET /raksha/tts/{cache_key}` to the browser's `<audio>` player (`playServerWav()` in `plugins/raksha/static/index.html`).
  - Only approved system scripts from `plugins/raksha/scripts.py` (`LINES`, `FIRST_AID`, `DISCREET_LINES`) are synthesized.

### 3. Gnani Evon v3.3 (`gnani/gnani-evon-v3.3-30B-A3B`) Status (`plugins/raksha/llm.py`)
- **Status Determination**: **Configured and wired in code + cloud GPU deployment artifacts prepared (`deploy/`), but NOT currently deployed to a live cloud GPU endpoint (`endpoint_configured: false`)**.
- **Runtime Inspection (`llm.evon_status()`)**:
  - `model`: `"gnani/gnani-evon-v3.3-30B-A3B"`
  - `hf_url`: `"https://huggingface.co/gnani/gnani-evon-v3.3-30B-A3B"`
  - `enabled`: `false` (`RAKSHA_LLM_URL` is unset in the local environment)
  - `hf_token_configured`: `false` (`HF_TOKEN` is unset in the local environment)
  - `role`: `"classification_only_fallback"`
- **Safety & Fallback Behavior**:
  - Per project constraints, the 63.5 GB FP8 MoE model was not downloaded to the laptop and no paid GPU hosting was provisioned.
  - When `RAKSHA_LLM_URL` is unset or unreachable, `CallSession` seamlessly uses deterministic multilingual rules (`triage.py`) and escalates ambiguous turns (`escalate_human=True`) without crashing or blocking the call.
  - When connected to a vLLM/SGLang endpoint (`deploy/start_evon_vllm.sh` or `deploy/start_evon_sglang.sh`), `LLMClient` strips `<think>...</think>` tags, enforces `temperature=0.6, top_p=0.95`, validates strict JSON classification keys (`service`, `severity`, `confidence`), and rejects any response attempting to generate free-form advice (`reply`, `advice`, `first_aid`, `instructions`, `message`, `script`).

### 4. End-to-End Multilingual Pipeline (`en-IN`, `hi-IN`, `kn-IN`, Romanized & Code-Mixed)
- **English (`en-IN`)**: Verified native text, audio upload (`POST /raksha/call/{id}/audio`), triage classification, negation (`"no fire"` vs `"not breathing"`), and English `LINES` / `FIRST_AID` / `DISCREET_LINES`.
- **Hindi (`hi-IN`)**: Verified Devanagari (`"मेरे घर में आग लगी है और धुआं है"`, `"मेरे पिताजी गिर गए हैं, सांस नहीं ले रहे हैं"`) and Romanized Hinglish (`"ghar mein aag lagi hai"`, `"saans nahi aa rahi"`, `"chori ho gayi"`), Hindi SOV post-negations (`"आग नहीं है"`), and Hindi scripts.
- **Kannada (`kn-IN`)**: Verified Kannada script (`"ಮನೆಯಲ್ಲಿ ಬೆಂಕಿ ಹತ್ತಿದೆ"`, `"ರಸ್ತೆಯಲ್ಲಿ ದೊಡ್ಡ ಅಪಘಾತ ಆಗಿದೆ, ರಕ್ತ ಬರುತ್ತಿದೆ"`) and Romanized Kanglish (`"maneyalli benki ide"`, `"usiru illa"`, `"kalla bandiddane"`), Kannada SOV post-negations (`"ಬೆಂಕಿ ಇಲ್ಲ"`), and Kannada scripts.
- **Mid-Call Language Switching**: Verified seamless mid-call switching (`en` -> `hi` -> `kn`) within a single `CallSession`, preserving all accumulated incident services, severity, and location state while switching response scripts and TTS language codes immediately.

### 5. Voice Mode, Text Mode, and Discreet Mode (`index.html`, `engine.py`, `routes.py`)
- **Shared Triage Engine**: All three modes operate on the same `CallSession` instance and can be switched mid-session (`POST /raksha/call/{id}/utterance` with `mode="voice" | "text" | "discreet"`).
- **Voice Mode (`mode="voice"`)**: Full microphone + Gnani Prisma v2.5 STT / Web Speech fallback + Gnani Timbre v2.5 TTS / browser synthesis playback.
- **Text Mode (`mode="text"`)**: Works completely without microphone permissions via the text chat bar (`#text-chat-form`) and quick scenario chips.
- **Discreet Mode (`mode="discreet"`)**: Mutes all audio output (`speechSynthesis.cancel()`, `ttsAudioPlayer.pause()`, `tts_url=None`), switches the UI to a low-profile layout, uses ultra-short prompts (`DISCREET_LINES` in `en`, `hi`, `kn`), and provides one-tap silent action buttons (`1: Police / Danger`, `2: Medical Help`, `3: Fire`, `Yes / Unsafe`, `Share GPS Now`).

### 6. Responder Dashboard, Multiple Incidents, Duplicate Flagging, Takeover, Simulated Departments & Report Exports
- **Responder Dashboard (`GET /raksha/responder`)**: Serves `plugins/raksha/static/responder.html` with live filterable incident queue, priority badges (`P1`..`P4`), confidence/uncertainty pills, transcript & timeline view, and analytics panel.
- **Multiple Simultaneous Incidents (`GET /raksha/incidents`)**: Tracks concurrent calls sorted by priority and severity.
- **Duplicate Flagging (`incidents.check_duplicates`)**: Automatically flags incidents within `0.6 km` and `30 minutes` sharing the same emergency category (`possible_duplicate: true`, `duplicate_of: [<call_id>]`) while keeping both incidents separate (never auto-merging).
- **Human Takeover (`POST /raksha/incidents/{id}/takeover`)**: Marks `human_takeover=True`, `status="human_takeover"`, records `operator_note` and `responder_id`, and logs a timeline event.
- **Simulated Department Acknowledgements (`POST /raksha/incidents/{id}/department`)**: Transitions simulated departments (`medical`, `fire`, `police`, `disaster`) through `notified` -> `acknowledged` -> `responding` -> `resolved` with `simulation_only: true`.
- **Responder Review (`POST /raksha/incidents/{id}/review`)**: Allows human responders to override category (`reviewed_category`), severity (`reviewed_severity`), and attach `responder_notes`.
- **Handover Report Export (`GET /raksha/incidents/{id}/report?format=markdown|json`)**: Exports structured Markdown or JSON incident handover reports with timeline, priority change log, unknown fields, and simulation disclaimer.

### 7. Complete Browser Workflow Verification
- Verified HTML/DOM structure and frontend-to-backend route contracts across both browser interfaces (`GET /raksha/` and `GET /raksha/responder`):
  - Mode selector tabs (`#mode-voice-btn`, `#mode-text-btn`, `#mode-discreet-btn`), language selector (`#lang-select` for `en-IN`, `hi-IN`, `kn-IN`), discreet action bar (`#discreet-quick-bar`), text chat input (`#text-chat-input`), and responder dashboard link (`href="/raksha/responder"`).
  - Full browser API lifecycle tested through `TestClient`: `GET /raksha/` -> `GET /raksha/config` -> `POST /raksha/call/start` -> `POST /raksha/call/{id}/utterance` -> `POST /raksha/call/{id}/audio` -> `POST /raksha/tts` -> `GET /raksha/tts/{cache_key}` -> `GET /raksha/responder` -> `GET /raksha/incidents` -> `POST /raksha/incidents/{id}/takeover` -> `POST /raksha/incidents/{id}/department` -> `POST /raksha/incidents/{id}/review` -> `GET /raksha/incidents/{id}/report?format=markdown` -> `GET /raksha/analytics` -> `POST /raksha/call/{id}/end`.

### 8. API Key & Credential Security Audit
- **Zero Frontend / HTTP Exposure**: Scanned `GET /raksha/`, `GET /raksha/responder`, `GET /raksha/config`, `GET /raksha/incidents`, `GET /raksha/analytics`, and `GET /raksha/evaluation` against the actual key loaded at the time (9 Nov 2026) — **0 occurrences** (`key_leaked_in_endpoints: []`).
- **Zero Source File Hardcoding**: Scanned all files under `C:\Users\Asif\OneDrive\Desktop\Raksha\Internship_project` — **0 occurrences** (`key_leaked_in_files: []`).
- **Zero Log Leakage on Error**: Verified by `test_prisma_error_handling_never_leaks_api_key` across HTTP `401`, `403`, `429`, `500`, Cloudflare WAF blocks, and timeouts.
- **GitHub Protection (`.gitignore`)**: Created `.gitignore` in both `C:\Users\Asif\OneDrive\Desktop\Raksha\.gitignore` and `C:\Users\Asif\OneDrive\Desktop\Raksha\Internship_project\.gitignore` explicitly excluding `.env`, `.env.*`, `Raksha.txt`, `*.key`, and `*.pem`.

### 9. Simulation Disclaimer Visibility
- Clearly visible in:
  - Caller UI (`plugins/raksha/static/index.html`): Top banner `"SIMULATION: NOT CONNECTED TO REAL EMERGENCY SERVICES — Academic prototype"` and call card disclaimer `"Simulation: not connected to real emergency services"`.
  - Responder Dashboard (`plugins/raksha/static/responder.html`): Header badge `"SIMULATION ONLY — NO REAL DISPATCH"`.
  - All API responses (`session.snapshot()["disclaimer"]` and `incident_record()["simulation_disclaimer"]`): `"Simulation: not connected to real emergency services"`.
  - Exported Handover Reports (`format_handover_report`): Header blockquote `> **Simulation: not connected to real emergency services**`.

### 10. Application Port & Documentation Consistency
- **Confirmed Port**: `8010` (`RAKSHA_PORT=8010` in `raksha_app.py` and `.env.example`).
- **Updated Documentation**: Both `Internship_project/README.md` and `Internship_project/plugins/raksha/README.md` document `http://127.0.0.1:8010/raksha/` and `http://127.0.0.1:8010/raksha/responder`.

### 11. Prevention of Real Emergency Calls or External Dispatches
- Verified by `test_no_real_emergency_numbers_in_any_script_language` and `test_output_schema_and_no_real_numbers`:
  - Neither `scripts.py` (`LINES`, `FIRST_AID`, `DISCREET_LINES` across `en`, `hi`, `kn`) nor any session snapshot or station routing output contains real emergency phone numbers (`112`, `108`, `100`, `101`, `911`) or `tel:` dial links.
  - All station routing (`plugins/raksha/location.py`) and department status transitions (`plugins/raksha/engine.py`) are 100% in-memory simulations.

### 12. Remaining Limitations & Operational Notes
1. **In-Memory Session Store (`_CALLS` in `routes.py`)**: Active incidents and analytics counters are held in process memory (with a cap of 200 active sessions) and reset when the FastAPI server restarts. Simultaneously, `calls.db` (SQLite) records only minimal call metadata without storing caller audio or post-call GPS coordinates (by privacy design).
2. **Evon v3.3 Cloud GPU Hosting**: Because `gnani/gnani-evon-v3.3-30B-A3B` is a 30B-parameter (63.5 GB FP8) gated Hugging Face model requiring an 80 GB cloud GPU (H100/A100) via vLLM or SGLang, `RAKSHA_LLM_URL` is not active by default on a local laptop. The deterministic multilingual triage engine handles all standard and code-mixed emergency scenarios directly and escalates ambiguous calls to human responders.
3. **Browser WebM/Opus Uploads without FFmpeg**: The Python standard library `wave` module resamples uncompressed `WAV` files in memory (`48kHz`/`44.1kHz` stereo to `16kHz` mono PCM). The browser voice client (`index.html`) records/encodes PCM WAV directly in JavaScript (`encodeWAV`) before uploading to `/raksha/call/{id}/audio`, ensuring full compatibility without requiring external `ffmpeg` binaries.

---

## Part 2: Strict Categorization of Verification Results

### A. Verified with Automated Tests (52 / 52 Passing in `tests/test_raksha.py`)
- **Prisma v2.5 & v3.0 STT Request Construction & Audio Validation**:
  - `test_audio_validation_and_in_memory_resampling` (16kHz/48kHz WAV resampling, >30s duration rejection, empty/corrupt audio rejection)
  - `test_prisma_error_handling_never_leaks_api_key` (401, 403, 429, Cloudflare WAF, timeout handling without key exposure)
  - `test_phase1_prisma_and_timbre_v25_and_v30_model_support`
- **Timbre v2.5 & v3.0 TTS Parameter Validation & Deterministic Caching**:
  - `test_timbre_parameter_validation` (voice `Kavin`, speed bounds `0.5..2.0`, sample rate validation, empty text rejection)
- **Multilingual Triage, Negations, Romanized & Code-Mixed Speech (`en-IN`, `hi-IN`, `kn-IN`)**:
  - `test_multilingual_negations_and_vital_sign_exceptions`
  - `test_mid_call_language_switching_all_three_languages`
  - `test_code_mixed_hinglish`, `test_code_mixed_kanglish`
  - `test_hindi_reply_in_hindi`, `test_kannada_reply_in_kannada`
- **Voice Mode, Text Mode & Discreet Mode**:
  - `test_phase1_voice_text_and_discreet_modes_share_session_and_triage`
- **Confidence, Uncertainty & Zero Hallucinated Fields**:
  - `test_phase2_confidence_uncertainty_and_no_invented_fields`
- **Incident Lifecycle, Timeline, Priority Reassessment & Duplicate Flagging**:
  - `test_phase3_structured_incident_timeline_priority_reassessment_and_duplicate_flagging`
- **Responder Dashboard, Human Takeover, Simulated Department Status & Responder Review**:
  - `test_phase4_responder_dashboard_takeover_simulated_dept_and_review`
- **Analytics, Markdown/JSON Handover Reports & 14-Case Measured Evaluation Suite**:
  - `test_phase5_analytics_exportable_reports_and_measured_evaluation`
- **Privacy, Safety & No Real Emergency Numbers**:
  - `test_no_audio_or_location_persisted_after_call_end`
  - `test_no_real_emergency_numbers_in_any_script_language`
  - `test_output_schema_and_no_real_numbers`
- **Core Emergency Scenarios & Geospatial Routing**:
  - All 8 `DemoScenarios` tests, all 16 `Situations` tests, and all 3 `Geo` Haversine/station routing tests.

### B. Verified with Mocked Integrations
- **Gnani Prisma v2.5 End-to-End Audio Pipeline (`POST /raksha/call/{id}/audio`)**:
  - Verified with injected `http_post` mock returning realistic Vachana STT JSON payloads across English (`test_e2e_english_audio_pipeline`), Hindi (`test_e2e_hindi_audio_pipeline_native_and_romanized`), Kannada (`test_e2e_kannada_audio_pipeline_native_and_romanized`), and `codemix` (`test_prisma_transcribe_en_hi_kn_and_codemix`).
- **Gnani Timbre v2.5 End-to-End TTS Synthesis & WAV Caching (`POST /raksha/tts`, `GET /raksha/tts/{cache_key}`)**:
  - Verified with injected `http_post` mock returning WAV bytes / base64 PCM across `en-IN`, `hi-IN`, and `kn-IN` (`test_timbre_synthesize_en_hi_kn_and_cache`).
- **Gnani Evon v3.3 (`gnani/gnani-evon-v3.3-30B-A3B`) OpenAI-Compatible Inference Fallback**:
  - Verified with mocked vLLM/SGLang responses including `<think>...</think>` reasoning trace stripping (`test_evon_default_model_and_thinking_tag_stripping`), rule-priority protection (`test_evon_fallback_used_only_when_rules_ambiguous_and_never_overrides_rules`), forbidden advice key rejection (`test_evon_rejects_malformed_low_confidence_or_forbidden_advice_keys`), and timeout fallback (`test_evon_unavailable_falls_back_safely_to_rules_and_human_escalation`).

### C. Verified with Actual Live API Calls
- **None (0 live API calls made)**.
  - Per your explicit safety instruction (*"Do not make a live API request until I approve it... Do not consume API credits, deploy publicly, or incur any costs without my explicit approval"*), `RAKSHA_LIVE_SPEECH` remained `false` and no live HTTP requests were sent to `api.vachana.ai` or Hugging Face.

### D. Not Tested
1. **Live Network Round-Trip to Gnani Vachana API (`https://api.vachana.ai/stt/v3` and `https://api.vachana.ai/api/v1/tts/inference`)**: Not executed to avoid consuming API credits without explicit approval.
2. **Live Cloud GPU Inference with `gnani/gnani-evon-v3.3-30B-A3B`**: Not executed because no remote 80 GB cloud GPU endpoint (`RAKSHA_LLM_URL`) or gated `HF_TOKEN` is provisioned in the local environment.
3. **Physical Microphone & Speaker Hardware Capture in a Live Desktop Browser Window**: Automated tests verified WAV encoding/upload and `/raksha/tts/{cache_key}` `audio/wav` streaming via `TestClient`, but physical microphone capture and speaker output require a human tester in Chrome/Edge.

### E. Failed
- **None (0 automated test failures; 0 security check failures)**.

---

## Part 3: Manual Verification Tests & Exact Commands to Run

Below are the exact manual tests you should perform to complete live browser and (optional) live Gnani API verification.

### Test 1: Run the Complete 52-Test Automated Suite
```powershell
cd C:\Users\Asif\OneDrive\Desktop\Raksha\Internship_project
python tests\test_raksha.py -v
```

### Test 2: Start the Raksha Server & Test the Browser Workflow (Zero API Credits)
1. Start the application on port `8010`:
```powershell
cd C:\Users\Asif\OneDrive\Desktop\Raksha\Internship_project
python raksha_app.py
```
2. Open the **Caller Interface** in Chrome or Edge:
   - URL: `http://127.0.0.1:8010/raksha/`
   - Verify the top red banner: `"SIMULATION: NOT CONNECTED TO REAL EMERGENCY SERVICES"`.
   - **Text Mode**: Click **Text Mode**, select `English (en-IN)`, `हिन्दी (hi-IN)`, or `ಕನ್ನಡ (kn-IN)`, click **Start Emergency Session**, and send a message in each language:
     - English: `There is a house fire and heavy smoke near MG Road`
     - Hindi: `मेरे घर में आग लगी है और धुआं है`
     - Kannada: `ರಸ್ತೆಯಲ್ಲಿ ದೊಡ್ಡ ಅಪಘಾತ ಆಗಿದೆ, ರಕ್ತ ಬರುತ್ತಿದೆ`
   - **Discreet Mode**: Click **Discreet Mode** and verify audio is muted (`AUDIO MUTED`), responses are ultra-short, and the one-tap silent buttons (`1: Police / Danger`, `2: Medical Help`, `3: Fire`) update triage immediately.
3. Open the **Responder & Analytics Dashboard** in a second tab:
   - URL: `http://127.0.0.1:8010/raksha/responder`
   - Select an active incident in the left queue.
   - Click **Acknowledge**, **Responding**, and **Resolved** under *Simulated Department Routing*.
   - Enter an operator note and click **Trigger Human Takeover**.
   - Click **Export Markdown Report** and **Export JSON Report** to verify handover report generation.

### Test 3: Optional Live Gnani Prisma v2.5 STT & Timbre v2.5 TTS Smoke Test (Consumes 1 STT + 1 TTS Credit)
> **Note**: Run this **only** if you want to make a live network call to `api.vachana.ai` using the `GNANI_API_KEY` set in your local `.env`.

1. **Single-Request CLI Smoke Test (1 TTS + 1 STT call)**:
```powershell
cd C:\Users\Asif\OneDrive\Desktop\Raksha\Internship_project
$env:RAKSHA_LIVE_SPEECH="true"
python -c "from plugins.raksha.speech import TimbreTTS, PrismaSTT; tts = TimbreTTS(); res_tts = tts.synthesize_with_metadata('Your emergency call has been received.', lang='en-IN'); print('TTS WAV bytes:', len(res_tts['audio_bytes']), 'cached:', res_tts['cached']); stt = PrismaSTT(); res_stt = stt.transcribe(res_tts['audio_bytes'], lang='en-IN'); print('STT Response:', res_stt)"
```
2. **Run the Full Web App with Live Gnani Speech Enabled**:
```powershell
cd C:\Users\Asif\OneDrive\Desktop\Raksha\Internship_project
$env:RAKSHA_LIVE_SPEECH="true"
python raksha_app.py
```
Then open `http://127.0.0.1:8010/raksha/` in Chrome/Edge, select **Voice Mode**, start a call, speak into your microphone in English, Hindi, or Kannada, and verify that Gnani Prisma v2.5 transcribes your speech and Gnani Timbre v2.5 (`Kavin`) plays back the WAV response in the browser.
