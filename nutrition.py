"""Single source of truth for the weekly eating plan.

Generates the NUTRITION data block inside nutrition.html, mirroring how
plan.py feeds workout-tracker.html. Edit foods and day templates here, then run:

    python nutrition.py            # rewrites nutrition.html in place

Model
-----
Food      one loggable item with a typical portion and estimated kcal / protein.
Slot      a meal slot (breakfast, lunch, …) with its time, rationale and the
          foods offered, best fit first. ``met`` marks the meals metformin goes with.
DayType   an ordered set of slots plus daily targets.
WEEK      weekday → DayType. SKIP maps a training DayType to the one used when
          the session is missed ("no session, no extra carbs").

Slot ids are shared across day types where the meal is the same (``snack``,
``dinner`` …) so an entry logged before toggling "session skipped" stays in its
slot; entries in a slot the new day type lacks are shown under "Also logged".
Numbers are estimates for typical UK portions, not lab values.
"""
from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Food:
    id: str
    name: str
    portion: str
    kcal: int
    p: int  # protein, grams


@dataclass(frozen=True)
class Slot:
    id: str
    time: str
    title: str
    why: str
    foods: tuple[str, ...]
    met: bool = False


@dataclass(frozen=True)
class DayType:
    key: str
    label: str        # shown on the day card and weekly table
    short: str        # fits under the weekday tab
    kcal: int         # daily calorie target
    protein: int      # daily protein target, g
    note: str
    slots: tuple[Slot, ...]


# ---------------------------------------------------------------- foods

