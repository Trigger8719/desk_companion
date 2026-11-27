"""New books for the shelf, fetched from Wikipedia each workday morning.

Each morning it adds:
  * FEED_NEW_PER_DAY surprise articles: today's featured article, something that
    happened on this day, and random articles (stubs, lists and disambiguation
    pages are skipped)
  * FEED_INTEREST_PER_DAY articles it asked for: the topic it wants to read
    about first, then its strongest interests

They are saved as ordinary books in library/wikipedia/ (tagged "new" or
"requested", plus the topic), so the shelf picks them up like any other book.
Books the feed added are removed after FEED_KEEP_DAYS, unless you move them out
of that folder. What it has fetched is remembered in data/feed.json so it
doesn't fetch the same article twice.

Wikipedia text is CC BY-SA; each file keeps a link to its source page.
No API key is needed. Run `python3 main.py --feed` to fetch today's books now.
"""

import json
import random
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date

import config

API = "https://en.wikipedia.org/w/api.php"
REST = "https://en.wikipedia.org/api/rest_v1"
HEADERS = {"User-Agent": "desk-companion/1.0 (hobby desk pet; reads a few articles a day)",
           "Accept": "application/json"}
MIN_CHARS = 900          # shorter articles are stubs: not worth a shelf spot
STOP_SECTIONS = {"see also", "references", "notes", "external links", "further reading",
                 "bibliography", "sources", "citations", "footnotes", "works cited"}
SKIP_TITLE = re.compile(r"^(list of|lists of|index of|outline of|timeline of)\b|\(disambiguation\)", re.I)
# Interests that are things it does rather than subjects; used only if it has no subjects.
ACTIVITY_WORDS = {"farming", "foraging", "exploring", "reading", "art", "building", "dancing", "writing", "research",
                  "home", "food", "the pond", "napping", "resting", "chatting"}


# ---------- Wikipedia ----------
def _get(url, params=None, tries=4):
    """GET JSON, backing off when Wikipedia says it's busy (429/503)."""
    if params:
        url += "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers=HEADERS)
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(req, timeout=config.REQUEST_TIMEOUT) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code not in (429, 503) or attempt == tries - 1:
                raise
            try:
                wait = float(e.headers.get("Retry-After") or 0)
            except ValueError:
                wait = 0
            time.sleep(min(60, max(wait, 5 * 2 ** attempt)))


def _article(title):
    """(title, plain text, url) for an article, or None if it's not worth reading."""
    d = _get(API, {"action": "query", "prop": "extracts|pageprops", "explaintext": 1, "redirects": 1,
                   "titles": title, "format": "json", "formatversion": 2})
    pages = d.get("query", {}).get("pages", [])
    if not pages or pages[0].get("missing"):
        return None
    p = pages[0]
    if "disambiguation" in p.get("pageprops", {}) or SKIP_TITLE.search(p["title"]):
        return None
    text = _tidy(p.get("extract") or "")
    if len(text) < MIN_CHARS:
        return None
    url = "https://en.wikipedia.org/wiki/" + urllib.parse.quote(p["title"].replace(" ", "_"))
    return p["title"], text, url


def _tidy(raw):
    """Plain extract -> short markdown: headings kept, reference sections dropped,
    cut at a paragraph end so the shelf's character limit isn't hit mid-sentence."""
    out, size = [], 0
    limit = config.LIBRARY_MAX_CHARS - 150
    for para in re.split(r"\n\s*\n|\n(?===)", raw):
        para = para.strip()
        if not para:
            continue
        h = re.match(r"^(=+)\s*(.*?)\s*=+$", para.splitlines()[0])
        if h:
            if h.group(2).lower() in STOP_SECTIONS:
                break
            rest = "\n".join(para.splitlines()[1:]).strip()
            para = "## " + h.group(2) + ("\n" + rest if rest else "")
        if size + len(para) > limit:
            if size < MIN_CHARS:                  # one huge opening paragraph: cut at a sentence
                cut = para[:limit - size]
                para = cut[:cut.rfind(". ") + 1] if ". " in cut else cut
                out.append(para)
            break
        out.append(para)
        size += len(para) + 2
    while out and out[-1].startswith("## ") and "\n" not in out[-1]:
        out.pop()                                 # don't end on an empty heading
    return "\n\n".join(out)


