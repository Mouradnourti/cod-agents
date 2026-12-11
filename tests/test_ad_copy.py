import pytest

from app.agents.ad_copy import AdCopyInput, AdCopyOutput, AgentValidationError, run
from app.agents.ad_copy.schemas import Hook, Scene, VideoScript
from app.core.config import Settings
from app.llm.fake import FakeLLM

INPUT = AdCopyInput(
    product_name="Projector", product_description="Star projector", key_benefits=["7 colors"],
    target_market="ma", language="Darija", video_length_seconds=30,
)


def hook(angle):
    return Hook(text=f"hook {angle}", angle=angle, visual_direction="v")


def scenes(*bounds):
    return [Scene(start_s=a, end_s=b, visual="v", voiceover="vo") for a, b in bounds]


def make_output(hooks=None, scene_list=None, total=30, cta="Pay on delivery") -> AdCopyOutput:
    return AdCopyOutput(
        language="Darija",
        hooks=hooks or [hook("demonstration"), hook("curiosity"), hook("urgency")],
        script=VideoScript(
            format="9:16", total_duration_seconds=total,
            scenes=scene_list or scenes((0, 3), (3, 15), (15, 30)),
        ),
        cta=cta, caption="cap",
    )


def sequenced(*outputs):
    """FakeLLM whose successive structured() calls return the given outputs."""
    it = iter(outputs)
    return FakeLLM(responses={AdCopyOutput: lambda user: next(it)})


def go(llm, audit):
    return run(INPUT, llm=llm, audit=audit, settings=Settings())


def test_valid_first_try(audit):
    llm = sequenced(make_output())
    out = go(llm, audit)
    assert len(out.hooks) == 3
    assert len(llm.calls) == 1
    assert [(e["node_name"], e["status"]) for e in audit.entries] == [
        ("generate", "success"), ("validate", "success")]
    assert INPUT.target_market == "MA"


@pytest.mark.parametrize("bad", [
    make_output(hooks=[hook("demonstration"), hook("curiosity")]),                      # 2 hooks
    make_output(hooks=[hook("urgency"), hook("urgency"), hook("curiosity")]),           # same angles
    make_output(scene_list=scenes((0, 3), (5, 15), (15, 30))),                          # gap
])
def test_invalid_then_valid_retries_with_feedback(audit, bad):
    llm = sequenced(bad, make_output())
    out = go(llm, audit)
    assert len(out.hooks) == 3
    assert len(llm.calls) == 2
    assert "previous attempt was rejected" in llm.calls[1]["user"]
    assert "previous attempt was rejected" not in llm.calls[0]["user"]
    # the concrete validation error text is fed back
    first_validate = [e for e in audit.entries if e["node_name"] == "validate"][0]
    for err in first_validate["output"]["errors"]:
        assert err in llm.calls[1]["user"]
    assert [e["node_name"] for e in audit.entries] == ["generate", "validate", "generate", "validate"]


def test_invalid_twice_raises(audit):
    bad = make_output(hooks=[hook("demonstration")])
    llm = sequenced(bad, bad)
    with pytest.raises(AgentValidationError) as ei:
        go(llm, audit)
    assert ei.value.errors
    assert len(llm.calls) == 2
    last = audit.entries[-1]
    assert last["node_name"] == "validate" and last["status"] == "error"


def test_total_duration_fixed_silently(audit):
    llm = sequenced(make_output(total=99))
    out = go(llm, audit)
    assert out.script.total_duration_seconds == 30
    assert len(llm.calls) == 1  # no retry burned for a cosmetic mismatch


def test_wrong_overall_length_is_an_error(audit):
    llm = sequenced(make_output(scene_list=scenes((0, 3), (3, 10)), total=10), make_output())
    go(llm, audit)
    assert len(llm.calls) == 2