FOODS: tuple[Food, ...] = (
    # breakfast
    Food("kefir-bowl", "Kefir bowl", "~400ml homemade kefir + 30g whey + creatine", 360, 37),
    Food("kefir-bowl-berries", "Kefir bowl + berries & seeds", "as usual + 80g berries, 1 tbsp seeds", 490, 41),
    Food("kefir-bowl-big", "Kefir bowl, large", "~550ml kefir + 30g whey + creatine", 450, 42),
    Food("sd-toastie", "Sourdough cheese toastie", "2 slices homemade sourdough, 40g cheddar", 440, 20),
    Food("sd-pb", "Sourdough & peanut butter", "2 slices homemade sourdough, 1½ tbsp PB", 420, 16),
    Food("sd-half-half", "Sourdough, half & half", "1 slice cheese toastie-style, 1 slice PB", 450, 17),
    # work lunch
    Food("lunch-salmon", "Salmon & veg", "work portion, light carbs", 480, 38),
    Food("lunch-chicken", "Chicken & veg", "work portion, light carbs", 450, 45),
    Food("lunch-sushi", "Sushi", "~10 pieces", 520, 24),
    Food("lunch-jerk-wrap", "Jerk chicken wrap", "one wrap", 580, 36),
    Food("lunch-shawarma", "Chicken shawarma", "plate or wrap", 650, 42),
    # home lunch (weekends)
    Food("eggs-on-toast", "Eggs on toast", "3 eggs, 2 slices wholemeal", 450, 27),
    Food("cheese-toastie", "Cheese toastie", "2 slices, 40g cheddar", 380, 17),
    Food("ham-cheese-toastie", "Ham & cheese toastie", "2 slices, 30g cheddar, 2 ham slices", 420, 26),
    Food("chicken-wrap-home", "Chicken & salad wrap", "ready-cooked chicken, wrap, salad", 450, 38),
    Food("leftovers", "Leftovers", "half a normal dinner", 350, 25),
    # protein snacks
    Food("skyr-fruit", "Skyr / Greek yoghurt + fruit", "150g + a handful of berries", 190, 17),
    Food("boiled-eggs", "2 boiled eggs", "batch-boil on Sunday", 150, 13),
    Food("cheese-apple", "Cheese & apple", "30g cheddar + 1 apple", 200, 8),
    Food("cottage-cheese", "Cottage cheese", "200g pot", 200, 24),
    # carb snacks (pre-session)
    Food("banana-yoghurt", "Banana + yoghurt", "1 banana, 150g Greek yoghurt", 260, 16),
    Food("cereal-milk", "Cereal with milk", "2 Weetabix / 45g Shreddies, 200ml semi-skimmed", 270, 13),
    Food("toast-pb", "Toast & peanut butter", "2 slices, 1 tbsp PB", 300, 12),
    Food("banana", "Banana", "1 medium", 100, 1),
    Food("fruit-yoghurt", "Fruit + yoghurt", "piece of fruit, 150g yoghurt", 200, 14),
    # dinners
    Food("salmon-potatoes", "Salmon, new potatoes & veg", "air fryer ~12 min, microwave veg", 620, 40),
    Food("chicken-rice", "Chicken, rice pouch & salad", "ready-cooked chicken, 250g pouch", 640, 48),
    Food("chicken-stirfry", "Chicken stir-fry & noodles", "pre-cut veg, straight-to-wok noodles", 650, 44),
    Food("omelette-toast", "Cheese omelette & toast", "3 eggs, 30g cheese, 2 slices", 550, 33),
    Food("scrambled-toast", "Scrambled eggs on toast", "3 eggs, 2 slices", 500, 28),
    Food("toastie-fruit", "Ham & cheese toastie + fruit", "toastie + apple", 500, 27),
    Food("chicken-salad-toast", "Chicken salad + 1 toast", "ready-cooked chicken, bagged salad", 450, 45),
    Food("omelette-salad", "Omelette & salad", "3 eggs, 30g cheese, salad", 400, 30),
    Food("salmon-veg", "Salmon & veg, no carbs", "fillet + microwave veg", 420, 36),
    # late, light
    Food("shake-milk", "Protein shake in milk", "30g whey, 300ml semi-skimmed", 250, 34),
    Food("skyr-plain", "Skyr / Greek yoghurt", "200g", 140, 21),
    Food("kefir-glass", "Glass of kefir", "250ml", 150, 9),
    # extras
    Food("flat-white", "Flat white", "whole milk", 110, 6),
    Food("latte", "Latte / cappuccino", "whole milk, regular", 170, 9),
    Food("macchiato", "Espresso macchiato", "dash of milk", 15, 1),
    Food("fruit", "Piece of fruit", "apple, pear, orange…", 80, 1),
    Food("nuts", "Handful of nuts", "~30g", 180, 6),
    Food("biscuit", "Biscuit", "one", 80, 1),
    Food("crisps", "Crisps", "standard bag", 140, 2),
    Food("chocolate", "Chocolate bar", "standard bar", 230, 3),
    Food("beer", "Beer", "pint", 210, 2),
    Food("wine", "Wine", "175ml glass", 160, 0),
)

EXTRAS = ("flat-white", "latte", "macchiato", "fruit", "nuts", "biscuit",
          "crisps", "chocolate", "beer", "wine", "banana", "kefir-glass")


# ---------------------------------------------------------------- slots

BREAKFAST = Slot("breakfast", "Morning", "Breakfast",
                 "Creatine in the bowl every day. Metformin with it. Tap more than one to "
                 "combine: kefir bowl + sourdough is a bigger breakfast (~800 kcal, ~55g protein), "
                 "so have it on gym or basketball days, or use ½ of the sourdough on rest days.",
                 ("kefir-bowl", "kefir-bowl-berries", "kefir-bowl-big",
                  "sd-toastie", "sd-pb", "sd-half-half"), met=True)

WORK_LUNCH = ("lunch-salmon", "lunch-chicken", "lunch-sushi", "lunch-jerk-wrap", "lunch-shawarma")

LUNCH_WORK = Slot("lunch", "12:00", "Work lunch",
                  "Whatever's on. It's light on carbs, so carbs come at breakfast, "
                  "around training and at dinner. Metformin with it.",
                  WORK_LUNCH, met=True)

LUNCH_HOME = Slot("lunch", "~12:30", "Lunch",
                  "Protein-led and quick. Metformin with it.",
                  ("eggs-on-toast", "ham-cheese-toastie", "chicken-wrap-home",
                   "cheese-toastie", "leftovers"), met=True)

