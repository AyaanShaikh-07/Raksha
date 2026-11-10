# RAKSHA — Measured Test Evaluation Report (Simulation)

> **SIMULATION NOTICE**: Simulation: not connected to real emergency services. All metrics below are **directly measured** from executing `plugins.raksha.incidents.run_evaluation_suite()` and `python -m unittest tests.test_raksha -v` on the local machine without fabricating any performance results.

## 1. Test Suite Execution Summary
- **Command**: `python -m unittest tests.test_raksha -v`
- **Total Unit & End-to-End Tests**: **52**
- **Passed**: **52 (100.0%)**
- **Failed / Errors**: **0**
- **Total Suite Execution Time**: **395 ms (`0.395s`)**
- **External Live API Calls Made**: **0** (all Gnani Prisma STT, Timbre TTS, and Evon LLM calls mocked to preserve API credits)

---

## 2. Language-Specific Benchmark Results (Measured)

| Language | Script & Input Variants Tested | Cases | Passed | Measured Routing & Language Accuracy | Measured Avg Triage Latency |
| :--- | :--- | :---: | :---: | :---: | :---: |
| **English (`en-IN`)** | English Voice, Text, Discreet, Negation, Mental Health | 6 | 6 | **100.0%** | **4.464 ms** |
| **Hindi (`hi-IN`)** | Devanagari, Romanized Hindi, Hinglish Code-Mixed, SOV Post-Negation | 4 | 4 | **100.0%** | **4.004 ms** |
| **Kannada (`kn-IN`)** | Kannada Script, Romanized Kannada, Kanglish Code-Mixed, SOV Post-Negation | 4 | 4 | **100.0%** | **1.888 ms** |
| **Overall** | All 3 Supported Languages + Code-Mixed | **14** | **14** | **100.0%** | **3.597 ms** |

---

## 3. Emergency-Category-Specific Benchmark Results (Measured)

| Emergency Category | Cases | Passed | Measured Accuracy | Measured Avg Latency |
| :--- | :---: | :---: | :---: | :---: |
| **Fire / Hazard (`Ext 3`)** | 3 | 3 | **100.0%** | **6.878 ms** |
| **Medical Emergency + Scripted CPR (`Ext 2`)** | 3 | 3 | **100.0%** | **2.931 ms** |
| **Multi-Department Priority Ordering (`Ext 2 → Ext 1`)** | 3 | 3 | **100.0%** | **3.702 ms** |
| **Law Enforcement / Safety Threat (`Ext 1`, Discreet Whisper)** | 1 | 1 | **100.0%** | **1.815 ms** |
| **Multilingual Negation Guard (`en`, `hi`, `kn` SOV)** | 3 | 3 | **100.0%** | **2.222 ms** |
| **Mental Health Crisis (`needs_human=True` Escalation)** | 1 | 1 | **100.0%** | **1.341 ms** |

---

## 4. Per-Case Measured Results

| Case ID | Lang | Category | Mode | Expected Exts | Actual Exts | Lang Match | Measured Latency | Result |
| :--- | :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `en_fire` | `en` | Fire / Hazard | `voice` | `[3]` | `[3]` | `en == en` | `16.279 ms` | PASS |
| `en_medical_cpr` | `en` | Medical Emergency | `voice` | `[2]` | `[2]` | `en == en` | `3.390 ms` | PASS |
| `en_multi_accident` | `en` | Multi-Department | `text` | `[2, 1]` | `[2, 1]` | `en == en` | `2.463 ms` | PASS |
| `en_police_whisper` | `en` | Law Enforcement / Safety Threat | `discreet` | `[1]` | `[1]` | `en == en` | `1.815 ms` | PASS |
| `en_negation` | `en` | Negation Guard | `text` | `[1]` | `[1]` | `en == en` | `1.494 ms` | PASS |
| `hi_fire_native` | `hi` | Fire / Hazard | `voice` | `[3]` | `[3]` | `hi == hi` | `2.083 ms` | PASS |
| `hi_medical_cpr` | `hi` | Medical Emergency | `voice` | `[2]` | `[2]` | `hi == hi` | `3.400 ms` | PASS |
| `hi_negation_sov` | `hi` | Negation Guard | `text` | `[1]` | `[1]` | `hi == hi` | `3.401 ms` | PASS |
| `hi_roman_multi` | `hi` | Multi-Department | `text` | `[2, 1]` | `[2, 1]` | `hi == hi` | `7.133 ms` | PASS |
| `kn_fire_native` | `kn` | Fire / Hazard | `voice` | `[3]` | `[3]` | `kn == kn` | `2.271 ms` | PASS |
| `kn_medical_cpr` | `kn` | Medical Emergency | `voice` | `[2]` | `[2]` | `kn == kn` | `2.002 ms` | PASS |
| `kn_negation_sov` | `kn` | Negation Guard | `text` | `[1]` | `[1]` | `kn == kn` | `1.770 ms` | PASS |
| `kn_roman_multi` | `kn` | Multi-Department | `text` | `[2, 1]` | `[2, 1]` | `kn == kn` | `1.509 ms` | PASS |
| `en_mental_health` | `en` | Mental Health Crisis | `text` | `[]` (Human) | `[]` (Human) | `en == en` | `1.341 ms` | PASS |
