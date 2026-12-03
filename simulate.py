"""Fast-forward a creature's life with no window and no API calls:  python3 main.py --simulate 7

Runs the real life code (body, mind, schedule, sleep, weekend dreams) with the offline
brain, on a pretend clock that jumps ahead as fast as the computer can go. The body moves
in small steps through the day just as it would on screen; nights and weekends skip ahead
a minute at a time. Your real creature is never touched: everything is saved in a
temporary folder, printed at the end, so you can read its diary, creations and call log.

After each night's sleep it prints a line for that day: what it did most, skill levels,
quirks, top interests, builds, requests, creations, mood and temperament (its baseline
personality). At the end: how its temperament moved over the run, checks against the
balance targets below, and any problems (errors, bad replies).

  --simulate N       how many days (calendar days, so 7 = one week with a weekend dream)
  --sim-from-save    start from a copy of your current creature instead of a new hatchling
  --you WHAT         what you do, as it lives:
                       away       nothing at all (the default)
                       requests   on most workdays you drop in much of what it asked for (each
                                  request 70% likely), and sometimes don't, and answer its pitches
                                  (55% yes, 25% no); no pats or chats
                       attentive  pats now and then, a chat a day, every request granted
  --seed N           repeat the same run more or less exactly
  --sim-dir PATH     where to keep the simulated life (default: a new temporary folder)
  --compare          run three lives at once (seed away, seed+1 away, seed with --you requests)
                     and check the targets that need more than one creature
  --diversity        run eight lives at once (seeds seed..seed+7, half away, half --you requests)
                     and check they grow into different characters (DIVERSITY targets)

Balance targets (see TARGETS): over a run, no trait of its temperament sits at 0.95+ or
0.05- for more than 3 nights; a typical day's happiness swings by at least 0.25; two
creatures from different seeds end up different (temperaments 0.25+ apart in total, and
different in at least two of: habit quirks, passions, manner); a creature whose requests are all ignored ends up grumpier (0.1+ on
average while awake) than one whose requests you mostly grant; once the woods are open, it spends
at least a quarter of its waking time off the farm. 28 days (four weeks) is the usual test.

The offline brain's thoughts are canned and silly, so this checks behaviour and pacing
(does it level up, form quirks, build things, ask for parts), not personality.
"""

import json
import random
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import traceback
from datetime import datetime, timedelta
from pathlib import Path

import config
from mind import HABIT_QUIRKS
from world import Clock

# Noted as it lives: day -> per-activity feelings and dull counts (just before it sleeps),
# day -> {mood key: (low, high)} and day -> {mood key: [sum, samples]} while awake,
# and [(day, temperament)] after each night's sleep.
_feel, _dull, _range, _mean, _temper = {}, {}, {}, {}, []
_birth = {}                  # its temperament when the run started
_area = {}                   # day -> {area: minutes awake there}, and whether the woods were open
_time = {}                   # day -> {activity: minutes awake on it} (all of it, not just the last week)
TRAITS = ["happiness", "grumpiness", "silliness", "curiosity"]      # temperament minus energy
TARGETS = {"off_farm": 0.25, "pinned_nights": 3, "pinned_edge": 0.05, "happiness_swing": 0.25,
           "distinct": 0.25, "ignored_grumpier": 0.1}
