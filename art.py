"""Art: drawings, paintings and sculptures, of what it's into, with supplies that run out.

Three kinds of art work (works.py runs them like its writing, over several sessions):

  drawing    at its desk, or out at a quiet spot: a sheet of paper, and a pencil (grey; one
             lasts 5 drawings), coloured pencils (one of each colour of paint but white, 5
             drawings each), charcoal from a cooking mishap (black; 2 drawings
             a lump), a charcoal stick (black, 3 drawings) or berry ink (purple, with a reed
             brush; 2 drawings a pot)
  painting   at its easel in the garden: a canvas, and only the colours of paint it has
             (a pot of each colour lasts PAINT_USES paintings). The latest ones hang in the house.
  sculpture  on a plinth in the garden: 3 clay (it digs it at the pond) or 3 stone (pickaxe).
             It never runs out of these: they're its fallback when the art box is empty.

Paper, pencils, canvas and paint live in its ART BOX (world.d["art_box"]), not its pockets or
chest. They come from Aaron: when it runs short it asks (life._ask_for_art), saying what it
wanted them for, and "a surprise" in the gift menu may be art things. A new creature finds an
old box of art things at home (STARTER). Some it learns to make itself (the art tree in
recipes.json: charcoal sticks, a reed brush, berry ink, earth paint).

What it makes art of comes only from its own life (subjects): its passions and interests,
what it has read and found out, what it's preoccupied with, its dreams, and scenes from its
own stories. Never random objects.

How it's drawn: the model plans the picture as a list of simple shapes on a small canvas,
in the colours it has (shapes). Each session after that reveals a few more (layers), and a
last call names it and says what it thinks. render.draw_art draws them anywhere: on the
easel, on the house wall, on the plinth, and large on the Works page.
"""

import json
import random
import re

from mind import clamp

CANVAS = {"drawing": (32, 24), "painting": (32, 24), "sculpture": (16, 24), "design": (16, 16)}   # design: pitches.py
PAINTS = {"red": (205, 62, 55), "orange": (232, 142, 52), "yellow": (240, 210, 70), "green": (82, 160, 82),
          "blue": (72, 112, 200), "purple": (142, 82, 172), "white": (246, 245, 238), "brown": (132, 92, 57),
          "black": (38, 36, 42), "pink": (238, 150, 170)}
DRAW_TOOLS = {   # tool -> (colour name, rgb, drawings it lasts, where it's kept)
    "pencil": ("grey", (96, 96, 104), 5, "box"),
    "charcoal stick": ("black", (38, 36, 42), 3, "box"),
    "charcoal": ("black", (38, 36, 42), 2, "pockets"),
    "berry ink": ("purple", (122, 52, 122), 2, "box"),
}
PENCILS = [c for c in PAINTS if c != "white"]    # coloured pencils (a white one wouldn't show on paper)
DRAW_TOOLS.update({f"{c} pencil": (c, PAINTS[c], 5, "box") for c in PENCILS})
MATERIALS = {"clay": ((184, 112, 82), (140, 82, 60)), "stone": ((158, 158, 164), (112, 112, 120))}
COLOURS = dict(PAINTS, grey=(96, 96, 104), **{"paper": (246, 243, 232), "canvas": (238, 232, 214)})
PAINT_USES = 2                  # paintings from one pot of a colour
PER_DAY = {"drawing": 3, "painting": 2, "sculpture": 1}   # pieces it starts a day, at most
SCULPT_NEED = 3                 # clay or stone for a sculpture
MAX_SHAPES = 36
STARTER = {"paper": 6, "pencil": 1, "canvas": 2, "red paint": 1, "yellow paint": 1, "blue paint": 1}
KINDS = ("drawing", "painting", "sculpture")
SUPPLY_NAMES = ({"paper", "pencil", "canvas", "charcoal stick", "berry ink"} | {f"{c} paint" for c in PAINTS}
                | {f"{c} pencil" for c in PENCILS})
PENCIL_SET = ("red pencil", "yellow pencil", "blue pencil", "green pencil")
ALIASES = {"pencils": ("pencil", 1), "a pencil": ("pencil", 1), "sheets of paper": ("paper", 1),
           "canvases": ("canvas", 1), "a canvas": ("canvas", 1), "paper sheets": ("paper", 1),
           "paints": (("red paint", "yellow paint", "blue paint"), 1),
           "a paint set": (("red paint", "yellow paint", "blue paint"), 1),
           "coloured pencils": (PENCIL_SET, 1), "colored pencils": (PENCIL_SET, 1),
           "a box of coloured pencils": (PENCIL_SET, 1)}
