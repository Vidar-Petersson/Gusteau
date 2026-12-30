"""The interface every backend implements."""

from collections.abc import Sequence
from typing import Any, Protocol

from pydantic import BaseModel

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
        answer: type[BaseModel] | None = None,
    ) -> Reply:
        """The model's next turn. Raises LLMError.

        With ``answer``, the reply's text is JSON that fits that model's schema: the backend
        keeps the model to it word by word, so weak models get the format right too. The
        model does not see the schema, so the prompt must say what the fields mean. Check the
        text with ``parse_answer``, since limits such as ``ge=1`` are not always kept.
        """
        ...
