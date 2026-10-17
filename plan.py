"""Single source of truth for the weekly plan.

Generates the PLAN data block inside workout-tracker.html and the session
tables inside program.html, so the two never drift apart.

Exercise fields:
    id      stable key — tracker history ("last time") is keyed on it
    pair    same-machine pair key; two consecutive exercises sharing it are done
            set-for-set (one of each, then rest). Everything else is straight sets.
    warm    warm-up item (labelled W, not numbered)
    name, q qualifier shown in the printable doc, e.g. "(both legs)"
    target  "3 × 10" style; the tracker parses set count and reps from it
    note    tracker note (gym-floor voice)
    pnote   printable-doc note (terse)
    alts    [(name, reason)] equipment fallbacks, best first
"""
from __future__ import annotations

import html
import json
import re
import sys
from dataclasses import dataclass, field, replace
from pathlib import Path


@dataclass(frozen=True)
class Ex:
    id: str
    name: str
    target: str
    q: str = ""
    note: str = ""
    pnote: str = ""
    flag: bool = False
    kind: str = ""          # "time" for timed work
    default: int | None = None
    bw: bool = False        # bodyweight: no kg field
    alts: tuple[tuple[str, str], ...] = ()
    pair: str = ""
    warm: bool = False

    @property
    def g(self) -> str:
        """Group key used by the tracker: '' warm-up, pair key, else the id."""
        return "" if self.warm else (self.pair or self.id)


@dataclass(frozen=True)
class Day:
    key: str
    label: str
    tab_sub: str
    title: str
    meta: str
    ex: tuple[Ex, ...] = field(default_factory=tuple)


# ---------------------------------------------------------------- shared items

ROW_GYM = Ex("row-wu", "Rowing", "5 min easy", kind="time", default=300, warm=True,
             note="Warm-up, steady pace.", pnote="Warm-up, steady pace.",
             alts=(("Stationary Bike", "Rower taken — keep resistance low"),
                   ("Cross-Trainer", "Low impact")))


def hip_pair() -> tuple[Ex, Ex]:
    abd = Ex("hip-abd", "Hip Abduction", "3 × 15", q="(machine)", flag=True,
             note="Legs push outward. Glute medius — the muscle that stops the knee caving "
                  "inward, so directly protective. Pause briefly at the widest point. "
                  "One set of abduction, one of adduction, then rest.",
             pnote="Glute medius — frontal-plane control of knee valgus. Alternated set-for-set with adduction.",
             pair="hip",
             alts=(("Cable Hip Abduction", "Ankle strap, standing, one leg at a time"),
                   ("Band Lateral Walk", "Band above the knees")))
    add = Ex("hip-add", "Hip Adduction", "3 × 15", q="(machine)", flag=True,
             note="Legs squeeze inward. Inner thigh and groin — medial stability and "
                  "cutting on court.",
             pnote="Adductor group. Alternated set-for-set with abduction.",
             pair="hip",
             alts=(("Cable Hip Adduction", "Ankle strap, standing, one leg at a time"),
                   ("Copenhagen Plank", "Start short — it is demanding")))
    return abd, add


# ---------------------------------------------------------------------- days

