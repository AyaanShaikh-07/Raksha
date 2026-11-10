"""Raksha HTTP API (SIMULATION), served under /raksha by raksha_app.py.

Sessions live in process memory for the live call only (principle 9), so the service must
run as ONE process. Logs carry only call_id / situation / services / risk: never speech text,
audio, or coordinates.
"""
from __future__ import annotations

import hashlib
import html
import logging
import threading
import time
from pathlib import Path
from typing import Any, Dict, Optional

from fastapi import HTTPException, Query, Request
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, ConfigDict, Field

from gnani_sdk.router import GnaniRouter

from . import approved_speech
from . import incidents
from . import llm as llm_mod
from . import location as geo
from . import safety_guard
from . import scripts as scripts_mod
from . import speech
from .engine import MODES, RISK, SERVICE_NAMES, SUPPORTED, CallSession

logger = logging.getLogger("raksha")
router = GnaniRouter(prefix="/raksha").router

_UI_FILE = Path(__file__).parent / "static" / "index.html"
_RESPONDER_UI_FILE = Path(__file__).parent / "static" / "responder.html"
_ROUTE_MAP_JS = Path(__file__).parent / "route_map.js"
# Placeholder in both HTML pages; replaced server-side by safety_guard.EMERGENCY_CALL_NOTICE.
NOTICE_PLACEHOLDER = "{{EMERGENCY_CALL_NOTICE}}"
SESSION_TTL_S = 2 * 60 * 60
CALLBACK_TTL_S = 30 * 60
MAX_SESSIONS = 500

_sessions: Dict[str, CallSession] = {}
_callbacks: Dict[str, Dict] = {}
_analytics = incidents.AnalyticsTracker()
_lock = threading.Lock()

# Optional injectable clients for testing or custom runtime wiring
_stt_client: Optional[speech.PrismaSTT] = None
_tts_client: Optional[speech.TimbreTTS] = None
_overpass_post: Optional[Any] = None
_osrm_get: Optional[Any] = None


def set_speech_clients(
    stt_client: Optional[speech.PrismaSTT] = None,
    tts_client: Optional[speech.TimbreTTS] = None,
    *,
    stt: Optional[speech.PrismaSTT] = None,
    tts: Optional[speech.TimbreTTS] = None,
) -> None:
    """Allows tests or host apps to inject custom PrismaSTT / TimbreTTS instances."""
    global _stt_client, _tts_client
    _stt_client = stt_client if stt_client is not None else stt
    _tts_client = tts_client if tts_client is not None else tts


def set_location_http_clients(overpass_post: Optional[Any] = None, osrm_get: Optional[Any] = None) -> None:
    """Allows tests to inject mocked Overpass POST and OSRM GET callables (never makes live network requests in tests)."""
    global _overpass_post, _osrm_get
    _overpass_post = overpass_post
    _osrm_get = osrm_get


def _get_stt() -> speech.PrismaSTT:
    return _stt_client or speech.default_stt_client()


def _get_tts() -> speech.TimbreTTS:
    return _tts_client or speech.default_tts_client()


def _live_gate(kind: str) -> Optional[str]:
    """Server-side credit guard. Returns None when a live Gnani call is allowed, else the reason.

    Injected clients (tests / host apps) are trusted; the default network clients require
    RAKSHA_LIVE_SPEECH=1 and a configured key. Never makes a network request itself.
    """
    if (kind == "tts" and _tts_client is not None) or (kind == "stt" and _stt_client is not None):
        return None
    status = speech.tts_status() if kind == "tts" else speech.stt_status()
    return status["fallback_reason"]


def _file_fingerprint(path: Path) -> Optional[str]:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()[:12]
    except OSError:
        return None


# Fingerprint of the safety-wording module as loaded into THIS process. If the file on disk
# changes later, /config reports stale=True until the server is restarted.
_SCRIPTS_PATH = Path(scripts_mod.__file__)
_SCRIPTS_LOADED_FINGERPRINT = _file_fingerprint(_SCRIPTS_PATH)
_PROCESS_STARTED_AT = time.time()


def safety_wording_status() -> Dict[str, Any]:
    on_disk = _file_fingerprint(_SCRIPTS_PATH)
    return {
        "version": scripts_mod.SAFETY_WORDING_VERSION,
        "loaded_fingerprint": _SCRIPTS_LOADED_FINGERPRINT,
        "on_disk_fingerprint": on_disk,
        "stale": bool(on_disk and on_disk != _SCRIPTS_LOADED_FINGERPRINT),
        "process_started_at": round(_PROCESS_STARTED_AT, 3),
        "scripts_path": str(_SCRIPTS_PATH),
    }


