"""Gnani Prisma v2.5 (STT) and Timbre v2.5 (TTS, voice "Kavin") integration for Raksha.

Supports English (en-IN), Hindi (hi-IN), and Kannada (kn-IN) equally, including
code-mixed speech where supported by the Gnani Vachana REST API.

Safety & Privacy Guarantees:
- Caller audio is validated and resampled strictly in memory (io.BytesIO) and is NEVER
  persisted to disk or logged (principle 9).
- API keys are loaded only from environment variables / .env and are NEVER printed,
  logged, or exposed in exceptions or responses.
- TTS only synthesizes deterministic scripted lines from scripts.py; cached by SHA-256
  key in memory so repeated prompts do not consume extra credits.
"""
from __future__ import annotations

import hashlib
import io
import json
import logging
import os
import struct
import uuid
import wave
from email.parser import BytesParser
from email.policy import default as email_default_policy
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Tuple, Union

import requests

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover
    def load_dotenv(*args: Any, **kwargs: Any) -> bool:
        return False

logger = logging.getLogger("raksha.speech")

# Official Gnani Vachana REST API Endpoints
DEFAULT_STT_ENDPOINT = "https://api.vachana.ai/stt/v3"
DEFAULT_TTS_ENDPOINT = "https://api.vachana.ai/api/v1/tts/inference"

DEFAULT_STT_MODEL = "prisma-v2.5"
DEFAULT_TTS_MODEL = "timbre-v2.5"
DEFAULT_TTS_VOICE = "Kavin"
DEFAULT_TTS_SPEED = 1.0
DEFAULT_SAMPLE_RATE = 16000

# Equal multilingual support across English, Hindi, and Kannada
STT_LANGS: Dict[str, str] = {
    "en": "en-IN",
    "hi": "hi-IN",
    "kn": "kn-IN",
}

LANGUAGE_ALIASES: Dict[str, str] = {
    "en": "en-IN",
    "en-in": "en-IN",
    "hi": "hi-IN",
    "hi-in": "hi-IN",
    "kn": "kn-IN",
    "kn-in": "kn-IN",
    "auto": "auto",
}

SUPPORTED_BCP47_LANGS = {"en-IN", "hi-IN", "kn-IN"}
SUPPORTED_TTS_LANGS = {"en-IN", "hi-IN", "kn-IN", "auto"}

SUPPORTED_STT_FORMATS = {"auto", "transcribe", "verbatim", "codemix", "transliterate"}
SUPPORTED_AUDIO_EXTENSIONS = {".wav", ".mp3", ".ogg", ".flac", ".aac", ".m4a"}
MIME_TYPE_MAP: Dict[str, str] = {
    ".wav": "audio/wav",
    ".mp3": "audio/mpeg",
    ".ogg": "audio/ogg",
    ".flac": "audio/flac",
    ".aac": "audio/aac",
    ".m4a": "audio/mp4",
}

SUPPORTED_STT_MODELS = {"prisma-v2.5", "prisma-v3.0"}
STT_MODEL_ALIASES: Dict[str, str] = {
    "prisma-2.5": "prisma-v2.5",
    "prisma-v2.5": "prisma-v2.5",
    "prisma-3.0": "prisma-v3.0",
    "prisma-v3.0": "prisma-v3.0",
}

SUPPORTED_TTS_MODELS = {"timbre-v2.5", "timbre-v3.0", "timbre-v2.0"}
TTS_MODEL_ALIASES: Dict[str, str] = {
    "timbre-2.5": "timbre-v2.5",
    "timbre-v2.5": "timbre-v2.5",
    "timbre-3.0": "timbre-v3.0",
    "timbre-v3.0": "timbre-v3.0",
    "timbre-2.0": "timbre-v2.0",
    "timbre-v2.0": "timbre-v2.0",
}

TIMBRE_V25_VOICES = {
    "Kavin", "Saanvi",
    "Nalini", "Bhavna", "Yashvi", "Urmila", "Jwala", "Chitra", "Ambuja",
    "Deepak", "Roopesh", "Vikrant", "Hemraj", "Jalaj", "Omkar",
    "Kaveri", "Trupti", "Devika", "Pranav", "Shlok", "Girish",
    "Poorvi",
}
TIMBRE_V20_VOICES = {"Pranav", "Kaveri", "Shubhra", "Deepak"}

SUPPORTED_SAMPLE_RATES = {8000, 16000, 22050, 24000, 44100, 48000}
MIN_TTS_SPEED = 0.85
MAX_TTS_SPEED = 1.15

MAX_AUDIO_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB
MAX_AUDIO_DURATION_SECONDS = 30.0        # Recommended REST limit (up to 60s hard ceiling)

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_OUTER_ROOT = _PROJECT_ROOT.parent


class AudioValidationError(ValueError):
    """Raised when caller audio fails format, size, or duration validation."""

    def __init__(self, message: str, error_code: str = "INVALID_AUDIO"):
        super().__init__(message)
        self.error_code = error_code


def _load_dotenv_files() -> None:
    """Loads .env files from project root or parent directory without overwriting existing env vars."""
    for candidate in (_PROJECT_ROOT / ".env", _OUTER_ROOT / ".env"):
        if candidate.is_file():
            load_dotenv(dotenv_path=candidate, override=False)
            # Pure-Python fallback in case python-dotenv is not active
            try:
                for raw_line in candidate.read_text(encoding="utf-8").splitlines():
                    line = raw_line.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    k, v = line.split("=", 1)
                    k = k.strip()
                    v = v.strip().strip('"').strip("'")
                    if k and k not in os.environ:
                        os.environ[k] = v
            except Exception:
                pass


