"""Build the configured model from settings."""

from gusteau.config import Backend, Settings
from gusteau.llm.claude import ClaudeModel
from gusteau.llm.model import ChatModel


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
