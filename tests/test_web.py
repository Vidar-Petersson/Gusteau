"""The web page, through FastAPI's test client: no server and no network."""

from collections.abc import Generator
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from planning import offer

from gusteau import db
from gusteau.config import Settings
from gusteau.offers import Chain
from gusteau.offers.repository import save_offers
from gusteau.offers.service import now
from gusteau.pantry import add_to_pantry, list_pantry
from gusteau.preferences import Meal, Preferences, Weekday, load_preferences
from gusteau.web import create_app
from gusteau.web.forms import GENERAL, PreferencesForm, to_preferences

SAME_SITE = {"Sec-Fetch-Site": "same-origin"}
HTMX = {**SAME_SITE, "HX-Request": "true"}


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(data_dir=tmp_path / "data")


@pytest.fixture
def client(settings: Settings) -> Generator[TestClient]:
    app = create_app(settings, allowed_hosts=["testserver"])
    with TestClient(app, headers=SAME_SITE, follow_redirects=False) as client:
        yield client


def saved_preferences(settings: Settings) -> Preferences:
    conn = db.connect(settings.db_path)
    try:
        return load_preferences(conn)
    finally:
        conn.close()


def pantry(settings: Settings) -> list[str]:
    conn = db.connect(settings.db_path)
    try:
        return list_pantry(conn)
    finally:
        conn.close()


def form_data(**changes: str | list[str]) -> dict[str, str | list[str]]:
    """The default preferences as a browser would post them, with ``changes``."""
    data: dict[str, str | list[str]] = {
        "people": "1",
        "meals": ["breakfast", "lunch", "dinner"],
        "lunchbox_days": ["monday", "tuesday", "wednesday", "thursday", "friday"],
        "cooking_days": ["sunday", "wednesday"],
        "max_fridge_days": "3",
        "freezer": "on",
        "weekday_minutes": "30",
        "batch_minutes": "120",
        "equipment": "stove, oven, microwave",
        "avoid": "",
        "protein_g_per_day": "",
        "kcal_per_day": "",
        "notes_for_chef": "",
    }
    data.update(changes)
    return data


# --- overview ---------------------------------------------------------------------------


def test_the_overview_counts_offers_and_pantry_items(
    client: TestClient, settings: Settings
) -> None:
    conn = db.connect(settings.db_path)
    today = date.today()
    offers = [
        offer(Chain.COOP, name, "10 kr", valid_to=today + timedelta(days=3))
        for name in ("Pasta", "Ris")
    ]
    save_offers(conn, Chain.COOP, "test", offers, fetched_at=now())
    add_to_pantry(conn, ["Salt"])
    conn.close()
    page = client.get("/").text
    assert "COOP: 2 offers" in page
    assert "ICA: 0 offers" in page
    assert "1 items at home" in page


def test_static_files_are_served(client: TestClient) -> None:
    assert client.get("/static/vendor/htmx.min.js").status_code == 200
    assert client.get("/static/app.css").status_code == 200


# --- preferences -----------------------------------------------------------------------


def test_the_form_shows_the_defaults(client: TestClient) -> None:
    page = client.get("/preferences").text
    assert 'name="people" value="1"' in page
    assert 'name="lunchbox_days" value="monday" checked' in page
    assert 'name="lunchbox_days" value="sunday" >' in page
    assert "How many people each meal is for." in page  # help text from the model


def test_saving_valid_preferences_redirects_and_stores_them(
    client: TestClient, settings: Settings
) -> None:
    data = form_data(people="2", cooking_days=["sunday"], avoid="koriander, lever ,")
    response = client.post("/preferences", data=data)
    assert response.status_code == 303
    assert response.headers["location"] == "/preferences?saved=true"
    saved = saved_preferences(settings)
    assert saved.people == 2
    assert saved.cooking_days == [Weekday.SUNDAY]
    assert saved.avoid == ["koriander", "lever"]
    assert "Preferences saved." in client.get("/preferences?saved=true").text


def test_unticked_switches_and_blank_goals_are_off(client: TestClient, settings: Settings) -> None:
    data = form_data(protein_g_per_day="  ")
    del data["freezer"]
    assert client.post("/preferences", data=data).status_code == 303
    saved = saved_preferences(settings)
    assert saved.freezer is False
    assert saved.protein_g_per_day is None
    assert saved.coop_member is False


def test_invalid_fields_are_shown_again_as_typed(client: TestClient, settings: Settings) -> None:
    response = client.post("/preferences", data=form_data(people="0", kcal_per_day="12"))
    assert response.status_code == 422
    page = response.text
    assert "Not saved" in page
    assert 'name="people" value="0"' in page
    assert 'name="kcal_per_day" value="12"' in page
    assert page.count('aria-invalid="true"') == 2
    assert "greater than or equal to 1" in page
    assert saved_preferences(settings) == Preferences()  # nothing saved


