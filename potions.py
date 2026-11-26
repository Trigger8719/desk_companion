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
    "sneeze":  (15, "sneezed sparks everywhere"),
    "featherfall": (20, "drifted about like a leaf"),
    "statue":  (3, "froze solid mid-pose, like a statue"),
    "starlight": (20, "sparkled and talked utter nonsense"),
    "cart":    (2, "rode the minecart"),            # not a brew: the minecart ride
}
SPEED = {"jelly": 0.6, "bounce": 1.25, "featherfall": 0.7, "cart": 3.0}     # walking speed while it lasts
NONSENSE = ["The moon owes me a sock.", "Wibble. Correct.", "I am the turnip now.", "Spoons are just shy forks.",
            "Blorp.", "The stars said hello. Rude of them."]


def effect_of(item):
    """The effect a potion item gives, or None if it isn't a potion."""
    if item == "muddle":
        return "muddle"
    r = crafting.get(item)
    return r.get("potion") if r and r["place"] == "brew" else None


def potions_held(world):
    return [k for k in list(world.inventory) + list(world.chest) if effect_of(k)]
