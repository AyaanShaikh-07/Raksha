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
        """Execute a chat completion request and return structured diagnostics."""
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
        try:
            data, status_code = self._post(body, headers)
        except requests.HTTPError as exc:
            status_code = exc.response.status_code if exc.response is not None else None
            # Retry once on transient HTTP 429 rate-limit (bounded short wait)
            if status_code == 429 and self._urlopen is None:
                try:
                    retry_after = exc.response.headers.get("Retry-After") if exc.response is not None else None
                    wait_s = min(max(float(retry_after) if retry_after else 0.8, 0.3), 1.5)
                except Exception:
                    wait_s = 0.8
                time.sleep(wait_s)
                try:
                    data, status_code = self._post(body, headers)
                except Exception as retry_exc:
                    latency = round((time.perf_counter() - started) * 1000)
                    logger.warning("raksha groq 429 retry failed: %s", type(retry_exc).__name__)
                    return LLMCallResult(
                        ok=False,
                        http_status=429,
                        model=self.model,
                        latency_ms=latency,
                        error="http_status:429",
                    )
            # Retry once without response_format / reasoning_effort if the provider/model rejects them.
            elif status_code == 400 and ("response_format" in body or "reasoning_effort" in body):
                body.pop("response_format", None)
                body.pop("reasoning_effort", None)
                try:
                    data, status_code = self._post(body, headers)
                except Exception as retry_exc:
                    latency = round((time.perf_counter() - started) * 1000)
                    logger.warning("raksha groq retry failed: %s", type(retry_exc).__name__)
                    return LLMCallResult(
                        ok=False,
                        http_status=status_code,
                        model=self.model,
                        latency_ms=latency,
                        error=f"http_error:{type(retry_exc).__name__}",
                    )
            else:
                latency = round((time.perf_counter() - started) * 1000)
                logger.warning("raksha groq http error: status=%s", status_code)
                return LLMCallResult(
                    ok=False,
                    http_status=status_code,
                    model=self.model,
                    latency_ms=latency,
                    error=f"http_status:{status_code}",
                )
        except Exception as exc:
            latency = round((time.perf_counter() - started) * 1000)
            logger.warning("raksha groq request failed: %s", type(exc).__name__)
            return LLMCallResult(
                ok=False,
                model=self.model,
                latency_ms=latency,
                error=f"request_error:{type(exc).__name__}",
            )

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
        resp.raise_for_status()
        return resp.json(), int(resp.status_code)