class GPS(BaseModel):
    lat: float = Field(..., ge=-90, le=90)
    lng: float = Field(..., ge=-180, le=180)
    accuracy: float = Field(..., ge=0, le=100000)
    is_demo: bool = False


class StartRequest(BaseModel):
    gps: Optional[GPS] = None
    gps_denied: bool = False
    lang_hint: Optional[str] = Field(None, max_length=8)
    mode: str = Field("voice", pattern=r"^(voice|text|discreet)$")


class LocationRequest(BaseModel):
    gps: Optional[GPS] = None
    denied: bool = False
    manual_label: Optional[str] = Field(None, max_length=200)
    refresh_facilities: bool = False
    radius_km: float = Field(geo.DEFAULT_SEARCH_RADIUS_KM, ge=0.5, le=50.0)


class FacilitySearchRequest(BaseModel):
    radius_km: float = Field(geo.DEFAULT_SEARCH_RADIUS_KM, ge=0.5, le=50.0)
    max_radius_km: float = Field(geo.EXPANDED_SEARCH_RADIUS_KM, ge=1.0, le=50.0)
    include_routes: bool = True
    force: bool = True


class RouteRequest(BaseModel):
    """Select a destination: a verified real facility by osm_id, or the nearest verified one in a category."""
    osm_id: Optional[str] = Field(None, max_length=64, pattern=r"^(node|way|relation)/\d+$")
    category: Optional[str] = Field(None, pattern=r"^(hospital|police|fire)$")
    role: Optional[str] = Field(None, pattern=r"^(primary|operational|medical)$")


class TurnRequest(BaseModel):
    text: str = Field("", max_length=1000)
    stt_confidence: float = Field(1.0, ge=0, le=1)
    dtmf: Optional[str] = Field(None, pattern=r"^[0-9*#]$")
    whisper: bool = False
    lang_hint: Optional[str] = Field(None, max_length=8)
    mode: Optional[str] = Field(None, pattern=r"^(voice|text|discreet)$")
    synthesize_tts: bool = False


class DepartmentStatusRequest(BaseModel):
    extension: int = Field(..., ge=1, le=3)
    status: str = Field("acknowledged (simulated)", max_length=64)
    responder: str = Field("Dispatcher", max_length=64)


class TakeoverRequest(BaseModel):
    responder: str = Field("Human Dispatcher", max_length=64)
    notes: str = Field("", max_length=500)


class ResponderReviewRequest(BaseModel):
    category: Optional[str] = Field(None, max_length=80)
    severity: Optional[str] = Field(None, pattern=r"^(low|medium|high|critical)$")
    location_label: Optional[str] = Field(None, max_length=200)
    notes: Optional[str] = Field(None, max_length=1000)
    status: str = Field("verified_by_human", max_length=40)


class TTSRequest(BaseModel):
    # The caller page sends exactly text, language and voice. Unknown fields (e.g. a script id)
    # are refused with 422 rather than silently ignored.
    model_config = ConfigDict(extra="forbid")

    text: str = Field(..., min_length=1, max_length=2000)
    language: str = Field("en-IN", max_length=12)
    voice: str = Field(speech.DEFAULT_TTS_VOICE, max_length=32)
    model: str = Field(speech.DEFAULT_TTS_MODEL, max_length=32)
    speed: float = Field(speech.DEFAULT_TTS_SPEED, ge=0.85, le=1.15)
    sample_rate: int = Field(speech.DEFAULT_SAMPLE_RATE)


class EndRequest(BaseModel):
    reason: str = Field("caller_hangup", pattern=r"^(caller_hangup|human_takeover|dropped)$")


def _purge(now: float):
    for cid in [c for c, s in _sessions.items() if now - s.updated > SESSION_TTL_S]:
        _sessions.pop(cid, None)
    for cid in [c for c, r in _callbacks.items() if now - r["dropped_at"] > CALLBACK_TTL_S]:
        _callbacks.pop(cid, None)


def _get(call_id: str) -> CallSession:
    with _lock:
        _purge(time.time())
        s = _sessions.get(call_id)
    if s is None:
        raise HTTPException(status_code=404, detail="Unknown or expired call_id")
    return s


def _log(out: Dict, event: str):
    logger.info("raksha %s call=%s turn=%s situation=%s services=%s risk=%s human=%s", event, out["call_id"],
                out["turn"], out["situation"], [s["extension"] for s in out["services"]], out["risk_level"],
                out["needs_human"])


