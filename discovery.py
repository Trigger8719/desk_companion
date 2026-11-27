"""How it works things out. No recipe is ever just given: it discovers them.

Four ways, each a visible moment (a "!" over its head) and a line in its diary:

  tinkering      at its desk, fiddling with what it's got. Holding most of a recipe's
                 materials gives it a chance of working that recipe out. Wood and stone
                 in its pockets is how it invents the axe, pickaxe and spade. A strong
                 need (crows at the crops, a full chest) makes the matching idea likelier.
  reading        a book on a tree's subject (building, alchemy, mushrooms...) can give it
                 the idea for something in that tree (see TREE_TAGS).
  finding        the first of a new kind of thing makes it wonder what it's for, for a day:
                 recipes that use it come easier (mind.saw).
  experimenting  at the mortar, it mixes odd mushrooms with pond water (and moss): mostly
                 a puff of smoke, sometimes a new brew. Two odd mushrooms at once make a
                 muddle. At the campfire, it throws food together: mostly charcoal or a
                 suspicious stew, sometimes a new dish.

Only recipes it could know are in play: its level in that tree is high enough and the recipes
they build on are known (crafting.discoverable). Chances grow with the tree's skill level and
its curiosity.
"""

import random
import time

import crafting
from world import UNUSUAL

TINKER_BASE = 0.05           # chance of working out an idea while tinkering, before bonuses
PER_LEVEL = 0.04             # + per level in that tree
CURIOUS = 0.08               # + x its curiosity right now
NEED_BONUS = 1.5             # x when it really needs what the idea is for
MAX_CHANCE = 0.7
TINKERS_PER_DAY = 4          # tinkering sessions a day
DISCOVERIES_PER_DAY = 1      # by any route: the trees fill in over weeks, not days
WONDER_HOURS = 24            # how long a new find keeps it wondering
READ_CHANCE = 0.25           # a book on a tree's subject gives it an idea, this often
TREE_TAGS = {
    "building": {"building", "engineering", "craft", "carpentry", "wood", "tools", "inventions"},
    "gathering": {"tools", "foraging", "stone", "rocks", "geology", "forest", "craft"},
    "alchemy": {"alchemy", "chemistry", "mushrooms", "fungi", "potions", "magic"},
    "farming": {"farming", "crops", "soil", "gardening"},
    "fishing": {"fish", "fishing", "pond", "water", "frogs", "rivers"},
    "cooking": {"food", "cooking", "bread", "preserving", "recipes", "baking"},
    "mining": {"mining", "minerals", "geology", "rocks", "stone", "caves", "fossils"},
    "smithing": {"smithing", "metal", "forge", "copper", "iron", "metalwork"},
    "art": {"art", "painting", "drawing", "colour", "color", "pigment", "ink", "sculpture", "artists", "dye"},
}
MISHAPS = ["glued its own foot to the desk", "built something that immediately fell over",
           "got a twig stuck in its ear", "invented a thing that does nothing at all, beautifully",
           "dropped a stone on its toe", "tied itself to the chair by mistake"]
FIZZLES = ["it fizzed, went purple and smelled of old socks", "a small cloud came out and floated off",
           "it turned to grey sludge", "it went bang (only a little)", "it ate the spoon"]


def _held(world, item):
    return world.have(item) > 0


def _wondering(mind, item):
    t = mind.s.get("wondering", {}).get(item)
    return bool(t and time.time() - t < WONDER_HOURS * 3600)


def overlap(recipe, world, mind):
    """How much of the recipe it's holding: share of material kinds it has some of, with a
    boost for things it's wondering about."""
    mats = recipe["materials"]
    have = sum(1 for k in mats if _held(world, k))
    wonder = sum(0.5 for k in mats if _wondering(mind, k))
    return min(1.0, (have + wonder) / len(mats))


def found_one_today(mind):
    return mind.s["daily"].get("discoveries", 0) >= DISCOVERIES_PER_DAY


def tinker_ideas(world, mind):
    """[(weight, recipe)]: things it might work out by tinkering now, best first (none once
    it has tinkered enough today, or already discovered something)."""
    if found_one_today(mind) or mind.s["daily"].get("tinkers", 0) >= TINKERS_PER_DAY:
        return []
    n = crafting.needs(world, mind)
    out = []
    for r in crafting.discoverable(mind, world):
        if r["hint"] == "experiment":
            continue
        o = overlap(r, world, mind)
        need = crafting.need_for(r, world, mind, n)
        if o < 0.5 and need < 0.6:          # it needs most of the bits in hand, or a real need
            continue
        out.append((o + 0.6 * need, r))
    out.sort(key=lambda wr: -wr[0])
    return out


