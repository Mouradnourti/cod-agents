from types import SimpleNamespace as NS

import pytest
from pydantic import BaseModel

from app.core.config import Settings
from app.llm.client import AnthropicLLM
from app.llm.errors import LLMRefusalError, LLMTruncatedError


class Out(BaseModel):
    v: int


def _usage(i=10, o=5):
    return NS(input_tokens=i, output_tokens=o)


class Recorder:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def __call__(self, **kwargs):
        self.calls.append(kwargs)
        return self.responses.pop(0)


def make(responses_parse=(), responses_create=(), fallback=False):
    settings = Settings(anthropic_model="test-model", llm_refusal_fallback=fallback)
    parse, create = Recorder(responses_parse), Recorder(responses_create)
    client = NS(
        messages=NS(parse=parse, create=create),
        beta=NS(messages=NS(parse=parse, create=create)),
    )
    return AnthropicLLM(settings, client), parse, create


def test_structured_kwargs():
    resp = NS(parsed_output=Out(v=3), model="test-model", usage=_usage(), stop_reason="end_turn")
    llm, parse, _ = make([resp])
    res = llm.structured(system="sys", user="usr", output_model=Out, effort="low", max_tokens=123)
    kw = parse.calls[0]
    assert kw["model"] == "test-model"
    assert kw["output_format"] is Out
    assert kw["output_config"] == {"effort": "low"}
    assert kw["max_tokens"] == 123
    assert kw["messages"] == [{"role": "user", "content": "usr"}]
    for forbidden in ("thinking", "temperature", "top_p", "top_k", "tool_choice", "fallbacks", "betas"):
        assert forbidden not in kw
    assert res.parsed == Out(v=3) and res.input_tokens == 10 and res.output_tokens == 5


def test_structured_refusal_and_truncation():
    llm, _, _ = make([NS(parsed_output=None, stop_reason="refusal", stop_details=NS(category="cyber"), usage=_usage())])
    with pytest.raises(LLMRefusalError) as ei:
        llm.structured(system="s", user="u", output_model=Out)
    assert ei.value.category == "cyber"
    llm, _, _ = make([NS(parsed_output=None, stop_reason="max_tokens", usage=_usage())])
    with pytest.raises(LLMTruncatedError):
        llm.structured(system="s", user="u", output_model=Out)


def test_structured_uses_beta_fallback_when_enabled():
    resp = NS(parsed_output=Out(v=1), model="m", usage=_usage(), stop_reason="end_turn")
    llm, parse, _ = make([resp], fallback=True)
    llm.structured(system="s", user="u", output_model=Out)
    kw = parse.calls[0]
    assert kw["betas"] == ["server-side-fallback-2026-07-01"] and kw["fallbacks"] == "default"


def test_web_research_pause_turn_and_error_result():
    ok_result = NS(
        type="web_search_tool_result",
        content=[NS(url="http://a", title="A"), NS(url="http://a", title="A dup"), NS(url="http://b", title="B")],
    )
    err_result = NS(type="web_search_tool_result", content=NS(type="web_search_tool_result_error", error_code="unavailable"))
    first_content = [
        NS(type="text", text="part1 "),
        NS(type="server_tool_use", name="web_search"),
        ok_result,
    ]
    first = NS(content=first_content, stop_reason="pause_turn", model="test-model", usage=_usage(10, 5))
    second = NS(
        content=[NS(type="server_tool_use", name="web_search"), err_result, NS(type="text", text="part2")],
        stop_reason="end_turn", model="test-model", usage=_usage(7, 3),
    )
    llm, _, create = make(responses_create=[first, second])
    notes = llm.web_research(system="s", user="u", max_searches=4, effort="high")

    assert len(create.calls) == 2
    kw = create.calls[0]
    assert kw["model"] == "test-model"
    assert kw["tools"] == [{"type": "web_search_20260209", "name": "web_search", "max_uses": 4}]
    assert kw["output_config"] == {"effort": "high"}
    for forbidden in ("thinking", "temperature", "tool_choice"):
        assert forbidden not in kw
    # continuation appended the assistant content
    assert create.calls[1]["messages"][-1] == {"role": "assistant", "content": first_content}
    assert notes.text == "part1 part2"
    assert [s.url for s in notes.sources] == ["http://a", "http://b"]
    assert notes.searches_used == 2
    assert notes.input_tokens == 17 and notes.output_tokens == 8


def test_web_research_caps_continuations():
    pause = lambda: NS(content=[NS(type="text", text="x")], stop_reason="pause_turn", model="m", usage=_usage())
    llm, _, create = make(responses_create=[pause() for _ in range(10)])
    llm.web_research(system="s", user="u")
    assert len(create.calls) == 4  # 1 initial + 3 continuations
