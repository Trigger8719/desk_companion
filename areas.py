"""The places beyond the farm. The world is a grid of screens, one area each (25x14 tiles):

        [ farm  ][ woods ][ tower ]
        [ (void)][ mine  ]

The view follows the creature from area to area. They open up over weeks, each by something
it does, not by a timer:

  woods   a bramble blocks the path at the farm's east edge. It pushes through the day it
          really needs more wood than the farm's two trees give (creature._plan_explore).
  mine    a heap of rubble blocks the shaft at the bottom of the woods: clearing it takes a
          pickaxe and a few sessions. Inside it's dark: it can't go in without a miner's lamp.
          Deeper in, a cave-in needs pit props.
  tower   locked. The key turns up while it's digging in the mine. Inside: a broken forge,
          a broken alembic, a shelf of old tomes, and broken stairs up to a telescope.

Fixtures (world.d["fixtures"]) are the gates and workstations, each {"x", "y", "state"}:
gates are closed/open, workstations broken/mended. Their tiles are blocked (it stands next to
them). Generation is seeded per creature, so each creature's woods are its own.
"""

import random

import config

AW, AH = config.MAP_W, config.MAP_H            # one area = one screen
AREAS = {"farm": (0, 0), "woods": (1, 0), "tower": (2, 0), "mine": (1, 1)}
OUTDOORS = {"farm", "woods", "tower grounds"}
NAMES = {"farm": "the farm", "woods": "the woods", "tower": "the tower", "mine": "the mine"}

# --- woods ---
WOODS_GATE = (24, 12)                          # the bramble, on the farm's east edge
WOODS_PATH = [(x, 12) for x in range(15, 32)] + [(31, y) for y in range(6, 12)] + \
             [(x, 6) for x in range(31, 55)] + [(37, y) for y in range(7, 14)]
RING = (29, 3)                                 # a clearing with a mushroom ring
MINE_GATE = (37, 13)                           # rubble at the top of the shaft (bottom of the woods)

# --- mine (y 14-27) ---
MINE_TUNNELS = ([(37, y) for y in range(14, 18)] + [(x, y) for x in range(28, 47) for y in (17, 18)]
                + [(29, y) for y in range(19, 22)] + [(x, y) for x in range(27, 34) for y in range(22, 26)]
                + [(46, y) for y in range(19, 22)] + [(x, y) for x in range(40, 48) for y in range(22, 26)])
RAILS = [(x, 18) for x in range(30, 46)]
CAVE_IN = (46, 19)                             # pit props get it past this to the deep chamber
MINECART = (31, 17)
DEEP = {(x, y) for x in range(39, 49) for y in range(21, 27)} | {(46, 20), (46, 21)}

# --- tower (x 50-74) ---
TOWER = (57, 1, 13, 11)                        # x, y, w, h, walls included
TOWER_DOOR = (63, 11)
TOWER_PATH = [(x, 6) for x in range(50, 55)] + [(54, y) for y in range(6, 13)] + [(x, 12) for x in range(54, 64)]
FORGE, ALEMBIC, STAIRS, TELESCOPE = (59, 3), (67, 3), (66, 9), (68, 9)
TOMES = [(61, 2), (62, 2), (63, 2)]
INSIDE_TOWER = {"forge": (59, 4), "alembic": (67, 4), "tomes": (62, 3), "telescope": (67, 9), "middle": (63, 6)}

# Places to wander to, per area (creature._plan_explore)
SPOTS = {"woods": {"the mushroom ring": RING, "the woods path": (40, 6), "the old trees": (27, 8)},
         "tower": {"the tower door": (63, 12), "the hillside": (52, 10)},
         "mine": {"the rails": (38, 18), "the shaft": (37, 16)},
         "tower inside": {"the tower": INSIDE_TOWER["middle"]}}

# Quiet places to sit a while beyond the farm (creature._plan_pond), once the woods are open
SIT_SPOTS = {"woods": {"the mushroom ring": RING, "the old trees": (27, 8)},
             "tower": {"the hillside": (52, 10)}}

# What it can forage in each area (weights by repetition); farm pools are in world.FORAGE
WOODS_FORAGE = ["mushroom", "mushroom", "mushroom", "wild berries", "hazelnut", "pine cone", "acorn", "feather"]
ORES = {"shallow": ["stone", "stone", "coal", "coal", "copper ore"],
        "deep": ["coal", "iron ore", "iron ore", "copper ore", "gem", "fossil"]}


