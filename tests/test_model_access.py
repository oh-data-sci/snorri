"""tests for the model access layer (story s3.1).

offline by design: the fake client and stubbed agents mean no test here
touches the network or needs an api key.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import BaseModel

from snorri.model_access import (
    RETRY_MARKER,
    TELEMETRY_PATH,
    FakeCall,
    FakeClient,
    FakeExhaustedError,
    ModelCall,
    ModelCallError,
    ModelConfig,
    NotConfiguredError,
    load_model_config,
    utc_now,
)
from snorri.model_access import provider as provider_module
from snorri.model_access.provider import PydanticAiClient, build_model


class Draft(BaseModel):
    """a tiny scripted output type."""

    name: str


class Review(BaseModel):
    """a second output type, for purpose-keyed scripts."""

    issues: list[str] = []


def _config() -> dict[str, object]:
    return {"model": {"provider": "openai", "model": "test-model", "base_url": "http://x/v1"}}


def test_load_model_config_reads_all_keys() -> None:
    config = load_model_config(_config())
    assert config == ModelConfig(provider="openai", model="test-model", base_url="http://x/v1")


def test_load_model_config_base_url_optional() -> None:
    config = load_model_config({"model": {"provider": "ollama", "model": "llama3"}})
    assert config.base_url is None


@pytest.mark.parametrize(
    "toml_config",
    [
        {},
        {"model": {}},
        {"model": {"provider": "", "model": "x"}},
        {"model": {"provider": "openai", "model": "  "}},
        {"model": "not-a-section"},
    ],
)
def test_load_model_config_incomplete_raises(toml_config: dict[str, object]) -> None:
    with pytest.raises(NotConfiguredError, match=r"\[model\]"):
        load_model_config(toml_config)


def test_utc_now_is_iso_utc() -> None:
    assert utc_now().endswith("+00:00")


def test_model_call_json_has_tokens_and_duration() -> None:
    line = json.loads(
        ModelCall(
            ts="2026-12-28T00:00:00+00:00",
            provider="openai",
            model="m",
            purpose="draft",
            ok=True,
            error=None,
            input_tokens=10,
            output_tokens=5,
            duration_ms=120,
        ).to_json()
    )
    assert line["model"] == "m"
    assert line["input_tokens"] == 10
    assert line["output_tokens"] == 5
    assert line["duration_ms"] == 120
    assert line["ok"] is True


def test_append_call_writes_telemetry_file(tmp_path: Path) -> None:
    root = tmp_path
    call = ModelCall(
        ts=utc_now(),
        provider="p",
        model="m",
        purpose="draft",
        ok=True,
        error=None,
        input_tokens=1,
        output_tokens=2,
        duration_ms=3,
    )
    provider_module.append_call(root, call)
    lines = (root / TELEMETRY_PATH).read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    assert json.loads(lines[0])["duration_ms"] == 3


def test_fake_client_returns_scripted_outputs_per_purpose() -> None:
    client = FakeClient({"draft": [Draft(name="a"), Draft(name="b")], "review": [Review()]})
    first = client.complete("prompt 1", Draft, purpose="draft")
    second = client.complete("prompt 2", Draft, purpose="draft")
    review = client.complete("prompt 3", Review, purpose="review")
    assert isinstance(first, Draft)
    assert first.name == "a"
    assert isinstance(second, Draft)
    assert second.name == "b"
    assert isinstance(review, Review)


def test_fake_client_records_calls() -> None:
    client = FakeClient({"draft": [Draft(name="a")]})
    client.complete("the prompt", Draft, system="sys", purpose="draft")
    assert client.calls == [FakeCall(purpose="draft", system="sys", prompt="the prompt")]


def test_fake_client_exhausted_raises() -> None:
    client = FakeClient({"draft": [Draft(name="a")]})
    client.complete("x", Draft, purpose="draft")
    with pytest.raises(FakeExhaustedError, match="review"):
        client.complete("x", Review, purpose="review")


def test_fake_client_retry_gets_the_next_scripted_output() -> None:
    client = FakeClient({"draft": [Draft(name="a"), Draft(name="b")]})
    first = client.complete("x", Draft, purpose="draft")
    retry = client.complete(f"x{RETRY_MARKER}\nfix it", Draft, purpose="draft")
    assert isinstance(first, Draft)
    assert isinstance(retry, Draft)
    assert first.name == "a"
    assert retry.name == "b"  # a retry is a fresh call: the script advances
    assert len(client.calls) == 2


def test_fake_client_rewind_drops_the_last_call() -> None:
    client = FakeClient({"draft": [Draft(name="a"), Draft(name="b")]})
    client.complete("x", Draft, purpose="draft")
    client.rewind("draft")
    client.complete("x", Draft, purpose="draft")  # repeat of the same prompt
    advanced = client.complete("y", Draft, purpose="draft")  # script continues
    assert advanced == Draft(name="b")
    assert [call.prompt for call in client.calls] == ["x", "x", "y"]


def test_build_model_uses_openai_compatible_endpoint() -> None:
    model = build_model(ModelConfig(provider="openai", model="mlx/x", base_url="http://h/v1"))
    assert isinstance(model, provider_module.OpenAIChatModel)


def test_build_model_falls_back_to_provider_string() -> None:
    model = build_model(ModelConfig(provider="anthropic", model="claude-x"))
    assert model == "anthropic:claude-x"


class _StubAgent:
    """stands in for pydantic_ai.Agent: returns a stub result or a stub failure."""

    fail_with: Exception | None = None

    def __init__(
        self, model: object, *, output_type: type[BaseModel], system_prompt: str, retries: int
    ) -> None:
        assert output_type is Draft
        assert retries == 0  # the pipeline owns retries, not the agent

    def run_sync(self, prompt: str) -> SimpleNamespace:
        if _StubAgent.fail_with is not None:
            raise _StubAgent.fail_with
        return SimpleNamespace(
            output=Draft(name="stubbed"),
            usage=SimpleNamespace(input_tokens=11, output_tokens=7),
        )


def test_pydantic_ai_client_returns_output_and_records_telemetry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _StubAgent.fail_with = None
    monkeypatch.setattr(provider_module, "Agent", _StubAgent)
    client = PydanticAiClient(tmp_path, ModelConfig(provider="openai", model="m"))
    output = client.complete("make one", Draft, purpose="draft")
    assert isinstance(output, Draft)
    assert output.name == "stubbed"
    lines = [
        json.loads(line) for line in (tmp_path / TELEMETRY_PATH).read_text(encoding="utf-8").splitlines()
    ]
    assert len(lines) == 1
    assert lines[0]["ok"] is True
    assert lines[0]["input_tokens"] == 11
    assert lines[0]["output_tokens"] == 7
    assert lines[0]["purpose"] == "draft"
    assert lines[0]["duration_ms"] >= 0


def test_pydantic_ai_client_records_failures_and_reraises(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _StubAgent.fail_with = provider_module.AgentRunError("boom")
    monkeypatch.setattr(provider_module, "Agent", _StubAgent)
    client = PydanticAiClient(tmp_path, ModelConfig(provider="openai", model="m"))
    with pytest.raises(ModelCallError, match="boom"):
        client.complete("make one", Draft, purpose="draft")
    lines = [
        json.loads(line) for line in (tmp_path / TELEMETRY_PATH).read_text(encoding="utf-8").splitlines()
    ]
    assert lines[0]["ok"] is False
    assert lines[0]["error"] == "boom"
    _StubAgent.fail_with = None