def learn(mind, recipe, how):
    """It works out a recipe. Returns a line to say."""
    s = mind.s
    if recipe["name"] in s["recipes_known"]:
        return None
    s["recipes_known"].append(recipe["name"])
    s["daily"]["discoveries"] = s["daily"].get("discoveries", 0) + 1
    mind.practice(crafting.TREES.get(recipe["tree"], "building"), 3)
    mind.add_interest(crafting.TREES.get(recipe["tree"], "building") if recipe["tree"] != "gathering" else "foraging", 0.05)
    mind.nudge(happiness=0.12, curiosity=0.05)
    verb = {"tinker": "worked out", "read": "read about", "find": "realised", "experiment": "discovered"}.get(how, "worked out")
    mind.event(f"{verb} how to make {a(recipe['name'])} ({recipe['desc']})!", "discovered")
    return f"Oh! I could make {a(recipe['name'])}!"


def a(name):
    return ("an " if name[:1] in "aeiou" else "a ") + name


def tinker(world, mind):
    """A tinkering session. Returns (recipe or None, line or None)."""
    ideas = tinker_ideas(world, mind)
    if not ideas:
        return None, None
    mind.s["daily"]["tinkers"] = mind.s["daily"].get("tinkers", 0) + 1
    weight, recipe = random.choices(ideas, weights=[w + 0.05 for w, _ in ideas])[0]
    lvl = crafting.tree_level(mind, recipe["tree"])
    chance = (TINKER_BASE + PER_LEVEL * lvl + CURIOUS * mind.mood["curiosity"]) * (0.2 + overlap(recipe, world, mind))
    if crafting.need_for(recipe, world, mind) >= 0.6:
        chance *= NEED_BONUS
    mind.practice(crafting.TREES.get(recipe["tree"], "building"), 0.5)
    if random.random() < min(MAX_CHANCE, chance):
        return recipe, learn(mind, recipe, "tinker")
    if random.random() < 0.15:
        mind.event(f"tinkering at the desk, {random.choice(MISHAPS)}")
        mind.nudge(silliness=0.04)
    return None, None


def from_book(mind, tags, world=None):
    """Reading can give it an idea in a tree the book is about. Returns a line or None."""
    tags = {t.lower() for t in tags}
    if found_one_today(mind):
        return None
    ideas = [r for r in crafting.discoverable(mind, world) if TREE_TAGS.get(r["tree"], set()) & tags]
    if not ideas or random.random() > READ_CHANCE:
        return None
    reading = [r for r in ideas if r["hint"] == "read"]
    return learn(mind, random.choice(reading or ideas), "read")


# --- brewing ------------------------------------------------------------------
def can_brew(world):
    return world.has_tool("mortar") and _held(world, "pond water") and any(_held(world, u) for u in UNUSUAL)


def brewable(world, mind):
    """Known brews it has everything for."""
    return [r for r in crafting.known(mind, brews=True) if not crafting.missing(r, world)]


def _take(world, items):
    for k in items:
        world.take_item(k) or world.take_item(k, 1, "chest")


def brew(world, mind):
    """A session at the mortar. Makes a known brew if it can, otherwise experiments.
    Returns (outcome, item or None, line): outcome is made, discovered, muddle or fizzled."""
    known = brewable(world, mind)
    if known and random.random() < 0.7:
        r = random.choice(known)
        _take(world, r["materials"])
        world.add_item(r["name"])
        mind.practice("alchemy", 3)
        mind.event(f"brewed a {r['name']}", "brewed")
        return "made", r["name"], None
    odd = [u for u in UNUSUAL if _held(world, u)]
    if not odd or not _held(world, "pond water"):
        return "fizzled", None, None
    if len(odd) >= 2 and random.random() < 0.25:                     # two odd ones at once
        _take(world, odd[:2] + ["pond water"])
        world.add_item("muddle")
        mind.practice("alchemy", 2)
        mind.event(f"mixed {odd[0]} and {odd[1]} by mistake and made a muddle", "brewed")
        return "muddle", "muddle", "Oops. That's a muddle."
    mix = {random.choice(odd), "pond water"}
    third = [k for k in ("coal", "feather", "clay", "gem") if _held(world, k)] \
        if (world.fixture("alembic") or {}).get("state") == "mended" else []
    if third and random.random() < 0.4:              # the alembic opens up stranger mixtures
        mix.add(random.choice(third))
    elif _held(world, "moss") and random.random() < 0.5:
        mix.add("moss")
    match = next((r for r in crafting.recipes() if r["place"] == "brew" and set(r["materials"]) == mix), None)
    _take(world, mix)
    if match and match in crafting.discoverable(mind, world) and not found_one_today(mind):
        learn(mind, match, "experiment")
        world.add_item(match["name"])
        mind.practice("alchemy", 3)
        return "discovered", match["name"], f"It worked! A {match['name']}!"
    mind.practice("alchemy", 1)                                       # you learn from disasters
    mind.event(f"tried mixing {' and '.join(sorted(mix))}: {random.choice(FIZZLES)}")
    mind.nudge(happiness=-0.03, grumpiness=0.03, silliness=0.05)
    return "fizzled", None, None


