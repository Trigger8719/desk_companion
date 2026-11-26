"""How it imagines itself. Words only: nothing here changes how it's drawn.

Nothing about its species is decided up front. It hatches as a wobbly blob, and:

* Each night (part of the sleep call, a few extra tokens): it writes a short note
  on how it thinks it should look, or how it feels it has changed.
* Each weekend (after the dream, when there are more tokens to spare): it reads
  the week's notes and writes a full description of what it now imagines itself
  to be. Saved in creations/identity/, for you to sculpt appearance.json from.
"""

def fresh_form():
    return {
        "description": "A soft, wobbly shape with one bright eye. I don't know what I am yet.",
        "kind": None,       # what it thinks it is, in its own words (weekend)
        "notes": [],        # this week's nightly notes: [{"day", "text"}]
        "reviews": [],      # weekend descriptions: [{"day", "kind", "review", "description"}]
    }


def form(state):
    """The form in a saved state, filled in for older saves (earlier drawing fields are dropped)."""
    f = state.get("form")
    if not isinstance(f, dict):
        f = state["form"] = fresh_form()
    for k in [k for k in f if k not in fresh_form()]:
        del f[k]
    for k, v in fresh_form().items():
        f.setdefault(k, v)
    if not isinstance(f["notes"], list):
        f["notes"] = []
    return f


def _text(v, n):
    if isinstance(v, str) and v.strip() and v.strip().lower() not in ("null", "none"):
        return v.strip()[:n]
    return None


def describe_body(f):
    """One line for the daily prompts, so it knows what it thinks it looks like."""
    latest = f" Lately: {f['notes'][-1]['text']}" if f["notes"] else ""
    return (f"How you imagine your body: {f['description']}{latest} "
            f"What you think you are: {f['kind'] or 'not sure yet'}.")


def week_notes(f):
    return "\n".join(f"{n['day']}: {n['text']}" for n in f["notes"]) or "(no notes yet this week)"


def add_note(f, text, day_iso):
    text = _text(text, 500)
    if text:
        f["notes"] = (f["notes"] + [{"day": day_iso, "text": text}])[-10:]
    return text


def weekend(f, d, day_iso):
    """Apply the weekend description. Returns the review entry, or None if it said nothing."""
    desc = _text(d.get("description"), 1500)
    if not desc:
        return None
    entry = {"day": day_iso, "kind": _text(d.get("kind"), 60) or f["kind"],
             "review": _text(d.get("review"), 600) or "", "description": desc, "notes": list(f["notes"])}
    f["description"], f["kind"] = desc, entry["kind"]
    f["reviews"] = (f["reviews"] + [{k: v for k, v in entry.items() if k != "notes"}])[-12:]
    f["notes"] = []
    return entry
