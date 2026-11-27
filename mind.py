"""The creature's inner self: mood, temperament, quirks, likes, memories.

Three speeds of change
----------------------
1. Mood       - minute to minute. Swings with events (chatting, rain, a ripe
                pumpkin, being ignored, getting tired).
2. Temperament- who it is. Mood is pulled back toward it, while it slowly creeps
                toward the mood the creature actually lives in. Then, each night,
                the sleep process gives it a bigger, deliberate nudge.
3. Quirks / self-story - its identity. Only changed by sleep (small) and the
                weekend dream (big). Quirks have real effects on behaviour.
4. Form       - what it *is*. Not decided at birth: it hatches as a wobbly blob and
                writes a note each night on how it thinks it should look, then a full
                description each weekend (identity.py). How it's actually drawn is
                yours to sculpt in appearance.json.

Repetition and novelty
----------------------
It habituates. What it has spent a lot of its recent time on gets dull (boredom
builds and happiness drops); something it hasn't done lately feels fresh. Losses loom
larger than gains (loss aversion: people feel a loss about twice as strongly as an equal
gain), so a dull repeat costs REPEAT_COST = 2x what a fresh thing gives, NOVELTY_GAIN =
1.3x. When it's bored, a favourite activity cheers it up instead of wearing it down,
and bored, it goes looking for something new.

Nature and nurture
------------------
Its birth temperament is kept as its core: its nature. Temperament only creeps towards
how it actually feels (CREEP), is pulled a little back towards the core each night
(CORE_PULL), and moves with what it habitually does ("you become what you do", in
sleep.py). The AI's nightly nudges are softened and capped per week. Each weekend the
core itself moves a little towards how it's been living (CORE_SETTLE), so lasting change
happens slowly. Every creature lives on the same farm; without this, the farm's shared
ups and downs pulled them all into the same personality within weeks.

Its character, in its own words
-------------------------------
Most of who it is lives in a character sheet the AI writes and keeps (SHEET_FIELDS): its
voice, catchphrases, running jokes, pet peeves, what it's preoccupied with, what it thinks
of Aaron, and what's changed lately. It's written at hatching, edited a little each night,
and after notable moments (a discovery, a disaster, a gift, an ignored request, a crow
raid) the deep model reflects on how that changes it: the sheet changes, and so do the
numbers underneath (temperament), within the weekly cap. The numbers are the ballast;
the sheet is the character. See life._reflect and sleep.py.

Mood colours what it learns
---------------------------
How it felt while doing something (its mood at the time) is added up per activity
through the day. At night that decides which way each interest moves: enjoyed things
grow, dull or miserable ones fade and can turn into dislikes, however much time it
spent on them. Opinions it forms are warmer in a good mood and harsher in a bad one.

Memory works the same way: the day's raw events pile up in `today`, and at
sleep they are condensed into a few `core_memories` plus a diary entry.
"""

import json
import os
import random
import time
from datetime import date, datetime

import config
import identity

MOOD_KEYS = ["energy", "happiness", "grumpiness", "silliness", "curiosity"]

# Quirks: personality features that change what it actually does in the world.
# weights multiply how attractive each kind of activity is.
QUIRKS = {
    "green_thumb":      ("adores tending crops",               {"farm": 1.7}),
    "hoarder":          ("collects every little thing",        {"forage": 1.9}),
    "artist":           ("always making something",            {"art": 1.9}),
    "homebody":         ("happiest at home",                   {"home": 1.8, "explore": 0.6}),
    "pond_philosopher": ("sits by the pond thinking big thoughts", {"pond": 2.2, "ponder": 1.8}),
    "chatterbox":       ("talks to Aaron a lot",               {"say": 2.0}),
    "recluse":          ("keeps to itself",                    {"say": 0.4, "home": 1.3}),
    "gourmand":         ("loves eating what it grows",         {"eat": 2.2}),
    "dancer":           ("breaks into little dances",          {"dance": 2.5}),
    "tidy":             ("likes arranging its things",         {"decorate": 2.0}),
    "rain_lover":       ("cheers up when it rains",            {}),
    "sun_worshipper":   ("cheers up in sunshine",              {}),
    "early_bird":       ("full of beans in the morning",       {}),
    "napper":           ("could nap anywhere, anytime",        {"rest": 1.8}),
    "bookworm":         ("always has its nose in a book",      {"read": 2.2, "explore": 0.8}),
    "tinkerer":         ("always building something",          {"build": 1.9, "gather": 1.5, "plan": 1.5, "tinker": 1.6}),
    "alchemist":        ("forever brewing something odd",      {"brew": 2.2, "tinker": 1.2, "drink": 1.4}),
    "angler":           ("happiest with a line in the water",  {"fish": 2.2, "pond": 1.2}),
    "chef":             ("always cooking something",           {"cook": 2.2, "eat": 1.2}),
    "prospector":       ("can't stop digging for treasure",    {"mine": 2.2, "clear": 1.5}),
    "smith":            ("loves the heat of the forge",        {"smith": 2.2}),
    "stargazer":        ("always looking up",                  {"stargaze": 2.2, "read": 1.2, "ponder": 1.3}),
    "scribbler":        ("always writing something",           {"write": 2.0}),
    "scholar":          ("can't leave a question alone",       {"inquire": 2.0, "read": 1.2}),
}
# Quirks that grow out of habits (see sleep.py): the activity that earns each one. Only things
# with substance, that it makes, grows, finds or learns from (and so can ask for things for):
# not wandering about, lounging, napping or sitting by the pond, which every creature does
# plenty of on a small farm. Those quirks still come at birth or from weekend dreams.
HABIT_QUIRKS = {"farm": "green_thumb", "forage": "hoarder", "art": "artist",
                "read": "bookworm", "build": "tinkerer", "eat": "gourmand", "brew": "alchemist",
                "fish": "angler", "cook": "chef", "mine": "prospector", "smith": "smith", "stargaze": "stargazer",
                "write": "scribbler", "inquire": "scholar"}
