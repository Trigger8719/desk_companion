"""Works: long things it makes or finds out, over many sessions and days.

Reading a book, a doodle or a dance last a minute or two. A work lasts days: a story in
chapters, a poem drafted and then revised, an essay, a letter to Aaron (posted in the mailbox),
or a line of inquiry that follows one of its own questions from source to source. Each
session is a few minutes at its desk, the bench, the bookshelf or a quiet spot in the woods,
with its label on screen ("writing chapter 2 of 'The Moon's Pantry'"), and the piece grows in
creations/ as it goes. The Works page in Info shows what it's on, what it's thinking of
doing next and what it has finished.

Kinds (KINDS) and their stages:
  poem     plan, draft, revise
  story    plan (title, premise, 3-5 chapters), one stage per chapter, a closing
  essay    plan (2-3 parts), one stage per part, a conclusion
  letter   write it, post it (it walks to the mailbox; Aaron taps the mailbox to read it)
  thread   look something up, make notes on it, (look up the follow-up, notes...), write up

The stages with an AI call (plan, part, finish, notes, writeup) only move on when that call
comes back. Sessions in between, or when the day's allowance for works is spent (see
the pacer, pacer.py), are visible work with no call: mulling, crossing out, pinning notes.
'Look it up' fetches a Wikipedia article in code (feed.look_up): the model only ever names a
search phrase, it never touches the internet itself. Articles it fetches go in
library/wikipedia/ and are removed after FEED_KEEP_DAYS like the morning's books.

Ideas
-----
Works start from ideas (mind.s["ideas"]): questions it wondered about while reading, the
follow-ups a line of inquiry leaves, ideas in its routine thoughts, a thank-you or a
complaint to write to Aaron, a sequel. When the pool runs low it tops it up from its
passions, interests, dreams, findings and what it wondered today (top_up), so there is
always something it could get on with.

Drive: how works compete with lounging
--------------------------------------
Lounging (wandering, the pond, home, naps, idling, dancing...) is good for it, but on a
small farm it was 90% of the day. Drive (0..1) is how keen it is to get on with something:
it rises when the last hour or so has gone mostly on lounging and falls when it has been
busy. Each creature has its own balance (target): curious, cheerful or industrious ones like
to be busy a bit more than half the time, grumpy, sleepy ones a bit less. Drive multiplies
how attractive works are, so it settles into a rhythm of work and rest instead of either
winning outright.
"""

import random
import re
import time
from datetime import datetime

import art
import config
import views
from mind import LOUNGE_TIME, clamp

KINDS = {   # key: the activity it counts as; parts: (fewest, most); words: per part
    "poem":   {"key": "write", "skill": "writing", "parts": (1, 1), "words": (50, 180), "unit": "poem"},
    "story":  {"key": "write", "skill": "writing", "parts": (3, 5), "words": (200, 450), "unit": "chapter"},
    "essay":  {"key": "write", "skill": "writing", "parts": (2, 3), "words": (160, 360), "unit": "part"},
    "letter": {"key": "write", "skill": "writing", "parts": (1, 1), "words": (50, 160), "unit": "letter"},
    "thread": {"key": "inquire", "skill": "research", "parts": (2, 4), "words": (120, 280), "unit": "source"},
    "drawing":   {"key": "art", "skill": "art", "parts": (2, 3), "words": (0, 0), "unit": "drawing"},
    "painting":  {"key": "art", "skill": "art", "parts": (3, 4), "words": (0, 0), "unit": "painting"},
    "sculpture": {"key": "art", "skill": "art", "parts": (3, 4), "words": (0, 0), "unit": "sculpture"},
}
KEYS = {"write", "inquire", "art"}
APPEAL = {"write": 1.6, "inquire": 1.4, "art": 1.8}     # base pull of a session: writing is its main craft; inquiry's
                                            # look-ups and notes come thick and fast, so it needs less pull
ROLE = {"plan": "voice", "part": "voice", "revise": "voice", "finish": "voice", "notes": "deep", "writeup": "deep"}
CALLS = set(ROLE)                 # stages that need the model; "lookup", "post" and art's "layer" don't
ART = set(art.KINDS)
MAX_IDEAS = 14
MAX_ACTIVE = {"write": 2, "letter": 1, "inquire": 1, "art": 1}   # pieces on the go at once (letters apart): a story and a poem, say
SCULPTURES_KEPT = 6              # sculptures in the garden at once
SET_ASIDE_DAYS = 6                # untouched this many days: it puts the piece away unfinished
IDLE_SESSIONS = 4                 # sessions without getting anywhere before it leaves it for today
NEUTRAL = {"eat", "mailbox", "stash"}   # needs: count as neither busy nor lounging
QUIRK_BUSY = {"homebody": -0.04, "napper": -0.05, "pond_philosopher": -0.04, "artist": 0.03,
              "bookworm": 0.03, "tinkerer": 0.03, "scribbler": 0.04, "scholar": 0.04}


def works(mind):
    return mind.s.setdefault("works", [])


def ideas(mind):
    return mind.s.setdefault("ideas", [])


def active(mind):
    return [w for w in works(mind) if w["status"] == "active"]


def get(mind, wid):
    return next((w for w in works(mind) if w["id"] == wid), None)


