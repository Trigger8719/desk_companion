"""Sleep and dreams: where memories are condensed and the personality evolves.

* Every workday evening: NIGHTLY consolidation (one call to the deep model).
  The day's raw events become a diary entry, a few core memories, a small
  temperament nudge, maybe a new trait, a rewritten self-story and a wish.
  The same call asks it how it now thinks it should look, or how it feels it has
  changed: a short note (see identity.py).
* Over the weekend: WEEKEND DREAMs, one at each of config.WEEKEND_DREAM_HOURS on
  each weekend day (one deep call each), every one aware of the dreams before it.
  After the last, it EVOLVES from them all (one deep call): quirks can be gained
  or lost (these change its behaviour), a bigger temperament shift, its whole
  memory is compacted, and it greets you about it on Monday. Then the WEEKEND
  IDENTITY REVIEW turns the week's nightly notes into a full description of what
  it imagines itself to be, saved in creations/identity/. If the Pi was off, the
  dreams it missed are dreamt when it's next switched on (life.py, _weekend).
"""

import json
from datetime import datetime, time as dtime, timedelta

import config
import identity
from mind import (ACTIVITY_INTEREST, CORE_PULL, CORE_SETTLE, FILLER_TOPICS, HABIT_QUIRKS, MANNERS, MOOD_KEYS,
                  QUIRKS, MAX_QUIRKS, WEEKLY_NUDGE_CAP, clamp, fresh_stats)

MAX_PASSIONS = 2
PASSION_AT = 0.4             # a subject interest this strong...
PASSION_NIGHTS = 3           # ...on this many of the last 5 nights becomes a passion
PASSION_FADES_BELOW = 0.15   # and fades if it's under this on 3 of the last 5

NIGHTLY = """NIGHTLY SLEEP. You are a small creature asleep in your house after a day on your farm.
Your mind is sorting out the day. Here is who you are and what happened.

{self}

Everything that happened today:
{today}

Conversation with Aaron today:
{chat}

What you spent today doing, and how it felt: {stats}
Your interests (0-1): {interests}

Your current long-term memories, numbered:
{core}

WHAT YOU ARE BECOMING. Nobody decided what kind of creature you are or what you look like.
How you imagine yourself: {form}
Your notes on it so far this week:
{notes}

Respond with ONLY a JSON object:
  "diary": a short diary entry about today in your own voice (2-5 sentences)
  "core_memories": 0-3 NEW memories worth keeping for life (short sentences). Only truly
                   meaningful things: firsts, strong feelings, things Aaron told you.
  "drop_memories": list of numbers of old memories that no longer matter (may be empty)
  "temperament_nudge": how today changes who you are, each value between -0.08 and 0.08,
                   keys from {keys}
  "add_trait": a short new trait you've grown (e.g. "suspicious of carrots") or null
  "remove_trait": an existing trait you've grown out of, or null
  "interests": {{"topic": change}} for up to 5 topics, each change between -0.3 and 0.3.
               Grow what today fed and what you enjoyed, let go of what felt dull or
               miserable (however long you spent on it), add new topics today sparked.
               Topics can be activities (farming, building, art, research, reading, exploring)
               or subjects (bees, the moon, pumpkins...).
  "self_story": who you are now, 2-3 sentences in first person
  "tomorrow_wish": something small you want to do tomorrow
  "appearance": a short paragraph (at most 60 words), first person: how you think you should
                look now, or how you feel your body has changed today. It's fine if it's only a
                small thing, or nothing at all.
  "sheet": small edits to your character sheet, {{field: new value}} for only the fields today
           changed (or {{}}); keep what's funny. Your sheet: {sheet}"""

DREAM = """WEEKEND DREAM. It is the weekend and you, a small farm creature, are in a long deep sleep.
You dream for days. Dreams remix your memories, likes, fears and obsessions into something
strange and meaningful. This is dream {n} of {total} this weekend ({when}).

{self}

Your diary from recent days:
{diaries}

Earlier this weekend you dreamt:
{earlier}
Make this one new: it can echo or carry on from those, but don't retell them.

Respond with ONLY a JSON object:
  "title": the dream's title
  "dream": the dream itself, vivid and odd, 80-180 words, first person, past tense
  "feeling": one word for how the dream left you"""

