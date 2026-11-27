"""The little farm the creature lives on: tiles, crops, forage, weather, seasons, time."""

import json
import os
import random
from collections import deque
from datetime import date, datetime, timedelta

import config

import areas
import peddler

W, H = config.WORLD_W, config.WORLD_H          # the whole world (several areas; see areas.py)
AW, AH = config.MAP_W, config.MAP_H            # one area: the farm is the first

CROPS = {  # name: (workdays to ripen, colour of the ripe crop)
    "turnip":     (3, (235, 225, 240)),
    "carrot":     (4, (240, 140, 40)),
    "strawberry": (5, (225, 40, 60)),
    "sunflower":  (5, (250, 210, 40)),
    "pumpkin":    (6, (235, 120, 20)),
    "blueberry":  (5, (70, 90, 210)),
}
FORAGE = {
    "spring": ["daffodil", "wild leek", "dandelion", "mushroom"],
    "summer": ["wild berries", "sweet pea", "feather"],
    "autumn": ["mushroom", "mushroom", "hazelnut", "red leaf"],
    "winter": ["winter root", "holly sprig", "icicle", "mushroom"],
    "any":    ["shiny pebble", "snail shell", "lost button", "feather", "stone", "stone", "twig"],
}
FOOD = set(CROPS) | {"wild berries", "hazelnut", "mushroom", "wild leek", "winter root", "bag of sweets"}
RAW_FOOD = FOOD | {"fish"}             # what it can cook (fish has to be cooked first)
# What comes out of the pond on a line (weights; see creature._plan_fish). The bottle has a
# note in it, written by the AI (life._bottle_note), and becomes a glass jar.
CATCHES = {"fish": 45, "minnow": 18, "nothing": 25, "old boot": 6, "pond weed": 6, "golden carp": 0.4,
           "message in a bottle": 3}
# Building materials it can find itself, and where (see creature._plan_gather). Tools make
# them easier: an axe for wood, a pickaxe for stone, a spade for clay; pond water needs a flask.
GATHERABLE = {"wood": "tree", "twig": "ground", "stone": "ground", "reed": "pond", "clay": "pond", "straw": "meadow",
              "moss": "bark", "pond water": "pond"}
# Foraging a mushroom sometimes turns up an odd one instead: not for eating, for alchemy.
UNUSUAL = ["glowcap", "puffball", "wobblecap", "moon mushroom"]
UNUSUAL_CHANCE = 0.08        # + 0.02 per foraging level

# --- carrying ---------------------------------------------------------------
POCKET_SLOTS, POCKET_STACK = 6, 10     # different kinds of thing it can carry, and how many of each
CHEST_SLOTS, CHEST_STACK = 20, 99      # the chest at home (storage builds add slots)
PERISHABLE = {"mushroom", "wild berries", "fish", "minnow", "hazelnut", "wild leek"}   # spoil overnight
MAX_BUILDS = 16                        # things it has built standing in the world at once
MAX_MAILBOX = 6
WEATHER_ODDS = {   # season: [(weather, weight)]
    "spring": [("sunny", 45), ("cloudy", 30), ("rain", 25)],
    "summer": [("sunny", 65), ("cloudy", 20), ("rain", 15)],
    "autumn": [("sunny", 35), ("cloudy", 35), ("rain", 30)],
    "winter": [("sunny", 30), ("cloudy", 35), ("snow", 35)],
}