# Colours that suit a subject, for asking Aaron for the right paint.
HUES = {"moon": "white", "night": "black", "star": "white", "sun": "yellow", "sky": "blue", "sea": "blue",
        "water": "blue", "pond": "blue", "rain": "blue", "leaf": "green", "tree": "green", "grass": "green",
        "forest": "green", "moss": "green", "frog": "green", "fire": "red", "rose": "red", "strawberr": "red",
        "berry": "purple", "mushroom": "brown", "soil": "brown", "worm": "pink", "pig": "pink",
        "pumpkin": "orange", "carrot": "orange", "autumn": "orange", "snow": "white", "cloud": "white",
        "bee": "yellow", "honey": "yellow", "sunflower": "yellow", "crow": "black", "turnip": "purple"}


# ---------- the art box ----------
def is_supply(item):
    return item in SUPPLY_NAMES


def box(world):
    return world.d.setdefault("art_box", {})


def wear(world):
    return world.d.setdefault("art_wear", {})


def ensure_box(world):
    """A new creature (or one from before art) finds an old box of art things at home."""
    if "art_box" not in world.d:
        world.d["art_box"] = dict(STARTER)


def count(world, item):
    if DRAW_TOOLS.get(item, (0, 0, 0, "box"))[3] == "pockets":
        return world.have(item)
    return box(world).get(item, 0)


def paints(world):
    return [c for c in PAINTS if box(world).get(f"{c} paint", 0) > 0]


def draw_tools(world):
    return [t for t, v in DRAW_TOOLS.items() if count(world, t) > 0
            and (t != "berry ink" or world.has_tool("brush"))]


def material(world):
    return next((m for m in MATERIALS if world.have(m) >= SCULPT_NEED), None)


def can_make(world, kind, mind=None):
    """Has it the things for this kind of art (and, given its mind, not made its fill today)?"""
    if mind is not None and mind.s["daily"].get(f"art_{kind}", 0) >= PER_DAY[kind]:
        return False
    if kind == "drawing":
        return box(world).get("paper", 0) > 0 and bool(draw_tools(world))
    if kind == "painting":
        return box(world).get("canvas", 0) > 0 and bool(paints(world))
    return material(world) is not None


def palette(world, kind):
    """{colour name: rgb} it can use for this kind, as things stand."""
    if kind == "painting":
        out = {c: PAINTS[c] for c in paints(world)}
        if "berry ink" in draw_tools(world):
            out.setdefault("purple", DRAW_TOOLS["berry ink"][1])
        return out
    if kind == "drawing":
        return {DRAW_TOOLS[t][0]: DRAW_TOOLS[t][1] for t in draw_tools(world)}
    m = material(world) or "clay"
    return {m: MATERIALS[m][0], f"dark {m}": MATERIALS[m][1]}


def take_for(world, kind):
    """Use up the paper, canvas or clay as it starts. Returns what it's made with, or None."""
    if kind == "sculpture":
        m = material(world)
        if not m:
            return None
        for _ in range(SCULPT_NEED):
            world.take_item(m) or world.take_item(m, 1, "chest")
        return m
    need = "paper" if kind == "drawing" else "canvas"
    if box(world).get(need, 0) <= 0:
        return None
    _use(world, need)
    return need


def _use(world, item, n=1):
    if DRAW_TOOLS.get(item, (0, 0, 0, "box"))[3] == "pockets":
        world.take_item(item) or world.take_item(item, 1, "chest")
        return
    b = box(world)
    b[item] = max(0, b.get(item, 0) - n)
    if not b[item]:
        del b[item]


def wear_out(world, kind, shapes):
    """It's finished: the pencils it used wear down, the paint pots it used get emptier. Returns the
    supplies that ran out, to mention (and maybe ask for)."""
    used = {s["c"] for s in shapes}
    out = []
    worn = wear(world)
    if kind == "drawing":
        have = draw_tools(world)
        tools = [next(t for t in have if DRAW_TOOLS[t][0] == c) for c in {DRAW_TOOLS[t][0] for t in have} & used]
        tools = tools or have[:1]
        for t in tools:
            worn[t] = worn.get(t, 0) + 1
            if worn[t] >= DRAW_TOOLS[t][2]:
                worn[t] = 0
                _use(world, t)
                if count(world, t) == 0:
                    out.append(t)
    elif kind == "painting":
        for c in used & set(PAINTS):
            item = f"{c} paint"
            if box(world).get(item, 0) <= 0:
                continue
            worn[item] = worn.get(item, 0) + 1
            if worn[item] >= PAINT_USES:
                worn[item] = 0
                _use(world, item)
                if box(world).get(item, 0) == 0:
                    out.append(item)
    return out


