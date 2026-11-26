"""Fast-forward a creature's life with no window and no API calls:  python3 main.py --simulate 7

Runs the real life code (body, mind, schedule, sleep, weekend dreams) with the offline
brain, on a pretend clock that jumps ahead as fast as the computer can go. The body moves
in small steps through the day just as it would on screen; nights and weekends skip ahead
a minute at a time. Your real creature is never touched: everything is saved in a
temporary folder, printed at the end, so you can read its diary, creations and call log.

After each night's sleep it prints a line for that day: what it did most, skill levels,
quirks, top interests, builds, requests, creations and mood. Problems (errors, bad
replies) are listed at the end.

  --simulate N       how many days (calendar days, so 7 = one week with a weekend dream)
  --sim-from-save    start from a copy of your current creature instead of a new hatchling
  --attentive        pretend you're around: pats now and then, a chat a day, requests granted
  --seed N           repeat the same run more or less exactly
  --sim-dir PATH     where to keep the simulated life (default: a new temporary folder)

The offline brain's thoughts are canned and silly, so this checks behaviour and pacing
(does it level up, form quirks, build things, ask for parts), not personality.
"""

import random
import shutil
import tempfile
import time
import traceback
from datetime import datetime, timedelta
from pathlib import Path

import config
from world import Clock

_feel, _dull, _range = {}, {}, {}   # _range: day -> {mood key: [low, high]} while awake   # day -> per-activity feelings and dull counts, noted just before it sleeps
DAY_STEP = 0.25      # seconds of pretend time per update while it's up and about
NIGHT_STEP = 60.0    # while it's asleep and nothing is waiting on the brain


class _PretendTime:
    def __init__(self, start):
        self.t = start.timestamp()

    def time(self):
        return self.t


class SimClock(Clock):
    def __init__(self, pretend):
        self.speed, self.pretend = 1.0, pretend

    def now(self):
        return datetime.fromtimestamp(self.pretend.t)


def _first_morning():
    """Just before 9:00 on the next workday."""
    d = datetime.now().date() + timedelta(days=1)
    while d.weekday() not in config.WORK_DAYS:
        d += timedelta(days=1)
    return datetime.combine(d, datetime.min.time()).replace(hour=config.WAKE_HOUR - 1, minute=55)


def _row(life, day_iso):
    s, w = life.mind.s, life.world.d
    stats = next((h["stats"] for h in reversed(s["history"]) if h["day"] == day_iso), {})
    feel = _feel.get(day_iso, {})
    top = ", ".join(f"{k} {v:.0f}m ({feel.get(k, 0):+.1f})"
                    for k, v in sorted(stats.items(), key=lambda kv: -kv[1])[:5]) or "nothing"
    skills = ", ".join(f"{k[:5]} {life.mind.level(k)} ({s['skills'][k]:.0f}xp)" for k in s["skills"])
    interests = ", ".join(f"{k} {v:.2f}" for k, v in sorted(s["interests"].items(), key=lambda kv: -kv[1])[:4])
    made = [b["kind"] for b in w.get("builds", []) + w.get("tools", [])]
    reqs = {}
    for r in s["requests"]:
        reqs[r["status"]] = reqs.get(r["status"], 0) + 1
    rng = _range.get(day_iso, {})
    mood = "  ".join(f"{k[:5]} {lo:.1f}-{hi:.1f}" for k, (lo, hi) in rng.items())
    dull = _dull.get(day_iso, {})
    day = datetime.fromisoformat(day_iso)
    return (f"\n{day:%a %d %b}  (workday {s['workdays_lived']})\n"
            f"  time:      {top}   (minutes, how it felt -1..1)\n"
            f"  got dull:  {', '.join(f'{k} x{n}' for k, n in sorted(dull.items(), key=lambda kv: -kv[1])) or 'nothing'}\n"
            f"  skills:    {skills}\n"
            f"  quirks:    {', '.join(s['quirks']) or 'none'}   traits: {len(s['traits'])}\n"
            f"  interests: {interests or 'none'}\n"
            f"  built:     {', '.join(made) or 'nothing'}" + (f"   project: {s['project']}" if s.get("project") else "") + "\n"
            f"  requests:  {', '.join(f'{n} {k}' for k, n in reqs.items()) or 'none'}   "
            f"creations: {len(s['creations'])}   books read: {len(s['reading'])}   crops: {len(w.get('crops', []))}\n"
            f"  mood:      {mood}   (lowest-highest while awake)")