def slot(kind):
    return "letter" if kind == "letter" else KINDS[kind]["key"]


# ---------- drive ----------
def target(mind):
    """The share of its time it likes to spend busy rather than lounging (0.31 to 0.53). Its other
    pastimes (farming, foraging, reading...) count as busy too, so with them it comes to about half."""
    t = mind.s["temperament"]
    v = (0.41 + 0.22 * (t["curiosity"] - 0.5) + 0.12 * (t["happiness"] - 0.5) - 0.16 * (t["grumpiness"] - 0.5)
         + 0.05 * (0.5 - t["silliness"]))
    v += sum(QUIRK_BUSY.get(q, 0) for q in mind.s["quirks"])
    return clamp(v, 0.31, 0.53)


def busy_share(mind):
    """How much of its recent time (mind.familiar fades over about an hour) went on doing
    things rather than lounging."""
    lounge = busy = 0.0
    for k, v in mind.s["familiar"].items():
        if k in LOUNGE_TIME:
            lounge += v
        elif k not in NEUTRAL:
            busy += v
    if lounge + busy < 5:
        return target(mind)
    return busy / (lounge + busy)


def drive(mind):
    return clamp(0.5 + 5 * (target(mind) - busy_share(mind)))


# ---------- ideas ----------
def _clean(text, n=120):
    text = re.sub(r"\s+", " ", str(text or "")).strip().strip('"')
    return "" if text.lower() in ("", "null", "none") else text[:n]


def add_idea(mind, kind, about, source, topic=None):
    kind = {"question": "thread", "research": "thread", "inquiry": "thread", "song": "poem",
            "tale": "story"}.get(str(kind).lower(), str(kind).lower())
    about = _clean(about)
    if kind not in KINDS or not about:
        return False
    pool = ideas(mind)
    seen = {i["about"].lower() for i in pool} | {w["idea"].lower() for w in works(mind)[-30:]}
    if about.lower() in seen:
        return False
    pool.append({"kind": kind, "about": about, "from": source, "topic": _clean(topic, 30) or None,
                 "t": time.time()})
    while len(pool) > MAX_IDEAS:                   # full: the oldest of the commonest kind goes
        common = max(KEYS, key=lambda k: sum(KINDS[i["kind"]]["key"] == k for i in pool))
        pool.remove(next(i for i in pool if KINDS[i["kind"]]["key"] == common))
    return True


def inclination(mind):
    """How much it fancies each kind of work, from its interests, skills and temperament."""
    t = mind.s["temperament"]
    write = 0.7 + 0.6 * mind.interest("writing") + 0.12 * mind.level("writing") + 0.3 * t["silliness"]
    return {"poem": write * (0.8 + 0.4 * t["happiness"]), "story": write * (0.7 + 0.5 * t["silliness"]),
            "essay": write * (0.5 + 0.5 * (1 - t["silliness"])), "letter": 0.4 + 0.4 * t["grumpiness"],
            **_art_lean(mind, t),
            "thread": 0.2 + 0.3 * (mind.interest("research") + mind.interest("reading")) + 0.08 * mind.level("research")
            + 0.8 * t["curiosity"]}


WRITING_IDEAS = {
    "poem": ["a poem about {s}", "an ode to {s}", "a poem {s} would write about you", "a sad little poem about {s}",
             "a poem complaining about {s}"],
    "story": ["a story about {s}", "a mystery involving {s}", "an adventure in which {s} goes missing",
              "a story told by {s}", "a tall tale about you and {s}"],
    "essay": ["an essay on {s}", "an essay on what everyone gets wrong about {s}", "an essay: in defence of {s}",
              "an essay on whether {s} matters"],
}
POOL_MIN = 2                      # ideas kept in hand for each kind of work (writing, inquiry)


def _art_lean(mind, t):
    a = 0.5 + 0.6 * mind.interest("art") + 0.1 * mind.level("art") + 0.3 * t["silliness"]
    return {"drawing": a, "painting": a * (0.8 + 0.4 * t["happiness"]), "sculpture": a * (0.6 + 0.4 * (1 - t["silliness"]))}


