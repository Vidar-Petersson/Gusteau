import pytest

from gusteau.seasonal import Availability, Category, Produce, load_produce, produce_by_availability


def test_table_loads_and_names_are_unique() -> None:
    produce = load_produce()
    assert len(produce) >= 40
    names = [item.name for item in produce]
    assert len(names) == len(set(names))


def test_every_item_is_in_season_at_least_once() -> None:
    assert all(item.season for item in load_produce())


def test_availability() -> None:
    carrot = next(item for item in load_produce() if item.name == "Morot")
    assert carrot.availability(9) is Availability.SEASON
    assert carrot.availability(2) is Availability.STORED
    assert carrot.availability(6) is Availability.IMPORTED


def test_grouping_covers_every_item_once() -> None:
    groups = produce_by_availability(12)
    assert sum(len(items) for items in groups.values()) == len(load_produce())
    assert "Grönkål" in [item.name for item in groups[Availability.SEASON]]


def test_overlapping_months_are_rejected() -> None:
    with pytest.raises(ValueError, match="both in season and stored"):
        Produce(name="X", name_en="x", category=Category.VEGETABLE, season=[1, 2], stored=[2, 3])


def test_month_out_of_range_is_rejected_in_the_table() -> None:
    with pytest.raises(ValueError):
        Produce(name="X", name_en="x", category=Category.VEGETABLE, season=[13])


@pytest.mark.parametrize("month", [0, 13, -1])
def test_month_out_of_range_is_rejected_in_lookups(month: int) -> None:
    carrot = next(item for item in load_produce() if item.name == "Morot")
    with pytest.raises(ValueError, match="1-12"):
        carrot.availability(month)
    with pytest.raises(ValueError, match="1-12"):
        produce_by_availability(month)
