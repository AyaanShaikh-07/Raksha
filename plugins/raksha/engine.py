"""Raksha call engine: one CallSession per live call.

Turn order (re-run on EVERY caller turn, principle 7):
  language -> tone -> [keypad | silence | speech]
  speech: language barrier > mental health > location answer > threat (chased/hiding)
          > low STT > prank / non-emergency > cancel > routed compose > unclear
Routing never waits for location (principle 6). Spoken text comes only from scripts.py
(principle 5). The engine never ends a call itself (principle 2).
State lives in memory for the live call only; no transcript is kept (principle 9).
"""
from __future__ import annotations

import time
import uuid
from collections import defaultdict
from typing import Dict, List, Optional

from . import llm as llm_mod
from . import location as geo
from . import scripts, triage

SITUATIONS = {
    1: "clear_single_emergency", 2: "multiple_services", 3: "unclear", 4: "panicked_incoherent",
    5: "silent_caller", 6: "cannot_speak_freely", 7: "being_followed", 8: "third_party_caller",
    9: "unknown_location", 10: "medical_instructions", 11: "mental_health_crisis", 12: "language_barrier",
    13: "pocket_dial", 14: "non_emergency", 15: "changed_mid_call", 16: "call_dropped",
    17: "low_stt_confidence", 18: "cancel_request",
}
SITUATION_CODE = {v: k for k, v in SITUATIONS.items()}
SERVICE_NAMES = {1: "Police", 2: "Hospital / Ambulance", 3: "Fire Station"}
# Department -> real-world facility category it relates to (map destinations only; never contacted).
EXT_FACILITY_CATEGORY = {1: "police", 2: "hospital", 3: "fire"}
DEPARTMENT_LABELS = {1: "Police", 2: "Ambulance", 3: "Fire Brigade"}
STATION_TYPE = {1: "police", 2: "hospital", 3: "fire"}
RISK = ["low", "medium", "high", "critical"]
LOW_STT_CONFIDENCE = 0.5
SUPPORTED = ("en", "hi", "kn")
MODES = ("voice", "text", "discreet")
DEPT_STATUSES = (
    "connected (simulated)",
    "acknowledged (simulated)",
    "dispatched (simulated)",
    "on_scene (simulated)",
)
YESNO_AWAITS = ("prank_q", "cancel_q", "location_confirm", "yesno_danger", "yesno_hurt", "yesno_safe")


