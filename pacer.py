"""The pacer: one plan for each model's day, so the tokens last and are spread out.

Groq's free plan gives each model about 200k tokens a day and 8k a minute; we plan to use at
most BUDGET_SAFETY (85%) of that. Budget (brain.py) is the hard stop: it refuses a call that
would go over, and makes a call wait when a minute is full. The pacer is the planning on top:
who gets what share of each model, spread over the waking day.

config.TOKEN_PLAN gives each model's jobs their tokens a day:

  quick   read (books); routine thoughts get the rest, paced
          to use it up (brain.think_interval, keeping what the other jobs will still want)
  voice   chat (never refused: a chat over its share comes out of works'), works (writing, art)
  deep    works (inquiry notes and write-ups), ponder (views, designs, the weekly review), reflect;
          the night's sleep and weekend dreams have their own reserve (DEEP_RESERVE_TOKENS)

A paced job asks first (may): its share is spread evenly through the waking day (a call's
worth of slack ahead is fine, and what it didn't use earlier it can catch up on), one call per
model per CALL_GAP seconds, and never a call that would push the model past MINUTE_SAFE in a
rolling minute. When it says no, the job waits for another time (a work session becomes
mulling it over). Every call is booked (book), with its estimate, and settled with what it
really cost, so the Info page and the simulator can say where each model's day went.
"""

import time

import config

PACED = {"works", "ponder", "reflect", "read"}       # jobs that ask before calling
SHARED = {"works", "ponder", "reflect"}               # ...and keep to their share (reading has its own daily cap)
GAPPED = {"works", "ponder"}                          # ...and keep CALL_GAP between calls on a model


def minute_safe():
    return config.DEFAULT_LIMITS["tpm"] * config.BUDGET_SAFETY


class Pacer:
    def __init__(self, life):
        self.life = life
        self.last = {}                     # role -> when a gapped job last called
        self.said_later = {}               # (job, why) -> times it said not now (the simulator's report)

    # ---------- the day ----------
    def _book(self):
        d = self.life.daily()
        return d.setdefault("tokens", {}), d.setdefault("tokens_later", {})

    def spent(self, role, job=None):
        tokens, _ = self._book()
        r = tokens.get(role, {})
        return sum(r.values()) if job is None else r.get(job, 0)

    def day_fraction(self):
        now = self.life.clock.now()
        day = (config.SLEEP_HOUR - config.WAKE_HOUR) * 3600
        return min(1.0, max(0.0, ((now.hour - config.WAKE_HOUR) * 3600 + now.minute * 60 + now.second) / day))

    def plan(self, role, job):
        return config.TOKEN_PLAN.get(role, {}).get(job, 0)

    def allowance(self, role, job):
        """What the job may have spent by now: its share, spread over the day."""
        share = self.plan(role, job)
        if role == "voice" and job == "works":            # chatty days come out of works
            share -= max(0, self.spent("voice", "chat") - self.plan("voice", "chat"))
        return max(0, share) * self.day_fraction() + config.PACER_SLACK

    # ---------- asking, booking, settling ----------
    def may(self, role, job, est):
        why = None
        if job in PACED:
            if job in SHARED and self.spent(role, job) + est > self.allowance(role, job):
                why = "share"
            elif job in GAPPED and time.time() - self.last.get(role, 0) < config.PACER_CALL_GAP:
                why = "gap"
            elif self.life.brain.minute_tokens(role) + est > minute_safe():
                why = "minute"
        if why:
            _, later = self._book()
            later[job] = later.get(job, 0) + 1
            self.said_later[(job, why)] = self.said_later.get((job, why), 0) + 1
            return False
        return True

    def book(self, role, job, est):
        tokens, _ = self._book()
        r = tokens.setdefault(role, {})
        r[job] = r.get(job, 0) + est
        if job in GAPPED:
            self.last[role] = time.time()
        return (tokens, role, job, est)

    @staticmethod
    def settle(ticket, actual=None):
        """The call came back (actual tokens) or failed (None: nothing spent)."""
        tokens, role, job, est = ticket
        r = tokens.setdefault(role, {})
        r[job] = max(0, r.get(job, 0) - est + (int(actual) if actual else 0))

    def keep_quick(self):
        """Quick tokens the other quick jobs will still want today, kept out of routine thinking's pace."""
        left = 1 - self.day_fraction()
        return sum(max(0, min(share - self.spent("quick", job), share * left))
                   for job, share in config.TOKEN_PLAN["quick"].items())

    @staticmethod
    def estimate(prompt, max_tokens):
        return len(prompt) // 3 + max_tokens // 2


