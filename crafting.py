"""Recipes: discovered, never given. Built only when the creature actually needs them.

Recipes live in recipes.json (edit or add to it; it's re-read when it changes). Every recipe
belongs to one skill's tree and has to be DISCOVERED before it can be made (see discovery.py):
by tinkering with its materials, reading about it, finding something new, or experimenting.
Each recipe:

    tree       which tree: building, gathering (the foraging skill), alchemy, farming, art
    level      level of that tree's skill needed before it can be discovered at all
    after      ["recipe", ...] that must be known first: the tree's branches
    hint       how it tends to be found: tinker, read, find or experiment

    name       what it's called
    desc       a few words about it
    need       which NEED it answers (see NEEDS below); it's only built when that need is real
    materials  {"item": count}  taken from its pockets and chest. Things in world.GATHERABLE
               (wood, twig, stone, reed, clay, straw) it finds itself; anything else it has
               to ask Aaron for (max 2 requests a day)
    skill      (old name for level; still read)
    max        how many of it can exist at once
    place      "house", "garden", "farm", "pond", "tool" (carried, not placed) or "brew"
               (a potion made at the mortar and kept in its pockets; see potions.py)
    secs       (old: how long building took; projects are now worked on in sessions, see below)
    work       how many work sessions it takes (optional; worked out from its size otherwise)
    stages     ["label", ...] what it's doing in each part of the work (optional)
    effect     what it does: storage (+amount chest slots), pockets (+amount pocket slots),
               watering_can, sprinkler, scarecrow, compost, bird_feeder, lantern, seat, beauty,
               axe / pickaxe / spade (better gathering), flask (carries pond water),
               mortar (brewing), potion (a brew; "potion" names its effect)
    amount     number used by storage / pockets
"""

import json
import time

import config
from world import CROPS, FOOD, GATHERABLE, RAW_FOOD, UNUSUAL

RECIPE_FILE = config.BASE_DIR / "recipes.json"
EFFECTS = {"storage", "pockets", "watering_can", "sprinkler", "scarecrow", "compost", "bird_feeder",
           "lantern", "seat", "beauty", "axe", "pickaxe", "spade", "flask", "mortar", "potion",
           "rod", "net", "campfire", "stew_pot", "dish", "lamp", "fixture", "smelt", "rod2", "supply", "brush"}
PLACES = {"house", "garden", "farm", "pond", "tool", "brew", "dish", "fixture", "smelt", "supply"}
TREES = {"building": "building", "gathering": "foraging", "alchemy": "alchemy", "farming": "farming",
         "art": "art", "fishing": "fishing", "cooking": "cooking", "mining": "mining",
         "smithing": "smithing"}              # tree -> the skill whose level opens it
MADE = ("brew", "dish", "smelt", "supply")    # places for things made and kept, not built
# "supply": art things it makes for its art box (item, amount): see art.py and creature._plan_supply
JUNK = {"red leaf", "feather", "dandelion", "snail shell", "lost button", "icicle", "holly sprig"}

_cache = {"mtime": None, "recipes": [], "errors": []}