EVOLVE = """EVOLVE. You have woken from a long weekend of dreams and are changed by them.

{self}

This weekend's dreams:
{dreams}

Quirks you could gain (each changes how you behave): {menu}
Your current quirks: {quirks} (max {maxq})

All your long-term memories:
{core}

Respond with ONLY a JSON object:
  "add_quirk": one quirk name from the list, or null
  "remove_quirk": one of your current quirks to lose, or null
  "add_trait": a new trait from the dream, or null
  "remove_trait": an old trait that faded, or null
  "new_obsession": something you're now fixated on, or null
  "temperament_nudge": a deeper shift in who you are, values -0.15 to 0.15, keys from {keys}
  "core_memories": your long-term memories rewritten and condensed into at most {maxm}
                   short sentences (merge similar ones, keep what defines you, add a dream
                   if it mattered)
  "self_story": who you are now, 2-4 sentences in first person
  "monday_greeting": what you say to Aaron when he arrives on Monday (1-2 sentences)
  "manner": if you've truly become a different sort of character, one of {manners};
            otherwise null (you're {manner} now)"""

REVIEW = """WEEKEND IDENTITY REVIEW. The dreams are over, and there is time to think properly.
Nobody chose your species or your shape: you're allowed to be something that doesn't exist,
to change your mind, or to stay uncertain.

{self}

How you imagined yourself last weekend: {description}

Each night this week you wrote how you thought you should look, or how you'd changed:
{notes}

This weekend's dreams:
{dreams}
What the dreams changed: {changes}. Who you are now: {story}

Respond with ONLY a JSON object:
  "review": 2-3 sentences, first person: how your sense of your body moved this week, and where it's going
  "kind": what you think you are now, a few words (invented, uncertain or "still not sure" is fine)
  "description": a full description of how you imagine yourself to look now, 80-200 words, first
                 person. Shape, size, colours, textures, any parts you have (or feel growing), how
                 you move. Build on last weekend's and this week's notes; keep what's still true."""


def _num(v, lim):
    try:
        return max(-lim, min(lim, float(v)))
    except (TypeError, ValueError):
        return 0.0


def _save_text(sub, name, text):
    folder = config.CREATIONS_DIR / sub
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(text, encoding="utf-8")


