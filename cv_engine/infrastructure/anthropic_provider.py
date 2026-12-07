"""The Anthropic adapter, and the router that picks an adapter by model.

`AnthropicProvider` runs the contracted tasks on Claude through the official SDK:
the shared prompt as the system prompt, the task payload as the user message, and
the output constrained by structured outputs (`output_config.format`). Like the
OpenAI adapter it makes one attempt per call and never retries (`max_retries=0`),
so every attempt reaches the application's call log; it classifies the outcome and
returns an `AIAttempt` instead of raising.

There is no server-side refusal fallback: a fallback answers from another model,
and the record would then carry a model and a price that did not produce the
output. A refusal is recorded as `refused`, as the OpenAI adapter records one.

`ModelRoutedProvider` is what the application holds: each call goes to the adapter
that serves the call's model (`provider_for_model`), so the model a user picks
decides the provider and nothing else does.
"""

from __future__ import annotations

import socket
from collections.abc import Mapping
from typing import Any

import anthropic
from pydantic import ValidationError

from ..application.ai_configuration import AIProviderName, provider_for_model
from ..application.errors import ProviderNotConfigured, ProviderRefused
from ..application.ports import AIAttempt, TaskContracts
from ..domain.contracts.base import StrictModel
from ..domain.contracts.providers import ProviderUsage
from .providers import (
    TASK_OUTPUT_MODELS,
    ContractedTasks,
    PreparedCall,
    _retry_after_seconds,
    _sanitized_body,
    _strict_schema,
    prepare_call,
    priced_usage,
    resolved_model,
    sanitize_response,
)

#: Room for adaptive thinking and the largest Proposal. Requests stream, so a
#: limit this size cannot hit the SDK's non-streaming HTTP timeout guard.
_MAX_TOKENS = 64_000

#: Billing refusals (Anthropic error types). Retrying one does not restore access.
_QUOTA_ERROR_TYPES = frozenset({"billing_error"})


def _delivered_nowhere(error: BaseException) -> bool:
    """True only when the failure provably happened before any connection existed.

    The same rule as the OpenAI adapter: a failed name lookup or a refused
    connection, found anywhere in the cause chain. Anything else may have
    happened after the request was on the wire.
    """
    seen: BaseException | None = error
    while seen is not None:
        if isinstance(seen, (socket.gaierror, ConnectionRefusedError)):
            return True
        seen = seen.__cause__ or seen.__context__
    return False


