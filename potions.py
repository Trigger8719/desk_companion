"""What its brews do: comic and temporary. Drawn as effects over the creature (render.py), so
appearance.json stays yours.

Each effect: (minutes it lasts, what the diary calls it). See recipes.json for which brew
gives which effect; "muddle" comes from mixing two odd mushrooms at once.
"""

import crafting

EFFECTS = {
    "glow":    (60, "glowed like a lamp"),
    "bright":  (120, "glowed so brightly the birds complained"),
    "hiccups": (15, "hiccuped bubbles"),
    "jelly":   (15, "had jelly legs and couldn't walk straight"),
    "float":   (25, "floated a little off the ground"),
    "bounce":  (20, "bounced everywhere instead of walking"),
    "blink":   (1, "blinked home by accident"),
    "homing":  (0, "blinked home on purpose"),
    "muddle":  (10, "walked backwards and talked backwards"),
    "smoke":   (0.15, "was briefly on fire (a bit)"),
}
SPEED = {"jelly": 0.6, "bounce": 1.25}     # walking speed while it lasts


def effect_of(item):
    """The effect a potion item gives, or None if it isn't a potion."""
    if item == "muddle":
        return "muddle"
    r = crafting.get(item)
    return r.get("potion") if r and r["place"] == "brew" else None


def potions_held(world):
    return [k for k in list(world.inventory) + list(world.chest) if effect_of(k)]
