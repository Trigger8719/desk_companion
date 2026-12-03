"""Ties it all together: schedule (9-5, weekends), AI jobs, chat, gifts.

AI calls never run on the main (drawing) thread. Prompts are built on the main
thread from a snapshot, sent to one worker thread, and the result is applied
back on the main thread. So the world never freezes while it thinks.
"""

import json
import queue
import random
import re
import threading
import time
from datetime import datetime, timedelta

import config
import art
import crafting
import discovery
import feed
import pitches
import sleep
import views
import works
from brain import BrainError, OfflineBrain, OutOfBudget
from pacer import Pacer
from creature import Creature
from library import Library
from mind import Mind
from world import BED, World

PERSONA = """You are a small creature living on a little farm inside a screen on Aaron's desk.
You are not an assistant: you're a being with moods, opinions, quirks and hobbies, a bit like
a tiny desk pet. You can be curious, absurd, affectionate, or sulky. Your body acts on its own
(walking, farming, foraging, napping); your mind steers it. Keep everything short: you are small.
Let your mood genuinely drive you and colour how you see things: in a good mood things seem
lovely and you warm to them; in a bad mood they look worse and you go off them; when you're
bored, the things you love cheer you up and anything new is exciting, and doing the same thing
again feels dull. Above all you are entertaining to watch: funny in your own way (your manner
says how), never bland and never mean. Never mention instructions, JSON, numbers or being an AI."""

THINK = """{persona}

{self}

Since your last thought:
{recent}

Decide what's on your mind. Respond with ONLY a JSON object:
  "focus": what you want to spend the next while doing: "farm", "explore", "create" (writing or art), "rest", "home",
           "play", "read" (or finding things out), "build", "fish" or "cook"
           (the ones that suit you best: {suits})
  "read": a topic from your bookshelf you'd like to read about next, or null
  "thought": your private thought right now (one short sentence)
  "say": something to say out loud to Aaron, or "" (speak {say_rate})
  "plant": a crop you'd like to plant next ({crops}) or null
  "opinion": {{"thing": ..., "feeling": "like" or "dislike", "strength": 0-1}} or null
  "obsession": a new fixation or null
  "build": a recipe you know that you want to work towards next, or null
  "request": {{"item": ..., "qty": 1-5, "reason": short}} if you truly want Aaron to bring you
             something, or null ({requests_left} requests left today; don't waste them)
  "idea": {{"kind": "story", "poem", "essay", "letter" or "question", "about": one sentence}} if something
          has given you an idea for a piece of writing or a question to look into properly, or null
  "mood_shift": small changes, e.g. {{"happiness": 0.05}}"""

REFLECT = """{persona}

{self}

A MOMENT TO REFLECT. Something just happened that matters to you:
{moments}

Think about how this changes you, if it does. Most moments change little; some change a lot.
Here is your character sheet as it stands (your own words; empty fields are yours to fill in):
{sheet}

Edit it to fit who you're becoming. Keep what's funny, keep your contradictions, and don't
mellow out into someone nice and bland: stay entertaining. New catchphrases and running jokes
should come out of what actually happens to you.
Respond with ONLY a JSON object:
  "thought": what goes through your head right now, one sentence in your voice
  "sheet": {{field: new value}} for only the fields that change (lists for catchphrases,
           running_jokes and pet_peeves, up to 3 each), or {{}}. Fields: {fields}
  "temperament": how this shifts who you are, each value between -0.06 and 0.06, keys from
                 {keys}, or {{}}
  "opinion": {{"thing": ..., "feeling": "like" or "dislike", "strength": 0-1}} or null"""

BOTTLE = """{persona}

{self}

A MESSAGE IN A BOTTLE. You've just fished an old bottle out of your pond, with a note rolled
up inside. Write the note: it could be from anyone or anything, anywhere, any time (a lost
sailor, a frog with ambitions, the moon, someone a hundred years ago). Make it funny, odd or
mysterious, at most 70 words. Then your reaction, in your own manner.
Respond with ONLY a JSON object:
  "from": who wrote it, a few words
  "note": the note itself (at most 70 words)
  "reaction": what you say about it, one sentence"""

CHAT = """{persona}

{self}

Aaron is talking to you.{note} Reply in character, 1-3 sentences.
You have your own mind. Answer from your personality, your manner, your likes and your views,
not to please him: if he says something you don't agree with, say so (in your own manner) and
why. He can win you round with a good reason or something new, not just by insisting.
Respond with ONLY a JSON object:
  "reply": what you say
  "mood_shift": how this made you feel, e.g. {{"happiness": 0.1}}
  "opinion": {{"thing": ..., "feeling": "like" or "dislike", "strength": 0-1}} or null
  "memory": anything worth remembering from this (facts about Aaron, feelings), or null
  "view": {{"topic": 1-3 words, "stance": your view, one sentence, "moved": "formed", "firmer",
           "not at all", "a little" or "changed"}} if this was about something you have (or now
           have) a view on, or null
  "focus": if this changes what you want to do next ("farm", "explore", "create", "rest", "home", "play", "read", "build") or null"""

RESEARCH = """{persona}

{self}

READING. You're curled up with a book from your shelf: {label}.{history}
Read it properly, in your own way, and react as yourself (you may misunderstand
things a little, find odd bits fascinating, or disagree).

--- BOOK ---
{text}
--- END ---

Respond with ONLY a JSON object:
  "takeaway": the one thing you'll remember from it, in your own words (one sentence)
  "thought": your private reaction (one short sentence)
  "say": something you'd blurt to Aaron about it, or ""
  "question": something it made you wonder, or null
  "opinion": {{"thing": a topic or idea from it, "feeling": "like" or "dislike", "strength": 0-1}} or null
  "view": {{"topic": 1-3 words, "stance": what it's made you think, one sentence}} or null
  "mood_shift": e.g. {{"curiosity": 0.05}}"""