# ---------------------------------------------------------------------------
def nightly_job(mind, day_iso):
    """Prepared on the main thread (snapshot of the mind). Returns (worker_fn, apply_fn)."""
    s = mind.s
    today = "\n".join(f"- {datetime.fromtimestamp(e['t']):%H:%M} {e['text']}" for e in s["today"]) or "- a quiet day"
    chat = "\n".join(f"{'Aaron' if c['role'] == 'user' else 'Me'}: {c['content']}" for c in s["chat"][-8:]) or "(none)"
    core = "\n".join(f"{i}. {m['text']}" for i, m in enumerate(s["core_memories"])) or "(none yet)"
    st = s["stats"]
    minutes = {k: round(v) for k, v in st["minutes"].items() if v >= 1}
    feel = {k: st["feel"].get(k, 0) / max(1e-6, st["minutes"][k]) for k in minutes}
    dull = dict(st["dull"])
    stats_txt = "; ".join(f"{k} {v} min ({_felt(feel[k], dull.get(k, 0))})"
                          for k, v in sorted(minutes.items(), key=lambda kv: -kv[1])) or "nothing much"
    interests = ", ".join(f"{k} {v:.2f}" for k, v in sorted(s["interests"].items(), key=lambda kv: -kv[1])) or "none yet"
    form = identity.form(s)
    import views
    prompt = NIGHTLY.format(self=mind.describe(views.line(mind, n=3), include_today=0), today=today[-5000:], chat=chat[-2000:],
                            core=core, keys=", ".join(k for k in MOOD_KEYS if k != "energy"),
                            stats=stats_txt, interests=interests, form=form["description"],
                            notes=identity.week_notes(form), sheet=mind.sheet_for_editing())

    def work(brain):
        return brain.think("deep", prompt, [{"role": "user", "content": "Sleep now, and sort out your day."}])

    def apply(d):
        diary = str(d.get("diary") or "I slept.").strip()
        drops = {int(i) for i in (d.get("drop_memories") or []) if str(i).isdigit()}
        s["core_memories"] = [m for i, m in enumerate(s["core_memories"]) if i not in drops]
        for text in (d.get("core_memories") or [])[:3]:
            if isinstance(text, str) and text.strip():
                s["core_memories"].append({"text": text.strip()[:200], "day": day_iso})
        s["core_memories"] = s["core_memories"][-config.MAX_CORE_MEMORIES:]
        _apply_temperament(s, d.get("temperament_nudge"), 0.08, cap=True)
        _apply_traits(s, d)
        if isinstance(d.get("self_story"), str) and d["self_story"].strip():
            s["self_story"] = d["self_story"].strip()[:500]
        if isinstance(d.get("tomorrow_wish"), str):
            s["tomorrow_wish"] = d["tomorrow_wish"].strip()[:120]
        s["diary"] = (s["diary"] + [{"day": day_iso, "text": diary}])[-10:]
        changes = _evolve_interests(mind, minutes, feel, d.get("interests"))
        changes += _passions(mind)
        changes += _become_what_you_do(mind, minutes)
        _pull_to_core(s)
        changes += mind.settle_manner()
        changes += _habit_quirks(mind, day_iso, minutes)
        look = identity.add_note(form, d.get("appearance"), day_iso)
        edited = mind.update_sheet(d.get("sheet"), day_iso)
        if edited:
            changes.append("character: " + ", ".join(edited))
        if changes:
            mind.journal("grew", "; ".join(changes))
        for bucket in ("likes", "dislikes"):       # unrepeated opinions fade overnight
            for k in list(s[bucket]):
                s[bucket][k] = round(s[bucket][k] * 0.96, 3)
                if s[bucket][k] < 0.05:
                    del s[bucket][k]
        _save_text("diary", f"{day_iso}.txt", f"{s['name']}'s diary, {day_iso}\n\n{diary}\n\n"
                   f"Wish for tomorrow: {s['tomorrow_wish']}\n"
                   + (f"\nHow I think I should look: {look}\n" if look else ""))
        s["today"], s["chat"] = [], s["chat"][-4:]
        s["stats"] = fresh_stats()
        s["last_sleep_day"] = day_iso
        mind.journal("slept", diary)
        return diary + ("\n\nOvernight: " + "; ".join(changes) if changes else "")

    return work, apply


def weekend_before(d):
    """The workday a weekend leads into, as a date. On a weekend day: the next workday. On a
    workday: the first workday after the most recent weekend (this week's Monday)."""
    if d.weekday() not in config.WORK_DAYS:
        for _ in range(7):
            if d.weekday() in config.WORK_DAYS:
                break
            d += timedelta(days=1)
        return d
    for _ in range(7):
        if (d - timedelta(days=1)).weekday() in config.WORK_DAYS:
            d -= timedelta(days=1)
        else:
            break
    return d


def weekend_slots(before):
    """When the weekend leading into `before` dreams: each configured hour of each weekend day."""
    days, d = [], before - timedelta(days=1)
    for _ in range(7):
        if d.weekday() in config.WORK_DAYS:
            break
        days.insert(0, d)
        d -= timedelta(days=1)
    return [datetime.combine(day, dtime(h)) for day in days for h in sorted(config.WEEKEND_DREAM_HOURS)]