def area_at(x, y):
    a = (x // AW, y // AH)
    return next((name for name, pos in AREAS.items() if pos == a), None)


def area_origin(name):
    ax, ay = AREAS[name]
    return ax * AW, ay * AH


def in_tower(x, y):
    tx, ty, tw, th = TOWER
    return tx < x < tx + tw - 1 and ty < y < ty + th - 1


def generate(d, rng):
    """Fill the woods, mine and tower into a freshly generated world dict (farm already there)."""
    g, blocked, trees = d["ground"], set(map(tuple, d["blocked"])), set(map(tuple, d["trees"]))
    W, H = len(g[0]), len(g)
    for y in range(H):
        for x in range(W):
            a = area_at(x, y)
            if a is None:
                g[y][x] = "void"
                blocked.add((x, y))
            elif a == "woods":
                g[y][x] = "forest"
            elif a == "mine":
                g[y][x] = "rock"
                blocked.add((x, y))
            elif a == "tower":
                g[y][x] = "heath"
    # paths (the farm's row 12 path joins the woods path)
    for p in WOODS_PATH + TOWER_PATH:
        g[p[1]][p[0]] = "path"
        trees.discard(p)
        blocked.discard(p)
    # a solid hedge of trees along the farm's east edge: the bramble is the only way through
    for y in range(AH):
        if (AW - 1, y) != WOODS_GATE:
            trees.add((AW - 1, y))
            if g[y][AW - 1] == "path":
                g[y][AW - 1] = "grass"
    # woods: trees everywhere but the paths, their edges and the clearing
    near_path = {(x + dx, y + dy) for x, y in WOODS_PATH for dx in (-1, 0, 1) for dy in (-1, 0, 1)}
    ox, _ = area_origin("woods")
    for y in range(AH):
        for x in range(ox, ox + AW):
            if (x, y) in near_path or abs(x - RING[0]) + abs(y - RING[1]) <= 3 or g[y][x] != "forest":
                continue
            if rng.random() < 0.34:
                trees.add((x, y))
    # mine: tunnels, rails, seams in the rock beside them
    for x, y in MINE_TUNNELS:
        g[y][x] = "minefloor"
        blocked.discard((x, y))
    for p in RAILS:
        g[p[1]][p[0]] = "rails"
    floor = set(MINE_TUNNELS)
    seams = {}
    walls = sorted({(x + dx, y + dy) for x, y in floor for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))} - floor)
    walls = [w for w in walls if area_at(*w) == "mine" and w not in (MINE_GATE, CAVE_IN)]
    for w in rng.sample(walls, min(22, len(walls))):
        depth = "deep" if w in DEEP else "shallow"
        seams[f"{w[0]},{w[1]}"] = {"ore": rng.choice(ORES[depth]), "hp": rng.randint(2, 4), "deep": depth == "deep"}
    # tower: walls, floor, door
    tx, ty, tw, th = TOWER
    for y in range(ty, ty + th):
        for x in range(tx, tx + tw):
            edge = x in (tx, tx + tw - 1) or y in (ty, ty + th - 1)
            g[y][x] = "twall" if edge else "stonefloor"
            if edge:
                blocked.add((x, y))
            trees.discard((x, y))
    # woods extras: fallen logs and rubble beside the paths
    spare = [p for p in near_path if area_at(*p) == "woods" and g[p[1]][p[0]] == "forest" and p not in trees]
    rng.shuffle(spare)
    logs = {f"{x},{y}": 3 for x, y in spare[:4]}
    rubble = {f"{x},{y}": 3 for x, y in spare[4:7]}
    blocked |= {tuple(map(int, k.split(","))) for k in list(logs) + list(rubble)}
    # gates and workstations
    fixtures = {
        "bramble": {"x": WOODS_GATE[0], "y": WOODS_GATE[1], "state": "closed"},
        "mine rubble": {"x": MINE_GATE[0], "y": MINE_GATE[1], "state": "closed", "hp": 4},
        "cave-in": {"x": CAVE_IN[0], "y": CAVE_IN[1], "state": "closed"},
        "tower door": {"x": TOWER_DOOR[0], "y": TOWER_DOOR[1], "state": "closed"},
        "forge": {"x": FORGE[0], "y": FORGE[1], "state": "broken"},
        "alembic": {"x": ALEMBIC[0], "y": ALEMBIC[1], "state": "broken"},
        "stairs": {"x": STAIRS[0], "y": STAIRS[1], "state": "broken"},
        "telescope": {"x": TELESCOPE[0], "y": TELESCOPE[1], "state": "ok"},
        "minecart": {"x": MINECART[0], "y": MINECART[1], "state": "broken"},
    }
    for i, (x, y) in enumerate(TOMES):
        fixtures[f"tomes {i}"] = {"x": x, "y": y, "state": "ok"}
    for f in fixtures.values():
        blocked.add((f["x"], f["y"]))
        trees.discard((f["x"], f["y"]))
    g[WOODS_GATE[1]][WOODS_GATE[0]] = "path"
    g[MINE_GATE[1]][MINE_GATE[0]] = "path"
    g[CAVE_IN[1]][CAVE_IN[0]] = "minefloor"
    g[TOWER_DOOR[1]][TOWER_DOOR[0]] = "stonefloor"
    blocked |= trees
    d.update(trees=sorted(trees), blocked=sorted(blocked), fixtures=fixtures, seams=seams, logs=logs,
             rubble=rubble, opened=[], digs=0)


def describe_places(world):
    """For the AI: where it can go, and what's in the way."""
    f, out = world.d.get("fixtures", {}), []
    opened = set(world.d.get("opened", []))
    if "woods" in opened:
        out.append("the woods (east of the farm: fallen logs, mushrooms, moss, rubble)")
    else:
        out.append("a bramble blocks a path east of the farm; you don't know what's beyond it")
    if "woods" in opened:
        if f.get("mine rubble", {}).get("state") == "open":
            out.append("an old mine below the woods" + ("" if world.has_tool("lamp") else " (too dark to go in without a lamp)"))
        else:
            out.append("a heap of rubble over an old shaft in the woods (a pickaxe could clear it)")
        if f.get("tower door", {}).get("state") == "open":
            bits = [k for k in ("forge", "alembic", "stairs") if f[k]["state"] == "broken"]
            out.append("the old tower" + (f" (broken: {', '.join(bits)})" if bits else ""))
        else:
            out.append("a locked tower beyond the woods")
    return "Places: " + "; ".join(out) + "."
