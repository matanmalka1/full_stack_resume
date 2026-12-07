"""The Anthropic adapter and the model router, over a scripted HTTP transport.

The SDK client is real; only its transport is replaced, so the request body, the
stream parsing, the outcome classification, sanitization and pricing asserted
here are what a live call would do. No test reaches the network or needs
`ANTHROPIC_API_KEY`.
"""

from __future__ import annotations

import json
from decimal import Decimal

import anthropic
import httpx2
import pytest
from test_provider import ANALYSIS, ANALYSIS_CONTEXT

from cv_engine.application.ai_configuration import execution_cost, provider_for_model
from cv_engine.application.errors import ProviderNotConfigured
from cv_engine.infrastructure.anthropic_provider import AnthropicProvider, ModelRoutedProvider

CONTEXT = ANALYSIS_CONTEXT
USAGE = {
    "input_tokens": 100,
    "cache_read_input_tokens": 2_000,
    "cache_creation_input_tokens": 0,
    "output_tokens": 50,
}


def _sse(text: str, *, stop_reason: str = "end_turn", model: str = "claude-opus-5-5") -> bytes:
    events = [
        (
            "message_start",
            {
                "type": "message_start",
                "message": {
                    "id": "msg_1",
                    "type": "message",
                    "role": "assistant",
                    "model": model,
                    "content": [],
                    "stop_reason": None,
                    "stop_sequence": None,
                    "usage": {**USAGE, "output_tokens": 1},
                },
            },
        ),
        (
            "content_block_start",
            {
                "type": "content_block_start",
                "index": 0,
                "content_block": {"type": "thinking", "thinking": "", "signature": ""},
            },
        ),
        (
            "content_block_delta",
            {
                "type": "content_block_delta",
                "index": 0,
                "delta": {"type": "signature_delta", "signature": "sig"},
            },
        ),
        ("content_block_stop", {"type": "content_block_stop", "index": 0}),
        (
            "content_block_start",
            {
                "type": "content_block_start",
                "index": 1,
                "content_block": {"type": "text", "text": ""},
            },
        ),
        (
            "content_block_delta",
            {
                "type": "content_block_delta",
                "index": 1,
                "delta": {"type": "text_delta", "text": text},
            },
        ),
        ("content_block_stop", {"type": "content_block_stop", "index": 1}),
        (
            "message_delta",
            {
                "type": "message_delta",
                "delta": {"stop_reason": stop_reason, "stop_sequence": None},
                "usage": {"output_tokens": USAGE["output_tokens"]},
            },
        ),
        ("message_stop", {"type": "message_stop"}),
    ]
    return "".join(f"event: {name}\ndata: {json.dumps(data)}\n\n" for name, data in events).encode()


class Script:
    def __init__(self, *answers: httpx2.Response | Exception):
        self.answers = list(answers)
        self.requests: list[dict] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(json.loads(request.content))
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def _stream(body: bytes) -> httpx2.Response:
    return httpx2.Response(200, headers={"content-type": "text/event-stream"}, content=body)


def _provider(task_contracts, script: Script) -> AnthropicProvider:
    client = anthropic.Anthropic(
        api_key="test-key",
        max_retries=0,
        http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(script)),
    )
    return AnthropicProvider(task_contracts, default_model="claude-opus-5-5", client=client)


def test_a_claude_call_sends_structured_output_and_parses_the_proposal(task_contracts) -> None:
    script = Script(_stream(_sse(ANALYSIS.model_dump_json())))
    attempt = _provider(task_contracts, script).propose_analysis(
        CONTEXT, model="claude-opus-5-5", reasoning_effort="high"
    )

    assert attempt.record.outcome == "succeeded"
    assert attempt.proposal == ANALYSIS
    assert attempt.record.provider == "anthropic"
    assert attempt.record.model == "claude-opus-5-5"

    body = script.requests[0]
    assert body["model"] == "claude-opus-5-5"
    assert body["stream"] is True
    assert "thinking" not in body
    assert body["output_config"]["effort"] == "high"
    schema = body["output_config"]["format"]["schema"]
    assert body["output_config"]["format"]["type"] == "json_schema"
    assert schema["additionalProperties"] is False
    assert sorted(schema["required"]) == sorted(schema["properties"])
    assert body["system"][0]["text"] == task_contracts.prompt_text
    assert json.loads(body["messages"][0]["content"])["task"] == "propose_analysis"

    # Hidden reasoning is never preserved.
    kept = json.dumps(attempt.record.sanitized_response)
    assert '"thinking"' not in kept and "sig" not in kept