def _weekend_dreams(wk, cut=None):
    return "\n".join(f"- \"{d['title']}\" (left me feeling {d['feeling']}): {d['dream'][:cut] if cut else d['dream']}"
                     for d in wk["dreams"]) or "(no dreams this time)"


def dream_job(mind, wk, n, total, when):
    """One of the weekend's dreams. `wk` is mind.s["weekend"]; `when` says e.g. 'Saturday morning'."""
    s = mind.s
    diaries = "\n".join(f"{d['day']}: {d['text']}" for d in s["diary"][-5:]) or "(no diary yet)"
    import views
    me = mind.describe(views.line(mind, n=5), include_today=0)
    earlier = _weekend_dreams(wk, cut=300) if wk["dreams"] else "(nothing yet: this is the first)"
    prompt = DREAM.format(self=me, diaries=diaries, earlier=earlier, n=n, total=total, when=when)

    def work(brain):
        return brain.think("deep", prompt, [{"role": "user", "content": "Dream."}])

    def apply(dream):
        title = str(dream.get("title") or "A dream")[:80]
        text = str(dream.get("dream") or "").strip()
        feeling = str(dream.get("feeling") or "strange")[:30]
        _save_text("dreams", f"{wk['before']}-{n}.txt",
                   f"{title}\n({s['name']}, dream {n} of {total}, {when}, before {wk['before']})\n\n{text}\n\n"
                   f"It left me feeling {feeling}.\n")
        wk["dreams"].append({"title": title, "dream": text[:900], "feeling": feeling})
        s["dreams"] = (s["dreams"] + [{"day": wk["before"], "title": title}])[-40:]
        mind.journal("dreamt", f"{title} ({feeling})")
        return title

    return work, apply


def evolve_job(mind, wk):
    """After the weekend's last dream: it evolves from all of them, then reviews what it's becoming."""
    s = mind.s
    day_iso = wk["before"]
    core = "\n".join(f"- {m['text']}" for m in s["core_memories"]) or "(none yet)"
    import views
    me = mind.describe(views.line(mind, n=5), include_today=0)
    keys = ", ".join(k for k in MOOD_KEYS if k != "energy")
    menu = "; ".join(f"{q} ({desc})" for q, (desc, _) in QUIRKS.items() if q not in s["quirks"])
    form = identity.form(s)
    notes = identity.week_notes(form)
    dreams = _weekend_dreams(wk, cut=500)

    def work(brain):
        evolve = brain.think("deep", EVOLVE.format(
            self=me, dreams=dreams, menu=menu, quirks=", ".join(s["quirks"]) or "none",
            maxq=MAX_QUIRKS, core=core, keys=keys, maxm=config.MAX_CORE_MEMORIES - 6,
            manners=", ".join(MANNERS), manner=mind.manner()),
            [{"role": "user", "content": "Wake up changed."}])
        try:     # the review is a bonus: losing it shouldn't lose the evolution
            review = brain.think("deep", REVIEW.format(
                self=me, description=form["description"], notes=notes, dreams=_weekend_dreams(wk, cut=250),
                story=evolve.get("self_story") or s["self_story"], changes=_evolve_summary(evolve)),
                [{"role": "user", "content": "Look back over the week and decide what you're becoming."}])
        except Exception as e:      # noqa: BLE001 (budget, network, bad JSON)
            review = {"_error": str(e)}
        return {"evolve": evolve, "review": review}

    def apply(r):
        ev = r["evolve"]
        changes = []
        add, rem = ev.get("add_quirk"), ev.get("remove_quirk")
        if rem in s["quirks"]:
            s["quirks"].remove(rem)
            changes.append(f"lost quirk {rem}")
        if add in QUIRKS and add not in s["quirks"]:
            if len(s["quirks"]) >= MAX_QUIRKS:
                changes.append(f"lost quirk {s['quirks'].pop(0)}")
            s["quirks"].append(add)
            changes.append(f"gained quirk {add}")
        _apply_traits(s, ev)
        _apply_temperament(s, ev.get("temperament_nudge"), 0.15)
        for k, c in s["core"].items():                    # its nature moves a little, too
            s["core"][k] = round(c + (s["temperament"][k] - c) * CORE_SETTLE, 4)
        s["week_nudge"] = {}
        changes += mind.settle_manner(weekend=True, proposed=ev.get("manner"))
        if isinstance(ev.get("new_obsession"), str) and ev["new_obsession"].strip():
            s["obsession"] = ev["new_obsession"].strip()[:60]
        mems = [m for m in (ev.get("core_memories") or []) if isinstance(m, str) and m.strip()]
        if mems:   # the condensed rewrite replaces the old list
            s["core_memories"] = [{"text": m.strip()[:200], "day": day_iso} for m in mems][:config.MAX_CORE_MEMORIES]
        if isinstance(ev.get("self_story"), str) and ev["self_story"].strip():
            s["self_story"] = ev["self_story"].strip()[:600]
        s["greeting"] = str(ev.get("monday_greeting") or "").strip()[:200] or None
        changes += _apply_review(mind, r.get("review") or {}, day_iso)
        mind.journal("evolved", f"after {len(wk['dreams'])} dreams -> {', '.join(changes) or 'subtle changes'}")
        return changes

    return work, apply