def shortfall(world, kinds_wanted, wish=None):
    """(item, why) it would most like Aaron to bring, for the kinds of art it wants to make, or None."""
    b = box(world)
    for kind in kinds_wanted:
        if kind == "painting":
            if b.get("canvas", 0) == 0:
                return "canvas", "for a painting"
            have = set(paints(world))
            if wish in PAINTS and wish not in have:
                return f"{wish} paint", "I've no " + wish + " left"
            if len(have) < 3:
                missing = [c for c in ("blue", "red", "yellow", "green", "white") if c not in have]
                if missing:
                    return f"{missing[0]} paint", f"I'm down to {len(have)} colour{'s' if len(have) != 1 else ''}"
        if kind == "drawing":
            if b.get("paper", 0) == 0:
                return "paper", "I've run out of paper"
            if not draw_tools(world):
                return "pencil", "my pencil's worn down to nothing"
            if wish in PENCILS and wish not in palette(world, "drawing"):
                return f"{wish} pencil", f"I've nothing {wish} to draw with"
    return None


def low(world):
    """0..1: how short of art things it is (for crafting.needs)."""
    b = box(world)
    short = (b.get("paper", 0) == 0) + (not draw_tools(world)) + (b.get("canvas", 0) == 0) + (len(paints(world)) < 2)
    return short / 4


# ---------- what it makes art of ----------
def subjects(mind):
    """What it could make art of, from its own life: [(subject, where it comes from)]."""
    s, out = mind.s, []
    for p in s.get("passions", []):
        out.append((p, "a passion of yours"))
    activities = {"farming", "foraging", "reading", "art", "building", "dancing", "food", "writing", "research",
                  "fishing", "cooking", "mining", "smithing", "alchemy", "exploring", "wikipedia", "requested", "new"}
    for k, v in sorted(s["interests"].items(), key=lambda kv: -kv[1])[:5]:
        if k not in activities and v > 0.08:
            out.append((k, "something you're into"))
    if s.get("obsession"):
        out.append((s["obsession"], "what you're preoccupied with"))
    for r in sorted(s["reading"].values(), key=lambda r: r.get("last", 0))[-3:]:
        if r.get("takeaway"):
            out.append((r["title"], f"a book you read: {r['takeaway'][:90]}"))
    for k in s["knowledge"][-2:]:
        out.append((k[:60], "something you found out"))
    for d in s["dreams"][-1:]:
        out.append((d.get("title", "a dream"), "a dream you had"))
    for w in [w for w in s.get("works", []) if w["kind"] == "story" and w["parts"]][-2:]:
        p = random.choice(w["parts"])
        out.append((f"a scene from your story '{w['title']}'", p.get("summary") or w.get("premise", "")))
    wondered = [e["text"][9:] for e in s["today"] if e["text"].startswith("wondered: ")]
    for q in wondered[-1:]:
        out.append((q[:60], "something you wondered today"))
    seen = set()
    return [(a, b) for a, b in out if not (a.lower() in seen or seen.add(a.lower()))]


def hue_for(subject):
    text = (subject or "").lower()
    return next((c for k, c in HUES.items() if k in text), None)


# ---------- the picture ----------
def _num(v, lo, hi, default=None):
    try:
        return clamp(float(v), lo, hi)
    except (TypeError, ValueError):
        return default


def _swamps(g, kind):
    """A filled shape over most of a drawing's paper: the paper is already its background, and one in
    pencil grey buries every pencil line drawn on top of it (a whole drawing came out blank)."""
    if kind != "drawing":
        return False
    cw, ch = CANVAS[kind]
    s = g["s"]
    if s in ("rect", "oval"):
        area = g["w"] * g["h"] * (0.785 if s == "oval" else 1)
    elif s == "circle":
        area = 3.14159 * g["r"] ** 2
    elif s == "tri":
        (ax, ay), (bx, by), (qx, qy) = g["p"]
        area = abs((bx - ax) * (qy - ay) - (qx - ax) * (by - ay)) / 2
    else:
        return False
    return area > 0.5 * cw * ch