# ---------- what a real day cost (--budget) ----------
JOB_NAMES = {"THINK": "thoughts", "READING.": "reading", "INQUIRY: NOTES": "inquiry notes", "INQUIRY: WRITE-UP": "write-ups",
             "WRITING: PART": "writing", "WRITING: PLAN": "planning", "WRITING: FINISH": "endings",
             "WRITING: REVISE": "revising", "WRITING: LETTER": "letters", "ART: PLAN": "art plans",
             "ART: FINISH": "art endings", "CONTEMPLATE": "pondering", "DESIGN SOMETHING TO BUILD": "designs",
             "THE WEEK IN REVIEW": "week reviews", "A MOMENT TO REFLECT": "reflecting", "NIGHTLY": "nights",
             "WEEKEND DREAM": "dreams", "EVOLVE": "evolving", "WEEKEND IDENTITY REVIEW": "identity",
             "Aaron is talking": "chat", "A MESSAGE IN A BOTTLE": "bottles", "NAME YOURSELF": "naming",
             "MAKE SOMETHING": "making (old)"}


def report(day=None):
    """Print what each model spent on a day (today by default), by job, from data/groq_calls.log:
    calls, real tokens, and the estimates the pacer planned with (calls logged from 2026-11-27 on),
    so you can see whether the estimates run high or low."""
    import re
    from datetime import date
    from brain import OfflineBrain
    day = day or date.today().isoformat()
    marks = OfflineBrain.MARKS
    stats, refused = {}, {}
    for path in (config.CALL_LOG_FILE.with_name(config.CALL_LOG_FILE.name + ".1"), config.CALL_LOG_FILE):
        try:
            parts = path.read_text(encoding="utf-8", errors="replace").split("=" * 78)
        except OSError:
            continue
        for i in range(1, len(parts) - 1, 2):
            head, body = parts[i], parts[i + 1]
            if not head.strip().startswith(day):
                continue
            role = re.search(r"role=(\w+)", head)
            role = role.group(1) if role else "?"
            if "not sent" in body:
                refused[role] = refused.get(role, 0) + 1
                continue
            tok = re.search(r"tokens=(\d+)", head)
            if not tok:
                continue
            est = re.search(r"est=(\d+)", head)
            mark = next((k for k in marks if k in body), "THINK")
            job = JOB_NAMES.get(mark, mark.strip(".").lower())
            s = stats.setdefault(role, {}).setdefault(job, [0, 0, 0, 0])
            s[0] += 1
            s[1] += int(tok.group(1))
            if est:
                s[2] += int(est.group(1))
                s[3] += int(tok.group(1))
    if not stats:
        print(f"No calls logged on {day} (the log is {config.CALL_LOG_FILE}).")
        return
    usable = config.DEFAULT_LIMITS["tpd"] * config.BUDGET_SAFETY
    print(f"What each model spent on {day} (from {config.CALL_LOG_FILE.name}), of about {usable / 1000:.0f}k usable each:")
    for role in ("quick", "voice", "deep"):
        jobs = stats.get(role, {})
        total = sum(v[1] for v in jobs.values())
        plan = config.TOKEN_PLAN.get(role, {})
        print(f"\n  {role}: {total / 1000:.1f}k in {sum(v[0] for v in jobs.values())} calls"
              + (f"   ({refused[role]} not sent: budget or busy)" if refused.get(role) else ""))
        for job, (n, tok, est, matched) in sorted(jobs.items(), key=lambda kv: -kv[1][1]):
            ratio = f"   real/estimate {matched / est:.2f}" if est else ""
            print(f"    {job:<14} {tok / 1000:6.1f}k  {n:3d} calls  ~{tok // n} each{ratio}")
        if plan:
            print("    planned shares: " + ", ".join(f"{j} {v // 1000}k" for j, v in plan.items()))
