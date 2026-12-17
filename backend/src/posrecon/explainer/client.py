"""Claude API client: evidence-only, no tools, no DB access (ADR-010, plan 13.3).

``ExplainerClient.explain`` never raises for model-side problems: API error, timeout, invalid
JSON, schema violation, grounding failure, missing key or exhausted daily budget all return the
deterministic fallback with ``source=FALLBACK``. This module performs no database writes and
touches no business table; the SQL cache store and the API endpoint are wired in T22b.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Protocol

from pydantic import ValidationError

from posrecon.clock import IST, Clock
from posrecon.config import Settings
from posrecon.explainer.evidence import evidence_hash, prompt_payload
from posrecon.explainer.fallback import fallback_explanation
from posrecon.explainer.grounding import check_explanation
from posrecon.explainer.schemas import Evidence, ExplainResult, Explanation, Source

PROMPT_VERSION = "v1"
MAX_TOKENS = 600
TEMPERATURE = 0
TIMEOUT_SECONDS = 20.0
FALLBACK_MODEL = "fallback"
_PROMPT_DIR = Path(__file__).parent / "prompts"
_MILLION = 1_000_000

log = logging.getLogger("posrecon.explainer")


def load_prompt(version: str = PROMPT_VERSION) -> str:
    return (_PROMPT_DIR / f"{version}.md").read_text(encoding="utf-8")


# ----------------------------------------------------------------------------- transport


@dataclass(frozen=True)
class TransportResponse:
    text: str
    input_tokens: int
    output_tokens: int


class Transport(Protocol):
    def complete(
        self,
        *,
        model: str,
        system: str,
        user: str,
        max_tokens: int,
        temperature: int,
        timeout_s: float,
    ) -> TransportResponse: ...


class AnthropicTransport:
    """Messages API transport. The SDK is imported lazily; no tools are ever passed."""

    def __init__(self, api_key: str) -> None:
        self._api_key = api_key

    def complete(
        self,
        *,
        model: str,
        system: str,
        user: str,
        max_tokens: int,
        temperature: int,
        timeout_s: float,
    ) -> TransportResponse:  # pragma: no cover - needs network and a key
        import anthropic

        client = anthropic.Anthropic(api_key=self._api_key, timeout=timeout_s, max_retries=0)
        message = client.messages.create(
            model=model,
            max_tokens=max_tokens,
            extra_body={"temperature": temperature},  # fixed at 0 for determinism
            system=system,
            messages=[{"role": "user", "content": user}],
        )
        text = "".join(block.text for block in message.content if block.type == "text")
        return TransportResponse(text, message.usage.input_tokens, message.usage.output_tokens)


@dataclass
class FakeTransport:
    """Scripted transport for tests. Each item is a TransportResponse, str, or Exception."""

    script: list[TransportResponse | str | Exception]
    calls: list[dict[str, Any]] = field(default_factory=list)

    def complete(
        self,
        *,
        model: str,
        system: str,
        user: str,
        max_tokens: int,
        temperature: int,
        timeout_s: float,
    ) -> TransportResponse:
        self.calls.append(
            {
                "model": model,
                "system": system,
                "user": user,
                "max_tokens": max_tokens,
                "temperature": temperature,
                "timeout_s": timeout_s,
            }
        )
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        if isinstance(item, str):
            return TransportResponse(item, 100, 50)
        return item


# ----------------------------------------------------------------------------- cache


@dataclass(frozen=True)
class CacheKey:
    case_id: int
    evidence_hash: str
    prompt_version: str
    model: str


class CacheStore(Protocol):
    def get(self, key: CacheKey) -> ExplainResult | None: ...

    def put(self, key: CacheKey, result: ExplainResult) -> None: ...


class InMemoryCacheStore:
    def __init__(self) -> None:
        self._data: dict[CacheKey, ExplainResult] = {}

    def get(self, key: CacheKey) -> ExplainResult | None:
        return self._data.get(key)

    def put(self, key: CacheKey, result: ExplainResult) -> None:
        self._data[key] = result


# ----------------------------------------------------------------------------- budget / prices


@dataclass(frozen=True)
class Price:
    """Micro-USD per million tokens (integers only)."""

    input_micro_usd_per_mtok: int
    output_micro_usd_per_mtok: int


# ASSUMPTION: placeholder list prices ($1/$5 and $3/$15 per million tokens). Configurable.
DEFAULT_PRICE = Price(1_000_000, 5_000_000)


def cost_micro_usd(price: Price, input_tokens: int, output_tokens: int) -> int:
    total = input_tokens * price.input_micro_usd_per_mtok
    total += output_tokens * price.output_micro_usd_per_mtok
    return -(-total // _MILLION)  # ceiling division, integers only


class Budget:
    """Daily spend limit in integer micro-USD, one ledger per IST calendar day."""

    def __init__(self, daily_limit_usd: int, spent: dict[date, int] | None = None) -> None:
        self.daily_limit_micro_usd = daily_limit_usd * _MILLION
        self._spent: dict[date, int] = spent if spent is not None else {}

    @staticmethod
    def _day(clock: Clock) -> date:
        return clock.now().astimezone(IST).date()

    def spent(self, clock: Clock) -> int:
        return self._spent.get(self._day(clock), 0)

    def exhausted(self, clock: Clock) -> bool:
        return self.spent(clock) >= self.daily_limit_micro_usd

    def record(self, clock: Clock, micro_usd: int) -> None:
        day = self._day(clock)
        self._spent[day] = self._spent.get(day, 0) + micro_usd


# ----------------------------------------------------------------------------- client


class ExplainerClient:
    def __init__(
        self,
        settings: Settings,
        transport: Transport | None = None,
        prices: dict[str, Price] | None = None,
        prompt_version: str = PROMPT_VERSION,
        system_prompt: str | None = None,
        transport_factory: Callable[[str], Transport] = AnthropicTransport,
    ) -> None:
        self._settings = settings
        self._transport = transport
        self._prices = prices or {}
        self._prompt_version = prompt_version
        self._system = system_prompt if system_prompt is not None else load_prompt(prompt_version)
        self._factory = transport_factory

    def model_for(self, depth: Source) -> str:
        if depth is Source.DEEP:
            return self._settings.explainer_model_deep
        return self._settings.explainer_model_quick

    def _get_transport(self) -> Transport | None:
        if self._transport is not None:
            return self._transport
        if not self._settings.explainer_enabled:
            return None
        return self._factory(self._settings.anthropic_api_key.get_secret_value())

    def _fallback(self, evidence: Evidence, clock: Clock, reason: str) -> ExplainResult:
        log.info("explainer fallback", extra={"case_id": evidence.case_id, "reason": reason})
        return ExplainResult(
            explanation=fallback_explanation(evidence),
            source=Source.FALLBACK,
            model=FALLBACK_MODEL,
            cached=False,
        )

    def explain(
        self,
        evidence: Evidence,
        depth: Source,
        cache: CacheStore,
        clock: Clock,
        budget: Budget,
    ) -> ExplainResult:
        if depth is Source.FALLBACK:
            return self._fallback(evidence, clock, "requested")
        model = self.model_for(depth)
        key = CacheKey(evidence.case_id, evidence_hash(evidence), self._prompt_version, model)
        hit = cache.get(key)
        if hit is not None:
            return hit.model_copy(update={"cached": True})

        transport = self._get_transport()
        if transport is None:
            return self._fallback(evidence, clock, "no_api_key")
        if budget.exhausted(clock):
            return self._fallback(evidence, clock, "budget_exceeded")

        started = clock.now()
        try:
            response = transport.complete(
                model=model,
                system=self._system,
                user="Evidence JSON:\n" + prompt_payload(evidence),
                max_tokens=MAX_TOKENS,
                temperature=TEMPERATURE,
                timeout_s=TIMEOUT_SECONDS,
            )
        except Exception as exc:  # any API/network/timeout failure degrades to the fallback
            return self._fallback(evidence, clock, f"transport_error:{type(exc).__name__}")
        latency_ms = int((clock.now() - started).total_seconds() * 1000)

        cost = cost_micro_usd(
            self._prices.get(model, DEFAULT_PRICE), response.input_tokens, response.output_tokens
        )
        budget.record(clock, cost)

        try:
            explanation = Explanation.model_validate(json.loads(response.text.strip()))
        except (ValueError, ValidationError):
            return self._fallback(evidence, clock, "invalid_response")
        if not check_explanation(explanation, evidence).ok:
            return self._fallback(evidence, clock, "grounding_failed")

        result = ExplainResult(
            explanation=explanation,
            source=depth,
            model=model,
            cached=False,
            input_tokens=response.input_tokens,
            output_tokens=response.output_tokens,
            cost_micro_usd=cost,
            latency_ms=latency_ms,
        )
        cache.put(key, result)
        return result