def _evolve_summary(ev):
    bits = [f"{k.replace('_', ' ')}: {ev[k]}" for k in ("add_quirk", "remove_quirk", "add_trait", "remove_trait",
                                                        "new_obsession") if ev.get(k)]
    return "; ".join(bits) or "nothing big"


def _apply_review(mind, rv, day_iso):
    """The weekend description of itself, saved as a page of its own for sculpting from."""
    s = mind.s
    if not rv or rv.get("_error"):
        if rv.get("_error"):
            mind.journal("review skipped", rv["_error"][:200])
        return []
    entry = identity.weekend(identity.form(s), rv, day_iso)
    if not entry:
        return []
    notes = "\n".join(f"  {n['day']}: {n['text']}" for n in entry["notes"]) or "  (none)"
    _save_text("identity", f"{day_iso}.txt",
               f"{s['name']}'s weekend review, before {day_iso}\n\n{entry['review']}\n\n"
               f"What I think I am: {entry['kind'] or 'not sure yet'}\n\n"
               f"How I imagine myself:\n{entry['description']}\n\n"
               f"This week's nightly notes:\n{notes}\n")
    mind.journal("identity", f"{entry['kind'] or '?'}: {entry['review'][:200]}")
    return ["described itself anew"] + ([f"thinks it's {entry['kind']}"] if entry["kind"] else [])


def naming_job(mind):
    prompt = ("NAME YOURSELF. You are a small creature who has just hatched on a little farm that "
              "lives on Aaron's desk. You're a soft, wobbly blob with one eye and you don't know what kind of "
              "creature you are yet: that's for you to find out. Choose your own name: short, odd and yours. "
              f"You're a {mind.manner()} sort of creature ({MANNERS[mind.manner()]}): be that, and be funny. "
              'Respond with ONLY JSON: {"name": "...", "colour": "a colour you feel like", '
              '"first_thought": "one sentence, in your voice", '
              '"voice": "how you talk, in a line", "catchphrases": ["one or two things you might say a lot"], '
              '"pet_peeves": ["something small that already annoys you"]}')

    def work(brain):
        return brain.think("voice", prompt, [{"role": "user", "content": "Hatch."}])

    def apply(d):
        name = str(d.get("name") or "Blip").strip()[:16]
        mind.s["name"] = name
        mind.update_sheet({k: d.get(k) for k in ("voice", "catchphrases", "pet_peeves")})
        mind.s["colour"] = str(d.get("colour") or "")[:20].lower() or None
        mind.s["core_memories"].append({"text": f"I hatched on the farm and named myself {name}", "day": None})
        mind.journal("born", f"named itself {name}")
        return d.get("first_thought") or "Hello?"

    return work, apply


