"""provider-neutral model access (story s3.1; arch §3.3).

the generation service depends only on the `ModelClient` protocol defined
here; the pydantic-ai implementation lives in `snorri.model_access.provider`
and is injected by the front end, so core and tests never import a model
library. every real call records model, token count and duration to
`.snorri/telemetry.jsonl` (quality requirements). `FakeClient` is the
deterministic offline double the tests script instead of a real model.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol, cast

from pydantic import BaseModel

#: telemetry file under the disposable `.snorri/` state directory.
TELEMETRY_PATH = ".snorri/telemetry.jsonl"


class NotConfiguredError(Exception):
    """`snorri.toml` has no usable `[model]` provider/model."""


class ModelCallError(Exception):
    """a model call failed: provider trouble, timeout or invalid output.

    the neutral face of whatever the provider library raised; services catch
    this and never import a model library (arch: model access is injected).
    """


@dataclass(frozen=True)
class ModelConfig:
    """the `[model]` section of `snorri.toml`; keys come from env vars only."""

    provider: str
    model: str
    base_url: str | None = None


def load_model_config(config: Mapping[str, Any]) -> ModelConfig:
    """read `[model]` from a parsed `snorri.toml`; raise when incomplete.

    `base_url` is optional and routes generation at an OpenAI-compatible
    endpoint (for example a local mlx server); secrets are never stored here.
    """
    section_value = config.get("model")
    if not isinstance(section_value, Mapping):
        raise NotConfiguredError("snorri.toml has no [model] section")
    section = cast("Mapping[str, Any]", section_value)
    provider = str(section.get("provider") or "").strip()
    model = str(section.get("model") or "").strip()
    if not provider or not model:
        raise NotConfiguredError(
            "snorri.toml [model] needs both provider and model; generation is off until they are set"
        )
    base_url = str(section.get("base_url") or "").strip() or None
    return ModelConfig(provider=provider, model=model, base_url=base_url)


def utc_now() -> str:
    """the current time as an ISO-8601 utc timestamp (seconds precision)."""
    return datetime.now(UTC).isoformat(timespec="seconds")


@dataclass(frozen=True)
class ModelCall:
    """one telemetry line: model, tokens and duration of a single call."""

    ts: str
    provider: str
    model: str
    purpose: str
    ok: bool
    error: str | None
    input_tokens: int | None
    output_tokens: int | None
    duration_ms: int

    def to_json(self) -> str:
        """the telemetry line as json."""
        return json.dumps(asdict(self))


def append_call(root: Path, call: ModelCall) -> None:
    """append one telemetry line to `.snorri/telemetry.jsonl`.

    telemetry is disposable local state (invariant 1): the write is a plain
    append and failures here never break a generation run.
    """
    path = root / TELEMETRY_PATH
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(f"{call.to_json()}\n")
    except OSError:
        pass


class ModelClient(Protocol):
    """one structured completion; the generation service depends on this only."""

    def complete(
        self,
        prompt: str,
        output_type: type[BaseModel],
        *,
        system: str = "",
        purpose: str = "",
    ) -> BaseModel:
        """run one call and return the parsed output against *output_type*."""
        ...


class FakeExhaustedError(Exception):
    """the script for a purpose ran out of outputs."""


@dataclass(frozen=True)
class FakeCall:
    """what the pipeline sent the fake client; tests assert on these."""

    purpose: str
    system: str
    prompt: str


#: appended to a prompt when retrying a rejected draft (generation pipeline).
RETRY_MARKER = "\n\nyour previous draft was rejected:"


class FakeClient:
    """a deterministic, offline model double (arch §3.3).

    scripted outputs are keyed by purpose and returned strictly in call
    order: every call pops the next output, so a pipeline retry — a new
    prompt built from an earlier one plus the retry marker — is answered
    by the next scripted output, exactly like a fresh model call. every
    call is recorded for assertions, and `rewind` puts answers back so a
    test can replay them. the fake never touches the network and writes no
    telemetry.
    """

    def __init__(self, script: Mapping[str, Sequence[BaseModel]]) -> None:
        self._script: dict[str, list[BaseModel]] = {
            purpose: list(outputs) for purpose, outputs in script.items()
        }
        self._history: dict[str, list[tuple[FakeCall, BaseModel]]] = {purpose: [] for purpose in script}
        self.calls: list[FakeCall] = []

    def complete(
        self,
        prompt: str,
        output_type: type[BaseModel],
        *,
        system: str = "",
        purpose: str = "",
    ) -> BaseModel:
        """return the next scripted output for *purpose*; record the call."""
        call = FakeCall(purpose=purpose, system=system, prompt=prompt)
        self.calls.append(call)
        script = self._script.setdefault(purpose, [])
        if not script:
            raise FakeExhaustedError(f"no scripted output left for purpose {purpose!r}")
        output = script.pop(0)
        self._history.setdefault(purpose, []).append((call, output))
        return output

    def rewind(self, purpose: str = "", calls: int = 1) -> None:
        """drop the last *calls* answers for *purpose* (all when empty).

        the dropped answers go back to the front of the script in the order
        they were given, so a replayed prompt is answered again — for
        example a rejected draft whose retry then gets the next answer. the
        recorded calls stay: they are what tests assert on.
        """
        for key in [purpose] if purpose else list(self._history):
            history = self._history.setdefault(key, [])
            recent = history[-calls:]
            if not recent:
                continue
            del history[-len(recent) :]
            self._script.setdefault(key, [])[:0] = [output for _call, output in reversed(recent)]
