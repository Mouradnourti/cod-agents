class LLMError(Exception):
    """Any failure talking to the LLM provider (original exception kept as __cause__)."""


class LLMRefusalError(LLMError):
    """The model refused (stop_reason == "refusal")."""

    def __init__(self, category: str | None = None):
        self.category = category
        super().__init__(f"Model refused the request (category={category or 'unknown'})")


class LLMTruncatedError(LLMError):
    """The output hit max_tokens and is incomplete."""
