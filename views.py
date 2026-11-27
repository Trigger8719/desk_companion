"""Views: what it has come to think, and why, and the quiet thinking that changes them.

Likes and dislikes are feelings: quick, and they fade. A view is a thought: a position on
something ("the moon is lonely on purpose"), with its reasons, how sure it is, and a history
of how it has changed. It holds up to MAX_VIEWS.

Where views come from
---------------------
Its own work: an inquiry's write-up, an essay or a story, a book it read, something Aaron said
to it. Each can leave "what you now think" (a candidate view). A candidate on something it
already has a view about is evidence for (or against) that view, waiting to be thought over.

Pondering (the "ponder" activity)
---------------------------------
Every so often it sits somewhere quiet (the bench, the pond, the woods, or stargazing at
night) and thinks properly about one view: the one with the most new evidence, or the one
it's least sure of, or, with none yet, something that's been on its mind. One deep call
(CONTEMPLATE) weighs the view against what has turned up since, and it holds it, grows
firmer, softens, changes its mind, or drops it. Its temperament colours how much: a grumpy
creature digs in, a curious one is readily moved. A changed mind is a notable moment (it
reflects on it) and often an idea: an essay to argue it, a letter, a question to look into.

What views do
-------------
Its most relevant views go into its prompts, so its thoughts, works and chat come from what it
believes. In chat it can disagree with Aaron, and a good argument can move it (CHAT's "view").
The Views page in Info lists them, and creations/views.md keeps its commonplace book.
"""

import random
import re
import time

import config
from mind import clamp

MAX_VIEWS = 12
PONDERS_PER_DAY = 8        # deep calls a day for pondering, at most
PONDER_GAP = 30 * 60       # seconds between ponderings that make a call
MAX_EVIDENCE = 6
SURE_WORDS = ((0.8, "quite sure"), (0.6, "fairly sure"), (0.4, "half sure"), (0.0, "not sure at all"))
STOP = {"the", "and", "that", "this", "with", "what", "about", "from", "they", "their", "there", "which",
        "have", "into", "when", "your", "just", "more", "than", "some", "very", "really", "thing", "things",
        "think", "would", "could", "should", "being", "were", "been", "only", "like", "does", "much"}


def views(mind):
    return mind.s.setdefault("views", [])


def get(mind, vid):
    return next((v for v in views(mind) if v["id"] == vid), None)


def _clean(text, n=200):
    text = re.sub(r"\s+", " ", str(text or "")).strip().strip('"')
    return "" if text.lower() in ("", "null", "none") else text[:n]


def words(text):
    return {w for w in re.findall(r"[a-z]{4,}", str(text).lower()) if w not in STOP}


def _match(mind, topic, stance=""):
    """The view this is about, if it has one: same topic, or mostly the same words."""
    t, ws = topic.lower(), words(topic) | words(stance)
    best, score = None, 0.0
    for v in views(mind):
        if v["topic"].lower() == t:
            return v
        vw = words(v["topic"])
        s = len(vw & ws) / max(1, len(vw))
        if s > score:
            best, score = v, s
    return best if score >= 0.6 else None


def sure_word(x):
    return next(w for lim, w in SURE_WORDS if x >= lim)


# ---------- forming and gathering ----------
def propose(mind, topic, stance, source, day, sure=0.4):
    """Something left it thinking this. A new view if it has nothing on the subject (and room,
    or a weaker one to let go of); otherwise evidence for the view it has, to ponder."""
    topic, stance = _clean(topic, 40).lower(), _clean(stance)
    if not topic or not stance:
        return None
    v = _match(mind, topic, stance)
    if v:
        add_evidence(v, f"{source}: {stance}")
        return v
    vs = views(mind)
    if len(vs) >= MAX_VIEWS:
        weakest = min(vs, key=lambda x: (x["sure"], x["last"]))
        if weakest["sure"] > sure + 0.1:
            return None                              # it has firmer things on its mind
        vs.remove(weakest)
        mind.event(f"stopped caring what I think about {weakest['topic']}")
    v = {"id": f"v{int(time.time() * 1000) % 10**9}{random.randint(10, 99)}", "topic": topic, "stance": stance,
         "why": _clean(source, 120), "sure": round(clamp(sure, 0.2, 0.7), 2), "formed": day, "last": day,
         "pondered": 0, "history": [], "evidence": [], "would_change": "", "t": time.time()}
    vs.append(v)
    mind.event(f"I've come to think: {stance}", "opinion")
    return v


def add_evidence(v, text):
    text = _clean(text, 220)
    if text and text not in v["evidence"]:
        v["evidence"] = (v["evidence"] + [text])[-MAX_EVIDENCE:]


def notice(mind, text, source):
    """Something it read, found or was told: evidence for any view it touches."""
    ws = words(text)
    if not ws:
        return
    for v in views(mind):
        vw = words(v["topic"])
        if vw and len(vw & ws) / len(vw) >= 0.5:
            add_evidence(v, f"{source}: {text}")


