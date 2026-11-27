"""Pitches: things it designs itself and asks Aaron's leave to build.

Everything else it builds comes from recipes.json, found out by tinkering and reading. Now
and then it wants something none of those answer: a need that keeps nagging with nothing it
knows how to build for it, a view it holds strongly ("the birds deserve a roof"), or a
passion. Then it sits at its desk and designs something (one deep call, PITCH): a name, what
it's for, what it's made of, where it goes, how long it'll take, and a sketch (shapes on a
small grid, drawn like its art). What it does once built is one of the effects the game
already has (EFFECTS); if it wishes for something more, it says so, and that's noted for
Aaron to make real in code if he likes.

The pitch arrives as a letter in the mailbox, sketch and all, with three answers:
  Approve   it becomes a recipe of its own (data/own_recipes.json, beside recipes.json, which
            stays Aaron's), known at once and built the usual way: gather, sessions, place.
  Not now   it waits; unanswered after LAPSE_DAYS, it lets the idea go.
  No        it takes it as its temperament makes it (a sulk, a shrug), and won't pitch the
            same thing again.
At most one pitch is open at a time, and they come at most every GAP_DAYS days.
Pitches are also saved in creations/pitches/ (the letter and a PNG of the sketch).
"""

import json
import random
import re
import time
from datetime import date

import art
import config
from mind import clamp

GAP_DAYS = 6
LAPSE_DAYS = 7
FIRST_AFTER = 3            # workdays lived before its first pitch
CANVAS = (16, 16)
EFFECTS = {   # effect: (what it does, the need it answers, where it may go, extra fields)
    "seat":        ("somewhere to sit and look at things", "somewhere to sit", ("pond", "garden"), {}),
    "beauty":      ("just to look at: it makes the place lovelier", "beauty", ("garden", "pond", "farm"), {}),
    "bird_feeder": ("brings birds to visit", "company", ("garden",), {}),
    "lantern":     ("lights up the dark evenings", "dark evenings", ("garden", "pond"), {}),
    "storage":     ("more room to keep things (the chest holds more)", "storage", ("house",), {"amount": 4}),
    "scarecrow":   ("keeps the crows off the crops", "crows", ("farm",), {}),
}


def pitches(mind):
    return mind.s.setdefault("pitches", [])


def open_pitch(mind):
    return next((p for p in pitches(mind) if p["status"] == "posted"), None)


def get(mind, pid):
    return next((p for p in pitches(mind) if p["id"] == pid), None)


def _clean(text, n=200):
    text = re.sub(r"\s+", " ", str(text or "")).strip().strip('"')
    return "" if text.lower() in ("", "null", "none") else text[:n]


def _days(a, b):
    try:
        return (date.fromisoformat(b) - date.fromisoformat(a)).days
    except (TypeError, ValueError):
        return 99


# ---------- when ----------
def reason(mind, world):
    """Why it might want to invent something now, or None."""
    import crafting
    n = crafting.needs(world, mind)
    known = crafting.known(mind) + crafting.discoverable(mind, world)
    answered = {r["need"] for r in known if world.count_made(r["name"]) < r["max"]}
    out = []
    for e, (_, need, _, _) in EFFECTS.items():
        strength = n.get(need, 0)
        if strength >= 0.55 and need not in answered:
            out.append((strength, f"you keep wanting {need}, and nothing you know how to build gives you it"))
    import views
    for v in views.views(mind):
        if v["sure"] >= 0.6:
            out.append((v["sure"] * 0.8, f"you believe this: {v['stance']} (about {v['topic']}), and wonder "
                                         f"if you could build something for it"))
    for p in mind.s.get("passions", []):
        out.append((0.5, f"you love {p}, and would like something on the farm to do with it"))
    if not out:
        return None
    out.sort(key=lambda x: -x[0] + random.random() * 0.2)
    return out[0][1]


def due(mind, world, day):
    s = mind.s
    if s["workdays_lived"] < FIRST_AFTER or open_pitch(mind) or s["daily"].get("pitch_tried"):
        return False
    last = max((p["day"] for p in pitches(mind)), default=None)
    if last and _days(last, day) < GAP_DAYS:
        return False
    return mind.level("building") >= 1 and reason(mind, world) is not None


def lapse(mind, day):
    """Unanswered pitches it lets go of."""
    for p in pitches(mind):
        if p["status"] == "posted" and _days(p["day"], day) >= LAPSE_DAYS:
            p["status"] = "lapsed"
            mind.nudge(happiness=-0.03)
            mind.event(f"Aaron never answered about my {p['name']}. Never mind. I've let it go")


