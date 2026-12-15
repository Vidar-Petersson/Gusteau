"""Build the configured model from settings."""

from gusteau.config import Backend, Settings
from gusteau.llm.claude import ClaudeModel
from gusteau.llm.model import ChatModel
from gusteau.llm.ollama import OllamaModel


def make_model(
    settings: Settings, backend: Backend | None = None, model: str | None = None
) -> ChatModel:
    """The model named in the settings, unless ``backend`` or ``model`` overrides it."""
    backend = backend or settings.llm_backend
    match backend:
        case Backend.CLAUDE:
            key = settings.anthropic_api_key
            return ClaudeModel(
                model or settings.claude_model,
                api_key=key.get_secret_value() if key else None,
                effort=settings.claude_effort,
            )
        case Backend.OLLAMA:
            return OllamaModel(
                model or settings.ollama_model,
                host=settings.ollama_host,
                context_tokens=settings.ollama_context_tokens,
            )
