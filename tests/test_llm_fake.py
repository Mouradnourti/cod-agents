import pytest
from pydantic import BaseModel

from app.core.schemas import Source
from app.llm.client import ResearchNotes
from app.llm.fake import FakeLLM


class Foo(BaseModel):
    x: int


class Bar(BaseModel):
    y: str


def test_structured_canned_and_callable_and_calls_recorded():
    llm = FakeLLM({Foo: Foo(x=1), Bar: lambda user: Bar(y=user.upper())})
    assert llm.structured(system="s", user="u", output_model=Foo).parsed == Foo(x=1)
    assert llm.structured(system="s", user="abc", output_model=Bar).parsed.y == "ABC"
    assert [c["output_model"] for c in llm.calls] == ["Foo", "Bar"]
    assert llm.calls[0]["method"] == "structured"


def test_missing_response_raises_clear_keyerror():
    with pytest.raises(KeyError, match="Foo"):
        FakeLLM().structured(system="s", user="u", output_model=Foo)


def test_web_research():
    notes = ResearchNotes(text="t", sources=[Source(title="a", url="http://a")], model="fake")
    llm = FakeLLM(research_notes=notes)
    assert llm.web_research(system="s", user="u") is notes
    assert llm.calls[0]["method"] == "web_research"
    with pytest.raises(KeyError):
        FakeLLM().web_research(system="s", user="u")
