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
    "wanderer":         ("can't sit still; explores",          {"explore": 1.7, "rest": 0.7}),
    "hoarder":          ("collects every little thing",        {"forage": 1.9}),
    "artist":           ("always making something",            {"create": 1.9}),
    "homebody":         ("happiest at home",                   {"home": 1.8, "explore": 0.6}),
    "pond_philosopher": ("sits by the pond thinking big thoughts", {"pond": 2.2}),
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
    "tinkerer":         ("always building something",          {"build": 1.9, "gather": 1.5, "plan": 1.5}),
}
# Quirks that grow out of habits (see sleep.py): the activity that earns each one.
HABIT_QUIRKS = {"farm": "green_thumb", "forage": "hoarder", "explore": "wanderer", "create": "artist",
                "read": "bookworm", "build": "tinkerer", "pond": "pond_philosopher", "dance": "dancer",
                "eat": "gourmand", "rest": "napper", "home": "homebody"}

SKILLS = ["farming", "foraging", "building", "art", "research"]
# Which interest makes which activity more attractive.
ACTIVITY_INTEREST = {"farm": "farming", "forage": "foraging", "gather": "foraging", "explore": "exploring",
                     "read": "reading", "create": "art", "build": "building", "plan": "building",
                     "pond": "the pond", "dance": "dancing", "eat": "food", "home": "home"}
MAX_QUIRKS = 4


def clamp(x, lo=0.0, hi=1.0):
    return max(lo, min(hi, x))


def fresh_state():
    temperament = {k: round(random.uniform(0.3, 0.7), 2) for k in MOOD_KEYS}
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
        "stats": {"today": {}},                    # activity -> times done today
        "history": [],                             # [{"day", "stats"}] last 7 days, for habits
        "daily": {"day": None},                    # per-day counters: creations, reads, requests, builds
        "requests": [],                            # [{"item","qty","reason","day","status"}]
        "project": None,                           # recipe name it's working towards
        "knowledge": [],                           # findings from its own research
        "form": identity.fresh_form(),             # how it imagines itself (notes, descriptions)
    }


class Mind:
    def __init__(self, state=None):
        self.s = state or fresh_state()

    # ---------- persistence ----------
    @classmethod
    def load(cls):
        if config.STATE_FILE.exists():
            try:
                with open(config.STATE_FILE, encoding="utf-8") as f:
                    state = json.load(f)
                base = fresh_state()
                base.update(state)            # tolerate fields added in later versions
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
            json.dump(self.s, f, indent=1)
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
        topic = ACTIVITY_INTEREST.get(activity)
        if topic:
            w *= 0.75 + 1.5 * self.interest(topic)      # what it's into, it does more of
        return w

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
        for k, v in changes.items():
            if k in MOOD_KEYS:
                self.mood[k] = clamp(self.mood[k] + v)

    def event(self, text, journal_kind=None):
        """Something happened. Raw material for tonight's memory condensation."""
        self.s["today"].append({"t": time.time(), "text": text[:160]})
        self.s["today"] = self.s["today"][-config.MAX_TODAY_EVENTS:]
        if journal_kind:
            self.journal(journal_kind, text)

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
            t[k] += (m[k] - t[k]) * 0.0003 * dt                 # temperament follows mood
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
        m["curiosity"] += random.uniform(-0.004, 0.004) * dt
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
            self.add_opinion(str(op["thing"]), op.get("feeling", "like"), op.get("strength", 0.3))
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
        return ", ".join(w) or "fairly neutral"

    def describe(self, world_line="", include_today=6):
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
            f"Quirks: {quirks or 'none'}. Traits: {', '.join(s['traits'][-6:]) or 'none yet'}.\n"
            f"Mood now: {self.mood_words()} {json.dumps(r(s['mood']))}\n"
            f"Likes: {top(s['likes'])}. Dislikes: {top(s['dislikes'])}.\n"
            f"Interests: {top(s['interests'])}. Skills: "
            f"{', '.join(f'{k} {self.level(k)}' for k in SKILLS)}.\n"
            f"Obsession: {s['obsession'] or 'none'}. Today's wish: {s['tomorrow_wish'] or 'none'}.\n"
            f"{world_line}\n"
            f"Aaron last spoke to you {quiet:.0f} min ago.\n"
            f"Important memories:\n{core}\nEarlier today:\n{today}"
        )
