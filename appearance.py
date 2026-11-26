"""How the creature is drawn: YOURS to sculpt, by hand, in appearance.json.

The creature never edits this. It only describes how it imagines itself (identity.py,
creations/identity/), and you shape the drawing to match as it becomes clearer what
it is. Changes are picked up while it runs.

appearance.json:
  "body":  {"w": 0-1, "h": 0-1, "wobble": 0-1 (1 = shapeless, 0 = firm), "colour": null or a colour}
           colour null = the colour it chose when it hatched
  "parts": a list, drawn in order, each:
    "name"     anything, for you
    "shape"    circle, oval, triangle, line, eye, mouth
    "x", "y"   position: x -1 (back) to 1 (front), y -1 (top) to 1 (bottom) of the body;
               a little outside is fine. It's drawn side-on facing right (flipped when it turns).
    "size"     fraction of the body's width (0.05-1)
    "angle"    for triangles and lines: 0 points up, 90 forward, 180 down
    "stretch"  ovals: height/width; triangles: how wide (0.3-3)
    "colour"   a colour name, "body", "dark" or "#rrggbb" (default "body")
    "behind"   true to draw it behind the body
    "move"     "wiggle", "flap" (big flaps when dancing) or "walk" (swings while walking)
  Eyes carry its mood: they close when it sleeps and frown when it's grumpy.
"""

import json

import config

APPEARANCE_FILE = config.BASE_DIR / "appearance.json"
SHAPES = ("circle", "oval", "triangle", "line", "eye", "mouth")
MOVES = ("wiggle", "flap", "walk")
DEFAULT = {"body": {"w": 0.5, "h": 0.5, "wobble": 0.85, "colour": None},
           "parts": [{"name": "eye", "shape": "eye", "x": 0.45, "y": -0.25, "size": 0.2}]}
_cache = {"mtime": None, "look": None, "error": None}


def _num(v, default, lo, hi):
    try:
        return max(lo, min(hi, float(v)))
    except (TypeError, ValueError):
        return default


def _part(p):
    if not isinstance(p, dict) or str(p.get("shape", "")).lower() not in SHAPES:
        return None
    return {"shape": p["shape"].lower(), "x": _num(p.get("x"), 0, -1.5, 1.5), "y": _num(p.get("y"), 0, -1.5, 1.5),
            "size": _num(p.get("size"), 0.25, 0.05, 1), "angle": _num(p.get("angle"), 0, -360, 360),
            "stretch": _num(p.get("stretch"), 1, 0.3, 3), "colour": p.get("colour") or None,
            "behind": p.get("behind") is True, "move": p.get("move") if p.get("move") in MOVES else None}


def _clean(raw):
    body = raw.get("body") if isinstance(raw.get("body"), dict) else {}
    d = DEFAULT["body"]
    return {"body": {"w": _num(body.get("w"), d["w"], 0, 1), "h": _num(body.get("h"), d["h"], 0, 1),
                     "wobble": _num(body.get("wobble"), d["wobble"], 0, 1), "colour": body.get("colour") or None},
            "parts": [p for p in map(_part, raw.get("parts") or []) if p]}


def look():
    """The current drawing (re-read when the file changes; the default blob if it's missing or broken)."""
    try:
        mtime = APPEARANCE_FILE.stat().st_mtime
    except OSError:
        mtime = None
    if mtime != _cache["mtime"] or _cache["look"] is None:
        _cache["mtime"] = mtime
        try:
            with open(APPEARANCE_FILE, encoding="utf-8") as f:
                _cache["look"], _cache["error"] = _clean(json.load(f)), None
        except FileNotFoundError:
            _cache["look"], _cache["error"] = _clean(DEFAULT), None
        except (OSError, json.JSONDecodeError, AttributeError) as e:
            _cache["error"] = f"appearance.json: {e}"
            if _cache["look"] is None:
                _cache["look"] = _clean(DEFAULT)
    return _cache["look"]
