"""the pydantic-ai implementation of `ModelClient` (story s3.1; arch §3.3).

this is the only module in snorri that imports pydantic-ai; the front end
injects it into the generation service, so core and tests never see it. the
provider comes from `snorri.toml` `[model]`; `base_url` routes generation at
an OpenAI-compatible endpoint (for example a local mlx server). api keys come
from the provider's environment variables only, never from files. every call
records model, tokens and duration as one telemetry line.
"""

from __future__ import annotations

import os
import time
from pathlib import Path

# keep the cli quiet: no banner, no daily version check (set before import).
os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")
os.environ.setdefault("PYDANTIC_AI_NO_VERSION_CHECK", "1")

from pydantic import BaseModel
from pydantic_ai import Agent
from pydantic_ai.exceptions import AgentRunError
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.openai import OpenAIProvider

from snorri.model_access import ModelCall, ModelCallError, ModelConfig, append_call, utc_now


def build_model(config: ModelConfig) -> OpenAIChatModel | str:
    """the pydantic-ai model for a config.

    an OpenAI-compatible endpoint when *base_url* is set, otherwise the
    provider's `provider:model` string.
    """
    if config.base_url:
        return OpenAIChatModel(
            config.model,
            provider=OpenAIProvider(base_url=config.base_url),
        )
    return f"{config.provider}:{config.model}"


class PydanticAiClient:
    """`ModelClient` backed by pydantic-ai; one `complete` is one recorded call.

    output validation retries belong to the generation pipeline (at most two,
    with the errors fed back), so the agent itself never retries.
    """

    def __init__(self, root: Path, config: ModelConfig) -> None:
        self._root = root
        self._config = config

    def _build_agent(self, output_type: type[BaseModel], system: str) -> Agent[object, BaseModel]:
        return Agent(
            build_model(self._config),
            output_type=output_type,
            system_prompt=system,
            retries=0,
        )

    def complete(
        self,
        prompt: str,
        output_type: type[BaseModel],
        *,
        system: str = "",
        purpose: str = "",
    ) -> BaseModel:
        """run one structured call; record telemetry; return the parsed output."""
        agent = self._build_agent(output_type, system)
        started = time.perf_counter()
        try:
            result = agent.run_sync(prompt)
        except AgentRunError as exc:
            append_call(
                self._root,
                ModelCall(
                    ts=utc_now(),
                    provider=self._config.provider,
                    model=self._config.model,
                    purpose=purpose,
                    ok=False,
                    error=str(exc),
                    input_tokens=None,
                    output_tokens=None,
                    duration_ms=int((time.perf_counter() - started) * 1000),
                ),
            )
            raise ModelCallError(str(exc)) from exc
        append_call(
            self._root,
            ModelCall(
                ts=utc_now(),
                provider=self._config.provider,
                model=self._config.model,
                purpose=purpose,
                ok=True,
                error=None,
                input_tokens=result.usage.input_tokens,
                output_tokens=result.usage.output_tokens,
                duration_ms=int((time.perf_counter() - started) * 1000),
            ),
        )
        return result.output