def run(days=7, from_save=False, attentive=False, seed=None, sim_dir=None):
    if seed is not None:
        random.seed(seed)
    root = Path(sim_dir) if sim_dir else Path(tempfile.mkdtemp(prefix="desk_companion_sim_"))
    real_data = config.DATA_DIR
    config.use_data_root(root)
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    if from_save:
        for name in ("state.json", "world.json"):
            if (real_data / name).exists():
                shutil.copy2(real_data / name, config.DATA_DIR / name)
    config.FEED_ENABLED = False

    start = _first_morning()
    pretend = _PretendTime(start)
    real_clock = time.perf_counter
    time.time = pretend.time            # every module asks time.time(); now it's the pretend clock

    from brain import OfflineBrain      # imported after the clock is swapped
    from life import Life

    problems = []
    life = Life(OfflineBrain(delay=0), SimClock(pretend), threaded=False)
    notice = life.notice

    def watch(text, secs=6):
        if any(text.startswith(p) for p in ("brain hiccup", "couldn't", "dream interrupted")):
            problems.append(f"{datetime.fromtimestamp(pretend.t):%a %H:%M}  {text}")
        notice(text, secs)
    life.notice = watch

    end = (start + timedelta(days=days)).timestamp()
    print(f"Simulating {days} days from {start:%a %d %b %H:%M}"
          + (" with your current creature" if from_save else " with a new hatchling")
          + (", you around" if attentive else "") + f".\nLife kept in {root}")
    seen_sleep, seen_dreams = life.mind.s["last_sleep_day"], len(life.mind.s["dreams"])
    last_hour, began = None, real_clock()
    try:
        while pretend.t < end:
            resting = (not life.awake_time() and life.body.asleep_for_night
                       and not life.busy and life.jobs.empty())
            dt = NIGHT_STEP if resting else DAY_STEP
            pretend.t += dt
            life.update(dt)
            life.run_jobs()

            now = datetime.fromtimestamp(pretend.t)
            if life.awake_time() and not life.body.asleep_for_night:
                r = _range.setdefault(now.date().isoformat(), {})
                for k, v in list(life.mind.mood.items()) + [("boredom", life.mind.s["boredom"])]:
                    lo, hi = r.get(k, (v, v))
                    r[k] = (min(lo, v), max(hi, v))
            if attentive and life.awake_time() and now.hour != last_hour:
                last_hour = now.hour
                if random.random() < 0.4:
                    life.pat()
                if now.hour == 12:
                    life.chat("hello! what are you up to?")
                if now.hour in (10, 14):
                    for r in life.mind.open_requests():
                        life.gift(r["item"], r["qty"])

            s = life.mind.s
            st = s["stats"]
            if st["minutes"] and life.body.asleep_for_night:       # the day's feelings, before sleep clears them
                day = s.get("last_awake_day")
                _feel[day] = {k: st["feel"].get(k, 0) / v for k, v in st["minutes"].items() if v}
                _dull[day] = dict(st["dull"])
            if len(s["dreams"]) > seen_dreams:
                seen_dreams = len(s["dreams"])
                print(f"\n  ~ weekend dream: {s['dreams'][-1].get('title')}   quirks now: {', '.join(s['quirks'])}")
            if s["last_sleep_day"] != seen_sleep and s["last_sleep_day"]:
                seen_sleep = s["last_sleep_day"]
                print(_row(life, seen_sleep))
    except KeyboardInterrupt:
        print("\nStopped early.")
    except Exception:
        problems.append(f"{datetime.fromtimestamp(pretend.t):%a %H:%M}  CRASH\n{traceback.format_exc()}")
    finally:
        life.save()

    s = life.mind.s
    print(f"\n{s['name']} after {days} days: {s['workdays_lived']} workdays, {len(s['creations'])} creations, "
          f"{len(s['diary'])} diary entries, {len(s['dreams'])} dreams.  "
          f"Took {real_clock() - began:.0f}s.")
    print("Problems:\n  " + "\n  ".join(problems) if problems else "No problems.")
    print(f"Its diary, creations and call log are in {root}")
    return not problems