MON = Day("mon", "Mon", "Machines · legs", "Monday",
          "Full gym · machines &amp; cables · ~60 min", (
    ROW_GYM,

    Ex("leg-press", "Leg Press", "3 × 10", q="(both legs)", flag=True,
       note="Both legs, heaviest set of the day. Stop at roughly 90° knee bend — set the "
            "seat so you physically cannot go deeper, do not judge it by feel mid-set.",
       pnote="Heaviest leg set of the day. Stop at approx. 90° knee flexion; seat set so deeper range is not available.",
       alts=(("Hack Squat", "Same 90° cap"),
             ("Seated / Horizontal Leg Press", "Different leg press machine — same 90° cap"))),
    Ex("pullup", "Assisted Pull-Up", "3 × 8",
       note="Set the assist so the last rep is hard but not a grind.",
       pnote="Assist set so the final rep is hard but controlled.",
       alts=(("Cable Lat Pulldown", "Wide grip"),
             ("Machine High Row", "Plate-loaded or selectorised — same lats"))),

    Ex("leg-press-stagger", "Staggered Leg Press", "3 × 10 / side",
       q="(both legs, one foot high, one low)", flag=True,
       note="Both feet on the platform, one high and one low. Do a set, then swap feet so "
            "each leg gets both positions. The low foot’s knee bends more, so the 90° cap "
            "applies to that knee. Lighter than the two-leg press — start with the operated "
            "leg in the high position.",
       pnote="Swap foot positions between sets. 90° cap applies to the low-foot knee. Lighter than the level-stance press.",
       alts=(("Leg Press (both legs, feet level)", "If the stagger aggravates anything"),
             ("Hack Squat", "Machine taken — same 90° cap"))),
    Ex("chest-press", "Machine Chest Press", "3 × 10",
       alts=(("Pec Deck", "More fly than press, same area"),
             ("Incline Machine Press", "Different angle"),
             ("Smith Machine Bench Press", "All chest machines busy"))),

    Ex("leg-ext-both", "Leg Extension", "3 × 12", q="(both legs)", flag=True,
       note="Both legs. Top half of the range only, light. Open-chain — stop if anything "
            "pinches inside the joint. Thursday carries the single-leg version.",
       pnote="Top half of range only, light load. Open-chain.",
       alts=(("Single-Leg Leg Extension", "Progression — exposes the side-to-side gap"),
             ("Cable Terminal Knee Extension", "Strap behind the knee, straighten against the cable — more conservative"))),
    Ex("sh-press", "Machine Shoulder Press", "3 × 10",
       note="Takes over the overhead half of the squat combo on machine days.",
       alts=(("Smith Machine Overhead Press", "Seated, bar in front"),
             ("DB Shoulder Press", "Last resort if every machine is busy"))),

    Ex("ham-seated", "Seated Hamstring Curl", "3 × 12", q="(both legs)",
       note="Both legs. Unrestricted — stronger hamstrings are protective for the knee.",
       pnote="Unrestricted.",
       alts=(("Lying Hamstring Curl", "Seated machine taken"),
             ("Single-Leg Hamstring Curl", "Progression — one side at a time"))),
    Ex("curl", "Cable Bicep Curl", "3 × 12",
       alts=(("Machine Preacher Curl", "Cable station busy"),
             ("Cable Hammer Curl (rope)", "Same station, different grip"))),

    *hip_pair(),

    Ex("calf-press-soleus", "Soleus Calf Press", "3 × 15", q="(leg press, knees bent)", flag=True,
       note="Straight after the leg press — stay on the sled and move your feet down so only "
            "the balls of the feet are on the platform. Knees bent is what targets the soleus "
            "rather than the calf above it. Slow up, slow down.",
       pnote="Bent-knee position for soleus emphasis. Slow concentric and eccentric.",
       alts=(("Seated Calf Raise", "Same bent-knee soleus target"),
             ("Bodyweight Soleus Raise", "Knees bent against a wall"))),
    Ex("ab-crunch", "Ab Crunch Machine", "3 × 12",
       note="Seated, so nothing kneels on the operated knee.",
       pnote="Seated — avoids kneeling.",
       alts=(("Cable Crunch", "Kneeling — use a mat, skip if kneeling bothers the knee"),
             ("Plank", "Hold 40s instead of reps"))),
))