def from_answer(mind, r, source, topic, day):
    """A work's answer with a "view" field: a one-sentence view, or {"topic", "stance"}."""
    got = r.get("view")
    if isinstance(got, dict):
        topic, got = got.get("topic") or topic, got.get("stance")
    if isinstance(got, str) and topic:
        return propose(mind, topic, got, source, day)
    return None


def from_chat(mind, r, said, day):
    """CHAT's "view": a view it argued for, against or about with Aaron, and whether he moved it."""
    got = r.get("view")
    if not isinstance(got, dict):
        return
    topic, stance = _clean(got.get("topic"), 40).lower(), _clean(got.get("stance"))
    moved = str(got.get("moved") or "").lower()
    if not topic or not stance:
        return
    v = _match(mind, topic, stance)
    if not v:
        propose(mind, topic, stance, f"talking with Aaron (he said: {said[:80]})", day, sure=0.4)
        return
    if "change" in moved and stance != v["stance"]:
        v["history"] = (v["history"] + [{"day": day, "was": v["stance"], "now": stance}])[-6:]
        v["stance"], v["sure"] = stance, 0.45
        mind.s["minds_changed"] = mind.s.get("minds_changed", 0) + 1
        mind.event(f"Aaron changed my mind about {v['topic']}: {stance}", "changed mind")
    elif "firm" in moved or "not" in moved:
        v["sure"] = clamp(v["sure"] + 0.05, 0.1, 0.95)
        add_evidence(v, f"Aaron argued: {said[:120]} (I wasn't having it)")
    elif "soft" in moved or "little" in moved:
        v["sure"] = clamp(v["sure"] - 0.08, 0.1, 0.95)
        add_evidence(v, f"Aaron said: {said[:140]}")
    v["last"] = day
    save(mind)


# ---------- pondering ----------
def due(mind, day):
    d = mind.s["daily"]
    return d.get("ponders", 0) < PONDERS_PER_DAY and time.time() - mind.s.get("last_ponder", 0) >= PONDER_GAP


def pick(mind):
    """What to think about: the view with most new to weigh (or least sure, or longest left), or
    with no views yet, a subject on its mind. Returns (view or None, topic)."""
    vs = views(mind)
    if vs and (len(vs) >= 4 or random.random() < 0.75):
        def score(v):
            return len(v["evidence"]) * 1.0 + (1 - v["sure"]) * 0.8 + min(3.0, (time.time() - v.get("t", 0)) / 86400) * 0.3 \
                + random.random() * 0.6
        v = max(vs, key=score)
        return v, v["topic"]
    held = {v["topic"] for v in vs}
    s = mind.s
    pool = list(s.get("passions", [])) + [k for k, _ in sorted(s["interests"].items(), key=lambda kv: -kv[1])[:5]]
    if s.get("obsession"):
        pool.append(s["obsession"])
    pool += [r.get("title", "") for r in s["reading"].values() if r.get("takeaway")][-3:]
    pool = [p for p in pool if p and p.lower() not in held and p.lower() not in ("writing", "research", "art", "reading")]
    return None, (random.choice(pool) if pool else random.choice(["being small", "Aaron", "the weather", "time"]))


def material(mind, topic):
    """What it knows that bears on a subject: findings, reading, today's events."""
    ws = words(topic)
    s, out = mind.s, []
    for k in s["knowledge"][-12:]:
        if ws & words(k):
            out.append(f"your finding: {k}")
    for r in s["reading"].values():
        if r.get("takeaway") and ws & (words(r["takeaway"]) | words(r.get("title", ""))):
            out.append(f"from '{r['title']}': {r['takeaway']}")
    for e in s["today"][-20:]:
        if ws & words(e["text"]):
            out.append(f"today: {e['text']}")
    return out[-6:]


CONTEMPLATE = """{persona}

{self}

CONTEMPLATE. You sit quietly somewhere and think properly about {topic}.
{held}
Since you last thought about it:
{evidence}
Your other views: {others}
Think it through as yourself, honestly: your temperament decides how easily you're moved
({temper}). You may hold firm, grow surer, have doubts, change your mind, or decide you
don't really know. A view is a position with a reason, not a fact about yourself.
Respond with ONLY a JSON object:
  "verdict": "hold", "firmer", "softer", "revise" or "drop"
  "stance": your view now, one sentence in your own voice (new words if you revise)
  "why": your main reason, one sentence
  "would_change": what would change your mind, one sentence
  "thought": what goes through your head, one short sentence
  "say": something you'd say to Aaron about it, or ""
  "idea": {{"kind": "essay", "letter", "poem", "story" or "question", "about": one sentence}} if it makes
          you want to write it out, argue it or look into it, or null"""


def temper_words(mind):
    t = mind.s["temperament"]
    bits = []
    if t["grumpiness"] > 0.6:
        bits.append("stubborn: you dig in")
    if t["curiosity"] > 0.6:
        bits.append("open-minded: new things move you")
    if t["silliness"] > 0.6:
        bits.append("you make odd leaps")
    if t["curiosity"] < 0.35:
        bits.append("you don't like being unsettled")
    return "; ".join(bits) or "you're moved by good reasons, not by much else"


