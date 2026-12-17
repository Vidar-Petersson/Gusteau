from planning import START, catalogue, context, offer, offer_id

from gusteau.offers.models import Chain
from gusteau.planner import Catalogue, PlanContext
from gusteau.planner.prompt import offer_line, week_message
from gusteau.preferences import Preferences


def test_an_offer_is_one_line() -> None:
    cat = catalogue()
    chicken = offer_id(cat, "Kycklingfilé")
    line = offer_line(chicken, cat.offers[chicken])
    assert line == f"{chicken} | Kycklingfilé | ca 900 g | 89,90 kr/kg"


def test_brand_comparison_price_and_member_price_are_shown() -> None:
    salmon = offer(Chain.COOP, "Laxfilé", "159 kr/kg", "ca 500 g", member_only=True)
    salmon = salmon.model_copy(update={"brand": "Coop", "comparison_price": "Jfr-pris 159/kg"})
    assert offer_line("c9", salmon) == (
        "c9 | Laxfilé (Coop) | ca 500 g | 159 kr/kg | Jfr-pris 159/kg | member price"
    )


def test_the_week_message_has_dates_preferences_and_offers() -> None:
    preferences = Preferences(
        people=2,
        avoid=["lever"],
        protein_g_per_day=140,
        notes_for_chef="Gillar starkt.\nGärna linser.",
    )
    text = week_message(context(preferences), recent=["Chili", "Lasagne"])
    assert text.startswith(
        "Plan the week from sunday 20 December to saturday 26 December 2026. "
        "Shopping is on sunday 20 December"
    )
    for line in [
        "- People: 2",
        "- Lunchbox days: monday, tuesday, wednesday, thursday, friday",
        "- Batch-cooking days: sunday, wednesday, at most 120 minutes",
        "- Avoid: lever",
        "- Protein: about 140 g a day",
        "- Notes for the chef:\n  Gillar starkt.\n  Gärna linser.",
        '## Pantry (source "pantry")\nHavregryn, Salt, Olivolja',
        "In season: Purjolök",
        "## Dishes from recent weeks\nChili, Lasagne",
        "### Coop\n#### Frukt & grönt\nc1 | Tomater | - | 29,90 kr/kg",
        "### ICA\n#### Frukt & grönt\ni1 | Avokado | - | 10 kr/st",
    ]:
        assert line in text, line
    assert "Diskborste" not in text
    assert "Energy" not in text


def test_an_empty_week_says_so() -> None:
    empty = PlanContext(START, Preferences(), Catalogue({}), ())
    text = week_message(empty, recent=[])
    assert '## Pantry (source "pantry")\nEmpty.' in text
    assert "## Dishes from recent weeks\nNone." in text
    assert text.endswith("No offers this week.")
