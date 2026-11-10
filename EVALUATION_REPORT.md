# Raksha: Test and Internal Benchmark Report (Simulation)

> **Simulation: not connected to real emergency services.** All numbers below were measured by running
> the project's own code on 10 November 2026. Nothing here is an independent evaluation.

## 1. Kinds of evidence

| Kind | What it shows | What it does not show |
|---|---|---|
| Automated tests (mocked) | The code behaves as designed against simulated responses from Gnani, Evon, OpenStreetMap and OSRM | That those real services behave the same way |
| Internal benchmark (14 cases) | Triage routes the project's own 14 example calls as the project expected | Accuracy on real calls; the cases and expected answers were written by the project |
| Live Gnani verification (6 calls) | Timbre and Prisma accepted Raksha's requests and returned usable results once, for scripted text | Recognition accuracy for real callers |

## 2. Automated tests

- **Command:** `RAKSHA_LIVE_SPEECH=0 python3 -m unittest tests.test_raksha`
- **Result:** 143 tests, 0 failures, 0 errors (about 5.6 s on the development laptop)
- **External calls:** none; every external service is mocked.
- Breakdown by test class: see section 2 of [FINAL_VERIFICATION_REPORT.md](FINAL_VERIFICATION_REPORT.md).

## 3. Internal benchmark (14 cases)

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

## 4. Live speech round trip (10 November 2026)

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

## 5. Not evaluated

- Real-caller speech recognition accuracy.
- Triage accuracy on real or independently labelled calls (a larger human-labelled set is on the roadmap,
  planned and not built).
- Evon (not deployed).
- Code-mixed speech, other voices and v3.0 models, live.