SNACK_PROTEIN = Slot("snack", "~16:00", "Protein snack",
                     "Keeps the gap to dinner manageable and adds ~15g protein.",
                     ("skyr-fruit", "boiled-eggs", "cottage-cheese", "cheese-apple"))

SNACK_PREGYM = Slot("snack", "~16:30", "Pre-gym snack",
                    "Carbs to fuel the 18:30 session; lunch to the end of training "
                    "is 8 hours otherwise. Feel shaky at the end of a session? Have this later.",
                    ("cereal-milk", "banana-yoghurt", "toast-pb", "cheese-toastie"))

DINNER_FULL = ("salmon-potatoes", "chicken-rice", "chicken-stirfry", "omelette-toast",
               "scrambled-toast", "toastie-fruit")
DINNER_LIGHT = ("chicken-salad-toast", "omelette-salad", "salmon-veg", "scrambled-toast",
                "toastie-fruit")

DINNER_POSTGYM = Slot("dinner", "~20:15", "Post-gym dinner",
                      "Your carbs go here. The one meal not to skip: overnight is when muscle "
                      "and the knee rebuild. Can't face a meal? Shake in milk + fruit. "
                      "Metformin with it.",
                      DINNER_FULL + ("shake-milk",), met=True)

DINNER_REST = Slot("dinner", "~19:30", "Dinner",
                   "Protein and veg first, light on carbs: no session today. Metformin with it.",
                   DINNER_LIGHT + DINNER_FULL[:3], met=True)

# Wednesday
SNACK_PRE_LUNCHGYM = Slot("early", "~11:30", "Pre-gym snack",
                          "Small, so it's settled by 13:00.",
                          ("fruit-yoghurt", "banana", "boiled-eggs"))
LUNCH_POSTGYM = Slot("lunch", "~14:15", "Work lunch (post-gym)",
                     "Your post-workout meal. Metformin with it.",
                     WORK_LUNCH, met=True)
DINNER_WED = Slot("dinner", "~19:30", "Dinner",
                  "Moderate carbs. Metformin with it.",
                  ("omelette-toast", "scrambled-toast", "chicken-salad-toast", "salmon-potatoes",
                   "chicken-rice", "omelette-salad"), met=True)

# Friday basketball 20:30–22:00
DINNER_PREGAME = Slot("dinner", "~18:00", "Pre-game dinner",
                      "Main meal and fuel for basketball, about 2 hours before tip-off. Decent "
                      "carbs, moderate fat and fibre so it doesn't sit heavy. Metformin with it.",
                      ("chicken-rice", "salmon-potatoes", "chicken-stirfry", "scrambled-toast"), met=True)
POST_GAME = Slot("post", "~22:15", "After basketball",
                 "Light and protein-led so it doesn't disturb sleep. Don't skip it: late hard "
                 "cardio can lower glucose overnight.",
                 ("skyr-plain", "shake-milk", "cottage-cheese", "kefir-glass"))

EXTRAS_SLOT = Slot("extras", "Any time", "Extras",
                   "Coffees, drinks and treats. Black coffee and tea are free.",
                   EXTRAS)


# ---------------------------------------------------------------- day types

GYM_EVE = DayType("gym_eve", "Gym 18:30", "Gym", 2300, 150,
                  "Evening session. Carb snack before, carbs at dinner after.",
                  (BREAKFAST, LUNCH_WORK, SNACK_PREGYM, DINNER_POSTGYM, EXTRAS_SLOT))
GYM_LUNCH = DayType("gym_lunch", "Gym 13:00", "Gym", 2250, 150,
                    "Lunchtime session. Small snack before, work lunch after.",
                    (BREAKFAST, SNACK_PRE_LUNCHGYM, LUNCH_POSTGYM, SNACK_PROTEIN, DINNER_WED, EXTRAS_SLOT))
