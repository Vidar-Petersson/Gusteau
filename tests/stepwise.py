"""Scripted answers to every question of a week planned in steps."""

import json
from typing import Any

from gusteau.llm import FakeModel, Reply
from gusteau.planner import PlanContext
from gusteau.preferences import Meal

FRESH = {"Havregrynsgröt", "Omelett"}
MAINS = [  # lunch and dinner, from Sunday
    *("Kycklinggryta", "Kycklinggryta", "Kycklinggryta", "Linssoppa"),
    *("Kycklinggryta", "Linssoppa", "Linssoppa", "Pasta med tomatsås"),
    *("Pasta med tomatsås", "Omelett", "Pasta med tomatsås", "Omelett"),
    *("Omelett", "Pasta med tomatsås"),
]
RECIPES: dict[str, list[tuple[str, str, float, str]]] = {
    "Havregrynsgröt": [("Havregryn", "pantry", 1, "dl"), ("Mjölk", "buy", 2, "dl")],
    "Kycklinggryta": [("Kycklingfilé", "buy", 600, "g"), ("Ris", "buy", 300, "g")],
    "Linssoppa": [("Röda linser", "buy", 300, "g"), ("Gul lök", "buy", 2, "st")],
    "Pasta med tomatsås": [("Pasta", "buy", 400, "g"), ("Krossade tomater", "buy", 800, "g")],
    "Omelett": [("Ägg", "buy", 3, "st"), ("Smör", "buy", 10, "g")],
}


def say(answer: dict[str, Any]) -> Reply:
    return FakeModel.text(json.dumps(answer))


def dishes(*names: str) -> list[dict[str, Any]]:
    return [{"dish": name, "fresh": name in FRESH, "offers": []} for name in names]


def menu(**changes: Any) -> Reply:
    breakfasts, mains = dishes("Havregrynsgröt"), dishes(*dict.fromkeys(MAINS))
    return say({"approach": "Billigt.", "breakfasts": breakfasts, "mains": mains, **changes})


def week(ctx: PlanContext, mains: list[str] = MAINS) -> Reply:
    answer: dict[str, str] = {"summary": "En enkel vecka."}
    number, left = 0, iter(mains)
    for day in ctx.days:
        for meal in Meal:
            number += 1
            dish = "Havregrynsgröt" if meal is Meal.BREAKFAST else next(left)
            answer[f"{number:02}_{day}_{meal}"] = dish
    return say(answer)


def recipe(name: str, portions: int | None = None, times: float = 1, **changes: Any) -> Reply:
    ingredients = [
        {"ingredient": food, "source": source, "total": total * times, "unit": unit}
        for food, source, total, unit in RECIPES[name]
    ]
    answer = {"for_portions": portions or (1 if name in FRESH else 4), "ingredients": ingredients}
    return say({**answer, "minutes": 20, "steps": ["Laga maten."], **changes})


def recipes(times: float = 1) -> list[Reply]:
    """One for every dish. With ``times=2`` they are filling enough for 2,400 kcal a day."""
    return [recipe(name, times=times) for name in ["Havregrynsgröt", *dict.fromkeys(MAINS)]]