# Lounging: pleasant, but what it does when nothing else is on (works.py balances against it).
LOUNGING = {"explore", "pond", "home", "idle", "dance", "tidy", "play", "decorate"}
LOUNGE_TIME = LOUNGING | {"rest"}             # ...and naps, when counting how its time went

# --- repetition and novelty (see the top of this file) ---
FEEL_UNIT = 0.03             # happiness from an ordinary pleasant change
NOVELTY_GAIN = 1.3           # x FEEL_UNIT for something it hasn't done lately
REPEAT_COST = 2.0            # x FEEL_UNIT for the same thing over and over
FAMILIAR_HALF_LIFE = 40      # minutes: how long "lately" lasts
DULL_SHARE = 0.4             # share of its recent time on one thing before that thing gets dull
DULL_MINUTES = 15            # ...and at least this much of it
FRESH_GAP = 120              # minutes since it last did something for it to feel new again
NOT_PASTIMES = {"idle", "rest", "eat", "mailbox", "stash"}   # needs, not hobbies: never dull or fresh

# --- manner: the comic voice it speaks and thinks in ---
# It's there to entertain, so every manner is a kind of funny. Set from its core (its nature,
# see "core" below) by warmth = happiness - grumpiness and play = silliness, or "absurdist"
# when curiosity stands out. Day-to-day drift only gives it a passing "patch" of another one.
MANNERS = {
    "sarcastic":  "dry and deadpan: withering one-liners, weary sighs, mock-unimpressed; fond underneath, never cruel",
    "curmudgeon": "theatrically grumpy: grand outrage at tiny things (a turnip, a cloud), elaborate complaints, "
                  "secretly enjoying every minute of it",
    "irreverent": "cheeky chaos: silly asides, made-up words, ignores the rules, finds nearly everything funny",
    "pompous":    "a tiny self-important expert: takes everything terribly seriously, explains things wrongly "
                  "with total confidence, easily scandalised",
    "absurdist":  "odd logic and big questions: non-sequiturs, strange theories, talks to objects as equals",
}
MANNER_NIGHTS = 3            # a passing patch shows once its temperament has pointed there 3 nights running
MANNER_WEEKENDS = 3          # its manner itself changes only if its core points elsewhere 3 weekends running
# At hatching its manner is dealt at random and its temperament drawn to fit, so a brood of
# creatures covers all five instead of clustering where the dice usually land.
ARCHETYPES = {
    "sarcastic":  {"happiness": (0.15, 0.45), "grumpiness": (0.5, 0.85), "silliness": (0.55, 0.9), "curiosity": (0.2, 0.6)},
    "curmudgeon": {"happiness": (0.15, 0.45), "grumpiness": (0.55, 0.85), "silliness": (0.2, 0.45), "curiosity": (0.2, 0.6)},
    "irreverent": {"happiness": (0.55, 0.85), "grumpiness": (0.15, 0.45), "silliness": (0.6, 0.9), "curiosity": (0.2, 0.6)},
    "pompous":    {"happiness": (0.55, 0.85), "grumpiness": (0.15, 0.45), "silliness": (0.2, 0.45), "curiosity": (0.2, 0.6)},
    "absurdist":  {"happiness": (0.35, 0.65), "grumpiness": (0.2, 0.5), "silliness": (0.4, 0.65), "curiosity": (0.75, 0.95)},
}

# --- nature and nurture (see the top of this file) ---
CREEP = 0.00003              # per minute: how fast temperament follows its mood (about 1.5% of the gap a day)
CORE_PULL = 0.05             # per night: share of the way back towards its core
CORE_SETTLE = 0.08           # per weekend: share of the way the core moves towards its temperament
WEEKLY_NUDGE_CAP = 0.3       # the AI's nudges (nightly and reflections) can move a trait this much a week

# --- its character sheet, written and kept by the AI (see the top of this file) ---
SHEET_FIELDS = {             # field: (what it is, list or not)
    "voice": ("how you talk, in a line: your comic style, rhythm, favourite kinds of words", False),
    "catchphrases": ("things you say a lot (up to 3)", True),
    "running_jokes": ("jokes and bits you keep coming back to (up to 3)", True),
    "pet_peeves": ("small things that drive you up the wall (up to 3)", True),
    "preoccupation": ("what's on your mind these days", False),
    "about_aaron": ("what you make of Aaron", False),
    "lately": ("how you've changed as a character lately, in a line of your own words", False),
}
CATCHPHRASE_REST = 45 * 60   # seconds a catchphrase stays out of its prompts after it says one
NOTABLE = {"discovered", "gift", "request", "built", "catch", "bottle", "potion", "skill", "setback",
           "changed mind", "grew", "place", "trade"}   # event kinds worth reflecting on

