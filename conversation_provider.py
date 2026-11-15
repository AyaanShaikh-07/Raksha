
"""Provider-independent LLM adapter for Raksha conversations."""

from __future__ import annotations

import json
import os
import urllib.request
from dataclasses import dataclass
from typing import Protocol


class ConversationProvider(Protocol):
    """Common interface used by Raksha's shared conversation engine."""

    def generate_reply(
        self,
        messages: list[dict[str, str]],
        max_tokens: int = 180,
        temperature: float = 0.3,
    ) -> str:
        ...


@dataclass
class OpenAICompatibleConversationProvider:
    """Adapter for providers exposing an OpenAI-compatible chat endpoint."""

    base_url: str
    model: str
    api_key: str = ""
    timeout: float = 30.0

    def __post_init__(self):
        self.base_url = self.base_url.strip().rstrip("/")
        self.model = self.model.strip()
        self.api_key = self.api_key.strip()

        if self.base_url.endswith("/chat/completions"):
            self.endpoint = self.base_url
        elif self.base_url.endswith("/v1"):
            self.endpoint = self.base_url + "/chat/completions"
        else:
            self.endpoint = self.base_url + "/v1/chat/completions"

        if not self.model:
            raise ValueError("Conversation model is not configured.")

    def generate_reply(
        self,
        messages: list[dict[str, str]],
        max_tokens: int = 180,
        temperature: float = 0.3,
    ) -> str:
        payload = {
            "model": self.model,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
        }

        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        request = urllib.request.Request(
            self.endpoint,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers=headers,
            method="POST",
        )

        try:
            with urllib.request.urlopen(
                request, timeout=self.timeout
            ) as response:
                result = json.loads(response.read().decode("utf-8"))

            content = result["choices"][0]["message"]["content"]

            if not isinstance(content, str) or not content.strip():
                raise ValueError("The conversation provider returned an empty reply.")

            return content.strip()

        except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
            raise RuntimeError(
                "Invalid response from conversation provider."
            ) from exc


@dataclass
class GeminiConversationProvider:
    """Adapter for Google's Gemini generateContent API."""

    api_key: str
    model: str = "gemini-3.5-flash-lite"
    timeout: float = 60.0

    def __post_init__(self):
        self.api_key = self.api_key.strip()
        self.model = self.model.strip()

        if not self.api_key:
            raise ValueError("GEMINI_API_KEY is not configured.")

        if not self.model:
            raise ValueError("Gemini model is not configured.")

        self.endpoint = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.model}:generateContent"
        )

    def generate_reply(
        self,
        messages: list[dict[str, str]],
        max_tokens: int = 180,
        temperature: float = 0.3,
    ) -> str:
        system_instruction = None
        contents = []

        for message in messages:
            role = message.get("role", "user")
            content = message.get("content", "")

            if not isinstance(content, str) or not content.strip():
                continue

            if role == "system":
                system_instruction = (
                    (system_instruction + "\n" + content)
                    if system_instruction else content
                )
                continue

            gemini_role = "model" if role == "assistant" else "user"

            contents.append({
                "role": gemini_role,
                "parts": [{"text": content}],
            })

        payload = {
            "contents": contents,
            "generationConfig": {
                "temperature": temperature,
                "maxOutputTokens": max_tokens,
            },
        }

        if system_instruction:
            payload["systemInstruction"] = {
                "parts": [{"text": system_instruction}]
            }

        request = urllib.request.Request(
            self.endpoint,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={
                "Content-Type": "application/json; charset=utf-8",
                "x-goog-api-key": self.api_key,
            },
            method="POST",
        )

        try:
            with urllib.request.urlopen(
                request, timeout=self.timeout
            ) as response:
                result = json.loads(response.read().decode("utf-8"))

            content = result["candidates"][0]["content"]["parts"][0]["text"]

            if not isinstance(content, str) or not content.strip():
                raise ValueError("Gemini returned an empty reply.")

            return content.strip()

        except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
            raise RuntimeError("Invalid response from Gemini.") from exc


def create_conversation_provider() -> ConversationProvider:
    """Create the configured provider without coupling Raksha to its vendor."""

    provider = os.getenv(
        "RAKSHA_CONVERSATION_PROVIDER", "qwen"
    ).strip().lower()

    timeout = float(os.getenv("RAKSHA_CONVERSATION_TIMEOUT", "60"))

    if provider == "gemini":
        return GeminiConversationProvider(
            api_key=os.getenv("GEMINI_API_KEY", ""),
            model=os.getenv(
                "RAKSHA_CONVERSATION_MODEL",
                "gemini-3.5-flash-lite",
            ),
            timeout=timeout,
        )

    if provider not in {"qwen", "evon"}:
        raise ValueError(
            f"Unsupported conversation provider: {provider}"
        )

    base_url = os.getenv("RAKSHA_CONVERSATION_URL", "")
    model = os.getenv("RAKSHA_CONVERSATION_MODEL", "")
    api_key = os.getenv("RAKSHA_CONVERSATION_API_KEY", "")

    if not base_url or not model:
        raise ValueError(
            "Set RAKSHA_CONVERSATION_URL and RAKSHA_CONVERSATION_MODEL."
        )

    return OpenAICompatibleConversationProvider(
        base_url=base_url,
        model=model,
        api_key=api_key,
        timeout=timeout,
    )
