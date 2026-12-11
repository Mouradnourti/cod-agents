"""LLM abstraction. This is the ONLY module that imports the `anthropic` SDK."""
import logging
from typing import Any, Generic, Protocol, TypeVar

import anthropic
from pydantic import BaseModel

from app.core.config import Settings, get_settings
from app.core.schemas import Source
from app.llm.errors import LLMError, LLMRefusalError, LLMTruncatedError

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

WEB_SEARCH_TOOL_TYPE = "web_search_20260209"
FALLBACK_BETA = "server-side-fallback-2026-07-01"
MAX_PAUSE_CONTINUATIONS = 3


class LLMResult(BaseModel, Generic[T]):
    parsed: T
    model: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    stop_reason: str | None = None


class ResearchNotes(BaseModel):
    text: str
    sources: list[Source]
    searches_used: int = 0
    model: str
    input_tokens: int | None = None
    output_tokens: int | None = None


class LLMClient(Protocol):
    def structured(
        self, *, system: str, user: str, output_model: type[T],
        effort: str = "medium", max_tokens: int = 16000,
    ) -> LLMResult[T]: ...

    def web_research(
        self, *, system: str, user: str, max_searches: int = 5, effort: str = "high",
    ) -> ResearchNotes: ...


def _get(obj: Any, name: str, default: Any = None) -> Any:
    """Attribute-or-key access so SDK objects and plain dicts both work."""
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


class AnthropicLLM:
    def __init__(self, settings: Settings | None = None, client: Any | None = None):
        self.settings = settings or get_settings()
        self.client = client or anthropic.Anthropic(api_key=self.settings.anthropic_api_key)

    # -- helpers ---------------------------------------------------------
    def _use_fallback(self) -> bool:
        # The installed SDK (anthropic>=2.16) exposes `fallbacks` on client.beta.messages.*
        # (verified with inspect.signature); require the beta resource to exist.
        return bool(self.settings.llm_refusal_fallback) and hasattr(
            getattr(self.client, "beta", None), "messages"
        )

    def _fallback_kwargs(self) -> dict[str, Any]:
        return {"betas": [FALLBACK_BETA], "fallbacks": "default"}

    def _check_stop(self, response: Any) -> None:
        stop_reason = _get(response, "stop_reason")
        if stop_reason == "refusal":
            details = _get(response, "stop_details")
            category = _get(details, "category") if details is not None else None
            raise LLMRefusalError(category)
        if stop_reason == "max_tokens":
            raise LLMTruncatedError("Model output was truncated (max_tokens reached)")

    # -- API -------------------------------------------------------------
    def structured(
        self, *, system: str, user: str, output_model: type[T],
        effort: str = "medium", max_tokens: int = 16000,
    ) -> LLMResult[T]:
        # No `thinking`, no temperature/top_p/top_k, no forced tool_choice (see spec §4).
        kwargs: dict[str, Any] = dict(
            model=self.settings.anthropic_model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": user}],
            output_format=output_model,
            output_config={"effort": effort},
        )
        try:
            if self._use_fallback():
                response = self.client.beta.messages.parse(**kwargs, **self._fallback_kwargs())
            else:
                response = self.client.messages.parse(**kwargs)
        except anthropic.APIError as e:
            raise LLMError(f"Anthropic API error: {e}") from e
        self._check_stop(response)
        parsed = _get(response, "parsed_output")
        if parsed is None:
            raise LLMError("Model returned no parsed output")
        usage = _get(response, "usage")
        return LLMResult[output_model](  # type: ignore[valid-type]
            parsed=parsed,
            model=_get(response, "model") or self.settings.anthropic_model,
            input_tokens=_get(usage, "input_tokens"),
            output_tokens=_get(usage, "output_tokens"),
            stop_reason=_get(response, "stop_reason"),
        )

    def web_research(
        self, *, system: str, user: str, max_searches: int = 5, effort: str = "high",
    ) -> ResearchNotes:
        messages: list[dict[str, Any]] = [{"role": "user", "content": user}]
        texts: list[str] = []
        sources: dict[str, Source] = {}
        searches = 0
        in_tok = out_tok = 0
        model = self.settings.anthropic_model

        for _ in range(MAX_PAUSE_CONTINUATIONS + 1):
            kwargs: dict[str, Any] = dict(
                model=self.settings.anthropic_model,
                max_tokens=16000,
                system=system,
                messages=messages,
                tools=[{"type": WEB_SEARCH_TOOL_TYPE, "name": "web_search", "max_uses": max_searches}],
                output_config={"effort": effort},
            )
            try:
                if self._use_fallback():
                    response = self.client.beta.messages.create(**kwargs, **self._fallback_kwargs())
                else:
                    response = self.client.messages.create(**kwargs)
            except anthropic.APIError as e:
                raise LLMError(f"Anthropic API error: {e}") from e

            self._check_stop(response)
            model = _get(response, "model") or model
            usage = _get(response, "usage")
            in_tok += _get(usage, "input_tokens", 0) or 0
            out_tok += _get(usage, "output_tokens", 0) or 0

            for block in _get(response, "content", []) or []:
                btype = _get(block, "type")
                if btype == "text":
                    texts.append(_get(block, "text", "") or "")
                elif btype == "server_tool_use" and _get(block, "name") == "web_search":
                    searches += 1
                elif btype == "web_search_tool_result":
                    content = _get(block, "content")
                    if isinstance(content, list):
                        for r in content:
                            url = _get(r, "url")
                            if url and url not in sources:
                                sources[url] = Source(title=_get(r, "title") or url, url=url)
                    else:
                        logger.warning(
                            "web_search_tool_result error: %s", _get(content, "error_code", "unknown")
                        )

            if _get(response, "stop_reason") == "pause_turn":
                messages.append({"role": "assistant", "content": _get(response, "content")})
                continue
            break

        return ResearchNotes(
            text="".join(texts).strip(),
            sources=list(sources.values()),
            searches_used=searches,
            model=model,
            input_tokens=in_tok or None,
            output_tokens=out_tok or None,
        )