def _normalize_hint(lang_hint: Optional[str]) -> Optional[str]:
    if not lang_hint:
        return None
    short = lang_hint.strip().lower()[:2]
    return short if short in SUPPORTED else lang_hint.strip().lower()


def speech_refusal(text: str) -> Optional[str]:
    """Why `text` may not be sent to speech synthesis, or None if it may.

    Order: (1) emergency-number / tel: / dispatch-wording guard, (2) approved-script whitelist.
    The live-speech configuration check comes after this, at each call site.
    """
    if safety_guard.speech_violations(text):
        return "safety_guard"
    if not approved_speech.is_approved_utterance(text):
        return "not_approved_script"
    return None


def _attach_tts(out: Dict[str, Any]) -> None:
    """Synthesizes out['next_utterance'] via TimbreTTS (or cache) and attaches TTS metadata.

    Never changes out['next_utterance']: when synthesis is skipped, the caller still gets the
    reply as text and the browser voice can speak it.
    """
    utterance = (out.get("next_utterance") or "").strip()
    if not utterance:
        return
    reply_lang = out.get("reply_language", "en")
    bcp47_lang = speech.STT_LANGS.get(reply_lang, "en-IN")
    refusal = speech_refusal(utterance)
    if refusal:
        logger.warning("raksha tts skipped: %s", refusal)
    gate = refusal or _live_gate("tts")
    if gate:
        out["tts"] = {
            "available": False,
            "provider": "browser-speech-synthesis (fallback)",
            "fallback": "browser-speech-synthesis",
            "fallback_reason": gate,
            "language": bcp47_lang,
        }
        return
    try:
        tts_res = _get_tts().synthesize_with_metadata(text=utterance, lang=bcp47_lang)
        out["tts"] = {
            "available": True,
            "provider": "gnani-timbre",
            "cache_key": tts_res["cache_key"],
            "audio_url": f"/raksha/tts/{tts_res['cache_key']}",
            "cached": tts_res["cached"],
            "language": tts_res["language"],
            "voice": tts_res["voice"],
            "model": tts_res["model"],
        }
    except Exception as exc:
        logger.warning("raksha tts synthesis fallback: %s", type(exc).__name__)
        out["tts"] = {
            "available": False,
            "provider": "browser-speech-synthesis (fallback)",
            "fallback": "browser-speech-synthesis",
            "fallback_reason": f"timbre_error:{type(exc).__name__}",
            "language": bcp47_lang,
        }


def _render_page(path: Path) -> HTMLResponse:
    """Serves a static page with the fixed 112 notice filled in (static text: not spoken, not a link)."""
    page = path.read_text(encoding="utf-8").replace(
        NOTICE_PLACEHOLDER, html.escape(safety_guard.EMERGENCY_CALL_NOTICE)
    )
    return HTMLResponse(page, headers={"Cache-Control": "no-store"})


@router.get("", response_class=HTMLResponse, include_in_schema=False)
@router.get("/", response_class=HTMLResponse)
def call_screen():
    return _render_page(_UI_FILE)


@router.get("/assets/route_map.js", include_in_schema=False)
def route_map_asset():
    """Shared road-route map module (Leaflet + OSM tiles with SVG fallback)."""
    return Response(_ROUTE_MAP_JS.read_text(encoding="utf-8"), media_type="application/javascript",
                    headers={"Cache-Control": "no-store"})


@router.get("/responder", response_class=HTMLResponse)
def responder_screen():
    """Serves the dedicated Responder & Analytics Dashboard UI (Phase 4 & 5)."""
    if not _RESPONDER_UI_FILE.is_file():
        return _render_page(_UI_FILE)
    return _render_page(_RESPONDER_UI_FILE)


@router.get("/config")
def config():
    return {
        "simulation": True,
        "banner": "Simulation: not connected to real emergency services",
        "extensions": [{"extension": e, "name": n} for e, n in SERVICE_NAMES.items()],
        "supported_languages": ["en-IN", "hi-IN", "kn-IN"],
        "modes": list(MODES),
        "stt": speech.stt_status(),
        "tts": speech.tts_status(),
        "safety_wording": safety_wording_status(),
        "evon": llm_mod.evon_status(),
        "llm_fallback_enabled": llm_mod.default_client() is not None,
        "privacy": "Location and audio are used only during the live call and are not stored or logged.",
    }