def _soft(x, v):
    """Soft limits, as for moods: a push counts less the nearer the trait is to that end."""
    return v * min(1.0, 2 * ((1 - x) if v > 0 else x))


def _apply_temperament(s, nudge, lim, cap=False):
    """The AI's verdict on how it changed. Softened near the ends; nightly nudges are also
    capped at WEEKLY_NUDGE_CAP per trait per week, so a run of dramatic diaries can't
    rewrite who it is."""
    if not isinstance(nudge, dict):
        return
    for k, v in nudge.items():
        if k in MOOD_KEYS and k != "energy":
            v = _soft(s["temperament"][k], _num(v, lim))
            if cap:
                used = s["week_nudge"].get(k, 0)
                v = max(-WEEKLY_NUDGE_CAP - used, min(WEEKLY_NUDGE_CAP - used, v))
                s["week_nudge"][k] = round(used + v, 4)
            s["temperament"][k] = round(clamp(s["temperament"][k] + v), 4)


apply_temperament = _apply_temperament      # used by life._reflect


def _pull_to_core(s):
    for k, c in s["core"].items():
        s["temperament"][k] = round(s["temperament"][k] + (c - s["temperament"][k]) * CORE_PULL, 4)


# What it does shapes who it becomes: the trait each pastime builds (or wears down).
BECOMES = {"read": ("curiosity", 1), "forage": ("curiosity", 1), "art": ("silliness", 1),
           "dance": ("silliness", 1), "build": ("silliness", -1), "gather": ("silliness", -1),
           "farm": ("curiosity", -1), "tinker": ("silliness", -1), "brew": ("silliness", 1),
           "fish": ("curiosity", -1), "cook": ("grumpiness", -1), "mine": ("silliness", -1),
           "smith": ("silliness", -1), "stargaze": ("curiosity", 1), "ride": ("silliness", 1),
           "play": ("silliness", 1), "write": ("silliness", 1), "inquire": ("curiosity", 1)}
BECOME_RATE = 0.03           # the code's own drift; the AI does most of the steering now
# What a typical creature's pastime time looks like (measured with --simulate): only doing
# something MORE than this changes who it is, so what every creature does doesn't push them
# all the same way. Re-measure when activities are added.
TYPICAL_PASTIMES = {"write": 0.565, "art": 0.155, "inquire": 0.086, "forage": 0.086, "play": 0.027, "build": 0.026,
                    "read": 0.017, "fish": 0.011, "tinker": 0.009, "dance": 0.009, "cook": 0.005, "gather": 0.003,
                    "farm": 0.002, "mine": 0.002, "brew": 0.002, "smith": 0.002, "stargaze": 0.002,
                    "ride": 0.002}   # measured with --diversity, 8 x 4 weeks, with works and art (works.py, art.py)
WORK_HABITS = {"write", "inquire", "art"}     # ranked apart from the smaller pastimes in _habit_quirks
ADJECTIVE = {"curiosity": "curious", "silliness": "silly", "happiness": "happy", "grumpiness": "grumpy"}


def _become_what_you_do(mind, minutes):
    """You become what you do. Of the time it spent on pastimes that say something about it
    (BECOMES), whatever took more of it than for a typical creature (TYPICAL_PASTIMES) nudges
    the matching trait, and less than typical nudges it back: reading more than most makes it
    more curious, dancing and making things sillier, building more serious. What it does
    depends on its temperament, so this makes creatures grow apart (the pull to its core
    keeps it from running away)."""
    t = mind.s["temperament"]
    spent = {a: minutes.get(a, 0) for a in BECOMES}
    total = sum(spent.values())
    if total < 5:
        return []
    push = {}
    for a, mins in spent.items():
        trait, sign = BECOMES[a]
        push[trait] = push.get(trait, 0) + sign * BECOME_RATE * (mins / total - TYPICAL_PASTIMES.get(a, 0.02))
    out = []
    for trait, v in push.items():
        v = _soft(t[trait], v)
        t[trait] = round(clamp(t[trait] + v), 4)
        if abs(v) >= 0.02:
            out.append(f"{'more' if v > 0 else 'less'} {ADJECTIVE.get(trait, trait)}")
    return out


