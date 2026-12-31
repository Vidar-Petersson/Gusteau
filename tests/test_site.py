"""The demo page in ``site/`` is written by hand, so check what is easy to get wrong."""

import re
from decimal import Decimal
from html.parser import HTMLParser
from pathlib import Path

SITE = Path(__file__).parent.parent / "site"


class Page(HTMLParser):
    """Collects ids, links, the meals of the week and the prices of the shopping list."""

    def __init__(self) -> None:
        super().__init__()
        self.ids: list[str] = []
        self.links: list[str] = []
        self.loaded: list[str] = []
        self.days: list[list[str]] = []
        self.lists: list[tuple[Decimal, list[Decimal]]] = []
        self._in_price = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        found = dict(attrs)
        if (name := found.get("id")) is not None:
            self.ids.append(name)
        if (href := found.get("href")) is not None:
            (self.loaded if tag in ("link", "image") else self.links).append(href)
        if (src := found.get("src")) is not None:
            self.loaded.append(src)
        if meals := found.get("data-meals"):
            self.days.append(meals.split())
        if tag == "ul" and (total := found.get("data-total")):
            self.lists.append((Decimal(total), []))
        self._in_price = tag == "b"

    def handle_endtag(self, tag: str) -> None:
        self._in_price = False

    def handle_data(self, data: str) -> None:
        if self._in_price and re.fullmatch(r"\d+\.\d\d", data):
            self.lists[-1][1].append(Decimal(data))


def read_page() -> tuple[str, Page]:
    text = (SITE / "index.html").read_text(encoding="utf-8")
    page = Page()
    page.feed(text)
    return text, page


def test_the_shopping_list_adds_up() -> None:
    text, page = read_page()
    assert len(page.lists) == 2
    for total, prices in page.lists:
        assert sum(prices) == total
        assert f"<b>{total} kr</b>" in text
    assert f"The shopping list, {sum(total for total, _ in page.lists)} kr" in text


def test_every_meal_of_the_week_leads_to_its_recipe() -> None:
    _, page = read_page()
    assert [len(meals) for meals in page.days] == [3] * 7
    meals = [f"#{dish}-recipe" for meals in page.days for dish in meals]
    assert [link for link in page.links if link.endswith("-recipe")] == meals


def test_the_energy_bars_match_their_figures() -> None:
    text, _ = read_page()
    bars = re.findall(r'--w:([\d.]+)%">([\d,]+) kcal', text)
    assert len(bars) == 2
    for width, kcal in bars:
        share = Decimal(kcal.replace(",", "")) / 2800 * 100
        assert Decimal(width) == share.quantize(Decimal("0.1"))


def test_ids_and_links_within_the_page() -> None:
    _, page = read_page()
    assert len(page.ids) == len(set(page.ids))
    assert {link[1:] for link in page.links if link.startswith("#")} <= set(page.ids)


def test_everything_loaded_comes_from_the_site_itself() -> None:
    _, page = read_page()
    css = (SITE / "style.css").read_text(encoding="utf-8")
    loaded = page.loaded + re.findall(r"url\((.+?)\)", css)
    assert "style.css" in loaded
    for path in loaded:
        assert (SITE / path).is_file(), path