class CallSession:
    def __init__(self, call_id: Optional[str] = None, gps: Optional[Dict] = None, gps_denied: bool = False,
                 lang_hint: Optional[str] = None, llm_client=None, use_llm: bool = True,
                 mode: str = "voice"):
        self.call_id = call_id or uuid.uuid4().hex[:12]
        self.incident_id = f"INC-{self.call_id[:8].upper()}"
        self.created = time.time()
        self.updated = self.created
        self.turn = 0
        self.mode = mode if mode in MODES else "voice"
        self.lang = lang_hint if lang_hint in SUPPORTED else "en"
        self.detected_language = self.lang
        self.tone = "calm"
        self.services: Dict[int, Dict] = {}
        self.facts: set = set()
        self.flags: set = set()
        self.keywords: List[str] = []
        self.injuries: List[str] = []
        self.threats: List[str] = []
        self.situation = "unclear"
        self.risk = "medium"
        self.needs_human = False
        self.human_takeover = False
        self.human_review_status = "ai_triaged"
        self.responder_overrides: Dict[str, object] = {}
        self.responder_notes: str = ""
        self.critical_seen = False
        self.first_routed_turn: Optional[int] = None
        self.triage_time_ms: Optional[float] = None
        self.classification_confidence: float = 1.0
        self.classification_source: str = "rules"
        self.uncertainty_reasons: List[str] = []
        self.timeline: List[Dict] = []
        self.priority_changes: List[Dict] = []
        self.duplicate_flag: Dict[str, object] = {
            "possible_duplicate": False,
            "duplicate_of": None,
            "reason": None,
        }
        self.counters = defaultdict(int)
        self.awaiting: Optional[str] = None
        self.first_aid: Optional[List] = None          # [protocol, next_line_index]
        self.first_aid_given: set = set()
        self.said: set = set()                          # one-time lines already spoken
        self.gps: Optional[geo.Location] = None
        self.gps_status = "pending"                     # pending | ok | denied
        self.spoken_loc: Optional[geo.Location] = None  # landmark / area / manual (caller's or incident's)
        self.nearby_facilities: Optional[Dict] = None   # in-memory OpenStreetMap + OSRM nearby facility directory
        # Selected informational road route to ONE verified real facility. Session memory only; its
        # geometry starts at the caller's position, so it is never exported or persisted.
        self.selected_route: Optional[Dict] = None
        # Chosen destination per role ('operational' / 'medical'): osm_id of a verified real facility.
        self.selected_destinations: Dict[str, Optional[str]] = {"operational": None, "medical": None}
        self._last_successful_facilities: Optional[Dict] = None
        self._last_facility_query_meta: Optional[Dict] = None
        self.confirm_given_up = False
        self.third_party = False
        self.mental = self.chased = self.hiding = False
        self.prank_state: Optional[str] = None
        self.cancel_state: Optional[str] = None
        self.ended = False
        self.end_reason: Optional[str] = None
        self.llm = llm_client if llm_client is not None else (llm_mod.default_client() if use_llm else None)
        self._new: List[int] = []
        self._turn_situation: Optional[str] = None
        self._changed = False
        self._loc_ok = False
        self._add_timeline("session_started", f"Session started in {self.mode} mode (lang={self.lang})")
        if gps:
            self.set_gps(gps["lat"], gps["lng"], gps.get("accuracy", 9999), is_demo=bool(gps.get("is_demo", False)))
        elif gps_denied:
            self.set_gps_denied()

    # ------------------------------------------------------------------ helpers
    def _add_timeline(self, event: str, detail: str):
        self.timeline.append({
            "ts": round(time.time(), 3),
            "turn": self.turn,
            "event": event,
            "detail": detail,
            "simulated": True,
        })

    def set_mode(self, mode: Optional[str]):
        if mode and mode in MODES and mode != self.mode:
            old_mode = self.mode
            self.mode = mode
            self._add_timeline("mode_changed", f"Interaction mode switched from {old_mode} to {mode}")

    def say(self, key: str, **fmt) -> str:
        return scripts.line(key, self.lang, discreet=(self.mode == "discreet"), **fmt)

    def say_once(self, key: str, **fmt) -> Optional[str]:
        if key in self.said:
            return None
        self.said.add(key)
        return self.say(key, **fmt)

    def _add_service(self, ext: int, fact: Optional[str] = None):
        if fact:
            self.facts.add(fact)
        if ext not in self.services:
            self.services[ext] = {
                "added_turn": self.turn,
                "status": "connected (simulated)",
                "acknowledged_by": None,
                "updated_at": round(time.time(), 3),
            }
            self._new.append(ext)
            self._add_timeline("service_routed", f"[SIMULATED] Routed {SERVICE_NAMES[ext]} (ext {ext})")

    def _apply(self, a: triage.Analysis):
        if a.fire:
            self._add_service(3, "fire")
        if a.active_threat or a.chased or a.hiding:
            self._add_service(1, "active_threat")
        elif a.police:
            self._add_service(1, "police")
        if a.medical:
            self._add_service(2, "medical")
        if a.critical:
            self.critical_seen = True
        for k in a.keywords:
            if k not in self.keywords and len(self.keywords) < 12:
                self.keywords.append(k)
        for inj in getattr(a, "injuries", []):
            if inj not in self.injuries and len(self.injuries) < 10:
                self.injuries.append(inj)
        for thr in getattr(a, "threats", []):
            if thr not in self.threats and len(self.threats) < 10:
                self.threats.append(thr)

    def _connect_lines(self, new: List[int]) -> List[str]:
        """First simulated routing this call: connect_<ext> (full simulation notice); every later one: also_<ext>."""
        prior = any(e not in self._new for e in self.services)
        return [self.say(f"also_{e}" if (prior or i > 0) else f"connect_{e}") for i, e in enumerate(new)]

    def ordered_services(self) -> List[int]:
        """Most life-threatening first: active fire > ongoing violence > medical > other police."""
        order = []
        if 3 in self.services and "fire" in self.facts:
            order.append(3)
        if 1 in self.services and "active_threat" in self.facts:
            order.append(1)
        if 2 in self.services:
            order.append(2)
        for e in (1, 3):
            if e in self.services and e not in order:
                order.append(e)
        return order

    # ------------------------------------------------------------------ location
    def set_gps(self, lat: float, lng: float, accuracy: float, is_demo: bool = False):
        self.gps = geo.from_gps(lat, lng, accuracy, is_demo=is_demo)
        self.selected_route = None
        self.selected_destinations = {"operational": None, "medical": None}
        self.gps_status = "ok"
        self.flags.discard("gps_denied")
        if self.gps.confidence == "low":
            self.flags.add("poor_gps_accuracy")
            if "location_low_confidence" not in self.uncertainty_reasons:
                self.uncertainty_reasons.append("location_low_confidence")
        else:
            self.flags.discard("poor_gps_accuracy")
            if "location_low_confidence" in self.uncertainty_reasons:
                self.uncertainty_reasons.remove("location_low_confidence")
        if not self.third_party:
            self.flags.discard("location_unknown")

    def set_gps_denied(self):
        self.gps = None
        self.selected_route = None
        self.selected_destinations = {"operational": None, "medical": None}
        self.gps_status = "denied"
        self.flags.add("gps_denied")
        self.flags.discard("poor_gps_accuracy")

    def set_manual_location(self, label: str, lat: Optional[float] = None, lng: Optional[float] = None):
        self.spoken_loc = geo.from_manual(label, lat=lat, lng=lng)
        self.selected_route = None
        self.selected_destinations = {"operational": None, "medical": None}
        self.confirm_given_up = True
        if self.awaiting in ("landmark", "area", "incident_location", "location_confirm"):
            self.awaiting = None
        self.flags.discard("location_unknown")

    def refresh_nearby_facilities(
        self,
        radius_km: float = geo.DEFAULT_SEARCH_RADIUS_KM,
        max_radius_km: float = geo.EXPANDED_SEARCH_RADIUS_KM,
        include_routes: bool = True,
        overpass_post=None,
        osrm_get=None,
        nominatim_get=None,
        force: bool = False,
    ) -> Dict:
        """Queries real nearby hospitals/clinics, police stations, and fire stations for the active location.
        - Avoids re-querying Overpass if fresh cached results already exist for the same coordinates and radius.
        - Preserves last successful facility results when a refresh fails, marking them as potentially outdated.
        """
        L = self.effective_location()
        if not L.known or L.lat is None or L.lng is None:
            res = {
                "status": "no_coordinates",
                "lookup_status": "no_coordinates",
                "stale": False,
                "potentially_outdated": False,
                "stale_notice": None,
                "error": "Coordinates are not yet available. Grant browser GPS permission, select Demo Location, or enter a known landmark.",
                "error_code": "NO_COORDINATES",
                "source": "OpenStreetMap (Overpass API)",
                "data_source": "OpenStreetMap (Overpass API)",
                "routing_source": "OSRM (Open Source Routing Machine)",
                "retrieved_at": None,
                "initial_radius_km": radius_km,
                "effective_radius_km": radius_km,
                "search_radius_km": radius_km,
                "radius_expanded": False,
                "expansion_notice": None,
                "route_is_approximate": True,
                "availability_disclaimer": geo.FACILITY_AVAILABILITY_DISCLAIMER,
                "privacy_disclosure": geo.EXTERNAL_SERVICE_PRIVACY_NOTICE,
                "nr_police_station_status": geo._check_nr_police_station([]),
                "facilities": [],
                "by_category": {"hospital": [], "police": [], "fire": []},
                "nearest_by_category": {"hospital": None, "police": None, "fire": None},
            }
            self.nearby_facilities = res
            return res

        # Avoid repeatedly querying Overpass when fresh results already exist for the same coordinates/radius
        now = time.time()
        meta = self._last_facility_query_meta
        if (
            not force
            and self._last_successful_facilities is not None
            and isinstance(meta, dict)
            and (now - float(meta.get("ts", 0))) < 45.0
            and abs(float(meta.get("radius_km", 0)) - float(radius_km)) < 0.01
            and geo.haversine_km(L.lat, L.lng, float(meta["lat"]), float(meta["lng"])) <= 0.03
        ):
            cached = dict(self._last_successful_facilities)
            cached["from_cache"] = True
            cached["cached"] = True
            self.nearby_facilities = cached
            return cached

        res = geo.discover_nearby_facilities(
            lat=L.lat,
            lng=L.lng,
            radius_km=radius_km,
            max_radius_km=max_radius_km,
            include_routes=include_routes,
            overpass_post=overpass_post,
            osrm_get=osrm_get,
            nominatim_get=nominatim_get,
            previous_result=self._last_successful_facilities,
        )
        res["from_cache"] = False
        self.nearby_facilities = res
        if res["status"] == "ok":
            self._last_successful_facilities = res
            self._last_facility_query_meta = {
                "lat": L.lat,
                "lng": L.lng,
                "radius_km": radius_km,
                "ts": now,
            }
            self._add_timeline(
                "nearby_facilities_discovered",
                f"OpenStreetMap found {res.get('total_found', 0)} real nearby facilities within {res['effective_radius_km']:g} km",
            )
        elif res["status"] == "stale":
            self._add_timeline(
                "nearby_facilities_stale",
                f"Nearby facility refresh failed ({res.get('error_code')}); preserved last successful OpenStreetMap results (potentially outdated)",
            )
        else:
            self._add_timeline(
                "nearby_facilities_error",
                f"Nearby facility discovery failed: {res.get('error_code') or 'error'} (simulated stations never substituted)",
            )
        return res

    def effective_location(self) -> geo.Location:
        if self.third_party:
            if self.spoken_loc:
                return self.spoken_loc
            if self.gps:
                return geo.Location("gps", self.gps.lat, self.gps.lng, "low", self.gps.accuracy_m,
                                    "Caller's phone (incident location not confirmed)")
            return geo.Location()
        if self.gps and self.gps.confidence in ("high", "medium"):
            return self.gps
        if self.spoken_loc:
            return self.spoken_loc
        return self.gps or geo.Location()

    def _process_location_answer(self, a: triage.Analysis, text: str):
        place = geo.match_landmark(text) or geo.match_area(text)
        if place and (self.spoken_loc is None or place.label != self.spoken_loc.label):
            self.spoken_loc = place
            self.confirm_given_up = False
            self.counters["confirm_tries"] = 0
            if self.awaiting in ("landmark", "area", "incident_location", "location_confirm"):
                self.awaiting = None
            self.flags.discard("location_unknown")
            return
        if self.awaiting == "location_confirm" and self.spoken_loc:
            if a.yes:
                self.spoken_loc.confirmed = True
                self._loc_ok = True
                self.awaiting = None
            elif a.no:
                self.spoken_loc = None
                self.awaiting = None
            else:
                self.counters["confirm_tries"] += 1
                if self.counters["confirm_tries"] >= 2:
                    self.confirm_given_up = True
                    self.awaiting = None
        elif self.awaiting in ("landmark", "area", "incident_location"):
            self.awaiting = None  # no match: the chain moves on next time

    def _mark_unknown(self) -> Optional[str]:
        if "location_unknown" in self.flags:
            return None
        self.flags.add("location_unknown")
        return self.say("location_unknown")

    def _location_step(self) -> Optional[str]:
        """At most one location question. GPS-only (no questions) for chased / hiding callers."""
        if self.chased or self.hiding:
            if not self.effective_location().known:
                self.flags.add("location_unknown")
            return None
        if self.spoken_loc and not self.spoken_loc.confirmed and not self.confirm_given_up:
            if self.awaiting != "location_confirm" or self.counters["confirm_tries"] > 0:
                self.awaiting = "location_confirm"
                key = "confirm_incident_location" if self.third_party else "confirm_location"
                return self.say(key, place=self.spoken_loc.label)
            return None
        if self.third_party:
            if self.spoken_loc:
                return None
            if self.counters["incident_q"] < 2:
                self.counters["incident_q"] += 1
                self.awaiting = "incident_location"
                return self.say("ask_incident_location")
            return self._mark_unknown()
        if self.spoken_loc:
            return None
        if self.gps and self.gps.confidence in ("high", "medium"):
            return None
        if self.gps_status == "pending" and self.turn <= 1:
            return None  # give the browser a moment to return a fix
        if self.counters["landmark_q"] == 0:
            self.counters["landmark_q"] += 1
            self.awaiting = "landmark"
            return self.say("ask_landmark")
        if self.gps:  # low-accuracy GPS is still a location; don't interrogate further
            return None
        if self.counters["area_q"] == 0:
            self.counters["area_q"] += 1
            self.awaiting = "area"
            return self.say("ask_area")
        return self._mark_unknown()

    def _safe_place_named(self) -> Optional[str]:
        g = self.gps
        if not g or g.confidence not in ("high", "medium"):
            return None
        p = geo.nearest_safe_place(g.lat, g.lng)
        if not p:
            return None
        return self.say("safe_place_named", place=p["name"], dist=scripts.distance_words(p["distance_km"], self.lang),
                        dir=scripts.direction_word(p["bearing"], self.lang))

    # ------------------------------------------------------------------ public API
    def greeting(self) -> Dict:
        lines = [self.say("greeting")]
        if self.gps_status != "denied":
            lines.append(self.say("using_location"))
        return self.output(" ".join(lines))

    def update_location(
        self,
        gps: Optional[Dict] = None,
        denied: bool = False,
        manual_label: Optional[str] = None,
    ) -> Dict:
        if gps:
            is_demo = bool(gps.get("is_demo", False))
            self.set_gps(gps["lat"], gps["lng"], gps.get("accuracy", 9999), is_demo=is_demo)
            mode_str = "Demo location (Mysuru)" if is_demo else "Real browser GPS fix"
            self._add_timeline(
                "location_updated",
                f"{mode_str} acquired (±{int(round(gps.get('accuracy', 9999)))} m)",
            )
        elif manual_label and manual_label.strip():
            self.set_manual_location(manual_label.strip())
            self._add_timeline(
                "manual_location_set",
                f"Manual location entered by caller: {manual_label.strip()}",
            )
        elif denied:
            self.set_gps_denied()
            self._add_timeline("location_denied", "Caller GPS permission denied or unavailable")
        return self.output("")

    def handle_turn(self, text: str = "", stt_confidence: Optional[float] = 1.0, dtmf: Optional[str] = None,
                    whisper: bool = False, lang_hint: Optional[str] = None, mode: Optional[str] = None) -> Dict:
        if self.ended:
            return self.output("")
        t0 = time.perf_counter()
        if mode:
            self.set_mode(mode)
        prev_risk = self.risk
        prev_order = self.ordered_services()
        self.turn += 1
        self.updated = time.time()
        self._new, self._turn_situation, self._changed, self._loc_ok = [], None, False, False
        lines: List[str] = []
        text = (text or "").strip()
        if whisper:
            self.tone = "whispering"
        if dtmf:
            self._handle_dtmf(dtmf.strip(), lines)
            self.classification_confidence = 1.0
            self.classification_source = "keypad"
            self.uncertainty_reasons = []
        elif not text:
            self._handle_silence(lines)
            self.classification_confidence = 0.5
            self.classification_source = "silence_policy"
            self.uncertainty_reasons = ["silent_caller"]
        else:
            self._update_language(text, lang_hint)
            self._handle_speech(text, stt_confidence, whisper, lang_hint, lines)
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        if self.triage_time_ms is None and (self.services or self.needs_human):
            self.triage_time_ms = elapsed_ms
        out = self.output(" ".join(l for l in lines if l))
        self._record_priority_reassessment(prev_risk, prev_order)
        out["incident"] = self.incident_record(out["location"])
        return out

    def _record_priority_reassessment(self, prev_risk: str, prev_order: List[int]):
        new_risk = self.risk
        new_order = self.ordered_services()
        if new_risk == prev_risk and new_order == prev_order:
            return
        reasons = []
        if new_risk != prev_risk:
            reasons.append(f"Severity reassessed from '{prev_risk}' to '{new_risk}'")
        if new_order != prev_order:
            old_names = [SERVICE_NAMES[e] for e in prev_order] or ["None"]
            new_names = [SERVICE_NAMES[e] for e in new_order] or ["None"]
            reasons.append(f"Department priority updated from {old_names} to {new_names}")
        if self.keywords:
            reasons.append(f"matched signals: {', '.join(self.keywords[-4:])}")
        if self.critical_seen:
            reasons.append("life-threatening critical indicator present")
        explanation = "; ".join(reasons)
        entry = {
            "turn": self.turn,
            "ts": round(time.time(), 3),
            "previous_severity": prev_risk,
            "new_severity": new_risk,
            "previous_departments": [SERVICE_NAMES[e] for e in prev_order],
            "new_departments": [SERVICE_NAMES[e] for e in new_order],
            "explanation": explanation,
        }
        self.priority_changes.append(entry)
        self._add_timeline("priority_reassessed", explanation)

    def clear_sensitive_location(self) -> None:
        """Clears precise GPS coordinates and facility cache from session memory when a call ends."""
        self.gps = None
        self.spoken_loc = None
        self.nearby_facilities = None
        self.selected_route = None
        self.selected_destinations = {"operational": None, "medical": None}
        self._last_successful_facilities = None
        self._last_facility_query_meta = None

    def end(self, reason: str = "caller_hangup") -> Dict:
        """Only the caller (hangup), a human (takeover) or the network (dropped) ends a call."""
        self.ended = True
        self.end_reason = reason
        if reason == "dropped":
            self.flags.update({"call_dropped", "callback_flagged"})
            self._turn_situation = "call_dropped"
        elif reason == "human_takeover":
            self.human_takeover = True
            self.needs_human = True
            self.human_review_status = "takeover_active"
            self.flags.add("human_takeover")
        self._add_timeline("call_ended", f"Call ended ({reason})")
        out = self.output("")
        if reason != "dropped":
            self.clear_sensitive_location()
        return out

    # ------------------------------------------------------------------ turn handlers
    def _update_language(self, text: str, hint: Optional[str]):
        res = triage.detect_language(text)
        if res["detected"] == "other":
            self.detected_language = "other"
            return
        self.detected_language = res["detected"]
        if res["tokens"] >= 2 and res["dominant"] in SUPPORTED:
            self.lang = res["dominant"]
        elif res["tokens"] == 1 and (res.get("native_script") or res["dominant"] in ("hi", "kn")):
            if res["dominant"] in SUPPORTED:
                self.lang = res["dominant"]
        elif res["tokens"] < 2 and hint in SUPPORTED and self.turn <= 1:
            self.lang = hint

    def _update_tone(self, a: triage.Analysis):
        if self.tone == "whispering" or self.hiding:
            self.tone = "whispering"
            return
        if a.tone:
            self.tone = a.tone

    def _handle_dtmf(self, key: str, lines: List[str]):
        if key not in ("1", "2", "3"):
            lines.append(self.say("silent_still_here"))
            return
        ext = int(key)
        self.flags.add("keypad")
        self._add_service(ext, {1: "active_threat", 2: "medical", 3: "fire"}[ext])
        if self.counters["speech"] == 0:
            self._turn_situation = "silent_caller"
        if self.first_routed_turn is None:
            self.first_routed_turn = self.turn
        elif self._new:
            self._changed = True
        lines.extend(self._connect_lines([e for e in self.ordered_services() if e in self._new]))
        lines.append(self.say("stay_line"))

    def _handle_silence(self, lines: List[str]):
        self.counters["silence"] += 1
        if self.chased or self.hiding:
            lines.append(self.say("stay_quiet"))
            return
        if self.mental:
            lines.append(self.say("mh_stay"))
            return
        if self.services:
            lines.append(self.say("still_here_help"))
            return
        n = self.counters["silence"]
        if n == 1:
            self.flags.add("possible_pocket_dial")
            self._turn_situation = "silent_caller"
            lines.append(self.say("need_help_keypad"))
        elif n == 2:
            # No answer: over-triage to police with a silent-call flag; never hang up.
            self.flags.update({"silent_call", "callback_flagged"})
            self.needs_human = True
            self._add_service(1, "active_threat")
            self.first_routed_turn = self.turn
            self._turn_situation = "silent_caller"
            lines.append(self.say("silent_routed"))
        else:
            self._turn_situation = "silent_caller"
            lines.append(self.say("silent_still_here"))

    def _handle_speech(self, text: str, stt_conf: Optional[float], whisper: bool, lang_hint: Optional[str],
                       lines: List[str]):
        self.counters["speech"] += 1
        a = triage.analyze(text)
        if whisper:
            a.hiding, a.tone = True, "whispering"
        low = stt_conf is not None and stt_conf < LOW_STT_CONFIDENCE
        if (not a.has_signal() and not low and self.llm and len(text.split()) >= 3
                and self.awaiting not in YESNO_AWAITS):
            a = triage.merge_llm(a, self.llm.classify(text))
            if a.source == "llm":
                self.flags.add("llm_assisted")
        # Record classification confidence, source, and uncertainty reasons
        stt_c = float(stt_conf) if stt_conf is not None else 1.0
        self.classification_confidence = round(min(stt_c, getattr(a, "classification_confidence", 0.85)), 2)
        self.classification_source = a.source
        reasons = list(getattr(a, "uncertainty_reasons", []))
        if low and "low_stt_confidence" not in reasons:
            reasons.append("low_stt_confidence")
        self.uncertainty_reasons = reasons
        self._update_tone(a)
        if a.intoxicated:
            self.flags.add("intoxicated")
        # A witness is reporting an incident; "I can see Devaraja Market" is just a location answer.
        if a.third_party and a.emergency() and not self.third_party:
            self.third_party = True
            self.flags.add("third_party")

        # 12. language barrier
        if a.unsupported_language or (lang_hint and lang_hint not in SUPPORTED):
            self.flags.add("language_barrier")
            self.needs_human = True
            self._turn_situation = "language_barrier"
            self.lang = "en"
            self._apply(a)
            lines.append(scripts.line("language_barrier", "en"))
            return

        # 11. mental health: never triage on keywords alone; stay, be calm, hand to a human
        if a.mental or self.mental:
            first = not self.mental
            self.mental = True
            self.needs_human = True
            self.flags.add("mental_health")
            self._apply(a)  # e.g. "I took pills" still adds an ambulance
            self._process_location_answer(a, text)
            lines.extend([self.say("mh_1"), self.say("mh_2")] if first else [self.say("mh_stay")])
            lines.extend(self._connect_lines([e for e in self.ordered_services() if e in self._new]))
            if self._new and self.first_routed_turn is None:
                self.first_routed_turn = self.turn
            return

        self._process_location_answer(a, text)
        self._apply(a)

        # 6 / 7. caller in danger: police at once, GPS only, no open questions if hiding
        if a.chased and not self.chased:
            self.chased = True
            self.flags.add("chased")
        if a.hiding and not self.hiding:
            self.hiding = True
            self.tone = "whispering"
            self.flags.add("whispering")
        if self.chased or self.hiding:
            self._add_service(1, "active_threat")
            self._route_threat(a, lines)
            return

        # 17. bad audio: ask to repeat once, then route to the safer option
        if low:
            self.counters["low_stt"] += 1
            self.flags.add("low_stt_confidence")
            if not self.services and not a.emergency():
                if self.counters["low_stt"] == 1:
                    self._turn_situation = "low_stt_confidence"
                    lines.append(self.say("repeat_once"))
                    return
                self._add_service(1, "police")
                self.needs_human = True
                self._turn_situation = "low_stt_confidence"

        # 14. prank / non-emergency (only while nothing has been routed)
        if not self.services and not a.emergency():
            if self.awaiting == "prank_q":
                self.awaiting = None
                if a.no:
                    self.prank_state = "not_emergency"
                    self.flags.add("not_emergency")
                    self._turn_situation = "non_emergency"
                    lines.append(self.say("non_emergency"))
                    return
                if a.yes:
                    self.counters["unclear"] = 1
                    self.awaiting = "triage_q"
                    lines.append(self.say("triage_question"))
                    return
            if a.prank and self.prank_state is None:
                self.prank_state = "asked"
                self.awaiting = "prank_q"
                self.flags.add("prank_suspected")
                self._turn_situation = "non_emergency"
                lines.append(self.say("prank_check"))
                return
            if a.non_emergency:
                self.flags.add("not_emergency")
                self._turn_situation = "non_emergency"
                lines.append(self.say("non_emergency"))
                return

        # 18. caller wants to cancel: confirm once, keep the line open if unsure
        if self.awaiting == "cancel_q":
            self.awaiting = None
            self._turn_situation = "cancel_request"
            if (a.yes or a.safe_arrived) and not a.emergency():
                self.cancel_state = "safe"
                self.flags.add("caller_reports_safe")
                lines.append(self.say("cancel_safe"))
                return
            self.cancel_state = "unsure"
            self.flags.add("cancel_unconfirmed")
            if not a.emergency():
                lines.append(self.say("cancel_unsure"))
                return
        elif a.cancel and not a.emergency() and self.cancel_state is None:
            self.cancel_state = "asked"
            self.awaiting = "cancel_q"
            self._turn_situation = "cancel_request"
            lines.append(self.say("cancel_check"))
            return

        if self.services:
            self._compose_routed(a, lines)
            return
        self._handle_unclear(a, lines)

    def _route_threat(self, a: triage.Analysis, lines: List[str]):
        new = [e for e in self.ordered_services() if e in self._new]
        if new and self.first_routed_turn is None:
            self.first_routed_turn = self.turn
        elif new:
            self._changed = True
        lines.extend(self._connect_lines(new))
        self._location_step()  # sets location_unknown flag if needed; never asks

        if self.chased:
            if "safe_place" not in self.said:
                self.said.add("safe_place")
                self.flags.add("safe_place_guidance")
                lines.append(self.say("safe_place"))
                named = self._safe_place_named()
                if named:
                    lines.append(named)
                if self.hiding:
                    self.awaiting = "yesno_safe"
                    lines.append(self.say("yesno_safe_place"))
                else:
                    lines.append(self.say("keep_talking"))
                return
            if a.safe_arrived or (self.awaiting == "yesno_safe" and a.yes):
                self.awaiting = None
                self.flags.add("reached_safe_place")
                lines.append(self.say("arrived_safe"))
                return
            if self.hiding:
                if self.awaiting == "yesno_safe" and a.no:
                    lines.append(self.say("keep_moving"))
                else:
                    lines.append(self.say("yesno_safe_place"))
                self.awaiting = "yesno_safe"
            else:
                lines.append(self.say("keep_talking"))
            return

        # hiding / can't speak freely: yes/no questions only
        if self.awaiting == "yesno_danger":
            self.awaiting = "yesno_hurt"
            lines.append(self.say("yesno_hurt"))
        elif self.awaiting == "yesno_hurt":
            self.awaiting = None
            if a.yes:
                self._add_service(2, "medical")
                lines.extend(self._connect_lines([2]))
            lines.append(self.say("stay_quiet"))
        elif "yesno_danger" not in self.said:
            self.said.add("yesno_danger")
            self.awaiting = "yesno_danger"
            lines.append(self.say("yesno_danger"))
        else:
            lines.extend(self._connect_lines([e for e in self._new if e != 1]))
            lines.append(self.say("stay_quiet"))

    def _instruction(self, a: triage.Analysis) -> Optional[str]:
        """One scripted safety instruction, most life-threatening first."""
        for proto in a.first_aid:
            if proto not in self.first_aid_given:
                self.first_aid_given.add(proto)
                self.first_aid = [proto, 1]
                self.flags.add("first_aid_given")
                return scripts.first_aid(proto, 0, self.lang)
        if a.fire:
            if self.third_party:
                line = self.say_once("keep_distance")
            else:
                line = self.say_once("gas_leak") if a.gas else self.say_once("fire_out")
            if line:
                return line
        if self.first_aid and (a.ack or a.yes):
            proto, idx = self.first_aid
            nxt = scripts.first_aid(proto, idx, self.lang)
            if nxt:
                self.first_aid[1] += 1
                return nxt
            self.first_aid = None
        return None

    def _compose_routed(self, a: triage.Analysis, lines: List[str]):
        new = [e for e in self.ordered_services() if e in self._new]
        if new:
            if self.first_routed_turn is None:
                self.first_routed_turn = self.turn
                lines.append(self.say("calm" if self.tone == "panicked" else "ack"))
            else:
                self._changed = True
                self.flags.add("re_triaged")
            lines.extend(self._connect_lines(new))
        instr = self._instruction(a)
        if instr:
            lines.append(instr)
            return
        if self._loc_ok:
            lines.append(self.say("location_ok"))
            return
        q = self._location_step()
        if q:
            lines.append(q)
            return
        lines.append(self.say("stay_line") if new else self.say("still_here_help"))

    def _handle_unclear(self, a: triage.Analysis, lines: List[str]):
        self.counters["unclear"] += 1
        n = self.counters["unclear"]
        panicked = self.tone == "panicked"
        self._turn_situation = "panicked_incoherent" if panicked else "unclear"
        if self.tone == "angry":
            steady = self.say_once("angry_steady")
            if steady:
                lines.append(steady)
        if n == 1:
            if panicked:
                lines.append(self.say("calm"))
            self.awaiting = "triage_q"
            lines.append(self.say("triage_question"))
        elif n == 2:
            if panicked:
                lines.append(self.say("calm"))
            lines.append(self.say("triage_options"))
        else:
            # Two failed tries: route to the highest-risk default and bring in a human.
            self.flags.add("triage_unclear")
            self.needs_human = True
            self._add_service(1, "police")
            self._compose_routed(a, lines)

    # ------------------------------------------------------------------ output
    def _compute_situation(self) -> str:
        if self.mental:
            return "mental_health_crisis"
        if self.chased:
            return "being_followed"
        if self.hiding:
            return "cannot_speak_freely"
        if self._turn_situation:
            return self._turn_situation
        if self.services:
            if self._changed:
                return "changed_mid_call"
            if len(self.services) > 1:
                return "multiple_services"
            if self.first_aid_given:
                return "medical_instructions"
            if self.third_party:
                return "third_party_caller"
            if "location_unknown" in self.flags:
                return "unknown_location"
            return "clear_single_emergency"
        return self.situation

    def _compute_risk(self) -> str:
        if not self.services and not self.mental and self.situation == "non_emergency":
            if RISK.index(self.risk) <= RISK.index("medium"):
                return "low"
        level = "medium"
        if self.services or self.tone == "panicked" or "silent_call" in self.flags:
            level = "high"
        if self.critical_seen or self.mental or self.chased or self.hiding:
            level = "critical"
        return max(level, self.risk, key=RISK.index)

    def _location_block(self) -> Dict:
        L = self.effective_location()
        primary = self.ordered_services()[0] if self.services else 1
        has_loc = L.known or L.source == "manual"
        is_demo = bool(getattr(L, "is_demo", False))
        if L.source == "gps" and is_demo:
            loc_mode = "demo_location"
        elif L.source == "gps":
            loc_mode = "real_gps"
        elif L.source == "manual":
            loc_mode = "manual"
        elif L.known:
            loc_mode = L.source
        elif self.gps_status == "denied":
            loc_mode = "denied"
        else:
            loc_mode = "unknown"

        nf = self.nearby_facilities if isinstance(self.nearby_facilities, dict) else None
        nearest_real_police = None
        nearest_real_facility = None
        real_lookup_status = "not_queried"
        real_data_source = "OpenStreetMap (Overpass API)"
        nr_police_status = None
        if nf is not None:
            real_lookup_status = str(nf.get("lookup_status") or nf.get("status") or "unknown")
            real_data_source = str(nf.get("data_source") or nf.get("source") or real_data_source)
            nr_police_status = nf.get("nr_police_station_status")
            if nf.get("status") in ("ok", "stale"):
                nbc = nf.get("nearest_by_category") or {}
                if isinstance(nbc.get("police"), dict):
                    p = nbc["police"]
                    nearest_real_police = {
                        "name": p["name"],
                        "category": p["category"],
                        "subcategory": p.get("subcategory", "police_station"),
                        "distance_km": p["straight_line_km"],
                        "straight_line_km": p["straight_line_km"],
                        "straight_line_m": p.get("straight_line_m", int(round(p["straight_line_km"] * 1000))),
                        "road_distance_km": p.get("road_distance_km"),
                        "estimated_travel_time_min": p.get("estimated_travel_time_min"),
                        "data_source": p.get("data_source", real_data_source),
                        "lookup_status": p.get("lookup_status", real_lookup_status),
                        "simulated": False,
                        "verified_in_osm": True,
                    }
                fac_list = nf.get("facilities") or []
                if fac_list and isinstance(fac_list[0], dict):
                    f0 = fac_list[0]
                    nearest_real_facility = {
                        "name": f0["name"],
                        "category": f0["category"],
                        "subcategory": f0.get("subcategory", f0["category"]),
                        "distance_km": f0["straight_line_km"],
                        "straight_line_km": f0["straight_line_km"],
                        "straight_line_m": f0.get("straight_line_m", int(round(f0["straight_line_km"] * 1000))),
                        "road_distance_km": f0.get("road_distance_km"),
                        "data_source": f0.get("data_source", real_data_source),
                        "lookup_status": f0.get("lookup_status", real_lookup_status),
                        "simulated": False,
                        "verified_in_osm": True,
                    }

        block = {
            "source": L.source if has_loc else "unknown",
            "location_mode": loc_mode,
            "is_demo": is_demo,
            "lat": None,
            "lng": None,
            "confidence": L.confidence if has_loc else "low",
            "accuracy_m": L.accuracy_m,
            "label": L.label,
            "confirmed": L.confirmed,
            "nearest_station": None,
            "distance_km": None,
            "nearest_station_is_simulated": True,
            "simulated_station": None,
            "nearest_real_police": nearest_real_police,
            "nearest_real_facility": nearest_real_facility,
            "real_facility_lookup_status": real_lookup_status,
            "real_facility_data_source": real_data_source,
            "nr_police_station_status": nr_police_status,
            "facilities_stale": bool(
                isinstance(self.nearby_facilities, dict)
                and (self.nearby_facilities.get("stale") or self.nearby_facilities.get("potentially_outdated"))
            ),
            "distance_type": "straight_line_haversine",
            "station_type": STATION_TYPE[primary],
            "stations_simulated": True,
            "for": ("incident" if self.third_party else "caller"),
        }
        if L.known:
            block["lat"], block["lng"] = round(L.lat, 5), round(L.lng, 5)
            st = geo.nearest_station(L.lat, L.lng, STATION_TYPE[primary])
            if st:
                block["nearest_station"], block["distance_km"] = st["name"], st["distance_km"]
                block["stations_generated"] = st.get("generated", False)
                block["simulated_station"] = {
                    "name": st["name"],
                    "type": st["type"],
                    "distance_km": st["distance_km"],
                    "simulated": True,
                    "label": f"[SIMULATED DEMO ONLY] {st['name']} ({st['distance_km']} km straight-line)",
                }
        if not has_loc:
            block["display"] = ("Location unknown - dispatcher to confirm" if "location_unknown" in self.flags
                                else "Locating... (GPS pending)" if self.gps_status == "pending"
                                else "Location not yet known")
        else:
            src_map = {
                "gps": "Demo Location (Mysuru)" if is_demo else "Browser GPS (Real)",
                "landmark": "Landmark",
                "area": "Area",
                "manual": "Manual Entry",
            }
            src = src_map.get(L.source, L.source.upper())
            conf = "confirmed" if L.confirmed and L.source != "gps" else ("read back pending" if L.source != "gps" else "")
            block["display"] = f"{src}: {L.label}" + (f" ({conf})" if conf else "") + f" · {block['confidence']} confidence"
        return block

    def _verified_real_facilities(self) -> List[Dict]:
        nf = self.nearby_facilities
        if not isinstance(nf, dict) or nf.get("status") not in ("ok", "stale"):
            return []
        return [f for f in nf.get("facilities", []) if not f.get("simulated") and f.get("verified_in_osm")]

    @staticmethod
    def _role_for_category(category: Optional[str]) -> str:
        return "medical" if category == "hospital" else "operational"

    def _public_facility(self, f: Optional[Dict]) -> Optional[Dict]:
        if not f or f.get("simulated") or not f.get("verified_in_osm"):
            return None
        keys = ("osm_id", "name", "category", "subcategory", "address", "lat", "lng", "straight_line_km",
                "road_distance_km", "estimated_travel_time_min", "data_source", "lookup_status")
        out = {k: f.get(k) for k in keys}
        out["category_label"] = geo.FACILITY_CATEGORY_LABELS.get(f.get("category"), f.get("category"))
        nf = self.nearby_facilities if isinstance(self.nearby_facilities, dict) else {}
        out["potentially_outdated"] = bool(f.get("potentially_outdated") or nf.get("stale") or nf.get("potentially_outdated"))
        return out

    def relevant_destinations(self) -> Dict:
        """Situation-aware destinations, decided separately from (but driven by) required departments.

        One entry per required department, in priority order (ordered_services), each pointing at the
        nearest VERIFIED real facility of the matching category (never a nearer facility of another
        category). Fire incidents without a medical department also get the nearest hospital as a
        non-required medical reference. Missing facilities are disclosed, never substituted.
        """
        real = self._verified_real_facilities()
        searched = isinstance(self.nearby_facilities, dict) and self.nearby_facilities.get("status") in ("ok", "stale")
        radius = (self.nearby_facilities or {}).get("search_radius_km") if searched else None

        def nearest(cat: str) -> Optional[Dict]:
            pool = [f for f in real if f.get("category") == cat]
            pool.sort(key=lambda f: (f.get("straight_line_m") or 0, f.get("name", "").lower()))
            return pool[0] if pool else None

        def entry(cat: str, ext: Optional[int], relation: str) -> Dict:
            role = self._role_for_category(cat)
            chosen_id = self.selected_destinations.get(role)
            chosen = next((f for f in real if f.get("osm_id") == chosen_id and f.get("category") == cat), None)
            fac = chosen or nearest(cat)
            label = geo.FACILITY_CATEGORY_LABELS[cat]
            if fac:
                msg = None
            elif not searched:
                msg = "Real facilities have not been looked up yet for this location."
            else:
                msg = (f"No verified real {label.lower()} could be found in OpenStreetMap"
                       + (f" within {radius} km" if radius else "") + ". Nothing was substituted.")
            return {
                "role": role,
                "relation": relation,             # 'required_department' | 'medical_reference'
                "required": relation == "required_department",
                "extension": ext,
                "department": f"{DEPARTMENT_LABELS[ext]} (simulated ext {ext})" if ext else None,
                "category": cat,
                "category_label": label,
                "facility": self._public_facility(fac),
                "verified": fac is not None,
                "user_selected": chosen is not None,
                "message": msg,
                "alternatives": len([f for f in real if f.get("category") == cat]),
            }

        order = self.ordered_services()
        entries = [entry(EXT_FACILITY_CATEGORY[e], e, "required_department") for e in order]
        if 3 in self.services and 2 not in self.services:
            entries.append(entry("hospital", None, "medical_reference"))
        primary = entries[0] if entries else None
        current = (self.selected_route or {}).get("destination") or {}
        for e in entries:
            e["is_route_destination"] = bool(e["facility"] and e["facility"]["osm_id"] == current.get("osm_id"))
        return {
            "required_departments": [
                {"extension": e, "department": DEPARTMENT_LABELS[e], "category": EXT_FACILITY_CATEGORY[e],
                 "simulated": True} for e in order
            ],
            "entries": entries,
            "operational": next((e for e in entries if e["role"] == "operational"), None),
            "medical": next((e for e in entries if e["role"] == "medical"), None),
            "primary_role": primary["role"] if primary else None,
            "primary_category": primary["category"] if primary else None,
            "status": "awaiting_triage" if not order else "ok",
            "message": None if order else (
                "No emergency department determined yet. Awaiting clarification / human review; no destination "
                "is selected. Verified facilities remain visible for reference."),
            "disclaimer": "Informational only. No facility has been contacted or notified, and no vehicle is "
                          "travelling along any displayed route. This prototype is not connected to real "
                          "emergency services.",
        }

    def select_route(self, osm_id: Optional[str] = None, category: Optional[str] = None,
                     role: Optional[str] = None, osrm_url: Optional[str] = None, osrm_get=None) -> Dict:
        """Routes from the caller to ONE verified real facility and makes it the current map destination.

        Target resolution: osm_id (any verified facility) > role ('primary' | 'operational' | 'medical',
        resolved via relevant_destinations) > category (nearest verified in category).
        Simulated demo stations can never be selected. Raises LookupError for an unknown osm_id.
        """
        loc = self._location_block()
        if loc["lat"] is None or loc["lng"] is None:
            self.selected_route = {
                "status": "unavailable", "reason": "no_caller_location", "geometry": None,
                "message": "Routing cannot currently be calculated: caller location is not known.",
                "disclaimer": geo.ROUTE_DISCLAIMER,
            }
            return self.selected_route
        real = self._verified_real_facilities()
        target, unavailable_msg, want_cat = None, None, category
        if osm_id:
            target = next((f for f in real if f.get("osm_id") == osm_id), None)
            if target is None:
                raise LookupError("Selected destination is not a verified real-world facility for this call.")
        elif role:
            rel = self.relevant_destinations()
            e = rel["entries"][0] if (role == "primary" and rel["entries"]) else rel.get(role) if role != "primary" else None
            if e is None:
                unavailable_msg = rel["message"] if role == "primary" and rel["message"] else (
                    f"Routing cannot currently be calculated: no {role} destination is relevant to this incident yet.")
            elif e["facility"] is None:
                want_cat = e["category"]
                unavailable_msg = f"Routing cannot currently be calculated: {e['message']}"
            else:
                target = next((f for f in real if f.get("osm_id") == e["facility"]["osm_id"]), None)
        else:
            cat = category if category in geo.FACILITY_CATEGORY_LABELS else None
            pool = [f for f in real if cat is None or f.get("category") == cat]
            pool.sort(key=lambda f: (f.get("straight_line_m") or 0, f.get("name", "").lower()))
            target = pool[0] if pool else None
        if target is None:
            what = geo.FACILITY_CATEGORY_LABELS.get(want_cat, "facility").lower() if want_cat else "facility"
            self.selected_route = {
                "status": "unavailable", "reason": "no_verified_facility", "geometry": None,
                "category": want_cat, "role": role,
                "message": unavailable_msg or (
                    f"Routing cannot currently be calculated: no verified real-world {what} is available "
                    "for this location. Simulated demo stations are never used as destinations."),
                "disclaimer": geo.ROUTE_DISCLAIMER,
            }
            return self.selected_route
        dest_role = self._role_for_category(target.get("category"))
        self.selected_destinations[dest_role] = target.get("osm_id")
        self.selected_route = geo.build_facility_route(loc["lat"], loc["lng"], target,
                                                       osrm_url=osrm_url, osrm_get=osrm_get)
        self.selected_route["role"] = dest_role
        d = self.selected_route["destination"]
        self._add_timeline(
            "route_selected",
            f"Informational {dest_role} route to {d['name']} ({d['category_label']}, verified OSM): "
            f"{self.selected_route['status']} (facility not contacted)",
        )
        return self.selected_route

    def route_summary(self) -> Optional[Dict]:
        """Coordinate-free summary of the selected route (safe for exports)."""
        r = self.selected_route
        if not r:
            return None
        d = r.get("destination") or {}
        return {
            "status": r.get("status"),
            "destination_name": d.get("name"),
            "destination_category": d.get("category_label"),
            "road_distance_km": r.get("road_distance_km"),
            "estimated_travel_time_min": r.get("estimated_travel_time_min"),
            "straight_line_km": r.get("straight_line_km"),
            "route_source": r.get("route_source"),
            "error_code": r.get("error_code"),
            "message": r.get("message"),
        }

    def _map(self, loc: Dict) -> Optional[Dict]:
        if loc["lat"] is None:
            return None
        stations = geo.nearby_stations(loc["lat"], loc["lng"])
        real_facs = []
        nearest_real = {"hospital": None, "police": None, "fire": None}
        is_stale = False
        if isinstance(self.nearby_facilities, dict) and self.nearby_facilities.get("status") in ("ok", "stale"):
            real_facs = [
                f for f in self.nearby_facilities.get("facilities", [])[:15]
                if not f.get("simulated")
            ]
            nearest_real = self.nearby_facilities.get("nearest_by_category", nearest_real)
            is_stale = bool(self.nearby_facilities.get("stale") or self.nearby_facilities.get("potentially_outdated"))
        return {
            "center": {
                "lat": loc["lat"],
                "lng": loc["lng"],
                "label": loc["for"],
                "location_mode": loc.get("location_mode", "unknown"),
                "is_demo": loc.get("is_demo", False),
                "accuracy_m": loc.get("accuracy_m"),
            },
            "stations": [
                {k: s[k] for k in ("name", "type", "lat", "lng", "distance_km")}
                | {"nearest": s["name"] == loc["nearest_station"], "simulated": True}
                for s in stations
            ],
            "real_facilities": real_facs,
            "nearest_real_by_category": nearest_real,
            "facilities_stale": is_stale,
            "route": self.selected_route,
            "destinations": self.relevant_destinations(),
        }

    def unknown_fields(self, loc: Optional[Dict] = None) -> List[str]:
        """Explicitly lists unknown incident fields without ever inventing missing data."""
        loc = loc or self._location_block()
        unknown: List[str] = []
        if not self.services and not self.mental and self.situation != "non_emergency":
            unknown.append("emergency_type")
        if loc["source"] == "unknown":
            unknown.append("incident_location" if self.third_party else "caller_location")
        elif self.third_party and loc["source"] == "gps":
            unknown.append("confirmed_incident_location")
        elif loc["source"] in ("landmark", "area") and not loc["confirmed"]:
            unknown.append("location_confirmation")
        if self.services and not self.injuries and 2 not in self.services:
            unknown.append("injury_count_or_status")
        return unknown

    def incident_category(self) -> str:
        """Determines primary structured incident category (or responder-reviewed override)."""
        if "category" in self.responder_overrides and self.responder_overrides["category"]:
            return str(self.responder_overrides["category"])
        if self.mental:
            return "Mental Health Crisis"
        if self.situation == "non_emergency":
            return "Non-Emergency"
        if len(self.services) > 1:
            return "Multi-Department Emergency"
        if 3 in self.services:
            return "Fire / Hazard Emergency"
        if 2 in self.services:
            return "Medical Emergency"
        if 1 in self.services:
            return "Law Enforcement / Safety Threat"
        return "Unclassified / Pending Triage"

    def acknowledge_department(self, extension: int, status: str = "acknowledged (simulated)",
                               responder: str = "Dispatcher") -> Dict:
        """Simulated department acknowledgement and status update (never contacts real services)."""
        if extension not in SERVICE_NAMES:
            raise ValueError(f"Invalid department extension: {extension}")
        norm_status = status if status.endswith("(simulated)") else f"{status} (simulated)"
        if extension not in self.services:
            self.services[extension] = {
                "added_turn": self.turn,
                "status": norm_status,
                "acknowledged_by": responder,
                "updated_at": round(time.time(), 3),
            }
        else:
            self.services[extension]["status"] = norm_status
            self.services[extension]["acknowledged_by"] = responder
            self.services[extension]["updated_at"] = round(time.time(), 3)
        self.updated = time.time()
        self._add_timeline(
            "department_status_updated",
            f"[SIMULATED] {SERVICE_NAMES[extension]} (ext {extension}) status -> {norm_status} by {responder}",
        )
        return self.output("")

    def trigger_human_takeover(self, responder: str = "Human Dispatcher", notes: str = "") -> Dict:
        """Activates human responder takeover while keeping session state inspectable."""
        self.human_takeover = True
        self.needs_human = True
        self.human_review_status = "takeover_active"
        self.flags.add("human_takeover")
        if notes:
            self.responder_notes = notes.strip()
        self.updated = time.time()
        self._add_timeline("human_takeover", f"[SIMULATED] Human takeover activated by {responder}")
        return self.output("")

    def apply_responder_review(self, category: Optional[str] = None, severity: Optional[str] = None,
                               location_label: Optional[str] = None, notes: Optional[str] = None,
                               status: str = "verified_by_human") -> Dict:
        """Allows a human responder to review and correct AI-generated incident information."""
        changes = []
        if category and category.strip():
            self.responder_overrides["category"] = category.strip()
            changes.append(f"category='{category.strip()}'")
        if severity and severity.strip().lower() in RISK:
            sev = severity.strip().lower()
            old_sev = self.risk
            self.responder_overrides["severity"] = sev
            self.risk = sev
            changes.append(f"severity='{sev}' (was '{old_sev}')")
        if location_label and location_label.strip():
            lbl = location_label.strip()
            self.responder_overrides["location_label"] = lbl
            if self.spoken_loc:
                self.spoken_loc.label = lbl
                self.spoken_loc.confirmed = True
            else:
                self.spoken_loc = geo.Location("landmark", None, None, "medium", None, lbl, confirmed=True)
            changes.append(f"location='{lbl}'")
        if notes is not None:
            self.responder_notes = notes.strip()
            if notes.strip():
                changes.append("responder_notes updated")
        self.human_review_status = status if status else "verified_by_human"
        self.flags.add("responder_reviewed")
        self.updated = time.time()
        self._add_timeline("responder_review", f"Responder reviewed/corrected incident ({', '.join(changes) or status})")
        return self.output("")

    def incident_record(self, loc: Optional[Dict] = None, include_responder_coords: bool = False) -> Dict:
        """Structured incident record (Phase 3 Requirement 15).

        By default, precise latitude/longitude are omitted from exported/archived incident records
        (Feature 1 & 5 privacy requirement). When `include_responder_coords=True`, active session
        coordinates and GPS accuracy are included for the live Responder Dashboard only.
        """
        loc = loc or self._location_block()
        order = self.ordered_services()
        effective_sev = str(self.responder_overrides.get("severity") or self.risk)
        review_status = (
            "takeover_active" if self.human_takeover
            else self.human_review_status if self.human_review_status != "ai_triaged"
            else ("pending_human_review" if self.needs_human else "ai_triaged")
        )
        loc_acc = {
            "source": loc["source"],
            "location_mode": loc.get("location_mode", "unknown"),
            "is_demo": loc.get("is_demo", False),
            "confidence": loc["confidence"],
            "accuracy_m": loc["accuracy_m"],
            "confirmed": loc["confirmed"],
            "nearest_station": loc["nearest_station"],
            "simulated_station": loc.get("simulated_station"),
            "nearest_real_police": loc.get("nearest_real_police"),
            "nearest_real_facility": loc.get("nearest_real_facility"),
            "real_facility_lookup_status": loc.get("real_facility_lookup_status", "not_queried"),
            "real_facility_data_source": loc.get("real_facility_data_source"),
            "nr_police_station_status": loc.get("nr_police_station_status"),
            "facilities_stale": loc.get("facilities_stale", False),
            "distance_km": loc["distance_km"],
            "distance_type": "straight_line_haversine",
        }
        if include_responder_coords:
            loc_acc["lat"] = loc["lat"]
            loc_acc["lng"] = loc["lng"]

        rec = {
            "incident_id": self.incident_id,
            "call_id": self.call_id,
            "simulation": True,
            "simulation_disclaimer": scripts.SIM_NOTICE["en"],
            "mode": self.mode,
            "created_at": round(self.created, 3),
            "updated_at": round(self.updated, 3),
            "turn_count": self.turn,
            "category": self.incident_category(),
            "situation": self.situation,
            "severity": effective_sev,
            "language": {
                "detected": self.detected_language if self.detected_language in ("en", "hi", "kn", "mixed") else "mixed",
                "reply": self.lang,
                "bcp47": {"en": "en-IN", "hi": "hi-IN", "kn": "kn-IN"}.get(self.lang, "en-IN"),
            },
            "location": self.responder_overrides.get("location_label") or loc["display"],
            "location_accuracy": loc_acc,
            "nearby_facilities": self.nearby_facilities,
            "route_summary": self.route_summary(),
            "injuries": list(self.injuries),
            "threats": list(self.threats),
            "required_departments": [
                {
                    "extension": e,
                    "name": SERVICE_NAMES[e],
                    "priority": i + 1,
                    "status": self.services[e].get("status", "connected (simulated)"),
                    "acknowledged_by": self.services[e].get("acknowledged_by"),
                    "simulated": True,
                }
                for i, e in enumerate(order)
            ],
            "unknown_fields": self.unknown_fields(loc),
            "human_review_status": review_status,
            "needs_human": self.needs_human,
            "human_takeover": self.human_takeover,
            "classification_confidence": self.classification_confidence,
            "classification_source": self.classification_source,
            "uncertainty_reasons": list(self.uncertainty_reasons),
            "priority_changes": list(self.priority_changes),
            "timeline": list(self.timeline),
            "duplicate_flag": dict(self.duplicate_flag),
            "responder_notes": self.responder_notes,
            "responder_overrides": dict(self.responder_overrides),
            "triage_time_ms": self.triage_time_ms,
            "first_aid_disclaimer": scripts.FIRST_AID_DISCLAIMER if self.first_aid_given else None,
            "handover_summary": self.handover_summary(loc),
            "ended": self.ended,
        }
        return rec

    def handover_summary(self, loc: Dict) -> Optional[str]:
        if not self.services and not self.needs_human:
            return None
        svc = ", ".join(f"{SERVICE_NAMES[e]} (ext {e})" for e in self.ordered_services()) or "human dispatcher"
        loc_txt = str(self.responder_overrides.get("location_label") or loc["display"])
        if loc["nearest_station"]:
            loc_txt += f"; nearest {loc['nearest_station']} {loc['distance_km']} km"
        if self.third_party:
            loc_txt = "INCIDENT location: " + loc_txt
        detected = f" ({', '.join(self.keywords)})" if self.keywords else ""
        flags = ", ".join(sorted(self.flags)) or "none"
        unk = ", ".join(self.unknown_fields(loc)) or "none"
        eff_risk = str(self.responder_overrides.get("severity") or self.risk)
        return (f"[SIMULATED] Incident {self.incident_id} · Situation: {self.situation}{detected}. "
                f"Services: {svc}. Location: {loc_txt}. "
                f"Caller tone: {self.tone}. Language: {self.detected_language}. Risk: {eff_risk}. "
                f"Needs human: {'yes' if self.needs_human else 'no'}. Unknown fields: {unk}. Flags: {flags}.")

    def output(self, utterance: str) -> Dict:
        self.situation = self._compute_situation()
        computed_risk = self._compute_risk()
        self.risk = str(self.responder_overrides.get("severity") or computed_risk)
        loc = self._location_block()
        silent_only = self.counters["speech"] == 0 and self.counters["silence"] > 0
        order = self.ordered_services()
        timeout = {"confused": 12, "child": 12, "whispering": 10, "other": 10}.get(self.tone, 7)
        out = {
            "call_id": self.call_id,
            "incident_id": self.incident_id,
            "turn": self.turn,
            "mode": self.mode,
            "simulation": True,
            "detected_language": self.detected_language if self.detected_language in ("en", "hi", "kn", "mixed") else "mixed",
            "reply_language": self.lang,
            "caller_tone": "silent" if silent_only else self.tone,
            "situation": self.situation,
            "situation_code": SITUATION_CODE.get(self.situation),
            "services": [{"extension": e, "name": SERVICE_NAMES[e], "priority": i + 1,
                          "status": self.services[e].get("status", "connected (simulated)"),
                          "new_this_turn": e in self._new}
                         for i, e in enumerate(order)],
            "location": loc,
            "map": self._map(loc),
            "nearby_facilities": self.nearby_facilities,
            "risk_level": self.risk,
            "needs_human": self.needs_human,
            "human_takeover": self.human_takeover,
            "human_review_status": (
                "takeover_active" if self.human_takeover
                else self.human_review_status if self.human_review_status != "ai_triaged"
                else ("pending_human_review" if self.needs_human else "ai_triaged")
            ),
            "classification_confidence": self.classification_confidence,
            "classification_source": self.classification_source,
            "uncertainty_reasons": list(self.uncertainty_reasons),
            "unknown_fields": self.unknown_fields(loc),
            "priority_changes": list(self.priority_changes),
            "duplicate_flag": dict(self.duplicate_flag),
            "next_utterance": utterance,
            "flags": sorted(self.flags),
            "awaiting": self.awaiting,
            "first_aid_protocol": self.first_aid[0] if self.first_aid else None,
            "first_aid_active": bool(self.first_aid_given),
            "first_aid_disclaimer": scripts.FIRST_AID_DISCLAIMER if self.first_aid_given else None,
            "simulation_disclaimer": scripts.SIM_NOTICE["en"],
            "listen_timeout_s": timeout,
            "handover_summary": self.handover_summary(loc),
            "ended": self.ended,
        }
        out["incident"] = self.incident_record(loc)
        return out

    def callback_record(self) -> Dict:
        """Minimal state kept after a dropped call so a dispatcher can call back (situation 16)."""
        L = self.effective_location()
        return {
            "call_id": self.call_id,
            "dropped_at": time.time(),
            "situation": self.situation,
            "services": [SERVICE_NAMES[e] for e in self.ordered_services()],
            "risk_level": self.risk,
            "flags": sorted(self.flags),
            "last_location": {"source": L.source if L.known else "unknown",
                              "lat": round(L.lat, 4) if L.known else None,
                              "lng": round(L.lng, 4) if L.known else None,
                              "confidence": L.confidence, "label": L.label},
        }