def top_up(mind, day):
    """Keep ideas in hand for both kinds of work, from what it's into and what's on its mind.
    (Reading and inquiry leave plenty of questions; writing needs its ideas topped up.)"""
    pool = ideas(mind)
    have = {k: sum(KINDS[i["kind"]]["key"] == k and i["kind"] != "letter" for i in pool) for k in KEYS}
    short = [k for k in KEYS if have[k] < POOL_MIN]
    stamp = f"{day}:{have['write']}:{have['inquire']}"
    if not short or mind.s.get("ideas_topped") == stamp:
        return
    mind.s["ideas_topped"] = stamp
    s = mind.s
    subjects = [k for k, _ in sorted(s["interests"].items(), key=lambda kv: -kv[1])
                if k not in ("farming", "foraging", "reading", "art", "building", "dancing", "food", "writing",
                             "research", "fishing", "cooking", "mining", "smithing", "alchemy", "exploring")]
    subjects = list(dict.fromkeys(s.get("passions", []) + subjects + [s.get("obsession") or ""]))
    subjects = [x for x in subjects if x][:8] or ["the pond", "turnips", "the weather"]
    wondered = [e["text"][9:] for e in s["today"] if e["text"].startswith("wondered: ")]
    lean = inclination(mind)
    for key in short:
        kinds = [k for k in lean if KINDS[k]["key"] == key and k != "letter"]
        if key == "write" and random.random() < 0.25:
            kinds.append("letter")
        for _ in range(6):
            if sum(KINDS[i["kind"]]["key"] == key for i in ideas(mind)) >= POOL_MIN + 1:
                break
            kind = random.choices(kinds, weights=[lean[k] for k in kinds])[0]
            subj = random.choice(subjects)
            if kind in ART:
                subs = art.subjects(mind)
                subj = random.choice(subs)[0] if subs else subj
                about = f"a {kind} of {subj}"
            elif kind == "thread":
                about = random.choice(wondered) if wondered and random.random() < 0.6 else \
                    random.choice([f"what is really going on with {subj}?", f"how does {subj} actually work?",
                                   f"where does {subj} come from?", f"is {subj} what everyone says it is?"])
            elif kind == "letter":
                about = random.choice([f"tell Aaron what you think about {subj}", "tell Aaron how things are on the farm",
                                       f"write to someone (or something) about {subj}"])
            elif kind == "story" and s["dreams"] and random.random() < 0.3:
                about = f"a story from your dream '{s['dreams'][-1].get('title', 'that dream')}'"
            elif kind == "essay" and s["knowledge"] and random.random() < 0.4:
                about = f"an essay on your finding: {random.choice(s['knowledge'][-5:])}"
            else:
                about = random.choice(WRITING_IDEAS[kind]).format(s=subj)
            add_idea(mind, kind, about, "musing", subj)


def pick_idea(mind, free_slots, world=None):
    """The idea it most fancies starting now, among the kinds it has room for. An art idea it
    hasn't the things for becomes another kind of art it can make (no canvas: it draws it)."""
    lean = inclination(mind)
    pool = [i for i in ideas(mind) if slot(i["kind"]) in free_slots]
    if world is not None:
        ok = []
        for i in pool:
            if i["kind"] in ART and not art.can_make(world, i["kind"], mind):
                alt = [k for k in art.KINDS if art.can_make(world, k, mind)]
                if not alt:
                    continue
                i["kind"] = max(alt, key=lambda k: lean[k])
                i["about"] = re.sub(r"^an? (drawing|painting|sculpture)", f"a {i['kind']}", i["about"])
            ok.append(i)
        pool = ok
    if not pool:
        return None
    def score(i):
        sc = lean[i["kind"]] * (1.4 if i["from"] in ("reading", "inquiry", "thought", "gift", "request") else 1)
        if i.get("topic") and mind.passion_in(i["topic"]):
            sc *= 1.6
        return sc * random.uniform(0.6, 1.4)
    return max(pool, key=score)


def free_slots(mind):
    on = [slot(w["kind"]) for w in active(mind)]
    return {k for k, n in MAX_ACTIVE.items() if on.count(k) < n}


# ---------- the works themselves ----------
def start(mind, idea, day):
    if idea in ideas(mind):
        ideas(mind).remove(idea)
    kind = idea["kind"]
    stages = {"poem": ["plan", "part", "finish"], "story": ["plan"], "essay": ["plan"],
              "letter": ["part", "post"], "thread": ["lookup", "notes"],
              "drawing": ["plan", "finish"], "painting": ["plan", "finish"], "sculpture": ["plan", "finish"]}[kind]
    w = {"id": f"w{int(time.time() * 1000) % 10 ** 10}{random.randint(0, 99)}", "kind": kind,
         "key": KINDS[kind]["key"], "title": idea["about"][:40], "idea": idea["about"], "topic": idea.get("topic"),
         "from": idea.get("from"), "status": "active", "stages": stages, "at": 0, "parts": [], "outline": [],
         "premise": "", "notes": [], "source": None, "query": idea["about"] if kind == "thread" else None,
         "lookups": 0, "started": day, "touched": day, "sessions": 0, "idle": 0, "to": None, "file": None}
    works(mind).append(w)
    return w


def stage(w):
    return w["stages"][w["at"]] if w["at"] < len(w["stages"]) else None


def label(w):
    st, kind, unit = stage(w), w["kind"], KINDS[w["kind"]]["unit"]
    n = sum(1 for s in w["stages"][:w["at"] + 1] if s == "part")
    if kind in ART:
        return {"plan": f"sketching out a {kind}", "finish": "standing back to look at it",
                "layer": {"drawing": "drawing", "painting": "painting",
                          "sculpture": f"shaping the {w.get('material') or 'clay'}"}[kind]}.get(st, f"working on a {kind}")
    return {"plan": f"planning a {kind}",
            "part": "writing a letter" + (f" to {w['to']}" if w.get("to") else "") if kind == "letter"
            else "drafting a poem" if kind == "poem" else f"writing {unit} {n}",
            "finish": "polishing the poem" if kind == "poem" else f"finishing the {kind}",
            "revise": "reading back its draft",
            "lookup": f"looking up {_clean(w['query'], 26)}", "notes": "making notes",
            "writeup": "writing up its findings", "post": "posting a letter"}.get(st, f"working on a {kind}")