# Fixed landmarks (tile coordinates)
LAYOUT = 3                    # bump when the map layout changes; old saves are migrated
HOUSE = (1, 0, 8, 6)          # x, y, w, h  (outer walls included; drawn as a roofless cutaway)
HOUSE_DOOR = (4, 5)           # the doorway in the front wall
DOOR = (4, 6)                 # tile in front of the door
# Furniture inside (interior is x 2..7, y 1..4)
BED = (2, 1)                  # head of the bed (bed covers this tile and the one below)
RUG = (3, 2, 3, 2)            # x, y, w, h (decoration only, walkable)
SHELVES = [(4, 1), (5, 1), (6, 1)]  # the library
DESK = (7, 2)                 # desk + chair; the creature sits at (7, 3)
PLANT = (7, 4)
CHEST = (2, 4)
FURNITURE = SHELVES + [DESK, PLANT, CHEST]
INSIDE = {"bed": BED, "read": (5, 2), "desk": (7, 3), "rug": (4, 3), "chest": (3, 4)}
HOUSE_BUILD_SPOTS = [(6, 4), (3, 1)]   # where indoor builds (crates...) can go
MAILBOX = (5, 7)
FARM = (9, 2, 8, 5)           # area where soil can be tilled
POND_C, POND_R = (19.0, 9.5), (3.4, 2.3)
OAK = (21, 3)
BENCH = (15, 10)
SPOTS = {"pond": (16, 9), "oak": (21, 4), "bench": BENCH, "home": INSIDE["rug"], "mailbox": (4, 7),
         "meadow": (6, 10), "farm": (12, 7)}


def in_house(x, y):
    hx, hy, hw, hh = HOUSE
    return hx <= x < hx + hw and hy <= y < hy + hh


def season_of(d):
    return ["winter", "winter", "spring", "spring", "spring", "summer",
            "summer", "summer", "autumn", "autumn", "autumn", "winter"][d.month - 1]


class Clock:
    """Real time by default; `speed` > 1 fast-forwards for testing."""

    def __init__(self, speed=1.0, start=None):
        self.speed = speed
        self.real0 = datetime.now()
        self.sim0 = start or self.real0

    def now(self):
        return self.sim0 + (datetime.now() - self.real0) * self.speed

    def is_awake_time(self, t=None):
        t = t or self.now()
        return t.weekday() in config.WORK_DAYS and config.WAKE_HOUR <= t.hour < config.SLEEP_HOUR

    def light(self, t=None):
        """0 = night, 1 = full daylight."""
        t = t or self.now()
        h = t.hour + t.minute / 60
        if h < 6 or h >= 20: return 0.0
        if h < 9: return (h - 6) / 3
        if h < 16: return 1.0
        return max(0.0, 1 - (h - 16) / 4)