@router.post("/call/start")
def start_call(req: StartRequest):
    hint = _normalize_hint(req.lang_hint)
    with _lock:
        _purge(time.time())
        if len(_sessions) >= MAX_SESSIONS:
            raise HTTPException(status_code=503, detail="Too many live simulated calls")
        s = CallSession(gps=req.gps.model_dump() if req.gps else None, gps_denied=req.gps_denied,
                        lang_hint=hint, mode=req.mode)
        _sessions[s.call_id] = s
    out = s.greeting()
    _log(out, "start")
    return out


@router.post("/call/{call_id}/location")
def update_location(call_id: str, req: LocationRequest):
    s = _get(call_id)
    try:
        with _lock:
            out = s.update_location(
                gps=req.gps.model_dump() if req.gps else None,
                denied=req.denied,
                manual_label=req.manual_label,
            )
            if req.refresh_facilities:
                s.refresh_nearby_facilities(
                    radius_km=req.radius_km,
                    overpass_post=_overpass_post,
                    osrm_get=_osrm_get,
                )
            incidents.check_duplicates(s, _sessions.values())
            out = s.output(out["next_utterance"])
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    return out


@router.post("/call/{call_id}/facilities")
def discover_call_facilities(call_id: str, req: Optional[FacilitySearchRequest] = None):
    """Discovers or refreshes real nearby hospitals, police stations, and fire stations (OpenStreetMap + OSRM)
    for the active session and stores them in session memory for both Caller and Responder dashboards.
    """
    s = _get(call_id)
    search_req = req or FacilitySearchRequest()
    with _lock:
        s.refresh_nearby_facilities(
            radius_km=search_req.radius_km,
            max_radius_km=search_req.max_radius_km,
            include_routes=search_req.include_routes,
            overpass_post=_overpass_post,
            osrm_get=_osrm_get,
            force=search_req.force,
        )
        out = s.output("")
    return out


@router.post("/call/{call_id}/route")
def route_to_facility(call_id: str, req: RouteRequest):
    """Informational road route (OSRM) from the caller to ONE verified real facility.

    Never routes to simulated demo stations; on OSRM failure only the clearly labelled straight-line
    distance is returned. No facility or emergency service is contacted.
    """
    if not (req.osm_id or req.category or req.role):
        raise HTTPException(status_code=400, detail="Provide osm_id, role (primary/operational/medical) or category.")
    s = _get(call_id)
    with _lock:
        try:
            s.select_route(osm_id=req.osm_id, category=req.category, role=req.role, osrm_get=_osrm_get)
        except LookupError as le:
            raise HTTPException(status_code=404, detail=str(le))
        except ValueError as ve:
            raise HTTPException(status_code=400, detail=str(ve))
        out = s.output("")
    return out


@router.get("/call/{call_id}/facilities")
def get_call_facilities(call_id: str):
    """Returns currently cached real nearby facilities for an active session without re-querying Overpass."""
    s = _get(call_id)
    with _lock:
        out = s.output("")
    return {
        "call_id": s.call_id,
        "incident_id": s.incident_id,
        "location": out["location"],
        "nearby_facilities": out["nearby_facilities"],
        "map": out["map"],
    }


@router.post("/call/{call_id}/turn")
def caller_turn(call_id: str, req: TurnRequest):
    s = _get(call_id)
    hint = _normalize_hint(req.lang_hint)
    with _lock:
        out = s.handle_turn(text=req.text, stt_confidence=req.stt_confidence, dtmf=req.dtmf,
                            whisper=req.whisper, lang_hint=hint, mode=req.mode)
        incidents.check_duplicates(s, _sessions.values())
        out = s.output(out["next_utterance"])
    if req.synthesize_tts and s.mode == "voice":
        _attach_tts(out)
    _log(out, "turn")
    return out