WED = Day("wed", "Wed", "Work gym", "Wednesday", "Work gym · ~45 min", (
    Ex("row-wu", "Rowing", "5 min easy", kind="time", default=300, warm=True,
       note="Warm-up.", pnote="Warm-up."),

    Ex("sq-ohp", "Squat → Overhead Press", "3 × 8",
       note="One continuous rep: squat, stand, press overhead on the way up. Full depth, heels raised.",
       pnote="Full depth, heels raised. One continuous rep.",
       alts=(("DB Squat → DB Overhead Press", "Rack taken — same pattern with DBs"),)),

    Ex("bench", "Barbell Bench Press", "3 × 8",
       alts=(("DB Bench Press", "Bar taken"),
             ("DB Floor Press", "No bench free — shorter range"))),
    Ex("walk-lunge", "Walking Lunge", "3 × 8 / leg", flag=True,
       note="Depth as tolerated.", pnote="Depth to tolerance.",
       alts=(("Static Lunge", "No floor space"),
             ("Reverse Lunge", "Often easier on the knee"))),

    Ex("trx-row", "TRX Row", "3 × 10", bw=True, pnote="Bodyweight.",
       alts=(("Cable Seated Row", "Straps taken"),
             ("Bent-Over DB Row", "Light–moderate only — the hinge is loaded"))),
    Ex("sldl-bench", "Stiff-Leg Deadlift on Bench", "3 × 8",
       note="Feet together on the bench, legs straight, small weight, hinge all the way down.",
       pnote="Feet together on bench, legs straight, light load, full hinge.",
       alts=(("Standing Stiff-Leg Deadlift", "Both benches busy — shorter range, same pattern"),)),

    Ex("spanish-sq", "Spanish Squat", "3 × 12", q="(band)", flag=True,
       note="Band behind the knees. Normal tempo reps — no long isometric hold. Physio-prescribed.",
       pnote="Band behind knees. Normal-tempo reps, no sustained isometric hold.",
       alts=(("Wall Sit", "No band — hold 30–40s instead of reps"),)),
    Ex("deadbug", "Alternating Dead Bug", "3 × 10", bw=True, pnote="Bodyweight."),
))

THU = Day("thu", "Thu", "Machines · upper", "Thursday",
          "Full gym · machines &amp; cables · ~55 min", (
    ROW_GYM,

    Ex("cable-rdl-ur", "Cable RDL → Upright Row", "3 × 10", q="(low pulley, straight bar)",
       note="Straight bar on the low pulley, stand a step back. Hinge down with soft knees, "
            "stand tall, then pull the bar up to the chest — one continuous rep. Lighter than "
            "the barbell version, which suits the day before basketball.",
       pnote="One continuous rep. Lighter than the barbell version ahead of Friday basketball.",
       alts=(("Smith Machine RDL → Upright Row", "Cable station busy"),
             ("Barbell Deadlift → Upright Row", "The original — keep it moderate before Friday"))),

    Ex("lat-pulldown", "Cable Lat Pulldown", "3 × 10",
       note="Wide grip. Monday is the assisted pull-up, so this varies the angle.",
       pnote="Wide grip.",
       alts=(("Assisted Pull-Up", "Pulldown taken"),
             ("Machine High Row", "Same lats"))),
    Ex("leg-ext", "Single-Leg Leg Extension", "3 × 10 / leg", q="(single leg)", flag=True,
       note="One leg at a time, top half of the range only, light. Start well under half a "
            "two-leg weight — the whole stack is on one limb. Match reps to what the operated "
            "leg can do, then repeat the same on the strong side; the goal is closing the gap, "
            "not widening it.",
       pnote="Top half of range only, light. Load set by the operated side; strong side matched, not exceeded.",
       alts=(("Leg Extension (both legs)", "If single-leg aggravates anything — same top-half range"),
             ("Cable Terminal Knee Extension", "Strap behind the knee — more conservative"))),

    Ex("incline-machine", "Incline Machine Press", "3 × 10",
       alts=(("Machine Chest Press", "Incline machine taken"),
             ("Pec Deck", "More fly than press"))),
    Ex("ham-lying", "Lying Hamstring Curl", "3 × 12", q="(both legs)",
       note="Both legs. Unrestricted.", pnote="Unrestricted.",
       alts=(("Seated Hamstring Curl", "Lying machine taken"),
             ("Single-Leg Hamstring Curl", "One side at a time"))),

    *hip_pair(),

    Ex("cs-row", "Chest-Supported Row", "3 × 10", q="(machine)",
       note="Chest on the pad takes the low back out of it.",
       pnote="Pad support removes low-back loading.",
       alts=(("Seated Cable Row", "Machine taken"),
             ("Single-Arm Cable Row", "Cable station, one side at a time"))),
    Ex("calf-standing", "Standing Calf Raise", "3 × 15", q="(machine, straight leg)",
       note="Straight leg — hits the gastroc, complementing Monday’s bent-knee soleus work.",
       pnote="Gastrocnemius, complementing Monday's soleus work.",
       alts=(("Leg Press Calf Raise", "Legs straight-ish on the sled"),
             ("Smith Machine Calf Raise", "Standing, toes on a plate"))),

    Ex("lat-raise-machine", "Machine Lateral Raise", "3 × 12",
       alts=(("Cable Lateral Raise", "One arm at a time — takes longer"),
             ("DB Lateral Raise", "Last resort"))),
    Ex("pushdown", "Cable Tricep Pushdown", "3 × 12",
       alts=(("Machine Tricep Extension", "Cable station busy"),
             ("Assisted Dip Machine", "Set the assist so 12 reps is hard"))),
))