def recipes():
    """All valid recipes (re-read when recipes.json changes), and the ones it designed itself
    that Aaron approved (pitches.py: data/own_recipes.json)."""
    import pitches
    own = pitches.own_file()
    try:
        mtime = (RECIPE_FILE.stat().st_mtime, own.stat().st_mtime if own.exists() else 0, str(own))
    except OSError:
        return []
    if mtime != _cache["mtime"]:
        _cache["mtime"] = mtime
        errors = []
        try:
            raw = json.loads(RECIPE_FILE.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            errors = [f"recipes.json: {e}"]
            raw = []
        raw = (raw if isinstance(raw, list) else []) + pitches.own_recipes()
        good = []
        for r in raw if isinstance(raw, list) else []:
            if not isinstance(r, dict) or not r.get("name") or not isinstance(r.get("materials"), dict):
                errors.append(f"skipped a recipe without name/materials: {str(r)[:60]}")
                continue
            r = dict(r)
            r["name"] = str(r["name"]).lower()[:30]
            r["materials"] = {str(k).lower(): max(1, int(v)) for k, v in r["materials"].items()}
            r.setdefault("need", "beauty")
            r.setdefault("skill", 0)
            r["level"] = int(r.get("level", r["skill"]))
            r["tree"] = r.get("tree") if r.get("tree") in TREES else "building"
            r["after"] = [str(a).lower() for a in r.get("after") or []]
            r.setdefault("hint", "tinker")
            r.setdefault("max", 1)
            r.setdefault("secs", 15)
            r.setdefault("desc", "")
            if r.get("effect") not in EFFECTS:
                r["effect"] = "beauty"
            if r.get("place") not in PLACES:
                r["place"] = "garden"
            good.append(r)
        _cache["recipes"], _cache["errors"] = good, errors
    return _cache["recipes"]


def errors():
    recipes()
    return _cache["errors"]


def get(name):
    name = (name or "").lower().strip()
    return next((r for r in recipes() if r["name"] == name), None)


def known(mind, brews=False):
    """Recipes it has discovered: things to build, or with brews=True its potions, or with
    brews="dish" its dishes."""
    have = set(mind.s.get("recipes_known", []))
    want = {False: None, True: "brew", "dish": "dish", "smelt": "smelt", "supply": "supply"}[brews]
    return [r for r in recipes() if r["name"] in have
            and (r["place"] == want if want else r["place"] not in MADE)]


def tree_level(mind, tree):
    return mind.level(TREES.get(tree, "building"))


def discoverable(mind, world=None):
    """Recipes it could work out next: not known yet, its skill in that tree is high enough,
    the recipes they build on are known, and (given the world) it has been where they're for
    ("where": an area that has to be open)."""
    have = set(mind.s.get("recipes_known", []))
    return [r for r in recipes() if r["name"] not in have and tree_level(mind, r["tree"]) >= r["level"]
            and all(a in have for a in r["after"])
            and (world is None or not r.get("where") or r["where"] == "farm" or world.is_open(r["where"]))]


def fixture_done(recipe, world):
    """A repair or a gate that's already done (pit props up, forge mended...)."""
    f = world.fixture(recipe.get("fixture")) if recipe.get("fixture") else None
    return bool(f and f["state"] in ("open", "mended"))


# ---------------------------------------------------------------------------
# Needs: how much it wants each kind of thing right now (0..1)
# ---------------------------------------------------------------------------
def needs(world, mind):
    s, m = mind.s, mind.mood
    today = s["stats"]["today"]
    out = {}
    chest_use = len(world.chest) / max(1, world.chest_slots())
    out["storage"] = min(1.0, max(0.0, (chest_use - 0.5) * 2.5))
    out["full pockets"] = min(1.0, today.get("pockets full", 0) / 3)
    out["thirsty crops"] = min(1.0, len(world.d["crops"]) / 10)
    crow = world.d.get("crow_day")
    out["crows"] = 1.0 if crow else (0.15 if len(world.d["crops"]) >= 4 else 0)
    quiet = (time.time() - s["last_interaction"]) / 60
    out["company"] = min(1.0, quiet / 120) * 0.7 + 0.3 * mind.interest("birds")
    out["dark evenings"] = 0.6 if world.season in ("autumn", "winter") else 0.1
    out["somewhere to sit"] = min(1.0, today.get("pond", 0) / 3 + 0.3 * mind.likes("pond"))
    stuff = sum(v for k, v in list(world.inventory.items()) + list(world.chest.items())
                if k in JUNK or k in CROPS)
    out["too much stuff"] = min(1.0, max(0.0, (stuff - 6) / 10))
    # tools and the alchemy kit: wanted when it keeps needing what they help with
    def hard_to_get(item):
        return sum(v for r in known(mind) for k, v in r["materials"].items() if k == item and not world.have(k))
    out["wood"] = 0.3 + 0.15 * min(4, hard_to_get("wood")) if not world.has_tool("axe") else 0
    out["stone"] = 0.3 + 0.15 * min(4, hard_to_get("stone")) if not world.has_tool("pickaxe") else 0
    out["clay"] = 0.3 + 0.15 * min(4, hard_to_get("clay")) if not world.has_tool("spade") else 0
    odd = sum(v for k, v in list(world.inventory.items()) + list(world.chest.items()) if k in UNUSUAL)
    out["curiosity"] = min(1.0, 0.25 + 0.3 * m["curiosity"] + 0.25 * odd)
    raw = sum(v for k, v in list(world.inventory.items()) + list(world.chest.items()) if k in RAW_FOOD)
    out["cooking"] = min(1.0, 0.25 + 0.08 * raw + 0.4 * mind.interest("food") + 0.3 * mind.interest("cooking"))
    f = world.d.get("fixtures", {})
    out["dark mine"] = 0.9 if f.get("mine rubble", {}).get("state") == "open" and not world.has_tool("lamp") else 0.0
    out["deeper"] = min(1.0, 0.3 + 0.1 * mind.level("mining")) if world.is_open("mine") else 0.0
    out["smithing"] = (0.5 + 0.3 * mind.interest("smithing")) if world.is_open("tower") else 0.0
    out["fun"] = 0.4 + 0.5 * m["silliness"]
    out["fishing"] = min(1.0, 0.3 + today.get("pond", 0) / 6 + 0.4 * mind.interest("fishing")
                         + 0.2 * max(0.0, mind.likes("pond")))
    import art
    out["art supplies"] = min(1.0, 0.15 + 0.5 * art.low(world) + 0.5 * mind.interest("art"))
    out["beauty"] = min(1.0, 0.15 + 0.25 * mind.level("art") + 0.4 * mind.interest("art")) * \
        (0.5 + m["happiness"] * 0.5)
    return out


def need_for(recipe, world, mind, n=None):
    n = n or needs(world, mind)
    if recipe["need"] in n:
        return n[recipe["need"]]
    # a need this code doesn't know: it builds it on a whim, if the idea appeals
    return 0.2 + 0.5 * max(0.0, mind.likes(recipe["name"]) + mind.interest(recipe["name"]))


def missing(recipe, world):
    """{item: how many more it needs}, counting pockets and chest."""
    return {k: v - world.have(k) for k, v in recipe["materials"].items() if world.have(k) < v}


def gatherable(item, world=None):
    """Can it get this itself? Pond water needs something to carry it in."""
    if item == "pond water":
        return world is not None and world.has_tool("flask")
    return item in GATHERABLE


def candidates(world, mind):
    """[(score, recipe)] of things worth building now, best first."""
    n = needs(world, mind)
    out = []
    for r in known(mind):
        if world.count_made(r["name"]) >= r["max"] or fixture_done(r, world):
            continue
        if r.get("where") and r["where"] != "farm" and not world.is_open(r["where"]):
            continue
        if r["effect"] == "pockets" and world.has_tool("pockets"):
            continue
        strength = need_for(r, world, mind, n)
        if strength < 0.3:
            continue
        miss = missing(r, world)
        # things it has to ask for are less attractive than things it can gather
        ask = sum(v for k, v in miss.items() if not gatherable(k))
        score = strength * (1 + 0.4 * mind.interest("building")) / (1 + 0.15 * sum(miss.values()) + 0.3 * ask)
        out.append((score, r))
    out.sort(key=lambda sr: -sr[0])
    return out


# ---------------------------------------------------------------------------
# Projects are worked on over several sessions (creature._plan_work): the first lays out the
# materials at the site, the last finishes it. mind.s["project_work"] keeps the progress.
# ---------------------------------------------------------------------------
STAGES = {
    "tool":    ["sketching it out", "shaping the parts", "fitting it together", "sanding and finishing"],
    "fixture": ["clearing away the broken bits", "measuring up", "fitting new parts", "testing it"],
    "house":   ["measuring up", "cutting the pieces", "putting it together", "finishing touches"],
    "other":   ["marking out the spot", "laying the base", "building it up", "finishing touches"],
}


def work_sessions(recipe):
    """How many sessions a project takes: bigger and harder things take longer."""
    if recipe.get("work"):
        return max(1, int(recipe["work"]))
    size = sum(recipe["materials"].values())
    return max(3, min(8, 2 + recipe["level"] + size // 3))


def stage_label(recipe, done, of):
    """What the next session of work is, e.g. 'fitting it together'."""
    stages = recipe.get("stages") or STAGES.get(recipe["place"], STAGES["other"])
    i = round(done * (len(stages) - 1) / (of - 1)) if of > 1 else len(stages) - 1
    return stages[max(0, min(len(stages) - 1, i))]


def progress(mind, recipe=None):
    """{"name", "done", "of", "laid", "tile"} for the current project, or None."""
    recipe = recipe or get(mind.s.get("project"))
    w = mind.s.get("project_work")
    if not recipe:
        return None
    if not w or w.get("name") != recipe["name"]:
        w = {"name": recipe["name"], "done": 0, "of": work_sessions(recipe), "laid": False, "tile": None}
        mind.s["project_work"] = w
    return w


def describe(world, mind):
    """For the AI's view of itself."""
    s = mind.s
    lines = []
    proj = get(s.get("project"))
    if proj:
        work = progress(mind, proj)
        if work["laid"]:
            lines.append(f"Current project: a {proj['name']} ({proj['desc']}). Under way: {work['done']} of "
                         f"{work['of']} work sessions done; next: {stage_label(proj, work['done'], work['of'])}.")
        else:
            miss = missing(proj, world)
            need = ", ".join(f"{v} {k}" for k, v in miss.items()) or "nothing - ready to start work"
            lines.append(f"Current project: a {proj['name']} ({proj['desc']}). Still need: {need}.")
    ideas = [r["name"] for _, r in candidates(world, mind)[:4]]
    if ideas:
        lines.append("Things you feel you need to build: " + ", ".join(ideas) + ".")
    know = [f"{r['name']} ({', '.join(f'{v} {k}' for k, v in r['materials'].items())})" for r in known(mind)]
    if know:
        lines.append("Recipes you know: " + "; ".join(know) + ".")
    brews = [f"{r['name']} ({' + '.join(r['materials'])})" for r in known(mind, brews=True)]
    if brews:
        lines.append("Brews you know: " + "; ".join(brews) + ".")
    left = len(discoverable(mind, world))
    if left:
        lines.append(f"There are things you could still work out ({left}), by tinkering, reading or experimenting.")
    return "\n".join(lines)