def test_a_rule_across_fields_is_reported_for_the_whole_form(client: TestClient) -> None:
    response = client.post("/preferences", data=form_data(cooking_days=[]))
    assert response.status_code == 422
    assert "Not saved: lunchbox_days needs at least one cooking day" in response.text


def test_the_form_round_trips_preferences() -> None:
    preferences = Preferences(
        people=2,
        meals=[Meal.LUNCH, Meal.DINNER],
        equipment=["stove", "air fryer"],
        kcal_per_day=2500,
        notes_for_chef="Gärna fisk.\nInget starkt.",
    )
    assert to_preferences(PreferencesForm.of(preferences)) == preferences


def test_unknown_choices_are_reported_on_their_field() -> None:
    errors = to_preferences(PreferencesForm(people="1", meals=["brunch"]))
    assert isinstance(errors, dict)
    assert "meals" in errors
    assert GENERAL not in errors


# --- pantry ----------------------------------------------------------------------------


def test_adding_to_the_pantry_without_javascript_redirects(
    client: TestClient, settings: Settings
) -> None:
    response = client.post("/pantry", data={"names": "ris, olivolja"})
    assert response.status_code == 303
    assert pantry(settings) == ["olivolja", "ris"]
    page = client.get("/pantry").text
    assert "<!doctype html>" in page
    assert "olivolja" in page


def test_htmx_gets_only_the_pantry_section_back(client: TestClient, settings: Settings) -> None:
    response = client.post("/pantry", data={"names": "Ägg"}, headers=HTMX)
    assert response.status_code == 200
    assert response.text.lstrip().startswith('<section id="pantry">')
    assert "Added Ägg." in response.text

    response = client.post("/pantry/remove", data={"name": "ägg"}, headers=HTMX)
    assert "Removed ägg." in response.text
    assert pantry(settings) == []


def test_the_pantry_can_be_emptied(client: TestClient, settings: Settings) -> None:
    client.post("/pantry", data={"names": "salt, peppar"})
    response = client.post("/pantry/clear", headers=HTMX)
    assert "Removed 2 items." in response.text
    assert pantry(settings) == []


# --- guards ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    "headers",
    [
        {"Sec-Fetch-Site": "cross-site"},
        {"Sec-Fetch-Site": "same-site"},
        {"Origin": "https://evil.example"},  # an older browser, without Sec-Fetch-Site
    ],
)
def test_changes_from_other_sites_are_refused(settings: Settings, headers: dict[str, str]) -> None:
    app = create_app(settings, allowed_hosts=["testserver"])
    with TestClient(app, headers=headers) as client:
        response = client.post("/pantry", data={"names": "gift"})
    assert response.status_code == 403
    assert pantry(settings) == []


def test_pages_from_other_sites_may_still_be_opened(settings: Settings) -> None:
    app = create_app(settings, allowed_hosts=["testserver"])
    with TestClient(app, headers={"Sec-Fetch-Site": "cross-site"}) as client:
        assert client.get("/pantry").status_code == 200


def test_a_change_typed_by_hand_or_from_the_same_origin_is_accepted(settings: Settings) -> None:
    app = create_app(settings, allowed_hosts=["testserver"])
    with TestClient(app, follow_redirects=False) as client:
        assert client.post("/pantry", data={"names": "a"}).status_code == 303
        origin = {"Origin": "http://testserver"}
        assert client.post("/pantry", data={"names": "b"}, headers=origin).status_code == 303


def test_a_path_meant_for_one_other_site_accepts_only_that_site(settings: Settings) -> None:
    app = create_app(
        settings, allowed_hosts=["testserver"], cross_site={"/pantry": ["https://shop.example"]}
    )
    cross_site = {"Sec-Fetch-Site": "cross-site"}
    with TestClient(app, headers=cross_site, follow_redirects=False) as client:
        friend = {"Origin": "https://shop.example"}
        assert client.post("/pantry", data={"names": "a"}, headers=friend).status_code == 303
        stranger = {"Origin": "https://evil.example"}
        assert client.post("/pantry", data={"names": "b"}, headers=stranger).status_code == 403
        assert client.post("/pantry", data={"names": "c"}).status_code == 403  # no Origin
    assert pantry(settings) == ["a"]


def test_other_host_names_are_refused(settings: Settings) -> None:
    app = create_app(settings)  # only 127.0.0.1 and localhost
    with TestClient(app, base_url="http://rebound.example") as client:
        assert client.get("/").status_code == 400
    with TestClient(app, base_url="http://127.0.0.1:8000") as client:
        assert client.get("/").status_code == 200