FOCUSES = ("farm", "explore", "create", "rest", "home", "play", "read", "build", "fish", "cook")


class Job:
    def __init__(self, name, work, apply, on_error=None):
        self.name, self.work, self.apply, self.on_error = name, work, apply, on_error


class Life:
    def __init__(self, brain, clock, always_awake=False, threaded=True):
        self.brain, self.clock = brain, clock
        self.always_awake = always_awake
        self.world = World.load()
        self.mind = Mind.load()
        self.library = Library()
        self.body = Creature(self.world, self.mind, self.library)
        self.jobs, self.results = queue.Queue(), queue.Queue()
        self.busy = set()                 # names of jobs in flight
        self.status = ""                  # shown in the HUD ("dreaming...", "thinking...")
        self.toast = None                 # (text, until) for errors and notices
        self.next_think = time.time() + 15
        self.recent_events_seen = 0
        self.last_save = time.time()
        self.wake_pending = False
        self.latest_creation = None
        self.pacer = Pacer(self)          # each model's day, by job (pacer.py)
        if threaded:
            threading.Thread(target=self._worker, daemon=True).start()
        self._boot()

    # ---------- worker thread ----------
    def _worker(self):
        while True:
            self._run_job(self.jobs.get())

    def _run_job(self, job):
        try:
            result = job.work(self.brain)
            self.results.put((job, result, None))
        except Exception as e:    # BrainError or anything unexpected
            self.results.put((job, None, e))

    def run_jobs(self):
        """Without the worker thread (threaded=False, for the simulation): do waiting AI jobs now."""
        while not self.jobs.empty():
            self._run_job(self.jobs.get())

    def call(self, name, role, job, prompt, messages, apply, fail=None, status="", max_tokens=None, spare=False,
             wait=True):
        """A model call, booked with the pacer (pacer.py) under `job` and settled with what it
        really cost. Paced jobs ask first: False (nothing sent) if now's not the time."""
        max_tokens = max_tokens or config.MAX_TOKENS.get(role, 900)
        est = Pacer.estimate(prompt, max_tokens)
        if name in self.busy or not self.pacer.may(role, job, est):
            return False
        ticket = self.pacer.book(role, job, est)

        def work(brain):
            return brain.think(role, prompt, messages, wait=wait, max_tokens=max_tokens, spare=spare)

        def ok(r):
            Pacer.settle(ticket, r.get("_tokens") or est)
            apply(r)

        def bad(e):
            Pacer.settle(ticket, None)
            if fail:
                fail(e)
        if self.submit(Job(name, work, ok, bad), status):
            return True
        Pacer.settle(ticket, None)
        return False

    def submit(self, job, status=""):
        if job.name in self.busy:
            return False
        self.busy.add(job.name)
        if status:
            self.status = status
        self.jobs.put(job)
        return True

    def notice(self, text, secs=6):
        self.toast = (text, time.time() + secs)

    # ---------- schedule ----------
    def awake_time(self):
        return self.always_awake or self.clock.is_awake_time()

    def _boot(self):
        s = self.mind.s
        today = self.clock.now().date()
        # Owe a sleep from a day we were awake but never slept properly?
        if s["last_awake_day"] and s["last_sleep_day"] != s["last_awake_day"] and \
                (s["last_awake_day"] != today.isoformat() or not self.awake_time()):
            self._queue_nightly(s["last_awake_day"])
        if not s["name"]:
            work, apply = sleep.naming_job(self.mind)
            def done(first):
                self.body.say(first, "think")
                self.notice(f"{self.mind.s['name']} has hatched!")
            self.submit(Job("name", work, lambda d: done(apply(d)), self._hatch_failed), "hatching...")
        if self.awake_time():
            self.wake_pending = True
        else:
            self.body.go_to_bed()
            self.body.x, self.body.y = float(BED[0]), float(BED[1])
            self.body.pose = "sleep"

    def _hatch_failed(self, e):
        self.mind.s["name"] = None
        self.notice(f"couldn't hatch yet: {e}", 10)

    def _queue_nightly(self, day_iso):
        work, apply = sleep.nightly_job(self.mind, day_iso)
        def done(d):
            diary = apply(d)
            grew = diary.split("Overnight: ", 1)[1] if "Overnight: " in diary else ""
            self.notice("Slept and sorted out its memories." + (f" Overnight: {grew}" if grew else ""), 12)
            self.save()
        self.submit(Job("nightly", work, done), "sleeping: sorting out the day's memories...")

    def _wake_up(self):
        """First wake of a workday (or a fresh start during work hours)."""
        s = self.mind.s
        today = self.clock.now().date()
        if "nightly" in self.busy or "dream" in self.busy or "name" in self.busy:
            return  # wait for sleep/dream/naming to finish first
        if self._weekend():
            return  # it was off over the weekend: dream what it missed first
        last = s["last_awake_day"]
        self.wake_pending = False
        news = self.world.new_day(today)
        if last != today.isoformat():
            s["workdays_lived"] += 1
            self._lapse_requests(today)
        s["last_awake_day"] = today.isoformat()
        works.tidy(self.mind, today.isoformat())
        pitches.lapse(self.mind, today.isoformat())
        self.mind.s["mood"]["energy"] = max(self.mind.mood["energy"], 0.85)
        for n in news:
            self.mind.event(n)
            if "crow" in n:                               # a setback: it minds
                self.mind.nudge(happiness=-0.1, grumpiness=0.12)
                self.mind.s["notable"] = (self.mind.s.get("notable", []) + [n])[-5:]
        self.body.wake()
        self._fetch_books(today)
        greet = s.get("greeting") or (f"Morning! Today I want to {s['tomorrow_wish']}." if s.get("tomorrow_wish")
                                      else None)
        s["greeting"] = None
        if greet and s["name"]:
            self.body.say(greet)
        self.next_think = time.time() + 20
        self.save()

    def _fetch_books(self, today):
        """Morning delivery of new books (feed.py), on its own thread so a slow
        network never holds up the brain."""
        if isinstance(self.brain, OfflineBrain) or "feed" in self.busy or not feed.due(today):
            return
        state = json.loads(json.dumps(self.mind.s))     # a copy for the other thread

        def apply(got):
            if not got:
                return
            asked = [b["title"] for b in got if b["why"] == "asked for"]
            new = [b["title"] for b in got if b["why"] != "asked for"]
            if asked:
                self.mind.event("the books I wanted arrived: " + ", ".join(f"'{t}'" for t in asked), "read")
            if new:
                self.mind.event("new books turned up on the shelf: " + ", ".join(f"'{t}'" for t in new), "read")
            self.mind.add_interest("reading", 0.02)
            self.library._scanned = 0                     # look at the shelf again now
            self.notice(f"{len(got)} new books on the shelf: " + ", ".join(b["title"] for b in got), 10)

        def fail(e):
            print(f"library feed: {e}")                   # no internet today: try again next wake
        job = Job("feed", lambda brain: feed.deliver(state, today), apply, fail)
        self.busy.add(job.name)

        def run():
            try:
                self.results.put((job, job.work(None), None))
            except Exception as e:
                self.results.put((job, None, e))
        threading.Thread(target=run, daemon=True).start()

    DREAM_RETRY = 600            # seconds (of its clock) before trying a failed dream again
    DREAM_TRIES = 3              # then that dream is skipped

    def _weekend(self):
        """Weekend dreams (sleep.py): one in each slot as the weekend goes by, then the
        evolution after the last. If it was off, whatever it missed is dreamt now, one after
        another, before it wakes. True while dreams are owed or in progress."""
        s = self.mind.s
        if self.always_awake or not s["name"] or not s["last_awake_day"]:
            return False
        if self.busy & {"nightly", "dream", "name"}:
            return True
        now = self.clock.now()
        before = sleep.weekend_before(now.date())
        b_iso = before.isoformat()
        if s.get("last_dream_before") == b_iso or s["last_awake_day"] >= b_iso:
            return False                      # done, or it's been awake since that weekend
        wk = s.get("weekend")
        if not wk or wk.get("before") != b_iso:
            wk = s["weekend"] = {"before": b_iso, "dreams": [], "tries": 0, "retry_at": 0}
        if now.timestamp() < wk["retry_at"]:
            return True
        slots = sleep.weekend_slots(before)
        catching_up = now.date() >= before    # a workday: the weekend's over, dream the lot
        due = slots if catching_up else [t for t in slots if t <= now]
        done = len(wk["dreams"]) + wk.get("skipped", 0)

        def failed(e, what):
            wk["tries"] += 1
            wk["retry_at"] = now.timestamp() + self.DREAM_RETRY
            if wk["tries"] >= self.DREAM_TRIES:
                wk["tries"], wk["retry_at"] = 0, 0
                if what == "evolve":
                    s["last_dream_before"] = b_iso         # don't retry forever
                else:
                    wk["skipped"] = wk.get("skipped", 0) + 1
                self.notice(f"{what} interrupted: {e}", 10)

        if done < len(due):
            n, slot = done + 1, slots[done]
            part = "morning" if slot.hour < 12 else "afternoon" if slot.hour < 18 else "evening"
            work, apply = sleep.dream_job(self.mind, wk, n, len(slots), f"{slot:%A} {part}")

            def dreamt(r):
                wk["tries"] = 0
                self.notice(f"Dreamt \"{apply(r)}\"", 10)
                self.save()
            self.submit(Job("dream", work, dreamt, lambda e: failed(e, "dream")),
                        f"dreaming ({n} of {len(slots)})...")
            return True
        if done < len(slots):
            return False                      # mid-weekend: the next dream isn't due yet
        work, apply = sleep.evolve_job(self.mind, wk)

        def evolved(r):
            changes = apply(r)
            s["last_dream_before"] = b_iso
            self.notice("Woke from its dreams changed" + (f": {', '.join(changes)}" if changes else ""), 12)
            self.save()
        self.submit(Job("dream", work, evolved, lambda e: failed(e, "evolve")), "dreaming: changing...")
        return True

    def _go_to_bed(self):
        self.body.go_to_bed()
        s = self.mind.s
        today = self.clock.now().date().isoformat()
        if s["last_awake_day"] == today and s["last_sleep_day"] != today:
            self._queue_nightly(today)

    # ---------- per-frame ----------
    def update(self, dt):
        # 1. apply finished AI jobs
        while not self.results.empty():
            job, result, err = self.results.get()
            self.busy.discard(job.name)
            if not self.busy:
                self.status = ""
            if err:
                if job.on_error:
                    job.on_error(err)
                elif isinstance(err, OutOfBudget):
                    self.notice("brain is tired (daily AI budget used): running on instinct", 8)
                else:
                    self.notice(f"brain hiccup: {err}", 8)
            else:
                try:
                    job.apply(result)
                except Exception as e:
                    self.notice(f"couldn't make sense of that thought: {e}")

        # 2. schedule
        awake = self.awake_time()
        if awake and (self.body.asleep_for_night or self.wake_pending):
            self.wake_pending = True
            self._wake_up()
        elif not awake and not self.body.asleep_for_night:
            self._go_to_bed()
        elif not awake:
            self._weekend()

        # 3. time passes for mind and body
        dt_min = dt * self.clock.speed / 60
        self.mind.live(dt_min, self.world.weather, self.clock.now().hour,
                       busy=self.body.busy_working, asleep=self.body.asleep_for_night or self.body.pose == "sleep")
        self.body.update(dt, self.clock)

        # 4. occasional new things to find
        if awake and random.random() < dt / 600:
            self.world.spawn_forage(1)

        # 5. AI steering
        if awake and not self.body.asleep_for_night and self.mind.s["name"]:
            if time.time() >= self.next_think:
                self._think()
            if self.body.wants_note:
                self.body.wants_note = False
                self._bottle_note()
            if self.mind.s.get("notable") and self._reflect_due():
                self._reflect()
            if self.body.wants_read:
                book_id, self.body.wants_read = self.body.wants_read, None
                self._research(book_id)
            if self.body.wants_work:
                wid, self.body.wants_work = self.body.wants_work, None
                self._work(wid)
            if self.body.wants_ponder:
                want, self.body.wants_ponder = self.body.wants_ponder, None
                self._pitch() if want.get("pitch") else self._ponder(want)
        self.body.reads_left = self.mind.reads_per_day() - self.daily()["reads"]
        if awake and not self.body.asleep_for_night and self.mind.s["name"]:
            self._ask_for_project_parts()
            self._ask_for_art()
            self._review_week()

        if time.time() - self.last_save > self.SAVE_EVERY:
            self.save()

    def save(self):
        self.mind.save()
        self.world.save()
        self.last_save = time.time()

    def seconds_left_today(self):
        now = self.clock.now()
        end = now.replace(hour=config.SLEEP_HOUR, minute=0, second=0)
        return max(600, (end - now).total_seconds() / self.clock.speed)

    # ---------- AI jobs ----------
    def today(self):
        return self.clock.now().date().isoformat()

    def daily(self):
        return self.mind.daily(self.world.d.get("day") or self.today())

    def _self(self, compact=False, about="", n_views=3):
        world = self.world.describe(self.clock) + " " + self.library.describe()
        reads = sorted(self.mind.s["reading"].values(), key=lambda r: r.get("last", 0))[-3:]
        if reads:
            world += "\nThings you've learned from books: " + " ".join(
                f"('{r['title']}') {r['takeaway']}" for r in reads if r.get("takeaway"))
        if self.mind.s["knowledge"]:
            world += "\nYour own research findings: " + " ".join(self.mind.s["knowledge"][-3:])
        craft = crafting.describe(self.world, self.mind)
        if craft:
            world += "\n" + craft
        held = views.line(self.mind, about, n_views)
        if held:
            world += "\n" + held
        reqs = self.mind.open_requests()
        if reqs:
            world += "\nYou've asked Aaron for: " + ", ".join(f"{r['qty']} {r['item']}" for r in reqs) + "."
        return self.mind.describe(world, compact=compact)

    # ---------- asking Aaron for things ----------
    def request(self, item, qty=1, reason=""):
        item = str(item or "").lower().strip().strip(".")[:30]
        try:
            qty = max(1, min(5, int(qty)))
        except (TypeError, ValueError):
            qty = 1
        d = self.daily()
        if not item or d["requests"] >= config.MAX_REQUESTS_PER_DAY:
            return False
        if any(r["item"] == item for r in self.mind.open_requests()):
            return False
        reason = str(reason or "").strip()[:80]
        self.mind.s["requests"] = (self.mind.s["requests"] + [
            {"item": item, "qty": qty, "reason": reason, "day": self.today(), "status": "open"}])[-30:]
        d["requests"] += 1
        self.mind.event(f"asked Aaron for {qty} {item}" + (f" ({reason})" if reason else ""), "request")
        self.body.say(f"Aaron, could you bring me {qty} {item}?" + (f" {reason}" if reason else ""), "say")
        self.notice(f"{self.mind.s['name']} asks for {qty} {item}" + (f": {reason}" if reason else "")
                    + "  (tap Gift)", 10)
        return True

    def _ask_for_project_parts(self):
        proj = crafting.get(self.mind.s.get("project"))
        if not proj or random.random() > 0.01:       # don't nag every frame
            return
        for item, n in crafting.missing(proj, self.world).items():
            if not crafting.gatherable(item):
                self.request(item, n, f"It's for my {proj['name']}.")
                break

    def _ask_for_art(self):
        """Short of paper, pencils, canvas or paint for the art it wants to make: it asks Aaron
        (once a day at most), saying what it's for. Ignored, it makes do (art.py)."""
        d = self.daily()
        if d.get("art_asked") or random.random() > 0.01:
            return
        import works
        wanted = [i["kind"] for i in works.ideas(self.mind) if i["kind"] in art.KINDS]
        wanted += [w["kind"] for w in works.active(self.mind) if w["kind"] in art.KINDS]
        lean = works.inclination(self.mind)
        kinds = sorted({k for k in wanted if k != "sculpture"} or {"drawing", "painting"}, key=lambda k: -lean[k])
        if self.mind.interest("art") < 0.1 and not wanted:
            return
        want = art.shortfall(self.world, kinds, self.mind.s.get("wish_colour"))
        if not want:
            return
        item, why = want
        kind = "painting" if item == "canvas" or item.endswith(" paint") else "drawing"
        subj = next((i["about"] for i in works.ideas(self.mind) if i["kind"] == kind), None)
        reason = why + (f": {subj}" if subj else "")
        if self.request(item, 1 if item != "paper" else 5, reason[:80]):
            d["art_asked"] = 1
            if item in (f"{self.mind.s.get('wish_colour')} paint", f"{self.mind.s.get('wish_colour')} pencil"):
                self.mind.s["wish_colour"] = None

    def _lapse_requests(self, today):
        for r in self.mind.open_requests():
            try:
                age = (today - datetime.fromisoformat(r["day"]).date()).days
            except (TypeError, ValueError):
                age = 99
            if age > config.REQUEST_DAYS + 2:             # +2 for the weekend
                r["status"] = "lapsed"
                self.mind.nudge(happiness=-0.08, grumpiness=0.08)
                self.mind.event(f"Aaron never brought me the {r['item']} I asked for", "request")
                if random.random() < 0.5:
                    works.add_idea(self.mind, "letter", f"tell Aaron how you feel about never getting the {r['item']}",
                                   "request")
                proj = crafting.get(self.mind.s.get("project"))
                if proj and r["item"] in proj["materials"] and not (self.mind.s.get("project_work") or {}).get("laid"):
                    self.mind.s["project"] = None
                    self.mind.event(f"gave up on building a {proj['name']}")

    def _research(self, book_id):
        book = self.library.get(book_id)
        if not book or self.daily()["reads"] >= self.mind.reads_per_day():
            return
        self.daily()["reads"] += 1
        past = self.mind.s["reading"].get(book.id)
        history = (f" You've read it before; last time you took away: \"{past['takeaway']}\""
                   if past and past.get("takeaway") else "")
        if book.too_long:
            history += " (The book goes on, but you only got this far.)"
        prompt = RESEARCH.format(persona=PERSONA, self=self._self(), label=book.label(), history=history,
                                 text=book.text)

        def apply(d):
            self.mind.apply(d, max_shift=0.12)
            takeaway = str(d.get("takeaway") or "").strip()[:200]
            rec = self.mind.s["reading"].setdefault(book.id, {"title": book.title, "times": 0})
            rec.update(title=book.title, times=rec.get("times", 0) + 1, last=time.time(), tags=book.tags)
            if takeaway:
                rec["takeaway"] = takeaway
                views.notice(self.mind, takeaway, f"reading '{book.title}'")
            views.from_answer(self.mind, d, f"reading '{book.title}'", book.tags[0] if book.tags else book.title,
                              self.today())
            want = (self.mind.s.get("want_to_read") or "").lower()
            if want and any(want in t or t in want for t in book.tags + [book.title.lower()]):
                self.mind.s["want_to_read"] = None
            for t in book.tags[:3]:                       # it grows fond of what it studies
                if self.mind.likes(t) > -0.2:
                    self.mind.add_opinion(t, "like", 0.15)
                    self.mind.add_interest(t, 0.06)
            self.mind.add_interest("reading", 0.03)
            self.mind.practice("research", 2)
            idea = discovery.from_book(self.mind, book.tags + [book.title.lower()], self.world)
            if idea:
                self.body.say(idea, "say")
                self.body.emote_("!")
            self.mind.event(f"read '{book.title}'" + (f" and learned: {takeaway}" if takeaway else ""), "read")
            q = d.get("question")
            if isinstance(q, str) and q.strip() and q.lower() not in ("null", "none"):
                self.mind.event(f"wondered: {q.strip()[:120]}")
                works.add_idea(self.mind, "thread", q, "reading", book.tags[-1] if book.tags else None)
            say = str(d.get("say") or "").strip()
            thought = str(d.get("thought") or "").strip()
            if say:
                self.body.say(say, "say")
                self.mind.add_chat("assistant", say)
            elif thought:
                self.body.say(thought, "think")
            self.body.emote_("!")

        def fail(e):
            self.daily()["reads"] -= 1
            if e and not isinstance(e, OutOfBudget):
                self.notice(f"couldn't concentrate on the book: {e}")
        if not self.call("research", "quick", "read", prompt, [{"role": "user", "content": "What do you make of it?"}],
                         apply, fail, "reading..."):
            fail(None)                                    # not now: it just reads, no call

    def _think(self):
        self.next_think = time.time() + self.brain.think_interval(self.seconds_left_today(), keep=self.pacer.keep_quick())
        if self.recent_events_seen > len(self.mind.s["today"]):   # day was condensed by sleep
            self.recent_events_seen = 0
        events = self.mind.s["today"][self.recent_events_seen:]
        self.recent_events_seen = len(self.mind.s["today"])
        recent = "\n".join("- " + e["text"] for e in events[-8:]) or "- nothing much"
        m = self.mind
        rate = "rarely" if m.has("recluse") else "often" if m.has("chatterbox") else "now and then, when you really want to"
        left = config.MAX_REQUESTS_PER_DAY - self.daily()["requests"]
        from creature import FOCUS_MAP
        fit = {f: sum(m.fit(a) for a in FOCUS_MAP[f]) / len(FOCUS_MAP[f]) for f in FOCUSES if f in FOCUS_MAP}
        suits = ", ".join(sorted(fit, key=lambda f: -fit[f])[:2])
        prompt = THINK.format(persona=PERSONA, self=self._self(compact=True), recent=recent, say_rate=rate,
                              requests_left=left,
                              suits=suits,
                              crops=", ".join(sorted({k[:-6] for k in self.world.inventory if k.endswith(' seeds')}))
                              or "no seeds")

        def apply(d):
            self.mind.apply(d, max_shift=0.12)
            focus = d.get("focus")
            if isinstance(d.get("read"), str) and d["read"].strip().lower() not in ("", "null", "none"):
                self.mind.s["want_to_read"] = d["read"].strip()[:60]
            if focus in FOCUSES:
                self.body.focus, self.body.focus_until = focus, time.time() + 600
            if isinstance(d.get("plant"), str):
                self.body.want_plant = d["plant"].lower().strip()
            proj = crafting.get(d.get("build")) if isinstance(d.get("build"), str) else None
            if proj and not self.mind.s.get("project") and proj in crafting.known(self.mind) \
                    and self.world.count_made(proj["name"]) < proj["max"]:
                self.mind.s["project"], self.mind.s["project_work"] = proj["name"], None
                self.mind.event(f"decided to build a {proj['name']}", "plan")
            req = d.get("request")
            if isinstance(req, dict) and req.get("item"):
                self.request(req["item"], req.get("qty", 1), req.get("reason", ""))
            idea = d.get("idea")
            if isinstance(idea, dict):
                works.add_idea(self.mind, idea.get("kind", ""), idea.get("about"), "thought")
            say = str(d.get("say") or "").strip()
            thought = str(d.get("thought") or "").strip()
            if say:
                self.body.say(say, "say")
                self.mind.add_chat("assistant", say)
            elif thought:
                self.body.say(thought, "think")
            if thought:
                self.mind.journal("thought", thought)

        def fail(e):
            if not isinstance(e, OutOfBudget):
                self.notice(f"brain hiccup: {e}")
        self.call("think", "quick", "routine", prompt, [{"role": "user", "content": "What's on your mind?"}],
                  apply, fail, wait=False)

    def chat(self, text):
        m = self.mind
        note = ""
        quiet = (time.time() - m.s["last_interaction"]) / 60
        if self.body.pose in ("sleep",) or self.body.asleep_for_night:
            note = " You were asleep and he just woke you."
            m.nudge(grumpiness=0.15)
        elif quiet > config.LONELY_AFTER_MINUTES:
            note = f" He hasn't spoken to you for {quiet:.0f} minutes."
        m.s["last_interaction"] = time.time()
        m.nudge(happiness=0.03)
        m.add_chat("user", text)
        m.event(f"Aaron said: {text[:100]}")
        prompt = CHAT.format(persona=PERSONA, self=self._self(about=text, n_views=4), note=note)
        history = list(m.s["chat"])

        def apply(d):
            reply = str(d.get("reply") or "...").strip()
            self.mind.apply(d)
            views.from_chat(self.mind, d, text, self.today())
            self.mind.add_chat("assistant", reply)
            self.mind.event(f"I told Aaron: {reply[:100]}")
            if d.get("focus") in FOCUSES:
                self.body.focus, self.body.focus_until = d["focus"], time.time() + 600
            self.body.say(reply, "say")

        if not self.call("chat", "voice", "chat", prompt, history, apply, status="listening..."):
            self.notice("one thing at a time! (still answering)")
        self.body.emote_("?")

    SAVE_EVERY = 30                  # seconds (the simulation saves less often)

    # ---------- moments of reflection: the AI reshapes its character ----------
    REFLECT_GAP = 90 * 60            # seconds between reflections, at least
    REFLECTS_PER_DAY = 3

    def _reflect_due(self):
        if time.time() - getattr(self, "_reflect_tried", 0) < 60:     # the pacer said not yet: try again in a minute
            return False
        self._reflect_tried = time.time()
        return ("reflect" not in self.busy and time.time() - self.mind.s.get("last_reflect", 0) > self.REFLECT_GAP
                and self.daily().get("reflections", 0) < self.REFLECTS_PER_DAY)

    def _reflect(self):
        """After notable moments, the deep model reflects on how they change it: its character
        sheet and (within the weekly cap) its temperament. See mind.py, 'Its character'."""
        m = self.mind
        moments = "\n".join("- " + t for t in m.s["notable"][-3:])
        from mind import MOOD_KEYS, SHEET_FIELDS
        prompt = REFLECT.format(persona=PERSONA, self=self._self(), moments=moments, sheet=m.sheet_for_editing(),
                                fields=", ".join(SHEET_FIELDS), keys=", ".join(k for k in MOOD_KEYS if k != "energy"))

        def apply(r):
            changed = m.update_sheet(r.get("sheet"), self.clock.now().date().isoformat())
            sleep.apply_temperament(m.s, r.get("temperament"), 0.06, cap=True)
            m.apply({"opinion": r.get("opinion")})
            thought = str(r.get("thought") or "").strip()
            if thought:
                self.body.say(thought[:160], "think")
                m.journal("reflected", thought + (f" (changed: {', '.join(changed)})" if changed else ""))

        if self.call("reflect", "deep", "reflect", prompt, [{"role": "user", "content": "Reflect."}], apply):
            m.s["notable"], m.s["last_reflect"] = [], time.time()       # (not now: the moments wait)
            self.daily()["reflections"] = self.daily().get("reflections", 0) + 1
            m.s["reflections_total"] = m.s.get("reflections_total", 0) + 1

    def _bottle_note(self):
        """It fished up a message in a bottle: the AI writes what the note says."""
        m = self.mind
        prompt = BOTTLE.format(persona=PERSONA, self=self._self())

        def apply(r):
            who = str(r.get("from") or "someone").strip()[:60]
            note = str(r.get("note") or "").strip()
            if not note:
                return
            folder = config.CREATIONS_DIR / "bottles"
            folder.mkdir(parents=True, exist_ok=True)
            safe = "".join(c for c in who.lower() if c.isalnum() or c == " ").strip().replace(" ", "_")[:30] or "note"
            path = folder / f"{datetime.now():%Y%m%d_%H%M}_{safe}.txt"
            path.write_text(f"A message in a bottle, from {who}\n(fished out of the pond by {m.s['name']}, "
                            f"{datetime.now():%d %b %Y})\n\n{note}\n", encoding="utf-8")
            m.s["creations"] = (m.s["creations"] + [{"t": time.time(), "kind": "message in a bottle", "title": f"From {who}",
                                                     "topic": "", "file": str(path.relative_to(config.CREATIONS_DIR))}])[-100:]
            m.event(f"fished a message in a bottle out of the pond, from {who}: \"{note[:100]}\"", "bottle")
            m.nudge(curiosity=0.1, happiness=0.08)
            m.add_interest("fishing", 0.05)
            if r.get("reaction"):
                self.body.say(str(r["reaction"])[:160], "say")
            self.notice(f"{m.s['name']} found a message in a bottle (from {who})", 10)

        def fail(e):
            m.event("fished an old bottle out of the pond, but the note inside was too soggy to read")
        self.call("bottle", "voice", "bottle", prompt, [{"role": "user", "content": "Unroll the note."}], apply, fail,
                  "reading a soggy note...")

    # ---------- works: long pieces and lines of inquiry (works.py) ----------
    def _work(self, wid):
        m = self.mind
        w = works.get(m, wid)
        if not w or w["status"] != "active" or f"work:{wid}" in self.busy:
            return
        st, day = works.stage(w), self.today()
        if st == "post":
            letter = {"id": wid, "to": w.get("to") or "Aaron", "title": w["title"],
                      "text": (w["parts"][-1].get("text") if w["parts"] else "") or "", "day": day, "read": False}
            self.world.d.setdefault("outbox", []).append(letter)
            del self.world.d["outbox"][:-8]
            works.advance(w, day)
            works.finished(m, w)
            works.save(m, w)
            self.body.say(random.choice(["Posted. Aaron had better read it.", "There. It's in the mailbox.",
                                         f"A letter for {letter['to']}!"]), "say")
            self.body.emote_("♪")
            return
        if st == "lookup":
            return self._look_up(w)
        if st == "layer":                               # putting the next part of the picture down
            works.advance(w, day)
            works.save(m, w)
            return
        role, prompt, max_tokens = works.prompt(m, w, PERSONA, self._self(compact=st == "notes"), self.world)
        if not role:
            return

        def apply(r):
            if works.get(m, wid) is not w or works.stage(w) != st:
                return
            said = works.apply(m, w, r, self.today(), self.world)
            works.save(m, w)
            if said:
                self.body.say(said, "think")
            if w["status"] == "done":
                self.latest_creation = (w["kind"], w["title"], "\n\n".join(p.get("text", "") for p in w["parts"])[-600:])
                self.body.say(f"Finished my {w['kind'] if w['kind'] != 'thread' else 'inquiry'}! \"{w['title']}\"", "say")
                self.body.emote_("♪")

        def fail(e):
            if not isinstance(e, (OutOfBudget, BrainError)):
                self.notice(f"brain hiccup: {e}")
        # (when the pacer says not now, it's a session of mulling it over)
        self.call(f"work:{wid}", role, "works", prompt, [{"role": "user", "content": "Get on with it."}], apply, fail,
                  max_tokens=max_tokens, spare=True, wait=False)

    def _look_up(self, w):
        """Find a source for a line of inquiry: a Wikipedia article fetched in code (feed.look_up),
        on its own thread; offline, or with the feed off, a book from its own shelf."""
        m, wid, query = self.mind, w["id"], w["query"] or w["idea"]
        day = self.today()
        used = [n["source"] for n in w["notes"]]

        def found(src):
            if works.get(m, wid) is not w or works.stage(w) != "lookup":
                return
            if not src:
                w["query"] = w["idea"] if w["query"] != w["idea"] else None
                if not w["query"] or w["lookups"] >= 6:
                    w["stages"][w["at"]:] = ["writeup"] if w["notes"] else []
                    if not w["notes"]:
                        w["status"] = "set aside"
                        m.event(f"couldn't find anything about '{w['idea']}', so I gave up on it")
                return
            w["lookups"] += 1
            w["source"] = src
            works.advance(w, day)
            m.event(f"looked up '{query}' and found '{src['title']}'", "read")
            self.body.say(random.choice([f"'{src['title']}'. Promising.", "Aha. A source.", "Let's see, then."]), "think")

        if isinstance(self.brain, OfflineBrain) or not config.FEED_ENABLED:
            words = [x for x in re.findall(r"[a-z]{4,}", query.lower())]
            books = [b for b in self.library.books() if b.title not in used]
            def match(b):
                text = " ".join(b.tags + [b.title.lower()])
                return sum(x in text for x in words) + random.random() * 0.5
            best = max(books, key=match, default=None)
            found({"title": best.title, "text": best.text, "url": None} if best else None)
            return
        if "feed" in self.busy:
            return
        job = Job("feed", lambda brain: feed.look_up(query, used), found, lambda e: print(f"look-up: {e}"))
        self.busy.add(job.name)

        def run():
            try:
                self.results.put((job, job.work(None), None))
            except Exception as e:
                self.results.put((job, None, e))
        threading.Thread(target=run, daemon=True).start()

    # ---------- views and pitches (views.py, pitches.py) ----------
    def _deep_call(self, name, prompt, max_tokens, apply_r):
        """A deep call from pondering's share (pacer.py). False if now's not the time."""
        def fail(e):
            if not isinstance(e, (OutOfBudget, BrainError)):
                self.notice(f"brain hiccup: {e}")
        return self.call(name, "deep", "ponder", prompt, [{"role": "user", "content": "Take your time."}], apply_r,
                         fail, max_tokens=max_tokens, spare=True, wait=False)

    def _review_week(self):
        """Friday afternoons: it reads back the week's finished works as a critic (works.REVIEW),
        and what it tells itself goes into its writing prompts next week."""
        now, m = self.clock.now(), self.mind
        if now.weekday() != 4 or now.hour < 15 or "review" in self.busy:
            return
        year, week, _ = now.date().isocalendar()
        key = f"{year}-{week}"
        if m.s.get("reviewed_week") == key or time.time() - getattr(self, "_review_tried", 0) < 600:
            return
        self._review_tried = time.time()
        since = (now.date() - timedelta(days=now.weekday())).isoformat()
        if len(works.week_pieces(m, since)) < 2:
            m.s["reviewed_week"] = key                    # not enough to read back this week
            return
        prompt = works.review_prompt(m, PERSONA, self._self(compact=True), since)

        def apply(r):
            said = works.apply_review(m, r, self.today())
            if said:
                self.body.say(said, "think")
        if self._deep_call("review", prompt, 1200, apply):
            m.s["reviewed_week"] = key

    def _ponder(self, want):
        m, day = self.mind, self.today()
        if not views.due(m, day):
            return
        v = views.get(m, want.get("view")) if want.get("view") else None
        topic = v["topic"] if v else want.get("topic") or "being small"
        prompt = views.prompt(m, v, topic, PERSONA, self._self(compact=True, about=topic, n_views=0))

        def apply(r):
            said = views.apply(m, v, topic, r, self.today())
            if said:
                self.body.say(said, "say" if r.get("say") else "think")
        if self._deep_call("ponder", prompt, 700, apply):
            m.s["last_ponder"] = time.time()

    def _pitch(self):
        m, day = self.mind, self.today()
        if not pitches.due(m, self.world, day):
            return
        prompt = pitches.prompt(m, self.world, PERSONA, self._self(compact=True))

        def apply(r):
            p, letter = pitches.apply(m, self.world, r, self.today())
            if not p:
                return
            self.world.d.setdefault("outbox", []).append(letter)
            del self.world.d["outbox"][:-8]
            self.body.say(random.choice([f"I've designed a {p['name']}! I'll ask Aaron.", "A design! A real one!",
                                         f"A {p['name']}. Nobody's ever built one. I'll write to Aaron."]), "say")
            self.body.emote_("!")
        if not self._deep_call("pitch", prompt, 1600, apply):
            return
        m.s["daily"]["pitch_tried"] = True

    def answer_pitch(self, pid, ans):
        """Aaron's answer to a pitch letter: "approve", "later" or "no"."""
        p = pitches.get(self.mind, pid)
        if not p:
            return
        self.mind.s["last_interaction"] = time.time()
        said = pitches.answer(self.mind, p, ans, self.today())
        if said:
            self.body.say(said, "say")
            self.body.emote_("♪" if ans == "approve" else "?" if ans == "later" else "…")

    def read_letter(self, letter):
        """Aaron opened a letter it posted."""
        if letter.get("read"):
            return
        letter["read"] = True
        self.mind.s["last_interaction"] = time.time()
        self.mind.nudge(happiness=0.08, grumpiness=-0.04)
        self.mind.event(f"Aaron read my letter '{letter['title']}'", "gift")

    # ---------- things Aaron can do ----------
    def pat(self):
        m = self.mind
        m.s["last_interaction"] = time.time()
        if self.body.pose == "sleep":
            m.nudge(grumpiness=0.1)
            self.body.say("Mmmf. Sleeping.", "say", 3)
            return
        if m.mood["grumpiness"] > 0.6:
            m.nudge(grumpiness=-0.04)
            self.body.say(random.choice(["Hmph.", "Not now.", "...fine."]), "say", 3)
        else:
            m.nudge(happiness=0.05, grumpiness=-0.03)
            self.body.emote_("♥")
        if random.random() < 0.3:
            m.event("Aaron gave me a pat")

    GIFTS = ["shiny pebble", "strawberry seeds", "pumpkin seeds", "blueberry seeds", "a tiny hat",
             "a marble", "string", "a ribbon", "sunflower seeds", "a seashell", "glass jar",
             "paper", "canvas", "pencil", "green paint", "white paint", "orange paint", "purple paint",
             "coloured pencils", "red pencil", "blue pencil", "green pencil"]

    TRINKETS = ["shiny pebble", "a marble", "a seashell", "a ribbon", "a tiny hat", "feather", "lost button",
                "snail shell"]

    @classmethod
    def giftable(cls):
        """What you can choose to leave it (the Gift menu's "Choose something"), by kind: only
        things the game already knows what to do with."""
        import crafting
        from world import CROPS, FOOD, GATHERABLE, UNUSUAL
        mats = set(GATHERABLE) - {"pond water"}
        for r in crafting.recipes():
            mats |= set(r["materials"])
        odd = set(UNUSUAL)
        mats -= FOOD | odd | set(cls.TRINKETS) | {"fish", "pond water"}
        return {"Seeds": [f"{c} seeds" for c in CROPS],
                "Food": sorted(FOOD - set(CROPS)) + sorted(CROPS),
                "Materials": sorted(mats),
                "Art": (["paper", "pencil", "canvas", "charcoal stick"] + [f"{c} paint" for c in art.PAINTS]
                        + [f"{c} pencil" for c in art.PENCILS]),
                "Trinkets": list(cls.TRINKETS),
                "Odd mushrooms": sorted(odd)}

    def gift(self, item=None, qty=1):
        from world import MAX_MAILBOX
        box = self.world.d["mailbox"]
        same = next((g for g in box if item and g["item"] == item), None)
        if not same and len(box) >= MAX_MAILBOX:
            self.notice("The mailbox is full. Let it collect what's there first.")
            return False
        if not item:
            item = random.choice(self.GIFTS)
            qty = 5 if item == "paper" else qty                # a pad, not a sheet
        if same:
            same["qty"] += qty                                 # another of the same, in the same parcel
        else:
            box.append({"item": item, "qty": qty})
        if random.random() < 0.4:
            works.add_idea(self.mind, "letter", f"thank Aaron for the {item} (or have a word about it)", "gift")
        self.notice(f"You left {qty} {item} in the mailbox" if qty > 1 else f"You left {item} in the mailbox")
        self.mind.s["last_interaction"] = time.time()
        return True