YOU = ("away", "requests", "attentive")
DIVERSITY = {"manners_at_least": 4, "same_manner_at_most": 3, "habit_quirks_at_least": 4}
GRANT_CHANCE = 0.7           # with --you requests: how likely each open request is to be granted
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
    here = _area.get(day_iso, {}).get("minutes", {})
    total = sum(here.values()) or 1
    places = ", ".join(f"{k} {v / total:.0%}" for k, v in sorted(here.items(), key=lambda kv: -kv[1])) or "-"
    temper = "  ".join(f"{k[:5]} {s['temperament'][k]:.2f}" for k in TRAITS)
    day = datetime.fromisoformat(day_iso)
    lounge = _lounge_share(_time.get(day_iso, {}))
    ws = [w for w in s.get("works", []) if w.get("finished") == day_iso]
    on = [w for w in s.get("works", []) if w["status"] == "active"]
    return (f"\n{day:%a %d %b}  (workday {s['workdays_lived']})\n"
            f"  time:      {top}   (minutes, how it felt -1..1)\n"
            f"  places:    {places}   (share of its waking time)\n"
            f"  lounging:  {lounge:.0%} of its waking time   works finished: "
            f"{', '.join(w['kind'] for w in ws) or 'none'}   on the go: "
            f"{', '.join(w['kind'] + ' ' + str(w['at']) + '/' + str(len(w['stages'])) for w in on) or 'nothing'}"
            f"   ideas: {len(s.get('ideas', []))}\n"
            f"  got dull:  {', '.join(f'{k} x{n}' for k, n in sorted(dull.items(), key=lambda kv: -kv[1])) or 'nothing'}\n"
            f"  skills:    {skills}\n"
            f"  quirks:    {', '.join(s['quirks']) or 'none'}   passions: {', '.join(s.get('passions', [])) or 'none'}"
            f"   manner: {life.mind.manner()}   traits: {len(s['traits'])}\n"
            f"  interests: {interests or 'none'}\n"
            f"  built:     {', '.join(made) or 'nothing'}" + (f"   project: {s['project']}" if s.get("project") else "")
            + (f" ({s['project_work']['done']}/{s['project_work']['of']} sessions)"
               if s.get("project") and (s.get("project_work") or {}).get("laid") else "")
            + (f", locked in {s.get('commitment', 0):.2f}" if s.get("project") else "") + "\n"
            f"  knows:     {', '.join(s.get('recipes_known', [])) or 'nothing yet'}\n"
            f"  character: {len(s.get('sheet_log', []))} edits, {s.get('reflections_total', 0)} reflections; "
            f"says {' / '.join((s.get('sheet') or {}).get('catchphrases', [])) or '-'}\n"
            f"  requests:  {', '.join(f'{n} {k}' for k, n in reqs.items()) or 'none'}   "
            f"creations: {len(s['creations'])}   books read: {len(s['reading'])}   crops: {len(w.get('crops', []))}\n"
            f"  mood:      {mood}   (lowest-highest while awake)\n"
            f"  temper:    {temper}   (its baseline personality)")


def _lounge_share(minutes):
    from mind import LOUNGE_TIME
    total = sum(minutes.values())
    return sum(v for k, v in minutes.items() if k in LOUNGE_TIME) / total if total else 0.0


