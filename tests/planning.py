"""Builders for planner tests: offers, a catalogue and a plan that passes every check."""

from datetime import date

from gusteau.offers.deals import parse_deal_text
from gusteau.offers.models import Chain, Offer
from gusteau.planner import Catalogue, Dish, Ingredient, PlanContext, Serving, Unit, WeekPlan
from gusteau.preferences import Meal, Preferences, Weekday

START = date(2026, 12, 20)
"""A Sunday, the first default cooking day."""
VALID_TO = date(2026, 12, 27)


def offer(
    chain: Chain,
    name: str,
    deal: str,
    package: str | None = None,
    *,
    category: str | None = "Skafferi",
    member_only: bool = False,
    valid_from: date | None = None,
    valid_to: date = VALID_TO,
) -> Offer:
    return Offer(
        chain=chain,
        store_id="test",
        offer_id=name,
        name=name,
        package=package,
        category=category,
        deal=parse_deal_text(deal),
        member_only=member_only,
        valid_from=valid_from,
        valid_to=valid_to,
    )


OFFERS = [
    offer(Chain.COOP, "Kycklingfilé", "89,90 kr/kg", "ca 900 g", category="Kött"),
    offer(Chain.COOP, "Krossade tomater", "3 för 25 kr", "400 g"),
    offer(Chain.COOP, "Pasta", "2 för 30 kr", "500 g"),
    offer(Chain.COOP, "Tomater", "29,90 kr/kg", category="Frukt & grönt"),
    offer(Chain.COOP, "Lösgodis", "25 % rabatt", category="Godis & snacks"),
    offer(Chain.COOP, "Diskborste", "Köp 3 betala för 2", category="Hemmet"),
    offer(Chain.ICA, "Gul lök", "10:-", "1 kg", category="Frukt & grönt"),
    offer(Chain.ICA, "Ägg", "2 för 50 kr", "12-pack", category="Mejeri"),
    offer(Chain.ICA, "Avokado", "10 kr/st", category="Frukt & grönt"),
    offer(Chain.ICA, "Kaffe", "Köp 3 betala för 2", "450 g"),
]


def catalogue(preferences: Preferences | None = None) -> Catalogue:
    return Catalogue.build(OFFERS, START, preferences or Preferences())


def offer_id(cat: Catalogue, name: str) -> str:
    return next(offer_id for offer_id, o in cat.offers.items() if o.name == name)


def context(preferences: Preferences | None = None) -> PlanContext:
    preferences = preferences or Preferences()
    return PlanContext(
        start=START,
        preferences=preferences,
        catalogue=catalogue(preferences),
        pantry=("Havregryn", "Salt", "Olivolja"),
    )


def servings(*slots: str) -> list[Serving]:
    """Servings from "monday lunch"-style strings."""
    result: list[Serving] = []
    for slot in slots:
        day, meal = slot.split()
        result.append(Serving(day=Weekday(day), meal=Meal(meal)))
    return result


def item(name: str, amount: float, unit: str, source: str) -> Ingredient:
    return Ingredient(name=name, amount=amount, unit=Unit(unit), source=source)


def dish(
    name: str,
    eaten: list[Serving],
    ingredients: list[Ingredient],
    *,
    cooked_on: Weekday | None = None,
    minutes: int = 20,
    portions: int | None = None,
) -> Dish:
    return Dish(
        name=name,
        portions=len(eaten) if portions is None else portions,
        cooked_on=cooked_on,
        active_minutes=minutes,
        servings=eaten,
        ingredients=ingredients,
        steps=["Laga maten."],
    )


WEEK = ["sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"]


def valid_plan(cat: Catalogue | None = None) -> WeekPlan:
    """A week for one person that passes every check with default preferences."""
    cat = cat or catalogue()
    chicken, tomatoes = offer_id(cat, "Kycklingfilé"), offer_id(cat, "Krossade tomater")
    pasta, onion, eggs = offer_id(cat, "Pasta"), offer_id(cat, "Gul lök"), offer_id(cat, "Ägg")
    return WeekPlan(
        summary="En enkel vecka.",
        dishes=[
            dish(
                "Havregrynsgröt",
                servings(*(f"{day} breakfast" for day in WEEK)),
                [item("Havregryn", 7, "dl", "pantry"), item("Äpple", 7, "st", "buy")],
                minutes=10,
            ),
            dish(
                "Kycklinggryta",
                servings("sunday dinner", "monday lunch", "tuesday lunch", "wednesday lunch"),
                [
                    item("Kycklingfilé", 600, "g", chicken),
                    item("Krossade tomater", 800, "g", tomatoes),
                    item("Gul lök", 2, "st", "buy"),
                    item("Ris", 4, "dl", "buy"),
                ],
                cooked_on=Weekday.SUNDAY,
                minutes=60,
            ),
            dish(
                "Linssoppa",
                servings("monday dinner", "tuesday dinner"),
                [item("Röda linser", 2, "dl", "buy"), item("Gul lök", 300, "g", onion)],
                cooked_on=Weekday.MONDAY,
                minutes=25,
            ),
            dish(
                "Pasta med tomatsås",
                servings("wednesday dinner", "thursday lunch", "friday lunch", "thursday dinner"),
                [item("Pasta", 400, "g", pasta), item("Krossade tomater", 1, "förp", tomatoes)],
                cooked_on=Weekday.WEDNESDAY,
                minutes=40,
            ),
            dish(
                "Omelett",
                servings("friday dinner", "saturday dinner"),
                [item("Ägg", 6, "st", eggs), item("Salt", 1, "krm", "pantry")],
                minutes=15,
            ),
            dish(
                "Ägg och smörgås",
                servings("sunday lunch", "saturday lunch"),
                [item("Ägg", 4, "st", eggs), item("Bröd", 4, "st", "buy")],
                minutes=10,
            ),
        ],
    )
