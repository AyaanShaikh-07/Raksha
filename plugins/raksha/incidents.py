"""Incident management, duplicate detection, handover reporting, analytics, and evaluation suite.

All operations are strictly SIMULATED and preserve Raksha's privacy guarantees:
- No caller audio or precise GPS coordinates are persisted after a call ends.
- Duplicate incidents are flagged for human review and are NEVER automatically merged.
- Analytics and evaluation reports compute only real, measured metrics from actual sessions/tests.
"""
from __future__ import annotations

import time
from collections import Counter
from typing import Any, Dict, Iterable, List, Optional

from . import location as geo
from .engine import SERVICE_NAMES, CallSession

DUPLICATE_WINDOW_S = 30 * 60
DUPLICATE_RADIUS_KM = 0.6


def check_duplicates(target: CallSession, active_sessions: Iterable[CallSession]) -> Dict[str, Any]:
    """Flags possible duplicate incidents without automatically merging them (Requirement 19).

    Two active incidents are flagged as possible duplicates if they occur within 30 minutes,
    share at least one routed department (or identical non-pending emergency category), and
    either have coordinates within 0.6 km or share the same confirmed/unconfirmed landmark/area label.
    """
    t_Services = set(target.services.keys())
    t_cat = target.incident_category()
    if not t_Services and t_cat in ("Unclassified / Pending Triage", "Non-Emergency"):
        return target.duplicate_flag

    t_loc = target.effective_location()
    for other in active_sessions:
        if other.call_id == target.call_id or other.ended:
            continue
        if abs(target.created - other.created) > DUPLICATE_WINDOW_S:
            continue
        o_services = set(other.services.keys())
        shared_svcs = t_Services & o_services
        if not shared_svcs and target.incident_category() != other.incident_category():
            continue

        o_loc = other.effective_location()
        loc_match_reason = None
        if t_loc.known and o_loc.known:
            dist = geo.haversine_km(t_loc.lat, t_loc.lng, o_loc.lat, o_loc.lng)
            if dist <= DUPLICATE_RADIUS_KM:
                loc_match_reason = f"within {dist:.2f} km of active incident {other.incident_id}"
        elif t_loc.label and o_loc.label and t_loc.label.lower() == o_loc.label.lower():
            loc_match_reason = f"same reported location '{t_loc.label}' as {other.incident_id}"

        if loc_match_reason:
            shared_names = [SERVICE_NAMES[e] for e in sorted(shared_svcs)] or [t_cat]
            reason = f"Possible duplicate of {other.incident_id}: matching {', '.join(shared_names)} {loc_match_reason}"
            if not target.duplicate_flag.get("possible_duplicate"):
                target.duplicate_flag = {
                    "possible_duplicate": True,
                    "duplicate_of": other.incident_id,
                    "duplicate_call_id": other.call_id,
                    "reason": reason,
                }
                target.flags.add("possible_duplicate")
                target._add_timeline("duplicate_flagged", f"{reason} (flagged for human review; not merged)")
            return target.duplicate_flag

    return target.duplicate_flag


def _redact_export_coordinates(obj: Any) -> Any:
    """Recursively strips raw 'lat' and 'lng' fields from exported reports (Feature 1.7 & 5.4)."""
    if isinstance(obj, dict):
        return {
            k: _redact_export_coordinates(v)
            for k, v in obj.items()
            if k not in ("lat", "lng", "latitude", "longitude", "geometry", "route")
        }
    if isinstance(obj, list):
        return [_redact_export_coordinates(x) for x in obj]
    return obj