# ---------- the design ----------
PITCH = """{persona}

{self}

DESIGN SOMETHING TO BUILD. Nobody has shown you how to make this: you're inventing it yourself.
Why now: {reason}
Things you already know how to build: {known}
{declined}What it can actually do once built (pick ONE; this is what it really does):
{effects}
Materials: things you gather yourself ({gather}), or things you've come across ({seen}),
which you'd have to find or ask Aaron for.
Sketch it seen from the front on a 16 x 16 grid (x 0-16 left to right, y 0-16 top to bottom,
ground at the bottom) as 6-20 simple shapes, back to front, in these colours: {colours}.
  {{"shape": "rect", "x":, "y":, "w":, "h":, "colour":}}   {{"shape": "oval", "x":, "y":, "w":, "h":, "colour":}}
  {{"shape": "circle", "x":, "y":, "r":, "colour":}}      {{"shape": "line", "x1":, "y1":, "x2":, "y2":, "width":, "colour":}}
  {{"shape": "triangle", "points": [[x, y], [x, y], [x, y]], "colour":}}
Then write to Aaron pitching it, in your own manner: what it is, why you want it, and asking
whether you may build it.
Respond with ONLY a JSON object:
  "name": what it's called, 1-3 words (something new, not one you know)
  "desc": a few words about it
  "effect": one of {effect_names}
  "wish": what you'd really love it to do, if that's more than the effect can, one sentence, or null
  "place": where it goes: "garden", "pond", "farm" or "house"
  "materials": {{"item": count}}, 2-4 kinds, 3-12 things in all
  "sessions": how many sessions of work it takes, 2-5
  "shapes": [the sketch]
  "letter": your pitch to Aaron, 40-120 words
  "thought": how you feel about it, one sentence"""


def materials_known(mind):
    import crafting
    from world import GATHERABLE
    seen = set(mind.s.get("seen_items", []))
    for r in crafting.recipes():
        seen |= set(r["materials"])
    return set(GATHERABLE), sorted(seen - set(GATHERABLE) - {"pond water"})


def prompt(mind, world, persona, me):
    import crafting
    gather, seen = materials_known(mind)
    declined = [p["name"] for p in pitches(mind) if p["status"] == "declined"]
    return PITCH.format(
        persona=persona, self=me, reason=reason(mind, world) or "you've had an idea",
        known=", ".join(r["name"] for r in crafting.known(mind)) or "nothing yet",
        declined=f"Aaron has said no to: {', '.join(declined)} (don't pitch those again).\n" if declined else "",
        effects="\n".join(f"  {e}: {d[0]}" for e, d in EFFECTS.items()),
        effect_names=", ".join(EFFECTS), gather=", ".join(sorted(gather)), seen=", ".join(seen[:24]) or "nothing much",
        colours=", ".join(art.PAINTS))


def apply(mind, world, r, day):
    """Turn the design into a pitch, and the letter to post. Returns (pitch, letter) or (None, None)."""
    import crafting
    s = mind.s
    s["daily"]["pitch_tried"] = True
    name = _clean(r.get("name"), 30).lower()
    letter = str(r.get("letter") or "").strip()
    taken = {x["name"] for x in crafting.recipes()} | {p["name"] for p in pitches(mind)}
    if not name or not letter or name in taken:
        return None, None
    effect = str(r.get("effect") or "").lower()
    if effect not in EFFECTS:
        effect = "beauty"
    what, need, places, extra = EFFECTS[effect]
    place = str(r.get("place") or "").lower()
    if place not in places:
        place = places[0]
    gather, seen = materials_known(mind)
    ok = gather | set(seen)
    mats = {}
    raw = r.get("materials") if isinstance(r.get("materials"), dict) else {}
    for k, v in raw.items():
        k = str(k).lower().strip()
        k = k[:-1] if k not in ok and k.endswith("s") and k[:-1] in ok else k
        if k in ok and len(mats) < 4:
            try:
                mats[k] = max(1, min(5, int(v)))
            except (TypeError, ValueError):
                mats[k] = 2
    while sum(mats.values()) > 12:
        big = max(mats, key=mats.get)
        mats[big] -= 1
    if len(mats) < 2:
        mats = {"wood": 3, "stone": 2, **mats}
    try:
        sessions = max(2, min(5, int(r.get("sessions") or 3)))
    except (TypeError, ValueError):
        sessions = 3
    sketch = art.shapes(r.get("shapes"), "design", set(art.PAINTS))
    if len(sketch) < 3:
        sketch = [{"s": "rect", "x": 4, "y": 6, "w": 8, "h": 10, "c": "brown"},
                  {"s": "tri", "p": [[3, 6], [13, 6], [8, 1]], "c": "red"}]
    p = {"id": f"p{int(time.time()) % 10**8}", "name": name, "desc": _clean(r.get("desc"), 60) or what,
         "effect": effect, "need": need, "place": place, "materials": mats, "sessions": sessions,
         "shapes": sketch, "wish": _clean(r.get("wish"), 160), "letter": letter[:1200],
         "thought": _clean(r.get("thought"), 140), "day": day, "status": "posted", **extra}
    pitches(mind).append(p)
    del pitches(mind)[:-12]
    mind.event(f"designed a {name} ({p['desc']}) and wrote to Aaron to ask if I may build it", "plan")
    save(mind, p)
    note = {"id": p["id"], "to": "Aaron", "title": f"Could I build a {name}?", "text": letter[:1200], "day": day,
            "read": False, "pitch": p["id"]}
    return p, note


