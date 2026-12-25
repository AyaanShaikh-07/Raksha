"""Groq / OpenAI-compatible chat client for Raksha conversational intelligence."""

from __future__ import annotations

import json
import logging
import time
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional

import requests

logger = logging.getLogger("raksha.llm.groq")

# Per-minute token budget reported by the provider (x-ratelimit-*). Shared across client instances.
_RATE_STATE: Dict[str, Any] = {"remaining_tokens": None, "reset_tokens_s": None, "updated": 0.0}


def _parse_reset_s(raw: Optional[str]) -> Optional[float]:
    """Parse provider reset strings such as '51.1s', '2m10s', '15m50.4s'."""
    if not raw:
        return None
    import re as _re

    m = _re.fullmatch(r"(?:(\d+)m)?(?:([\d.]+)s)?", raw.strip())
    if not m or (m.group(1) is None and m.group(2) is None):
        return None
    return float(m.group(1) or 0) * 60.0 + float(m.group(2) or 0)


def _record_rate_headers(headers: Any) -> None:
    try:
        rem = headers.get("x-ratelimit-remaining-tokens")
        _RATE_STATE["remaining_tokens"] = int(float(rem)) if rem is not None else _RATE_STATE["remaining_tokens"]
        _RATE_STATE["reset_tokens_s"] = _parse_reset_s(headers.get("x-ratelimit-reset-tokens"))
        _RATE_STATE["updated"] = time.time()
    except Exception:  # headers are advisory only
        pass


def _estimate_request_tokens(body: Dict[str, Any]) -> int:
    chars = sum(len(str(m.get("content", ""))) for m in body.get("messages", []))
    return int(chars / 3.2) + int(body.get("max_tokens", 0))


MAX_ATTEMPTS = 4
RETRY_BUDGET_S = 14.0
RETRY_AFTER_CAP_S = 6.0
BACKOFF_BASE_S = 0.6
BACKOFF_CAP_S = 4.0


def _status_of(exc: Exception) -> Optional[int]:
    resp = getattr(exc, "response", None)
    code = getattr(resp, "status_code", None)
    if not isinstance(code, int):
        code = getattr(exc, "code", None)  # urllib.error.HTTPError
    return int(code) if isinstance(code, int) else None


def _is_transient_exc(exc: Exception) -> bool:
    return isinstance(exc, (requests.Timeout, requests.ConnectionError, TimeoutError, ConnectionError))


def _retry_after_s(exc: Exception) -> Optional[float]:
    resp = getattr(exc, "response", None)
    raw = None
    try:
        raw = resp.headers.get("Retry-After") if resp is not None else None
        return float(raw) if raw is not None else None
    except (TypeError, ValueError, AttributeError):
        return None


def _backoff_s(attempt: int, retry_after: Optional[float]) -> float:
    """Exponential backoff with jitter; honours Retry-After up to RETRY_AFTER_CAP_S."""
    import random

    expo = min(BACKOFF_CAP_S, BACKOFF_BASE_S * (2 ** (attempt - 1)))
    jittered = expo * random.uniform(0.75, 1.25)
    if retry_after is not None:
        return max(0.0, min(float(retry_after), RETRY_AFTER_CAP_S))
    return jittered



@dataclass
class LLMCallResult:
    """Safe diagnostic result from an LLM chat completion call."""

    ok: bool
    content: str = ""
    reasoning: str = ""
    http_status: Optional[int] = None
    finish_reason: Optional[str] = None
    content_empty: bool = True
    model: str = ""
    latency_ms: int = 0
    error: Optional[str] = None


