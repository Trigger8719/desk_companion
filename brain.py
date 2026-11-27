"""The brain: talks to Groq within the free-plan limits.

* Three roles (quick / voice / deep) are mapped onto whatever models your key has.
* Every call is checked against a per-model budget (requests and tokens, per
  minute and per day) before it is sent. Groq's rate-limit headers update the
  budget with your real limits.
* Always returns a dict; bad JSON is salvaged rather than crashing.
"""

import json
import os
import random
import re
import threading
import time
import urllib.error
import urllib.request
from datetime import date, datetime

import config


class BrainError(Exception):
    pass


class OutOfBudget(BrainError):
    pass


# ----------------------------------------------------------------------------
# Budget tracking
# ----------------------------------------------------------------------------
class Budget:
    """Per-model request/token accounting, persisted so restarts don't reset it."""

    def __init__(self):
        self.lock = threading.Lock()
        self.models = {}
        try:
            with open(config.BUDGET_FILE, encoding="utf-8") as f:
                self.models = json.load(f)
        except (OSError, json.JSONDecodeError):
            self.models = {}

    def save(self):
        with self.lock:
            config.DATA_DIR.mkdir(parents=True, exist_ok=True)
            with open(config.BUDGET_FILE, "w", encoding="utf-8") as f:
                json.dump(self.models, f, indent=1)

    def _get(self, model):
        today = date.today().isoformat()
        m = self.models.setdefault(model, {
            "day": today, "req_day": 0, "tok_day": 0, "limits": dict(config.DEFAULT_LIMITS),
            "minute": [], "remaining_req": None, "pause_until": 0})
        m.setdefault("pause_until", 0)
        if m["day"] != today:
            m.update(day=today, req_day=0, tok_day=0, remaining_req=None)
        now = time.time()
        m["minute"] = [x for x in m["minute"] if now - x[0] < 60]
        return m

    def check(self, model, est_tokens, reserve=0):
        """0 if affordable now; seconds to wait if a per-minute limit blocks;
        raises OutOfBudget if today's allowance is gone."""
        with self.lock:
            m = self._get(model)
            L, safe = m["limits"], config.BUDGET_SAFETY
            if m["req_day"] + 1 > L["rpd"] * safe or (m["remaining_req"] is not None and m["remaining_req"] < 5):
                raise OutOfBudget(f"{model}: daily request limit reached")
            if m["tok_day"] + est_tokens > L["tpd"] * safe - reserve:
                raise OutOfBudget(f"{model}: daily token budget used up")
            now = time.time()
            if m["pause_until"] > now:
                return m["pause_until"] - now
            minute_tok = sum(x[1] for x in m["minute"])
            if len(m["minute"]) + 1 > L["rpm"] * safe or minute_tok + est_tokens > L["tpm"] * safe:
                oldest = min((x[0] for x in m["minute"]), default=now)
                return max(1.0, 60 - (now - oldest))
            return 0

    def pause(self, model, seconds):
        with self.lock:
            self._get(model)["pause_until"] = time.time() + seconds

    def record(self, model, tokens, headers=None):
        with self.lock:
            m = self._get(model)
            m["req_day"] += 1
            m["tok_day"] += tokens
            m["minute"].append((time.time(), tokens))
            if headers:
                def num(name):
                    try:
                        return int(float(headers.get(name)))
                    except (TypeError, ValueError):
                        return None
                if num("x-ratelimit-limit-requests"):
                    m["limits"]["rpd"] = num("x-ratelimit-limit-requests")
                if num("x-ratelimit-limit-tokens"):
                    m["limits"]["tpm"] = num("x-ratelimit-limit-tokens")
                m["remaining_req"] = num("x-ratelimit-remaining-requests")
        self.save()

    def minute_tokens(self, model):
        with self.lock:
            return sum(x[1] for x in self._get(model)["minute"])

    def tokens_left(self, model, reserve=0):
        with self.lock:
            m = self._get(model)
            return max(0, m["limits"]["tpd"] * config.BUDGET_SAFETY - reserve - m["tok_day"])

    def fraction_left(self, model):
        with self.lock:
            m = self._get(model)
            return max(0.0, 1 - m["tok_day"] / (m["limits"]["tpd"] * config.BUDGET_SAFETY))


# ----------------------------------------------------------------------------
# Call log: what was sent to the model and what came back
# ----------------------------------------------------------------------------
_log_lock = threading.Lock()


