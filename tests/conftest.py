from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def ica_page() -> str:
    return (FIXTURES / "ica_offers_page.html").read_text(encoding="utf-8")


@pytest.fixture
def coop_json_text() -> str:
    return (FIXTURES / "coop_sorting_groups.json").read_text(encoding="utf-8")