# --- cooking --------------------------------------------------------------------
from world import RAW_FOOD  # noqa: E402

SUSPICIOUS = "suspicious stew"     # what a failed experiment makes, if it isn't charcoal


def can_cook(world):
    return bool(world.builds("campfire")) and any(_held(world, k) for k in RAW_FOOD)


def cookable(world, mind):
    """Known dishes it has everything for (stews need the stew pot)."""
    return [r for r in crafting.known(mind, brews="dish") if not crafting.missing(r, world)
            and ("stew pot" not in r["after"] or world.has_tool("stew_pot"))]


def cook(world, mind):
    """A session at the campfire. Cooks a known dish, or experiments.
    Returns (outcome, item or None, line): made, discovered, suspicious or burnt."""
    known = cookable(world, mind)
    if known and random.random() < 0.75:
        r = random.choice(known)
        _take(world, r["materials"] if all(v == 1 for v in r["materials"].values())
              else [k for k, v in r["materials"].items() for _ in range(v)])
        world.add_item(r["name"])
        mind.practice("cooking", 2)
        mind.event(f"cooked a {r['name']}", "cooked")
        return "made", r["name"], None
    raw = [k for k in RAW_FOOD if _held(world, k)]
    if not raw:
        return "burnt", None, None
    pick = random.sample(raw, min(len(raw), random.choice((1, 1, 2))))
    match = next((r for r in crafting.recipes() if r["place"] == "dish" and set(r["materials"]) == set(pick)
                  and all(world.have(k) >= v for k, v in r["materials"].items())), None)
    if match and match in crafting.discoverable(mind, world) and not found_one_today(mind) \
            and ("stew pot" not in match["after"] or world.has_tool("stew_pot")):
        _take(world, [k for k, v in match["materials"].items() for _ in range(v)])
        learn(mind, match, "experiment")
        world.add_item(match["name"])
        mind.practice("cooking", 3)
        return "discovered", match["name"], f"Oh! {match['name'].capitalize()}!"
    _take(world, pick)
    mind.practice("cooking", 1)
    if random.random() < 0.5:
        world.add_item(SUSPICIOUS)
        mind.event(f"threw {' and '.join(pick)} in a pot and made a suspicious stew")
        return "suspicious", SUSPICIOUS, random.choice(["It's... a stew.", "I'm not sure what this is.",
                                                       "It's looking back at me."])
    world.add_item("charcoal")
    mind.event(f"tried cooking {' and '.join(pick)} and made charcoal")
    mind.nudge(happiness=-0.03, grumpiness=0.03, silliness=0.03)
    return "burnt", None, None


# --- smithing (the tower's forge, once mended) -----------------------------------
SMITH_POOL = ["copper ore", "iron ore", "coal", "copper ingot", "iron ingot"]


def can_smith(world):
    return (world.fixture("forge") or {}).get("state") == "mended" and any(_held(world, k) for k in SMITH_POOL)


def smithable(world, mind):
    return [r for r in crafting.known(mind, brews="smelt") if not crafting.missing(r, world)]


def smith(world, mind):
    """A session at the forge. Returns (outcome, item or None, line): made, discovered or slag."""
    known = smithable(world, mind)
    if known and random.random() < 0.75:
        r = random.choice(known)
        _take(world, r["materials"])
        world.add_item(r["name"])
        mind.practice("smithing", 3)
        mind.event(f"forged {crafting_a(r['name'])}", "forged")
        return "made", r["name"], None
    held = [k for k in SMITH_POOL if _held(world, k)]
    if not held:
        return "slag", None, None
    pick = random.sample(held, min(len(held), random.choice((1, 2))))
    match = next((r for r in crafting.recipes() if r["place"] == "smelt" and set(r["materials"]) == set(pick)), None)
    if match and match in crafting.discoverable(mind, world) and not found_one_today(mind):
        _take(world, pick)
        learn(mind, match, "experiment")
        world.add_item(match["name"])
        mind.practice("smithing", 3)
        return "discovered", match["name"], f"Look! {crafting_a(match['name']).capitalize()}!"
    _take(world, pick)
    world.add_item("slag")
    mind.practice("smithing", 1)
    mind.event(f"heated {' and '.join(pick)} in the forge and got a lump of slag")
    mind.nudge(happiness=-0.03, grumpiness=0.04, silliness=0.02)
    return "slag", None, random.choice(["Slag. Lovely.", "That's not a sword.", "It was meant to be a pipe."])


def crafting_a(name):
    return a(name)