def has_api_key(specific_var: Optional[str] = None) -> bool:
    """Checks whether a Gnani API key is available without raising or exposing the key."""
    try:
        return bool(get_api_key(specific_var=specific_var))
    except ValueError:
        return False


def get_api_key(specific_var: Optional[str] = None) -> str:
    """Securely retrieves the Gnani API key from environment variables / .env only.

    Never logs, prints, or includes the key value in any exception message.
    """
    _load_dotenv_files()

    # If GNANI_API_KEY was explicitly set to empty string in os.environ (e.g. in tests), fail immediately
    if "GNANI_API_KEY" in os.environ and not os.environ["GNANI_API_KEY"].strip():
        if not (specific_var and os.environ.get(specific_var, "").strip()):
            raise ValueError("GNANI_API_KEY is empty. Please configure GNANI_API_KEY in your .env file.")

    candidates = []
    if specific_var:
        candidates.append(specific_var)
    candidates.extend(["GNANI_API_KEY", "GNANI_PRISMA_API_KEY", "GNANI_TIMBRE_API_KEY"])

    for var_name in candidates:
        val = os.getenv(var_name)
        if val and val.strip():
            return val.strip()

    raise ValueError(
        "GNANI_API_KEY is not set. Please configure GNANI_API_KEY in your .env file."
    )


def normalize_language(lang: Optional[str], default: str = "en-IN") -> str:
    """Normalizes language code ('en', 'hi', 'kn', 'en-IN', 'hi-IN', 'kn-IN') to BCP-47."""
    if not lang or not str(lang).strip():
        return default
    cleaned = str(lang).strip()
    mapped = LANGUAGE_ALIASES.get(cleaned.lower(), cleaned)
    if mapped not in SUPPORTED_TTS_LANGS:
        raise ValueError(
            f"Unsupported language '{lang}'. Supported languages: en-IN, hi-IN, kn-IN"
        )
    return mapped


def normalize_stt_model(model: Optional[str]) -> str:
    """Normalizes Prisma STT model identifier (supports prisma-v2.5 and prisma-v3.0)."""
    if not model or not str(model).strip():
        return DEFAULT_STT_MODEL
    cleaned = str(model).strip()
    return STT_MODEL_ALIASES.get(cleaned.lower(), cleaned)


def normalize_tts_model(model: Optional[str]) -> str:
    """Normalizes Timbre TTS model identifier (supports timbre-v2.5 and timbre-v3.0)."""
    if not model or not str(model).strip():
        return DEFAULT_TTS_MODEL
    cleaned = str(model).strip()
    return TTS_MODEL_ALIASES.get(cleaned.lower(), cleaned)


def live_speech_enabled() -> bool:
    """Returns True only when live Gnani STT/TTS network requests are explicitly enabled."""
    _load_dotenv_files()
    val = (os.getenv("RAKSHA_LIVE_SPEECH") or "").strip().lower()
    return val in {"1", "true", "yes", "on"}


def api_key_source(specific_var: Optional[str] = None) -> Optional[str]:
    """Names WHERE the Gnani key would be read from (never the value): 'env:<VAR>' or None.

    Mirrors the lookup order of get_api_key().
    """
    _load_dotenv_files()
    if "GNANI_API_KEY" in os.environ and not os.environ["GNANI_API_KEY"].strip():
        if not (specific_var and os.environ.get(specific_var, "").strip()):
            return None
    for var_name in ([specific_var] if specific_var else []) + ["GNANI_API_KEY", "GNANI_PRISMA_API_KEY", "GNANI_TIMBRE_API_KEY"]:
        if (os.getenv(var_name) or "").strip():
            return f"env:{var_name}"
    return None


def _fallback_reason(configured: bool, live: bool) -> Optional[str]:
    if not configured:
        return "api_key_missing"
    if not live:
        return "live_speech_disabled (set RAKSHA_LIVE_SPEECH=1 and restart the server)"
    return None


def stt_status() -> dict:
    """Returns Prisma v2.5 STT integration and configuration status (never exposes keys)."""
    _load_dotenv_files()
    endpoint = os.getenv("GNANI_PRISMA_URL", DEFAULT_STT_ENDPOINT)
    model = os.getenv("GNANI_PRISMA_MODEL", DEFAULT_STT_MODEL)
    key_ready = has_api_key("GNANI_PRISMA_API_KEY")
    live = live_speech_enabled()
    configured = bool(endpoint and key_ready)
    return {
        "provider": "gnani-prisma" if configured else "browser-web-speech",
        # What is ACTUALLY used for recognition right now (UI must display this, not "provider").
        "active_provider": "gnani-prisma" if (configured and live) else "browser-web-speech (fallback)",
        "fallback_reason": _fallback_reason(configured, live),
        "key_source": api_key_source("GNANI_PRISMA_API_KEY"),
        "model": model,
        "endpoint": endpoint,
        "languages": ["en-IN", "hi-IN", "kn-IN"],
        "code_mixed_supported": True,
        "prisma_configured": configured,
        "live_enabled": live,
        "note": (
            "Gnani Prisma v2.5 ready (live mode active)."
            if (configured and live)
            else "Gnani Prisma v2.5 wired (live calls gated by RAKSHA_LIVE_SPEECH; browser STT active)."
            if configured
            else "GNANI_API_KEY not configured; using browser STT fallback."
        ),
    }