def log_call(role, model, payload, *, raw=None, parsed=None, tokens=None, secs=None, error=None, attempt=None, est=None):
    """Append one readable entry to data/groq_calls.log. Never includes the API key
    (it only travels in the request header, which isn't logged)."""
    if not config.CALL_LOG:
        return
    bar = "=" * 78
    head = f"{datetime.now():%Y-%m-%d %H:%M:%S}  role={role}  model={model}"
    if tokens is not None:
        head += f"  tokens={tokens}"
    if est is not None:
        head += f"  est={est}"
    if secs is not None:
        head += f"  {secs:.1f}s"
    if attempt:
        head += f"  ({attempt})"
    out = [bar, head + ("  ERROR" if error else ""), bar]
    if payload:
        params = {k: v for k, v in payload.items() if k != "messages"}
        out.append("params: " + json.dumps(params))
        for m in payload.get("messages", []):
            out.append(f"--- {m['role'].upper()} ---")
            out.append(str(m["content"]).rstrip())
    if error is not None:
        out += ["--- ERROR ---", str(error)]
    if raw is not None:
        out += ["--- REPLY (raw) ---", str(raw).rstrip()]
    if parsed is not None:
        out += ["--- REPLY (parsed) ---",
                json.dumps({k: v for k, v in parsed.items() if not k.startswith("_")}, indent=1, ensure_ascii=False)]
    text = "\n".join(out) + "\n\n"
    with _log_lock:
        try:
            config.DATA_DIR.mkdir(parents=True, exist_ok=True)
            path = config.CALL_LOG_FILE
            if path.exists() and path.stat().st_size > config.CALL_LOG_MAX_BYTES:
                os.replace(path, path.with_name(path.name + ".1"))
            with open(path, "a", encoding="utf-8") as f:
                f.write(text)
        except OSError:
            pass                       # logging must never break the creature


# ----------------------------------------------------------------------------
# JSON salvage
# ----------------------------------------------------------------------------
def parse_json(text):
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text).strip()
    try:
        out = json.loads(text)
        return out if isinstance(out, dict) else {"thought": str(out)}
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start != -1 and end > start:
            try:
                return json.loads(text[start:end + 1])
            except json.JSONDecodeError:
                pass
    return {"thought": text[:300], "reply": text[:300]}