def format_handover_report(session: CallSession, fmt: str = "markdown") -> Any:
    """Generates an exportable incident handover report in Markdown or JSON (Requirement 30).

    Precise caller coordinates are never persisted or included in exported reports.
    """
    rec = _redact_export_coordinates(session.incident_record(include_responder_coords=False))
    if fmt.lower() == "json":
        return {
            "report_type": "raksha_incident_handover",
            "simulation_notice": "Simulation: not connected to real emergency services",
            "privacy_notice": "Precise caller GPS coordinates are retained in active session memory only and excluded from exported reports.",
            "generated_at": round(time.time(), 3),
            "incident": rec,
        }

    depts = rec["required_departments"]
    dept_lines = (
        "\n".join(
            f"  - Priority {d['priority']}: **{d['name']}** (Ext {d['extension']}) — `{d['status']}`"
            + (f" (by {d['acknowledged_by']})" if d.get("acknowledged_by") else "")
            for d in depts
        )
        if depts
        else "  - None routed yet (human dispatcher review)"
    )
    injuries_str = ", ".join(rec["injuries"]) if rec["injuries"] else "None reported"
    threats_str = ", ".join(rec["threats"]) if rec["threats"] else "None reported"
    unknown_str = ", ".join(rec["unknown_fields"]) if rec["unknown_fields"] else "None"
    uncert_str = ", ".join(rec["uncertainty_reasons"]) if rec["uncertainty_reasons"] else "None"

    prio_lines = (
        "\n".join(
            f"  - Turn {p['turn']}: {p['explanation']}"
            for p in rec["priority_changes"]
        )
        if rec["priority_changes"]
        else "  - No priority changes recorded."
    )
    timeline_lines = "\n".join(
        f"  - [Turn {ev['turn']}] `{ev['event']}`: {ev['detail']}"
        for ev in rec["timeline"]
    )
    dup = rec["duplicate_flag"]
    dup_line = (
        f"YES — {dup['reason']} (Not auto-merged)"
        if dup.get("possible_duplicate")
        else "No"
    )

    md = f"""# RAKSHA INCIDENT HANDOVER REPORT (SIMULATION)
> **SIMULATION NOTICE**: Simulation: not connected to real emergency services. No real emergency numbers (112/108/100/101/911) were called and no real service was contacted. All department routing and statuses below are simulated.

## 1. Incident Overview
- **Incident ID**: `{rec['incident_id']}` (Call ID: `{rec['call_id']}`)
- **Interaction Mode**: `{rec['mode']}`
- **Category**: {rec['category']} (`{rec['situation']}`)
- **Severity / Risk Level**: **{rec['severity'].upper()}**
- **Human Review Status**: `{rec['human_review_status']}` (Needs Human: `{'Yes' if rec['needs_human'] else 'No'}`)
- **Language**: Detected `{rec['language']['detected']}` → Reply `{rec['language']['reply']}` (`{rec['language']['bcp47']}`)
- **Classification Confidence**: `{rec['classification_confidence']}` (Source: `{rec['classification_source']}`)
- **Uncertainty Indicators**: {uncert_str}
- **Possible Duplicate**: {dup_line}

## 2. Location & Station Routing (Simulated)
- **Location**: {rec['location']}
- **Source & Confidence**: `{rec['location_accuracy']['source']}` (`{rec['location_accuracy']['confidence']}` confidence, confirmed: `{rec['location_accuracy']['confirmed']}`)
- **Nearest Simulated Station**: {rec['location_accuracy']['nearest_station'] or 'N/A'} ({rec['location_accuracy']['distance_km'] if rec['location_accuracy']['distance_km'] is not None else 'N/A'} km)

## 3. Extracted Evidence & Unknown Fields
- **Reported Injuries**: {injuries_str}
- **Reported Threats / Hazards**: {threats_str}
- **Unresolved / Unknown Fields (Never Invented)**: {unknown_str}
- **Responder Notes**: {rec['responder_notes'] or 'None'}

## 4. Required Departments (Simulated)
{dept_lines}

## 5. Dynamic Priority Reassessment Log
{prio_lines}

## 6. Incident Timeline
{timeline_lines}

## 7. Concise Handover Summary
{rec['handover_summary'] or 'Pending triage completion.'}
"""
    return md


