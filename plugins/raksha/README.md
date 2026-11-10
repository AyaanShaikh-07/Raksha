# Raksha module (`plugins/raksha`)

> **SIMULATION ONLY. NOT CONNECTED TO REAL EMERGENCY SERVICES.**
> This module never dials an emergency number, never contacts or dispatches real responders, and never
> stores caller audio. In a real emergency, call 112.

Setup, endpoints, feature status and limitations are in the main [README](../../README.md).

## Modules
| File | Role |
|---|---|
| `routes.py` | FastAPI router mounted at `/raksha`; in-memory sessions (`MAX_SESSIONS = 500`) |
| `engine.py` | `CallSession`: per-turn triage, location, simulated routing, incident record |
| `triage.py` | Rule-based classification for English, Hindi, Kannada, romanised and code-mixed text |
| `scripts.py` | Every line Raksha may say or show to a caller, in three languages |
| `safety_guard.py` | The single 112 notice; checks for emergency numbers, `tel:` links and dispatch wording |
| `approved_speech.py` | Whitelist of approved spoken lines used before any server-side TTS |
| `speech.py` | Gnani Prisma STT and Timbre TTS clients; live calls only when `RAKSHA_LIVE_SPEECH` is on |
| `tts_preflight.py` | Shows the exact Timbre request with the key redacted (not covered by the whitelist) |
| `llm.py` | Optional Evon classification fallback (not deployed) |
| `location.py` | GPS / manual location, Haversine, OpenStreetMap facility lookup, OSRM routes |
| `incidents.py` | Duplicate flags, handover report, analytics, 14-case internal benchmark |
| `route_map.js` | Leaflet map with SVG fallback, served at `/raksha/assets/route_map.js` |
| `static/index.html`, `static/responder.html` | Caller page and responder dashboard |

## Running standalone
From the project root (the folder containing `raksha_app.py`):
```bash
pip install -r requirements.txt
cp .env.example .env
python3 raksha_app.py
```
Open <http://127.0.0.1:8010/raksha/> (caller) and <http://127.0.0.1:8010/raksha/responder> (responder).

## Running inside a host FastAPI app
Copy `plugins/raksha/` (and `gnani_sdk/`, which it imports) into the host project and include
`plugins.raksha.routes.router`; its routes are already prefixed with `/raksha`.

## Tests
From the project root:
```bash
RAKSHA_LIVE_SPEECH=0 python3 -m unittest tests.test_raksha
```
Expected: 143 tests, OK. All external services are mocked.