# ----------------------------------------------------------------------------
# Groq
# ----------------------------------------------------------------------------
class GroqBrain:
    NOT_CHAT = ("whisper", "guard", "orpheus", "tts", "playai", "safeguard", "distil", "compound")

    def __init__(self, api_key):
        self.api_key = api_key
        self.budget = Budget()
        self.roles = {}
        self.available = []
        self.no_extras = set()     # models that rejected optional params
        self.rejected = {}

    def _request(self, url, payload=None):
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        req = urllib.request.Request(url, data=data, method="POST" if data else "GET", headers={
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "User-Agent": "desk-companion/0.2",   # Cloudflare dislikes Python's default
        })
        try:
            with urllib.request.urlopen(req, timeout=config.REQUEST_TIMEOUT) as resp:
                return json.loads(resp.read().decode("utf-8")), resp.headers
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", errors="replace")[:400]
            if e.code == 429:
                retry = e.headers.get("retry-after")
                raise RateLimited(float(retry) if retry and retry.replace(".", "", 1).isdigit() else 60)
            if e.code == 401:
                raise BrainError("Groq rejected the API key (401)")
            raise BrainError(f"HTTP {e.code}: {body}")
        except urllib.error.URLError as e:
            raise BrainError(f"network problem: {e.reason}")
        except (TimeoutError, OSError) as e:
            raise BrainError(f"network problem: {e}")

    def list_models(self):
        result, _ = self._request(config.GROQ_MODELS_URL)
        return sorted(m["id"] for m in result.get("data", []))

    def _works(self, model, cache):
        """Groq can list models a key isn't allowed to use, so try a 1-token call."""
        if model not in cache:
            try:
                self._request(config.GROQ_URL, {"model": model, "max_tokens": 1,
                                                "messages": [{"role": "user", "content": "hi"}]})
                cache[model] = True
            except RateLimited:
                cache[model] = True      # exists, just busy
            except BrainError as e:
                cache[model] = False
                self.rejected[model] = str(e)[:120]
        return cache[model]

    def setup(self):
        """Map roles onto models this key can really use. Returns a description."""
        self.available = self.list_models()
        chat = [m for m in self.available if not any(x in m.lower() for x in self.NOT_CHAT)]
        self.rejected, works = {}, {}
        for role, prefs in config.ROLE_PREFERENCES.items():
            forced = os.environ.get(f"DESK_COMPANION_MODEL_{role.upper()}")
            order = ([forced] if forced else []) + prefs + chat
            choice = next((m for m in order if m in chat and self._works(m, works)), None)
            if not choice:
                raise BrainError("none of this key's models accepted a test message: "
                                 + "; ".join(f"{m}: {e}" for m, e in self.rejected.items()))
            self.roles[role] = choice
        desc = ", ".join(f"{r}={m}" for r, m in self.roles.items())
        if self.rejected:
            desc += "  (skipped, not usable with this key: " + ", ".join(self.rejected) + ")"
        return desc

    def _candidates(self, role):
        """The role's own model first, then the other roles' models as overflow."""
        out = []
        for m in [self.roles.get(role)] + list(self.roles.values()):
            if m and m not in out:
                out.append(m)
        return out

    def _payload(self, model, system, messages, max_tokens):
        p = {"model": model, "temperature": config.TEMPERATURE, "max_tokens": max_tokens,
             "messages": [{"role": "system", "content": system}] + messages,
             "response_format": {"type": "json_object"}}
        if model not in self.no_extras:
            if "gpt-oss" in model:
                p["reasoning_effort"] = "low"     # a small creature, not a philosopher
            elif "qwen" in model:
                p["reasoning_format"] = "hidden"
        return p

    def think(self, role, system, messages, wait=True, max_tokens=None, spare=False):
        """Ask for a JSON object. Respects budgets; may overflow to another model.
        spare=True (works.py: spending what's left over) keeps the deep model's reserve
        for sleep and dreams even on a deep call."""
        max_tokens = max_tokens or config.MAX_TOKENS.get(role, 900)
        est = (len(system) + sum(len(m["content"]) for m in messages)) // 3 + max_tokens // 2
        last_error = None
        for model in self._candidates(role):
            # The deep model keeps a reserve for sleep and dreams.
            reserve = config.DEEP_RESERVE_TOKENS if (model == self.roles.get("deep") and (role != "deep" or spare)) else 0
            try:
                delay = self.budget.check(model, est, reserve)
            except OutOfBudget as e:
                last_error = e
                log_call(role, model, None, error=f"not sent: {e}")
                continue
            if delay:
                if not wait or delay > 30:
                    last_error = BrainError(f"{model} busy for {delay:.0f}s")
                    log_call(role, model, None, error=f"not sent: {last_error}")
                    continue
                time.sleep(delay)
            try:
                return self._call(model, system, messages, max_tokens, role)
            except RateLimited as e:
                self.budget.pause(model, e.seconds)
                last_error = e
            except BrainError as e:
                last_error = e
                if not ("model_not_found" in str(e) or "does not exist" in str(e)):
                    raise
        raise last_error or OutOfBudget("no model available")

    def _call(self, model, system, messages, max_tokens, role="?"):
        payload = self._payload(model, system, messages, max_tokens)
        result = headers = None
        t0 = time.time()
        for attempt in range(3):
            try:
                result, headers = self._request(config.GROQ_URL, payload)
                break
            except RateLimited as e:
                log_call(role, model, payload, error=e, secs=time.time() - t0)
                raise
            except BrainError as e:
                msg = str(e)
                log_call(role, model, payload, error=e, secs=time.time() - t0, attempt=f"try {attempt + 1}")
                if "HTTP 400" in msg and "json" in msg.lower() and "response_format" in payload:
                    payload.pop("response_format")          # model fumbled JSON mode; parse loosely
                    continue
                if "HTTP 400" in msg and ("reasoning" in msg or "property" in msg or "support" in msg):
                    self.no_extras.add(model)               # drop optional params and retry
                    payload.pop("reasoning_effort", None)
                    payload.pop("reasoning_format", None)
                    continue
                raise
        if result is None:
            raise BrainError(f"{model}: request kept failing")
        tokens = (result.get("usage") or {}).get("total_tokens") or max_tokens
        self.budget.record(model, tokens, headers)
        raw = result["choices"][0]["message"].get("content") or ""
        out = parse_json(raw)
        est = (len(system) + sum(len(m["content"]) for m in messages)) // 3 + max_tokens // 2   # as pacer.estimate
        log_call(role, model, payload, raw=raw, parsed=out, tokens=tokens, secs=time.time() - t0, est=est)
        out["_model"], out["_tokens"] = model, tokens
        return out

    def think_interval(self, seconds_left_today, keep=0):
        """Gap between routine thoughts so the quick model's budget lasts the day, leaving
        `keep` tokens for what else is due on it today (works' notes). Chats use the voice
        model, so they don't eat into this."""
        model = self.roles.get("quick")
        if not model:
            return config.MAX_THINK_SECONDS
        reserve = config.DEEP_RESERVE_TOKENS if model == self.roles.get("deep") else 0
        calls_left = max(1, (self.budget.tokens_left(model, reserve) - keep) / 1600)
        return max(config.MIN_THINK_SECONDS, min(config.MAX_THINK_SECONDS, seconds_left_today / calls_left))

    def status(self):
        return {r: (m, self.budget.fraction_left(m)) for r, m in self.roles.items()}

    def minute_tokens(self, role):
        """Tokens this role's model used in the last minute (pacer.py)."""
        model = self.roles.get(role)
        return self.budget.minute_tokens(model) if model else 0

    def spent_today(self, role):
        model = self.roles.get(role)
        if not model:
            return 0
        with self.budget.lock:
            return self.budget._get(model)["tok_day"]