def reorder(day: Day, ids: list[str]) -> Day:
    by_id = {e.id: e for e in day.ex}
    assert sorted(ids) == sorted(by_id), f"{day.key}: order list does not match exercises"
    return replace(day, ex=tuple(by_id[i] for i in ids))


# Consecutive exercises hit non-overlapping areas. Leg press -> soleus press share the
# sled; hip abduction/adduction share a machine and are done set-for-set.
MON = reorder(MON, [
    "row-wu",
    "leg-press",          # thighs
    "calf-press-soleus",  # calves — same sled, stay seated
    "pullup",             # back
    "leg-ext-both",       # quads
    "chest-press",        # chest
    "leg-press-stagger",  # legs
    "sh-press",           # shoulders
    "ham-seated",         # hamstrings
    "curl",               # biceps
    "hip-abd", "hip-add", # hips — same machine pair
    "ab-crunch",          # core
])

THU = reorder(THU, [
    "row-wu",
    "cable-rdl-ur",       # posterior chain + traps
    "leg-ext",            # quads
    "lat-pulldown",       # back
    "ham-lying",          # hamstrings
    "incline-machine",    # chest
    "hip-abd", "hip-add", # hips — same machine pair
    "cs-row",             # mid back
    "calf-standing",      # calves
    "lat-raise-machine",  # side delts
    "pushdown",           # triceps
])

WEEK = (MON, WED, THU)


# ------------------------------------------------------------------ checks

def validate() -> None:
    for day in WEEK:
        ids = [e.id for e in day.ex]
        assert len(ids) == len(set(ids)), f"{day.key}: duplicate ids"
        # groups must be contiguous and at most 2 long
        seen: dict[str, int] = {}
        prev = None
        for e in day.ex:
            if not e.g:
                continue
            if e.g != prev:
                assert e.g not in seen, f"{day.key}: group {e.g} is split"
            seen[e.g] = seen.get(e.g, 0) + 1
            prev = e.g
        assert all(n <= 2 for n in seen.values()), f"{day.key}: group larger than a pair"
        for e in day.ex:
            assert re.search(r"\d+\s*×\s*\d+", e.target) or e.default, f"{e.id}: unparseable target"


# ---------------------------------------------------------------- tracker

