from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from planning import OFFERS, START, valid_plan
from typer.testing import CliRunner

from gusteau import __version__, db
from gusteau.cli import app
from gusteau.llm import FakeModel, LoggedModel, Reply, Usage
from gusteau.offers import Chain
from gusteau.offers.repository import save_offers

runner = CliRunner()
NOW = datetime(2026, 12, 19, 18, 0, tzinfo=UTC)


def test_version() -> None:
    result = runner.invoke(app, ["version"])
    assert result.exit_code == 0
    assert result.stdout.strip() == __version__


def test_config_lists_db_path() -> None:
    result = runner.invoke(app, ["config"])
    assert result.exit_code == 0
    assert "db_path" in result.stdout


def test_offers_parse_saved_file() -> None:
    fixture = Path(__file__).parent / "fixtures" / "ica_offers_page.html"
    result = runner.invoke(app, ["offers", "parse", "ica", str(fixture)])
    assert result.exit_code == 0, result.output
    assert "Kycklingfilé" in result.stdout
    assert "4 offers parsed." in result.stdout


FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def ica_only(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    monkeypatch.chdir(tmp_path)  # no stray .env
    monkeypatch.setenv("GUSTEAU_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("GUSTEAU_ICA_STORE_ID", "ica-exempel-123")
    monkeypatch.delenv("GUSTEAU_COOP_LEDGER", raising=False)
    return tmp_path


def test_import_saved_ica_page(ica_only: Path) -> None:
    result = runner.invoke(app, ["offers", "import", "ica", str(FIXTURES / "ica_offers_page.html")])
    assert result.exit_code == 0, result.output
    assert "offers saved" in result.stdout
    assert (ica_only / "data" / "raw" / "ica-ica-exempel-123.html").exists()


def test_import_without_store_configured(ica_only: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GUSTEAU_ICA_STORE_ID")
    result = runner.invoke(app, ["offers", "import", "ica", str(FIXTURES / "ica_offers_page.html")])
    assert result.exit_code == 1
    assert "GUSTEAU_ICA_STORE_ID" in result.output


def test_fetch_explains_how_to_import_ica(ica_only: Path) -> None:
    result = runner.invoke(app, ["offers", "fetch"])
    assert result.exit_code == 0, result.output
    assert "https://www.ica.se/erbjudanden/ica-exempel-123/" in result.stdout
    assert "gusteau offers import ica" in result.stdout


def test_season_lists_produce_for_a_month() -> None:
    result = runner.invoke(app, ["season", "--month", "7"])
    assert result.exit_code == 0, result.output
    assert "In season:" in result.stdout
    assert "Jordgubbar" in result.stdout


@pytest.fixture
def data_dir(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GUSTEAU_DATA_DIR", str(tmp_path / "data"))
    return tmp_path


def test_prefs_edit_saves_valid_changes(data_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def add_people(text: str, suffix: str) -> str:
        return text.replace("people: 1", "people: 2")

    monkeypatch.setattr("gusteau.cli.edit_text", add_people)
    result = runner.invoke(app, ["prefs", "edit"])
    assert result.exit_code == 0, result.output
    assert "Preferences saved." in result.stdout
    assert "people: 2" in runner.invoke(app, ["prefs", "show"]).stdout


def test_prefs_edit_reopens_with_the_error(data_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str] = []

    def fake_editor(text: str, suffix: str) -> str:
        seen.append(text)
        return "people: 0\n" if len(seen) == 1 else "people: 4\n"

    monkeypatch.setattr("gusteau.cli.edit_text", fake_editor)
    result = runner.invoke(app, ["prefs", "edit"], input="y\n")
    assert result.exit_code == 0, result.output
    assert seen[1].startswith("# ERROR: people")
    assert "people: 4" in runner.invoke(app, ["prefs", "show"]).stdout


def test_prefs_edit_without_changes(data_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def unchanged(text: str, suffix: str) -> str:
        return text

    monkeypatch.setattr("gusteau.cli.edit_text", unchanged)
    result = runner.invoke(app, ["prefs", "edit"])
    assert "No changes." in result.stdout


def test_pantry_commands(data_dir: Path) -> None:
    assert "Added: ris, olivolja" in runner.invoke(app, ["pantry", "add", "ris", "olivolja"]).stdout
    assert runner.invoke(app, ["pantry", "list"]).stdout.split() == ["olivolja", "ris"]
    result = runner.invoke(app, ["pantry", "remove", "ris", "mjöl"])
    assert "Not in the pantry: mjöl" in result.output
    assert "Removed 1 items." in runner.invoke(app, ["pantry", "clear"]).stdout
    assert "The pantry is empty." in runner.invoke(app, ["pantry", "list"]).stdout


def test_llm_usage_reports_logged_calls(data_dir: Path) -> None:
    result = runner.invoke(app, ["llm", "usage"])
    assert result.exit_code == 0, result.output
    assert "No model calls in the last 30 days." in result.stdout

    conn = db.connect(data_dir / "data" / "gusteau.db")
    usage = Usage(input_tokens=1_000, output_tokens=500, cache_read_tokens=9_000)
    fake = FakeModel([FakeModel.text("Hi", usage)], backend="claude", model="claude-haiku-5-5")
    LoggedModel(fake, conn, purpose="test").complete(system="", messages=[])
    conn.close()

    result = runner.invoke(app, ["llm", "usage"])
    assert result.exit_code == 0, result.output
    assert "claude:claude-haiku-5-5  1 calls  10,000 tokens in, 9,000 from cache, 500 out" in (
        result.stdout
    )
    assert "$0.0004" in result.stdout


def test_llm_demo_logs_its_calls(data_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeModel(
        [FakeModel.calls(("produce_in_season", {"month": 12})), FakeModel.text("Kale soup.")]
    )

    def make_model(*_: object) -> FakeModel:
        return fake

    monkeypatch.setattr("gusteau.cli.make_model", make_model)
    result = runner.invoke(app, ["llm", "demo", "--month", "12"])
    assert result.exit_code == 0, result.output
    assert "tool call: produce_in_season" in result.stdout
    assert result.stdout.rstrip().endswith("Kale soup.")

    conn = db.connect(data_dir / "data" / "gusteau.db")
    purposes = [row["purpose"] for row in conn.execute("SELECT purpose FROM llm_call")]
    conn.close()
    assert purposes == ["demo", "demo"]


def test_llm_demo_reports_failures(data_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:

    def make_model(*_: object) -> FakeModel:
        return FakeModel([])

    monkeypatch.setattr("gusteau.cli.make_model", make_model)
    result = runner.invoke(app, ["llm", "demo"])
    assert result.exit_code == 1
    assert "FAILED: the fake model has no replies left" in result.output


def save_test_offers(data_dir: Path) -> None:
    conn = db.connect(data_dir / "data" / "gusteau.db")
    for chain in Chain:
        save_offers(conn, chain, "test", [o for o in OFFERS if o.chain is chain], NOW)
    conn.close()


def fake_planner(monkeypatch: pytest.MonkeyPatch, *replies: Reply) -> FakeModel:
    fake = FakeModel(list(replies))

    def make_model(*_: object) -> FakeModel:
        return fake

    monkeypatch.setattr("gusteau.cli.make_model", make_model)
    return fake


def test_plan_new_prints_and_saves_the_plan(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    save_test_offers(data_dir)
    runner.invoke(app, ["pantry", "add", "Havregryn", "Salt"])
    fake_planner(
        monkeypatch, FakeModel.calls(("submit_plan", valid_plan().model_dump(mode="json")))
    )
    result = runner.invoke(app, ["plan", "new", "--start", START.isoformat()])
    assert result.exit_code == 0, result.output
    assert result.stdout.startswith("# Veckomeny 20 december till 26 december 2026")
    assert "Planning 2026-12-20 to 2026-12-26 from 9 offers." in result.stderr
    assert "Saved as plan 1." in result.stderr

    shown = runner.invoke(app, ["plan", "show"])
    assert shown.exit_code == 0, shown.output
    assert shown.stdout == result.stdout

    conn = db.connect(data_dir / "data" / "gusteau.db")
    purposes = [row["purpose"] for row in conn.execute("SELECT purpose FROM llm_call")]
    conn.close()
    assert purposes == ["plan"]


def test_plan_new_needs_offers(data_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = fake_planner(monkeypatch)
    result = runner.invoke(app, ["plan", "new", "--start", "2026-12-20"])
    assert result.exit_code == 1
    assert "No usable offers for 2026-12-20." in result.stderr
    assert fake.requests == []


def test_plan_new_reports_failures(data_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    save_test_offers(data_dir)
    fake_planner(monkeypatch, FakeModel.text("Nej."), FakeModel.text("Nej."))
    result = runner.invoke(app, ["plan", "new", "--start", "2026-12-20"])
    assert result.exit_code == 1
    assert "FAILED: the fake model has no replies left" in result.stderr


def test_plan_show_without_plans(data_dir: Path) -> None:
    result = runner.invoke(app, ["plan", "show"])
    assert result.exit_code == 1
    assert "No plans yet" in result.stderr
    assert runner.invoke(app, ["plan", "show", "3"]).stderr.strip() == "No such plan."


# --- web -------------------------------------------------------------------------------


def run_web(monkeypatch: pytest.MonkeyPatch, *args: str) -> tuple[dict[str, object], str]:
    """Run `gusteau web` with uvicorn replaced; returns what uvicorn got and stderr."""
    called: dict[str, object] = {}

    def fake_run(app: object, host: str, port: int) -> None:
        called.update(app=app, host=host, port=port)

    monkeypatch.setattr("gusteau.cli.uvicorn.run", fake_run)
    result = runner.invoke(app, ["web", *args])
    assert result.exit_code == 0, result.output
    return called, result.stderr


def test_web_listens_on_this_computer_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    called, stderr = run_web(monkeypatch)
    assert (called["host"], called["port"]) == ("127.0.0.1", 8000)
    assert "http://127.0.0.1:8000/" in stderr
    assert "Warning" not in stderr


def test_web_warns_when_others_can_reach_it(monkeypatch: pytest.MonkeyPatch) -> None:
    called, stderr = run_web(monkeypatch, "--host", "0.0.0.0", "--port", "9000")
    assert (called["host"], called["port"]) == ("0.0.0.0", 9000)
    assert "no login" in stderr


def test_web_answers_only_to_the_allowed_hosts(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    called, _ = run_web(monkeypatch, "--host", "0.0.0.0", "--allowed-host", "localhost")
    page = called["app"]
    assert isinstance(page, FastAPI)
    assert TestClient(page, base_url="http://localhost:8000").get("/").status_code == 200
    assert TestClient(page, base_url="http://evil.example").get("/").status_code == 400


def test_backup_copies_the_database_while_it_is_open(data_dir: Path) -> None:
    runner.invoke(app, ["pantry", "add", "Salt"])
    conn = db.connect(data_dir / "data" / "gusteau.db")  # e.g. the web page, still open
    conn.execute("BEGIN")
    conn.execute(
        "INSERT INTO pantry_item (key, name) VALUES ('peppar', 'Peppar')"
    )  # not committed: not copied
    target = data_dir / "backups" / "gusteau.db"
    result = runner.invoke(app, ["backup", str(target)])
    conn.rollback()
    conn.close()
    assert result.exit_code == 0, result.output
    copy = db.connect(target)
    assert [row["name"] for row in copy.execute("SELECT name FROM pantry_item")] == ["Salt"]
    copy.close()


def test_backup_needs_a_database(data_dir: Path) -> None:
    result = runner.invoke(app, ["backup", str(data_dir / "copy.db")])
    assert result.exit_code == 1
    assert "Backup failed: no database at" in result.stderr