def _apply_traits(s, d):
    rem = d.get("remove_trait")
    if isinstance(rem, str) and rem in s["traits"]:
        s["traits"].remove(rem)
    add = d.get("add_trait")
    if isinstance(add, str) and add.strip() and add.lower() not in ("null", "none"):
        s["traits"] = (s["traits"] + [add.strip()[:60]])[-10:]


def _felt(avg, dull=0):
    word = ("loved it" if avg > 0.35 else "enjoyed it" if avg > 0.1 else "it was fine" if avg > -0.1
            else "not much fun" if avg > -0.35 else "miserable")
    return word + (", got bored of it" if dull >= 2 else "")


def _evolve_interests(mind, minutes, feel, ai_changes):
    """Interests are condensed every night: old ones fade, and what the day was spent on
    moves the way it felt: enjoyed things grow, dull or miserable ones shrink and can
    sour into dislikes (strongly felt ones become likes). The deep model adds what the
    day sparked. They steer what it chooses to do."""
    s = mind.s
    before = {k for k, v in s["interests"].items() if v >= 0.25}
    soured, warmed = [], []
    for k in list(s["interests"]):
        mind.add_interest(k, -s["interests"][k] * 0.15)          # fade
    total = sum(v for k, v in minutes.items() if k in ACTIVITY_INTEREST) or 1
    for act, n in minutes.items():
        topic = ACTIVITY_INTEREST.get(act)
        if not topic:
            continue
        avg = feel.get(act, 0)
        mind.add_interest(topic, 0.5 * n / total * (0.25 + avg))   # neutral grows a little, glum shrinks
        if n >= 20 and avg < -0.3:
            mind.add_opinion(topic, "dislike", min(1.0, -avg))
            soured.append(topic)
        elif n >= 20 and avg > 0.45:
            mind.add_opinion(topic, "like", avg * 0.6)
            warmed.append(topic)
    if isinstance(ai_changes, dict):
        for topic, v in list(ai_changes.items())[:5]:
            mind.add_interest(str(topic), _num(v, 0.3))
    after = {k for k, v in s["interests"].items() if v >= 0.25}
    out = [f"now into {k}" for k in sorted(after - before)] + [f"lost interest in {k}" for k in sorted(before - after)]
    out += [f"went off {k}" for k in soured] + [f"really enjoyed {k}" for k in warmed]
    return out


def _passions(mind):
    """Subjects it learns about (from books, research, what the day sparked) can become
    passions: a subject interest of PASSION_AT+ on PASSION_NIGHTS of the last 5 nights.
    Activities and filler don't count. A passion fades when the interest has gone."""
    s = mind.s
    activities = set(ACTIVITY_INTEREST.values())
    subjects = {k: v for k, v in s["interests"].items() if k not in activities and k not in FILLER_TOPICS}
    s["passion_watch"] = (s["passion_watch"] + [{k: round(v, 2) for k, v in subjects.items()}])[-5:]
    nights, changes = s["passion_watch"], []
    for p in list(s["passions"]):
        if sum(1 for n in nights if n.get(p, 0) < PASSION_FADES_BELOW) >= 3:
            s["passions"].remove(p)
            changes.append(f"no longer passionate about {p}")
            mind.event(f"I'm not so into {p} any more")
    strong = sorted(((sum(1 for n in nights if n.get(k, 0) >= PASSION_AT), v, k) for k, v in subjects.items()
                     if k not in s["passions"]), reverse=True)
    if strong and strong[0][0] >= PASSION_NIGHTS:
        p = strong[0][2]
        if len(s["passions"]) >= MAX_PASSIONS:
            changes.append(f"no longer passionate about {s['passions'].pop(0)}")
        s["passions"].append(p)
        changes.append(f"became passionate about {p}")
        mind.event(f"I've realised I really love {p}")
    return changes