BBALL = DayType("bball", "Basketball 20:30", "B-ball", 2400, 150,
                "Basketball 20:30–22:00. Main meal early, light protein after. "
                "Caffeine before 14:00 to protect sleep.",
                (BREAKFAST, LUNCH_WORK, SNACK_PROTEIN, DINNER_PREGAME, POST_GAME, EXTRAS_SLOT))
REST_WORK = DayType("rest_work", "Rest", "Rest", 2150, 150,
                    "No session: protein stays the same, carbs come down.",
                    (BREAKFAST, LUNCH_WORK, SNACK_PROTEIN, DINNER_REST, EXTRAS_SLOT))
REST_HOME = DayType("rest_home", "Rest", "Rest", 2150, 150,
                    "Weekend rest day. Protein-led lunch, light-carb dinner.",
                    (BREAKFAST, LUNCH_HOME, SNACK_PROTEIN, DINNER_REST, EXTRAS_SLOT))

DAY_TYPES = (GYM_EVE, GYM_LUNCH, BBALL, REST_WORK, REST_HOME)

# JS Date.getDay() order is Sunday-first; keep keys explicit instead.
WEEK: dict[str, DayType] = {
    "mon": GYM_EVE, "tue": REST_WORK, "wed": GYM_LUNCH, "thu": GYM_EVE,
    "fri": BBALL, "sat": REST_HOME, "sun": REST_HOME,
}
SKIP: dict[str, DayType] = {"gym_eve": REST_WORK, "gym_lunch": REST_WORK, "bball": REST_WORK}


# ---------------------------------------------------------------- checks

def validate() -> None:
    ids = [f.id for f in FOODS]
    assert len(ids) == len(set(ids)), "duplicate food ids"
    known = set(ids)
    for dt in DAY_TYPES:
        slot_ids = [s.id for s in dt.slots]
        assert len(slot_ids) == len(set(slot_ids)), f"{dt.key}: duplicate slot ids"
        for s in dt.slots:
            missing = [f for f in s.foods if f not in known]
            assert not missing, f"{dt.key}/{s.id}: unknown foods {missing}"
            assert len(s.foods) == len(set(s.foods)), f"{dt.key}/{s.id}: repeated food"
    for src, dst in SKIP.items():
        assert src in {d.key for d in DAY_TYPES} and dst in DAY_TYPES, f"bad skip mapping {src}"
    assert set(WEEK) == {"mon", "tue", "wed", "thu", "fri", "sat", "sun"}


# ---------------------------------------------------------------- output

def data_js() -> str:
    data = {
        "foods": {f.id: {"n": f.name, "d": f.portion, "k": f.kcal, "p": f.p} for f in FOODS},
        "types": {
            dt.key: {
                "label": dt.label, "short": dt.short, "kcal": dt.kcal, "protein": dt.protein, "note": dt.note,
                "slots": [{"id": s.id, "time": s.time, "title": s.title, "why": s.why,
                           "foods": list(s.foods), **({"met": True} if s.met else {})}
                          for s in dt.slots],
            } for dt in DAY_TYPES
        },
        "week": {d: t.key for d, t in WEEK.items()},
        "skip": {k: v.key for k, v in SKIP.items()},
    }
    body = json.dumps(data, ensure_ascii=False, indent=1)
    return ("  // Generated from nutrition.py — edit the plan there, not here.\n"
            f"  const NUTRITION = {body};\n"
            "  // End generated.\n")


def write_page(path: Path) -> None:
    s = path.read_text()
    pat = re.compile(r"  // Generated from nutrition\.py.*?  // End generated\.\n", re.S)
    if not pat.search(s):
        raise SystemExit(f"{path}: generated-block markers not found")
    path.write_text(pat.sub(lambda _: data_js(), s, count=1))


if __name__ == "__main__":
    repo = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent
    validate()
    write_page(repo / "nutrition.html")
    for d, t in WEEK.items():
        print(d, t.key.ljust(10), t.kcal, "kcal", " · ".join(s.title for s in t.slots))