def _report_time_and_tokens(life, brain):
    """Where its waking time went over the whole run, what it made, and what a real day's
    models would have spent (the offline brain's estimates; see OfflineBrain.estimate)."""
    total = {}
    for day in _time.values():
        for k, v in day.items():
            total[k] = total.get(k, 0) + v
    all_min = sum(total.values()) or 1
    print(f"\nLounging: {_lounge_share(total):.0%} of its waking time over the run "
          f"(by week: {', '.join(f'{_lounge_share(w):.0%}' for w in _weeks())})")
    print("  " + ", ".join(f"{k} {v / all_min:.0%}" for k, v in sorted(total.items(), key=lambda kv: -kv[1])
                           if v / all_min >= 0.005))
    from collections import Counter
    done = Counter(life.mind.s.get("works_done", {}))
    print(f"Works finished: {', '.join(f'{n} {k}' for k, n in done.items()) or 'none'}"
          f"   letters posted: {len(life.world.d.get('outbox', []))}")
    s = life.mind.s
    vs = s.get("views", [])
    print(f"Views: {len(vs)} held, pondered {s.get('pondered', 0)} times, changed its mind {s.get('minds_changed', 0)} times"
          + (f"; firmest: {max(vs, key=lambda v: v['sure'])['stance']}" if vs else ""))
    ps = Counter(p["status"] for p in s.get("pitches", []))
    built = [b["kind"] for b in life.world.d["builds"] if b.get("shapes")]
    print(f"Pitches: {', '.join(f'{n} {k}' for k, n in ps.items()) or 'none'}"
          + (f"; built its own: {', '.join(built)}" if built else ""))
    workdays = [d for d, u in brain.usage.items() if sum(u.values()) > 2000]
    if workdays:
        print("Tokens a real day would use (estimated), per workday: " + "   ".join(
            f"{r} avg {sum(brain.usage[d].get(r, 0) for d in workdays) / len(workdays) / 1000:.0f}k "
            f"max {max(brain.usage[d].get(r, 0) for d in workdays) / 1000:.0f}k "
            f"(daytime peak {brain.peak.get(r, 0) / 1000:.1f}k/min)" for r in ("quick", "voice", "deep")))
        print("  busiest minutes: " + "   ".join(f"{r}: {brain.peak_calls[r]}" for r in ("quick", "voice", "deep")
                                                 if r in brain.peak_calls))
        print(f"  of {config.DEFAULT_LIMITS['tpd'] // 1000}k a day and {config.DEFAULT_LIMITS['tpm'] // 1000}k "
              f"a minute per model on the free plan (planned up to {config.DEFAULT_LIMITS['tpm'] * config.BUDGET_SAFETY / 1000:.1f}k)")
        import pacer
        n = len(workdays)
        for r in ("quick", "voice", "deep"):
            jobs = sorted(brain.by_job.get(r, {}).items(), key=lambda kv: -kv[1])
            print(f"  {r} by job, per workday: " + ", ".join(f"{pacer.JOB_NAMES.get(k, k.lower())} {v / n / 1000:.1f}k"
                                                            for k, v in jobs if v / n >= 300))
        later = life.pacer.said_later
        if later:
            print("  pacer said not now: " + ", ".join(f"{j} ({why}) {c}" for (j, why), c in
                                                       sorted(later.items(), key=lambda kv: -kv[1])))


def _weeks():
    days = sorted(_time)
    return [_merge(_time[d] for d in days[i:i + 5]) for i in range(0, len(days), 5)]


def _merge(dicts):
    out = {}
    for d in dicts:
        for k, v in d.items():
            out[k] = out.get(k, 0) + v
    return out


def _distance(a, b):
    return sum(abs(a[k] - b[k]) for k in TRAITS)


def _mean_pairwise(temps):
    pairs = [(i, j) for i in range(len(temps)) for j in range(i + 1, len(temps))]
    return sum(_distance(temps[i], temps[j]) for i, j in pairs) / max(1, len(pairs))


def _launch(root, days, specs):
    """Run several simulations in parallel processes; returns their summaries (or None).
    specs: (seed, you) or (seed, you, manner)."""
    procs = []
    for i, (s, you, *manner) in enumerate(specs):
        cmd = [sys.executable, str(config.BASE_DIR / "main.py"), "--simulate", str(days), "--seed", str(s),
               "--you", you, "--sim-dir", str(root / f"run{i}"), "--sim-summary", str(root / f"run{i}.json")]
        if manner:
            cmd += ["--sim-manner", manner[0]]
        out = open(root / f"run{i}.txt", "w")
        procs.append((subprocess.Popen(cmd, stdout=out, stderr=subprocess.STDOUT), out))
    for proc, out in procs:
        proc.wait()
        out.close()
    results = []
    for i in range(len(specs)):
        try:
            results.append(json.loads((root / f"run{i}.json").read_text()))
        except (OSError, ValueError):
            print(f"  run {i} didn't finish; see {root / f'run{i}.txt'}")
            results.append(None)
    return results


