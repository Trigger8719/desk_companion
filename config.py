"""Settings for the desk companion.

The Groq API key is NEVER stored in this folder. It is looked up, in order, from:
  1. the GROQ_API_KEY environment variable
  2. a file named by the GROQ_KEY_FILE environment variable
  3. ~/Desktop/Python/API Keys  (file or folder; the Groq key is found inside it)
  4. ~/.config/desk_companion/groq_key  (a plain text file containing only the key)
"""

import os
import re
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"            # mind, world and budget state (personal to your creature)
CREATIONS_DIR = BASE_DIR / "creations"  # poems, doodles, diary entries, dreams
LIBRARY_DIR = BASE_DIR / "library"      # .md / .txt research books you give it (see library.py)

STATE_FILE = DATA_DIR / "state.json"
WORLD_FILE = DATA_DIR / "world.json"
BUDGET_FILE = DATA_DIR / "budget.json"
JOURNAL_FILE = DATA_DIR / "journal.log"
CALL_LOG_FILE = DATA_DIR / "groq_calls.log"   # every AI request and reply, readable (see brain.py)
CALL_LOG = os.environ.get("DESK_COMPANION_CALL_LOG", "1") != "0"
CALL_LOG_MAX_BYTES = 2_000_000                # then it's moved to groq_calls.log.1 and a new one starts
ARCHIVE_DIR = BASE_DIR / "archive"            # old creatures put away by --reset (see reset.py)


def use_data_root(root):
    """Keep this run's life somewhere else (the simulation uses a temporary folder).
    Every module looks these up when it needs them, so this works after import too."""
    global DATA_DIR, CREATIONS_DIR, STATE_FILE, WORLD_FILE, BUDGET_FILE, JOURNAL_FILE, CALL_LOG_FILE, FEED_FILE
    root = Path(root)
    DATA_DIR, CREATIONS_DIR = root / "data", root / "creations"
    STATE_FILE, WORLD_FILE = DATA_DIR / "state.json", DATA_DIR / "world.json"
    BUDGET_FILE, JOURNAL_FILE = DATA_DIR / "budget.json", DATA_DIR / "journal.log"
    CALL_LOG_FILE, FEED_FILE = DATA_DIR / "groq_calls.log", DATA_DIR / "feed.json"

# --- Screen (official Raspberry Pi 7" display is 800x480) -------------------
SCREEN_W, SCREEN_H = 800, 480
TILE = 32
MAP_W, MAP_H = 25, 14                    # one screen (one area): 25*32 = 800 wide, 14*32 = 448 + 32px bar
WORLD_W, WORLD_H = MAP_W * 3, MAP_H * 2  # the whole world: 3x2 areas (see areas.py)
FPS = 20                                 # gentle on a Pi
FULLSCREEN = os.environ.get("DESK_COMPANION_FULLSCREEN", "0") == "1"
# The gallery web page of its creations (gallery.py): http://<this machine>:8080. 0 = off.
GALLERY_PORT = int(os.environ.get("DESK_COMPANION_GALLERY_PORT", "8080") or 0)

# --- Working day ------------------------------------------------------------
WAKE_HOUR = 9
SLEEP_HOUR = 17
WORK_DAYS = {0, 1, 2, 3, 4}             # Mon..Fri. Weekends are for dreaming.
# Weekend dreams: one at each of these hours on each weekend day (3 a day = 6 a weekend),
# on the deep model, then one evolution after the last. About 4k tokens a dream and ~12k for
# the evolution: ~12k on Saturday, ~25k on Sunday, of the 170k a day the deep model may use.
# If the Pi was off, the ones it missed are dreamt when it's next switched on.
WEEKEND_DREAM_HOURS = (10, 15, 20)

# --- Groq -------------------------------------------------------------------
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_MODELS_URL = "https://api.groq.com/openai/v1/models"
TEMPERATURE = 0.95
REQUEST_TIMEOUT = 45

# Each job goes to the first model in its list that your key can use.
#   quick = frequent small decisions during the day (cheap, many calls)
#   voice = talking with you and making things (better writing)
#   deep  = sleep consolidation, evolution and weekend dreams (rare, big, smartest)
# Force one with e.g. DESK_COMPANION_MODEL_VOICE=qwen/qwen3.8-27b
ROLE_PREFERENCES = {
    "quick": ["openai/gpt-oss-20b", "llama-3.1-8b-instant", "qwen/qwen3.8-27b", "openai/gpt-oss-120b"],
    "voice": ["qwen/qwen3.8-27b", "llama-3.3-70b-versatile", "openai/gpt-oss-120b", "openai/gpt-oss-20b"],
    "deep":  ["openai/gpt-oss-120b", "llama-3.3-70b-versatile", "qwen/qwen3.8-27b", "openai/gpt-oss-20b"],
}
MAX_TOKENS = {"quick": 900, "voice": 1200, "deep": 3000}