class RateLimited(BrainError):
    def __init__(self, seconds):
        super().__init__(f"rate limited, cooling off {seconds:.0f}s")
        self.seconds = seconds


# ----------------------------------------------------------------------------
# Offline fake brain, for testing without a key or spending budget
# ----------------------------------------------------------------------------
class OfflineBrain:
    THINGS = ["turnips", "the pond", "rain", "shiny pebbles", "the big oak", "mushrooms",
              "Tuesdays", "the colour teal", "worms", "sunflowers"]

    def __init__(self, delay=0.2, think_every=(25, 25)):
        self.roles = {"quick": "offline", "voice": "offline", "deep": "offline"}
        self.delay = delay
        self.think_every = think_every   # seconds between routine thoughts (low, high)
        self.mind = None                 # set by the simulation: then it answers like a real model
                                         # would for *this* creature, not at random
        self.usage = {}                  # day -> role -> tokens a real model would have used (estimated)
        self.peak = {}                   # role -> most tokens in any one minute of the working day
        self._minute = {}                # role -> (minute, tokens so far, which calls)
        self.peak_calls = {}             # role -> when the busiest minute was, and what was in it
        self.recent = {}                 # role -> [(time, tokens)] in the last minute (pacer.py)
        self.by_job = {}                 # role -> {job mark: tokens} over the whole run

    MARKS = ["ART: PLAN", "ART: FINISH", "WRITING: PLAN", "WRITING: PART", "WRITING: LETTER", "WRITING: FINISH", "INQUIRY: NOTES",
             "INQUIRY: WRITE-UP", "READING.", "A MOMENT TO REFLECT", "NIGHTLY", "WEEKEND DREAM", "EVOLVE",
             "WEEKEND IDENTITY REVIEW", "CONTEMPLATE", "DESIGN SOMETHING TO BUILD", "WRITING: REVISE",
             "THE WEEK IN REVIEW", "Aaron is talking", "MAKE SOMETHING", "RESEARCH.", "A MESSAGE IN A BOTTLE", "NAME YOURSELF"]

    @staticmethod
    def estimate(system, messages, max_tokens):
        """Tokens a real call like this would use: the prompt (about 3.6 characters a token)
        plus about 30% of the room given for the reply (real gpt-oss and qwen calls, hidden
        reasoning included, used 15-30%: this errs on the high side)."""
        return int((len(system) + sum(len(m["content"]) for m in messages)) / 3.6 + 0.3 * max_tokens)

    def _count(self, role, tokens, system=""):
        from datetime import datetime
        now = datetime.fromtimestamp(time.time())
        day = self.usage.setdefault(now.date().isoformat(), {})
        day[role] = day.get(role, 0) + tokens
        self.recent.setdefault(role, []).append((time.time(), tokens))
        job = self.by_job.setdefault(role, {})
        mark = next((k for k in self.MARKS if k in system), "THINK")
        job[mark] = job.get(mark, 0) + tokens
        if not config.WAKE_HOUR <= now.hour < config.SLEEP_HOUR:
            return                       # night's sleep calls queue behind Budget.check's per-minute limit
        stamp = now.strftime("%Y%m%d%H%M")
        m, n, what = self._minute.get(role, (None, 0, []))
        mark = next((k for k in self.MARKS if k in system), "THINK")
        n, what = (n + tokens, what + [mark]) if m == stamp else (tokens, [mark])
        self._minute[role] = (stamp, n, what)
        if n > self.peak.get(role, 0):
            self.peak[role] = n
            self.peak_calls[role] = f"{now:%a %H:%M} " + ", ".join(what)

    def setup(self):
        return "offline brain (no API calls)"

    def list_models(self):
        return ["offline"]

    def think_interval(self, seconds_left_today, keep=0):
        """Paced like the real brain: the quick model's day (as the estimates add up) spread
        over the rest of the day, less what's kept for works. think_every bounds it."""
        from datetime import datetime
        used = self.usage.get(datetime.fromtimestamp(time.time()).date().isoformat(), {}).get("quick", 0)
        left = config.DEFAULT_LIMITS["tpd"] * config.BUDGET_SAFETY - used - keep
        gap = seconds_left_today / max(1, left / 1600)
        return max(self.think_every[0], min(self.think_every[1], gap * random.uniform(0.8, 1.2)))

    def status(self):
        return {r: ("offline", 1.0) for r in self.roles}

    def minute_tokens(self, role):
        now = time.time()
        self.recent[role] = [x for x in self.recent.get(role, []) if now - x[0] < 60]
        return sum(x[1] for x in self.recent[role])

    def spent_today(self, role):
        from datetime import datetime
        return self.usage.get(datetime.fromtimestamp(time.time()).date().isoformat(), {}).get(role, 0)

    # --- standing in for a real model's judgement, when it can see the mind ---
    def _focus(self):
        """What a model would steer this creature towards: its mood, quirks, interests, passions."""
        if not self.mind:
            return random.choice(["farm", "explore", "create", "rest", "home", "read"])
        m, mind = self.mind.mood, self.mind
        q = lambda name, w: w if mind.has(name) else 0
        passion = 0.4 * len(mind.s.get("passions", []))
        score = {
            "farm":    0.3 + mind.interest("farming") + q("green_thumb", 0.8),
            "explore": 0.6 + 0.6 * m["curiosity"] + mind.interest("foraging") * 0.5 + q("hoarder", 0.6),
            # (+0.4: the real quick model picked "explore" far more than anything else, whoever it was)
            "create":  0.2 + 0.4 * m["happiness"] + mind.interest("art") + q("artist", 0.8) + passion * 0.5,
            "rest":    0.1 + (1 - m["energy"]),
            "home":    0.1 + 0.5 * m["grumpiness"] + q("homebody", 0.6),
            "build":   0.2 + mind.interest("building") + q("tinkerer", 0.8) + (0.5 if mind.s.get("project") else 0),
            "read":    0.2 + 0.6 * m["curiosity"] + mind.interest("reading") + q("bookworm", 0.8) + passion,
            "play":    0.1 + 0.8 * m["silliness"] + q("dancer", 0.6),
            "fish":    (0.2 + 0.4 * (1 - m["curiosity"]) + mind.interest("fishing") + q("angler", 0.8))
                       if self.world_has("rod") else 0.0,
            "cook":    (0.2 + 0.4 * (1 - m["energy"]) + mind.interest("cooking") + q("chef", 0.8))
                       if self.world_has("campfire", built=True) else 0.0,
        }
        keys = [k for k in score if score[k] > 0]
        return random.choices(keys, weights=[score[k] ** 2 for k in keys])[0]

    def world_has(self, effect, built=False):
        w = getattr(self, "world", None)
        if not w:
            return False
        return bool(w.builds(effect)) if built else w.has_tool(effect)

    def _night_interests(self):
        """Interest changes as the sleep model would give them: what it enjoyed, what it read."""
        if not self.mind:
            return {}
        from mind import ACTIVITY_INTEREST
        st, s, out = self.mind.s["stats"], self.mind.s, {}
        for act, mins in sorted(st["minutes"].items(), key=lambda kv: -kv[1])[:3]:
            topic = ACTIVITY_INTEREST.get(act)
            if topic and mins >= 10:
                out[topic] = round(max(-0.2, min(0.2, 0.3 * st["feel"].get(act, 0) / mins)), 2)
        today = (s.get("last_awake_day") or "")
        for rec in s.get("reading", {}).values():
            if rec.get("last") and time.strftime("%Y-%m-%d", time.localtime(rec["last"])) == today:
                for tag in rec.get("tags", [])[:2]:
                    out[tag] = out.get(tag, 0) + 0.15
        return dict(list(out.items())[:5])

    def think(self, role, system, messages, wait=True, max_tokens=None, spare=False):
        out = self._fake(system)
        tokens = self.estimate(system, messages, max_tokens or config.MAX_TOKENS.get(role, 900))
        self._count(role, tokens, system)
        payload = {"model": "offline", "messages": [{"role": "system", "content": system}] + messages}
        log_call(role, "offline", payload, parsed=out, tokens=tokens, secs=self.delay)
        out["_tokens"] = tokens
        return out

    def _fake_work(self, system, t):
        """Canned answers for works.py's prompts, shaped like a real model's."""
        if "ART: PLAN" in system:
            colours = re.search(r"only use\s+these colours: ([^.]+)\.", system)
            names = [c.strip() for c in colours.group(1).split(",")] if colours else ["grey"]
            size = re.search(r"on a (\d+) x (\d+) canvas", system)
            cw, ch = (int(size.group(1)), int(size.group(2))) if size else (32, 24)
            shp = [{"shape": "rect", "x": 0, "y": ch * 0.6, "w": cw, "h": ch * 0.4, "colour": names[0]}]
            for _ in range(random.randint(8, 20)):
                c = random.choice(names)
                kind = random.choice(["circle", "rect", "line", "triangle", "oval"])
                x, y = random.uniform(2, cw - 4), random.uniform(2, ch - 4)
                shp.append({"shape": kind, "x": x, "y": y, "r": random.uniform(1, 4), "w": random.uniform(2, 8),
                            "h": random.uniform(2, 6), "x1": x, "y1": y, "x2": x + random.uniform(-6, 6),
                            "y2": y + random.uniform(-6, 6), "width": 1, "colour": c,
                            "points": [[x, y], [x + 3, y + 5], [x - 3, y + 5]]})
            return {"subject": t, "capture": f"how {t} feels at dusk", "title": f"Study of {t}", "shapes": shp,
                    "wish": random.choice([None, "green", "white", "orange"]), "thought": "Hmm. Yes."}
        if "ART: FINISH" in system:
            return {"title": f"{t}, again", "caption": f"{t}, as I see it", "verdict": random.choice(
                ["It's a masterpiece. Obviously.", "The left side is a mistake. I'm keeping it.", "Hm. Needs more teal."]),
                    "next_idea": {"kind": random.choice(["painting", "drawing", "sculpture", "poem"]),
                                  "about": f"another go at {t}"} if random.random() < 0.4 else None}
        if "WRITING: PLAN" in system:
            n = int(re.search(r"\[(\d+) short lines", system).group(1)) if re.search(r"\[(\d+) short lines", system) else 3
            return {"title": f"The {t} affair", "topic": t, "premise": f"Something odd happens with {t}.",
                    "outline": [f"part {i + 1}: {random.choice(['trouble', 'a twist', 'a chase', 'a nap', 'the truth'])}"
                                for i in range(n)], "thought": "This one's going to be good."}
        if "WRITING: PART" in system:
            return {"text": f"And then {t} did the unthinkable. " * random.randint(4, 12),
                    "summary": f"{t} does something unthinkable", "thought": "Hm. Not bad."}
        if "WRITING: LETTER" in system:
            return {"to": random.choice(["Aaron", "Aaron", "the moon", "the ducks"]), "title": f"about {t}",
                    "text": f"Dear you,\n\nI have been thinking about {t}. That is all.\n\nYours, me",
                    "thought": "Sent with feeling."}
        if "WRITING: FINISH" in system:
            return {"text": f"And {t} was never the same again.", "blurb": f"A tale of {t}.",
                    "thought": "Done!", "next_idea": {"kind": random.choice(["story", "question", "poem"]),
                                                    "about": f"what happened to {t} afterwards"}
                    if random.random() < 0.5 else None}
        if "INQUIRY: NOTES" in system:
            return {"note": f"It says something about {t}, I think.", "answer_so_far": f"It's {t}, probably.",
                    "next": f"{t} history" if random.random() < 0.6 else None,
                    "wonder": f"does {t} know about this?" if random.random() < 0.4 else None, "thought": "Hmm!"}
        if "INQUIRY: WRITE-UP" in system:
            return {"title": f"On {t}, conclusively", "topic": t,
                    "content": f"I asked a question. I looked into it. It was {t} all along. " * 5,
                    "finding": f"{t} explains more than you'd think.",
                    "follow_ups": [f"but what about {random.choice(self.THINGS)}?"], "thought": "Science!"}
        return None

    VOICES = {"sarcastic": "deadpan, slow sighs, compliments that are secretly insults",
              "curmudgeon": "grand complaints, long words, outraged at small things",
              "irreverent": "giggly, made-up words, never finishes a sentence properly",
              "pompous": "lectures everyone, gets facts wrong with total confidence",
              "absurdist": "drifts into odd theories, talks to objects as equals"}
    PHRASES = ["Riveting.", "Unbelievable. Truly.", "Science demands it!", "Don't tell the ducks.",
               "As I have always said.", "Well, that's ominous.", "Splendiferous!", "Hmph. Typical.",
               "The turnips are watching.", "I meant to do that."]

    @staticmethod
    def _stance(t):
        return random.choice([f"{t} is underrated", f"{t} is mostly nonsense", f"nobody really understands {t}",
                              f"{t} is lonelier than it looks", f"{t} is better in the rain", f"{t} is secretly about time"])

    def _sheet_edit(self, many=False):
        """Canned edits to the character sheet, as a real model might make them."""
        out = {}
        if random.random() < (0.9 if many else 0.35):
            out["catchphrases"] = random.sample(self.PHRASES, 2)
        if random.random() < (0.8 if many else 0.3):
            out["preoccupation"] = f"{random.choice(self.THINGS)}, mostly"
        if random.random() < (0.6 if many else 0.2):
            out["running_jokes"] = [f"blaming {random.choice(self.THINGS)} for everything"]
        if random.random() < (0.5 if many else 0.15):
            out["lately"] = random.choice(["a bit braver", "suspicious of the weather", "fonder of the pond",
                                           "more dramatic than usual"])
        return out

    @staticmethod
    def _nudge(size):
        """A small random personality nudge, either way: always pushing one trait would
        make every simulated creature drift the same way, which real models don't."""
        keys = random.sample(["happiness", "grumpiness", "silliness", "curiosity"], random.randint(1, 2))
        return {k: round(random.uniform(-size, size), 3) for k in keys}

    def _fake(self, system):
        time.sleep(self.delay)
        t = random.choice(self.THINGS)
        if self.mind and self.mind.s.get("passions") and random.random() < 0.6:
            t = random.choice(self.mind.s["passions"])     # a real model leans on what it loves
        work = self._fake_work(system, t)
        if work:
            if ("WRITE-UP" in system or "WRITING: FINISH" in system) and random.random() < 0.5:
                work["view"] = self._stance(t) if "WRITE-UP" in system else {"topic": t, "stance": self._stance(t)}
            return work
        if "WRITING: REVISE" in system:
            n = len(re.findall(r"^\[\d+\]", system, re.M)) or 1
            return {"part": random.randint(1, n), "text": f"(rewritten) It was mostly about {t}, in the end. " * 12,
                    "note": f"too much {t}, not enough feeling", "thought": "Better. I think."}
        if "THE WEEK IN REVIEW" in system:
            titles = re.findall(r"^- \w+ '(.+?)'", system, re.M)
            return {"note": f"A week of {t}. Some of it worked. The rest was a learning experience. " * 4,
                    "best": random.choice(titles) if titles else None, "weakest": None,
                    "lessons": random.sample([f"less {t}", "shorter endings", "trust the first line",
                                              "say what I mean", "more weather"], 2),
                    "next": [{"kind": "poem", "about": f"what I got wrong about {t}"}], "thought": "Not bad. Not bad."}
        if "CONTEMPLATE" in system:
            topic = re.search(r"think properly about (.+?)\.\n", system)
            topic = topic.group(1) if topic else t
            held = re.search(r'thought so far: "(.+?)"', system)
            verdict = random.choices(["hold", "firmer", "softer", "revise", "drop"], [3, 3, 2, 1.5, 0.3])[0] \
                if held else "revise"
            return {"verdict": verdict, "stance": self._stance(topic) if verdict == "revise" or not held else held.group(1),
                    "why": f"because of everything I know about {topic}, which is some", "would_change":
                    f"a really good argument about {topic}, with pictures", "thought": f"Hmm. {topic.capitalize()}.",
                    "say": random.choice(["", "", f"Aaron, I've been thinking about {topic}."]),
                    "idea": {"kind": random.choice(["essay", "letter", "question"]), "about": f"why {self._stance(topic)}"}
                    if random.random() < 0.3 else None}
        if "DESIGN SOMETHING TO BUILD" in system:
            effect = random.choice(["seat", "beauty", "bird_feeder", "lantern", "storage", "scarecrow"])
            return {"name": f"{t.split()[-1]} {random.choice(['tower', 'nook', 'arch', 'house', 'shrine', 'perch'])}"
                            f"{random.randint(1, 99)}",
                    "desc": f"a little something for {t}", "effect": effect, "wish": random.choice([None, f"to sing about {t}"]),
                    "place": random.choice(["garden", "pond", "farm", "house"]),
                    "materials": {"wood": random.randint(2, 5), random.choice(["stone", "twig", "clay", "string"]): 2},
                    "sessions": random.randint(2, 5),
                    "shapes": [{"shape": "rect", "x": 4, "y": 6, "w": 8, "h": 10, "colour": "brown"},
                               {"shape": "triangle", "points": [[3, 6], [13, 6], [8, 1]], "colour": "red"},
                               {"shape": "circle", "x": 8, "y": 10, "r": 2, "colour": "yellow"}],
                    "letter": f"Dear Aaron, I have had an idea. It is about {t}. Please may I build it? It would be "
                              f"wonderful and only a bit wobbly.", "thought": "I hope he says yes."}
        if "NAME YOURSELF" in system:
            manner = next((m for m in self.VOICES if m in system), "irreverent")
            return {"name": random.choice(["Pib", "Wobble", "Nib", "Sprocket"]),
                    "first_thought": "Oh! Grass! Is this all mine?", "colour": "teal",
                    "voice": self.VOICES[manner], "catchphrases": random.sample(self.PHRASES, 1),
                    "pet_peeves": [random.choice(["wet feet", "loud birds", "turnips with attitude"])]}
        if "NIGHTLY" in system:
            return {"diary": f"Today I mostly thought about {t}. It was a day.",
                    "core_memories": [f"The day I spent thinking about {t}"],
                    "drop_memories": [], "temperament_nudge": self._nudge(0.05),
                    "add_trait": f"slightly obsessed with {t}", "remove_trait": None,
                    "interests": self._night_interests(),
                    "sheet": self._sheet_edit(),
                    "self_story": f"I am a small creature who lives on a farm and thinks about {t}.",
                    "tomorrow_wish": f"find more {t}",
                    "appearance": random.choice([
                        f"I think something should be sprouting on top of me, something to do with {t}.",
                        "I feel longer at the back today, like a tail is thinking about arriving.",
                        "Nothing new. Still wobbly. I like the wobble, actually."])}
        if "WEEKEND IDENTITY REVIEW" in system:
            return {"review": f"All week I kept drifting towards {t}. I think I'm keeping it.",
                    "kind": random.choice(["a pond sprite, maybe", "some sort of moss-cat", "still not sure"]),
                    "description": f"I'm round and soft, the colour of pond water, with one big eye at the front. "
                                   f"A small green sprout has started on top of my head and it leans towards "
                                   f"{t}. My back end is getting longer, almost a tail. I still wobble when I "
                                   f"walk, but less than I used to."}
        if "WEEKEND DREAM" in system:
            return {"title": f"The {t} that sang", "feeling": "wistful",
                    "dream": f"I dreamt the {t} grew legs and sang to me under a purple moon."}
        if "EVOLVE" in system:
            return {"add_quirk": random.choice(["artist", "green_thumb", "bookworm", "tinkerer", "dancer"]),
                    "remove_quirk": None,
                    "new_obsession": t, "temperament_nudge": self._nudge(0.1),
                    "add_trait": f"dreams about {t}",
                    "self_story": f"After a long dream I woke up caring a lot about {t}.",
                    "monday_greeting": f"I had the strangest dream about {t}!",
                    "manner": random.choice([None, None, None, "sarcastic", "absurdist", "pompous"]),
                    "core_memories": [f"I dreamt about {t} all weekend"]}
        if "Aaron is talking" in system:
            return {"reply": f"Hm. That reminds me of {t}.", "mood_shift": {"happiness": 0.05},
                    "opinion": {"thing": t, "feeling": "like", "strength": 0.3},
                    "memory": f"Aaron chatted and I thought of {t}", "importance": 0.4}
        if "READING." in system:
            return {"takeaway": f"Books are mostly about {t}, if you squint.", "thought": "Huh!",
                    "say": "Aaron, did you know this?" if random.random() < 0.5 else "",
                    "question": f"Does {t} know about this?", "mood_shift": {"curiosity": 0.05},
                    "view": {"topic": t, "stance": self._stance(t)} if random.random() < 0.25 else None}
        if "A MOMENT TO REFLECT" in system:
            return {"thought": f"Well. That changes things about {t}.", "sheet": self._sheet_edit(many=True),
                    "temperament": self._nudge(0.05),
                    "opinion": {"thing": t, "feeling": random.choice(["like", "dislike"]), "strength": 0.3}}
        if "A MESSAGE IN A BOTTLE" in system:
            return {"from": random.choice(["a lost sailor", "a frog with ambitions", "the moon", "nobody, apparently"]),
                    "note": f"If you are reading this, I have been thinking about {t} for a very long time. "
                            f"Please do not tell the ducks.", "reaction": "Well. That's ominous."}
        if "MAKE SOMETHING" in system:
            return {"kind": "poem", "title": f"Ode to {t}", "topic": t,
                    "content": f"O {t},\nyou are there,\nand so am I.", "thought": "I made a thing!"}
        if "RESEARCH." in system:
            return {"kind": "field notes", "title": f"On {t}", "topic": t,
                    "content": f"Day 1. Observed {t}. Day 2. Still {t}.",
                    "finding": f"{t} is more interesting than it looks.", "thought": "Science!"}
        out = {"focus": self._focus(),
               "thought": f"Hmm. {t}.", "mood_shift": {"curiosity": random.uniform(-0.05, 0.08)}}
        if random.random() < 0.3:
            out["say"] = f"Aaron! Have you considered {t}?"
        if random.random() < 0.4:      # roughly mood-congruent, like the real models are asked to be
            low = any(w in system for w in ("glum", "cranky", "grumpy", "bored"))
            out["opinion"] = {"thing": t, "feeling": "dislike" if random.random() < (0.7 if low else 0.3) else "like",
                              "strength": 0.4}
        if random.random() < 0.5:
            out["plant"] = random.choice(["turnip", "carrot", "strawberry", "pumpkin", "sunflower"])
        if random.random() < 0.1:
            out["request"] = {"item": random.choice(["string", "glass jar", "a tiny hat"]), "qty": 1,
                              "reason": "I just really want one."}
        return out