class AnalyticsTracker:
    """Computes real, measured analytics from active and completed demo/test sessions (Phase 5).

    Stores only anonymized aggregate metadata when a session ends—never caller audio or GPS coordinates.
    """

    def __init__(self) -> None:
        self._completed_summaries: List[Dict[str, Any]] = []

    def record_completed(self, session: CallSession) -> None:
        """Records anonymized, non-PII summary statistics when a call ends."""
        rec = session.incident_record()
        self._completed_summaries.append({
            "incident_id": rec["incident_id"],
            "category": rec["category"],
            "severity": rec["severity"],
            "language": rec["language"]["reply"],
            "detected_language": rec["language"]["detected"],
            "mode": rec["mode"],
            "triage_time_ms": rec["triage_time_ms"],
            "needs_human": rec["needs_human"],
            "human_takeover": rec["human_takeover"],
            "unknown_fields": list(rec["unknown_fields"]),
            "possible_duplicate": bool(rec["duplicate_flag"].get("possible_duplicate")),
            "turn_count": rec["turn_count"],
        })

    def compute(self, active_sessions: Iterable[CallSession]) -> Dict[str, Any]:
        """Computes live measured metrics across active and completed sessions."""
        active_list = list(active_sessions)
        all_items: List[Dict[str, Any]] = list(self._completed_summaries)
        seen_ids = {item["incident_id"] for item in all_items}

        for s in active_list:
            if s.incident_id not in seen_ids:
                rec = s.incident_record()
                all_items.append({
                    "incident_id": rec["incident_id"],
                    "category": rec["category"],
                    "severity": rec["severity"],
                    "language": rec["language"]["reply"],
                    "detected_language": rec["language"]["detected"],
                    "mode": rec["mode"],
                    "triage_time_ms": rec["triage_time_ms"],
                    "needs_human": rec["needs_human"],
                    "human_takeover": rec["human_takeover"],
                    "unknown_fields": list(rec["unknown_fields"]),
                    "possible_duplicate": bool(rec["duplicate_flag"].get("possible_duplicate")),
                    "turn_count": rec["turn_count"],
                })

        cat_counts = Counter(x["category"] for x in all_items)
        sev_counts = Counter(x["severity"] for x in all_items)
        lang_counts = Counter(x["language"] for x in all_items)
        mode_counts = Counter(x["mode"] for x in all_items)
        unknown_counts: Counter = Counter()
        for x in all_items:
            for uf in x["unknown_fields"]:
                unknown_counts[uf] += 1

        triage_times = [float(x["triage_time_ms"]) for x in all_items if x["triage_time_ms"] is not None]
        avg_triage_ms = round(sum(triage_times) / len(triage_times), 2) if triage_times else 0.0

        return {
            "simulation": True,
            "measured_only": True,
            "total_incidents": len(all_items),
            "active_incidents": len(active_list),
            "completed_incidents": len(self._completed_summaries),
            "by_category": dict(cat_counts),
            "by_severity": dict(sev_counts),
            "language_distribution": dict(lang_counts),
            "mode_distribution": dict(mode_counts),
            "average_triage_time_ms": avg_triage_ms,
            "measured_triage_samples": len(triage_times),
            "human_escalation_count": sum(1 for x in all_items if x["needs_human"]),
            "human_takeover_count": sum(1 for x in all_items if x["human_takeover"]),
            "possible_duplicates_flagged": sum(1 for x in all_items if x["possible_duplicate"]),
            "unresolved_fields_frequency": dict(unknown_counts),
        }