def test_claude_usage_counts_every_input_token_once_and_is_priced(task_contracts) -> None:
    script = Script(_stream(_sse(ANALYSIS.model_dump_json(), model="claude-sonnet-5")))
    record = (
        _provider(task_contracts, script).propose_analysis(CONTEXT, model="claude-sonnet-5").record
    )

    assert record.usage is not None
    assert record.usage.input_tokens == 2_100
    assert record.usage.cached_input_tokens == 2_000
    assert record.usage.cache_write_tokens == 0
    assert record.usage.total_tokens == 2_150
    assert record.pricing is not None
    assert record.pricing.version.startswith("anthropic-")
    assert record.cost is not None
    # 100 x $2 + 2,000 x $0.20 per million input; 50 x $10 per million output.
    assert Decimal(record.cost.input_usd) == Decimal("0.0006")
    assert Decimal(record.cost.output_usd) == Decimal("0.0005")


def test_a_refusal_is_recorded_as_refused(task_contracts) -> None:
    script = Script(_stream(_sse("", stop_reason="refusal")))
    attempt = _provider(task_contracts, script).propose_analysis(CONTEXT)
    assert attempt.record.outcome == "refused"
    assert attempt.proposal is None


def test_output_outside_the_schema_is_a_schema_violation(task_contracts) -> None:
    script = Script(_stream(_sse('{"track": "nope"}')))
    attempt = _provider(task_contracts, script).propose_analysis(CONTEXT)
    assert attempt.record.outcome == "schema_violation"
    assert attempt.proposal is None


@pytest.mark.parametrize(
    ("answer", "outcome"),
    [
        (
            httpx2.Response(
                429,
                headers={"retry-after": "7"},
                json={"type": "error", "error": {"type": "rate_limit_error", "message": "x"}},
            ),
            "rate_limited",
        ),
        (
            httpx2.Response(
                400,
                json={"type": "error", "error": {"type": "billing_error", "message": "x"}},
            ),
            "quota_exhausted",
        ),
        (
            httpx2.Response(
                529,
                json={"type": "error", "error": {"type": "overloaded_error", "message": "x"}},
            ),
            "http_error",
        ),
        (httpx2.ConnectError("refused"), "outcome_unknown"),
        (httpx2.ReadTimeout("slow"), "outcome_unknown"),
    ],
)
def test_every_failure_is_one_classified_attempt_and_never_retried(
    task_contracts, answer, outcome
) -> None:
    script = Script(answer)
    attempt = _provider(task_contracts, script).propose_analysis(CONTEXT)
    assert attempt.record.outcome == outcome
    assert len(script.requests) == 1
    if outcome == "rate_limited":
        assert attempt.record.retry_after_seconds == 7


def test_a_refused_connection_is_not_delivered(task_contracts) -> None:
    error = httpx2.ConnectError("refused")
    error.__cause__ = ConnectionRefusedError()
    attempt = _provider(task_contracts, Script(error)).propose_analysis(CONTEXT)
    assert attempt.record.outcome == "not_delivered"


def test_the_model_alone_picks_the_provider(task_contracts) -> None:
    assert provider_for_model("claude-opus-5-5") == "anthropic"
    assert provider_for_model("claude-sonnet-5") == "anthropic"
    assert provider_for_model("claude-sonnet-5-5") == "anthropic"
    assert provider_for_model("gpt-5.6-terra") == "openai"

    script = Script(_stream(_sse(ANALYSIS.model_dump_json())))
    router = ModelRoutedProvider(
        task_contracts,
        default_model="gpt-5.6-terra",
        adapters={"anthropic": _provider(task_contracts, script)},
    )
    assert router.propose_analysis(CONTEXT, model="claude-opus-5-5").record.provider == "anthropic"
    with pytest.raises(ProviderNotConfigured, match="OPENAI_API_KEY"):
        router.propose_analysis(CONTEXT)


def test_claude_has_no_long_context_premium() -> None:
    cost = execution_cost(
        "claude-opus-5-5",
        input_tokens=500_000,
        cached_input_tokens=0,
        cache_write_tokens=0,
        output_tokens=0,
    )
    assert cost is not None
    assert Decimal(cost["input_usd"]) == Decimal("2")