def advance(w, day):
    w["at"] += 1
    w["idle"] = 0
    w["touched"] = day
    if w["at"] >= len(w["stages"]):
        w["status"] = "done"
        w["finished"] = day


def tidy(mind, day):
    """Each morning: put away what's been left too long, and forget old drafts' text."""
    try:
        today = datetime.fromisoformat(day).date()
    except ValueError:
        return
    for w in works(mind):
        w["idle"] = 0
        if w["status"] == "active":
            try:
                age = (today - datetime.fromisoformat(w["touched"]).date()).days
            except ValueError:
                age = 0
            if age > SET_ASIDE_DAYS:
                w["status"] = "set aside"
                mind.event(f"put my unfinished {w['kind']} '{w['title']}' away in a drawer")
        if w["status"] != "active":
            w["source"] = None
            for p in w["parts"][:-1]:
                p.pop("text", None)                 # it's in the file; keep the last for the Works page
    done = [w for w in works(mind) if w["status"] != "active"]
    for w in done[:-30]:
        works(mind).remove(w)


# ---------- what it hands the model ----------
def so_far(w, chars=4000):
    """The piece so far: the latest parts in full, as many as fit in `chars`, and one-line
    summaries of the earlier ones."""
    if not w["parts"]:
        return "nothing yet"
    out, room = [], chars
    for i in range(len(w["parts"]) - 1, -1, -1):
        p = w["parts"][i]
        text = p.get("text", "")
        if text and (room >= len(text) or i == len(w["parts"]) - 1):
            out.append(f"{i + 1}. (in full) {text[-room:] if room < len(text) else text}")
            room -= min(room, len(text))
        else:
            out.append(f"{i + 1}. {p.get('summary', '')}")
    return "\n".join(reversed(out))


