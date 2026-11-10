"""Gnani Evon v3.3 (gnani/gnani-evon-v3.3-30B-A3B) LLM fallback for ambiguous speech.

CLASSIFICATION ONLY:
- Evon never produces anything the caller hears and never decides medical treatment or
  first-aid instructions.
- It only returns strict enum classification flags that the deterministic rule engine
  (triage.py) merges additively (it can add services, never remove them or alter priority).
- Disabled unless RAKSHA_LLM_URL is set. If Evon is unavailable, times out, or returns
  malformed output, Raksha falls back safely to deterministic rules and human escalation.

Official Model Repository:
  https://huggingface.co/gnani/gnani-evon-v3.3-30B-A3B
  Architecture: Hybrid Mamba-Transformer MoE (30B total / ~3B active parameters, 63.5 GB BF16)
  Serving: vLLM >= 0.12.0 or SGLang (OpenAI-compatible /v1/chat/completions endpoint)

Env:
  RAKSHA_LLM_URL      OpenAI-compatible /v1/chat/completions endpoint
  RAKSHA_LLM_API_KEY  Optional bearer token (falls back to HF_TOKEN if set; never hardcode)
  RAKSHA_LLM_MODEL    Model ID (default: "gnani/gnani-evon-v3.3-30B-A3B")
  RAKSHA_LLM_TIMEOUT  Seconds, default 4
  HF_TOKEN            Hugging Face access token for gated/authenticated repo access on GPU host
"""
from __future__ import annotations

import json
import logging
import math
import os
import re
import urllib.request
from typing import Any, Callable, Dict, Optional

from . import safety_guard

logger = logging.getLogger("raksha.llm")

DEFAULT_EVON_MODEL = "gnani/gnani-evon-v3.3-30B-A3B"
HF_REPO_ID = "gnani/gnani-evon-v3.3-30B-A3B"
HF_REPO_URL = "https://huggingface.co/gnani/gnani-evon-v3.3-30B-A3B"

TONES = {"calm", "panicked", "whispering", "angry", "confused", "child", "silent", "other"}
SERVICES = {"police", "medical", "fire"}
BOOL_KEYS = (
    "active_threat",
    "mental",
    "chased",
    "hiding",
    "third_party",
    "prank",
    "non_emergency",
    "cancel",
)

ALLOWED_SCHEMA_KEYS = {"services", "tone", "confidence", *BOOL_KEYS}
FORBIDDEN_GENERATION_KEYS = {
    "first_aid",
    "instructions",
    "advice",
    "medical_advice",
    "treatment",
    "utterance",
    "next_utterance",
    "spoken_prompt",
    "reply",
    "response",
    "prescription",
}

SYSTEM_PROMPT = """You classify one caller utterance on a SIMULATED emergency line (English en-IN, Hindi hi-IN, Kannada kn-IN, Romanized Hindi/Kannada, or code-mixed speech).
Return ONLY a strict JSON object matching this exact schema, with no prose and no markdown:
{"services": [subset of "police","medical","fire"],
 "active_threat": bool, "mental": bool, "chased": bool, "hiding": bool, "third_party": bool,
 "prank": bool, "non_emergency": bool, "cancel": bool,
 "tone": one of "calm","panicked","whispering","angry","confused","child","other",
 "confidence": number 0..1}
Rules:
1. If unsure between services, include the more serious one.
2. "mental" = suicide or self-harm risk.
3. "third_party" = caller is reporting something happening to others, elsewhere.
4. NEVER generate spoken responses, medical treatment, or first-aid instructions."""

_THINK_RE = re.compile(r"<think>.*?</think>", re.S | re.I)


def _extract_json(text: str) -> Optional[dict]:
    """Extracts the JSON object from model output after stripping any <think> traces."""
    if not text or not isinstance(text, str):
        return None
    cleaned = _THINK_RE.sub("", text).strip()
    m = re.search(r"\{.*\}", cleaned, re.S)
    if not m:
        return None
    try:
        parsed = json.loads(m.group(0))
        return parsed if isinstance(parsed, dict) else None
    except ValueError:
        return None


def _iter_strings(obj: Any):
    """Yields every string key and string value in a parsed JSON object (numbers are skipped)."""
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield from _iter_strings(k)
            yield from _iter_strings(v)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            yield from _iter_strings(v)