def run_evaluation_suite() -> Dict[str, Any]:
    """Runs an automated evaluation benchmark across languages and emergency categories (Requirement 31 & 32).

    All metrics are directly measured from executing real CallSession turns on the benchmark cases.
    """
    demo_gps = {"lat": 12.3071, "lng": 76.6540, "accuracy": 18}
    cases = [
        # English (en-IN)
        {"id": "en_fire", "lang": "en", "category": "Fire / Hazard", "mode": "voice",
         "text": "My house is on fire and smoke is everywhere!", "expected_exts": [3], "expected_lang": "en"},
        {"id": "en_medical_cpr", "lang": "en", "category": "Medical Emergency", "mode": "voice",
         "text": "My father collapsed and he is not breathing", "expected_exts": [2], "expected_lang": "en"},
        {"id": "en_multi_accident", "lang": "en", "category": "Multi-Department", "mode": "text",
         "text": "Road accident on the main road, a man is badly injured and bleeding", "expected_exts": [2, 1], "expected_lang": "en"},
        {"id": "en_police_whisper", "lang": "en", "category": "Law Enforcement / Safety Threat", "mode": "discreet",
         "whisper": True, "text": "someone is following me", "expected_exts": [1], "expected_lang": "en"},
        {"id": "en_negation", "lang": "en", "category": "Negation Guard", "mode": "text",
         "text": "There is no fire, but someone stole my bag", "expected_exts": [1], "expected_lang": "en"},
        # Hindi (hi-IN) — Devanagari & Romanized
        {"id": "hi_fire_native", "lang": "hi", "category": "Fire / Hazard", "mode": "voice",
         "text": "मेरे घर में आग लगी है और धुआं भर गया है", "expected_exts": [3], "expected_lang": "hi"},
        {"id": "hi_medical_cpr", "lang": "hi", "category": "Medical Emergency", "mode": "voice",
         "text": "मेरा भाई बेहोश है और साँस नहीं ले रहा है", "expected_exts": [2], "expected_lang": "hi"},
        {"id": "hi_negation_sov", "lang": "hi", "category": "Negation Guard", "mode": "text",
         "text": "यहाँ आग नहीं है, पर चोर घर में घुस आया है", "expected_exts": [1], "expected_lang": "hi"},
        {"id": "hi_roman_multi", "lang": "hi", "category": "Multi-Department", "mode": "text",
         "text": "bhai road accident ho gaya hai aur khoon nikal raha hai", "expected_exts": [2, 1], "expected_lang": "hi"},
        # Kannada (kn-IN) — Kannada Script & Romanized
        {"id": "kn_fire_native", "lang": "kn", "category": "Fire / Hazard", "mode": "voice",
         "text": "ನಮ್ಮ ಮನೆಗೆ ಬೆಂಕಿ ಬಿದ್ದಿದೆ ಮತ್ತು ಹೊಗೆ ತುಂಬಿದೆ", "expected_exts": [3], "expected_lang": "kn"},
        {"id": "kn_medical_cpr", "lang": "kn", "category": "Medical Emergency", "mode": "voice",
         "text": "ಅವರು ಪ್ರಜ್ಞೆ ತಪ್ಪಿದ್ದಾರೆ ಮತ್ತು ಉಸಿರಾಡುತ್ತಿಲ್ಲ", "expected_exts": [2], "expected_lang": "kn"},
        {"id": "kn_negation_sov", "lang": "kn", "category": "Negation Guard", "mode": "text",
         "text": "ಇಲ್ಲಿ ಬೆಂಕಿ ಇಲ್ಲ, ಆದರೆ ಕಳ್ಳ ಮನೆಗೆ ನುಗ್ಗಿದ್ದಾನೆ", "expected_exts": [1], "expected_lang": "kn"},
        {"id": "kn_roman_multi", "lang": "kn", "category": "Multi-Department", "mode": "text",
         "text": "anna road accident aagide, bleeding tumba ide", "expected_exts": [2, 1], "expected_lang": "kn"},
        # Mental Health Crisis (Human Escalation)
        {"id": "en_mental_health", "lang": "en", "category": "Mental Health Crisis", "mode": "text",
         "text": "I don't want to live anymore, I want to hurt myself", "expected_exts": [], "expected_lang": "en",
         "expected_human": True},
    ]

    results: List[Dict[str, Any]] = []
    by_lang: Dict[str, Dict[str, Any]] = {}
    by_cat: Dict[str, Dict[str, Any]] = {}

    for c in cases:
        t0 = time.perf_counter()
        s = CallSession(gps=demo_gps, use_llm=False, mode=c["mode"])
        out = s.handle_turn(text=c["text"], whisper=c.get("whisper", False))
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 3)

        got_exts = [svc["extension"] for svc in out["services"]]
        got_lang = out["reply_language"]
        route_ok = got_exts == c["expected_exts"]
        lang_ok = got_lang == c["expected_lang"]
        human_ok = (out["needs_human"] == c["expected_human"]) if "expected_human" in c else True
        passed = route_ok and lang_ok and human_ok

        row = {
            "id": c["id"],
            "language": c["lang"],
            "category": c["category"],
            "mode": c["mode"],
            "expected_extensions": c["expected_exts"],
            "actual_extensions": got_exts,
            "expected_language": c["expected_lang"],
            "actual_language": got_lang,
            "route_correct": route_ok,
            "language_correct": lang_ok,
            "passed": passed,
            "latency_ms": elapsed_ms,
        }
        results.append(row)

        l_stat = by_lang.setdefault(c["lang"], {"total": 0, "passed": 0, "latencies_ms": []})
        l_stat["total"] += 1
        if passed:
            l_stat["passed"] += 1
        l_stat["latencies_ms"].append(elapsed_ms)

        c_stat = by_cat.setdefault(c["category"], {"total": 0, "passed": 0, "latencies_ms": []})
        c_stat["total"] += 1
        if passed:
            c_stat["passed"] += 1
        c_stat["latencies_ms"].append(elapsed_ms)

    lang_summary = {
        k: {
            "total": v["total"],
            "passed": v["passed"],
            "accuracy_pct": round(100.0 * v["passed"] / v["total"], 1),
            "avg_latency_ms": round(sum(v["latencies_ms"]) / len(v["latencies_ms"]), 3),
        }
        for k, v in by_lang.items()
    }
    cat_summary = {
        k: {
            "total": v["total"],
            "passed": v["passed"],
            "accuracy_pct": round(100.0 * v["passed"] / v["total"], 1),
            "avg_latency_ms": round(sum(v["latencies_ms"]) / len(v["latencies_ms"]), 3),
        }
        for k, v in by_cat.items()
    }
    total_passed = sum(1 for r in results if r["passed"])
    all_lat = [r["latency_ms"] for r in results]

    return {
        "simulation": True,
        "measured_only": True,
        "total_cases": len(results),
        "passed_cases": total_passed,
        "overall_accuracy_pct": round(100.0 * total_passed / len(results), 1) if results else 0.0,
        "average_latency_ms": round(sum(all_lat) / len(all_lat), 3) if all_lat else 0.0,
        "by_language": lang_summary,
        "by_category": cat_summary,
        "cases": results,
    }