def diversity(days=28, seed=1, n=8):
    """Eight lives side by side: do they grow into different characters?"""
    root = Path(tempfile.mkdtemp(prefix="desk_companion_diversity_"))
    from mind import ARCHETYPES
    manners = list(ARCHETYPES)
    specs = [(seed + i, "requests" if i % 2 else "away", manners[i % len(manners)]) for i in range(n)]
    print(f"Simulating {days} days for {n} creatures at once (seeds {seed}-{seed + n - 1}, every other one "
          f"with you granting most requests). Each hatches with a manner in turn, so the test is whether\n"
          f"they stay different, not how the dice fell. Lives and reports in {root}")
    began = time.perf_counter()
    results = _launch(root, days, specs)
    if any(r is None for r in results):
        return False
    print(f"\nAfter {days} days ({time.perf_counter() - began:.0f}s):")
    print(f"  {'seed':>4} {'you':<9} " + " ".join(f"{k[:5]:>5}" for k in TRAITS)
          + "  manner (patch)              habit quirks; passions")
    for (s, you, _), r in zip(specs, results):
        patch = f" ({r['manner_patch']})" if r.get("manner_patch") else ""
        habits = [q for q in r["quirks"] if q in HABIT_QUIRKS.values()]
        print(f"  {s:>4} {you:<9} " + " ".join(f"{r['temperament'][k]:5.2f}" for k in TRAITS)
              + f"  {(r['manner'] + patch):<28} {', '.join(habits) or 'none'}; {', '.join(r['passions']) or 'none'}")
    manners = {}
    for r in results:
        manners[r["manner"]] = manners.get(r["manner"], 0) + 1
    habits = {q for r in results for q in r["quirks"] if q in HABIT_QUIRKS.values()}
    start = _mean_pairwise([r["birth"] for r in results])
    end = _mean_pairwise([r["temperament"] for r in results])
    stuck = [str(s) for (s, *_), r in zip(specs, results) if max(r["pinned_nights"].values()) > TARGETS["pinned_nights"]]
    checks = [
        (len(manners) >= DIVERSITY["manners_at_least"] and max(manners.values()) <= DIVERSITY["same_manner_at_most"],
         f"manners: {', '.join(f'{k} {v}' for k, v in sorted(manners.items(), key=lambda kv: -kv[1]))} "
         f"(want {DIVERSITY['manners_at_least']}+ kinds, none on more than {DIVERSITY['same_manner_at_most']})"),
        (len(habits) >= DIVERSITY["habit_quirks_at_least"],
         f"habit quirks between them: {', '.join(sorted(habits)) or 'none'} (want {DIVERSITY['habit_quirks_at_least']}+)"),
        (end >= start, f"personalities spread out: {start:.2f} apart on average at birth, {end:.2f} at the end"),
        (not stuck, "no trait stuck at an edge" + (f" (stuck: seeds {', '.join(stuck)})" if stuck else "")),
    ]
    shares = {}
    for r in results:
        for k, v in r.get("pastimes", {}).items():
            shares[k] = shares.get(k, 0) + v / len(results)
    print("\nTypical pastime shares (for sleep.TYPICAL_PASTIMES): {" + ", ".join(
        f'"{k}": {v:.3f}' for k, v in sorted(shares.items(), key=lambda kv: -kv[1])) + "}")
    print("Lounging: " + ", ".join(f"{r.get('lounging', 0):.0%}" for r in results))
    print("\nDiversity targets:")
    for ok, text in checks:
        print(f"  {_mark(ok)} {text}")
    passed = sum(ok for ok, _ in checks)
    print(f"{passed} of {len(checks)} met.")
    return passed == len(checks)