@router.post("/call/{call_id}/audio")
async def caller_audio_turn(
    call_id: str,
    request: Request,
    lang_hint: Optional[str] = Query(None, max_length=12),
    whisper: bool = Query(False),
    code_mixed: bool = Query(False),
    synthesize_tts: bool = Query(True),
):
    """End-to-end voice pipeline:
    Caller audio -> Prisma STT -> triage rules -> Evon fallback -> CallSession -> scripts.py -> Timbre TTS.
    Caller audio is processed strictly in memory and never persisted.
    """
    s = _get(call_id)
    raw_body = await request.body()
    content_type = request.headers.get("content-type", "")
    filename = request.headers.get("x-audio-filename", "caller.wav")

    try:
        audio_bytes, extracted_name = speech.extract_audio_payload(
            raw_body, content_type_header=content_type, default_filename=filename
        )
        # Validate format, size, and duration in memory before calling STT
        speech.validate_and_prepare_audio(audio_bytes, filename=extracted_name)
    except speech.AudioValidationError as ave:
        raise HTTPException(status_code=400, detail=str(ave))

    # Determine STT language (caller hint or active session language; supports en-IN, hi-IN, kn-IN equally)
    short_hint = _normalize_hint(lang_hint)
    target_short = short_hint if short_hint in SUPPORTED else s.lang
    stt_lang = speech.STT_LANGS.get(target_short, "en-IN")

    gate = _live_gate("stt")
    if gate:
        raise HTTPException(
            status_code=503,
            detail=f"Gnani Prisma STT is not active ({gate}). No API call was made. "
                   "Use browser speech recognition or Text Mode.",
        )
    try:
        stt_res = _get_stt().transcribe(
            audio=audio_bytes,
            lang=stt_lang,
            code_mixed=code_mixed,
            filename=extracted_name,
        )
    except speech.AudioValidationError as ave:
        raise HTTPException(status_code=400, detail=str(ave))
    except (TimeoutError, ConnectionError, PermissionError, RuntimeError, ValueError, KeyError) as exc:
        logger.warning("raksha prisma stt error: %s", type(exc).__name__)
        raise HTTPException(status_code=502, detail=f"STT transcription failed: {type(exc).__name__}")
    finally:
        # Explicitly drop reference to caller audio bytes
        del audio_bytes

    transcript = stt_res.get("text", "")
    confidence = float(stt_res.get("confidence", 1.0))

    with _lock:
        out = s.handle_turn(
            text=transcript,
            stt_confidence=confidence,
            whisper=whisper,
            lang_hint=short_hint,
            mode="voice",
        )
        incidents.check_duplicates(s, _sessions.values())
        out = s.output(out["next_utterance"])

    out["stt"] = {
        "transcript": transcript,
        "confidence": confidence,
        "language": stt_res.get("language", stt_lang),
        "model": stt_res.get("model", speech.DEFAULT_STT_MODEL),
    }

    if synthesize_tts:
        _attach_tts(out)

    _log(out, "audio_turn")
    return out


@router.post("/tts")
def synthesize_tts_endpoint(req: TTSRequest):
    """Synthesizes scripted response text into WAV audio via Gnani Timbre v2.5 (with SHA-256 caching)."""
    # Checked before the live gate, in this order. The 112 notice is display-only and never exempt.
    refusal = speech_refusal(req.text)
    if refusal == "safety_guard":
        raise HTTPException(
            status_code=400,
            detail="Text rejected by the safety guard: emergency numbers, tel: links and dispatch wording are never spoken. No API call was made.",
        )
    if refusal == "not_approved_script":
        raise HTTPException(
            status_code=400,
            detail="Text rejected: only approved script lines can be spoken. No API call was made.",
        )
    gate = _live_gate("tts")
    if gate:
        raise HTTPException(
            status_code=503,
            detail=f"Gnani Timbre TTS is not active ({gate}). No API call was made.",
        )
    try:
        res = _get_tts().synthesize_with_metadata(
            text=req.text,
            lang=req.language,
            voice=req.voice,
            model=req.model,
            speed=req.speed,
            sample_rate=req.sample_rate,
        )
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except (TimeoutError, ConnectionError, PermissionError, RuntimeError) as exc:
        logger.warning("raksha timbre tts error: %s", type(exc).__name__)
        raise HTTPException(status_code=502, detail=f"TTS synthesis failed: {type(exc).__name__}")

    audio_bytes = res["audio_bytes"]
    return Response(
        content=audio_bytes,
        media_type="audio/wav",
        headers={
            "X-TTS-Cache": "HIT" if res["cached"] else "MISS",
            "X-TTS-Cache-Key": res["cache_key"],
            "Cache-Control": "no-store",
        },
    )


@router.get("/tts/{cache_key}")
def get_cached_tts_audio(cache_key: str):
    """Serves cached Timbre v2.5 WAV audio for browser playback."""
    clean_key = cache_key.strip().removesuffix(".wav")
    audio_bytes = speech.get_tts_cache().get(clean_key)
    if audio_bytes is None:
        raise HTTPException(status_code=404, detail="Cached TTS audio not found")
    return Response(
        content=audio_bytes,
        media_type="audio/wav",
        headers={"X-TTS-Cache": "HIT", "X-TTS-Cache-Key": clean_key, "Cache-Control": "no-store"},
    )