class GroqConversationClient:
    """Calls an OpenAI-compatible /chat/completions endpoint (Groq) with safe diagnostics."""

    def __init__(
        self,
        url: str,
        api_key: Optional[str] = None,
        model: str = "openai/gpt-oss-120b",
        timeout: float = 20.0,
        urlopen_fn: Optional[Callable[..., Any]] = None,
    ) -> None:
        self.url = (url or "").strip()
        self.api_key = api_key.strip() if (api_key and api_key.strip()) else None
        self.model = (model or "openai/gpt-oss-120b").strip()
        self.timeout = float(timeout)
        self._urlopen = urlopen_fn

    def chat(
        self,
        messages: List[Dict[str, str]],
        max_tokens: int = 1200,
        temperature: float = 0.2,
        json_mode: bool = True,
    ) -> LLMCallResult:
        """Execute a chat completion with bounded retries and return structured diagnostics.

        Transient failures (HTTP 429, 5xx, timeouts, connection errors) are retried with exponential
        backoff plus jitter, honouring Retry-After up to RETRY_AFTER_CAP_S. Retries stop at
        MAX_ATTEMPTS or when the total time budget RETRY_BUDGET_S would be exceeded. A 400 caused by
        an unsupported parameter is retried once without that parameter.
        """
        if not self.url:
            return LLMCallResult(ok=False, model=self.model, error="not_configured")

        headers: Dict[str, str] = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        body: Dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if json_mode and self._urlopen is None:
            body["response_format"] = {"type": "json_object"}
        if self._urlopen is None and "gpt-oss" in self.model.lower():
            body["reasoning_effort"] = "low"

        started = time.perf_counter()
        attempt = 0
        dropped_params = False
        last_status: Optional[int] = None
        last_error = "request_error:unknown"
        need = _estimate_request_tokens(body)
        while True:
            attempt += 1
            remaining = _RATE_STATE.get("remaining_tokens")
            if remaining is not None and remaining < need and self._urlopen is None:
                reset_s = _RATE_STATE.get("reset_tokens_s") or 0.0
                elapsed = time.perf_counter() - started
                if reset_s <= 0 or elapsed + min(reset_s, RETRY_AFTER_CAP_S) > RETRY_BUDGET_S:
                    return self._failed(started, None, "rate_budget")
                time.sleep(min(reset_s, RETRY_AFTER_CAP_S))
                _RATE_STATE["remaining_tokens"] = None
            try:
                data, status_code = self._post(body, headers)
            except Exception as exc:  # noqa: BLE001 - classified below, never surfaced raw
                status_code = _status_of(exc)
                last_status = status_code
                if status_code == 400 and not dropped_params and ("response_format" in body or "reasoning_effort" in body):
                    body.pop("response_format", None)
                    body.pop("reasoning_effort", None)
                    dropped_params = True
                    continue
                transient = status_code in (429, 500, 502, 503, 504) or (status_code is None and _is_transient_exc(exc))
                last_error = f"http_status:{status_code}" if status_code else f"request_error:{type(exc).__name__}"
                if not transient or attempt >= MAX_ATTEMPTS:
                    return self._failed(started, last_status, last_error)
                wait_s = _backoff_s(attempt, _retry_after_s(exc))
                elapsed = time.perf_counter() - started
                if elapsed + wait_s > RETRY_BUDGET_S:
                    return self._failed(started, last_status, last_error)
                logger.warning("raksha llm transient failure status=%s attempt=%s wait=%.2fs", status_code, attempt, wait_s)
                time.sleep(wait_s)
                continue

            latency = round((time.perf_counter() - started) * 1000)
            choice = ((data.get("choices") or [{}])[0]) if isinstance(data, dict) else {}
            message = choice.get("message") or {}
            finish_reason = choice.get("finish_reason")
            content = message.get("content") or ""
            reasoning = message.get("reasoning") or ""
            if not isinstance(content, str):
                content = ""
            if not isinstance(reasoning, str):
                reasoning = ""
            content = content.strip()
            reasoning = reasoning.strip()
            return LLMCallResult(
                ok=bool(content),
                content=content,
                reasoning=reasoning,
                http_status=status_code,
                finish_reason=finish_reason,
                content_empty=not bool(content),
                model=self.model,
                latency_ms=latency,
                error=None if content else "empty_content",
            )

    def _failed(self, started: float, status: Optional[int], error: str) -> LLMCallResult:
        latency = round((time.perf_counter() - started) * 1000)
        logger.warning("raksha llm call failed: %s", error)
        return LLMCallResult(ok=False, http_status=status, model=self.model, latency_ms=latency, error=error)

    def _post(self, body: Dict[str, Any], headers: Dict[str, str]) -> tuple[Dict[str, Any], int]:
        if self._urlopen is not None:
            req = urllib.request.Request(
                self.url,
                data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                headers=headers,
                method="POST",
            )
            with self._urlopen(req, timeout=self.timeout) as resp:
                status = getattr(resp, "status", 200)
                return json.load(resp), int(status)

        req_timeout = (min(float(self.timeout), 5.0), float(self.timeout))
        resp = requests.post(self.url, json=body, headers=headers, timeout=req_timeout)
        _record_rate_headers(resp.headers)
        resp.raise_for_status()
        return resp.json(), int(resp.status_code)