def draft(w, chars=6000):
    """The whole draft for revising: every part it still has in full, trimmed evenly."""
    parts = [p for p in w["parts"] if p.get("text")]
    each = max(400, chars // max(1, len(parts)))
    return "\n\n".join(f"[{i + 1}] {p.get('text', '(lost)')[:each]}" for i, p in enumerate(w["parts"]))


def lessons(mind):
    notes = mind.s.get("craft_notes") or []
    return ("\nWhat you told yourself after reading back last week's work: " + " ".join(notes)) if notes else ""


def notes_text(w):
    return "\n".join(f"- ({n['source']}) {n['note']}" for n in w["notes"]) or "- none yet"


def words(mind, w):
    lo, hi = KINDS[w["kind"]]["words"]
    m = mind.mood
    mood = max(0.0, (m["happiness"] + m["curiosity"] + m["energy"]) / 3 - 0.4 * m["grumpiness"])
    skill = mind.level(KINDS[w["kind"]]["skill"])
    return int(clamp(lo + (hi - lo) * (0.35 * mood + 0.12 * skill + 0.3 * mind.interest(KINDS[w["kind"]]["skill"])),
                     lo, hi))


def skill_note(mind, w):
    lvl = mind.level(KINDS[w["kind"]]["skill"])
    return lvl, " (a beginner: keep it simple)" if lvl == 0 else " (getting good)" if lvl >= 3 else ""


PLAN = """{persona}

{self}

WRITING: PLAN. You're starting a {kind}. The idea: {idea}
Plan it your own way, in your manner: something only you would write.
Respond with ONLY a JSON object:
  "title": its title
  "topic": what it's about, 1-3 words
  "premise": what it's about, one or two sentences
  "outline": [{n} short lines, one per {unit}, in order]
  "thought": how you feel about starting it, one sentence"""

PART = """{persona}

{self}

WRITING: PART. You're writing your {kind} '{title}': {premise}
The plan: {outline}
So far:
{so_far}
Now write {which}. Your writing skill is level {skill}{skill_note}. HARD LIMIT: at most {words} words.
Respond with ONLY a JSON object:
  "text": the {unit} itself
  "summary": what happens or what it says, one sentence
  "thought": how it's going, one sentence"""

LETTER = """{persona}

{self}

WRITING: LETTER. You're writing a letter. What's prompting it: {idea}
Write to whoever it should go to: Aaron usually, but it could be the moon, the ducks, the crows,
the author of a book you read, your future self. You'll post it in the mailbox, where Aaron
will find it. Your writing skill is level {skill}{skill_note}. HARD LIMIT: at most {words} words.
Respond with ONLY a JSON object:
  "to": who it's to, a few words
  "title": what it's about, a few words
  "text": the letter itself, with a greeting and a sign-off
  "thought": how you feel about sending it, one sentence"""

FINISH = """{persona}

{self}

WRITING: FINISH. You've written your {kind} '{title}': {premise}
{so_far}
{ask} HARD LIMIT: at most {words} words.
Respond with ONLY a JSON object:
  "text": {field}
  "blurb": one sentence about it, for your shelf
  "thought": how you feel now it's done, one sentence
  "next_idea": {{"kind": "story", "poem", "essay", "letter" or "question", "about": one sentence}} for
               something it makes you want to write or find out next, or null
  "view": {{"topic": 1-3 words, "stance": what writing it has left you thinking, one sentence}} or null"""

REVISE = """{persona}

{self}

WRITING: REVISE. You've drafted your {kind} '{title}': {premise}
Read it back as an editor would, honestly and in your own way:
{draft}
Pick the {unit} that most needs work and rewrite it: keep what's good, fix what isn't.{done} Your writing
skill is level {skill}{skill_note}. HARD LIMIT: at most {words} words.
Respond with ONLY a JSON object:
  "part": the number of the {unit} you rewrote
  "text": the rewritten {unit}
  "note": what was wrong with it and what you changed, one sentence
  "thought": how you feel about the piece now, one sentence"""

FINISH_ASK = {"poem": ("Read your draft back and revise it into its final form.", "the finished poem"),
              "story": ("Write its ending: a last scene, an epilogue or a moral, in your way.", "the ending"),
              "essay": ("Write its conclusion: what you've argued, and what you really think.", "the conclusion")}

NOTES = """{persona}

{self}

INQUIRY: NOTES. You're following a question of your own: {question}
Your notes so far:
{notes}
You looked up '{query}' and found this:
--- SOURCE: {source} ---
{text}
--- END ---
Make notes your own way (you may misread things a little, or get distracted by odd bits).
Respond with ONLY a JSON object:
  "note": what you found that matters to your question, 1-3 sentences
  "answer_so_far": what you now think the answer is, one sentence
  "next": a search phrase (2-5 words) for what to look up next, or null if you have enough
  "wonder": a new question it raises, off to one side, or null
  "thought": your private reaction, one short sentence"""

WRITEUP = """{persona}

{self}

INQUIRY: WRITE-UP. You've been following a question of your own: {question}
Your notes:
{notes}
Write it up as a little paper, in your own manner: what you asked, what you found out, what you make
of it, and where you might be wrong. Your research skill is level {skill}{skill_note}.
HARD LIMIT: at most {words} words.
Respond with ONLY a JSON object:
  "title": its title
  "topic": what it's about, 1-3 words
  "content": the paper itself
  "finding": your conclusion, one sentence
  "follow_ups": [up to 2 new questions it leaves you with]
  "view": what you now think about it, as your own position, one sentence, or null
  "thought": how you feel about it, one sentence"""


def prompt(mind, w, persona, me, world=None):
    """(role, system prompt, max_tokens) for the work's current stage."""
    st, kind = stage(w), w["kind"]
    if kind != "thread":
        me += lessons(mind)
    if kind in ART:
        if st == "plan":
            return "voice", art.plan_prompt(mind, world, w, persona, me), 1600
        if st == "finish":
            return "voice", art.finish_prompt(w, persona, me), 600
        return None, None, 0
    unit = KINDS[kind]["unit"]
    lvl, note = skill_note(mind, w)
    n_words = words(mind, w)
    if st == "plan":
        lo, hi = KINDS[kind]["parts"]
        n = random.randint(lo, hi)
        return "voice", PLAN.format(persona=persona, self=me, kind=kind, idea=w["idea"], n=n, unit=unit), 700
    if st == "part" and kind == "letter":
        return "voice", LETTER.format(persona=persona, self=me, idea=w["idea"], skill=lvl, skill_note=note,
                                      words=n_words), 450 + n_words * 3
    if st == "part":
        i = len(w["parts"])
        which = "the poem, a first draft" if kind == "poem" else \
            f"{unit} {i + 1} of {len(w['outline']) or '?'}" + (f": {w['outline'][i]}" if i < len(w["outline"]) else "")
        return "voice", PART.format(persona=persona, self=me, kind=kind, title=w["title"], premise=w["premise"] or w["idea"],
                                    outline="; ".join(w["outline"]) or "(make it up as you go)", so_far=so_far(w),
                                    which=which, skill=lvl, skill_note=note, words=n_words, unit=unit), 450 + n_words * 3
    if st == "revise":
        return "voice", REVISE.format(persona=persona, self=me, kind=kind, title=w["title"], premise=w["premise"] or w["idea"],
                                      draft=draft(w), unit=unit, skill=lvl, skill_note=note,
                                      done=f" (You've already rewritten {unit} {w['revised'][-1]}.)" if w.get("revised") else "",
                                      words=n_words), 450 + n_words * 3
    if st == "finish":
        ask, field = FINISH_ASK[kind]
        n = n_words if kind == "poem" else min(n_words, 90)
        return "voice", FINISH.format(persona=persona, self=me, kind=kind, title=w["title"],
                                      premise=w["premise"] or w["idea"], so_far=so_far(w), ask=ask, field=field,
                                      words=n), 450 + n * 3
    if st == "notes":
        src = w["source"] or {}
        return "deep", NOTES.format(persona=persona, self=me, question=w["idea"], notes=notes_text(w),
                                     query=w["query"], source=src.get("title", "?"),
                                     text=src.get("text", "")[:config.LIBRARY_MAX_CHARS]), 900
    if st == "writeup":
        return "deep", WRITEUP.format(persona=persona, self=me, question=w["idea"], notes=notes_text(w),
                                      skill=lvl, skill_note=note, words=n_words), 900 + n_words * 3
    return None, None, 0


def apply(mind, w, r, day, world=None):
    """Take the model's answer for the current stage. Returns what to say about it, or None."""
    st, kind = stage(w), w["kind"]
    thought = _clean(r.get("thought"), 140)
    if kind in ART:
        return _apply_art(mind, w, r, day, world, st, thought)
    if st == "plan":
        w["title"] = _clean(r.get("title"), 50) or w["title"]
        w["topic"] = _clean(r.get("topic"), 30) or w["topic"]
        w["premise"] = _clean(r.get("premise"), 300)
        outline = [_clean(x, 100) for x in (r.get("outline") or []) if _clean(x)] if isinstance(r.get("outline"), list) else []
        lo, hi = KINDS[kind]["parts"]
        w["outline"] = outline[:hi] if len(outline) >= lo else outline + ["(it'll come to it)"] * (lo - len(outline))
        w["stages"] = w["stages"][:w["at"] + 1] + ["part"] * len(w["outline"]) * (kind != "poem") + w["stages"][w["at"] + 1:]
        if kind != "poem":
            passes = 0 if kind not in ("story", "essay") else 2 if len(w["outline"]) >= 4 else 1
            w["stages"] += ["revise"] * passes + ["finish"]       # an editor's read (two for a long story)
        mind.event(f"started a {kind}: '{w['title']}'" + (f" ({w['premise']})" if w["premise"] else ""), "plan")
        advance(w, day)
        return thought or f"A new {kind}. '{w['title']}'."
    if st == "part":
        text = str(r.get("text") or "").strip()
        if not text:
            return None
        if kind == "letter":
            w["to"] = _clean(r.get("to"), 40) or "Aaron"
            w["title"] = _clean(r.get("title"), 50) or w["title"]
        w["parts"].append({"text": text[:3000], "summary": _clean(r.get("summary"), 160)})
        mind.practice("writing", 1)
        advance(w, day)
        if kind == "letter":
            mind.event(f"wrote a letter to {w['to']} about {w['title']}")
        elif kind != "poem":
            mind.event(f"wrote {KINDS[kind]['unit']} {len(w['parts'])} of my {kind} '{w['title']}'")
        return thought
    if st == "revise":
        text = str(r.get("text") or "").strip()
        try:
            n = max(1, min(len(w["parts"]), int(r.get("part") or len(w["parts"]))))
        except (TypeError, ValueError):
            n = len(w["parts"])
        if text and w["parts"]:
            w["parts"][n - 1]["text"] = text[:3000]
            w["edit_note"] = _clean(r.get("note"), 200)
            w["revised"] = w.get("revised", []) + [n]
            mind.event(f"read back my {kind} '{w['title']}' and rewrote {KINDS[kind]['unit']} {n}"
                       + (f": {w['edit_note']}" if w.get("edit_note") else ""))
            mind.practice("writing", 1)
        advance(w, day)
        return thought
    if st == "finish":
        text = str(r.get("text") or "").strip()
        if text:
            if kind == "poem" and w["parts"]:
                w["parts"][-1] = {"text": text[:3000], "summary": "the finished poem"}
            else:
                w["parts"].append({"text": text[:1500], "summary": "the ending"})
        w["blurb"] = _clean(r.get("blurb"), 160)
        nxt = r.get("next_idea")
        if isinstance(nxt, dict):
            add_idea(mind, nxt.get("kind", ""), nxt.get("about"), "finished", w.get("topic"))
        views.from_answer(mind, r, f"writing my {kind} '{w['title']}'", w.get("topic"), day)
        advance(w, day)
        finished(mind, w)
        return thought or f"Finished! '{w['title']}'."
    if st == "notes":
        note = _clean(r.get("note"), 400)
        src = (w["source"] or {}).get("title", "?")
        w["notes"].append({"source": src, "note": note or "(couldn't make head or tail of it)"})
        w["answer"] = _clean(r.get("answer_so_far"), 200) or w.get("answer")
        w["source"] = None
        mind.practice("research", 1)
        wonder = r.get("wonder")
        if wonder:
            add_idea(mind, "thread", wonder, "inquiry", w.get("topic"))
        nxt = _clean(r.get("next"), 60)
        lo, hi = KINDS["thread"]["parts"]
        if nxt and len(w["notes"]) < hi or len(w["notes"]) < lo:
            w["query"] = nxt or w["idea"]
            w["stages"] += ["lookup", "notes"]
        else:
            w["stages"].append("writeup")
        mind.event(f"made notes on '{src}' for my question: {w['idea']}")
        advance(w, day)
        return thought
    if st == "writeup":
        content = str(r.get("content") or "").strip()
        if not content:
            return None
        w["title"] = _clean(r.get("title"), 50) or w["title"]
        w["topic"] = _clean(r.get("topic"), 30) or w["topic"]
        w["parts"].append({"text": content[:4000], "summary": "the write-up"})
        finding = _clean(r.get("finding"), 200)
        w["finding"] = finding
        if finding:
            mind.s["knowledge"] = (mind.s["knowledge"] + [finding])[-20:]
            views.notice(mind, finding, "my research")
        views.from_answer(mind, r, f"my inquiry '{w['title']}'" + (f", which found {finding}" if finding else ""),
                          w.get("topic") or w["idea"][:30], day)
        for q in (r.get("follow_ups") or [])[:2] if isinstance(r.get("follow_ups"), list) else []:
            add_idea(mind, "thread", q, "inquiry", w.get("topic"))
        mind.practice("research", 2)
        advance(w, day)
        finished(mind, w)
        return thought or f"I've worked it out. Mostly."
    return None


def _apply_art(mind, w, r, day, world, st, thought):
    kind = w["kind"]
    if st == "plan":
        got = art.shapes(r.get("shapes"), kind, art.palette(world, kind))
        if len(got) < 3:
            return None
        made_with = art.take_for(world, kind)
        if not made_with:
            return None                                # its last sheet went on something else
        mind.s["daily"][f"art_{kind}"] = mind.s["daily"].get(f"art_{kind}", 0) + 1
        w["shapes"], w["material"] = got, made_with
        w["title"] = _clean(r.get("title"), 50) or w["title"]
        w["topic"] = _clean(r.get("subject"), 40) or w["topic"]
        w["premise"] = _clean(r.get("capture"), 200)
        wish = _clean(r.get("wish"), 20).lower()
        if wish in art.PAINTS:
            mind.s["wish_colour"] = wish
        n = art.layers(len(got), kind)
        w["stages"] = w["stages"][:w["at"] + 1] + ["layer"] * n + w["stages"][w["at"] + 1:]
        if kind != "drawing":
            _place(world, w)
        mind.event(f"started a {kind} of {w['topic'] or w['idea']}: '{w['title']}'"
                   + (f" ({w['premise']})" if w["premise"] else ""), "plan")
        advance(w, day)
        return thought or f"A {kind} of {w['topic']}. Let's see."
    if st == "finish":
        w["title"] = _clean(r.get("title"), 50) or w["title"]
        w["blurb"] = _clean(r.get("caption"), 160)
        w["verdict"] = _clean(r.get("verdict"), 300)
        out = art.wear_out(world, kind, w.get("shapes") or [])
        for item in out:
            mind.event(f"used up my last {item}")
        nxt = r.get("next_idea")
        if isinstance(nxt, dict):
            add_idea(mind, nxt.get("kind", ""), nxt.get("about"), "finished", w.get("topic"))
        if kind == "painting":
            g = world.d.setdefault("gallery", [])
            g.append({"title": w["title"], "shapes": w["shapes"], "day": day})
            del g[:-2]                                 # the latest two hang in the house
        for d in world.d["decor"]:
            if d.get("work") == w["id"]:
                d["done"] = True
                d["title"] = w["title"][:40]
        advance(w, day)
        finished(mind, w)
        return w["verdict"] or thought or f"Finished! '{w['title']}'."
    return None


def _place(world, w):
    """A painting goes on its easel in the garden (it puts one up the first time); a sculpture
    gets a plinth of its own (the oldest of SCULPTURES_KEPT goes to make room)."""
    decor = world.d["decor"]
    if w["kind"] == "painting":
        easel = next((d for d in decor if d["kind"] == "art_easel"), None)
        if not easel and world.place_decor("art_easel", w["title"]):
            easel = decor[-1]
        if easel:
            easel.update(work=w["id"], shapes=w["shapes"], done=False, title=w["title"][:40])
        return
    old = [d for d in decor if d["kind"] == "sculpture"]
    if len(old) >= SCULPTURES_KEPT:
        decor.remove(old[0])
        world._walk = None
    if world.place_decor("sculpture", w["title"]):
        decor[-1].update(work=w["id"], shapes=w["shapes"], done=False)


def finished(mind, w):
    mind.add_interest({"write": "writing", "inquire": "research", "art": "art"}[w["key"]], 0.03)
    done = mind.s.setdefault("works_done", {})
    done[w["kind"]] = done.get(w["kind"], 0) + 1
    if w.get("topic"):
        mind.add_interest(w["topic"], 0.06)
    mind.practice(KINDS[w["kind"]]["skill"], 2)
    mind.nudge(happiness=0.1)
    what = f"finished my {w['kind']} '{w['title']}'" if w["kind"] != "thread" else \
        f"finished looking into '{w['idea']}'" + (f": {w['finding']}" if w.get("finding") else "")
    mind.event(what, "created")
    mind.s["creations"] = (mind.s["creations"] + [{"t": time.time(), "kind": w["kind"] if w["kind"] != "thread" else "inquiry",
                                                   "title": w["title"], "topic": w.get("topic") or "",
                                                   "file": w.get("file"), "placed": True}])[-100:]


# ---------- reading back its week (life._review_week, Friday afternoons) ----------
REVIEW = """{persona}

{self}

THE WEEK IN REVIEW. It's Friday afternoon. You sit down and read back everything you made and
found out this week, as a critic would: honestly, in your own manner, neither falsely modest nor
puffed up.
{pieces}
Views you changed your mind about this week: {changed}
{last}
Respond with ONLY a JSON object:
  "note": your critic's note on the week's work, 80-200 words
  "best": the title of the piece you're proudest of
  "weakest": the title of the one that worked least, or null
  "lessons": [1-3 short things to do differently or keep doing, in your own words]
  "next": [up to 2 {{"kind": "story", "poem", "essay", "letter" or "question", "about": one sentence}}]
  "thought": how you feel about the week, one sentence"""


def week_pieces(mind, since):
    return [w for w in works(mind) if w["status"] == "done" and (w.get("finished") or "") >= since]


def review_prompt(mind, persona, me, since):
    out = []
    for w in week_pieces(mind, since)[-10:]:
        what = w["kind"] if w["kind"] != "thread" else "inquiry"
        body = w.get("finding") or w.get("blurb") or ""
        text = next((p.get("text") for p in reversed(w["parts"]) if p.get("text")), "")
        out.append(f"- {what} '{w['title']}': {body} " + (f"\"{text[:280]}...\"" if text else ""))
    import views
    changed = [f"{v['topic']} (now: {v['stance']})" for v in views.views(mind)
               if v["history"] and v["history"][-1]["day"] >= since]
    last = mind.s.get("craft_notes")
    return REVIEW.format(persona=persona, self=me, pieces="\n".join(out) or "- nothing finished",
                         changed="; ".join(changed) or "none",
                         last=f"Last week you told yourself: {' '.join(last)}" if last else "")


def apply_review(mind, r, day):
    note = str(r.get("note") or "").strip()
    if not note:
        return None
    ls = [_clean(x, 120) for x in (r.get("lessons") or []) if _clean(x)] if isinstance(r.get("lessons"), list) else []
    if ls:
        mind.s["craft_notes"] = ls[:3]
    for i in (r.get("next") or [])[:2] if isinstance(r.get("next"), list) else []:
        if isinstance(i, dict):
            add_idea(mind, i.get("kind", ""), i.get("about"), "review")
    best = _clean(r.get("best"), 60)
    mind.s.setdefault("reviews", []).append({"day": day, "best": best, "lessons": ls[:3]})
    del mind.s["reviews"][:-8]
    mind.event(f"read back my week's work" + (f": proudest of '{best}'" if best else ""), "created")
    mind.practice("writing", 1)
    try:
        folder = config.CREATIONS_DIR / "reviews"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{day}_week_in_review.md").write_text(
            f"# The week in review, {day}\n\n{note}\n\n" + (f"Proudest of: {best}\n" if best else "")
            + (f"Worked least: {_clean(r.get('weakest'), 60)}\n" if _clean(r.get("weakest")) else "")
            + ("\nNext time:\n" + "\n".join(f"- {x}" for x in ls) + "\n" if ls else ""), encoding="utf-8")
    except OSError:
        pass
    return _clean(r.get("thought"), 140) or "Hm. Not bad, this week. Mostly."