# ---------- Aaron's answer ----------
def own_file():
    return config.DATA_DIR / "own_recipes.json"


def own_recipes():
    try:
        got = json.loads(own_file().read_text(encoding="utf-8"))
        return got if isinstance(got, list) else []
    except (OSError, ValueError):
        return []


def answer(mind, p, ans, day):
    """Aaron said yes, no, or not now. Returns what it says about it."""
    t = mind.s["temperament"]
    if p["status"] != "posted":
        return None
    if ans == "later":
        mind.event(f"Aaron is thinking about my {p['name']}")
        return random.choice(["He's thinking about it. That's not a no.", "Fine. I'll wait. Patiently. Ish."])
    p["answered"] = day
    if ans == "approve":
        p["status"] = "approved"
        rec = {"name": p["name"], "desc": p["desc"], "tree": "building", "level": 0, "hint": "tinker",
               "need": p["need"], "materials": p["materials"], "max": 1, "place": p["place"], "effect": p["effect"],
               "work": p["sessions"], "shapes": p["shapes"], "own": True, "pitched": p["day"]}
        if p.get("amount"):
            rec["amount"] = p["amount"]
        got = [r for r in own_recipes() if r.get("name") != p["name"]] + [rec]
        own_file().parent.mkdir(parents=True, exist_ok=True)
        own_file().write_text(json.dumps(got, indent=1), encoding="utf-8")
        known = mind.s.setdefault("recipes_known", [])
        if p["name"] not in known:
            known.append(p["name"])
        if not mind.s.get("project"):
            mind.s["project"], mind.s["project_work"] = p["name"], None
        mind.nudge(happiness=0.15, grumpiness=-0.05)
        mind.add_interest("building", 0.08)
        mind.event(f"Aaron said yes to my {p['name']}! I'm going to build it", "gift")
        return random.choice([f"He said YES! A {p['name']}!", "Yes?! Right. Materials. Now.",
                              f"My very own {p['name']}. Designed by me."])
    p["status"] = "declined"
    sulk = clamp(0.3 + t["grumpiness"] - 0.3 * t["happiness"], 0.1, 1.0)
    mind.nudge(happiness=-0.05 - 0.08 * sulk, grumpiness=0.08 * sulk)
    mind.event(f"Aaron said no to my {p['name']}", "setback")
    return random.choice(["Fine. It was a silly idea anyway." if sulk > 0.6 else "Oh. All right.",
                          "His loss. It would have been magnificent.", "Hmph. Back to the drawing board."])


def save(mind, p):
    try:
        folder = config.CREATIONS_DIR / "pitches"
        folder.mkdir(parents=True, exist_ok=True)
        safe = re.sub(r"[^a-z0-9]+", "_", p["name"])[:30].strip("_") or "idea"
        base = folder / f"{p['day']}_{safe}"
        mats = ", ".join(f"{v} {k}" for k, v in p["materials"].items())
        base.with_suffix(".txt").write_text(
            f"{p['name']} ({p['desc']})\nPitched by {mind.s['name']}, {p['day']}\n\n{p['letter']}\n\n"
            f"Does: {EFFECTS[p['effect']][0]} ({p['effect']}). Goes in the {p['place']}.\n"
            f"Made of: {mats}. About {p['sessions']} sessions of work.\n"
            + (f"What it wishes it could do: {p['wish']}\n" if p.get("wish") else ""), encoding="utf-8")
        import pygame
        scale = 16
        surf = pygame.Surface((CANVAS[0] * scale, CANVAS[1] * scale))
        surf.fill((236, 232, 220))
        art.draw_art(surf, "design", p["shapes"], pygame.Rect(0, 0, CANVAS[0] * scale, CANVAS[1] * scale), ground=False)
        pygame.image.save(surf, str(base.with_suffix(".png")))
    except Exception:
        pass