def shapes(raw, kind, names):
    """Tidy the model's shapes into what draw_art draws, in the colours it really has. Each:
    {"s": rect|circle|oval|line|tri, "c": colour name, and its numbers on the canvas}."""
    w, h = CANVAS[kind]
    out = []
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            raw = []
    for sh in raw if isinstance(raw, list) else []:
        if not isinstance(sh, dict):
            continue
        s = str(sh.get("shape") or sh.get("s") or "").lower()
        s = {"rectangle": "rect", "square": "rect", "ellipse": "oval", "triangle": "tri", "circle": "circle",
             "dot": "circle"}.get(s, s)
        c = str(sh.get("colour") or sh.get("color") or sh.get("c") or "").lower()
        if c not in names:
            c = next((n for n in names if n in c or c in n), None) if c else None
            c = c or next(iter(names))
        g = {"s": s, "c": c}
        if s in ("rect", "oval"):
            g.update(x=_num(sh.get("x"), 0, w, 0), y=_num(sh.get("y"), 0, h, 0),
                     w=_num(sh.get("w"), 0.5, w, 2), h=_num(sh.get("h"), 0.5, h, 2))
        elif s == "circle":
            g.update(x=_num(sh.get("x"), 0, w, w / 2), y=_num(sh.get("y"), 0, h, h / 2), r=_num(sh.get("r"), 0.4, h / 2, 1))
        elif s == "line":
            g.update(x1=_num(sh.get("x1"), 0, w, 0), y1=_num(sh.get("y1"), 0, h, 0), x2=_num(sh.get("x2"), 0, w, w),
                     y2=_num(sh.get("y2"), 0, h, h), t=_num(sh.get("t") or sh.get("width"), 0.3, 3, 1))
        elif s == "tri":
            pts = sh.get("points") or sh.get("p")
            if not (isinstance(pts, list) and len(pts) == 3 and all(isinstance(p, (list, tuple)) and len(p) == 2 for p in pts)):
                continue
            g["p"] = [[_num(p[0], 0, w, 0), _num(p[1], 0, h, 0)] for p in pts]
        else:
            continue
        if _swamps(g, kind):
            continue
        out.append(g)
        if len(out) >= MAX_SHAPES:
            break
    return out


def layers(n_shapes, kind):
    """How many sessions it takes to put the shapes down."""
    lo, hi = {"drawing": (2, 3), "painting": (3, 4), "sculpture": (3, 4)}[kind]
    return int(clamp(round(n_shapes / 8), lo, hi))


def shown(w):
    """How many of a piece's shapes are down so far (all of them once it's finished)."""
    total = len(w.get("shapes") or [])
    n = sum(1 for s in w["stages"][:w["at"]] if s == "layer")
    of = sum(1 for s in w["stages"] if s == "layer") or 1
    return total if w["status"] != "active" else int(total * n / of)


# ---------- prompts ----------
PLAN = """{persona}

{self}

ART: PLAN. You're about to make a {kind} ({how}). It has to be OF something from your own life,
never just a random object. What's on your mind:
{subjects}
The idea you had: {idea}
Pick one subject (the idea, or one of these) and decide what you're trying to capture about it.
Then compose the picture on a {w} x {h} canvas (x 0-{w} left to right, y 0-{h} top to bottom) as
{n_min}-{n_max} simple shapes, drawn in order (background first, details last). You can only use
these colours: {colours}.
Shapes:
  {{"shape": "rect", "x":, "y":, "w":, "h":, "colour":}}
  {{"shape": "oval", "x":, "y":, "w":, "h":, "colour":}}  (x, y = top left)
  {{"shape": "circle", "x":, "y":, "r":, "colour":}}
  {{"shape": "line", "x1":, "y1":, "x2":, "y2":, "width": 0.5-3, "colour":}}
  {{"shape": "triangle", "points": [[x, y], [x, y], [x, y]], "colour":}}
{kind_note}
Respond with ONLY a JSON object:
  "subject": what it's of, a few words
  "capture": what you're trying to capture about it, one sentence
  "title": its title
  "shapes": [the shapes]
  "wish": a colour you wish you had for this, or null
  "thought": how you feel about starting it, one sentence"""

KIND_NOTE = {
    "drawing": "It's a drawing: the paper is already there as the background (don't draw one). Lines and "
               "outlines mostly, a few small filled shapes for the dark parts; a filled shape hides the lines under it.",
    "painting": "It's a painting: fill the canvas, background first (sky, ground), then the subject.",
    "sculpture": "It's a sculpture seen from the front, standing on its base at the bottom of the canvas: "
                 "build it up from the bottom, chunky shapes that touch, nothing floating.",
}
HOW = {"drawing": "{tool} on paper", "painting": "paint on canvas", "sculpture": "{material}, on a plinth in the garden"}