@router.post("/call/{call_id}/end")
def end_call(call_id: str, req: EndRequest):
    """Ended by the caller, a human dispatcher, or a network drop. Raksha never hangs up first."""
    s = _get(call_id)
    with _lock:
        out = s.end(req.reason)
        _analytics.record_completed(s)
        if req.reason == "dropped":
            _callbacks[call_id] = s.callback_record()
        _sessions.pop(call_id, None)
    _log(out, f"end:{req.reason}")
    out["callback"] = _callbacks.get(call_id)
    return out


@router.get("/callbacks")
def callbacks():
    """Dropped calls awaiting a dispatcher callback (in memory, expire after 30 min)."""
    with _lock:
        _purge(time.time())
        return {"callbacks": sorted(_callbacks.values(), key=lambda r: r["dropped_at"], reverse=True)}


# ---------------------------------------------------------------------------
# Phase 3, 4 & 5: Incident Management, Responder Dashboard, Analytics & Evaluation
# ---------------------------------------------------------------------------

@router.get("/incidents")
def list_incidents():
    """Lists all simultaneous active incidents for the Responder Dashboard (Phase 3 & 4)."""
    with _lock:
        _purge(time.time())
        active = list(_sessions.values())
        for s in active:
            incidents.check_duplicates(s, active)
        records = []
        for s in active:
            out = s.output("")
            rec = s.incident_record(out["location"], include_responder_coords=True)
            rec["map"] = out["map"]
            rec["flags"] = out["flags"]
            records.append(rec)
    records.sort(key=lambda r: (RISK.index(r["severity"]) if r["severity"] in RISK else 0, r["updated_at"]), reverse=True)
    return {
        "simulation": True,
        "banner": "Simulation: not connected to real emergency services",
        "count": len(records),
        "incidents": records,
    }


@router.get("/incidents/{call_id}")
def get_incident(call_id: str):
    """Returns full structured incident record, timeline, and map for a single live incident."""
    s = _get(call_id)
    with _lock:
        incidents.check_duplicates(s, _sessions.values())
        out = s.output("")
        rec = s.incident_record(out["location"], include_responder_coords=True)
        rec["map"] = out["map"]
        rec["flags"] = out["flags"]
    return rec


@router.post("/incidents/{call_id}/takeover")
def incident_takeover(call_id: str, req: TakeoverRequest):
    """Activates human responder takeover (Requirement 23)."""
    s = _get(call_id)
    with _lock:
        out = s.trigger_human_takeover(responder=req.responder, notes=req.notes)
    _log(out, "human_takeover")
    return out


@router.post("/incidents/{call_id}/department")
def update_department_status(call_id: str, req: DepartmentStatusRequest):
    """Simulated department acknowledgement and status updates (Requirement 24 & 25)."""
    s = _get(call_id)
    try:
        with _lock:
            out = s.acknowledge_department(
                extension=req.extension,
                status=req.status,
                responder=req.responder,
            )
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    _log(out, f"dept_status:{req.extension}")
    return out


@router.post("/incidents/{call_id}/review")
def review_incident(call_id: str, req: ResponderReviewRequest):
    """Allows a human responder to review and correct AI-generated incident details (Requirement 26)."""
    s = _get(call_id)
    with _lock:
        out = s.apply_responder_review(
            category=req.category,
            severity=req.severity,
            location_label=req.location_label,
            notes=req.notes,
            status=req.status,
        )
    _log(out, "responder_review")
    return out


@router.get("/incidents/{call_id}/report")
def export_incident_report(call_id: str, format: str = Query("markdown", pattern=r"^(markdown|json)$")):
    """Exports a structured incident handover report in Markdown or JSON (Requirement 30)."""
    s = _get(call_id)
    with _lock:
        incidents.check_duplicates(s, _sessions.values())
        report = incidents.format_handover_report(s, fmt=format)
    if format.lower() == "json":
        return report
    return Response(
        content=report,
        media_type="text/markdown; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="raksha_handover_{s.incident_id}.md"',
            "Cache-Control": "no-store",
        },
    )


@router.get("/analytics")
def get_analytics():
    """Returns real, measured session analytics across active and completed sessions (Requirement 28 & 29)."""
    with _lock:
        _purge(time.time())
        return _analytics.compute(_sessions.values())


@router.get("/evaluation")
def get_evaluation_report():
    """Runs and returns the measured language-specific and category-specific evaluation report (Requirement 31 & 32)."""
    return incidents.run_evaluation_suite()
