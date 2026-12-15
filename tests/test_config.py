from pathlib import Path

import pytest

from gusteau.config import Backend, Settings
from gusteau.llm.claude import ClaudeModel
from gusteau.llm.factory import make_model
from gusteau.llm.ollama import OllamaModel


def test_defaults(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)  # make sure no stray .env is picked up
    settings = Settings()
    assert settings.data_dir == Path("data")
    assert settings.db_path == Path("data/gusteau.db")


def test_env_override(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("GUSTEAU_DATA_DIR", str(tmp_path))
    assert Settings().db_path == tmp_path / "gusteau.db"


def test_llm_settings(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    settings = Settings()
    assert settings.llm_backend is Backend.CLAUDE
    assert settings.claude_model == "claude-haiku-5-5"
    assert settings.anthropic_api_key is None

    (tmp_path / ".env").write_text(
        "GUSTEAU_CLAUDE_MODEL=claude-sonnet-5-5\nGUSTEAU_CLAUDE_EFFORT=high\n"
        "ANTHROPIC_API_KEY=sk-ant-test\n",
        encoding="utf-8",
    )
    settings = Settings()
    assert settings.anthropic_api_key is not None
    assert settings.anthropic_api_key.get_secret_value() == "sk-ant-test"
    assert "sk-ant-test" not in repr(settings)

    model = make_model(settings)
    assert isinstance(model, ClaudeModel)
    assert (model.model, model.effort) == ("claude-sonnet-5-5", "high")
    assert make_model(settings, model="claude-opus-5-5").model == "claude-opus-5-5"


def test_ollama_settings(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GUSTEAU_LLM_BACKEND", "ollama")
    monkeypatch.setenv("GUSTEAU_OLLAMA_HOST", "http://desktop.local:11434")
    model = make_model(Settings())
    assert isinstance(model, OllamaModel)
    assert (model.model, model.host) == ("qwen3.5:4b", "http://desktop.local:11434")