SKILLS = ["farming", "foraging", "building", "art", "writing", "research", "alchemy", "fishing", "cooking", "mining", "smithing"]
# Which interest makes which activity more attractive.
# Filler (wandering about, lounging at home, sitting by the pond) doesn't build interests: every
# creature does plenty of it on a small farm, and an interest in it only fed more of it.
ACTIVITY_INTEREST = {"farm": "farming", "forage": "foraging", "gather": "foraging",
                     "read": "reading", "art": "art", "build": "building", "plan": "building",
                     "dance": "dancing", "eat": "food", "tinker": "building", "brew": "alchemy",
                     "fish": "fishing", "cook": "cooking", "mine": "mining", "clear": "mining", "smith": "smithing",
                     "stargaze": "the stars", "write": "writing", "inquire": "research"}
FILLER_TOPICS = {"exploring", "wandering", "the pond", "pond", "home", "resting", "napping"}
INTEREST_BUDGET = 3.0        # interests compete: if they add up to more, all are scaled down
# Temperament shapes what it reaches for: (trait, flip) per activity, flip = the opposite end.
# A curious creature reads and forages, a playful one makes things and dances, a serious one
# builds, a steady (incurious) one farms, a grumpy one sulks at home or by the pond.
TEMPER_AFFINITY = {"read": ("curiosity", False), "forage": ("curiosity", False), "gather": ("silliness", True),
                   "art": ("silliness", False), "dance": ("silliness", False),
                   "build": ("silliness", True), "plan": ("silliness", True),
                   "farm": ("curiosity", True), "water": ("curiosity", True), "plant": ("curiosity", True),
                   "pond": ("grumpiness", False), "home": ("grumpiness", False),
                   "tinker": ("silliness", True), "brew": ("silliness", False),
                   "fish": ("curiosity", True), "cook": ("grumpiness", True),
                   "mine": ("silliness", True), "clear": ("silliness", True), "smith": ("silliness", True),
                   "stargaze": ("curiosity", False), "ride": ("silliness", False), "play": ("silliness", False),
                   "inquire": ("curiosity", False), "write": ("silliness", False),
                   "ponder": ("silliness", True)}
MAX_QUIRKS = 4


def clamp(x, lo=0.0, hi=1.0):
    return max(lo, min(hi, x))


def fresh_state():
    manner = random.choice(list(ARCHETYPES))                                     # its nature, dealt at hatching
    temperament = {k: round(random.uniform(*ARCHETYPES[manner][k]), 2) for k in ARCHETYPES[manner]}
    temperament["energy"] = 0.8
    return {
        "name": None, "colour": None, "born": time.time(), "workdays_lived": 0,
        "mood": dict(temperament), "temperament": temperament,
        "likes": {}, "dislikes": {},
        "quirks": [random.choice(list(QUIRKS))],   # born with one quirk
        "traits": [],                              # free-text, from sleep/dreams
        "self_story": "I have only just arrived. Everything is new.",
        "core_memories": [],                       # [{"text", "day"}]
        "today": [],                               # [{"t", "text"}]
        "diary": [],                               # [{"day", "text"}]
        "dreams": [],                              # [{"day", "title"}]
        "obsession": None, "tomorrow_wish": None, "greeting": None,
        "last_interaction": time.time(), "chat": [],
        "last_sleep_day": None,                    # day whose memories were last condensed
        "last_awake_day": None,                    # last workday it was up and about
        "creations": [],                           # [{"t","kind","title","file"}]
        "reading": {},                             # book id -> {"title","times","last","takeaway"}
        "want_to_read": None,                      # a topic the brain asked for
        "skills": {k: 0.0 for k in SKILLS},         # experience points; level = sqrt(xp / 10)
        "interests": {},                           # topic -> 0..1, condensed each night
        "stats": fresh_stats(),                    # today: what it did, for how long, how it felt
        "history": [],                             # [{"day", "stats"}] last 7 days, for habits
        "daily": {"day": None},                    # per-day counters: creations, reads, requests, builds
        "requests": [],                            # [{"item","qty","reason","day","status"}]
        "project": None,                           # recipe name it's working towards
        "project_work": None,                      # its progress on that project (crafting.progress)
        "commitment": 0.0,                         # 0..1: how locked in on the project it is (creature.commit)
        "knowledge": [],                           # findings from its own research
        "passions": [],                            # subjects it has come to love (see sleep._passions)
        "recipes_known": [],                       # recipes it has discovered (see discovery.py)
        "sheet": {},                               # its character, written by the AI (SHEET_FIELDS)
        "sheet_log": [],                           # [{"day", "field", "was", "now"}]: how it changed
        "notable": [],                             # recent notable moments, waiting to be reflected on
        "last_reflect": 0,                         # when it last reflected
        "seen_items": [],                          # every kind of thing it has ever had
        "wondering": {},                           # new things it's wondering what to do with -> when found
        "core": {k: v for k, v in temperament.items() if k != "energy"},   # its nature (see the top)
        "week_nudge": {},                          # how far the AI's nudges have moved each trait this week
        "manner": manner,                          # its voice, from its core (see manner_for)
        "manner_weekends": [],                     # what its core suggested the last few weekends
        "manner_patch": None,                      # a passing other manner, from recent drift
        "manner_watch": [],                        # the manner each of the last few nights suggested
        "passion_watch": [],                       # last 5 nights: subjects it was strongly into
        "form": identity.fresh_form(),             # how it imagines itself (notes, descriptions)
        "boredom": 0.0,                            # 0..1, builds with repetition (see begin())
        "familiar": {},                            # activity -> recent minutes (fades, half-life above)
        "last_did": {},                            # activity -> when it last started it
        "reactions": [],                           # the last few [activity, fresh/dull/comfort]
    }