# Free-plan limits per model, used until Groq's response headers tell us the
# real numbers. Groq doesn't report tokens-per-day in headers, so that one is
# tracked locally in data/budget.json.
DEFAULT_LIMITS = {"rpm": 30, "rpd": 1000, "tpm": 8000, "tpd": 200000}
BUDGET_SAFETY = 0.85                     # never plan to use more than 85% of a limit
DEEP_RESERVE_TOKENS = 40000              # kept back on the deep model for sleep + dreams

# How often it consults the AI during the day. The actual gap is worked out from
# the remaining daily token budget, kept inside these bounds.
MIN_THINK_SECONDS = 120
MAX_THINK_SECONDS = 900

# --- Memory -----------------------------------------------------------------
MAX_CORE_MEMORIES = 24                   # long-term, condensed at sleep
MAX_TODAY_EVENTS = 80                    # raw happenings of the current day
MAX_CHAT_HISTORY = 10
LONELY_AFTER_MINUTES = 45

# --- Library ----------------------------------------------------------------
LIBRARY_MAX_CHARS = 3000                 # per book (text after the title/tags header); longer is cut off
MAX_READS_PER_DAY = 5                    # research sessions (AI calls) per workday, for a very curious creature
                                         # (fewer for less curious ones: mind.reads_per_day)

# New books from Wikipedia each workday morning (see feed.py). Off with DESK_COMPANION_FEED=0.
FEED_ENABLED = os.environ.get("DESK_COMPANION_FEED", "1") != "0"
FEED_DIR = LIBRARY_DIR / "wikipedia"
FEED_FILE = DATA_DIR / "feed.json"
FEED_NEW_PER_DAY = 3                     # surprises: featured, on this day, random
FEED_INTEREST_PER_DAY = 2                # picked from what it wants to read about and its interests
FEED_KEEP_DAYS = 21                      # fed books are taken off the shelf after this

# --- Making, building, asking -----------------------------------------------
MAX_REQUESTS_PER_DAY = 2                 # items it may ask Aaron for
REQUEST_DAYS = 3                         # an ungranted request lapses after this many workdays
MAX_BUILDS_PER_DAY = 2

# The pacer (pacer.py): each model's day, by job, in tokens. Each model may use about 170k
# (200k x BUDGET_SAFETY). Routine thoughts get what quick has left; deep's night reserve is
# DEEP_RESERVE_TOKENS. Measured with --simulate 28 (2026-11-27): quick ~136k (thoughts),
# voice ~95k, deep ~50k by day; the rest is headroom for chatty days and real calls running long.
TOKEN_PLAN = {
    "quick": {"read": 15000},
    "voice": {"chat": 30000, "works": 125000},
    "deep":  {"works": 55000, "ponder": 55000, "reflect": 20000},
}
PACER_SLACK = 6000                       # a call's worth ahead of the even spread is fine
PACER_CALL_GAP = 90                      # seconds between works/pondering calls on one model
# The travelling peddler (peddler.py) is parked: off until we decide how a stall of
# wares you choose yourself should work. Its code stays; True brings the old cart back.
PEDDLER = False


# Aaron's key store, outside this project folder. Can be a single file or a folder.
KEY_LOCATION = Path.home() / "Desktop" / "Python" / "API Keys"

_GROQ_KEY_RE = re.compile(r"gsk_[A-Za-z0-9]{20,}")


def _key_from_text(text, allow_bare=True):
    """Pull a Groq key out of a file's contents, whatever its layout.

    Handles: the bare key; GROQ_API_KEY=...; groq: ...; JSON; several keys
    for different services in one file (picks the Groq one).
    """
    match = _GROQ_KEY_RE.search(text)
    if match:
        return match.group(0)
    for line in text.splitlines():
        if "groq" in line.lower() and re.search(r"[=:]", line):
            value = re.split(r"[=:]", line, maxsplit=1)[1].strip().strip("\"',")
            if value:
                return value
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    if allow_bare and len(lines) == 1 and " " not in lines[0] and "=" not in lines[0]:
        return lines[0]  # file containing just a key
    return None


def _key_from_path(path, allow_bare=True):
    if path.is_file():
        try:
            return _key_from_text(path.read_text(encoding="utf-8", errors="ignore"), allow_bare)
        except OSError:
            return None
    if path.is_dir():
        files = sorted((p for p in path.rglob("*") if p.is_file() and p.stat().st_size < 100_000),
                       key=lambda p: ("groq" not in p.name.lower(), p.name.lower()))
        for f in files:  # files with "groq" in the name are tried first
            # A bare unlabelled key is only trusted from a file named like groq,
            # so another service's key is never sent to Groq by mistake.
            key = _key_from_path(f, allow_bare="groq" in f.name.lower())
            if key:
                return key
    return None


def find_api_key():
    key = os.environ.get("GROQ_API_KEY", "").strip()
    if key:
        return key
    candidates = []
    if os.environ.get("GROQ_KEY_FILE"):
        candidates.append(Path(os.environ["GROQ_KEY_FILE"]).expanduser())
    candidates.append(KEY_LOCATION)
    candidates.append(Path.home() / ".config" / "desk_companion" / "groq_key")
    for path in candidates:
        key = _key_from_path(path)
        if key:
            return key
    return None
