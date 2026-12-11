from collections.abc import Callable
from typing import Any

from pydantic import BaseModel

from app.llm.client import LLMResult, ResearchNotes, T

Canned = BaseModel | Callable[[str], BaseModel]


class FakeLLM:
    """Deterministic LLMClient for tests and `--fake` scripts. Never touches the network."""

    def __init__(
        self,
        responses: dict[type[BaseModel], Canned] | None = None,
        research_notes: ResearchNotes | Callable[[str], ResearchNotes] | None = None,
        model: str = "fake-model",
        estimate_tokens: bool = False,
    ):
        # estimate_tokens: report plausible token counts (~4 chars/token) so demo stats are not all zero
        self.model = model
        self.estimate_tokens = estimate_tokens
        self.responses = responses or {}
        self.research_notes = research_notes
        self.calls: list[dict[str, Any]] = []

    def structured(
        self, *, system: str, user: str, output_model: type[T],
        effort: str = "medium", max_tokens: int = 16000,
    ) -> LLMResult[T]:
        self.calls.append(
            {"method": "structured", "system": system, "user": user,
             "output_model": output_model.__name__, "effort": effort}
        )
        if output_model not in self.responses:
            raise KeyError(f"FakeLLM has no canned response for {output_model.__name__}")
        canned = self.responses[output_model]
        parsed = canned(user) if callable(canned) and not isinstance(canned, BaseModel) else canned
        in_tok = out_tok = 0
        if self.estimate_tokens:
            in_tok = max(1, (len(system) + len(user)) // 4)
            out_tok = max(1, len(parsed.model_dump_json()) // 4)
        return LLMResult[output_model](  # type: ignore[valid-type]
            parsed=parsed, model=self.model, input_tokens=in_tok, output_tokens=out_tok,
            stop_reason="end_turn",
        )

    def web_research(
        self, *, system: str, user: str, max_searches: int = 5, effort: str = "high",
    ) -> ResearchNotes:
        self.calls.append(
            {"method": "web_research", "system": system, "user": user,
             "output_model": None, "effort": effort, "max_searches": max_searches}
        )
        if self.research_notes is None:
            raise KeyError("FakeLLM has no canned research_notes for web_research()")
        notes = self.research_notes
        if callable(notes) and not isinstance(notes, BaseModel):
            notes = notes(user)
        if self.model != "fake-model" or self.estimate_tokens:
            update: dict[str, Any] = {"model": self.model}
            if self.estimate_tokens:
                update["input_tokens"] = max(1, (len(system) + len(user)) // 4)
                update["output_tokens"] = max(1, len(notes.text) // 4)
            notes = notes.model_copy(update=update)
        return notes
