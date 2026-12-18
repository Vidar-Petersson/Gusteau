"""Saved plans on the web page, and ticking off the shopping list."""

from collections.abc import Generator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from planning import START, catalogue, valid_plan

from gusteau import db
from gusteau.config import Settings
from gusteau.planner import SavedPlan, save_plan
from gusteau.planner.agent import used_offers
from gusteau.planner.render import plan_view, render_plan
from gusteau.planner.store import bought_items, list_plans, mark_bought
from gusteau.preferences import Preferences
from gusteau.web import create_app

SAME_SITE = {"Sec-Fetch-Site": "same-origin"}
HTMX = {**SAME_SITE, "HX-Request": "true"}
NOW = datetime(2026, 12, 19, 18, 0, tzinfo=UTC)


def a_plan() -> SavedPlan:
    cat = catalogue()
    plan = valid_plan(cat)
    return SavedPlan(
        start=START,
        source="fake:scripted",
        plan=plan,
        offers=used_offers(plan, cat),
        preferences=Preferences(),
    )


def first_offer_key() -> str:
    return plan_view(a_plan()).shopping[0].items[0].key


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(data_dir=tmp_path / "data")


@pytest.fixture
def plan_id(settings: Settings) -> int:
    conn = db.connect(settings.db_path)
    try:
        return save_plan(conn, a_plan(), now=NOW)
    finally:
        conn.close()


@pytest.fixture
def client(settings: Settings) -> Generator[TestClient]:
    app = create_app(settings, allowed_hosts=["testserver"])
    with TestClient(app, headers=SAME_SITE, follow_redirects=False) as client:
        yield client


def bought(settings: Settings, plan_id: int) -> set[str]:
    conn = db.connect(settings.db_path)
    try:
        return bought_items(conn, plan_id)
    finally:
        conn.close()


# --- storage ---------------------------------------------------------------------------


def test_plans_are_listed_newest_first(settings: Settings) -> None:
    conn = db.connect(settings.db_path)
    first = save_plan(conn, a_plan(), now=NOW)
    second = save_plan(conn, a_plan(), now=NOW)
    listed = list_plans(conn)
    conn.close()
    assert [p.id for p in listed] == [second, first]
    assert listed[0].start == START
    assert listed[0].created_at == NOW
    assert "Kycklinggryta" in listed[0].dishes


def test_bought_items_are_remembered_per_plan(settings: Settings, plan_id: int) -> None:
    conn = db.connect(settings.db_path)
    mark_bought(conn, plan_id, "offer:c1", True)
    mark_bought(conn, plan_id, "offer:c1", True)  # twice is fine
    mark_bought(conn, plan_id, "other:äpple", True)
    mark_bought(conn, plan_id, "other:äpple", False)
    assert bought_items(conn, plan_id) == {"offer:c1"}
    assert bought_items(conn, plan_id + 1) == set()
    conn.close()


def test_shopping_items_have_keys_unique_within_the_plan() -> None:
    keys = [item.key for section in plan_view(a_plan()).shopping for item in section.items]
    assert len(keys) == len(set(keys))
    assert all(key.startswith(("offer:", "other:")) for key in keys)


# --- pages -----------------------------------------------------------------------------


def test_the_list_links_to_each_plan(client: TestClient, plan_id: int) -> None:
    page = client.get("/plans").text
    assert f'<a href="/plans/{plan_id}">2026-12-20</a>' in page
    assert "fake:scripted" in page


def test_no_plans_yet(client: TestClient) -> None:
    assert "No plans yet" in client.get("/plans").text
    assert client.get("/plans/latest").headers["location"] == "/plans"
    assert "No plans yet" in client.get("/").text


def test_the_latest_plan_is_one_click_away(client: TestClient, plan_id: int) -> None:
    assert client.get("/plans/latest").headers["location"] == f"/plans/{plan_id}"
    assert f'<a href="/plans/{plan_id}">' in client.get("/").text


def test_a_plan_shows_the_week_cooking_shopping_and_recipes(
    client: TestClient, plan_id: int
) -> None:
    page = client.get(f"/plans/{plan_id}").text
    assert "Veckomeny 20 december till 26 december 2026" in page
    assert "<th>Frukost</th>" in page
    assert "Summa Coop: 135,91 kr" in page
    assert "Kycklingfilé, ca 900 g: 1 förp (89,90 kr/kg) = ca 80,91 kr" in page
    assert "<summary>Kycklinggryta</summary>" in page
    assert 'aria-pressed="false"' in page
    assert 'aria-pressed="true"' not in page


def test_a_missing_plan_is_a_404(client: TestClient) -> None:
    response = client.get("/plans/99")
    assert response.status_code == 404
    assert "There is no plan 99." in response.text
    assert client.get("/plans/99.md").status_code == 404


def test_a_plan_downloads_as_the_same_markdown(client: TestClient, plan_id: int) -> None:
    response = client.get(f"/plans/{plan_id}.md")
    assert response.headers["content-type"] == "text/markdown; charset=utf-8"
    assert response.text == render_plan(a_plan())


# --- ticking off -----------------------------------------------------------------------


def test_ticking_off_with_htmx_returns_the_line(
    client: TestClient, settings: Settings, plan_id: int
) -> None:
    key = first_offer_key()
    data = {"item": key, "bought": "true"}
    response = client.post(f"/plans/{plan_id}/bought", data=data, headers=HTMX)
    assert response.status_code == 200
    assert response.text.lstrip().startswith("<li>")
    assert 'aria-pressed="true"' in response.text
    assert 'name="bought" value="false"' in response.text  # the next click undoes it
    assert bought(settings, plan_id) == {key}
    assert 'aria-pressed="true"' in client.get(f"/plans/{plan_id}").text


def test_ticking_off_without_javascript_redirects_to_the_list(
    client: TestClient, settings: Settings, plan_id: int
) -> None:
    client.post(f"/plans/{plan_id}/bought", data={"item": "other:äpple", "bought": "true"})
    response = client.post(
        f"/plans/{plan_id}/bought", data={"item": "other:äpple", "bought": "false"}
    )
    assert response.status_code == 303
    assert response.headers["location"] == f"/plans/{plan_id}#shopping"
    assert bought(settings, plan_id) == set()


def test_only_the_plans_own_items_can_be_ticked(client: TestClient, plan_id: int) -> None:
    data = {"item": "offer:c999", "bought": "true"}
    assert client.post(f"/plans/{plan_id}/bought", data=data).status_code == 400
    assert client.post("/plans/99/bought", data=data).status_code == 404
