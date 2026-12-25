# Raksha

A multilingual emergency triage assistant for callers who may not be able to speak. Raksha takes a
report by voice, text or silent keypad in **English, Hindi or Kannada** (including romanised text),
works out what is happening, gives safety guidance and shows a structured report to a responder.

> **This is a prototype and a simulation.** Raksha is not connected to 112 or to any police, fire or
> ambulance service. It never contacts anyone. In a real emergency, call 112.

![Raksha chat](docs/chat.png)

Built for Gnani.ai's Great Indian AI Internship Challenge.

## What it does

- **Three ways to report:** voice, text chat, and a discreet mode with 1 / 2 / 3 for police, ambulance and fire.
- **Rule-based triage** in three languages, with priority levels and follow-up questions. No LLM is needed.
- **Safety guidance first:** bleeding, not breathing, fire, gas leak, intruder and similar situations.
- **Location only with consent:** browser GPS or a typed address. Exact coordinates are left out of exported reports.
- **Responder dashboard:** live incidents, map, human takeover, corrections, and Markdown / JSON handover reports.
- **Safety guard:** blocks emergency numbers, `tel:` links and any wording that claims real help is coming.

## How it works

```
Caller page (voice / text / discreet)          Responder dashboard
              |                                        |
              +------------ FastAPI (/raksha) ---------+
                                  |
   speech-to-text -> triage rules -> safety controller -> reply -> text-to-speech
   (Gnani Prisma)                 (LLM wording is optional)        (Gnani Timbre)
```

| Path | Purpose |
|---|---|
| `raksha_app.py` | Server, API, triage rules, speech clients, reports |
| `conversation/` | Conversation state, reply templates, optional LLM prompts |
| `safety/` | Safety controller, priority engine, symptom extraction |
| `location/` | Address and landmark handling |
| `llm/` | Optional client for an OpenAI-compatible endpoint |
| `knowledge/` | First-aid and call-handling reference text |
| `index.html`, `responder.html`, `route_map.js` | Caller page, dashboard, map |
| `deploy/` | Optional scripts for hosting Gnani Evon on a GPU server (never run) |
| `tests/` | Automated tests |

## Run it

You need Python 3.9 or newer. No API key is needed for text and discreet modes.

```bash
git clone https://github.com/AyaanShaikh-07/Raksha.git
cd Raksha
python -m venv .venv
.venv\Scripts\activate          # macOS / Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env          # macOS / Linux: cp .env.example .env
python raksha_app.py
```

- Caller page: <http://127.0.0.1:8010/raksha/>
- Responder dashboard: <http://127.0.0.1:8010/raksha/responder>

### Optional settings (`.env`)

| Setting | Effect |
|---|---|
| `GNANI_API_KEY` and `RAKSHA_LIVE_SPEECH=1` | Turns on Gnani speech. Uses API credits. |
| `RAKSHA_LLM_URL`, `RAKSHA_LLM_MODEL`, `RAKSHA_LLM_API_KEY` | Lets an LLM word some replies. Critical guidance stays rule-based. |
| `RAKSHA_MONGODB_URI` | Saves incidents. Without it they stay in memory. |
| `MAPTILER_API_KEY` | Map background on the responder dashboard. |
| `RAKSHA_RESPONDER_KEY` | Sign-in for the dashboard. **Set this before sharing the app with anyone.** |

`.env` is ignored by Git. Never commit it.

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest
```

The tests run offline: speech, LLM, map and database calls are replaced with test doubles. They cover
triage, all three languages, the conversation flow, the safety guard, location, reports and access control.

The browser tests need the app running in another terminal:

```bash
playwright install chromium
python -m pytest -o addopts="" tests/e2e      # first set RAKSHA_E2E=1
```

## Limitations

- First-aid lines are **not medically approved**, and the Hindi and Kannada text has not been reviewed by a professional translator.
- The 14-case benchmark was written for this project. It is not an independent evaluation.
- Accuracy with real callers, accents and background noise has not been measured.
- Triage is based on rules and keywords, so unusual wording can be missed. Floods are not handled yet.
- SMS sign-in codes are not connected to a gateway, and MongoDB support is tested only with a test double.
- The dashboard is open to anyone who can reach the server until `RAKSHA_RESPONDER_KEY` is set.

## Author

Ayaan Shaikh · [GitHub](https://github.com/AyaanShaikh-07) · [LinkedIn](https://linkedin.com/in/ayaan-shaikh-a413812a1)