def tts_status() -> dict:
    """Returns Timbre v2.5 TTS integration and configuration status (never exposes keys)."""
    _load_dotenv_files()
    endpoint = os.getenv("GNANI_TIMBRE_URL", DEFAULT_TTS_ENDPOINT)
    model = normalize_tts_model(os.getenv("GNANI_TIMBRE_MODEL", DEFAULT_TTS_MODEL))
    voice = os.getenv("GNANI_TIMBRE_VOICE", DEFAULT_TTS_VOICE)
    key_ready = has_api_key("GNANI_TIMBRE_API_KEY")
    live = live_speech_enabled()
    configured = bool(endpoint and key_ready)
    return {
        "provider": "gnani-timbre" if configured else "browser-speech-synthesis",
        # What is ACTUALLY used for spoken replies right now (UI must display this, not "provider").
        "active_provider": "gnani-timbre" if (configured and live) else "browser-speech-synthesis (fallback)",
        "fallback_reason": _fallback_reason(configured, live),
        "key_source": api_key_source("GNANI_TIMBRE_API_KEY"),
        "endpoint": endpoint,
        "voice_in_local_catalog": voice in (TIMBRE_V25_VOICES if model in ("timbre-v2.5", "timbre-v3.0") else TIMBRE_V20_VOICES),
        "model": model,
        "voice": voice,
        "speed": float(os.getenv("GNANI_TIMBRE_SPEED", str(DEFAULT_TTS_SPEED))),
        "languages": ["en-IN", "hi-IN", "kn-IN"],
        "output_format": "audio/wav",
        "timbre_configured": configured,
        "live_enabled": live,
        "note": (
            f"Gnani Timbre v2.5 (voice {voice}) ready (live mode active)."
            if (configured and live)
            else f"Gnani Timbre v2.5 (voice {voice}) wired (live calls gated by RAKSHA_LIVE_SPEECH; browser voice active)."
            if configured
            else "GNANI_API_KEY not configured; using browser voice fallback."
        ),
    }


# ---------------------------------------------------------------------------
# Audio Extraction, Validation & In-Memory Resampling (Zero Disk Persistence)
# ---------------------------------------------------------------------------

def extract_audio_payload(
    body_bytes: bytes,
    content_type_header: Optional[str] = None,
    default_filename: str = "caller.wav",
    max_bytes: int = MAX_AUDIO_SIZE_BYTES,
) -> Tuple[bytes, str]:
    """Extracts audio bytes and filename from multipart/form-data or raw binary upload."""
    if not body_bytes:
        raise AudioValidationError("Audio payload is empty (0 bytes).", error_code="EMPTY_AUDIO")

    if len(body_bytes) > max_bytes:
        raise AudioValidationError(
            f"Audio payload size ({len(body_bytes)} bytes) exceeds limit of {max_bytes} bytes.",
            error_code="AUDIO_TOO_LARGE",
        )

    content_type = (content_type_header or "").strip()
    is_multipart = "multipart/form-data" in content_type.lower() or body_bytes.startswith(b"--")

    if not is_multipart:
        return body_bytes, default_filename

    boundary = None
    if "boundary=" in content_type.lower():
        for part in content_type.split(";"):
            part = part.strip()
            if part.lower().startswith("boundary="):
                boundary = part.split("=", 1)[1].strip().strip('"').strip("'")
                break

    if not boundary:
        first_line = body_bytes.split(b"\r\n")[0]
        if first_line.startswith(b"--"):
            raw_b = first_line[2:].decode("latin1", errors="replace").strip()
            if raw_b and not raw_b.endswith("--"):
                boundary = raw_b

    if not boundary:
        raise AudioValidationError("Multipart request missing boundary.", error_code="MALFORMED_MULTIPART")

    mime_header = (
        f'MIME-Version: 1.0\r\nContent-Type: multipart/form-data; boundary="{boundary}"\r\n\r\n'
    ).encode("latin1")
    try:
        msg = BytesParser(policy=email_default_policy).parsebytes(mime_header + body_bytes)
    except Exception as exc:
        raise AudioValidationError(
            f"Failed to parse multipart body: {type(exc).__name__}",
            error_code="MALFORMED_MULTIPART",
        )

    if not msg.is_multipart():
        raise AudioValidationError("Invalid multipart structure.", error_code="MALFORMED_MULTIPART")

    for part in msg.iter_parts():
        part_name = part.get_param("name", header="content-disposition")
        if part_name in ("audio", "audio_file", "file"):
            payload = part.get_payload(decode=True)
            if payload is not None:
                if len(payload) == 0:
                    raise AudioValidationError("Uploaded audio field is empty.", error_code="EMPTY_AUDIO")
                return payload, part.get_filename() or default_filename

    raise AudioValidationError(
        "Multipart form missing 'audio' or 'audio_file' field.",
        error_code="MISSING_AUDIO_FIELD",
    )