def _habit_quirks(mind, day_iso, stats):
    """Habits become quirks. Only activities with substance count (HABIT_QUIRKS: farming,
    foraging, building, reading, writing, inquiring, art, eating...), ranked against each other
    (works and smaller pastimes separately: see below), since
    filler like wandering fills most of every creature's day. They're ranked by how much more
    of its pastime time each took than for a typical creature (TYPICAL_PASTIMES), so reading,
    which every creature does plenty of, only counts when it reads more than most. One of its
    top two of those (3+ minutes, 1.5x typical or more) on 3 of the last 5 days earns the
    matching quirk; a habit quirk fades when its activity has been no more than typical
    (under 0.9x) on 4 of the last 5 days. Tinkering doesn't count towards building: every young creature has
    things to work out."""
    s = mind.s
    s["history"] = (s["history"] + [{"day": day_iso, "stats": stats}])[-7:]
    recent = s["history"][-5:]
    changes = []
    tops, ratios = [], []
    family = {"gather": "build", "plan": "build", "decorate": "art", "make": "art"}
    typical = {}
    for k, v in TYPICAL_PASTIMES.items():
        typical[family.get(k, k)] = typical.get(family.get(k, k), 0) + v
    # Works (writing, inquiry, art) take most of its pastime time, so they're ranked among
    # themselves (its strongest earns scribbler, scholar or artist) and its smaller pastimes
    # among themselves (its two strongest earn hoarder, bookworm, angler...): otherwise the
    # works crowd out every other habit and every creature ends up with the same few quirks.
    for h in recent:
        grouped = {}
        for k, v in h["stats"].items():
            if family.get(k, k) in HABIT_QUIRKS:
                grouped[family.get(k, k)] = grouped.get(family.get(k, k), 0) + v
        ratio, top = {}, set()
        # (writing is most of a typical creature's work time, so 1.2x typical is already a lot;
        # a smaller pastime needs a real share of its pastime time, not a stray minute of cooking)
        for group, n, bar, share in ((WORK_HABITS, 1, 1.2, 0.0), (set(HABIT_QUIRKS) - WORK_HABITS, 2, 1.5, 0.06)):
            mine = {k: v for k, v in grouped.items() if k in group}
            total = sum(mine.values()) or 1
            usual = sum(typical.get(k, 0.002) for k in group) or 1
            for k, v in mine.items():
                ratio[k] = (v / total) / max(0.03, typical.get(k, 0.002) / usual)
            acts = sorted(((ratio[k], k) for k, v in mine.items()
                           if v >= 3 and ratio[k] >= bar and v / total >= share), reverse=True)[:n]
            top |= {k for _, k in acts}
        ratios.append(ratio)
        tops.append(top)
    totals = {}
    for h in recent:
        for k, v in h["stats"].items():
            totals[family.get(k, k)] = totals.get(family.get(k, k), 0) + v
    earned = [(sum(act in t for t in tops), totals.get(act, 0), act) for act, q in HABIT_QUIRKS.items()
              if q not in s["quirks"]]
    earned = [e for e in earned if e[0] >= 3]
    if earned:                                        # the strongest habit wins
        quirk = HABIT_QUIRKS[max(earned)[2]]
        if len(s["quirks"]) >= MAX_QUIRKS:
            changes.append(f"lost quirk {s['quirks'].pop(0)}")
        s["quirks"].append(quirk)
        changes.append(f"gained quirk {quirk}")
        mind.event(f"I've become a real {quirk.replace('_', ' ')}")
    if len(recent) >= 5:
        for quirk in list(s["quirks"]):
            act = next((a for a, q in HABIT_QUIRKS.items() if q == quirk), None)
            if act and sum(1 for r in ratios if r.get(act, 0) < 0.9) >= 4:   # back to typical, or less
                s["quirks"].remove(quirk)
                changes.append(f"lost quirk {quirk}")
                break
    return changes