def validate(obj: Any) -> Optional[dict]:
    """Strictly validates Evon classification output against the permitted JSON schema.

    Accepts either a parsed dict or a raw string (from which JSON is extracted after
    stripping any <think>...</think> blocks).

    Rejects:
    - Non-dict objects
    - Any response attempting to supply medical/first-aid instructions or spoken text
    - Non-list 'services' or non-string service elements
    - Non-numeric, boolean, NaN, infinite, out-of-range (<0 or >1), or low (<0.5) confidence
    """
    if isinstance(obj, str):
        obj = _extract_json(obj)
    if not isinstance(obj, dict):
        return None

    # Reject if the model attempted to generate first-aid / medical treatment or spoken text
    if any(k in obj for k in FORBIDDEN_GENERATION_KEYS):
        return None

    # Reject outright if any key or value mentions an emergency number or a tel: link
    # (the 112 notice is UI-only text and is never accepted from the model).
    if any(not safety_guard.is_clean(t) for t in _iter_strings(obj)):
        return None

    raw_conf = obj.get("confidence", 0)
    if isinstance(raw_conf, bool) or not isinstance(raw_conf, (int, float)):
        try:
            if isinstance(raw_conf, str):
                raw_conf = float(raw_conf)
            else:
                return None
        except ValueError:
            return None

    conf = float(raw_conf)
    if math.isnan(conf) or math.isinf(conf) or conf < 0.0 or conf > 1.0:
        return None
    if conf < 0.5:
        return None  # Too unsure: let the deterministic engine ask its triage question

    raw_services = obj.get("services")
    if raw_services is not None and not isinstance(raw_services, list):
        return None
    if isinstance(raw_services, list) and any(not isinstance(s, str) for s in raw_services):
        return None

    services = []
    for s in (raw_services or []):
        if s in SERVICES and s not in services:
            services.append(s)

    out: Dict[str, Any] = {"services": services, "confidence": conf}
    for k in BOOL_KEYS:
        val = obj.get(k, False)
        if not isinstance(val, bool) and val is not None:
            out[k] = False
        else:
            out[k] = val is True

    tone = obj.get("tone")
    out["tone"] = tone if (isinstance(tone, str) and tone in TONES) else None
    return out


class LLMClient:
    """OpenAI-compatible client for Gnani Evon v3.3 (gnani/gnani-evon-v3.3-30B-A3B) served via vLLM or SGLang."""

    def __init__(
        self,
        url: str,
        api_key: Optional[str] = None,
        model: Optional[str] = DEFAULT_EVON_MODEL,
        timeout: float = 4.0,
        urlopen_fn: Optional[Callable[..., Any]] = None,
    ):
        self.url = url.strip()
        self.api_key = api_key.strip() if (api_key and api_key.strip()) else None
        self.model = (model or DEFAULT_EVON_MODEL).strip()
        self.timeout = float(timeout)
        self._urlopen = urlopen_fn or urllib.request.urlopen

    def classify(self, text: str) -> Optional[dict]:
        """Classifies an ambiguous utterance into strict enum flags; returns None on any error."""
        if not text or not str(text).strip():
            return None
        body: Dict[str, Any] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": text.strip()[:1000]},
            ],
            "temperature": 0,
            "max_tokens": 200,
            "chat_template_kwargs": {"enable_thinking": False},
        }
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        req = urllib.request.Request(
            self.url,
            data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with self._urlopen(req, timeout=self.timeout) as resp:
                data = json.load(resp)
            content = data["choices"][0]["message"]["content"]
            return validate(_extract_json(content))
        except Exception as exc:  # Never log caller speech text or API keys
            logger.warning("raksha evon llm fallback failed: %s", type(exc).__name__)
            return None


def default_client() -> Optional[LLMClient]:
    """Returns a configured LLMClient when RAKSHA_LLM_URL is set, otherwise None."""
    url = (os.getenv("RAKSHA_LLM_URL") or "").strip()
    if not url:
        return None
    api_key = os.getenv("RAKSHA_LLM_API_KEY") or os.getenv("HF_TOKEN")
    model = os.getenv("RAKSHA_LLM_MODEL") or DEFAULT_EVON_MODEL
    try:
        timeout = float(os.getenv("RAKSHA_LLM_TIMEOUT", "4"))
    except ValueError:
        timeout = 4.0
    return LLMClient(url=url, api_key=api_key, model=model, timeout=timeout)


def evon_status() -> Dict[str, Any]:
    """Reports Gnani Evon v3.3 integration and configuration status without exposing secrets."""
    url = (os.getenv("RAKSHA_LLM_URL") or "").strip()
    model = (os.getenv("RAKSHA_LLM_MODEL") or DEFAULT_EVON_MODEL).strip()
    hf_token_set = bool((os.getenv("HF_TOKEN") or "").strip())
    llm_key_set = bool((os.getenv("RAKSHA_LLM_API_KEY") or "").strip())
    return {
        "model": model,
        "hf_repo": HF_REPO_ID,
        "hf_url": HF_REPO_URL,
        "enabled": bool(url),
        "endpoint_configured": bool(url),
        "hf_token_configured": hf_token_set,
        "api_key_configured": llm_key_set or hf_token_set,
        "serving_engines": ["vllm", "sglang"],
        "role": "classification_only_fallback",
        "note": (
            f"Gnani Evon v3.3 ({model}) active as classification fallback."
            if url
            else f"Gnani Evon v3.3 ({model}) integrated; set RAKSHA_LLM_URL to enable cloud GPU endpoint (deterministic rules active)."
        ),
    }
