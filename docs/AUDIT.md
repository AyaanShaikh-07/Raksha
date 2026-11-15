# Raksha End-to-End Execution Path Audit

This audit traces the current Raksha codebase (`raksha_app.py`, `conversation/manager.py`, `conversation/state.py`, `index.html`, `responder.html`) across all 14 core execution paths, identifying root causes of remaining defects before stabilization edits.

---

## 1. Standard Chat Mode Initialization & Greeting
- **Path**: `index.html` -> `startCall()` -> `POST /raksha/call/start` -> `raksha_app.py:CallSession.greeting()`.
- **Observed**:
  - `index.html` hides `#chatLocSlot` in Chat mode and sets initial greeting to `"You are now in chat mode. How can I assist you?"`.
  - **Defect (`raksha_app.py:4559`)**: `CallSession.greeting()` calls `self.say("using_location")` when location is provided, but `"using_location"` is missing from `LINES` in `raksha_app.py`, raising `KeyError: 'using_location'` in `tests/test_raksha.py` and `tests/test_conversation_manager.py`.

## 2. Casual / Non-Emergency Conversation
- **Path**: `POST /raksha/call/{id}/turn` -> `conversation/manager.py:conversation_reply()` -> `compose_response()`.
- **Observed**:
  - **Defect**: Casual messages (e.g., `"I like anime and football"`, `"Do you like it?"`) can fall through to emergency classification or generic emergency prompts when no emergency keywords are present, instead of staying in casual/non-emergency handling.
  - **Fix needed**: Add a casual/non-emergency guard in `conversation/manager.py` when there is no active emergency category and no emergency indicators, plus a regression test in `tests/test_conversation_manager.py`.

## 3. Medical Conversation Continuity
- **Path**: `conversation/manager.py` -> medical-context guard (`test_60`).
- **Observed**:
  - Preserves `medical` category across turns (e.g., `"I have high fever"` -> `"From the last 2 days. I also am feeling dizzy"` -> `"I don't have any other symptoms"`), continuing with relevant medical follow-up questions rather than resetting to generic category selection.
  - **Status**: Working (`test_60` passed).

## 4. Personal-Threat / Danger Conversation
- **Path**: `conversation/manager.py` -> danger classification -> lifecycle progression.
- **Observed**:
  - Transitions deterministically through `INCIDENT_REPORTED` -> `TRIAGE_IN_PROGRESS` -> `SERVICE_RECOMMENDED` -> `SERVICE_CONFIRMATION_PENDING` -> `LOCATION_PENDING` -> `LOCATION_CONFIRMED` -> `HANDOFF_COMPLETE` -> `WAITING_FOR_HELP` -> `INCIDENT_RESOLVED` -> `INCIDENT_CLOSED` (`test_61` passed).

## 5. Discreet Mode (`#tabDiscreet`)
- **Path**: `index.html` -> `#tabDiscreet` tab selection.
- **Observed**:
  - **Defect**: Discreet Mode currently shares the normal Chat composer (`#chatInput` / Send button) and does not present a dedicated, text-only, button-driven discreet screen without mic/speech controls.
  - **Fix needed**: Separate `#tabDiscreet` into its own dedicated text-only screen in `index.html` with button-based YES/NO assessment and location consent, hiding the normal chat composer and voice controls.

## 6. Zero-Typing Quick Triage (`#quickTriagePanel`)
- **Path**: `index.html` -> `#btnQuickTriageToggle` -> `#qtGuidedFlow` (Police / Ambulance / Fire) -> `_qtFollowups` -> YES/NO -> ALLOW LOCATION / ENTER LOCATION MANUALLY.
- **Observed**:
  - Hides `#chatTranscriptSlot` and `.composer` when open.
  - Danger/Intruder Zero-Typing GPS + incident persistence + responder map flow works and is preserved.
  - Fire and Ambulance follow-up questions (`_qtFollowups`) updated (`test_55` passed).

## 7. Service Confirmation Flow
- **Path**: `conversation/manager.py` (`SERVICE_RECOMMENDED` -> `SERVICE_CONFIRMATION_PENDING` -> `LOCATION_PENDING`) and `#qtGuidedFlow` in `index.html`.
- **Observed**:
  - Deterministic state transitions in `conversation/manager.py` (`test_61` passed).

## 8. Location Consent & Manual Location Entry
- **Path**: `index.html` -> `ALLOW LOCATION` / `ENTER LOCATION MANUALLY` -> `POST /raksha/call/{id}/location`.
- **Observed**:
  - Both consent-gated GPS and manual location entry feed into `LOCATION_CONFIRMED`.

## 9. GPS Acquisition & Duplicate Callback Guard
- **Path**: `index.html` -> `readGps()`.
- **Observed**:
  - `settled` guard prevents duplicate GPS callbacks from firing multiple location updates.

## 10. Responder Dashboard & Map Synchronization
- **Path**: `responder.html` -> `refreshIncidents()` -> `rakshaSelect()` -> `renderMapMarkers()`.
- **Observed**:
  - Auto-selects newly created active incidents (`knownActiveCallIds`).
  - Nearby OSM facility markers and facility legend removed so the map displays only caller incident markers and GPS accuracy circles.

## 11. Emergency Handoff & Waiting State
- **Path**: `conversation/manager.py` -> `HANDOFF_COMPLETE` -> `WAITING_FOR_HELP`.
- **Observed**:
  - Duplicate-response protection prevents repeating identical safety instructions indefinitely (`test_61` passed).

## 12. Incident Resolution & Closure
- **Path**: `conversation/manager.py` -> `INCIDENT_RESOLVED` -> `INCIDENT_CLOSED`.
- **Observed**:
  - Transitions deterministically and persists against the incident ID (`test_61` passed).

## 13. Quick Disguise Overlay
- **Path**: `index.html` -> `#disguiseOverlay` (Notes, Weather, Calculator).
- **Observed**:
  - Reading removed; 3 options only (Notes, Weather, Calculator); Calculator button contrast fixed (`color:#0f172a`).

## 14. Caller-Facing Wording & 112 Disclosure
- **Path**: `conversation/manager.py:_sanitize_caller_reply()` and `index.html`.
- **Observed**:
  - `_sanitize_caller_reply()` strips internal prototype/simulation wording from replies.
  - **Defect**: Remaining caller-facing `"sim"` / `"simulated"` / `"simulation"` / `"prototype"` / `"scripted"` strings in `index.html` and `conversation/manager.py` need to be removed while keeping one persistent truthful 112 disclosure: `"Raksha cannot contact emergency services directly. For immediate real-world emergency assistance in India, call 112."`.