def _featured(day):
    d = _get(f"{REST}/feed/featured/{day:%Y/%m/%d}")
    titles = []
    if d.get("tfa", {}).get("title"):
        titles.append(("featured", d["tfa"]["title"]))
    events = d.get("onthisday", [])
    random.shuffle(events)
    for ev in events[:3]:
        for page in ev.get("pages", [])[:2]:
            titles.append(("on this day", page.get("title")))
    return titles


def _random_titles(n):
    """Random articles, keeping only ones long enough not to be stubs (one request)."""
    d = _get(API, {"action": "query", "generator": "random", "grnnamespace": 0, "grnlimit": n,
                   "prop": "info|pageprops", "format": "json", "formatversion": 2})
    pages = d.get("query", {}).get("pages", [])
    return [("random", p["title"]) for p in pages
            if p.get("length", 0) > 6000 and "disambiguation" not in p.get("pageprops", {})]


def _search(topic):
    d = _get(API, {"action": "query", "list": "search", "srsearch": topic, "srlimit": 8, "format": "json"})
    return [r["title"] for r in d.get("query", {}).get("search", [])]


# ---------- choosing ----------
def interest_topics(state, n):
    """What it would ask for: its reading wish first, then its strongest interests."""
    topics = []
    if state.get("want_to_read"):
        topics.append(state["want_to_read"])
    topics += [p for p in state.get("passions", []) if p not in topics]      # what it loves, first
    ranked = sorted(state.get("interests", {}).items(), key=lambda kv: -kv[1])
    subjects = [k for k, _ in ranked if k not in ACTIVITY_WORDS]
    activities = [k for k, _ in ranked if k in ACTIVITY_WORDS]
    for t in subjects + activities:
        if all(t.lower() not in x.lower() and x.lower() not in t.lower() for x in topics):
            topics.append(t)
    return topics[:max(n, 0) + 2]                 # a couple spare in case a search finds nothing new


def _slug(title):
    return re.sub(r"[^a-z0-9]+", "_", title.lower()).strip("_")[:60] or "article"


def _load_log():
    try:
        return json.loads(config.FEED_FILE.read_text())
    except (OSError, ValueError):
        return {"last_day": None, "books": {}}


def _save_log(log):
    config.FEED_FILE.parent.mkdir(parents=True, exist_ok=True)
    config.FEED_FILE.write_text(json.dumps(log, indent=1))


def _write(title, text, url, tags):
    config.FEED_DIR.mkdir(parents=True, exist_ok=True)
    path = config.FEED_DIR / f"{_slug(title)}.md"
    path.write_text(f"---\ntitle: {title}\ntags: {', '.join(tags)}\nsource: {url} (Wikipedia, CC BY-SA)\n---\n"
                    f"# {title}\n\n{text}\n", encoding="utf-8")
    return path


def clear_old(log, today):
    for title, rec in list(log["books"].items()):
        try:
            age = (today - date.fromisoformat(rec["day"])).days
        except (KeyError, ValueError):
            age = 0
        if age > config.FEED_KEEP_DAYS and rec.get("file"):
            path = config.BASE_DIR / rec["file"]
            if path.is_file() and path.parent == config.FEED_DIR:
                path.unlink()
            rec["file"] = None                     # still remembered, so it isn't fetched again


