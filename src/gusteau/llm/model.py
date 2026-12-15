"""The interface every backend implements."""

from collections.abc import Sequence
from typing import Any, Protocol

from gusteau.llm.tools import Tool
from gusteau.llm.types import Message, Reply


class LLMError(RuntimeError):
    """A model could not be reached or did not answer. The message says what to check."""


class ChatModel(Protocol):
    @property
    def backend(self) -> str:
        """Short backend name: "claude", "ollama" or "fake"."""
        ...

    @property
    def model(self) -> str:
        """The model's own name, e.g. "claude-haiku-5-5" or "qwen3:8b"."""
        ...

    def complete(
        self,
        *,
        system: str,
        messages: Sequence[Message],
        tools: Sequence[Tool[Any]] = (),
        max_tokens: int = 16_000,
    ) -> Reply:
        """The model's next turn. Raises LLMError."""
        ...