def _summary(life, you, seed):
    """The run's personality numbers, for the end-of-run report and --compare."""
    s = life.mind.s
    edge = TARGETS["pinned_edge"]
    pinned = {k: sum(1 for _, t in _temper if t[k] >= 1 - edge or t[k] <= edge) for k in TRAITS}
    workdays = [d for d in _range if "happiness" in _range[d]]
    swings = [_range[d]["happiness"][1] - _range[d]["happiness"][0] for d in workdays]
    grump = [_mean[d]["grumpiness"][0] / _mean[d]["grumpiness"][1] for d in _mean]
    return {"name": s["name"], "seed": seed, "you": you, "workdays": s["workdays_lived"],
            "temperament": {k: s["temperament"][k] for k in TRAITS},
            "first_temperament": dict(_temper[0][1]) if _temper else None,
            "nightly": [[d, t] for d, t in _temper], "quirks": sorted(s["quirks"]),
            "passions": list(s.get("passions", [])), "manner": life.mind.manner(),
            "manner_patch": s.get("manner_patch"), "core": dict(s.get("core", {})), "birth": _birth,
            "recipes_known": list(s.get("recipes_known", [])),
            "sheet": dict(s.get("sheet") or {}), "sheet_edits": len(s.get("sheet_log", [])),
            "reflections": s.get("reflections_total", 0),
            "off_farm": _off_farm(), "pinned_nights": pinned, "happiness_swing": statistics.median(swings) if swings else 0.0,
            "grumpiness_awake": statistics.mean(grump) if grump else 0.0,
            "lounging": _lounge_share(_merge(_time.values())), "pastimes": _pastimes()}


def _pastimes():
    """Each pastime's share of its pastime time (sleep.BECOMES), over the whole run: what
    sleep.TYPICAL_PASTIMES holds for a typical creature (--diversity prints the average)."""
    from sleep import BECOMES
    total = _merge(_time.values())
    spent = {k: v for k, v in total.items() if k in BECOMES}
    whole = sum(spent.values()) or 1
    return {k: round(v / whole, 3) for k, v in spent.items()}


def _off_farm():
    """Share of waking time off the farm, over the days the woods were open (None if never)."""
    days = [d for d in _area.values() if d["woods_open"]]
    total = sum(sum(d["minutes"].values()) for d in days)
    return sum(v for d in days for k, v in d["minutes"].items() if k != "farm") / total if total else None


def _mark(ok):
    return "ok  " if ok else "MISS"


def _print_summary(sm):
    if not sm["nightly"]:
        return
    first, last = sm["first_temperament"], sm["nightly"][-1][1]
    print("\nTemperament over the run (first night -> last, lowest-highest):")
    for k in TRAITS:
        vals = [t[k] for _, t in sm["nightly"]]
        print(f"  {k:<11} {first[k]:.2f} -> {last[k]:.2f}   ({min(vals):.2f}-{max(vals):.2f})"
              + (f"   at the edge {sm['pinned_nights'][k]} nights" if sm["pinned_nights"][k] else ""))
    worst = max(sm["pinned_nights"].values())
    print("Balance targets (this creature):\n"
          f"  {_mark(worst <= TARGETS['pinned_nights'])} no trait at the edge for more than "
          f"{TARGETS['pinned_nights']} nights (worst: {worst})\n"
          f"  {_mark(sm['happiness_swing'] >= TARGETS['happiness_swing'])} a typical day's happiness swings "
          f"{TARGETS['happiness_swing']}+ (median {sm['happiness_swing']:.2f})")
    if sm["off_farm"] is not None:
        print(f"  {_mark(sm['off_farm'] >= TARGETS['off_farm'])} once the woods are open, {TARGETS['off_farm']:.0%}+ "
              f"of its waking time off the farm ({sm['off_farm']:.0%})")