def validate_and_prepare_audio(
    audio: Union[bytes, bytearray, io.BytesIO, Path, str],
    filename: str = "caller.wav",
    max_size_bytes: int = MAX_AUDIO_SIZE_BYTES,
    max_duration_seconds: float = MAX_AUDIO_DURATION_SECONDS,
) -> Dict[str, Any]:
    """Validates audio format, size, and duration, and resamples WAV in-memory to 16kHz mono PCM.

    Never writes caller audio to disk.
    """
    if isinstance(audio, (Path, str)):
        path = Path(audio)
        if not path.exists() or not path.is_file():
            raise FileNotFoundError(f"Audio file not found: {path}")
        filename = path.name
        raw_bytes = path.read_bytes()
    elif isinstance(audio, io.BytesIO):
        raw_bytes = audio.getvalue()
    elif isinstance(audio, (bytes, bytearray)):
        raw_bytes = bytes(audio)
    else:
        raise AudioValidationError(
            f"Unsupported audio input type: {type(audio).__name__}",
            error_code="INVALID_AUDIO_TYPE",
        )

    if not raw_bytes:
        raise AudioValidationError("Audio payload is empty (0 bytes).", error_code="EMPTY_AUDIO")

    if len(raw_bytes) > max_size_bytes:
        raise AudioValidationError(
            f"Audio size ({len(raw_bytes)} bytes) exceeds maximum allowed ({max_size_bytes} bytes).",
            error_code="AUDIO_TOO_LARGE",
        )

    suffix = Path(filename).suffix.lower() or ".wav"
    if suffix not in SUPPORTED_AUDIO_EXTENSIONS:
        raise AudioValidationError(
            f"Unsupported audio format '{suffix}'. Supported: {', '.join(sorted(SUPPORTED_AUDIO_EXTENSIONS))}",
            error_code="UNSUPPORTED_FORMAT",
        )

    mime_type = MIME_TYPE_MAP.get(suffix, "audio/wav")

    # WAV validation and optional in-memory resampling to 16kHz mono 16-bit PCM
    if suffix == ".wav" or raw_bytes[:4] == b"RIFF":
        if len(raw_bytes) < 44 or raw_bytes[:4] != b"RIFF" or raw_bytes[8:12] != b"WAVE":
            raise AudioValidationError(
                "Invalid WAV audio: missing RIFF/WAVE header.",
                error_code="INVALID_WAV_HEADER",
            )
        try:
            with wave.open(io.BytesIO(raw_bytes), "rb") as wf:
                channels = wf.getnchannels()
                sampwidth = wf.getsampwidth()
                framerate = wf.getframerate()
                nframes = wf.getnframes()
                frames = wf.readframes(nframes)
        except Exception as exc:
            raise AudioValidationError(
                f"Corrupted WAV structure: {type(exc).__name__}",
                error_code="CORRUPTED_WAV",
            )

        if framerate <= 0 or channels <= 0 or sampwidth not in (1, 2, 4):
            raise AudioValidationError("Invalid WAV audio parameters.", error_code="INVALID_WAV_PARAMS")

        actual_frames = len(frames) // (channels * sampwidth) if (channels * sampwidth) > 0 else 0
        frame_count = min(nframes, actual_frames) if actual_frames > 0 else nframes
        if frame_count <= 0:
            raise AudioValidationError("WAV audio contains zero audio frames.", error_code="EMPTY_AUDIO_FRAMES")

        duration_s = frame_count / float(framerate)
        if duration_s > max_duration_seconds:
            raise AudioValidationError(
                f"Audio duration ({duration_s:.2f}s) exceeds maximum allowed ({max_duration_seconds:.1f}s).",
                error_code="AUDIO_TOO_LONG",
            )

        prepared_bytes = raw_bytes
        was_resampled = False
        upload_name = filename if filename.lower().endswith(".wav") else f"{Path(filename).stem}.wav"

        # Resample 16-bit PCM WAV to 16kHz mono in memory if needed
        if sampwidth == 2 and (framerate != DEFAULT_SAMPLE_RATE or channels != 1):
            try:
                total_samples = frame_count * channels
                raw_samples = struct.unpack(f"<{total_samples}h", frames[: total_samples * 2])
                if channels > 1:
                    mono = [
                        sum(raw_samples[i * channels : (i + 1) * channels]) // channels
                        for i in range(frame_count)
                    ]
                else:
                    mono = list(raw_samples)

                target_rate = DEFAULT_SAMPLE_RATE
                if framerate == target_rate:
                    out_samples = mono
                elif framerate % target_rate == 0:
                    step = framerate // target_rate
                    out_samples = mono[::step]
                else:
                    target_len = max(1, int(frame_count * target_rate / framerate))
                    out_samples = []
                    for i in range(target_len):
                        src_idx = i * framerate / target_rate
                        idx0 = int(src_idx)
                        idx1 = min(idx0 + 1, frame_count - 1)
                        frac = src_idx - idx0
                        val = int(mono[idx0] * (1.0 - frac) + mono[idx1] * frac)
                        out_samples.append(max(-32768, min(32767, val)))

                buf = io.BytesIO()
                with wave.open(buf, "wb") as out_wf:
                    out_wf.setnchannels(1)
                    out_wf.setsampwidth(2)
                    out_wf.setframerate(target_rate)
                    out_wf.writeframes(struct.pack(f"<{len(out_samples)}h", *out_samples))
                prepared_bytes = buf.getvalue()
                was_resampled = True
                upload_name = f"{Path(filename).stem}_16k.wav"
            except Exception:
                prepared_bytes = raw_bytes

        return {
            "audio_bytes": prepared_bytes,
            "filename": upload_name,
            "mime_type": "audio/wav",
            "duration_seconds": round(duration_s, 3),
            "sample_rate": DEFAULT_SAMPLE_RATE if was_resampled else framerate,
            "channels": 1 if was_resampled else channels,
            "was_resampled": was_resampled,
        }

    return {
        "audio_bytes": raw_bytes,
        "filename": filename,
        "mime_type": mime_type,
        "duration_seconds": None,
        "sample_rate": None,
        "channels": None,
        "was_resampled": False,
    }