def prompt(mind, v, topic, persona, me):
    if v:
        held = (f"What you've thought so far: \"{v['stance']}\" ({sure_word(v['sure'])}; since {v['formed']}"
                + (f", changed {len(v['history'])} times" if v["history"] else "") + f"). Your reason: {v['why'] or '?'}"
                + (f" What would change your mind: {v['would_change']}" if v.get("would_change") else "")
                + "".join(f"\nOn {h['day']} you thought instead: \"{h['was']}\"" for h in v["history"]))
        ev = list(dict.fromkeys(v["evidence"] + material(mind, topic)))[-8:]
    else:
        held = "You haven't made up your mind about it yet: what do you actually think?"
        ev = material(mind, topic)
    others = "; ".join(f"{o['topic']}: {o['stance']}" for o in views(mind) if o is not v)[:500] or "none yet"
    return CONTEMPLATE.format(persona=persona, self=me, topic=topic, held=held,
                              evidence="\n".join("- " + e for e in ev) or "- (nothing new: just thinking)",
                              others=others, temper=temper_words(mind))


def apply(mind, v, topic, r, day):
    """Take the pondering. Returns what to say, or None."""
    s = mind.s
    s["daily"]["ponders"] = s["daily"].get("ponders", 0) + 1
    s["pondered"] = s.get("pondered", 0) + 1
    verdict = str(r.get("verdict") or "hold").lower()
    stance, why = _clean(r.get("stance")), _clean(r.get("why"), 160)
    thought = _clean(r.get("thought"), 140)
    t = s["temperament"]
    stubborn = clamp(0.5 + t["grumpiness"] - t["curiosity"], 0.2, 1.3)   # how hard it is to move
    if v is None or v not in views(mind):
        if not stance or verdict == "drop":
            mind.event(f"thought about {topic} for a while and couldn't decide what I think")
            return thought
        v = propose(mind, topic, stance, why or "thinking it over", day, sure=0.45)
        if not v:
            return thought
    else:
        v["pondered"] += 1
        if verdict == "firmer":
            v["sure"] = clamp(v["sure"] + 0.08 + 0.06 * stubborn, 0.1, 0.95)
        elif verdict == "softer":
            v["sure"] = clamp(v["sure"] - 0.16 / stubborn, 0.1, 0.95)
        elif verdict == "revise" and stance and stance != v["stance"]:
            if v["sure"] > 0.75 and stubborn > 1.0 and random.random() < 0.5:
                v["sure"] = clamp(v["sure"] - 0.15, 0.1, 0.95)      # shaken, but not about to admit it
                mind.event(f"had doubts about what I think of {v['topic']}, but I'm sticking with it")
            else:
                v["history"] = (v["history"] + [{"day": day, "was": v["stance"], "now": stance}])[-6:]
                v["stance"], v["sure"] = stance, 0.45
                s["minds_changed"] = s.get("minds_changed", 0) + 1
                mind.event(f"changed my mind about {v['topic']}: {stance}", "changed mind")
        elif verdict == "drop":
            views(mind).remove(v)
            mind.event(f"decided I don't really know what I think about {v['topic']}")
            v = None
        if v:
            v["why"] = why or v["why"]
            v["evidence"] = []
    if v:
        v["would_change"] = _clean(r.get("would_change"), 160) or v.get("would_change", "")
        v["last"], v["t"] = day, time.time()
    idea = r.get("idea")
    if isinstance(idea, dict):
        import works
        works.add_idea(mind, idea.get("kind", ""), idea.get("about"), "pondering", topic)
    mind.practice("research", 0.3)
    save(mind)
    return _clean(r.get("say"), 160) or thought


# ---------- describing them ----------
def line(mind, about="", n=3):
    """Its views for a prompt: the ones closest to `about`, else its firmest."""
    vs = views(mind)
    if not vs:
        return ""
    ws = words(about)
    ranked = sorted(vs, key=lambda v: -(len(ws & (words(v["topic"]) | words(v["stance"]))) * 2 + v["sure"]))
    return "Your views (yours: argue for them, change them only for good reasons): " + " ".join(
        f"On {v['topic']}: {v['stance']} ({sure_word(v['sure'])})." for v in ranked[:n])


def save(mind):
    """creations/views.md: its commonplace book of what it thinks, and how that changed."""
    try:
        config.CREATIONS_DIR.mkdir(parents=True, exist_ok=True)
        out = [f"# What {mind.s['name'] or 'it'} thinks\n"]
        for v in sorted(views(mind), key=lambda v: -v["sure"]):
            out.append(f"## {v['topic']}\n\n{v['stance']}  \n*{sure_word(v['sure'])}, since {v['formed']}*\n")
            if v["why"]:
                out.append(f"Because: {v['why']}\n")
            if v.get("would_change"):
                out.append(f"What would change its mind: {v['would_change']}\n")
            for h in v["history"]:
                out.append(f"- {h['day']}: used to think \"{h['was']}\"")
            out.append("")
        (config.CREATIONS_DIR / "views.md").write_text("\n".join(out), encoding="utf-8")
    except OSError:
        pass