def tracker_plan_js() -> str:
    def ex_obj(e: Ex) -> dict:
        o: dict = {"id": e.id, "g": e.g, "name": e.name, "target": e.target}
        if e.flag: o["flag"] = "care"
        if e.kind: o["kind"] = e.kind
        if e.default: o["def"] = e.default
        if e.bw: o["bw"] = True
        if e.note: o["note"] = e.note
        if e.alts: o["alts"] = [{"n": n, "d": d} for n, d in e.alts]
        return o

    plan = {d.key: {"label": d.label, "sub": d.tab_sub, "ex": [ex_obj(e) for e in d.ex]}
            for d in WEEK}
    body = json.dumps(plan, ensure_ascii=False, indent=2)
    body = "\n".join("  " + line for line in body.splitlines())
    return "  // Generated from plan.py — edit the plan there, not here.\n  const PLAN =" + body[1:] + ";\n"


def write_tracker(path: Path) -> None:
    s = path.read_text()
    start = s.index("  // Generated from plan.py") if "// Generated from plan.py" in s else s.index("  const PLAN = {")
    end = s.index("  const DAYS")
    s = s[:start] + tracker_plan_js() + "\n" + s[end:]
    s = re.sub(r"const DAYS = \[[^\]]*\];", "const DAYS = " + json.dumps([d.key for d in WEEK]).replace('"', "'") + ";", s)
    path.write_text(s)


# ---------------------------------------------------------------- program

def esc(t: str) -> str:
    # meta strings already contain entities; everything else is plain text
    return html.escape(t, quote=False)


def labels(day: Day) -> dict[str, str]:
    """W for warm-up, 1, 2, 3 … for straight sets, 6a / 6b for a same-machine pair."""
    out: dict[str, str] = {}
    n, prev, pos = 0, None, 0
    for e in day.ex:
        if e.warm:
            out[e.id] = "W"
            prev = None
            continue
        if e.pair and e.pair == prev:
            pos += 1
        else:
            n += 1
            pos = 0
        out[e.id] = f"{n}{'ab'[pos]}" if e.pair else str(n)
        prev = e.pair or None
    return out


def program_sessions() -> str:
    parts = []
    for day in WEEK:
        lab = labels(day)
        rows, prev_g = [], None
        for e in day.ex:
            cls = []
            if e.flag: cls.append("flag")
            if e.g != prev_g: cls.append("gs")
            prev_g = e.g
            name = esc(e.name) + (f" <em>{esc(e.q)}</em>" if e.q else "")
            target = esc(e.target.replace("5 min easy", "5 min"))
            c = f' class="{" ".join(cls)}"' if cls else ""
            rows.append(f'    <tr{c}><td><span class="grp">{lab[e.id]}</span>{name}</td>'
                        f'<td>{target}</td><td>{esc(e.pnote)}</td></tr>')
        swaps = " &middot; ".join(
            f"{esc(e.name)} &rarr; {esc(e.alts[0][0])}"
            for e in day.ex if e.alts and e.g)
        parts.append(
            f'<div class="session">\n'
            f'  <div class="session-head"><h3>{day.title}</h3><span>{day.meta}</span></div>\n'
            f'  <table class="ex">\n'
            f'    <tr><th>Exercise</th><th>Sets &times; reps</th><th>Notes</th></tr>\n'
            + "\n".join(rows) + "\n"
            f'  </table>\n'
            f'  <p class="swaps"><b>If equipment is occupied:</b> {swaps}.</p>\n'
            f'</div>\n')
    return "<!-- Generated from plan.py -->\n" + "\n".join(parts)


def write_program(path: Path) -> None:
    s = path.read_text()
    start = s.index("<!-- Generated from plan.py -->") if "<!-- Generated from plan.py -->" in s \
        else s.index('<div class="session">')
    end = s.index("</div>\n</body>")
    s = s[:start] + program_sessions() + "\n" + s[end:]
    path.write_text(s)


if __name__ == "__main__":
    repo = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent
    validate()
    write_tracker(repo / "workout-tracker.html")
    write_program(repo / "program.html")
    for d in WEEK:
        lab = labels(d)
        print(d.title.ljust(10), " ".join(lab[e.id] for e in d.ex))