def extract_transcript_and_confidence(result: Dict[str, Any]) -> Tuple[str, float]:
    """Extracts transcript string and confidence score (0..1) from Gnani STT response JSON."""
    if not isinstance(result, dict):
        raise ValueError("Unexpected STT response: expected JSON object.")

    transcript: Optional[str] = None
    if isinstance(result.get("transcript"), str):
        transcript = result["transcript"]
    elif isinstance(result.get("text"), str):
        transcript = result["text"]
    elif isinstance(result.get("data"), dict):
        data_obj = result["data"]
        if isinstance(data_obj.get("transcript"), str):
            transcript = data_obj["transcript"]
        elif isinstance(data_obj.get("text"), str):
            transcript = data_obj["text"]

    if transcript is None:
        raise KeyError("Gnani STT response does not contain a recognizable 'transcript' field.")

    raw_conf = result.get("confidence", result.get("stt_confidence"))
    if raw_conf is None and isinstance(result.get("data"), dict):
        raw_conf = result["data"].get("confidence", result["data"].get("stt_confidence"))

    if raw_conf is None:
        confidence = 1.0
    else:
        try:
            confidence = float(raw_conf)
            if confidence > 1.0 and confidence <= 100.0:
                confidence = confidence / 100.0
            confidence = max(0.0, min(1.0, confidence))
        except (TypeError, ValueError):
            confidence = 1.0

    return transcript.strip(), confidence


# ---------------------------------------------------------------------------
# MODEL 1: GNANI PRISMA V2.5 (STT)
# ---------------------------------------------------------------------------