FINISH = """{persona}

{self}

ART: FINISH. You've finished your {kind} of {subject}, '{title}'. You were trying to capture: {capture}
Stand back and look at it, as yourself (proud, unsure, scathing: whatever you really feel).
Respond with ONLY a JSON object:
  "title": its title (keep it or change it)
  "caption": a line for the label next to it
  "verdict": what you think of it, one or two sentences
  "next_idea": {{"kind": "drawing", "painting", "sculpture", "story", "poem", "essay" or "question", "about": one
               sentence}} for something it makes you want to make or find out next, or null"""


def plan_prompt(mind, world, w, persona, me):
    kind = w["kind"]
    cw, ch = CANVAS[kind]
    pal = palette(world, kind)
    tools = draw_tools(world) or ["pencil"]
    tool = tools[0] if len(tools) == 1 else ", ".join(tools[:-1]) + " and " + tools[-1]
    subs = "\n".join(f"- {a} ({b})" for a, b in subjects(mind)[:9]) or "- (nothing much yet: draw what's around you)"
    n_min, n_max = {"drawing": (8, 20), "painting": (12, 30), "sculpture": (6, 16)}[kind]
    return PLAN.format(persona=persona, self=me, kind=kind,
                       how=HOW[kind].format(tool=tool, material=material(world) or "clay"), subjects=subs,
                       idea=w["idea"], w=cw, h=ch, n_min=n_min, n_max=n_max, colours=", ".join(pal),
                       kind_note=KIND_NOTE[kind])


def finish_prompt(w, persona, me):
    return FINISH.format(persona=persona, self=me, kind=w["kind"], subject=w.get("topic") or w["idea"],
                         title=w["title"], capture=w.get("premise") or w["idea"])


def describe_box(world):
    b = box(world)
    items = ", ".join(f"{k} x{v}" for k, v in sorted(b.items()) if v)
    char = world.have("charcoal")
    return "Art box: " + (items or "empty") + (f"; charcoal x{char} to draw with" if char else "") + "."


# ---------- drawing it ----------
def rgb(name):
    if name in COLOURS:
        return COLOURS[name]
    for m, (light, dark) in MATERIALS.items():
        if name == m:
            return light
        if name == f"dark {m}":
            return dark
    return (120, 120, 120)


def draw_art(surface, kind, shp, rect, upto=None, ground=True):
    """Draw a piece's shapes scaled into rect (a pygame.Rect): the first `upto` of them (all if
    None). Drawings and paintings get their paper or canvas behind them; sculptures stand free."""
    import pygame
    cw, ch = CANVAS.get(kind, (32, 24))
    sx, sy = rect.width / cw, rect.height / ch
    if ground and kind != "sculpture":
        pygame.draw.rect(surface, COLOURS["paper" if kind == "drawing" else "canvas"], rect)
    X = lambda x: rect.x + x * sx
    Y = lambda y: rect.y + y * sy
    for g in shp[:upto if upto is not None else len(shp)]:
        if _swamps(g, kind):             # pieces planned before shapes() dropped these
            continue
        c = rgb(g["c"])
        s = g["s"]
        if s == "rect":
            pygame.draw.rect(surface, c, (X(g["x"]), Y(g["y"]), max(1, g["w"] * sx), max(1, g["h"] * sy)))
        elif s == "oval":
            pygame.draw.ellipse(surface, c, (X(g["x"]), Y(g["y"]), max(1, g["w"] * sx), max(1, g["h"] * sy)))
        elif s == "circle":
            pygame.draw.circle(surface, c, (X(g["x"]), Y(g["y"])), max(1, g["r"] * min(sx, sy)))
        elif s == "line":
            pygame.draw.line(surface, c, (X(g["x1"]), Y(g["y1"])), (X(g["x2"]), Y(g["y2"])),
                             max(1, int(g["t"] * min(sx, sy) * 0.6)))
        elif s == "tri":
            pygame.draw.polygon(surface, c, [(X(p[0]), Y(p[1])) for p in g["p"]])


def save_png(path, w):
    """The finished (or unfinished) piece as a picture file next to its notes."""
    if not w.get("shapes"):
        return
    try:
        import pygame
        cw, ch = CANVAS[w["kind"]]
        scale = 12
        surf = pygame.Surface((cw * scale, ch * scale))
        surf.fill((250, 248, 240))
        draw_art(surf, w["kind"], w["shapes"], pygame.Rect(0, 0, cw * scale, ch * scale), shown(w))
        path.parent.mkdir(parents=True, exist_ok=True)
        pygame.image.save(surf, str(path))
    except Exception:                    # no pygame (a test run): the notes are enough
        pass