def deliver(state, today=None):
    """Fetch today's books. `state` is a copy of the mind's state. Returns a list of
    {"title", "why", "topic"}. Safe to call from a background thread."""
    today = today or date.today()
    log = _load_log()
    clear_old(log, today)
    seen = {t.lower() for t in log["books"]}
    seen |= {f.stem for f in config.LIBRARY_DIR.rglob("*.md")} | {f.stem for f in config.LIBRARY_DIR.rglob("*.txt")}
    got, errors = [], []

    def take(title, why, topic=None):
        if not title or title.lower() in seen or _slug(title) in seen:
            return False
        seen.add(title.lower())
        try:
            art = _article(title)
        except (OSError, ValueError) as e:
            errors.append(e)
            return False
        if not art:
            return False
        title, text, url = art
        tags = ["wikipedia", "requested" if why == "asked for" else "new"]
        if topic:
            tags.append(topic.lower())
        path = _write(title, text, url, tags)
        log["books"][title.lower()] = {"day": today.isoformat(), "why": why, "topic": topic,
                                       "file": path.relative_to(config.BASE_DIR).as_posix()}
        got.append({"title": title, "why": why, "topic": topic})
        time.sleep(0.3)                            # be polite to Wikipedia
        return True

    # Articles it asked for, from its interests.
    asked = 0
    for topic in interest_topics(state, config.FEED_INTEREST_PER_DAY):
        if asked >= config.FEED_INTEREST_PER_DAY:
            break
        try:
            results = _search(topic)
        except (OSError, ValueError) as e:
            errors.append(e)
            continue
        exact = re.sub(r"^(the|a|an)\s+", "", topic.strip(), flags=re.I)   # "the moon" -> Moon
        if any(take(t, "asked for", topic) for t in [exact] + results[:6]):
            asked += 1

    # Surprises: featured / on this day first, then random.
    new = 0
    candidates = []
    try:
        featured = _featured(today)
        candidates += featured[:1]
        candidates += random.sample(featured[1:], min(1, max(0, len(featured) - 1)))
    except (OSError, ValueError):
        pass                                       # the feed endpoint is down: random only
    for _ in range(4):
        try:
            candidates += _random_titles(20)
        except (OSError, ValueError) as e:
            errors.append(e)
        for why, title in candidates:
            if new >= config.FEED_NEW_PER_DAY:
                break
            if take(title, why):
                new += 1
        candidates = []
        if new >= config.FEED_NEW_PER_DAY:
            break

    if got or not errors:                          # nothing at all and errors: try again next wake
        log["last_day"] = today.isoformat()
    _save_log(log)
    if not got and errors:
        raise errors[-1]
    return got


def look_up(query, skip=(), today=None):
    """One article for a line of inquiry (works.py): search Wikipedia for the phrase the creature
    asked to look up and take the best article it hasn't fetched before (or, failing that, one
    it has, if the file is still there). The model only ever gives the phrase; fetching is done
    here, in code. Saved in library/wikipedia/ (tagged "research") and removed after
    FEED_KEEP_DAYS like the morning's books. `skip`: titles this inquiry has already used.
    Returns {"title", "text", "url"} or None.
    Safe to call from a background thread."""
    today = today or date.today()
    log = _load_log()
    clear_old(log, today)
    used = {t.lower() for t in skip}
    titles = [t for t in _search(query)[:6] if t.lower() not in used]
    for title in titles:
        rec = log["books"].get(title.lower())
        if rec and rec.get("file") and (config.BASE_DIR / rec["file"]).is_file():
            path = config.BASE_DIR / rec["file"]
            body = path.read_text(encoding="utf-8").split("---", 2)[-1]
            return {"title": title, "text": body[:config.LIBRARY_MAX_CHARS], "url": None}
        art = _article(title)
        if not art:
            continue
        title, text, url = art
        if title.lower() in used:                  # a redirect to one it's already read
            continue
        path = _write(title, text, url, ["wikipedia", "research", query.lower()[:30]])
        log["books"][title.lower()] = {"day": today.isoformat(), "why": "looked up", "topic": query,
                                       "file": path.relative_to(config.BASE_DIR).as_posix()}
        _save_log(log)
        return {"title": title, "text": text[:config.LIBRARY_MAX_CHARS], "url": url}
    _save_log(log)
    return None


def due(today):
    return config.FEED_ENABLED and _load_log().get("last_day") != today.isoformat()
