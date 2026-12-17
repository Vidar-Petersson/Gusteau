from datetime import date

from planning import START, catalogue, offer

from gusteau.offers.models import Chain
from gusteau.planner import Catalogue
from gusteau.preferences import Preferences


def test_ids_are_short_and_numbered_per_chain() -> None:
    ids = list(catalogue().offers)
    assert ids[0] == "c1"
    assert [i for i in ids if i.startswith("i")] == ["i1", "i2", "i3", "i4"]


def test_offers_are_ordered_by_chain_category_and_name() -> None:
    names = [o.name for o in catalogue().offers.values()]
    assert names[:5] == ["Tomater", "Lösgodis", "Kycklingfilé", "Krossade tomater", "Pasta"]


def test_things_that_are_not_food_are_left_out() -> None:
    names = {o.name for o in catalogue().offers.values()}
    assert "Diskborste" not in names
    assert "Lösgodis" in names


def test_offers_must_be_valid_on_the_first_day() -> None:
    ended = offer(Chain.COOP, "Slut", "10:-", valid_to=date(2026, 12, 19))
    early = offer(Chain.COOP, "Snart", "10:-", valid_from=date(2026, 12, 21))
    today = offer(Chain.COOP, "Nu", "10:-", valid_from=START, valid_to=START)
    cat = Catalogue.build([ended, early, today], START, Preferences())
    assert [o.name for o in cat.offers.values()] == ["Nu"]


def test_member_prices_need_membership() -> None:
    coop = offer(Chain.COOP, "Lax", "159 kr/kg", member_only=True)
    ica = offer(Chain.ICA, "Fläskfilé", "99 kr/kg", member_only=True)
    members = Preferences(coop_member=True)
    assert len(Catalogue.build([coop, ica], START, Preferences())) == 0
    assert [o.name for o in Catalogue.build([coop, ica], START, members).offers.values()] == ["Lax"]


def test_lookup_ignores_case_and_spaces() -> None:
    cat = catalogue()
    assert cat.get(" C1 ") is cat.offers["c1"]
    assert cat.get("c99") is None