def fresh_stats():
    return {"today": {},       # activity -> times started (also "pockets full" etc., see crafting.needs)
            "minutes": {},     # activity -> minutes spent on it today
            "feel": {},        # activity -> sum of (how it felt, -1..1) x minutes
            "dull": {}}        # activity -> times it found it dull today


class Mind:
    def __init__(self, state=None):
        self.s = state or fresh_state()
        self.payoff = 1.0            # how much the current activity's pleasures count (begin/enjoy)
        self.spending = None         # the activity time is going to right now (spend)

    # ---------- persistence ----------
    @classmethod
    def load(cls):
        if config.STATE_FILE.exists():
            try:
                with open(config.STATE_FILE, encoding="utf-8") as f:
                    state = json.load(f)
                base = fresh_state()
                base.update(state)            # tolerate fields added in later versions
                base["stats"] = {**fresh_stats(), **base["stats"]}
                base["quirks"] = [q for q in base["quirks"] if q in QUIRKS]   # retired quirks (wanderer)
                if "core" not in state:                                         # saves from before cores
                    base["core"] = {k: v for k, v in base["temperament"].items() if k != "energy"}
                if base.get("manner") not in MANNERS:                           # retired manners
                    base["manner"], base["manner_patch"] = None, None
                if "memories" in state and not base["core_memories"]:   # from v0.1
                    base["core_memories"] = [{"text": m["text"], "day": None}
                                             for m in state["memories"] if m.get("importance", 0) >= 0.5][-10:]
                identity.form(base)           # fill in any form fields missing from older saves
                return cls(base)
            except (OSError, json.JSONDecodeError):
                pass
        return cls()

    def save(self):
        config.DATA_DIR.mkdir(parents=True, exist_ok=True)
        tmp = config.STATE_FILE.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(json.dumps(self.s, indent=1))
        os.replace(tmp, config.STATE_FILE)

    def journal(self, kind, text):
        config.DATA_DIR.mkdir(parents=True, exist_ok=True)
        with open(config.JOURNAL_FILE, "a", encoding="utf-8") as f:
            f.write(f"[{datetime.now():%Y-%m-%d %H:%M}] {kind}: {text}\n")

    # ---------- helpers ----------
    @property
    def mood(self):
        return self.s["mood"]

    def has(self, quirk):
        return quirk in self.s["quirks"]

    def weight(self, activity):
        w = 1.0
        for q in self.s["quirks"]:
            w *= QUIRKS.get(q, ("", {}))[1].get(activity, 1.0)
        aff = TEMPER_AFFINITY.get(activity)
        if aff:
            v = self.s["temperament"][aff[0]]
            w *= 0.4 + 1.2 * ((1 - v) if aff[1] else v)  # 0.4x at one end of the trait, 1.6x at the other
        topic = ACTIVITY_INTEREST.get(activity)
        if topic:
            w *= 0.75 + 1.5 * self.interest(topic)      # what it's into, it does more of
            w *= max(0.4, min(1.5, 1 + 0.5 * self.likes(topic)))   # and what it's gone off, less
        if activity not in NOT_PASTIMES:                # bored: dull things repel, fresh ones pull
            b, share = self.s["boredom"], self.recent_share(activity)
            w *= max(0.2, 1 - max(0.0, share - 0.25) * 2 * (0.5 + b))
            if self.is_dull(activity):
                w *= 0.15                               # had enough of that for now
            if self.familiar(activity) < 2:
                w *= 1 + 0.8 * b
        if self.s.get("passions") and activity in ("read", "art", "write"):
            w *= 1.3                                    # it has things it wants to know and make
        return w

    def reads_per_day(self):
        """A curious creature reads up to MAX_READS_PER_DAY books a day; an incurious one 2."""
        c = self.s["temperament"]["curiosity"]
        return max(2, min(config.MAX_READS_PER_DAY, 2 + round(4 * (c - 0.2))))

    def fit(self, activity):
        """How well an activity suits its temperament and quirks, 0..1 (0.6 when neither says)."""
        aff = TEMPER_AFFINITY.get(activity)
        f = 0.6
        if aff:
            v = self.s["temperament"][aff[0]]
            f = (1 - v) if aff[1] else v
        for q in self.s["quirks"]:
            if QUIRKS.get(q, ("", {}))[1].get(activity, 1.0) > 1:
                f = min(1.0, f + 0.3)
        return f

    def saw(self, item):
        """It got hold of something. The first of a kind makes it wonder what it's for, which
        helps it discover recipes that use it (discovery.py)."""
        if item in self.s["seen_items"]:
            return False
        self.s["seen_items"].append(item)
        self.s["wondering"][item] = time.time()
        if len(self.s["seen_items"]) > 8:              # the first few basics aren't news
            self.event(f"found my first {item}. What could it be for?")
            self.nudge(curiosity=0.08)
        return True

    def passion_in(self, text):
        """The passion this text is about, if any."""
        text = text.lower()
        return next((p for p in self.s.get("passions", []) if p in text or text in p), None)

    # ---------- repetition and novelty ----------
    def familiar(self, activity):
        return self.s["familiar"].get(activity, 0.0)

    def recent_share(self, activity):
        total = sum(v for k, v in self.s["familiar"].items() if k not in NOT_PASTIMES)
        return self.familiar(activity) / total if total > 5 else 0.0

    def is_dull(self, activity):
        return (activity not in NOT_PASTIMES and self.familiar(activity) >= DULL_MINUTES
                and self.recent_share(activity) >= DULL_SHARE)

    def fond_of(self, activity):
        topic = ACTIVITY_INTEREST.get(activity, activity)
        return self.interest(topic) + self.likes(topic)

    def feeling(self):
        """How things feel right now, -1 (miserable) to 1 (lovely): the colour mood puts on whatever it's doing."""
        m = self.mood
        return clamp((m["happiness"] - 0.5) * 1.3 - (m["grumpiness"] - 0.5) * 0.9 - self.s["boredom"] * 0.4, -1, 1)

    def enjoy(self, **changes):
        """An activity's good effects on mood (happiness up, grumpiness down), scaled by how
        fresh it is: x1.3 when new, less and less as it's repeated, x0.25 once it's dull.
        Bad effects land in full. Other keys (energy...) are passed through unchanged."""
        k = self.payoff
        for key in ("happiness", "grumpiness"):
            v = changes.get(key)
            if v and (v > 0) == (key == "happiness"):
                changes[key] = v * k
        self.nudge(**changes)

    def begin(self, activity, label=None):
        """It starts something. Returns "fresh", "dull", "comfort" or None, and feels it.
        Also sets self.payoff, how much this activity's pleasures count (see enjoy())."""
        s = self.s
        last = s["last_did"].get(activity)
        s["last_did"][activity] = time.time()
        self.payoff = 1.0
        if activity in NOT_PASTIMES:
            return None
        self.payoff = max(0.3, 1 - self.recent_share(activity))       # habituation: repeats please less
        label = label or activity
        bored, fond = s["boredom"] > 0.45, self.fond_of(activity) > 0.35
        if self.is_dull(activity):
            over = min(1.0, 0.4 + (self.recent_share(activity) - DULL_SHARE) / (1 - DULL_SHARE))
            cost = REPEAT_COST * FEEL_UNIT * over * (0.5 if fond else 1.0)   # it minds less with favourites
            self.nudge(happiness=-cost, grumpiness=cost / 2)
            s["boredom"] = clamp(s["boredom"] + 0.15 * over)
            s["stats"]["dull"][activity] = s["stats"]["dull"].get(activity, 0) + 1
            self.payoff = 0.25
            return self._react(activity, "dull", f"{label} again... it's getting dull")
        if last is None or time.time() - last > FRESH_GAP * 60:
            gain = NOVELTY_GAIN * FEEL_UNIT * (1.5 if bored else 1.0)
            self.nudge(happiness=gain, curiosity=gain / 2)
            s["boredom"] = clamp(s["boredom"] - 0.25)
            self.payoff = NOVELTY_GAIN
            return self._react(activity, "fresh", f"something different: {label}" + (". Much better!" if bored else ""))
        if bored and fond:
            self.nudge(happiness=NOVELTY_GAIN * FEEL_UNIT)
            s["boredom"] = clamp(s["boredom"] - 0.15)
            self.payoff = NOVELTY_GAIN
            return self._react(activity, "comfort", f"bored, but {label} always cheers me up")
        return None

    def _react(self, activity, kind, text):
        r = self.s["reactions"]
        if not any(a == activity and k == kind for a, k, *_ in r[-3:]):   # don't log the same feeling twice running
            self.event(text)
        self.s["reactions"] = (r + [[activity, kind]])[-4:]
        return kind

    def spend(self, activity, minutes):
        """It spent `minutes` on `activity`, feeling however it feels right now."""
        s, st = self.s, self.s["stats"]
        self.spending = activity
        s["familiar"][activity] = s["familiar"].get(activity, 0) + minutes
        st["minutes"][activity] = st["minutes"].get(activity, 0) + minutes
        feel = self.feeling()
        if self.is_dull(activity):
            feel -= 0.6                                  # the same thing again: a drag, whatever the mood
        elif s["boredom"] > 0.45 and self.fond_of(activity) > 0.35:
            feel += 0.3                                  # a favourite thing when bored: a treat
        feel = clamp(feel, -1, 1)
        st["feel"][activity] = st["feel"].get(activity, 0) + feel * minutes

    # ---------- growth: interests, skills, habits ----------
    def interest(self, topic):
        topic = topic.lower()
        return min(1.0, sum(v for k, v in self.s["interests"].items() if k == topic or (len(k) > 3 and k in topic)))

    def add_interest(self, topic, amount):
        topic = topic.lower().strip()[:40]
        if not topic:
            return
        v = clamp(self.s["interests"].get(topic, 0) + amount)
        if v < 0.03:
            self.s["interests"].pop(topic, None)
        else:
            self.s["interests"][topic] = round(v, 3)
        if len(self.s["interests"]) > 20:
            del self.s["interests"][min(self.s["interests"], key=self.s["interests"].get)]
        total = sum(self.s["interests"].values())
        if total > INTEREST_BUDGET:                      # it can't be into everything at once
            for k in self.s["interests"]:
                self.s["interests"][k] = round(self.s["interests"][k] * INTEREST_BUDGET / total, 3)

    def level(self, skill):
        return int((self.s["skills"].get(skill, 0) / 10) ** 0.5)

    def practice(self, skill, xp=1.0):
        before = self.level(skill)
        self.s["skills"][skill] = round(self.s["skills"].get(skill, 0) + xp, 2)
        if self.level(skill) > before:
            self.event(f"got better at {skill} (level {self.level(skill)})", "skill")
            return True
        return False

    def did(self, activity, n=1):
        t = self.s["stats"]["today"]
        t[activity] = t.get(activity, 0) + n

    def daily(self, day_iso):
        """Per-day counters, reset when the day changes."""
        d = self.s["daily"]
        if d.get("day") != day_iso:
            d.clear()
            d.update(day=day_iso, creations=0, reads=0, requests=0, builds=0)
        return d

    def open_requests(self):
        return [r for r in self.s["requests"] if r["status"] == "open"]

    def nudge(self, **changes):
        """Soft limits: a push counts less the nearer that feeling already is to its end
        (full at 0.5, a fifth at 0.9), so moods keep moving instead of pinning at 0 or 1.
        Energy is a plain tank and isn't softened."""
        for k, v in changes.items():
            if k in MOOD_KEYS:
                x = self.mood[k]
                if k != "energy":
                    v *= min(1.0, 2 * ((1 - x) if v > 0 else x))
                self.mood[k] = clamp(x + v)

    def event(self, text, journal_kind=None):
        """Something happened. Raw material for tonight's memory condensation."""
        self.s["today"].append({"t": time.time(), "text": text[:160]})
        self.s["today"] = self.s["today"][-config.MAX_TODAY_EVENTS:]
        if journal_kind:
            self.journal(journal_kind, text)
        if journal_kind in NOTABLE:
            self.s["notable"] = (self.s.get("notable", []) + [text[:160]])[-5:]

    def add_chat(self, role, content):
        self.s["chat"].append({"role": role, "content": content[:600]})
        self.s["chat"] = self.s["chat"][-config.MAX_CHAT_HISTORY:]

    # ---------- passage of time (called often, dt in real minutes) ----------
    def live(self, dt, weather, hour, busy=False, asleep=False):
        m, t = self.mood, self.s["temperament"]
        for k in MOOD_KEYS:
            if k == "energy":
                continue
            m[k] += (t[k] - m[k]) * 0.012 * dt                  # mood relaxes to temperament
            t[k] += (m[k] - t[k]) * CREEP * dt                  # temperament creeps after mood
        if asleep:
            m["energy"] += 0.012 * dt
        else:
            drain = 0.0011 + (0.0007 if busy else 0)
            if self.has("early_bird"):
                drain *= 0.6 if hour < 12 else 1.4
            m["energy"] -= drain * dt
        quiet = (time.time() - self.s["last_interaction"]) / 60
        if quiet > config.LONELY_AFTER_MINUTES and not asleep:
            m["grumpiness"] += 0.0015 * dt
            m["happiness"] -= 0.0008 * dt
        if m["energy"] < 0.25:
            m["grumpiness"] += 0.002 * dt
            m["silliness"] -= 0.001 * dt
        if weather == "rain":
            m["happiness"] += (0.002 if self.has("rain_lover") else -0.0008) * dt
        if weather == "sunny" and self.has("sun_worshipper"):
            m["happiness"] += 0.002 * dt
        m["silliness"] += random.uniform(-0.004, 0.004) * dt
        m["silliness"] += 0.0015 * (m["happiness"] - 0.5) * dt    # good spirits turn silly, low ones flat
        if weather == "sunny":
            m["silliness"] += 0.0008 * dt
        m["curiosity"] += random.uniform(-0.004, 0.004) * dt
        fade = 0.5 ** (dt / FAMILIAR_HALF_LIFE)
        fam = self.s["familiar"]
        for k in list(fam):
            fam[k] *= fade
            if fam[k] < 0.05 and k != self.spending:     # forgotten (but not what it's in the middle of)
                del fam[k]
        b = self.s["boredom"]
        if b:
            m["happiness"] -= 0.0015 * b * dt          # boredom weighs on it...
            m["curiosity"] += 0.0015 * b * dt          # ...and makes it restless for something new
            self.s["boredom"] = round(max(0.0, b - (0.01 if asleep else 0.003) * dt), 4)
        self.clamp()

    def clamp(self):
        for k in MOOD_KEYS:
            self.mood[k] = round(clamp(self.mood[k]), 4)
            self.s["temperament"][k] = round(clamp(self.s["temperament"][k]), 4)

    # ---------- applying what the brain said ----------
    def apply(self, d, max_shift=0.2):
        shift = d.get("mood_shift") or d.get("temperament_nudge") or {}
        if isinstance(shift, dict):
            for k, v in shift.items():
                if k in MOOD_KEYS and isinstance(v, (int, float)):
                    self.mood[k] += max(-max_shift, min(max_shift, float(v)))
        op = d.get("opinion")
        if isinstance(op, dict) and op.get("thing"):
            try:
                strength = clamp(float(op.get("strength", 0.3)))
            except (TypeError, ValueError):
                strength = 0.3
            dislike = op.get("feeling") == "dislike"
            strength *= 1 + 0.6 * self.feeling() * (-1 if dislike else 1)   # warmer when happy, harsher when cross
            self.add_opinion(str(op["thing"]), "dislike" if dislike else "like", clamp(strength))
        mem = d.get("memory")
        if isinstance(mem, str) and mem.strip():
            self.event(mem.strip())
        obs = d.get("obsession")
        if isinstance(obs, str) and obs.strip() and obs.lower() not in ("null", "none"):
            self.s["obsession"] = obs.strip()[:60]
        self.clamp()

    def add_opinion(self, thing, feeling, strength):
        thing = thing.lower().strip()[:50]
        try:
            strength = clamp(float(strength))
        except (TypeError, ValueError):
            strength = 0.3
        mine, other = ("dislikes", "likes") if feeling == "dislike" else ("likes", "dislikes")
        self.s[mine][thing] = round(clamp(self.s[mine].get(thing, 0) + strength * 0.5 + 0.1), 3)
        if thing in self.s[other]:
            self.s[other][thing] = round(self.s[other][thing] * 0.4, 3)
            self.event(f"changed my mind: I now {feeling} {thing}", "changed mind")
        else:
            self.journal("opinion", f"{feeling}s {thing}")
        for bucket in ("likes", "dislikes"):          # keep the lists small and meaningful
            if len(self.s[bucket]) > 25:
                weakest = min(self.s[bucket], key=self.s[bucket].get)
                del self.s[bucket][weakest]

    def likes(self, thing):
        thing = thing.lower()
        return sum(v for k, v in self.s["likes"].items() if k in thing or thing in k) - \
            sum(v for k, v in self.s["dislikes"].items() if k in thing or thing in k)

    # ---------- describing itself to the model (kept compact: tokens cost) ----------
    def mood_words(self, asleep=False):
        m, w = self.mood, []
        if asleep: w.append("asleep")
        if m["energy"] < 0.25: w.append("exhausted")
        elif m["energy"] > 0.75: w.append("bouncy")
        if m["grumpiness"] > 0.65: w.append("very grumpy")
        elif m["grumpiness"] > 0.45: w.append("a bit cranky")
        if m["silliness"] > 0.65: w.append("very silly")
        if m["happiness"] > 0.7: w.append("delighted")
        elif m["happiness"] < 0.3: w.append("glum")
        if m["curiosity"] > 0.65: w.append("very curious")
        b = self.s.get("boredom", 0)
        if b > 0.65: w.append("really bored")
        elif b > 0.4: w.append("a bit bored")
        return ", ".join(w) or "fairly neutral"

    def manner_for(self, t=None):
        """The manner its temperament suggests right now."""
        t = t or self.s["temperament"]
        others = max(t["happiness"], t["grumpiness"], t["silliness"])
        if t["curiosity"] >= 0.65 and t["curiosity"] >= others + 0.1:
            return "absurdist"
        warm, play = t["happiness"] - t["grumpiness"] >= 0, t["silliness"] >= 0.5
        return {(False, True): "sarcastic", (False, False): "curmudgeon",
                (True, True): "irreverent", (True, False): "pompous"}[(warm, play)]

    def manner(self):
        """Its manner comes from its core, its nature."""
        if not self.s.get("manner"):
            self.s["manner"] = self.manner_for(self.s["core"])
        return self.s["manner"]

    # ---------- its character sheet ----------
    def update_sheet(self, changes, day=None):
        """Merge the AI's edits into its character sheet. Returns change lines."""
        if not isinstance(changes, dict):
            return []
        sheet, out = self.s.setdefault("sheet", {}), []
        for k, v in changes.items():
            if k not in SHEET_FIELDS or v in (None, "", [], "null"):
                continue
            if SHEET_FIELDS[k][1]:
                v = [str(x).strip()[:70] for x in (v if isinstance(v, list) else [v]) if str(x).strip()][:3]
            else:
                v = str(v).strip()[:160]
            if v and v != sheet.get(k):
                was = sheet.get(k)
                sheet[k] = v
                self.s["sheet_log"] = (self.s.get("sheet_log", []) + [
                    {"day": day or date.today().isoformat(), "field": k, "was": was, "now": v}])[-30:]
                out.append(k.replace("_", " "))
        return out

    def sheet_text(self, compact=False):
        """The sheet for a prompt. Compact (for the frequent quick thoughts): voice, one
        catchphrase, preoccupation."""
        sh = self.s.get("sheet") or {}
        if not sh:
            return ""
        # Models overuse catchphrases if they're always in view: after it has said one, they're
        # left out for a while, and the quick thoughts only see one some of the time.
        if sh.get("catchphrases") and (time.time() - self.s.get("catch_said", 0) < CATCHPHRASE_REST
                                       or (compact and random.random() > 0.35)):
            sh = {k: v for k, v in sh.items() if k != "catchphrases"}
        if compact:
            bits = [f"voice: {sh['voice']}" if sh.get("voice") else "",
                    f"now and then (not every time) says \"{random.choice(sh['catchphrases'])}\""
                    if sh.get("catchphrases") else "",
                    f"preoccupied with {sh['preoccupation']}" if sh.get("preoccupation") else ""]
            return "Your character: " + "; ".join(b for b in bits if b) + "."
        lines = []
        for k, (what, is_list) in SHEET_FIELDS.items():
            v = sh.get(k)
            if v:
                lines.append(f"  {k.replace('_', ' ')}: " + ("; ".join(f'"{x}"' if k == "catchphrases" else x for x in v)
                                                              if is_list else v))
        return ("Your character (your own words; use catchphrases now and then, not in everything you say):\n"
                + "\n".join(lines))

    def heard(self, text):
        """It said something: note it if that was one of its catchphrases (see sheet_text)."""
        low = (text or "").lower()
        if any(c.lower().strip(" .!?") in low for c in (self.s.get("sheet") or {}).get("catchphrases", []) if len(c) > 3):
            self.s["catch_said"] = time.time()

    def sheet_for_editing(self):
        sh = self.s.get("sheet") or {}
        return json.dumps({k: sh.get(k, [] if SHEET_FIELDS[k][1] else "") for k in SHEET_FIELDS}, ensure_ascii=False)

    def manner_line(self):
        m, patch = self.manner(), self.s.get("manner_patch")
        line = f"Your manner: {m}, {MANNERS[m]}."
        if patch and patch != m:
            line += f" Lately you're going through a {patch} patch ({MANNERS[patch].split(':')[0]})."
        return line + " Speak and think in this voice."

    def settle_manner(self, weekend=False, proposed=None):
        """Nightly: a passing patch of another manner when its temperament has pointed there for
        a few nights. At the weekend the core has moved, so its manner itself may change.
        Returns change lines."""
        out, now = [], self.manner_for()
        self.s["manner_watch"] = (self.s.get("manner_watch", []) + [now])[-MANNER_NIGHTS:]
        if weekend:
            # The AI can say it has become a different sort of character; that takes if its
            # temperament points the same way, or if it says so two weekends running.
            # Otherwise the core alone decides, after MANNER_WEEKENDS weekends.
            new = self.manner_for(self.s["core"])
            ai = proposed if proposed in MANNERS and proposed != self.manner() else None
            last_ai = self.s.get("manner_proposed")
            self.s["manner_proposed"] = ai
            if ai and (ai in (new, self.manner_for()) or ai == last_ai):
                new = ai
                self.s["manner_weekends"] = [new] * MANNER_WEEKENDS
            self.s["manner_weekends"] = (self.s.get("manner_weekends", []) + [new])[-MANNER_WEEKENDS:]
            if new != self.manner() and self.s["manner_weekends"][-MANNER_WEEKENDS:] == [new] * MANNER_WEEKENDS:
                out.append(f"became {new} (was {self.manner()})")
                self.event(f"I think I've become a bit of a {new} sort")
                self.s["manner"] = new
        patch = self.s.get("manner_patch")
        if now != self.manner() and self.s["manner_watch"] == [now] * MANNER_NIGHTS and patch != now:
            self.s["manner_patch"] = now
            out.append(f"going through a {now} patch")
        elif patch and self.s["manner_watch"][-2:] == [self.manner()] * 2:
            self.s["manner_patch"] = None
            out.append(f"over its {patch} patch")
        return out

    def feelings_line(self):
        """What it's made of its recent activities, for the prompts."""
        words = {"fresh": "felt fresh", "dull": "is getting dull", "comfort": "cheered you up when bored"}
        seen = {}
        for a, k, *_ in self.s["reactions"]:
            seen[a] = k
        return "; ".join(f"{a} {words[k]}" for a, k in seen.items()) or "nothing stands out"

    def describe(self, world_line="", include_today=6, compact=False):
        s = self.s
        top = lambda d: ", ".join(k for k, _ in sorted(d.items(), key=lambda kv: -kv[1])[:6]) or "none yet"
        r = lambda d: {k: round(v, 2) for k, v in d.items()}
        quirks = "; ".join(f"{q} ({QUIRKS[q][0]})" for q in s["quirks"] if q in QUIRKS)
        core = "\n".join("- " + m["text"] for m in s["core_memories"][-8:]) or "- (none yet)"
        today = "\n".join("- " + e["text"] for e in s["today"][-include_today:]) or "- (nothing yet)"
        quiet = (time.time() - s["last_interaction"]) / 60
        return (
            f"You are {s['name']}, {s['workdays_lived']} days old.\n"
            f"Who you are: {s['self_story']}\n"
            f"{identity.describe_body(identity.form(s))}\n"
            f"{self.manner_line()}\n"
            + (self.sheet_text(compact) + "\n" if self.s.get("sheet") else "")
            + f"Quirks: {quirks or 'none'}. Traits: {', '.join(s['traits'][-6:]) or 'none yet'}.\n"
            f"Mood now: {self.mood_words()} {json.dumps(r(s['mood']))}\n"
            f"How your recent activities felt: {self.feelings_line()}.\n"
            f"Likes: {top(s['likes'])}. Dislikes: {top(s['dislikes'])}.\n"
            + (f"Passions: {', '.join(s['passions'])} (you love these: you read about them, make things "
               f"about them and want things to do with them).\n" if s.get("passions") else "")
            + f"Interests: {top(s['interests'])}. Skills: "
            f"{', '.join(f'{k} {self.level(k)}' for k in SKILLS)}.\n"
            f"Obsession: {s['obsession'] or 'none'}. Today's wish: {s['tomorrow_wish'] or 'none'}.\n"
            f"{world_line}\n"
            f"Aaron last spoke to you {quiet:.0f} min ago.\n"
            f"Important memories:\n{core}\nEarlier today:\n{today}"
        )