# ---------- on disk ----------
def save(mind, w):
    """Write the piece as it stands to creations/ (writing/, letters/ or research/)."""
    folder = config.CREATIONS_DIR / {"letter": "letters", "thread": "research", "drawing": "art", "painting": "art",
                                     "sculpture": "art"}.get(w["kind"], "writing")
    folder.mkdir(parents=True, exist_ok=True)
    if not w.get("file"):
        safe = re.sub(r"[^a-z0-9]+", "_", w["title"].lower())[:30].strip("_") or "untitled"
        name = f"{datetime.now():%Y%m%d_%H%M}_{w['kind'] if w['kind'] != 'thread' else 'inquiry'}_{safe}.txt"
        w["file"] = str((folder / name).relative_to(config.CREATIONS_DIR))
    head = f"{w['title']}\n({w['kind'] if w['kind'] != 'thread' else 'inquiry'} by {mind.s['name']}, " \
           f"begun {w['started']}" + (f", finished {w['finished']}" if w.get("finished") else ", unfinished") + ")\n\n"
    if w["kind"] in ART:
        body = (f"Of: {w.get('topic') or w['idea']}\nTrying to capture: {w.get('premise', '')}\n"
                + (f"\nLabel: {w['blurb']}\n" if w.get("blurb") else "")
                + (f"What it thinks of it: {w['verdict']}\n" if w.get("verdict") else "")
                + f"\n(the picture: {w['file'][:-4]}.png)\n")
        art.save_png(config.CREATIONS_DIR / (w["file"][:-4] + ".png"), w)
    elif w["kind"] == "thread":
        body = f"Question: {w['idea']}\n\nNotes:\n{notes_text(w)}\n"
        if w["parts"]:
            body += f"\n{w['parts'][-1].get('text', '')}\n"
        if w.get("finding"):
            body += f"\nFinding: {w['finding']}\n"
    elif w["kind"] == "letter":
        body = f"To {w.get('to') or 'Aaron'}\n\n" + "\n\n".join(p.get("text", "") for p in w["parts"]) + "\n"
    else:
        body = (f"{w['premise']}\n\n" if w["premise"] else "") + "\n\n".join(
            (f"{i + 1}.\n" if w["kind"] != "poem" else "") + p.get("text", "(see earlier draft)")
            for i, p in enumerate(w["parts"])) + "\n"
    (config.CREATIONS_DIR / w["file"]).write_text(head + body, encoding="utf-8")


def excerpt(w, lines=4):
    if w["kind"] in ART:
        return [x for x in (w.get("blurb") or w.get("premise"), w.get("verdict")) if x][:lines]
    for p in reversed(w["parts"]):
        if p.get("text"):
            return [l for l in p["text"].splitlines() if l.strip()][:lines]
    if w["notes"]:
        return [w["notes"][-1]["note"]]
    return []
