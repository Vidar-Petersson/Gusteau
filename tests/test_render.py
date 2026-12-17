from decimal import Decimal

import pytest
from planning import START, catalogue, dish, item, offer_id, servings, valid_plan

from gusteau.planner import SavedPlan, WeekPlan
from gusteau.planner.agent import used_offers
from gusteau.planner.render import kronor, render_plan
from gusteau.preferences import Preferences


def saved(plan: WeekPlan | None = None, preferences: Preferences | None = None) -> SavedPlan:
    cat = catalogue()
    plan = plan or valid_plan(cat)
    return SavedPlan(
        start=START,
        source="fake:scripted",
        plan=plan,
        offers=used_offers(plan, cat),
        preferences=preferences or Preferences(),
    )


@pytest.mark.parametrize(
    ("amount", "text"),
    [("25", "25 kr"), ("80.91", "80,91 kr"), ("80.10", "80,10 kr"), ("1234.5", "1 234,50 kr")],
)
def test_kronor(amount: str, text: str) -> None:
    assert kronor(Decimal(amount)) == text


def test_the_week_at_a_glance() -> None:
    text = render_plan(saved())
    assert text.startswith("# Veckomeny 20 december till 26 december 2026\n\nEn enkel vecka.\n")
    assert "| Dag | Frukost | Lunch | Middag |" in text
    assert "| Mån 21/12 | Havregrynsgröt | Kycklinggryta (låda) | Linssoppa |" in text
    assert "| Lör 26/12 | Havregrynsgröt | Ägg och smörgås | Omelett |" in text


def test_cooking_days_and_fresh_meals() -> None:
    text = render_plan(saved())
    assert "- **Söndag 20/12** (60 min): Kycklinggryta (4 portioner)" in text
    assert "- **Görs färskt vid måltiden:** Havregrynsgröt (10 min), Omelett (15 min)" in text


def test_portions_beyond_the_fridge_limit_are_frozen() -> None:
    later = {
        "Kycklinggryta": servings(
            "sunday dinner", "monday lunch", "tuesday lunch", "thursday dinner"
        ),
        "Pasta med tomatsås": servings(
            "wednesday dinner", "thursday lunch", "friday lunch", "wednesday lunch"
        ),
    }
    plan = valid_plan()
    dishes = [
        d.model_copy(update={"servings": later[d.name]}) if d.name in later else d
        for d in plan.dishes
    ]
    text = render_plan(saved(plan.model_copy(update={"dishes": dishes})))
    assert "Kycklinggryta (4 portioner); frys 1 portion till torsdag" in text


def test_the_shopping_list_has_a_section_per_store_and_totals() -> None:
    text = render_plan(saved())
    coop = text.index("### Coop")
    ica = text.index("### ICA")
    assert coop < ica
    assert "- [ ] Kycklingfilé, ca 900 g: 1 förp (89,90 kr/kg) = ca 80,91 kr" in text
    assert "- [ ] Pasta, 500 g: 2 förp (2 för 30 kr) = 30 kr (1 extra för att få priset)" in text
    assert "Summa Coop: 135,91 kr" in text
    assert "Summa ICA: 60 kr" in text
    assert "### Övrigt (ordinarie pris, valfri butik)\n- [ ] Äpple: 7 st" in text
    assert "**Erbjudanden totalt: 195,91 kr**, plus 5 varor till ordinarie pris." in text


def test_loose_goods_unpriced_deals_and_member_prices() -> None:
    cat = catalogue(Preferences(coop_member=True))
    plan = WeekPlan(
        summary="",
        dishes=[
            dish(
                "Sallad",
                servings("sunday dinner"),
                [
                    item("Tomater", 450, "g", offer_id(cat, "Tomater")),
                    item("Lösgodis", 1, "st", offer_id(cat, "Lösgodis")),
                ],
            )
        ],
    )
    text = render_plan(saved(plan))
    assert "- [ ] Tomater: 450 g lösvikt (29,90 kr/kg) = 13,46 kr" in text
    assert "- [ ] Lösgodis: 1 st (25 % rabatt), pris okänt" in text
    assert "Summa Coop: 13,46 kr (+ 1 utan känt pris)" in text
    assert "plus 1 erbjudande utan känt pris." in text


def test_recipes_list_ingredients_and_where_they_come_from() -> None:
    text = render_plan(saved())
    assert (
        "### Kycklinggryta\n4 portioner · 60 min · lagas söndag · "
        "äts sön middag, mån lunch, tis lunch, ons lunch\n" in text
    )
    assert "- 600 g Kycklingfilé (Coop, erbjudande)" in text
    assert "- 7 dl Havregryn (skafferiet)" in text
    assert "- 2 st Gul lök\n" in text
    assert "1. Laga maten." in text
    assert "äts ons middag, tor lunch, tor middag, fre lunch" in text  # sorted by day
    assert text.endswith("_Planerad av fake:scripted._\n")