def compare(days=28, seed=1):
    """Three lives side by side, each in its own process (the pretend clock is per process)."""
    root = Path(tempfile.mkdtemp(prefix="desk_companion_compare_"))
    runs = [("ignored", seed, "away"), ("ignored, other seed", seed + 1, "away"), ("requests granted", seed, "requests")]
    print(f"Simulating {days} days three times at once: {', '.join(f'{n} (seed {s})' for n, s, _ in runs)}.\n"
          f"Each life and its full report are kept in {root}")
    began, procs = time.perf_counter(), []
    for i, (label, s, you) in enumerate(runs):
        cmd = [sys.executable, str(config.BASE_DIR / "main.py"), "--simulate", str(days), "--seed", str(s),
               "--you", you, "--sim-dir", str(root / f"run{i}"), "--sim-summary", str(root / f"run{i}.json")]
        out = open(root / f"run{i}.txt", "w")
        procs.append((subprocess.Popen(cmd, stdout=out, stderr=subprocess.STDOUT), out))
    for proc, out in procs:
        proc.wait()
        out.close()
    results = []
    for i, (label, s, you) in enumerate(runs):
        try:
            results.append((label, json.loads((root / f"run{i}.json").read_text())))
        except (OSError, ValueError):
            print(f"  {label}: didn't finish; see {root / f'run{i}.txt'}")
            return False

    print(f"\nAfter {days} days ({time.perf_counter() - began:.0f}s):")
    print(f"  {'':<20} " + " ".join(f"{k[:5]:>5}" for k in TRAITS) + "   grumpy  swing  manner      quirks; passions")
    for label, sm in results:
        print(f"  {label:<20} " + " ".join(f"{sm['temperament'][k]:5.2f}" for k in TRAITS)
              + f"   {sm['grumpiness_awake']:6.2f}  {sm['happiness_swing']:5.2f}  {sm['manner']:<11} "
              + f"{', '.join(sm['quirks']) or 'none'}; {', '.join(sm['passions']) or 'none'}")
    print("  (temperament at the end; grumpy = average grumpiness while awake; swing = typical day's happiness range)")

    (_, a), (_, b), (_, near) = results
    distance = sum(abs(a["temperament"][k] - b["temperament"][k]) for k in TRAITS)
    checks = []
    for label, sm in results:
        worst = max(sm["pinned_nights"].values())
        stuck = [k for k, n in sm["pinned_nights"].items() if n > TARGETS["pinned_nights"]]
        checks.append((worst <= TARGETS["pinned_nights"],
                       f"{label}: no trait at the edge for more than {TARGETS['pinned_nights']} nights"
                       + (f" (stuck: {', '.join(stuck)})" if stuck else "")))
        checks.append((sm["happiness_swing"] >= TARGETS["happiness_swing"],
                       f"{label}: typical day's happiness swings {TARGETS['happiness_swing']}+ "
                       f"(median {sm['happiness_swing']:.2f})"))
        if sm.get("off_farm") is not None:
            checks.append((sm["off_farm"] >= TARGETS["off_farm"],
                           f"{label}: {TARGETS['off_farm']:.0%}+ of its time off the farm once the woods are open "
                           f"({sm['off_farm']:.0%})"))
    habit = lambda sm: sorted(q for q in sm["quirks"] if q in HABIT_QUIRKS.values())
    differ = [name for name, x, y in (("habit quirks", habit(a), habit(b)), ("passions", a["passions"], b["passions"]),
                                      ("manner", a["manner"], b["manner"])) if x != y]
    checks.append((distance >= TARGETS["distinct"] and len(differ) >= 2,
                   f"two seeds end up different: temperaments {distance:.2f} apart (want {TARGETS['distinct']}+), "
                   f"differ in {', '.join(differ) or 'nothing'} (want 2 of habit quirks, passions, manner)"))
    lonelier = a["grumpiness_awake"] - near["grumpiness_awake"]
    checks.append((lonelier >= TARGETS["ignored_grumpier"],
                   f"ignored, it's grumpier than when its requests are granted: by {lonelier:+.2f} "
                   f"(want +{TARGETS['ignored_grumpier']})"))
    print("\nBalance targets:")
    for ok, text in checks:
        print(f"  {_mark(ok)} {text}")
    passed = sum(ok for ok, _ in checks)
    print(f"{passed} of {len(checks)} met.")
    return passed == len(checks)


