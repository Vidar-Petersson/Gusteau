import os
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def ica_page() -> str:
    return (FIXTURES / "ica_offers_page.html").read_text(encoding="utf-8")


@pytest.fixture
def coop_json_text() -> str:
    return (FIXTURES / "coop_sorting_groups.json").read_text(encoding="utf-8")


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Skip tests that call real models unless GUSTEAU_LIVE_TESTS is set."""
    if os.environ.get("GUSTEAU_LIVE_TESTS"):
        return
    skip = pytest.mark.skip(reason="calls a real model; set GUSTEAU_LIVE_TESTS=1 to run")
    for item in items:
        if "live" in item.keywords:
            item.add_marker(skip)
