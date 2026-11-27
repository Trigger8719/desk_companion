"""The creature's body and its moment-to-moment behaviour.

This runs locally every frame with no AI calls: it picks activities by scoring
them against mood, quirks, likes, time of day and the AI's latest 'focus', then
walks there and does them. The AI only steers (every few minutes); the body
fills the time in between. That's what keeps it lively within free-plan limits.
"""

import math
import random
import time

import config
import crafting
import areas
import art
import discovery
import peddler
import pitches
import potions
import views
import works
from mind import LOUNGING
from world import (BED, CATCHES, CROPS, DOOR, FOOD, GATHERABLE, INSIDE, RAW_FOOD, SPOTS, UNUSUAL, UNUSUAL_CHANCE,
                   H, W, in_house)

SPEED = 2.4   # tiles per second


def is_dish(item):
    r = crafting.get(item)
    return bool(r and r["place"] == "dish")


def edible(item):
    """Raw food, dishes it cooked, and the suspicious stew. (Fish has to be cooked first.)"""
    return item in FOOD or is_dish(item) or item == discovery.SUSPICIOUS


# Sessions a day for pastimes with a place of their own, so none can swallow the whole day
# (the matching quirk gets a couple more). Reading and making things have their own limits.
DAILY_CAPS = {"fish": (6, "angler"), "cook": (4, "chef"), "mine": (6, "prospector"), "smith": (5, "smith"),
              "stargaze": (3, "stargazer"), "ride": (3, None), "brew": (5, "alchemist"), "tinker": (4, None),
              "tidy": (4, "tidy")}
# Minutes a day for the easy, comfy pastimes (its quirk for that pastime allows half as much again).
# Uncapped, these two took over half its waking day and kept it on the farm.
# Commitment (mind.s["commitment"], 0..1) keeps it at its project: while it's high, the work
# and what feeds it win out over lounging. It fades while it does other things (per minute,
# faster for a silly creature) and carries partly over to the next morning.
COMMITTED = {"build", "gather", "stash", "eat", "rest", "mailbox"}   # doing these doesn't break its focus
COMMIT_FADE = 0.012
MINUTE_CAPS = {"pond": (80, "pond_philosopher"), "home": (90, "homebody")}

STUMBLE_CHANCE = 0.004      # per walk outdoors: it trips over something (see _stumble)
OUTDOOR = {"explore", "forage", "farm", "gather", "pond"}


class Step:
    def __init__(self, kind, target=None, secs=0.0, fn=None, pose="idle", label=""):
        self.kind, self.target, self.secs, self.fn, self.pose, self.label = kind, target, secs, fn, pose, label