class AnthropicProvider(ContractedTasks):
    """The contracted tasks on Claude, one Messages API attempt per call.

    The API key is supplied by the caller and held only by the SDK client on this
    instance. It is never returned, logged or written into a record: headers are
    never captured, and the sanitizer removes any credential-shaped key.
    """

    name = "anthropic"

    def __init__(
        self,
        contracts: TaskContracts,
        *,
        default_model: str,
        api_key: str | None = None,
        timeout: int = 300,
        client: anthropic.Anthropic | None = None,
    ):
        if client is None and not api_key:
            raise ProviderRefused("ANTHROPIC_API_KEY is required for a Claude model")
        self._contracts = contracts
        self._default_model = default_model
        self._client = client or anthropic.Anthropic(
            api_key=api_key, max_retries=0, timeout=float(timeout)
        )

    def _request(self, call: PreparedCall) -> dict[str, Any]:
        return {
            "model": call.model,
            "max_tokens": _MAX_TOKENS,
            # Thinking is left out: every catalog Claude model then thinks
            # adaptively, and effort sets how much.
            "output_config": {
                "effort": call.reasoning_effort,
                "format": {"type": "json_schema", "schema": call.output_schema},
            },
            "system": [
                {
                    "type": "text",
                    "text": self._contracts.prompt_text,
                    # The prompt is the same for every task: cached, a retry or
                    # the next task reads it at the cache rate.
                    "cache_control": {"type": "ephemeral"},
                }
            ],
            "messages": [{"role": "user", "content": call.user_message()}],
        }

    def _run(
        self,
        task: str,
        context: StrictModel,
        *,
        model: str | None = None,
        reasoning_effort: str | None = None,
    ) -> AIAttempt[Any]:
        output_model = TASK_OUTPUT_MODELS[task]
        call = prepare_call(
            self._contracts,
            task,
            context,
            provider=self.name,
            default_model=self._default_model,
            model=model,
            reasoning_effort=reasoning_effort,
            output_schema=anthropic.transform_schema(
                _strict_schema(output_model.model_json_schema())
            ),
        )
        record = call.record
        try:
            with self._client.messages.stream(**self._request(call)) as stream:
                message = stream.get_final_message()
        except anthropic.APIStatusError as exc:
            sanitized = _sanitized_body(
                exc.response.headers.get("Content-Type"), exc.response.content
            )
            found = sanitized.get("error")
            error: Mapping[str, Any] = found if isinstance(found, dict) else {}
            error_type = error.get("type") if isinstance(error.get("type"), str) else None
            fields: dict[str, Any] = {
                "http_status": exc.status_code,
                "error_type": error_type,
                "retry_after_seconds": _retry_after_seconds(
                    exc.response.headers.get("Retry-After")
                ),
                "sanitized_response": sanitized,
            }
            if error_type in _QUOTA_ERROR_TYPES:
                return AIAttempt(
                    record(
                        "quota_exhausted",
                        "The AI provider account has no remaining quota or credit.",
                        **fields,
                    )
                )
            if exc.status_code == 429:
                return AIAttempt(
                    record("rate_limited", "The AI provider rate limited the request.", **fields)
                )
            return AIAttempt(
                record("http_error", f"The AI provider returned HTTP {exc.status_code}.", **fields)
            )
        except anthropic.APIConnectionError as exc:
            # `APITimeoutError` is a connection error that happened after sending.
            if not isinstance(exc, anthropic.APITimeoutError) and _delivered_nowhere(exc):
                return AIAttempt(
                    record(
                        "not_delivered",
                        "The AI provider could not be reached; nothing was sent.",
                        error_type=type(exc).__name__,
                    )
                )
            return AIAttempt(
                record(
                    "outcome_unknown",
                    "The connection to the AI provider failed; it may have received the request.",
                    error_type=type(exc).__name__,
                )
            )
        except anthropic.APIError as exc:
            # An error event inside the stream: the request was received and may
            # have been partly processed.
            return AIAttempt(
                record(
                    "outcome_unknown",
                    "The AI provider stopped answering; it may have processed the request.",
                    error_type=type(exc).__name__,
                )
            )

        envelope = message.to_dict()
        usage, pricing, cost = _usage(envelope, call.model)
        answered: dict[str, Any] = {
            "http_status": 200,
            "response_id": message.id,
            "sanitized_response": sanitize_response(envelope),
            "usage": usage,
            "pricing": pricing,
            "cost": cost,
        }
        texts = [block.text for block in message.content if block.type == "text"]
        if message.stop_reason == "refusal" or not texts:
            return AIAttempt(record("refused", "The AI provider refused the request.", **answered))
        return call.validated("".join(texts), answered)


def _usage(envelope: dict[str, Any], model: str):
    """Usage in the catalog's terms, its price snapshot and cost; None when incomplete.

    Anthropic reports uncached input, cache reads and cache writes separately;
    `ProviderUsage.input_tokens` is all three together.
    """
    raw = envelope.get("usage")
    if not isinstance(raw, dict):
        return None, None, None
    try:
        cached = raw.get("cache_read_input_tokens") or 0
        written = raw.get("cache_creation_input_tokens") or 0
        input_tokens = raw["input_tokens"] + cached + written
        usage = ProviderUsage(
            input_tokens=input_tokens,
            cached_input_tokens=cached,
            cache_write_tokens=written,
            output_tokens=raw["output_tokens"],
            total_tokens=input_tokens + raw["output_tokens"],
        )
    except (KeyError, TypeError, ValidationError):
        return None, None, None
    return priced_usage(usage, model)


class ModelRoutedProvider(ContractedTasks):
    """Each call on the adapter that serves its model.

    An adapter is absent when its key is not configured; a call for one of its
    models is then refused as `ProviderNotConfigured`, naming the missing key.
    """

    name = "routed"

    _KEYS: Mapping[AIProviderName, str] = {
        "openai": "OPENAI_API_KEY",
        "anthropic": "ANTHROPIC_API_KEY",
    }

    def __init__(
        self,
        contracts: TaskContracts,
        *,
        default_model: str,
        adapters: Mapping[AIProviderName, ContractedTasks],
    ):
        self._contracts = contracts
        self._default_model = default_model
        self._adapters = dict(adapters)

    def _run(
        self,
        task: str,
        context: StrictModel,
        *,
        model: str | None = None,
        reasoning_effort: str | None = None,
    ) -> AIAttempt[Any]:
        selected = resolved_model(self._contracts, task, model, self._default_model)
        provider = provider_for_model(selected)
        adapter = self._adapters.get(provider)
        if adapter is None:
            raise ProviderNotConfigured(
                f"{selected} needs {self._KEYS[provider]}, which is not configured"
            )
        return adapter._run(task, context, model=selected, reasoning_effort=reasoning_effort)
