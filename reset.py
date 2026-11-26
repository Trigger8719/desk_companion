"""Put the current creature away and start over:  python3 main.py --reset

Nothing is deleted. Everything that belongs to this creature is moved into
archive/<date>_<name>/ :

  data/                   its mind, world, journal, call log and feed log
  creations/              its diary, dreams, identity reviews and everything it made
  library/wikipedia/      the books the morning feed fetched for it
  appearance.json         a copy of how you'd drawn it (the file goes back to the blob)

data/budget.json STAYS. It counts today's Groq usage, which belongs to your API key, not
the creature: deleting it would let a new creature spend a budget that's already used.

Stop the companion first: a running one would save the old creature straight back.
Next start, a new creature hatches. To bring an old one back, stop the companion and move
its archived folders back where they were.
"""

import json
import re
import shutil
import time
from datetime import datetime

import appearance
import config

RUNNING_IF_SAVED_WITHIN = 45     # seconds; a running companion saves every 30


def _creature_name():
    try:
        return json.loads(config.STATE_FILE.read_text(encoding="utf-8")).get("name")
    except (OSError, ValueError):
        return None


def _looks_running():
    newest = 0
    for f in (config.STATE_FILE, config.WORLD_FILE):
        try:
            newest = max(newest, f.stat().st_mtime)
        except OSError:
            pass
    return time.time() - newest < RUNNING_IF_SAVED_WITHIN


def _what_moves():
    """(source, place inside the archive) for everything that belongs to the creature."""
    moves = []
    if config.DATA_DIR.is_dir():
        moves += [(p, f"data/{p.name}") for p in sorted(config.DATA_DIR.iterdir())
                  if p != config.BUDGET_FILE and not p.name.endswith(".tmp")]
    if config.CREATIONS_DIR.is_dir() and any(config.CREATIONS_DIR.iterdir()):
        moves.append((config.CREATIONS_DIR, "creations"))
    if config.FEED_DIR.is_dir() and any(config.FEED_DIR.iterdir()):
        moves.append((config.FEED_DIR, "library_wikipedia"))
    return moves


def _drawn_by_hand():
    try:
        return appearance._clean(json.loads(appearance.APPEARANCE_FILE.read_text(encoding="utf-8"))) \
            != appearance._clean(appearance.DEFAULT)
    except (OSError, ValueError, AttributeError):
        return False


def _reset_look():
    try:
        current = json.loads(appearance.APPEARANCE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        current = {}
    fresh = {"_help": current.get("_help")} if current.get("_help") else {}
    fresh.update(json.loads(json.dumps(appearance.DEFAULT)))
    appearance.APPEARANCE_FILE.write_text(json.dumps(fresh, indent=1) + "\n", encoding="utf-8")


def reset(yes=False, keep_look=False):
    """Archive the current creature. Returns the archive folder, or None if nothing happened."""
    if _looks_running():
        print("The companion seems to be running (it saved under a minute ago). Quit it first "
              "(Ctrl+Q), or it will save the old creature straight back.")
        return None
    moves = _what_moves()
    redraw = not keep_look and _drawn_by_hand()
    if not moves and not redraw:
        print("Nothing to reset: no creature has hatched here yet.")
        return None

    name = _creature_name() or "unnamed"
    stamp = f"{datetime.now():%Y-%m-%d_%H%M}"
    dest = base = config.ARCHIVE_DIR / f"{stamp}_{re.sub(r'[^A-Za-z0-9_-]+', '_', name)[:30]}"
    n = 1
    while dest.exists():
        n += 1
        dest = base.with_name(f"{base.name}_{n}")
    print(f"This puts {name} away and a new creature hatches next time it starts.\n"
          f"Moving into {dest.relative_to(config.BASE_DIR)}/:")
    for src, inside in moves:
        print(f"  {src.relative_to(config.BASE_DIR)}")
    print("  appearance.json (a copy; the file goes back to the blob)" if redraw else
          "  appearance.json (a copy; your drawing stays)" if keep_look else
          "  appearance.json (a copy; it's already the blob)")
    if config.BUDGET_FILE.exists():
        print("Keeping data/budget.json: today's Groq usage belongs to your key, not the creature.")
    if not yes:
        try:
            answer = input(f"Type {name if name != 'unnamed' else 'yes'} to go ahead: ").strip()
        except EOFError:
            answer = ""
        if answer.lower() not in {name.lower(), "yes"}:
            print("Left as it was.")
            return None

    dest.mkdir(parents=True)
    if appearance.APPEARANCE_FILE.exists():
        shutil.copy2(appearance.APPEARANCE_FILE, dest / "appearance.json")
    for src, inside in moves:
        target = dest / inside
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(target))
    if redraw:
        _reset_look()
    print(f"Done. {name} is in {dest.relative_to(config.BASE_DIR)}. Start it up to hatch a new one.")
    return dest
