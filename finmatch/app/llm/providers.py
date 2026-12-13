"""LLM provider abstraction.

The platform never *depends* on an LLM: every LLM call has a deterministic fallback.
Providers are interchangeable behind one tiny interface (generate / embed / health), chosen
with LLM_PROVIDER. This answers the 'which LLM - OpenAI, Claude, Grok, DeepSeek or our own?'
question from the requirements: all of them, by configuration, without code changes.

  none       - default; no network calls, fully deterministic platform
  ollama     - self-hosted open-weight models (llama3.1, qwen2.5, phi3...) - our "own" LLM
  openai     - any OpenAI-compatible API: OpenAI, Groq, DeepSeek, xAI Grok, Together...
  anthropic  - Claude models via the Messages API
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass

import httpx

from app.config import Settings

log = logging.getLogger("finmatch.llm")


class LLMError(RuntimeError):
    pass


@dataclass
class LLMStatus:
    provider: str
    model: str
    available: bool
    detail: str = ""


class CircuitBreaker:
    """Open after 3 consecutive failures; retry (half-open) after 30 s. Avoids piling up
    slow timeouts when the model server is down."""

    def __init__(self, threshold: int = 3, cooldown_s: float = 30.0) -> None:
        self.threshold, self.cooldown = threshold, cooldown_s
        self.failures, self.opened_at = 0, 0.0
        self._lock = threading.Lock()

    def allow(self) -> bool:
        with self._lock:
            return self.failures < self.threshold or time.monotonic() - self.opened_at > self.cooldown

    def record(self, ok: bool) -> None:
        with self._lock:
            if ok:
                self.failures = 0
            else:
                self.failures += 1
                if self.failures >= self.threshold:
                    self.opened_at = time.monotonic()


class LLMProvider:
    name = "none"

    def __init__(self, settings: Settings) -> None:
        self.s = settings
        self.model = settings.LLM_MODEL
        self.breaker = CircuitBreaker()

    @property
    def enabled(self) -> bool:
        return self.name != "none"

    def generate(self, system: str, user: str, *, max_tokens: int | None = None, temperature: float = 0.2) -> str:
        if not self.enabled:
            raise LLMError("LLM disabled")
        if not self.breaker.allow():
            raise LLMError("circuit open")
        t0 = time.perf_counter()
        try:
            out = self._generate(system, user, max_tokens or self.s.LLM_MAX_TOKENS, temperature)
            self.breaker.record(True)
            log.info("llm.ok provider=%s model=%s ms=%d", self.name, self.model, (time.perf_counter() - t0) * 1000)
            return out.strip()
        except Exception as exc:  # network, timeout, bad payload
            self.breaker.record(False)
            log.warning("llm.fail provider=%s err=%s", self.name, type(exc).__name__)
            raise LLMError(str(exc)) from exc

    def _generate(self, system: str, user: str, max_tokens: int, temperature: float) -> str:
        raise NotImplementedError

    def status(self) -> LLMStatus:
        return LLMStatus(self.name, self.model or "-", self.enabled and self.breaker.allow(),
                         "deterministic mode (no LLM)" if not self.enabled else "")


class OllamaProvider(LLMProvider):
    name = "ollama"

    def __init__(self, settings: Settings) -> None:
        super().__init__(settings)
        self.model = settings.LLM_MODEL or "llama3.1"

    def _generate(self, system, user, max_tokens, temperature):
        r = httpx.post(f"{self.s.OLLAMA_BASE_URL}/api/chat", timeout=self.s.LLM_TIMEOUT_S, json={
            "model": self.model, "stream": False, "keep_alive": "30m",
            "options": {"temperature": temperature, "num_predict": max_tokens},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        })
        r.raise_for_status()
        return r.json()["message"]["content"]


class OpenAICompatProvider(LLMProvider):
    name = "openai"

    def __init__(self, settings: Settings) -> None:
        super().__init__(settings)
        self.model = settings.LLM_MODEL or "gpt-4o-mini"

    def _generate(self, system, user, max_tokens, temperature):
        if not self.s.OPENAI_API_KEY:
            raise LLMError("OPENAI_API_KEY not set")
        r = httpx.post(f"{self.s.OPENAI_BASE_URL.rstrip('/')}/chat/completions", timeout=self.s.LLM_TIMEOUT_S,
                       headers={"Authorization": f"Bearer {self.s.OPENAI_API_KEY}"},
                       json={"model": self.model, "max_tokens": max_tokens, "temperature": temperature,
                             "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]})
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"]


class AnthropicProvider(LLMProvider):
    name = "anthropic"

    def __init__(self, settings: Settings) -> None:
        super().__init__(settings)
        self.model = settings.LLM_MODEL or "claude-haiku-5-5"

    def _generate(self, system, user, max_tokens, temperature):
        if not self.s.ANTHROPIC_API_KEY:
            raise LLMError("ANTHROPIC_API_KEY not set")
        r = httpx.post("https://api.anthropic.com/v1/messages", timeout=self.s.LLM_TIMEOUT_S,
                       headers={"x-api-key": self.s.ANTHROPIC_API_KEY, "anthropic-version": "2023-06-01"},
                       json={"model": self.model, "max_tokens": max_tokens, "temperature": temperature,
                             "system": system, "messages": [{"role": "user", "content": user}]})
        r.raise_for_status()
        return "".join(b.get("text", "") for b in r.json()["content"] if b.get("type") == "text")


def make_provider(settings: Settings) -> LLMProvider:
    return {"ollama": OllamaProvider, "openai": OpenAICompatProvider, "anthropic": AnthropicProvider}.get(
        settings.LLM_PROVIDER.lower(), LLMProvider)(settings)


def ollama_embed(settings: Settings, texts: list[str]) -> list[list[float]]:
    r = httpx.post(f"{settings.OLLAMA_BASE_URL}/api/embed", timeout=120,
                   json={"model": settings.EMBED_MODEL, "input": texts})
    r.raise_for_status()
    return r.json()["embeddings"]