def run(days=7, from_save=False, you="away", seed=None, sim_dir=None, summary_path=None, manner=None):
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
    brain = OfflineBrain(delay=0, think_every=(config.MIN_THINK_SECONDS, config.MAX_THINK_SECONDS))   # paced like the real one
    from life import Life as _L
    _L.SAVE_EVERY = 600                                        # pretend seconds: saving is the slow part
    life = Life(brain, SimClock(pretend), threaded=False)
    brain.mind, brain.world = life.mind, life.world            # so its answers fit this creature
    if manner and not from_save:                               # hatch it as this manner (--diversity)
        from mind import ARCHETYPES
        s = life.mind.s
        s["temperament"].update({k: round(random.uniform(*r), 2) for k, r in ARCHETYPES[manner].items()})
        s["mood"].update({k: v for k, v in s["temperament"].items() if k != "energy"})
        s["core"] = {k: v for k, v in s["temperament"].items() if k != "energy"}
        s["manner"] = manner
    _birth.update({k: life.mind.s["temperament"][k] for k in TRAITS})
    notice = life.notice

    def watch(text, secs=6):
        if any(text.startswith(p) for p in ("brain hiccup", "couldn't", "dream interrupted")):
            problems.append(f"{datetime.fromtimestamp(pretend.t):%a %H:%M}  {text}")
        notice(text, secs)
    life.notice = watch

    end = (start + timedelta(days=days)).timestamp()
    print(f"Simulating {days} days from {start:%a %d %b %H:%M}"
          + (" with your current creature" if from_save else " with a new hatchling")
          + {"away": ", you away", "requests": ", you granting most requests",
             "attentive": ", you around a lot"}[you] + f".\nLife kept in {root}")
    seen_sleep, seen_dreams = life.mind.s["last_sleep_day"], len(life.mind.s["dreams"])
    seen_evolved = life.mind.s.get("last_dream_before")
    last_hour, visit_day, began = None, None, real_clock()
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
                m = _mean.setdefault(now.date().isoformat(), {})
                for k, v in list(life.mind.mood.items()) + [("boredom", life.mind.s["boredom"])]:
                    lo, hi = r.get(k, (v, v))
                    r[k] = (min(lo, v), max(hi, v))
                    acc = m.setdefault(k, [0.0, 0])
                    acc[0] += v
                    acc[1] += 1
                a = _area.setdefault(now.date().isoformat(), {"minutes": {}, "woods_open": False})
                where = life.world.area_of(life.body.x, life.body.y) or "?"
                a["minutes"][where] = a["minutes"].get(where, 0) + dt / 60
                a["woods_open"] = a["woods_open"] or life.world.is_open("woods")
                tm = _time.setdefault(now.date().isoformat(), {})
                key = life.body.doing or "dithering"
                tm[key] = tm.get(key, 0) + dt / 60
            if you == "requests" and life.awake_time() and visit_day != now.date():
                if random.random() < DAY_STEP / 3600 / 6:     # sometime in the day, about once
                    visit_day = now.date()
                    for r in life.mind.open_requests():
                        if random.random() < GRANT_CHANCE:
                            life.gift(r["item"], r["qty"])
                    import pitches
                    p = pitches.open_pitch(life.mind)
                    if p:                                     # read its pitch and answer it, mostly yes
                        life.answer_pitch(p["id"], random.choices(["approve", "no", "later"], [0.55, 0.25, 0.2])[0])
                        for l in life.world.d.get("outbox", []):
                            life.read_letter(l)
            if you == "attentive" and life.awake_time() and now.hour != last_hour:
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
                print(f"\n  ~ {datetime.fromtimestamp(pretend.t):%a %H:%M} dream: {s['dreams'][-1].get('title')}")
            if s.get("last_dream_before") != seen_evolved:
                seen_evolved = s.get("last_dream_before")
                print(f"\n  ~ {datetime.fromtimestamp(pretend.t):%a %H:%M} evolved   quirks now: {', '.join(s['quirks'])}")
            if s["last_sleep_day"] != seen_sleep and s["last_sleep_day"]:
                seen_sleep = s["last_sleep_day"]
                _temper.append((seen_sleep, {k: s["temperament"][k] for k in TRAITS}))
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
    _report_time_and_tokens(life, brain)
    sm = _summary(life, you, seed)
    _print_summary(sm)
    if summary_path:
        Path(summary_path).write_text(json.dumps(sm, indent=1))
    print("Problems:\n  " + "\n  ".join(problems) if problems else "No problems.")
    print(f"Its diary, creations and call log are in {root}")
    return not problems