class PrismaSTT:
    """Gnani Prisma v2.5 Speech-to-Text client using official Vachana STT REST API.

    Supports English (en-IN), Hindi (hi-IN), Kannada (kn-IN), and code-mixed speech.
    Never persists caller audio to disk and never exposes API credentials.
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        endpoint: Optional[str] = None,
        model: Optional[str] = None,
        timeout: float = 30.0,
        max_duration_seconds: float = MAX_AUDIO_DURATION_SECONDS,
        http_post: Optional[Callable[..., Any]] = None,
    ):
        _load_dotenv_files()
        self._explicit_api_key = api_key
        self.endpoint = endpoint or os.getenv("GNANI_PRISMA_URL", DEFAULT_STT_ENDPOINT)
        self.model = normalize_stt_model(model or os.getenv("GNANI_PRISMA_MODEL", DEFAULT_STT_MODEL))
        self.timeout = float(timeout)
        self.max_duration_seconds = float(max_duration_seconds)
        self._http_post = http_post

    def _resolve_api_key(self) -> str:
        if self._explicit_api_key is not None:
            if not self._explicit_api_key.strip():
                raise ValueError("Provided Gnani Prisma API key is empty.")
            return self._explicit_api_key.strip()
        return get_api_key(specific_var="GNANI_PRISMA_API_KEY")

    def transcribe(
        self,
        audio: Union[bytes, bytearray, io.BytesIO, Path, str],
        lang: str = "en-IN",
        output_format: str = "auto",
        code_mixed: bool = False,
        filename: str = "caller.wav",
        dry_run: bool = False,
    ) -> Dict[str, Any]:
        """Transcribes caller audio via Gnani Prisma v2.5 REST API.

        Returns:
            {"text": str, "transcript": str, "confidence": float, "language": str,
             "model": str, "request_id": str, "format": str, "duration_seconds": float | None}
        """
        norm_lang = normalize_language(lang, default="en-IN")
        if norm_lang == "auto":
            norm_lang = "en-IN"

        if output_format not in SUPPORTED_STT_FORMATS:
            raise ValueError(
                f"Unsupported STT output_format '{output_format}'. Choose from: {sorted(SUPPORTED_STT_FORMATS)}"
            )

        if code_mixed or output_format == "codemix":
            resolved_format = "codemix"
        elif output_format == "auto":
            # Official Vachana STT specification: ITN 'transcribe' for en-IN and hi-IN, 'verbatim' for kn-IN
            resolved_format = "transcribe" if norm_lang in {"en-IN", "hi-IN"} else "verbatim"
        else:
            resolved_format = output_format

        prepared = validate_and_prepare_audio(
            audio=audio,
            filename=filename,
            max_duration_seconds=self.max_duration_seconds,
        )
        api_key = self._resolve_api_key()

        if dry_run:
            return {
                "dry_run": True,
                "text": "",
                "transcript": "",
                "confidence": 1.0,
                "language": norm_lang,
                "model": self.model,
                "format": resolved_format,
                "duration_seconds": prepared["duration_seconds"],
                "mime_type": prepared["mime_type"],
                "endpoint": self.endpoint,
            }

        request_id = f"req_{uuid.uuid4().hex[:12]}"
        headers = {
            "X-API-Key-ID": api_key,
            "X-API-Request-ID": request_id,
        }
        data = {
            "language_code": norm_lang,
            "format": resolved_format,
            "model": self.model,
        }

        stream = io.BytesIO(prepared["audio_bytes"])
        post_fn = self._http_post or requests.post

        try:
            files = {
                "audio_file": (prepared["filename"], stream, prepared["mime_type"]),
            }
            response = post_fn(
                self.endpoint,
                headers=headers,
                data=data,
                files=files,
                timeout=self.timeout,
            )
        except requests.exceptions.Timeout:
            raise TimeoutError(
                f"Gnani Prisma STT request timed out after {self.timeout}s."
            )
        except requests.exceptions.ConnectionError:
            raise ConnectionError("Failed to connect to Gnani Prisma STT endpoint.")
        except requests.exceptions.RequestException as exc:
            raise RuntimeError(f"Network error during Gnani Prisma STT request: {type(exc).__name__}")
        finally:
            stream.close()

        try:
            resp_json = response.json()
        except Exception:
            resp_json = None

        if response.status_code != 200:
            self._raise_http_error(response, resp_json, service_name="Gnani Prisma STT")

        if not isinstance(resp_json, dict):
            raise ValueError("Gnani Prisma STT returned a non-JSON response.")

        transcript, confidence = extract_transcript_and_confidence(resp_json)
        returned_lang = resp_json.get("language_code") or resp_json.get("language") or norm_lang
        try:
            returned_lang = normalize_language(str(returned_lang), default=norm_lang)
        except ValueError:
            returned_lang = norm_lang

        return {
            "text": transcript,
            "transcript": transcript,
            "confidence": confidence,
            "language": returned_lang,
            "model": resp_json.get("model", self.model),
            "request_id": resp_json.get("request_id", request_id),
            "format": resolved_format,
            "duration_seconds": prepared["duration_seconds"],
            "was_resampled": prepared["was_resampled"],
        }

    @staticmethod
    def _raise_http_error(response: Any, resp_json: Any, service_name: str) -> None:
        headers = getattr(response, "headers", {}) or {}
        text_body = getattr(response, "text", "") or ""
        is_cloudflare = "cloudflare" in str(headers.get("server", "")).lower() or (
            "Attention Required! | Cloudflare" in text_body
        )
        if is_cloudflare:
            raise RuntimeError(f"{service_name} request blocked by Cloudflare WAF (HTTP {response.status_code}).")

        detail = "Unknown error"
        if isinstance(resp_json, dict):
            err_obj = resp_json.get("error")
            if isinstance(err_obj, dict) and "message" in err_obj:
                detail = str(err_obj["message"])
            elif "message" in resp_json:
                detail = str(resp_json["message"])
            elif "detail" in resp_json:
                detail = str(resp_json["detail"])
        elif text_body:
            detail = text_body.strip()[:160]

        if response.status_code == 401:
            raise PermissionError(f"HTTP 401 Unauthorized from {service_name}: invalid or inactive API key.")
        if response.status_code == 403:
            raise PermissionError(f"HTTP 403 Forbidden from {service_name}: access denied or insufficient credits.")
        if response.status_code == 429:
            raise RuntimeError(f"HTTP 429 Rate Limit Exceeded from {service_name}: {detail}")
        raise RuntimeError(f"{service_name} returned HTTP {response.status_code}: {detail}")


# ---------------------------------------------------------------------------
# MODEL 2: GNANI TIMBRE V2.5 (TTS) + Deterministic Caching
# ---------------------------------------------------------------------------

def compute_tts_cache_key(
    text: str,
    voice: str = DEFAULT_TTS_VOICE,
    model: str = DEFAULT_TTS_MODEL,
    language: str = "en-IN",
    speed: float = DEFAULT_TTS_SPEED,
    sample_rate: int = DEFAULT_SAMPLE_RATE,
) -> str:
    """Computes a deterministic SHA-256 cache key for canonicalized Timbre TTS parameters."""
    norm_model = normalize_tts_model(model)
    norm_lang = normalize_language(language, default="en-IN")
    canonical = {
        "language": norm_lang,
        "model": norm_model,
        "sample_rate": int(sample_rate),
        "speed": round(float(speed), 3),
        "text": (text or "").strip(),
        "voice": (voice or DEFAULT_TTS_VOICE).strip(),
    }
    serialized = json.dumps(canonical, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


class TTSCache:
    """Deterministic TTS cache for scripted system responses (in-memory by default, optional disk dir).

    Never stores caller recordings—only synthesized system prompts from scripts.py.
    """

    def __init__(self, cache_dir: Optional[Union[Path, str]] = None, max_entries: int = 512):
        self.cache_dir = Path(cache_dir) if cache_dir else None
        if self.cache_dir is not None:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.max_entries = max_entries
        self._mem: Dict[str, bytes] = {}
        self._meta: Dict[str, Dict[str, Any]] = {}

    def get(self, cache_key: str) -> Optional[bytes]:
        if cache_key in self._mem:
            return self._mem[cache_key]
        if self.cache_dir is not None:
            p = self.cache_dir / f"{cache_key}.wav"
            if p.is_file() and p.stat().st_size > 0:
                data = p.read_bytes()
                self._mem[cache_key] = data
                return data
        return None

    def put(self, cache_key: str, audio_bytes: bytes, metadata: Optional[Dict[str, Any]] = None) -> str:
        if len(self._mem) >= self.max_entries and cache_key not in self._mem:
            oldest = next(iter(self._mem))
            self._mem.pop(oldest, None)
            self._meta.pop(oldest, None)
        self._mem[cache_key] = audio_bytes
        if metadata is not None:
            self._meta[cache_key] = dict(metadata)
        if self.cache_dir is not None:
            p = self.cache_dir / f"{cache_key}.wav"
            p.write_bytes(audio_bytes)
        return cache_key

    def clear(self) -> None:
        self._mem.clear()
        self._meta.clear()


def validate_tts_params(
    text: str,
    voice: str = DEFAULT_TTS_VOICE,
    model: str = DEFAULT_TTS_MODEL,
    language: Optional[str] = "en-IN",
    speed: float = DEFAULT_TTS_SPEED,
    sample_rate: int = DEFAULT_SAMPLE_RATE,
) -> Tuple[str, str]:
    """Validates Timbre TTS synthesis parameters and returns (normalized_model, normalized_lang)."""
    if not text or not str(text).strip():
        raise ValueError("Synthesis text cannot be empty.")

    norm_model = normalize_tts_model(model)
    if norm_model not in SUPPORTED_TTS_MODELS:
        raise ValueError(
            f"Unsupported TTS model '{model}'. Supported: {', '.join(sorted(SUPPORTED_TTS_MODELS))}"
        )

    valid_voices = TIMBRE_V25_VOICES if norm_model in ("timbre-v2.5", "timbre-v3.0") else TIMBRE_V20_VOICES
    if voice not in valid_voices:
        raise ValueError(
            f"Unsupported voice '{voice}' for model '{norm_model}'."
        )

    norm_lang = normalize_language(language, default="en-IN")
    if norm_lang not in SUPPORTED_TTS_LANGS:
        raise ValueError(f"Unsupported TTS language '{language}'.")

    speed_f = float(speed)
    if not (MIN_TTS_SPEED <= speed_f <= MAX_TTS_SPEED):
        raise ValueError(f"TTS speed {speed} out of range [{MIN_TTS_SPEED}, {MAX_TTS_SPEED}].")

    if int(sample_rate) not in SUPPORTED_SAMPLE_RATES:
        raise ValueError(f"Unsupported sample rate {sample_rate}.")

    return norm_model, norm_lang


def build_tts_request_body(
    text: str,
    voice: str = DEFAULT_TTS_VOICE,
    model: str = DEFAULT_TTS_MODEL,
    language: Optional[str] = "en-IN",
    speed: float = DEFAULT_TTS_SPEED,
    sample_rate: int = DEFAULT_SAMPLE_RATE,
) -> Dict[str, Any]:
    """Builds the official Gnani Vachana Timbre v2.5 TTS request JSON payload."""
    norm_model, norm_lang = validate_tts_params(
        text=text,
        voice=voice,
        model=model,
        language=language,
        speed=speed,
        sample_rate=sample_rate,
    )
    sr = int(sample_rate)
    body: Dict[str, Any] = {
        "text": text.strip(),
        "model": norm_model,
        "voice": voice,
        "sample_rate": sr,
        "audio_config": {
            "sample_rate": sr,
            "encoding": "linear_pcm",
            "num_channels": 1,
            "sample_width": 2,
            "container": "wav",
        },
    }
    if norm_model in ("timbre-v2.5", "timbre-v3.0"):
        body["language"] = norm_lang
        body["speed"] = float(speed)
    return body


class TimbreTTS:
    """Gnani Timbre v2.5 Text-to-Speech client (voice 'Kavin', speed 1.0, WAV output).

    Supports English (en-IN), Hindi (hi-IN), and Kannada (kn-IN) equally.
    Caches synthesized WAV audio for deterministic scripted prompts from scripts.py.
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        endpoint: Optional[str] = None,
        model: Optional[str] = None,
        voice: Optional[str] = None,
        speed: Optional[float] = None,
        sample_rate: Optional[int] = None,
        timeout: float = 30.0,
        cache: Optional[TTSCache] = None,
        auth_type: str = "x-api-key",
        http_post: Optional[Callable[..., Any]] = None,
    ):
        _load_dotenv_files()
        self._explicit_api_key = api_key
        self.endpoint = endpoint or os.getenv("GNANI_TIMBRE_URL", DEFAULT_TTS_ENDPOINT)
        self.model = normalize_tts_model(model or os.getenv("GNANI_TIMBRE_MODEL", DEFAULT_TTS_MODEL))
        self.voice = voice or os.getenv("GNANI_TIMBRE_VOICE", DEFAULT_TTS_VOICE)
        self.speed = float(speed if speed is not None else os.getenv("GNANI_TIMBRE_SPEED", str(DEFAULT_TTS_SPEED)))
        self.sample_rate = int(
            sample_rate if sample_rate is not None else os.getenv("GNANI_TIMBRE_SAMPLE_RATE", str(DEFAULT_SAMPLE_RATE))
        )
        self.timeout = float(timeout)
        self.cache = cache if cache is not None else _default_tts_cache
        self.auth_type = auth_type
        self._http_post = http_post

    def _resolve_api_key(self) -> str:
        if self._explicit_api_key is not None:
            if not self._explicit_api_key.strip():
                raise ValueError("Provided Gnani Timbre API key is empty.")
            return self._explicit_api_key.strip()
        return get_api_key(specific_var="GNANI_TIMBRE_API_KEY")

    def synthesize_with_metadata(
        self,
        text: str,
        lang: str = "en-IN",
        voice: Optional[str] = None,
        model: Optional[str] = None,
        speed: Optional[float] = None,
        sample_rate: Optional[int] = None,
        use_cache: bool = True,
        dry_run: bool = False,
    ) -> Dict[str, Any]:
        """Synthesizes speech or returns cached WAV audio along with cache metadata."""
        eff_voice = voice or self.voice
        eff_model = normalize_tts_model(model or self.model)
        eff_speed = float(speed if speed is not None else self.speed)
        eff_sr = int(sample_rate if sample_rate is not None else self.sample_rate)
        norm_model, norm_lang = validate_tts_params(
            text=text,
            voice=eff_voice,
            model=eff_model,
            language=lang,
            speed=eff_speed,
            sample_rate=eff_sr,
        )

        cache_key = compute_tts_cache_key(
            text=text,
            voice=eff_voice,
            model=norm_model,
            language=norm_lang,
            speed=eff_speed,
            sample_rate=eff_sr,
        )

        if use_cache and self.cache is not None:
            cached_bytes = self.cache.get(cache_key)
            if cached_bytes is not None:
                return {
                    "audio_bytes": cached_bytes,
                    "cache_key": cache_key,
                    "cached": True,
                    "credit_consumed": False,
                    "model": norm_model,
                    "voice": eff_voice,
                    "language": norm_lang,
                    "speed": eff_speed,
                    "sample_rate": eff_sr,
                }

        request_body = build_tts_request_body(
            text=text,
            voice=eff_voice,
            model=norm_model,
            language=norm_lang,
            speed=eff_speed,
            sample_rate=eff_sr,
        )
        api_key = self._resolve_api_key()

        if dry_run:
            return {
                "dry_run": True,
                "audio_bytes": b"",
                "cache_key": cache_key,
                "cached": False,
                "credit_consumed": False,
                "endpoint": self.endpoint,
                "payload": request_body,
                "model": norm_model,
                "voice": eff_voice,
                "language": norm_lang,
                "speed": eff_speed,
                "sample_rate": eff_sr,
            }

        request_id = f"req_{uuid.uuid4().hex[:12]}"
        headers = {
            "Content-Type": "application/json",
            "X-API-Request-ID": request_id,
        }
        if self.auth_type == "bearer":
            headers["Authorization"] = f"Bearer {api_key}"
        else:
            headers["X-API-Key-ID"] = api_key

        post_fn = self._http_post or requests.post
        try:
            response = post_fn(
                self.endpoint,
                headers=headers,
                json=request_body,
                timeout=self.timeout,
            )
        except requests.exceptions.Timeout:
            raise TimeoutError(f"Gnani Timbre TTS request timed out after {self.timeout}s.")
        except requests.exceptions.ConnectionError:
            raise ConnectionError("Failed to connect to Gnani Timbre TTS endpoint.")
        except requests.exceptions.RequestException as exc:
            raise RuntimeError(f"Network error during Gnani Timbre TTS request: {type(exc).__name__}")

        if response.status_code != 200:
            try:
                err_json = response.json()
            except Exception:
                err_json = None
            PrismaSTT._raise_http_error(response, err_json, service_name="Gnani Timbre TTS")

        audio_bytes = getattr(response, "content", b"") or b""
        if not audio_bytes:
            raise ValueError("Gnani Timbre TTS returned empty audio content.")

        if len(audio_bytes) < 12 or audio_bytes[:4] != b"RIFF" or audio_bytes[8:12] != b"WAVE":
            raise ValueError("Gnani Timbre TTS returned invalid WAV content (missing RIFF/WAVE header).")

        if use_cache and self.cache is not None:
            self.cache.put(
                cache_key,
                audio_bytes,
                metadata={
                    "text": text.strip(),
                    "voice": eff_voice,
                    "model": norm_model,
                    "language": norm_lang,
                    "speed": eff_speed,
                    "sample_rate": eff_sr,
                    "request_id": request_id,
                },
            )

        return {
            "audio_bytes": audio_bytes,
            "cache_key": cache_key,
            "cached": False,
            "credit_consumed": True,
            "request_id": request_id,
            "model": norm_model,
            "voice": eff_voice,
            "language": norm_lang,
            "speed": eff_speed,
            "sample_rate": eff_sr,
        }

    def synthesize(
        self,
        text: str,
        lang: str = "en-IN",
        voice: Optional[str] = None,
        model: Optional[str] = None,
        speed: Optional[float] = None,
        sample_rate: Optional[int] = None,
        use_cache: bool = True,
    ) -> bytes:
        """Synthesizes text into WAV audio bytes (or retrieves from cache)."""
        res = self.synthesize_with_metadata(
            text=text,
            lang=lang,
            voice=voice,
            model=model,
            speed=speed,
            sample_rate=sample_rate,
            use_cache=use_cache,
        )
        return res["audio_bytes"]


_default_tts_cache = TTSCache()
_default_stt_client: Optional[PrismaSTT] = None
_default_tts_client: Optional[TimbreTTS] = None


def get_tts_cache() -> TTSCache:
    return _default_tts_cache


def default_stt_client() -> PrismaSTT:
    global _default_stt_client
    if _default_stt_client is None:
        _default_stt_client = PrismaSTT()
    return _default_stt_client


def default_tts_client() -> TimbreTTS:
    global _default_tts_client
    if _default_tts_client is None:
        _default_tts_client = TimbreTTS(cache=_default_tts_cache)
    return _default_tts_client