class Creature:
    def __init__(self, world, mind, library=None):
        self.world, self.mind, self.library = world, mind, library
        pos = world.d.get("pos") or list(DOOR)
        self.x, self.y = float(pos[0]), float(pos[1])
        self.path = []
        self.steps = []
        self.step_t = 0.0
        self.pose = "idle"          # idle, walk, work, sit, sleep, read, dance, eat
        self.facing = 1
        self.activity = "waking up"
        self.focus = None           # from the AI: farm/explore/create/rest/home
        self.focus_until = 0
        self.want_plant = None
        self.recent = []            # recent activity names (for variety)
        self.doing = None           # activity key it's spending its time on (mind.spend)
        self.stuck = 0              # plans in a row whose destination it couldn't reach
        self.effect = None          # a potion's comic effect: {"kind", "until"} (potions.py)
        self.stash_rest = 0         # after a pointless trip to the chest, it leaves it a while
        self.bubble = None          # (text, kind, until)  kind: say/think
        self.emote = None           # (symbol, until)
        self.asleep_for_night = False
        self.wants_read = None      # book id, set when it sits down with a book
        self.wants_note = False     # set when it fishes up a message in a bottle (life writes the note)
        self.wants_work = None      # a work's id, set when it sits down to a session on it (life.py, works.py)
        self.wants_ponder = None    # {view, topic} or {pitch}: it sat down to think, or to design something (views.py, pitches.py)
        self.reads_left = 0         # set by life.py (daily research budget)
        self.reading = None         # title of the book in its hands
        self.carrying = None        # something it's moving
        self.anim = 0.0

    # ---------- helpers ----------
    @property
    def tile(self):
        return (int(round(self.x)), int(round(self.y)))

    def say(self, text, kind="say", secs=None):
        if self.effect and self.effect["kind"] == "muddle":
            text = " ".join(reversed(text.split()))    # muddled: talks backwards
        secs = secs or max(5, min(14, len(text) / 9))
        self.bubble = (text, kind, time.time() + secs)
        self.mind.heard(text)

    def emote_(self, sym, secs=2.5):
        self.emote = (sym, time.time() + secs)

    @property
    def busy_working(self):
        return self.pose in ("work", "walk", "dance")

    @property
    def visible(self):
        return True                  # the house is a cutaway now: always on show

    @property
    def indoors(self):
        return in_house(*self.tile)

    def go_to_bed(self):
        self.steps = [Step("goto", BED, label="heading home to bed"),
                      Step("wait", secs=1e9, pose="sleep", label="asleep in bed")]
        self.path = []
        self.asleep_for_night = True
        self.doing = None

    def wake(self):
        self.asleep_for_night = False
        if self.mind.s.get("project_work", {}) and (self.mind.s["project_work"] or {}).get("laid"):
            self.mind.s["commitment"] = round(self.mind.s.get("commitment", 0.0) * 0.6, 3)  # still on its mind
        else:
            self.mind.s["commitment"] = 0.0
        self.steps = []
        self.x, self.y = float(BED[0]), float(BED[1])
        self.pose = "idle"
        self.activity = "waking up"
        self.emote_("!")

    # ---------- per-frame update ----------
    def update(self, dt, clock):
        self.anim += dt
        if self.bubble and time.time() > self.bubble[2]:
            self.bubble = None
        if self.emote and time.time() > self.emote[1]:
            self.emote = None
        self._effects()
        if self.effect and self.effect["kind"] == "statue":    # frozen solid: nothing moves
            return
        if self.effect and self.effect["kind"] == "starlight" and random.random() < dt / 25 and not self.bubble:
            self.say(random.choice(potions.NONSENSE), "say")
        if not self.steps:
            if self.asleep_for_night:
                return
            self._choose(clock)
        if self.doing and not self.asleep_for_night:
            self.mind.spend(self.doing, dt * clock.speed / 60)
            c = self.mind.s.get("commitment", 0.0)
            if c and self.doing not in COMMITTED:          # drifting off: the pull of the project fades
                fade = COMMIT_FADE * (0.6 + 0.8 * self.mind.s["temperament"]["silliness"])
                self.mind.s["commitment"] = round(max(0.0, c - fade * dt * clock.speed / 60), 4)
        self._run_step(dt)
        self.world.d["pos"] = [round(self.x), round(self.y)]

    def _run_step(self, dt):
        if not self.steps:
            return
        s = self.steps[0]
        if s.label:
            self.activity = s.label
        if s.kind == "goto":
            if not self.path:
                p = self.world.path(self.tile, s.target)
                if p is None:          # unreachable, give up on this plan
                    self.steps = []
                    self.stuck += 1
                    if self.stuck >= 3:
                        self._clamber_out()
                    return
                self.stuck = 0
                if not p:
                    self.steps.pop(0)
                    self.path = []
                    return
                self.path = p
            tx, ty = self.path[0]
            dx, dy = tx - self.x, ty - self.y
            dist = math.hypot(dx, dy)
            speed = SPEED * (0.55 if self.mind.mood["energy"] < 0.25 else 1.0)
            if self.effect:
                speed *= potions.SPEED.get(self.effect["kind"], 1.0)
            if dist < 0.05:
                self.x, self.y = float(tx), float(ty)
                self.path.pop(0)
                if not self.path:
                    self.steps.pop(0)
                    if random.random() < STUMBLE_CHANCE and not self.indoors:
                        self._stumble()
            else:
                step = min(dist, speed * dt)
                self.x += dx / dist * step
                self.y += dy / dist * step
                if abs(dx) > 0.01:
                    self.facing = 1 if dx > 0 else -1
                    if self.effect and self.effect["kind"] == "muddle":
                        self.facing = -self.facing          # walks backwards
            self.pose = "walk"
        else:  # "wait" / "do"
            self.pose = s.pose
            self.step_t += dt
            if self.step_t >= s.secs:
                self.step_t = 0
                self.steps.pop(0)
                if s.fn:
                    s.fn()

    def _stumble(self):
        """A small comic setback: it trips over something. Dents its dignity, not much else."""
        what = random.choice(["a pebble", "its own feet", "a very rude turnip", "a twig", "nothing at all",
                              "a snail", "a clump of grass"])
        self.mind.nudge(happiness=-0.03, grumpiness=0.04, silliness=0.03)
        self.mind.event(f"tripped over {what}")
        self.emote_("!")

    def _clamber_out(self):
        """Walled in (by things it put down, or an old save): hop to the nearest tile that can
        still reach the door. A last resort; placing things is checked so it shouldn't happen."""
        w, (cx, cy) = self.world, self.tile
        free = sorted(((x, y) for y in range(H) for x in range(W) if w.walkable(x, y)),
                      key=lambda p: abs(p[0] - cx) + abs(p[1] - cy))
        for p in free[:200]:
            if w.path(p, DOOR) is not None:
                self.x, self.y = float(p[0]), float(p[1])
                self.path, self.stuck = [], 0
                self.mind.event("got boxed in and had to clamber over my own things")
                self.emote_("!")
                return

    # ---------- choosing what to do ----------
    def _choose(self, clock):
        hour = clock.now().hour
        m, w, mind = self.mind.mood, self.world, self.mind
        focus = self.focus if time.time() < self.focus_until else None
        options = []   # (score, name, builder)

        def add(name, score, builder, activity_key=None):
            if score <= 0:
                return
            cap = DAILY_CAPS.get(activity_key or name)
            if cap and mind.s["stats"]["today"].get(activity_key or name, 0) >= cap[0] + (2 if mind.has(cap[1]) else 0):
                return                                    # enough of that for today
            mcap = MINUTE_CAPS.get(activity_key or name)
            if mcap and mind.s["stats"]["minutes"].get(activity_key or name, 0) >= \
                    mcap[0] * (1.5 if mind.has(mcap[1]) else 1) + (45 if name == "home" and wet else 0):
                return                                    # had its fill of lazing about today
            score *= mind.weight(activity_key or name)
            c = mind.s.get("commitment", 0.0) if mind.s.get("project") else 0.0
            if c:
                if name in ("build", "gather"):
                    score *= 1 + 2.0 * c                      # locked in on the project
                elif (activity_key or name) in LOUNGING:
                    score *= 1 - 0.7 * c
            if focus and (activity_key or name) in FOCUS_MAP.get(focus, ()):
                score *= 1 + 1.2 * mind.fit(activity_key or name)   # the brain's steer, as far as it suits it
            score *= 0.5 ** self.recent[-4:].count(name)     # prefer variety
            options.append((score * random.uniform(0.7, 1.3), name, builder, activity_key or name))

        crops = [(tuple(map(int, k.split(","))), c) for k, c in w.d["crops"].items()]
        dry = [p for p, c in crops if not c["watered"] and not w.ripe(c)]
        ripe = [p for p, c in crops if w.ripe(c)]
        empty = [p for p in w.soil_tiles() if not w.crop_at(*p)]
        seeds = w.seeds()
        morning = 1.6 if hour < 12 else 1.0
        wet = w.weather in ("rain", "snow")
        here = w.area_of(self.x, self.y)

        if w.d["mailbox"]:
            first = w.d["mailbox"][0]["item"]
            if w.room(first) or w.room(first, "chest"):          # (otherwise it clears space first)
                add("mailbox", 6, self._plan_mailbox)
            elif not w.pockets_full():
                add("stash", 3.0, self._plan_stash)
        if dry and w.season != "winter":
            add("water", 2.2 * morning * (0.6 + len(dry) / 4), lambda: self._plan_water(dry), "farm")
        if ripe and w.room(w.crop_at(*ripe[0])["type"]):
            add("harvest", 3.0, lambda: self._plan_harvest(ripe), "farm")
        if empty and seeds and w.season != "winter":
            add("plant", 1.8, lambda: self._plan_plant(empty, seeds), "farm")
        if not empty and seeds and w.tillable() and len(w.soil_tiles()) < 16 and m["energy"] > 0.4:
            add("till", 0.9, self._plan_till, "farm")
        if any(w.room(f["item"]) for f in w.d["forage"]):     # (only what it has room for: no grabbing at air)
            add("forage", 1.2 + m["curiosity"] * 1.5, self._plan_forage)
        # --- pockets, chest and building ---
        free = w.pocket_slots() - len(w.inventory)
        fetch = self._wanted_from_chest()
        if (free <= 0 or (free == 1 and random.random() < 0.5) or fetch) and time.time() > self.stash_rest:
            add("stash", 4.0 if free <= 0 else 1.6, self._plan_stash)   # a chore, not a pastime
        daily = mind.daily(w.d.get("day") or "")
        proj = crafting.get(mind.s.get("project"))
        if mind.s.get("project") and (not proj or w.count_made(proj["name"]) >= proj["max"]):
            mind.s["project"], proj = None, None
        if proj:
            work = crafting.progress(mind, proj)
            miss = {} if work["laid"] else crafting.missing(proj, w)
            gather = [k for k in miss if crafting.gatherable(k, w)]
            finishing = work["done"] + 1 >= work["of"]
            if not miss and (not finishing or daily.get("builds", 0) < config.MAX_BUILDS_PER_DAY) \
                    and m["energy"] > 0.15:
                add("build", 2.2 + (0.6 if work["laid"] else 0), lambda: self._plan_build(proj))
            elif gather and not w.pockets_full():
                add("gather", 1.7, lambda: self._plan_gather(random.choice(gather)))
            elif miss and not gather and daily.get("builds", 0) < config.MAX_BUILDS_PER_DAY:
                # waiting on something only you can bring: it can get on with something else meanwhile
                ideas = [i for i in crafting.candidates(w, mind) if i[1]["name"] != proj["name"]
                         and all(crafting.gatherable(k, w) for k in crafting.missing(i[1], w))]
                if ideas and not daily.get("set_aside"):     # once a day at most: no dithering between plans
                    add("plan", 0.3 + ideas[0][0] * 1.0, lambda: self._plan_project(ideas[0][1]))
        elif daily.get("builds", 0) < config.MAX_BUILDS_PER_DAY:
            ideas = crafting.candidates(w, mind)
            if ideas:
                add("plan", 0.6 + ideas[0][0] * 1.4, lambda: self._plan_project(ideas[0][1]))
        # --- working things out, brewing, potions ---
        hunches = discovery.tinker_ideas(w, mind)
        if hunches:
            add("tinker", 0.3 + 0.5 * hunches[0][0], self._plan_tinker)
        odd = any(w.have(u) for u in UNUSUAL)
        if w.has_tool("mortar") and odd:
            if discovery.can_brew(w):
                add("brew", 0.7 + 0.6 * m["curiosity"] + 0.4 * len(discovery.brewable(w, mind)), self._plan_brew)
            elif not w.pockets_full():
                add("gather", 1.2, lambda: self._plan_gather("pond water"))
        if any(r["materials"].get("moss") for r in discovery.brewable(w, mind) + crafting.discoverable(mind)) \
                and not w.have("moss") and not w.pockets_full() and w.has_tool("mortar"):
            add("gather", 0.6, lambda: self._plan_gather("moss"))
        if w.has_tool("rod"):
            add("fish", 0.5 + 0.8 * mind.interest("fishing") + 0.3 * (1 - m["curiosity"]), self._plan_fish)
        if discovery.can_cook(w):
            hungry = 0.6 * max(0.0, 0.6 - m["energy"])
            add("cook", 0.5 + hungry + 0.3 * len(discovery.cookable(w, mind)) + 0.4 * mind.interest("cooking"),
                self._plan_cook)
        # --- the places beyond the farm (areas.py) ---
        f = w.d.get("fixtures", {})
        if not w.is_open("woods") and mind.s["workdays_lived"] >= 2:
            short = crafting.needs(w, mind).get("wood", 0) >= 0.45 or not any(
                w.d["trees_used"].get(f"{x},{y}") != w.d.get("day") for x, y in map(tuple, w.d["trees"]) if x < areas.AW)
            if short or random.random() < 0.08 + 0.1 * m["curiosity"]:      # what's behind that bramble?
                add("explore", 1.6 if short else 0.9 + m["curiosity"], self._plan_bramble)
        if w.is_open("woods") and f.get("mine rubble", {}).get("state") == "closed" and w.has_tool("pickaxe"):
            add("clear", 0.5 + 0.7 * m["curiosity"], self._plan_clear)
        if w.is_open("mine") and w.has_tool("lamp") and w.has_tool("pickaxe") and not w.pockets_full():
            add("mine", 0.6 + 0.9 * mind.interest("mining") + 0.4 * m["curiosity"], self._plan_mine)
        if w.have("rusty key") and f.get("tower door", {}).get("state") == "closed":
            add("explore", 3.0, self._plan_unlock)
        if discovery.can_smith(w):
            add("smith", 0.6 + 0.9 * mind.interest("smithing") + 0.3 * len(discovery.smithable(w, mind)), self._plan_smith)
        if w.is_open("tower") and f.get("stairs", {}).get("state") == "mended":
            add("stargaze", 0.4 + 0.9 * mind.interest("the stars") + 0.5 * (1 - clock.light()) + 0.3 * m["curiosity"],
                lambda: self._plan_stargaze(clock))
        if w.is_open("mine") and w.has_tool("lamp") and f.get("minecart", {}).get("state") == "mended":
            add("ride", 0.3 + 0.9 * m["silliness"], self._plan_ride)
        if w.weather in ("rain", "snow") and not mind.has("homebody"):
            add("play", 0.2 + 0.9 * m["silliness"], self._plan_puddles if w.weather == "rain" else self._plan_snowman)
        p = w.d.get("peddler") or {}
        if peddler.here(w, clock) and p.get("day") == clock.now().date().isoformat() \
                and not mind.s["daily"].get("traded"):
            add("trade", 2.5, self._plan_trade)
        held = potions.potions_held(w)
        if held and not self.effect:
            add("drink", 0.2 + 1.2 * mind.s["boredom"] + 0.8 * max(0, m["silliness"] - 0.4), lambda: self._plan_drink(held))
        things = w.d["decor"] + w.d["builds"]
        if things:
            add("tidy", min(0.45, 0.15 + 0.03 * len(things)), self._plan_tidy)    # rearranging: filler, not art
        add("explore", 0.6 + m["curiosity"] * 1.2, self._plan_explore)
        add("pond", 0.5 + m["grumpiness"] * 1.2 + (0.6 if m["happiness"] < 0.35 else 0), self._plan_pond)
        add("home", (0.4 + (0.8 if wet else 0) + m["grumpiness"] * 0.5) * (1 if here == "farm" or wet else 0.35),
            self._plan_home)                              # out in the woods, it doesn't trek home just to lounge
        if self.library and self.reads_left > 0 and self.library.books():
            indoors = 0.7 if wet else 0
            add("read", 0.5 + m["curiosity"] * 1.3 + indoors - (0.4 if m["energy"] < 0.2 else 0), self._plan_read)
        add("rest", (1 - m["energy"]) ** 2 * 5, self._plan_rest)
        food = [k for k in w.inventory if edible(k)]
        if food and m["energy"] < 0.55:
            add("eat", 1.5, lambda: self._plan_eat(food))
        add("dance", m["silliness"] ** 2 * 1.5, self._plan_dance)
        undecorated = [c for c in mind.s["creations"] if not c.get("placed")]
        if undecorated:
            add("decorate", 0.8, lambda: self._plan_decorate(undecorated[-1]))
        add("idle", 0.4, self._plan_idle)
        # --- works: long pieces of writing and lines of inquiry (works.py) ---
        pull = 3.0 * works.drive(mind) ** 2               # keen to get on with something, or happy lazing
        if m["energy"] > 0.12:
            # Quirks and interests choose between its works, but the drive sets how much of its day
            # they get (a scribbler writes more than it inquires, not more than it lazes).
            even = lambda key: pull / max(0.3, mind.weight(key)) ** 0.7
            # One option per kind (write / inquire), named by kind so a run of one cools off as
            # other pastimes do; with two pieces on the go, it turns to one of them at random.
            for key in works.KEYS:
                on = [wk for wk in works.active(mind) if wk["key"] == key and wk["idle"] < works.IDLE_SESSIONS]
                if on:
                    wk = random.choice(on)
                    base = works.APPEAL[key] * (1.0 if wk["sessions"] else 0.8)
                    add(key, base * even(key), lambda wk=wk: self._plan_work(wk), key)
            works.top_up(mind, w.d.get("day") or "")
            for slot in works.free_slots(mind):                  # the best idea for each kind it has room for
                idea = works.pick_idea(mind, {slot}, w)
                if idea:
                    key = works.KINDS[idea["kind"]]["key"]
                    going = any(wk["key"] == key for wk in works.active(mind))   # a second piece of a kind waits its turn
                    add(key, (0.6 if going else 1.0) * works.APPEAL[key] * even(key),
                        lambda idea=idea: self._plan_work(None, idea), key)
            # thinking properly about what it believes (views.py), or designing something of its own (pitches.py)
            day = w.d.get("day") or ""
            if pitches.due(mind, w, day):
                add("ponder", 1.6 * even("ponder"), lambda: self._plan_ponder(design=True), "ponder")
            elif views.due(mind, day):
                new = sum(len(v["evidence"]) for v in views.views(mind))
                add("ponder", (1.4 + 0.2 * min(4, new)) * even("ponder"), self._plan_ponder, "ponder")

        # --- art supplies it can make itself (the art tree), and clay when the art box is empty ---
        if any(i["kind"] in art.KINDS for i in works.ideas(mind)) or any(wk["key"] == "art" for wk in works.active(mind)):
            for r in crafting.known(mind, "supply"):
                if w.have(r["item"]) < 3 and all(w.have(k) >= v for k, v in r["materials"].items()):
                    add("make", 0.9 + 0.6 * mind.interest("art"), lambda r=r: self._plan_supply(r), "art")
                    break
            if "art" in works.free_slots(mind) and not any(art.can_make(w, k) for k in art.KINDS) \
                    and mind.s["daily"].get("art_sculpture", 0) < art.PER_DAY["sculpture"] \
                    and not w.pockets_full():
                add("gather", 0.6 + 0.6 * mind.interest("art"), lambda: self._plan_gather("clay"))

        # Best first; a plan that can't happen right now (no unchopped tree left today...)
        # falls through to the next, and only what it actually does counts towards its habits.
        for score, name, builder, key in sorted(options, key=lambda o: -o[0]):
            steps = builder()
            if steps:
                self.recent = (self.recent + [name])[-8:]
                mind.did(key)
                self.steps, self.doing = steps, key
                label = next((st.label for st in steps if st.label), None)
                felt = mind.begin(key, label)
                if w.weather in ("rain", "snow") and key in OUTDOOR and not mind.has("rain_lover"):
                    mind.nudge(grumpiness=0.02)                   # out in the wet again
                if felt:
                    self.emote_({"fresh": "!", "dull": "~", "comfort": "♪"}[felt])
                return
        self.steps, self.doing = [Step("wait", secs=3, label="dithering")], None

    # ---------- plans ----------
    def _plan_water(self, dry):
        dry = sorted(dry, key=lambda p: abs(p[0] - self.x) + abs(p[1] - self.y))[:4]
        steps = []
        for p in dry:
            steps += [Step("goto", p, label="watering the crops"),
                      Step("do", secs=0.7 if self.world.has_tool("watering_can") else 1.6, pose="work",
                           fn=lambda p=p: self.world.water(*p))]
        def done():
            self.mind.event(f"watered {len(dry)} crops")
            self.mind.practice("farming", 0.4 * len(dry))
        steps.append(Step("do", secs=0.1, fn=done))
        return steps

    def _plan_harvest(self, ripe):
        p = min(ripe, key=lambda p: abs(p[0] - self.x) + abs(p[1] - self.y))
        def done():
            crop = self.world.harvest(*p)
            if not crop and self.world.crop_at(*p):
                self.mind.did("pockets full")
            if crop:
                self.mind.practice("farming", 2)
                feel = self.mind.likes(crop)
                self.mind.enjoy(happiness=0.08 + 0.1 * feel, energy=-0.02)
                self.emote_("♥" if feel > 0.2 else "!")
                self.mind.event(f"harvested a {crop}" + (" (my favourite!)" if feel > 0.3 else ""), "harvest")
        return [Step("goto", p, label="harvesting"), Step("do", secs=2.0, pose="work", fn=done)]

    def _plan_plant(self, empty, seeds):
        if self.want_plant in seeds:
            crop = self.want_plant
        else:  # plant what it likes most, a bit randomly
            crop = max(seeds, key=lambda c: self.mind.likes(c) + random.random() * 0.4)
        p = random.choice(empty)
        def done():
            if self.world.plant(*p, crop):
                self.mind.practice("farming", 1)
                self.mind.event(f"planted {crop}")
                if crop == self.want_plant:
                    self.want_plant = None
        return [Step("goto", p, label=f"planting {crop}"), Step("do", secs=2.2, pose="work", fn=done)]

    def _plan_till(self):
        options = self.world.tillable()
        near = [p for p in options if any(abs(p[0] - s[0]) + abs(p[1] - s[1]) == 1 for s in self.world.soil_tiles())]
        p = random.choice(near or options)
        def done():
            self.world.till(*p)
            self.mind.practice("farming", 1.5)
            self.mind.enjoy(energy=-0.04)
            self.mind.event("dug a new plot in the farm")
        secs = 1.8 if self.world.has_tool("spade") else 3.5
        return [Step("goto", p, label="digging a new plot"), Step("do", secs=secs, pose="work", fn=done)]

    def _plan_forage(self):
        fits = [f for f in self.world.d["forage"] if self.world.room(f["item"])]
        if not fits:
            return None
        f = min(fits, key=lambda f: abs(f["x"] - self.x) + abs(f["y"] - self.y))
        p = (f["x"], f["y"])
        def done():
            item = self.world.pick_up(*p)
            if not item:
                if any((f["x"], f["y"]) == p for f in self.world.d["forage"]):
                    self.mind.did("pockets full")
                return
            self.mind.practice("foraging", 1)
            if item == "mushroom" and random.random() < UNUSUAL_CHANCE + 0.02 * self.mind.level("foraging"):
                odd = random.choice(UNUSUAL)              # not one for the pot
                self.world.take_item("mushroom") or self.world.take_item("mushroom", 1, "chest")
                self.world.add_item(odd)
                item = odd
                self.say(random.choice([f"Ooh. That's not a normal mushroom.", f"A {odd}! I think?",
                                        "This mushroom is looking at me."]), "think")
            self.mind.saw(item)
            feel = self.mind.likes(item)
            if feel < -0.2:
                self.mind.enjoy(happiness=-0.05, grumpiness=0.04)
                self.emote_("…")
            else:
                self.mind.enjoy(happiness=0.04 + 0.08 * max(0, feel), curiosity=0.03)
                self.emote_("!")
            self.mind.event(f"found a {item}" + (" (ugh)" if feel < -0.2 else ""), "found")
        return [Step("goto", p, label=f"investigating something"), Step("do", secs=1.5, pose="work", fn=done)]

    # ---------- the places beyond the farm ----------
    def _beside(self, tile):
        """A walkable, reachable tile next to `tile`, nearest first."""
        w = self.world
        near = [(tile[0] + dx, tile[1] + dy) for dx, dy in ((0, 1), (-1, 0), (1, 0), (0, -1))]
        near = [n for n in near if w.walkable(*n) and w.reachable(*n)]
        return min(near, key=lambda n: abs(n[0] - self.x) + abs(n[1] - self.y)) if near else None

    def _plan_bramble(self):
        gate = areas.WOODS_GATE
        def done():
            if self.world.open_gate("bramble", "woods"):
                self.mind.event("pushed through the bramble at the edge of the farm and found a whole wood!", "place")
                self.mind.nudge(curiosity=0.15, happiness=0.1)
                self.say(random.choice(["Trees! LOTS of trees!", "There's a whole wood back here?!",
                                        "Nobody told me about this."]), "say")
                self.emote_("!")
        return [Step("goto", (gate[0] - 1, gate[1]), label="poking at the bramble"),
                Step("do", secs=12, pose="work", fn=done, label="pushing through the bramble")]

    def _plan_clear(self):
        f = self.world.fixture("mine rubble")
        stand = self._beside((f["x"], f["y"]))
        if not stand:
            return None
        def done():
            w = self.world
            f["hp"] = f.get("hp", 4) - 1
            w.add_item("stone", 2) or w.add_item("stone", 2, "chest")
            self.mind.practice("mining", 2)
            self.mind.practice("foraging", 1)
            self.mind.enjoy(energy=-0.08)
            if f["hp"] <= 0 and w.open_gate("mine rubble", "mine"):
                self.mind.event("cleared the rubble in the woods: there's an old mine shaft under it!", "place")
                self.say("A mine! It's very dark down there.", "say")
                self.emote_("!")
            else:
                self.mind.event("shifted some of the rubble in the woods")
        return [Step("goto", stand, label="off to the rubble in the woods"),
                Step("do", secs=random.uniform(25, 40), pose="work", fn=done, label="clearing rubble with its pickaxe")]

    def _plan_mine(self):
        w = self.world
        seams = [(tuple(map(int, k.split(","))), s) for k, s in w.d.get("seams", {}).items() if s["hp"] > 0]
        options = [(self._beside(pos), pos, s) for pos, s in seams]
        options = [o for o in options if o[0]]
        if not options:
            return None
        stand, pos, seam = min(options, key=lambda o: abs(o[0][0] - self.x) + abs(o[0][1] - self.y) + random.random() * 6)
        def done():
            seam["hp"] -= 1
            ore = seam["ore"]
            n = 2 if ore == "stone" else 1
            got = w.add_item(ore, n) or w.add_item(ore, n, "chest")
            if not got:
                self.mind.did("pockets full")
            self.mind.practice("mining", 2)
            self.mind.enjoy(energy=-0.06)
            self.mind.saw(ore)
            if ore in ("gem", "fossil"):
                self.mind.enjoy(happiness=0.2)
                self.mind.event(f"dug up a {ore} in the mine!", "catch")
                self.say({"gem": "A gem! It's beautiful. It's mine.", "fossil": "A fossil! Something lived in here once."}[ore], "say")
                self.emote_("!")
            else:
                self.mind.event(f"dug some {ore} out of the mine")
            door = w.fixture("tower door") or {}
            if door.get("state") == "closed" and not w.have("rusty key"):
                w.d["digs"] = w.d.get("digs", 0) + 1
                if w.d["digs"] >= 6 and random.random() < 0.12 + 0.04 * (w.d["digs"] - 6):
                    w.add_item("rusty key") or w.add_item("rusty key", 1, "chest")
                    self.mind.event("found a rusty old key in the rock. It's very big. It must open something big.", "catch")
                    self.say("A key! What does it open?", "say")
            if random.random() < 0.02:
                w.add_item("suspicious old hat") or w.add_item("suspicious old hat", 1, "chest")
                self.mind.nudge(silliness=0.1)
                self.mind.event("found a suspicious old hat in the mine and put it on", "catch")
        return [Step("goto", stand, label="off down the mine"),
                Step("do", secs=random.uniform(25, 45), pose="work", fn=done, label="digging at a seam")]

    def _plan_unlock(self):
        door = self.world.fixture("tower door")
        def done():
            w = self.world
            if w.take_item("rusty key") or w.take_item("rusty key", 1, "chest"):
                w.open_gate("tower door", "tower")
                self.mind.event("the rusty key opened the old tower! There's a forge, an alembic, books... and stairs", "place")
                self.mind.nudge(curiosity=0.2, happiness=0.15)
                self.say("It fits! It FITS!", "say")
                self.emote_("!")
        return [Step("goto", (door["x"], door["y"] + 1), label="off to the old tower with the key"),
                Step("do", secs=6, pose="work", fn=done, label="turning a very rusty key")]

    def _plan_smith(self):
        def done():
            outcome, item, line = discovery.smith(self.world, self.mind)
            if item:
                self.mind.saw(item)
            self.emote_({"made": "♪", "discovered": "!"}.get(outcome, "~"))
            if outcome == "slag":
                self.start_effect("smoke")
            if line:
                self.say(line, "say")
        return [Step("goto", areas.INSIDE_TOWER["forge"], label="off to the forge"),
                Step("do", secs=random.uniform(20, 35), pose="work", fn=done, label="hammering at the forge")]

    def _plan_stargaze(self, clock):
        def done():
            night = clock.light() < 0.7
            seen = random.choice(["saw a shooting star and made a wish", "found a star that looks like a turnip",
                                  "watched the moon come up over the woods", "counted stars until it lost count"]
                                 if night else ["spotted a heron on the far hills", "watched clouds pretending to be animals",
                                                "looked down at the farm: it's tiny from up here", "spied on the crows plotting"])
            self.mind.practice("research", 2)
            self.mind.add_interest("the stars", 0.05)
            self.mind.enjoy(happiness=0.08, curiosity=0.06, grumpiness=-0.03)
            self.mind.event(f"looked through the telescope and {seen}", "catch" if "shooting" in seen else None)
            self.emote_("?" if night else "!")
        return [Step("goto", areas.INSIDE_TOWER["telescope"], label="climbing up to the telescope"),
                Step("do", secs=random.uniform(40, 80), pose="sit", fn=done, label="looking through the telescope")]

    def _plan_ride(self):
        start, end = areas.RAILS[0], areas.RAILS[-1]
        def go():
            self.start_effect("cart")
        def done():
            self.effect = None
            first = not self.mind.s.get("rode")
            self.mind.s["rode"] = True
            self.mind.enjoy(happiness=0.2, silliness=0.12, energy=-0.04)
            self.mind.event("rode the old minecart down the rails! WHEEE" if first else "rode the minecart again",
                            "catch" if first else None)
            self.say(random.choice(["WHEEEEE!", "Again! Again!", "That was terrifying. Again."]), "say")
        return [Step("goto", start, label="climbing into the minecart"), Step("do", secs=0.5, fn=go),
                Step("goto", end, label="riding the minecart!"), Step("goto", start, label="riding the minecart!"),
                Step("do", secs=0.5, fn=done)]

    def _plan_puddles(self):
        paths = [(x, y) for y in range(areas.AH) for x in range(areas.AW) if self.world.ground(x, y) == "path"
                 and self.world.walkable(x, y)]
        if not paths:
            return None
        def done():
            self.mind.enjoy(happiness=0.08, silliness=0.08)
            self.mind.event("jumped in all the puddles")
            self.say(random.choice(["SPLOSH.", "Puddle! And another!", "I'm soaked. Worth it."]), "say")
        return [Step("goto", random.choice(paths), label="looking for puddles"),
                Step("do", secs=random.uniform(8, 15), pose="dance", fn=done, label="jumping in puddles")]

    def _plan_snowman(self):
        def done():
            spot = self.world.place_decor("snowman", "a snowman")
            if spot:
                self.mind.enjoy(happiness=0.1, silliness=0.06, energy=-0.05)
                self.mind.event("built a snowman. It looks a bit like me.")
                self.say(random.choice(["He's called Gerald.", "My finest work.", "It's me! But cold."]), "say")
        return [Step("goto", SPOTS["meadow"], label="rolling a big snowball"),
                Step("do", secs=random.uniform(20, 30), pose="work", fn=done, label="building a snowman")]

    def _plan_trade(self):
        """Off to the peddler's cart: sell the spares, buy what it needs (peddler.py)."""
        def done():
            w, m = self.world, self.mind
            m.s["daily"]["traded"] = 1
            p = w.d["peddler"]
            coins, sold = w.d.get("coins", 0), []
            for item in sorted(set(w.chest) | set(w.inventory)):
                have = w.chest.get(item, 0) + w.inventory.get(item, 0)
                keep = 1 if item in peddler.TREASURE_PRICE and not self._junk(item) else min(have, self._keep_at_most(item))
                extra = have - keep
                if extra <= 0 or item.endswith(" seeds"):
                    continue
                for store in (w.chest, w.inventory):
                    take = min(extra, store.get(item, 0))
                    if take:
                        store[item] -= take
                        extra -= take
                        if not store[item]:
                            del store[item]
                n = have - keep
                coins += n * peddler.price_of(item)
                sold.append(f"{n} {item}")
            wants = []
            proj = crafting.get(m.s.get("project"))
            if proj:
                wants += [k for k in crafting.missing(proj, w) if k in p["stock"]]
            wants += [r["item"] for r in m.open_requests() if r["item"] in p["stock"]]
            if not w.seeds():
                wants += [k for k in p["stock"] if k.endswith(" seeds")][:2]
            if random.random() < 0.3 + 0.3 * m.mood["silliness"]:            # something it just fancies (and hasn't got)
                wants += [k for k in p["stock"] if k in ("a tiny hat", "a marble", "a ribbon", "suspicious map")
                          and not w.have(k)][:1]
            if coins - sum(p["stock"].get(k, 0) for k in wants) >= 8:          # flush: a treat
                wants += ["bag of sweets"]
            bought = []
            for item in dict.fromkeys(wants):
                price = p["stock"][item]
                if coins >= price and (w.add_item(item) or w.add_item(item, 1, "chest")):
                    coins -= price
                    bought.append(item)
                    m.saw(item)
                    for r in m.open_requests():
                        if r["item"] == item:
                            r["status"] = "bought"
            w.d["coins"] = coins
            p["sold"] += len(sold)
            p["bought"] += bought
            m.practice("foraging", 1)
            if sold or bought:
                m.enjoy(happiness=0.1 + 0.05 * len(bought))
                m.event("traded with the peddler: " + (f"sold {', '.join(sold[:3])}" if sold else "sold nothing")
                        + (f"; bought {', '.join(bought)}" if bought else "") + f" ({coins} coin{'' if coins == 1 else 's'} left)", "trade")
                if "suspicious map" in bought:
                    m.nudge(curiosity=0.15)
                    m.event("the peddler's map shows the farm, the woods... and an X. It's probably nothing.")
            self.say(random.choice(peddler.LINES) if not bought else
                     random.choice([f"A {bought[0]}! Bargain.", "Pleasure doing business.", "I am a shrewd negotiator."]),
                     "say")
            self.emote_("♪" if bought else "~")
        return [Step("goto", (peddler.SPOT[0], peddler.SPOT[1] + 1), label="off to the peddler's cart"),
                Step("do", secs=random.uniform(12, 20), pose="work", fn=done, label="haggling with the peddler")]

    def _plan_fish(self):
        spot = SPOTS["pond"]
        def done():
            lvl = self.mind.level("fishing")
            w = dict(CATCHES)
            w["golden carp"] = 0.15 + 0.1 * lvl if not self.mind.s["daily"].get("carp") else 0
            w["nothing"] = max(5, w["nothing"] - 4 * lvl)
            if self.mind.s["daily"].get("bottles", 0) >= 1:
                w["message in a bottle"] = 0
            catch = random.choices(list(w), weights=list(w.values()))[0]
            self.mind.enjoy(grumpiness=-0.04)                 # it's calming, whatever happens
            if catch == "nothing":
                self.mind.practice("fishing", 0.5)
                self.mind.event(random.choice(["fished for ages and caught nothing", "had a nibble. Then nothing.",
                                               "caught nothing, but the pond was nice"]))
                self.emote_("~")
                return
            self.mind.practice("fishing", 1.5)
            if catch == "message in a bottle":
                self.mind.s["daily"]["bottles"] = self.mind.s["daily"].get("bottles", 0) + 1
                self.world.add_item("glass jar") or self.world.add_item("glass jar", 1, "chest")
                self.wants_note = True                           # life.py has the AI write the note
                self.emote_("!")
                return
            got = self.world.add_item(catch) or self.world.add_item(catch, 1, "chest")
            self.mind.saw(catch)
            if catch == "old boot":
                self.mind.nudge(grumpiness=0.03, silliness=0.04)
                self.mind.event("caught an old boot. Not even a pair.")
                self.say(random.choice(["A boot.", "Who loses ONE boot?", "Dinner is... leather."]), "say")
                self.emote_("~")
            elif catch == "golden carp":
                self.mind.s["daily"]["carp"] = 1
                self.mind.enjoy(happiness=0.25)
                self.mind.event("caught a GOLDEN CARP!", "catch")
                self.say("A golden carp! Look at it!", "say")
                self.emote_("!")
            else:
                self.mind.enjoy(happiness=0.08)
                self.mind.event(f"caught a {catch}" + ("" if got else " (but had nowhere to put it)"))
                self.emote_("!")
        return [Step("goto", spot, label="off fishing"),
                Step("do", secs=random.uniform(40, 100), pose="sit", fn=done, label="fishing at the pond")]

    def _plan_cook(self):
        fire = self.world.builds("campfire")[0]
        stand = next(((fire["x"] + dx, fire["y"] + dy) for dx, dy in ((0, 1), (-1, 0), (1, 0), (0, -1))
                      if self.world.walkable(fire["x"] + dx, fire["y"] + dy)), None)
        if not stand:
            return None
        def done():
            outcome, item, line = discovery.cook(self.world, self.mind)
            if item:
                self.mind.saw(item)
            self.emote_({"made": "♪", "discovered": "!", "suspicious": "?"}.get(outcome, "~"))
            if outcome == "burnt":
                self.start_effect("smoke")
            if line:
                self.say(line, "say")
        return [Step("goto", stand, label="off to the campfire"),
                Step("do", secs=random.uniform(20, 35), pose="work", fn=done, label="cooking at the campfire")]

    def _plan_tinker(self):
        def done():
            recipe, line = discovery.tinker(self.world, self.mind)
            if recipe:
                self.emote_("!")
                self.say(line, "say")
            else:
                self.emote_("?")
        return [Step("goto", INSIDE["desk"], label="off to its desk with an idea"),
                Step("do", secs=random.uniform(25, 45), pose="work", fn=done, label="tinkering at its desk")]

    def _plan_brew(self):
        def done():
            outcome, item, line = discovery.brew(self.world, self.mind)
            if outcome in ("made", "discovered", "muddle"):
                self.mind.saw(item)
                self.emote_("!" if outcome != "muddle" else "?")
                if line:
                    self.say(line, "say")
            else:
                self.start_effect("smoke")
                self.emote_("~")
        return [Step("goto", INSIDE["desk"], label="off to its mortar"),
                Step("do", secs=random.uniform(15, 25), pose="work", fn=done, label="grinding something odd")]

    def _plan_drink(self, held):
        item = random.choice(held)
        def done():
            if not (self.world.take_item(item) or self.world.take_item(item, 1, "chest")):
                return
            kind = potions.effect_of(item)
            self.mind.nudge(silliness=0.1, curiosity=0.05)
            self.mind.enjoy(happiness=0.06)
            self.mind.event(f"drank a {item} and {potions.EFFECTS[kind][1]}", "potion")
            self.start_effect(kind)
        return [Step("do", secs=2.5, pose="eat", fn=done, label=f"drinking a {item}")]

    # ---------- potion effects (potions.py) ----------
    def start_effect(self, kind):
        mins = potions.EFFECTS[kind][0]
        if kind == "homing" or kind == "blink":
            when = time.time() + (0 if kind == "homing" else random.uniform(5, 40))
            self.effect = {"kind": kind, "until": when + 1, "at": when}
            return
        self.effect = {"kind": kind, "until": time.time() + mins * 60}

    def _effects(self):
        e = self.effect
        if not e:
            return
        if e["kind"] in ("blink", "homing") and time.time() >= e["at"]:
            was = self.activity
            self.x, self.y = float(INSIDE["rug"][0]), float(INSIDE["rug"][1])
            self.steps, self.path, self.effect = [], [], None
            self.emote_("!" if e["kind"] == "blink" else "♪")
            if e["kind"] == "blink":
                self.mind.event(f"blinked home by accident in the middle of {was}")
                self.say(random.choice(["...how did I get here?", "I was busy!", "Not again."]), "say")
                self.mind.nudge(silliness=0.06)
            return
        if time.time() > e["until"]:
            self.effect = None

    def _plan_explore(self):
        """Wander somewhere. It picks a place first (every opened one gets a look-in, and the
        farm it knows by heart less often), then a spot there it likes, or anywhere at all."""
        w = self.world
        places = {"farm": list(SPOTS.items())}
        if w.is_open("woods"):
            places["woods"] = list(areas.SPOTS["woods"].items())
            places["tower"] = list(areas.SPOTS["tower"].items())
        if w.is_open("mine") and w.has_tool("lamp"):
            places["mine"] = list(areas.SPOTS["mine"].items())
        if w.is_open("tower"):
            places["tower"] += list(areas.SPOTS["tower inside"].items())
        names = list(places)
        area = random.choices(names, [1.0 if a == "farm" else 1.4 for a in names])[0]
        spots = places[area]
        liked = [(n, p) for n, p in spots if self.mind.likes(n) > 0.2]
        name, p = random.choice(liked or spots) if random.random() < 0.6 else ("somewhere", None)
        if p is None:                                   # anywhere in that area it can get to
            ox, oy = areas.area_origin(area)
            for _ in range(20):
                q = (ox + random.randint(1, areas.AW - 2), oy + random.randint(1, areas.AH - 2))
                if w.walkable(*q) and w.reachable(*q):
                    p = q
                    break
            else:
                name, p = random.choice(spots)
        def look():
            self.emote_("?")
            if area != "farm":
                self.mind.enjoy(grumpiness=-0.02, happiness=0.01)    # a change of scene does it good
            if random.random() < 0.3:
                self.mind.event(f"wandered over to the {name}" if name != "somewhere" else f"wandered about {areas.NAMES.get(area, area)}")
        return [Step("goto", p, label=f"wandering to the {name}" if name != "somewhere" else "wandering"),
                Step("do", secs=random.uniform(3, 8), fn=look, label="looking around")]

    def _plan_pond(self):
        """Sit somewhere quiet for a while: the pond at home, or a favourite spot further out."""
        w = self.world
        spots = [("the pond", SPOTS["pond"], "farm")]
        for area, places in areas.SIT_SPOTS.items():
            if w.is_open("woods"):
                spots += [(n, p, area) for n, p in places.items()]
        here = w.area_of(self.x, self.y)
        near = [s for s in spots if s[2] == here]
        name, spot, _ = random.choice(near if near and random.random() < 0.75 else spots)
        def done():
            self.mind.enjoy(grumpiness=-0.05, happiness=0.03)
            if random.random() < 0.3:
                self.mind.event(f"sat by {name} for a while" if name == "the pond" else f"sat a while at {name}")
        return [Step("goto", spot, label="going to the pond" if name == "the pond" else f"off to sit at {name}"),
                Step("do", secs=random.uniform(20, 50), pose="sit", fn=done,
                     label="staring at the pond" if name == "the pond" else f"sitting quietly at {name}")]

    def _plan_work(self, work=None, idea=None):
        """A session on one of its works (works.py): a few minutes at the desk, the bench, the
        bookshelf or a quiet spot, or a walk to the mailbox with a letter. Starting from an idea,
        the first session begins the piece. Life sees wants_work and does the stage's AI call
        (or fetch, or posting), if the day's allowance has room; otherwise it's mulling it over."""
        w, mind = self.world, self.mind
        kind = work["kind"] if work else idea["kind"]
        st = works.stage(work) if work else ("lookup" if kind == "thread" else "part" if kind == "letter" else "plan")
        here = w.area_of(self.x, self.y)
        wet = w.weather in ("rain", "snow")
        site = next((d for d in w.d["decor"] if work and d.get("work") == work["id"]), None)
        if st == "post":
            spot, where, secs, pose = SPOTS["mailbox"], "the mailbox", 4, "work"
        elif kind in ("painting", "sculpture") and st in ("layer", "finish") and site:
            spot = self._beside((site["x"], site["y"])) or INSIDE["desk"]
            where = "its easel" if kind == "painting" else "its sculpture"
            secs, pose = (random.uniform(180, 380), "work") if st == "layer" else (random.uniform(40, 80), "idle")
        elif kind in art.KINDS and st == "finish":
            spot, where, secs, pose = INSIDE["desk"], "its desk", random.uniform(40, 80), "sit"
        elif kind == "drawing" and st == "layer" and not wet and random.random() < 0.4:
            name, spot = random.choice([("the bench", SPOTS["bench"]), ("the pond", SPOTS["pond"])]
                                       + [(n, p) for a_, ps in areas.SIT_SPOTS.items() if w.is_open(a_)
                                          for n, p in ps.items()])
            where, secs, pose = name, random.uniform(180, 360), "sit"
        elif kind in art.KINDS:
            spot, where, secs, pose = INSIDE["desk"], "its desk", random.uniform(150, 360), "work"
        elif st == "lookup":
            spot, where, secs, pose = INSIDE["read"], "the bookshelf", random.uniform(50, 100), "read"
        elif here in areas.SIT_SPOTS and w.is_open("woods") and not wet and random.random() < 0.6:
            name, spot = random.choice(list(areas.SIT_SPOTS[here].items()))
            where, secs, pose = name, random.uniform(180, 420), "sit"
        elif wet or kind == "thread" or random.random() < 0.6:
            spot, where, secs, pose = INSIDE["desk"], "its desk", random.uniform(180, 420), "work"
        else:
            spot, where, secs, pose = SPOTS["bench"], "the bench", random.uniform(180, 400), "sit"
        state = {}

        def start():
            nonlocal work
            if work is None:
                work = works.start(mind, idea, w.d.get("day") or "")
            state["at"] = work["at"]
            work["sessions"] += 1
            self.wants_work = work["id"]
            self.activity = f"{works.label(work)}: '{work['title'][:24]}'"
            if self.steps:
                self.steps[0].label = self.activity

        def done():
            if work["status"] == "active" and work["at"] == state.get("at"):
                work["idle"] += 1                       # mulled it over; nothing down on paper yet
            mind.practice(works.KINDS[kind]["skill"], 0.2)
            mind.enjoy(happiness=0.02, curiosity=-0.02 if kind == "thread" else 0, energy=-0.04)
        what = f"'{work['title'][:24]}'" if work else f"a new {kind}"
        label = f"{works.label(work)}: {what}" if work else \
            ("looking something up" if kind == "thread" else f"starting {what}")
        return [Step("goto", spot, label=f"off to {where}" + (" with a letter" if st == "post" else "")),
                Step("do", secs=1, pose=pose, fn=start, label=label),
                Step("do", secs=secs, pose=pose, fn=done, label=label)]

    def _plan_ponder(self, design=False):
        """Sitting somewhere quiet to think one of its views through (views.py), or at its desk
        designing something to build (pitches.py). Life does the thinking when it sits down."""
        w = self.world
        wet = w.weather in ("rain", "snow")
        if design:
            spot, where, secs, pose = INSIDE["desk"], "its desk", random.uniform(240, 420), "work"
            want, label = {"pitch": True}, "designing something to build"
        else:
            v, topic = views.pick(self.mind)
            want, label = {"view": v["id"] if v else None, "topic": topic}, f"thinking about {topic[:28]}"
            sits = [("the bench", SPOTS["bench"]), ("the pond", SPOTS["pond"])] + \
                [(n, p) for a_, ps in areas.SIT_SPOTS.items() if w.is_open(a_) for n, p in ps.items()]
            where, spot = ("its window", INSIDE["rug"]) if wet else random.choice(sits)
            secs, pose = random.uniform(150, 330), "sit"

        def start():
            self.wants_ponder = want

        def done():
            self.mind.enjoy(curiosity=0.02, energy=-0.02)
        return [Step("goto", spot, label=f"off to {where} to think" if not design else "off to its desk"),
                Step("do", secs=1, pose=pose, fn=start, label=label),
                Step("do", secs=secs, pose=pose, fn=done, label=label)]

    def _plan_supply(self, recipe):
        """Making art things itself, from what it has found out how to make (the art tree)."""
        w = self.world
        def done():
            if all(w.have(k) >= v for k, v in recipe["materials"].items()):
                for k, v in recipe["materials"].items():
                    for _ in range(v):
                        w.take_item(k) or w.take_item(k, 1, "chest")
                w.add_item(recipe["item"], recipe.get("amount", 1))
                self.mind.practice("art", 2)
                self.mind.event(f"made {recipe.get('amount', 1)} {recipe['item']} for my art box")
                self.emote_("♪")
        return [Step("goto", INSIDE["desk"], label=f"off to make {recipe['item']}"),
                Step("do", secs=random.uniform(40, 80), pose="work", fn=done, label=f"making {recipe['item']}")]

    def pick_book(self):
        """Choose a book: unread ones, liked topics, its obsession and requests all pull."""
        books = self.library.books() if self.library else []
        if not self.world.is_open("tower"):                 # the arcane tomes live in the tower
            books = [b for b in books if "arcane" not in b.tags]
        if not books:
            return None
        read = self.mind.s.get("reading", {})
        want = (self.mind.s.get("want_to_read") or "").lower()
        obsession = (self.mind.s.get("obsession") or "").lower()
        def score(b):
            r = read.get(b.id, {})
            sc = 1.0 + (1.5 if not r else -0.35 * min(3, r.get("times", 0)))
            text = " ".join(b.tags + [b.title.lower()])
            sc += sum(self.mind.likes(t) for t in b.tags) + self.mind.likes(b.title) * 0.5
            if want and (want in text or any(t in want for t in b.tags)):
                sc += 3
            if obsession and (obsession in text or any(t in obsession for t in b.tags)):
                sc += 1.2
            if any(self.mind.passion_in(t) for t in b.tags + [b.title]):
                sc += 2.0                       # what it loves
            return max(0.05, sc) * random.uniform(0.6, 1.4)
        return max(books, key=score)

    def _plan_read(self):
        book = self.pick_book()
        if not book:
            return None
        def start():
            self.reading = book.title
            self.wants_read = book.id   # life.py notices and asks the brain to research it
        def done():
            self.reading = None
            self.mind.enjoy(curiosity=-0.04, energy=-0.02)
        where = areas.INSIDE_TOWER["tomes"] if "arcane" in book.tags else INSIDE["read"]
        return [Step("goto", where, label="off to the tower's old tomes" if "arcane" in book.tags else "browsing the bookshelf"),
                Step("do", secs=2, pose="work", fn=start, label=f"picking out '{book.title[:24]}'"),
                Step("do", secs=random.uniform(35, 70), pose="read", fn=done, label=f"reading '{book.title[:28]}'")]

    def _plan_home(self):
        def done():
            self.mind.enjoy(energy=0.05, grumpiness=-0.03)
        spot, label = random.choice([(INSIDE["rug"], "lounging on the rug"), (INSIDE["desk"], "fiddling at its desk"),
                                     ((3, 3), "pottering about inside"), ((6, 3), "tidying up")])
        return [Step("goto", spot, label="going home"),
                Step("do", secs=random.uniform(40, 120), pose="sit" if spot != (6, 3) else "work",
                     fn=done, label=label)]

    def _plan_rest(self):
        secs = random.uniform(60, 180) * (1.6 if self.mind.has("napper") else 1)
        def done():
            self.mind.enjoy(energy=0.25)
            self.mind.event("had a nap")
        here = self.tile
        return [Step("do", secs=1, pose="idle", fn=lambda: self.emote_("z"), label="yawning"),
                Step("do", secs=secs, pose="sleep", fn=done, label="napping")] if random.random() < 0.6 else \
               [Step("goto", BED, label="going for a nap"),
                Step("do", secs=secs, pose="sleep", fn=done, label="napping in bed")]

    def _plan_eat(self, food):
        item = max(food, key=lambda f: self.mind.likes(f) + random.random() * 0.3 + (0.4 if is_dish(f) else 0))
        def done():
            if self.world.take_item(item):
                feel = self.mind.likes(item)
                if item == discovery.SUSPICIOUS:            # you never know
                    if random.random() < 0.5:
                        self.mind.nudge(silliness=0.15, happiness=0.05, energy=0.2)
                        self.mind.event("ate the suspicious stew. It was... fine? Wonderful? Unclear.")
                    else:
                        self.mind.nudge(grumpiness=0.12, happiness=-0.06, energy=0.1)
                        self.mind.event("ate the suspicious stew. Regrets.")
                        self.say(random.choice(["Never again.", "Why did I do that.", "Blegh."]), "say")
                    self.emote_("?")
                    return
                dish = is_dish(item)
                self.mind.enjoy(energy=0.35 if dish else 0.2, happiness=(0.12 if dish else 0.05) + 0.1 * feel)
                if dish and abs(feel) < 0.1:                 # first taste: it decides, coloured by its mood
                    f = self.mind.feeling()
                    self.mind.add_opinion(item, "like" if f > -0.1 else "dislike", 0.3 + 0.3 * abs(f))
                    feel = self.mind.likes(item)
                self.emote_("♥" if feel > 0.2 else "~")
                self.mind.event(f"ate a {item}" + (" (my favourite!)" if dish and feel > 0.4 else ""))
        return [Step("do", secs=3, pose="eat", fn=done, label=f"munching a {item}")]

    def _plan_dance(self):
        def done():
            self.mind.enjoy(silliness=-0.02, happiness=0.06, energy=-0.03)   # gets a little out of its system
        return [Step("do", secs=random.uniform(4, 8), pose="dance", fn=done, label="dancing")]

    def _plan_decorate(self, creation):
        kind = {"poem": "signpost", "song": "signpost", "story": "signpost", "doodle": "easel",
                "invention": "contraption"}.get(creation.get("kind", ""), "statue")
        def done():
            spot = self.world.place_decor(kind, creation["title"])
            creation["placed"] = True
            if spot:
                self.mind.event(f"put my {creation['kind']} '{creation['title']}' out in the garden")
                self.emote_("♪")
        return [Step("goto", (4, 7), label="putting up its latest creation"),
                Step("do", secs=3, pose="work", fn=done)]

    def _plan_mailbox(self):
        def done():
            gifts = self.world.d["mailbox"]
            self.world.d["mailbox"] = []
            left = []
            for g in gifts:
                item, qty = g["item"], g.get("qty", 1)
                self.mind.saw(item)
                got = self.world.add_item(item, qty)
                if got < qty:                                   # pockets full: carry the rest home
                    got += self.world.add_item(item, qty - got, "chest")
                if got < qty:                                   # nowhere to put it: leave it for later
                    left.append({"item": item, "qty": qty - got})
                    if not got:
                        continue
                feel = self.mind.likes(item)
                asked = next((r for r in self.mind.open_requests() if r["item"].lower() == item.lower()), None)
                if asked:
                    asked["status"] = "granted"
                    self.mind.enjoy(happiness=0.3, grumpiness=-0.2)
                    self.mind.event(f"Aaron brought me the {item} I asked for! ({asked.get('reason', '')})", "gift")
                    self.say(f"The {item}! You remembered!")
                else:
                    self.mind.enjoy(happiness=0.15 + 0.1 * feel, grumpiness=-0.1)
                    self.mind.event(f"found a gift from Aaron in the mailbox: {qty} {item}", "gift")
            self.world.d["mailbox"] = left + self.world.d["mailbox"]
            if left:
                self.mind.did("pockets full")
            self.emote_("♥")
        return [Step("goto", SPOTS["mailbox"], label="checking the mailbox"),
                Step("do", secs=2, pose="work", fn=done)]

    # ---------- pockets, chest, gathering, building ----------
    def _keep(self):
        """What it wants to keep in its pockets: seeds while there's planting to do, a snack, and
        a project's materials once it has them all. Only what it can use soon: pockets that are
        mostly spoken for leave no room to forage, gather or mine (_plan_build fetches the
        rest from the chest)."""
        w, keep = self.world, {}
        if w.season != "winter" and (any(not w.crop_at(*p) for p in w.soil_tiles()) or w.tillable()):
            for c in sorted(w.seeds(), key=lambda c: -self.mind.likes(c))[:2]:
                keep[f"{c} seeds"] = 5
        food = [k for k in w.inventory if edible(k)]
        if food:
            keep[max(food, key=self.mind.likes)] = 2
        proj = crafting.get(self.mind.s.get("project"))
        if proj and not crafting.missing(proj, w):
            for k, v in proj["materials"].items():
                keep[k] = max(keep.get(k, 0), v)
        return keep

    def _wanted_from_chest(self):
        w, want = self.world, {}
        proj = crafting.get(self.mind.s.get("project"))
        if proj and not crafting.missing(proj, w):
            for k, v in proj["materials"].items():
                if w.inventory.get(k, 0) < v and w.chest.get(k):
                    want[k] = v - w.inventory.get(k, 0)
        if not w.seeds() and any(not w.crop_at(*p) for p in w.soil_tiles()) and w.season != "winter":
            for k in w.chest:
                if k.endswith(" seeds"):
                    want[k] = 5
                    break
        if self.mind.mood["energy"] < 0.4 and not any(edible(k) for k in w.inventory):
            food = [k for k in w.chest if edible(k)]
            if food:
                want[max(food, key=self.mind.likes)] = 1
        return want

    def _sort_pockets(self):
        w, keep, moved = self.world, self._keep(), 0
        for item, n in list(w.inventory.items()):
            extra = n - keep.get(item, 0)
            if extra > 0:
                moved += w.move(item, extra, "chest")
        for item, n in self._wanted_from_chest().items():
            w.move(item, n, "pockets")
        return moved

    def _junk(self, item):
        """Something it has no use for: not in any recipe, not food, seeds, a potion or a tool
        part, and not something it's fond of. What it throws out in a clear-out (or, one day,
        sells to the peddler)."""
        if item.endswith(" seeds") or edible(item) or item in RAW_FOOD or potions.effect_of(item):
            return False
        if any(item in r["materials"] for r in crafting.recipes()) or item in UNUSUAL:
            return False
        if item in ("rusty key", "gem", "fossil", "golden carp") or self.mind.likes(item) > 0.3:
            return False                                  # treasures
        return True

    def _keep_at_most(self, item):
        """How many of something is worth keeping: enough for three of the biggest recipe that
        uses it (at least 6), 10 seeds, 8 of a food; all of a treasure."""
        if not self._junk(item) and (item in ("rusty key", "gem", "fossil", "golden carp") or self.mind.likes(item) > 0.3):
            return 999
        if self._junk(item):
            return 0
        if item.endswith(" seeds"):
            return 10
        need = max((r["materials"].get(item, 0) for r in crafting.recipes()), default=0)
        if need:
            return max(6, 3 * need)
        return 8

    def _clear_out(self):
        """Full up: throw out the junk, and the excess of everything else. Returns a line or None."""
        w, gone = self.world, []
        for item in set(w.chest) | set(w.inventory):
            have = w.chest.get(item, 0) + w.inventory.get(item, 0)
            extra = have - self._keep_at_most(item)
            if extra <= 0:
                continue
            gone.append(f"{extra} {item}")
            for store in (w.chest, w.inventory):        # from the chest first
                take = min(extra, store.get(item, 0))
                if take:
                    store[item] -= take
                    extra -= take
                    if not store[item]:
                        del store[item]
        gone += self._clear_kinds()
        if not gone:
            return None
        self.mind.event("had a big clear-out and threw away " + ", ".join(gone[:4]) + (" and more" if len(gone) > 4 else ""))
        return random.choice(["Out you go.", "So much STUFF.", "Why did I keep all these buttons?"])

    def _worth(self, item):
        """How much it'd miss a whole kind of thing, for a clear-out by kind. Treasures,
        favourites, the project's materials and anything it asked you for are never let go."""
        proj = crafting.get(self.mind.s.get("project"))
        if item in ("rusty key", "gem", "fossil", "golden carp") or self.mind.likes(item) > 0.3 \
                or (proj and item in proj["materials"]) \
                or any(r["item"] == item for r in self.mind.open_requests()):
            return 999
        uses = sum(item in r["materials"] for r in crafting.recipes()
                   if r["name"] in self.mind.s.get("recipes_known", []))
        return (3 * uses + (1 if item in UNUSUAL else 0) + (1 if edible(item) or item in RAW_FOOD else 0)
                + (1 if item.endswith(" seeds") else 0) + self.mind.likes(item))

    def _clear_kinds(self, spare=2):
        """Still no room after trimming: let go of whole kinds of thing, the least missed first,
        until the chest has `spare` empty slots. Everything it hoards is useful for something,
        so without this a full chest and full pockets could stop it gathering for good."""
        w, gone = self.world, []
        while len(w.chest) > w.chest_slots() - spare:
            item = min(w.chest, key=lambda k: (self._worth(k), w.chest[k]))
            if self._worth(item) >= 999:
                break
            gone.append(f"all the {item}")
            del w.chest[item]
        return gone

    def _plan_stash(self):
        def done():
            moved = self._sort_pockets()
            if moved:
                self.mind.event(f"put {moved} things away in the chest")
            if len(self.world.chest) >= self.world.chest_slots() - 2 or (not moved and self.world.pockets_full()):
                line = self._clear_out()                     # full up: time for a clear-out
                if line:
                    self.say(line, "say")
                    moved = self._sort_pockets() or 1
                else:
                    self.mind.event("the chest is completely full!")
                    self.mind.did("chest full")
            if not moved:
                self.stash_rest = time.time() + 1800         # nothing to do here for a while
        return [Step("goto", INSIDE["chest"], label="emptying its pockets"),
                Step("do", secs=3, pose="work", fn=done, label="rummaging in the chest")]

    def _plan_gather(self, item):
        w = self.world
        day = w.d.get("day") or ""
        src = GATHERABLE[item]
        if item == "pond water" and not w.has_tool("flask"):
            return None                                   # nothing to carry it in
        tool = {"wood": "axe", "stone": "pickaxe", "clay": "spade"}.get(item)
        has_tool = bool(tool and w.has_tool(tool))
        log = pile = None
        if item == "wood" and w.is_open("woods") and (not has_tool or random.random() < 0.3):
            logs = [tuple(map(int, k.split(","))) for k, v in w.d.get("logs", {}).items() if v > 0]
            log = min(logs, key=lambda t: abs(t[0] - self.x) + abs(t[1] - self.y), default=None)
        if item == "stone" and has_tool and w.is_open("woods") and w.d.get("rubble"):
            pile = min((tuple(map(int, k.split(","))) for k in w.d["rubble"]),
                       key=lambda t: abs(t[0] - self.x) + abs(t[1] - self.y))
        if log or pile:
            spot = log or pile
        elif src == "bark":                               # moss: scraped off any tree, any time
            spot = min((tuple(t) for t in w.d["trees"] if 0 < t[0] < W - 1 and 0 < t[1] < H - 1),
                       key=lambda t: abs(t[0] - self.x) + abs(t[1] - self.y) + random.random() * 4, default=None)
            if not spot:
                return None
        elif src == "tree":
            trees = [tuple(t) for t in w.d["trees"]
                     if w.d["trees_used"].get(f"{t[0]},{t[1]}") != day and 0 < t[0] < W - 1 and 0 < t[1] < H - 1]
            if not trees:
                return None
            spot = min(trees, key=lambda t: abs(t[0] - self.x) + abs(t[1] - self.y) + random.random() * 4)
        elif src == "pond":
            sand = [(x, y) for y in range(H) for x in range(W) if w.ground(x, y) == "sand" and w.walkable(x, y)]
            spot = random.choice(sand)
        else:
            spot = None
            for _ in range(20):
                p = (random.randint(1, W - 2), random.randint(7 if src == "meadow" else 1, H - 2))
                if w.walkable(*p) and w.ground(*p) == "grass":
                    spot = p
                    break
            if not spot:
                return None
        verb = {"wood": "chopping wood" if has_tool else "picking up fallen branches",
                "twig": "looking for twigs", "stone": "breaking up rock" if has_tool else "looking for stones",
                "reed": "cutting reeds", "clay": "digging clay" if has_tool else "scooping up clay with its hands",
                "straw": "gathering dry grass", "moss": "scraping moss off a tree",
                "pond water": "filling its flask at the pond"}.get(item, f"gathering {item}")
        if log:
            verb = "sawing up a fallen log" if has_tool else "breaking branches off a fallen log"
        elif pile:
            verb = "breaking up a rubble pile"
        def done():
            if log or pile:                               # the woods: fallen logs, rubble piles
                k = f"{spot[0]},{spot[1]}"
                if log:
                    w.d["logs"][k] -= 1
                    got = w.add_item("wood", 2 if has_tool else 1)
                else:
                    w.d["rubble"][k] -= 1
                    got = w.add_item("stone", 2)
                    if w.d["rubble"][k] <= 0:
                        del w.d["rubble"][k]
                        w.d["blocked"] = [b for b in w.d["blocked"] if tuple(b) != spot]
                        w._walk = None
                if got:
                    self.mind.practice("foraging", 1)
                    self.mind.event(f"gathered {got} {item} in the woods")
                    self.emote_("!")
                else:
                    self.mind.did("pockets full")
                self.mind.enjoy(energy=-0.03)
                return
            if src == "tree":
                w.d["trees_used"][f"{spot[0]},{spot[1]}"] = day
            luck = {"tree": 1.0, "pond": 0.9, "meadow": 0.8, "ground": 0.6, "bark": 0.8}[src]
            if item in ("reed", "straw") and w.season == "winter":
                luck = 0.1
            if tool:          # without the right tool it's slow going: fallen branches, pebbles, handfuls
                luck = 1.0 if has_tool else {"wood": 0.55, "stone": 0.6, "clay": 0.5}[item]
            if item == "pond water":
                luck = 1.0
            n = (1 + (random.random() < 0.4 + 0.1 * self.mind.level("foraging"))) if random.random() < luck else 0
            if n and has_tool:
                n += 1
            elif n and tool:
                n = 1
            got = w.add_item(item, n) if n else 0
            if n and not got:
                self.mind.did("pockets full")
            if got:
                self.mind.practice("foraging", 1)
                self.mind.event(f"gathered {got} {item}")
                self.mind.saw(item)
                self.emote_("!")
            self.mind.enjoy(energy=-0.03)
        return [Step("goto", spot, label=verb), Step("do", secs=4, pose="work", fn=done)]

    def _plan_project(self, recipe):
        def done():
            old = self.mind.s.get("project")
            if old and old != recipe["name"]:
                self.mind.event(f"set the {old} aside for now (still waiting on parts)")
                self.mind.daily(self.world.d.get("day") or "")["set_aside"] = 1
            self.mind.s["project"], self.mind.s["project_work"] = recipe["name"], None
            self.commit(0.15)
            miss = crafting.missing(recipe, self.world)
            self.mind.event(f"decided to build a {recipe['name']}" +
                            (f" (still need {', '.join(f'{v} {k}' for k, v in miss.items())})" if miss else ""), "plan")
            self.say(f"I need a {recipe['name']}. I'm going to make one.", "think")
            self.emote_("!")
        return [Step("goto", INSIDE["desk"], label="sketching plans at the desk"),
                Step("do", secs=6, pose="sit", fn=done, label="drawing up plans")]

    def _plan_build(self, recipe):
        """One session of work on its project (crafting.progress). The first lays out the
        materials at the site; each session after moves it a stage on; the last finishes it."""
        w, steps, mind = self.world, [], self.mind
        work = crafting.progress(mind, recipe)
        tool = recipe["place"] == "tool"
        fix = w.fixture(recipe.get("fixture")) if recipe["place"] == "fixture" else None
        if work["laid"]:
            tile = None if tool else (fix["x"], fix["y"]) if fix else tuple(work["tile"]) if work["tile"] else None
        else:
            if any(w.inventory.get(k, 0) < v for k, v in recipe["materials"].items()):
                def fetch():
                    for item, n in list(w.inventory.items()):        # make room for the materials
                        if item not in recipe["materials"]:
                            w.move(item, n, "chest")
                    for k, v in recipe["materials"].items():
                        w.move(k, v - w.inventory.get(k, 0), "pockets")
                steps += [Step("goto", INSIDE["chest"], label=f"fetching things for the {recipe['name']}"),
                          Step("do", secs=2, pose="work", fn=fetch)]
            tile = None if tool else (fix["x"], fix["y"]) if fix else w.build_spot(recipe["place"])
        if not tool and tile is None:
            mind.event(f"couldn't find anywhere to put a {recipe['name']}")
            mind.s["project"], mind.s["project_work"] = None, None
            return None
        stand = INSIDE["desk"] if tool else next(
            ((tile[0] + dx, tile[1] + dy) for dx, dy in ((0, 1), (-1, 0), (1, 0), (0, -1))
             if w.walkable(tile[0] + dx, tile[1] + dy)), tile)
        stage = crafting.stage_label(recipe, work["done"], work["of"])

        def session():
            if not work["laid"]:
                if any(w.inventory.get(k, 0) < v for k, v in recipe["materials"].items()):
                    mind.event(f"went to start the {recipe['name']} but was missing something", "setback")
                    mind.nudge(happiness=-0.05, grumpiness=0.08)
                    return
                for k, v in recipe["materials"].items():
                    w.take_item(k, v)
                work["laid"], work["tile"] = True, list(tile) if tile else None
                mind.event(f"started work on the {recipe['name']}: laid out the materials", "plan")
            work["done"] += 1
            self.commit(0.25)
            mind.practice(crafting.TREES.get(recipe["tree"], "building"), 1 + recipe["level"])
            mind.enjoy(happiness=0.03, energy=-0.05)
            if work["done"] >= work["of"]:
                self._finish_build(recipe, tile, fix)
            elif random.random() < 0.5:
                mind.event(f"worked on the {recipe['name']} ({stage}), {work['done']} of {work['of']} done")
            if work["done"] < work["of"] and random.random() < 0.25:
                self.emote_("!")

        secs = random.uniform(90, 200) * max(0.6, 1 - 0.05 * mind.level("building"))
        going = f"off to work on the {recipe['name']}" if work["laid"] else f"off to start the {recipe['name']}"
        steps += [Step("goto", stand, label=going),
                  Step("do", secs=secs, pose="work", fn=session, label=f"{stage} ({recipe['name']})")]
        return steps

    def _finish_build(self, recipe, tile, fix):
        w, mind = self.world, self.mind
        day = mind.daily(w.d.get("day") or "")
        mind.s["project"], mind.s["project_work"] = None, None
        mind.s["commitment"] = 0.2                       # done: a little glow, then free to wander
        day["builds"] += 1
        if fix:                                          # a repair: the gate opens, or it works again
            if recipe["fixture"] in ("cave-in",):
                w.open_gate(recipe["fixture"])
            else:
                w.mend(recipe["fixture"])
            mind.practice(crafting.TREES.get(recipe["tree"], "building"), 8)
            mind.enjoy(happiness=0.25, energy=-0.05)
            mind.event(f"finished the {recipe['name']}!", "built")
            self.say(random.choice(["Good as new. Ish.", "Fixed it!", "There. Now it works."]), "say")
            self.emote_("♪")
            return
        spot = tile
        if recipe["place"] != "tool" and (spot in w.blocked() or not w._reachable_after(spot)):
            spot = w.build_spot(recipe["place"])
        if recipe["place"] != "tool" and spot is None:
            mind.event(f"finished the {recipe['name']} but had nowhere to put it, so took it apart again", "setback")
            return
        w.add_build(recipe, spot, w.d.get("day"))
        if recipe["effect"] == "scarecrow":
            w.d["crow_day"] = None
        mind.practice(crafting.TREES.get(recipe["tree"], "building"), 6 + 4 * recipe["level"])
        if recipe["tree"] != "building":
            mind.practice("building", 2)
        mind.add_interest("building", 0.05)
        mind.enjoy(happiness=0.2 + 0.03 * crafting.work_sessions(recipe), energy=-0.05)
        mind.event(f"built {discovery.a(recipe['name'])}!", "built")
        self.say(f"Done! One {recipe['name']}.", "say")
        self.emote_("♪")

    def commit(self, amount):
        """Getting stuck into its project: commitment (0..1) is what keeps it at the work
        instead of wandering off. It grows as it works and fades as it drifts (update)."""
        c = self.mind.s.get("commitment", 0.0)
        self.mind.s["commitment"] = round(min(1.0, c + amount * (1 - c * 0.5)), 3)

    def _plan_tidy(self):
        w = self.world
        things = w.d["decor"] + w.d["builds"]
        thing = random.choice(things)
        place = next((r["place"] for r in crafting.recipes() if r["name"] == thing.get("kind")), "garden")
        if place in ("house", "tool"):
            return None
        new = w.build_spot(place)
        if not new:
            return None
        name = thing.get("title") or thing.get("kind")
        def pick_up():
            self.carrying = name
        def put_down():
            self.carrying = None
            if w.move_thing(thing, *new):
                self.mind.event(f"moved my {thing.get('kind')} somewhere better")
                self.emote_("♪")
        return [Step("goto", (thing["x"], thing["y"]), label=f"rearranging the {thing.get('kind')}"),
                Step("do", secs=1.5, pose="work", fn=pick_up),
                Step("goto", new, label=f"carrying the {thing.get('kind')}"),
                Step("do", secs=1.5, pose="work", fn=put_down)]

    def _plan_idle(self):
        return [Step("do", secs=random.uniform(3, 8), label="pondering")]


FOCUS_MAP = {
    "farm": ("water", "harvest", "plant", "till", "farm"),
    "explore": ("explore", "forage", "mine", "clear"),
    "create": ("art", "decorate", "write"),
    "rest": ("rest", "pond", "home", "eat", "ponder"),
    "home": ("home", "decorate", "read", "stash"),
    "build": ("build", "gather", "plan", "tinker", "smith"),
    "read": ("read", "stargaze", "inquire", "ponder"),
    "play": ("dance", "explore", "drink", "ride", "play"),
    "fish": ("fish",),
    "cook": ("cook", "eat"),
}