class World:
    def __init__(self, data=None):
        self.d = data or self._generate()
        self._walk = None
        import art
        art.ensure_box(self)

    # ---------- creation ----------
    def _generate(self):
        rng = random.Random()
        ground = [["grass"] * W for _ in range(H)]
        blocked = set()
        # pond
        for y in range(AH):
            for x in range(AW):
                if ((x + .5 - POND_C[0]) / POND_R[0]) ** 2 + ((y + .5 - POND_C[1]) / POND_R[1]) ** 2 < 1:
                    ground[y][x] = "water"
                    blocked.add((x, y))
                elif ((x + .5 - POND_C[0]) / (POND_R[0] + 1)) ** 2 + ((y + .5 - POND_C[1]) / (POND_R[1] + 1)) ** 2 < 1:
                    ground[y][x] = "sand"
        # paths: door -> farm, door -> south -> pond
        for x in range(DOOR[0], FARM[0] + 1):
            ground[DOOR[1]][x] = "path"
        for y in range(DOOR[1], 11):
            ground[y][DOOR[0]] = "path"
        for x in range(DOOR[0], BENCH[0] + 1):
            ground[11][x] = "path"
        # house: walls round the edge, floor inside, a doorway in the front wall
        hx, hy, hw, hh = HOUSE
        for y in range(hy, hy + hh):
            for x in range(hx, hx + hw):
                edge = x in (hx, hx + hw - 1) or y in (hy, hy + hh - 1)
                ground[y][x] = "wall" if edge and (x, y) != HOUSE_DOOR else "floor"
                if ground[y][x] == "wall":
                    blocked.add((x, y))
        blocked |= set(FURNITURE)
        blocked.add(MAILBOX)
        blocked.add(BENCH)
        # trees: the big oak + a forest edge + a few scattered
        trees = [OAK]
        for x in range(AW):
            if rng.random() < 0.55: trees.append((x, AH - 1))
            if rng.random() < 0.3 and x > 9: trees.append((x, 0))
        for y in range(AH):
            if rng.random() < 0.5: trees.append((AW - 1, y))
            if rng.random() < 0.4 and y > 5: trees.append((0, y))
        for _ in range(6):
            trees.append((rng.randint(1, AW - 2), rng.randint(6, AH - 2)))
        fx, fy, fw, fh = FARM
        def free(x, y):
            return (ground[y][x] in ("grass",) and (x, y) not in blocked
                    and not (fx - 1 <= x <= fx + fw and fy - 1 <= y <= fy + fh)
                    and (x, y) not in SPOTS.values() and (x, y) != DOOR)
        trees = [t for t in set(trees) if free(*t) or t == OAK]
        blocked |= set(trees)
        flowers = [(x, y) for x, y in ((rng.randint(1, AW - 2), rng.randint(5, AH - 2)) for _ in range(30))
                   if free(x, y) and (x, y) not in trees]
        # starting soil
        soil = [(fx + i, fy + j) for j in range(2) for i in range(3)]
        for x, y in soil:
            ground[y][x] = "soil"
        d = {
            "ground": ground, "trees": trees, "flowers": flowers, "blocked": sorted(blocked),
            "crops": {},            # "x,y" -> {"type", "growth", "watered"}
            "forage": [],           # {"x","y","item"}
            "decor": [],            # {"x","y","kind","title"}
            "inventory": {"turnip seeds": 3, "carrot seeds": 2, "sunflower seeds": 1},
            "mailbox": [],          # gifts from Aaron waiting to be found: {"item", "qty"}
            "outbox": [],           # letters it posted for Aaron: {"id", "to", "title", "text", "day", "read"}
            "chest": {},            # stored at home
            "tools": [],            # built tools it carries (don't use pocket slots)
            "builds": [],           # {"x","y","kind","effect","amount","day"}
            "trees_used": {},       # "x,y" -> day a tree last gave wood
            "crow_day": None,       # last day a crow got a crop
            "day": None, "weather": "sunny", "season": season_of(date.today()),
            "layout": LAYOUT,
        }
        areas.generate(d, rng)                      # the woods, the mine, the tower
        return d

    # ---------- persistence ----------
    @classmethod
    def load(cls):
        try:
            with open(config.WORLD_FILE, encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, json.JSONDecodeError):
            return cls()
        if d.get("layout") != LAYOUT:
            d = cls._migrate(d)
        for k, v in (("chest", {}), ("tools", []), ("builds", []), ("trees_used", {}), ("crow_day", None)):
            d.setdefault(k, v)
        d["mailbox"] = [m if isinstance(m, dict) else {"item": m, "qty": 1} for m in d.get("mailbox", [])]
        return cls(d)

    @classmethod
    def _migrate(cls, old):
        """New map layout: rebuild the map, keep the farm, belongings and weather."""
        new = cls()
        d = new.d
        fx, fy, fw, fh = FARM
        for y, row in enumerate(old.get("ground", [])):
            for x, g in enumerate(row):
                if g == "soil" and fx <= x < fx + fw and fy <= y < fy + fh:
                    d["ground"][y][x] = "soil"
        d["crops"] = {k: v for k, v in old.get("crops", {}).items()
                      if d["ground"][int(k.split(",")[1])][int(k.split(",")[0])] == "soil"}
        for key in ("inventory", "mailbox", "day", "weather", "season", "chest", "tools", "trees_used", "crow_day"):
            if key in old:
                d[key] = old[key]
        d["builds"] = [b for b in old.get("builds", []) if b["x"] < AW and b["y"] < AH]
        for b in d["builds"]:
            d["trees"] = [t for t in d["trees"] if tuple(t) != (b["x"], b["y"])]
        new._walk = None
        d["decor"] = [x for x in old.get("decor", [])
                      if d["ground"][x["y"]][x["x"]] == "grass" and new.walkable(x["x"], x["y"])]
        d["forage"] = [f for f in old.get("forage", [])
                       if d["ground"][f["y"]][f["x"]] in ("grass", "sand") and new.walkable(f["x"], f["y"])]
        new._walk = None
        return d

    def save(self):
        config.DATA_DIR.mkdir(parents=True, exist_ok=True)
        tmp = config.WORLD_FILE.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(json.dumps(self.d, separators=(",", ":")))     # one write: much faster than streaming
        os.replace(tmp, config.WORLD_FILE)

    # ---------- queries ----------
    @property
    def weather(self): return self.d["weather"]

    @property
    def season(self): return self.d["season"]

    @property
    def inventory(self): return self.d["inventory"]

    def ground(self, x, y): return self.d["ground"][y][x]

    def blocked(self):
        if self._walk is None:
            self._walk = ({tuple(b) for b in self.d["blocked"]}
                          | {(x["x"], x["y"]) for x in self.d["decor"]}
                          | {(b["x"], b["y"]) for b in self.d.get("builds", [])})
        return self._walk

    def walkable(self, x, y):
        if not (0 <= x < W and 0 <= y < H) or (x, y) in self.blocked():
            return False
        if y >= AH and areas.area_at(x, y) == "mine" and not self.has_tool("lamp"):
            return False                              # too dark to go in without a lamp
        return True

    # ---------- areas (see areas.py) ----------
    def area_of(self, x, y):
        return areas.area_at(int(round(x)), int(round(y)))

    def is_open(self, name):
        return name in self.d.get("opened", [])

    def fixture(self, name):
        return self.d.get("fixtures", {}).get(name)

    def open_gate(self, name, area=None):
        """A gate fixture opens (bramble cut, rubble cleared, door unlocked, cave-in propped)."""
        f = self.fixture(name)
        if not f or f["state"] == "open":
            return False
        f["state"] = "open"
        self.d["blocked"] = [b for b in self.d["blocked"] if tuple(b) != (f["x"], f["y"])]
        if area and area not in self.d["opened"]:
            self.d["opened"].append(area)
        self._walk = None
        return True

    def mend(self, name):
        f = self.fixture(name)
        if f and f["state"] == "broken":
            f["state"] = "mended"
            return True
        return False

    def path(self, start, goal):
        """BFS on the tile grid. Returns list of tiles (excluding start) or None."""
        start, goal = tuple(start), tuple(goal)
        if start == goal:
            return []
        if not self.walkable(*goal):
            # Stand next to it instead
            near = [(goal[0] + dx, goal[1] + dy) for dx, dy in ((0, 1), (1, 0), (-1, 0), (0, -1))]
            near = [n for n in near if self.walkable(*n)]
            if not near:
                return None
            goal = min(near, key=lambda n: abs(n[0] - start[0]) + abs(n[1] - start[1]))
        prev, q = {start: None}, deque([start])
        while q:
            cur = q.popleft()
            if cur == goal:
                out = []
                while cur != start:
                    out.append(cur)
                    cur = prev[cur]
                return out[::-1]
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                n = (cur[0] + dx, cur[1] + dy)
                if n not in prev and self.walkable(*n):
                    prev[n] = cur
                    q.append(n)
        return None

    def soil_tiles(self):
        blocked = self.blocked()
        return [(x, y) for y in range(H) for x in range(W) if self.d["ground"][y][x] == "soil" and (x, y) not in blocked]

    def crop_at(self, x, y):
        return self.d["crops"].get(f"{x},{y}")

    def ripe(self, c):
        return c["growth"] >= CROPS[c["type"]][0]

    def stage(self, c):
        return min(3, int(4 * c["growth"] / CROPS[c["type"]][0]))

    def tillable(self):
        fx, fy, fw, fh = FARM
        return [(x, y) for y in range(fy, fy + fh) for x in range(fx, fx + fw) if self.ground(x, y) == "grass"]

    def seeds(self):
        return {k[:-6]: v for k, v in self.inventory.items() if k.endswith(" seeds") and v > 0}

    # ---------- pockets and chest ----------
    @property
    def chest(self): return self.d["chest"]

    def pocket_slots(self):
        return POCKET_SLOTS + sum(b.get("amount", 0) for b in self.d["tools"] if b.get("effect") == "pockets")

    def chest_slots(self):
        return CHEST_SLOTS + sum(b.get("amount", 0) for b in self.d["builds"] if b.get("effect") == "storage")

    def has_tool(self, effect):
        return any(t.get("effect") == effect for t in self.d["tools"])

    @staticmethod
    def _room(store, slots, stack, item):
        if item in store:
            return max(0, stack - store[item])
        return stack if len([k for k, v in store.items() if v > 0]) < slots else 0

    def room(self, item, where="pockets"):
        import art
        if art.is_supply(item) or item in art.ALIASES:
            return max(0, 20 - art.box(self).get(item, 0))
        if where == "chest":
            return self._room(self.chest, self.chest_slots(), CHEST_STACK, item)
        return self._room(self.inventory, self.pocket_slots(), POCKET_STACK, item)

    def pockets_full(self):
        return len(self.inventory) >= self.pocket_slots()

    def have(self, item):
        """How many it owns, pockets and chest together (art things: in its art box)."""
        import art
        if art.is_supply(item):
            return art.box(self).get(item, 0)
        return self.inventory.get(item, 0) + self.chest.get(item, 0)

    def add_item(self, item, n=1, where="pockets"):
        """Adds as many as fit. Returns how many were added. Art things (paper, paint...) go in
        its art box, which never fills up its pockets or chest (see art.py)."""
        import art
        if item in art.ALIASES:                      # "paints", "a canvas"...: what it actually gets
            what, each = art.ALIASES[item]
            for it in (what if isinstance(what, tuple) else (what,)):
                self.add_item(it, n * each)
            return n
        if art.is_supply(item):
            b = art.box(self)
            n = max(0, min(n, 20 - b.get(item, 0)))
            if n:
                b[item] = b.get(item, 0) + n
            return n
        store = self.chest if where == "chest" else self.inventory
        n = min(n, self.room(item, where))
        if n > 0:
            store[item] = store.get(item, 0) + n
        return n

    def take_item(self, item, n=1, where="pockets"):
        import art
        if art.is_supply(item):
            b = art.box(self)
            if b.get(item, 0) >= n:
                b[item] -= n
                if not b[item]:
                    del b[item]
                return True
            return False
        store = self.chest if where == "chest" else self.inventory
        if store.get(item, 0) >= n:
            store[item] -= n
            if not store[item]:
                del store[item]
            return True
        return False

    def move(self, item, n, to="chest"):
        """Pockets -> chest (to="chest") or chest -> pockets. Returns how many moved."""
        src = "pockets" if to == "chest" else "chest"
        have = (self.inventory if src == "pockets" else self.chest).get(item, 0)
        n = min(n, have, self.room(item, to))
        if n > 0:
            self.take_item(item, n, src)
            self.add_item(item, n, to)
        return n

    def describe(self, clock):
        import art
        t = clock.now()
        crops = self.d["crops"].values()
        ripe = sum(1 for c in crops if self.ripe(c))
        dry = sum(1 for c in crops if not c["watered"] and not self.ripe(c))
        inv = ", ".join(f"{k} x{v}" for k, v in self.inventory.items() if v) or "empty pockets"
        chest = ", ".join(f"{k} x{v}" for k, v in self.chest.items() if v) or "empty"
        builds = ", ".join(sorted({b["kind"] for b in self.d["builds"]} | {t["kind"] for t in self.d["tools"]}))
        return (f"World: {t:%A %H:%M}, {self.season}, {self.weather}. "
                f"Farm: {len(crops)} crops ({ripe} ripe, {dry} need water), "
                f"{len(self.soil_tiles()) - len(self.d['crops'])} empty plots. "
                f"Things to forage nearby: {len(self.d['forage'])}. {areas.describe_places(self)}\n"
                f"Pockets ({len(self.inventory)}/{self.pocket_slots()} slots): {inv}. "
                f"Chest at home ({len(self.chest)}/{self.chest_slots()} slots): {chest}. "
                f"Things you've built: {builds or 'nothing yet'}. {art.describe_box(self)} "
                f"{peddler.describe(self, clock)}")

    def till(self, x, y):
        self.d["ground"][y][x] = "soil"

    def plant(self, x, y, crop):
        if self.take_item(f"{crop} seeds"):
            self.d["crops"][f"{x},{y}"] = {"type": crop, "growth": 0, "watered": self.weather in ("rain",)}
            return True
        return False

    def water(self, x, y):
        c = self.crop_at(x, y)
        if c:
            c["watered"] = True

    def harvest(self, x, y):
        c = self.crop_at(x, y)
        if not c or not self.room(c["type"]):
            return None                 # pockets full: leave it in the ground for now
        del self.d["crops"][f"{x},{y}"]
        self.add_item(c["type"])
        seeds = 1 + (random.random() < 0.5)
        self.add_item(f"{c['type']} seeds", seeds)
        if random.random() < 0.5:
            self.add_item("straw")
        if random.random() < 0.15:  # occasionally discover a new kind of seed
            self.add_item(f"{random.choice(list(CROPS))} seeds")
        return c["type"]

    def pick_up(self, x, y):
        for f in self.d["forage"]:
            if (f["x"], f["y"]) == (x, y):
                if not self.room(f["item"]):
                    return None
                self.d["forage"].remove(f)
                self.add_item(f["item"])
                if random.random() < 0.2:
                    self.add_item(f"{random.choice(list(CROPS))} seeds")
                return f["item"]

    def place_decor(self, kind, title):
        """Put something it made into the garden. Returns the tile or None."""
        spots = [(x, y) for y in range(5, H - 1) for x in range(1, 9)
                 if self.ground(x, y) == "grass" and self.walkable(x, y)
                 and (x, y) not in [tuple(f) for f in self.d["flowers"]] and (x, y) not in SPOTS.values()]
        random.shuffle(spots)
        spot = next((p for p in spots[:15] if self._reachable_after(p)), None)   # never wall anything off
        if not spot:
            return None
        x, y = spot
        self.d["decor"].append({"x": x, "y": y, "kind": kind, "title": title[:40]})
        while len(self.d["decor"]) > 16:            # the oldest goes, but never its easel or sculptures
            old = next((d for d in self.d["decor"] if d["kind"] not in ("art_easel", "sculpture")), self.d["decor"][0])
            self.d["decor"].remove(old)
        self._walk = None
        return (x, y)

    # ---------- building ----------
    def _reachable_after(self, tile):
        """Would blocking `tile` cut off any important place, or the creature itself?"""
        pos = tuple(self.d.get("pos") or DOOR)
        if tuple(tile) == pos:
            return False
        self.d["builds"].append({"x": tile[0], "y": tile[1], "kind": "_probe"})
        self._walk = None
        try:
            start = DOOR
            ok = self.path(pos, DOOR) is not None and all(self.path(start, p) is not None for p in
                     list(SPOTS.values()) + list(INSIDE.values()) + [(x, y) for x, y in
                                                                     (tuple(map(int, k.split(","))) for k in self.d["crops"])])
        finally:
            self.d["builds"].pop()
            self._walk = None
        return ok

    def build_spot(self, place):
        """A free tile for a new build in the given zone, or None."""
        if len(self.d["builds"]) >= MAX_BUILDS:
            return None
        taken = self.blocked() | {(f["x"], f["y"]) for f in self.d["forage"]}
        avoid = set(SPOTS.values()) | set(INSIDE.values()) | {DOOR, HOUSE_DOOR}
        def ok(x, y):
            return (0 < x < W - 1 and 0 < y < H - 1 and (x, y) not in taken and (x, y) not in avoid
                    and not self.crop_at(x, y))
        if place == "house":
            cands = [p for p in HOUSE_BUILD_SPOTS if ok(*p)]
        elif place == "farm":
            fx, fy, fw, fh = FARM
            cands = [(x, y) for y in range(fy - 1, fy + fh + 1) for x in range(fx, fx + fw + 1)
                     if ok(x, y) and self.ground(x, y) == "grass"]
            def soil_near(p):
                return sum(1 for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                           if 0 <= p[0] + dx < W and 0 <= p[1] + dy < H and self.ground(p[0] + dx, p[1] + dy) == "soil")
            cands.sort(key=lambda p: -soil_near(p) + random.random())
            cands = cands[:6]
        elif place == "pond":
            cands = [(x, y) for y in range(H) for x in range(W) if ok(x, y) and self.ground(x, y) == "sand"]
        else:  # garden
            cands = [(x, y) for y in range(7, H - 1) for x in range(1, 10)
                     if ok(x, y) and self.ground(x, y) == "grass" and (x, y) not in [tuple(f) for f in self.d["flowers"]]]
        random.shuffle(cands)
        for p in cands[:12]:
            if self._reachable_after(p):
                return p
        return None

    def add_build(self, recipe, tile, day):
        rec = {"kind": recipe["name"], "effect": recipe.get("effect", "beauty"),
               "amount": recipe.get("amount", 0), "day": day}
        if recipe.get("shapes"):                  # one it designed itself (pitches.py): drawn from its sketch
            rec["shapes"] = recipe["shapes"]
        if recipe.get("place") == "tool":
            self.d["tools"].append(rec)
            return True
        if tile is None:
            return False
        rec.update(x=tile[0], y=tile[1])
        self.d["builds"].append(rec)
        self._walk = None
        return True

    def builds(self, effect=None):
        return [b for b in self.d["builds"] if effect is None or b.get("effect") == effect]

    def count_made(self, name):
        return sum(1 for b in self.d["builds"] + self.d["tools"] if b["kind"] == name)

    def movable_at(self, x, y):
        """A decoration or build at this tile (things Aaron can drag about)."""
        for lst in (self.d["builds"], self.d["decor"]):
            for b in lst:
                if (b["x"], b["y"]) == (x, y):
                    return b
        return None

    def move_thing(self, thing, x, y):
        """Move a build/decoration. Returns True if the new spot is allowed."""
        if not (0 < x < W - 1 and 0 < y < H - 1) or (x, y) == (thing["x"], thing["y"]):
            return False
        if self.ground(x, y) in ("water", "wall", "path") or (x, y) in self.blocked() or self.crop_at(x, y):
            return False
        if (x, y) in set(SPOTS.values()) | set(INSIDE.values()) | {DOOR, HOUSE_DOOR}:
            return False
        old = (thing["x"], thing["y"])
        thing["x"], thing["y"] = -1, -1          # pretend it's lifted while we test
        self._walk = None
        ok = self._reachable_after((x, y))
        thing["x"], thing["y"] = (x, y) if ok else old
        self._walk = None
        return ok

    def spawn_forage(self, n=1):
        taken = {(f["x"], f["y"]) for f in self.d["forage"]}
        for _ in range(n):
            woods = self.is_open("woods") and random.random() < 0.45
            if woods:                                 # the woods: mushrooms, berries, nuts
                pool, (ox, oy), ok = areas.WOODS_FORAGE, areas.area_origin("woods"), ("forest", "path")
            else:
                pool, (ox, oy), ok = FORAGE.get(self.season, []) + FORAGE["any"], (0, 0), ("grass", "sand")
            for _ in range(30):
                x, y = ox + random.randint(1, AW - 2), oy + random.randint(1, AH - 2)
                if (self.walkable(x, y) and self.ground(x, y) in ok and (x, y) not in taken
                        and not self.crop_at(x, y) and (not woods or self.reachable(x, y))):
                    self.d["forage"].append({"x": x, "y": y, "item": random.choice(pool)})
                    taken.add((x, y))
                    break
        self.d["forage"] = self.d["forage"][-14:]

    def reachable(self, x, y):
        """Can it get there from the front door? (Cached until something is built or opened.)"""
        if getattr(self, "_reach_key", None) != self._walk_key():
            seen, q = {DOOR}, deque([DOOR])
            while q:
                cx, cy = q.popleft()
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    n = (cx + dx, cy + dy)
                    if n not in seen and self.walkable(*n):
                        seen.add(n)
                        q.append(n)
            self._reach, self._reach_key = seen, self._walk_key()
        return (x, y) in self._reach

    def _walk_key(self):
        return (len(self.blocked()), tuple(self.d.get("opened", [])), self.has_tool("lamp"))

    def new_day(self, d):
        """Called at the first wake of each workday. Crops grow overnight if watered."""
        if self.d["day"] == d.isoformat():
            return []
        news = []
        self.d["season"] = season_of(d)
        for c in self.d["crops"].values():
            if self.season != "winter" and (c["watered"] or self.weather == "rain"):
                c["growth"] += 1
            c["watered"] = False
        options = WEATHER_ODDS[self.season]
        self.d["weather"] = random.choices([w for w, _ in options], [p for _, p in options])[0]
        if self.weather == "rain":
            for c in self.d["crops"].values():
                c["watered"] = True
        # what its builds do overnight
        for sp in self.builds("sprinkler"):
            for k, c in self.d["crops"].items():
                x, y = map(int, k.split(","))
                if abs(x - sp["x"]) <= 1 and abs(y - sp["y"]) <= 1:
                    c["watered"] = True
        if self.builds("net"):                     # the reed net catches things overnight
            catch = random.choice(["fish", "minnow", "minnow", "a very surprised frog"])
            if catch.startswith("a very"):
                news.append("found a very surprised frog in the net and let it go")
            elif self.add_item(catch, 1, "chest"):
                news.append(f"the net caught a {catch} overnight")
        if self.builds("compost"):
            junk = [k for k in list(self.chest) + list(self.inventory)
                    if k in ("red leaf", "feather", "dandelion", "snail shell", "twig") or k in CROPS]
            if junk:
                k = random.choice(junk)
                where = "chest" if self.chest.get(k) else "pockets"
                self.take_item(k, 1, where)
                got = self.add_item(f"{random.choice(list(CROPS))} seeds", 1, "chest")
                news.append(f"the compost bin turned a {k} into seeds" if got else "the compost bin gurgled")
        growing = [k for k, c in self.d["crops"].items() if c["growth"] > 0]
        if growing and not self.builds("scarecrow") and random.random() < 0.2:
            k = random.choice(growing)
            news.append(f"a crow pecked up my {self.d['crops'].pop(k)['type']} in the night!")
            self.d["crow_day"] = d.isoformat()
        ripe = sum(1 for c in self.d["crops"].values() if self.ripe(c))
        if ripe:
            news.append(f"{ripe} crops are ripe this morning")
        if d.weekday() == 0:                       # a new week: fallen branches, seams come back
            for k in self.d.get("logs", {}):
                self.d["logs"][k] = 3
            for s in self.d.get("seams", {}).values():
                if s["hp"] <= 0:
                    s.update(hp=random.randint(2, 4),
                             ore=random.choice(areas.ORES["deep" if s.get("deep") else "shallow"]))
        for store in (self.chest, self.inventory):  # perishables go off: a hoard doesn't keep
            for k in [k for k in store if k in PERISHABLE and store[k] > 3]:
                store[k] -= max(1, store[k] // 5)
        if self.weather != "snow":                 # snowmen don't last
            melted = [x for x in self.d["decor"] if x.get("kind") == "snowman"]
            if melted:
                self.d["decor"] = [x for x in self.d["decor"] if x.get("kind") != "snowman"]
                self._walk = None
                news.append("my snowman melted overnight")
        if config.PEDDLER and d.weekday() == peddler.DAY:             # the travelling peddler's day
            peddler.arrive(self, d.isoformat())
            news.append("the travelling peddler's cart is parked by the path today")
        self.d["forage"] = [f for f in self.d["forage"] if random.random() < 0.5]
        self.spawn_forage(random.randint(3, 5))
        self.d["day"] = d.isoformat()
        news.append(f"it's a {self.weather} {self.season} morning")
        return news
