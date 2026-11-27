"""The travelling peddler: a small economy.

Every Wednesday from 10:00 to 15:00 a peddler parks a cart by the farm path. The creature
sells what it would otherwise throw out in a clear-out (junk, the excess of things, spare
treasures) for coins, and buys what it needs: parts for its current project, things it has
asked Aaron for (the request is then closed), or something it fancies. Requests to Aaron
still happen for anything the peddler doesn't carry.

world.d["peddler"] = {"day": iso, "stock": {item: price}, "sold": n, "bought": [...]}
world.d["coins"] = how many coins it has.
"""

import random

import config

DAY = 2                       # Wednesday
HOURS = (10, 15)
SPOT = (7, 8)                 # the cart, beside the farm path (blocked while it's here)
WARES = {"string": 3, "glass jar": 4, "rope": 5, "bellows": 9, "a tiny hat": 6, "pumpkin seeds": 2,
         "strawberry seeds": 2, "blueberry seeds": 2, "sunflower seeds": 2, "clay": 1, "feather": 1,
         "a marble": 3, "a ribbon": 2, "fish hook": 6, "suspicious map": 7, "bag of sweets": 3}
ALWAYS = ["string", "glass jar", "bag of sweets"]   # the basics (and a treat) are always in stock
TREASURE_PRICE = {"gem": 6, "golden carp": 8, "fossil": 5, "suspicious old hat": 3, "old boot": 1,
                  "copper ingot": 3, "iron ingot": 4}
LINES = ["Finest wares this side of the pond!", "Everything must go. Except me. I stay.",
         "Buttons? I'll take buttons.", "That boot? I know a fellow who collects boots.",
         "No refunds. No questions. Some answers.", "Ah, my favourite customer. Don't tell the others."]


def here(world, clock):
    """Is the peddler on the farm right now?"""
    if not config.PEDDLER:
        return False
    now = clock.now()
    return now.weekday() == DAY and HOURS[0] <= now.hour < HOURS[1]


def arrive(world, day_iso):
    """New stock for the day. Called each morning; only Wednesdays bring the cart."""
    stock = {k: WARES[k] for k in ALWAYS}
    for k in random.sample([k for k in WARES if k not in ALWAYS], 4):
        stock[k] = WARES[k]
    world.d["peddler"] = {"day": day_iso, "stock": stock, "sold": 0, "bought": []}


def price_of(item):
    """What the peddler pays for something."""
    return TREASURE_PRICE.get(item, 1)


def describe(world, clock):
    if not config.PEDDLER:
        return ""
    p = world.d.get("peddler") or {}
    if not here(world, clock) or p.get("day") != clock.now().date().isoformat():
        return f"A travelling peddler visits on Wednesdays. You have {world.d.get('coins', 0)} coins."
    wares = ", ".join(f"{k} ({v})" for k, v in p["stock"].items())
    return (f"The travelling peddler is here today, selling: {wares}. You have {world.d.get('coins', 0)} coins; "
            f"the peddler buys your spare things.")
