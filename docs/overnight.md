# What happened overnight (26–27 Nov)

Everything is committed in git. Screenshots of every place are in `docs/screenshots/`.

## The four places

| | |
|---|---|
| ![farm](screenshots/open_farm.png) | ![woods](screenshots/open_woods.png) |
| **The farm**, as before. A hedge now runs down its east edge with a bramble in it (`closed_farm.png`). | **The woods**: fallen logs, rubble piles, a mushroom ring, moss, more mushrooms and odd ones. The shaft at the bottom is the mine. |
| ![mine](screenshots/open_mine.png) | ![tower](screenshots/open_tower.png) |
| **The mine**: pitch dark except around its lamp. Ore seams, rails, a minecart, a cave-in to a deeper chamber. | **The tower**: forge, alembic, arcane tomes, stairs up to a telescope. |

The view follows the creature from place to place; the status bar says where it is. Places
open over weeks, each by something it does: it pushes through the bramble when it's
curious or short of wood; clears the mine's rubble with a pickaxe; needs a miner's lamp to
go in; finds a rusty key while digging; the key opens the tower. In five simulated weeks
every creature reached the woods and cleared the mine, and one got all the way into the
tower. Details in the README, "Beyond the farm".

## Its character, written by the AI

Each creature now has a character sheet the AI writes and keeps (first Info page,
`page_1.png`): voice, catchphrases, running jokes, pet peeves, preoccupation, what it makes
of you. It's written at hatching, edited a little each night, and reshaped in "moments of
reflection" after notable things (a discovery, a disaster, a gift, an ignored request, a
crow raid), on the deep model, which was otherwise idle. Reflections also move its
temperament; the AI now does most of the steering and the code's own drift is small.

From the real-model test (about 42k Groq tokens in all, under the 50k you allowed):

- **Sarcastic**: *"Oh, sparkle, how original."* Running joke: the birds think its seeds are
  free samples. On you: *"Aaron thinks I'm a mushroom-phobic curmudgeon, which is oddly
  flattering."*
- **Pompous**: *"Nature demands reverence!"*, *"Observe, then orchestrate!"* On you:
  *"admiringly demanding: I cherish his gifts yet expect more."*
- **Absurdist**: *"Hat? I'm already a hat!"*, *"Light up, little worm!"*; *"I keep trying to
  water my own thoughts"*; *"I slept in a dream made entirely of Tuesdays, which is
  statistically impossible."*

The models used catchphrases in nearly every line, so now they're kept out of the prompts
for 45 minutes after it says one. That fix is checked in code but not yet with the real
models (I'd stopped spending tokens).

## Fishing, cooking, and the rest of phase 2

Fishing rod (needs string from you), reed net, catches including old boots, rare golden carp
and **messages in bottles** that the AI writes (saved in `creations/bottles/`). Campfire,
stew pot, dishes it discovers by experimenting (and suspicious stews), favourite dishes.
The mine and tower add mining and smithing trees, repairs, four stranger alembic brews
(sparks, drifting like a leaf, freezing like a statue, sparkling nonsense), stargazing and
minecart rides. It jumps in puddles when it rains and builds snowmen when it snows.
52 recipes across 8 trees in all (`page_3.png`).

## The travelling peddler (added after the rest)

Every Wednesday a peddler parks a cart by the farm path (`screenshots/peddler.png`). The
creature sells its spares and junk for coins and buys project parts, things it asked you for,
seeds, or a hat it fancies. String and glass jars are always in stock, so a creature whose
requests you ignore can still get what it needs, just more slowly.

## Bugs found and fixed along the way

- **Gifts were being lost.** When the chest was full, things from the mailbox were deleted.
  Now they wait in the mailbox.
- **Full chests stopped everything.** It spent up to three hours a day walking to a full
  chest, and with full pockets it couldn't gather, so it couldn't build: in two simulated
  weeks one creature built nothing. Now it has proper clear-outs (junk goes, excess is
  trimmed, treasures are kept), perishables spoil, and the chest holds 20 kinds of thing.
- **It could wall itself in** with things it placed. Now it clambers out, and placement
  checks for it.
- Saving the bigger world was slow; it's now one write instead of thousands.
- Daily limits per pastime: without them every creature became an angler fishing three
  hours a day.

## How varied they are

`python3 main.py --simulate 35 --diversity` (eight creatures, five weeks): 3 of 4 targets.
Five manners spread evenly and held to the end; seven different habit quirks between them;
nothing stuck. The miss: personalities end about 20% closer together than they started
(soft limits resist extremes, which pulls everyone a little towards the middle). With the
AI-written character carrying most of the personality now, I left that.

## Longest test

Three creatures for eight simulated weeks with everything in place: no crashes. Two got all
the way to the tower; each ended with a different set of habits (stargazer, prospector;
angler, alchemist; tinkerer, alchemist) and passions from nature to "arcane". That run
turned up two last tweaks, both made: tidying its things crept up to nearly three hours a
day as it built more (now capped), and coins piled up with nothing to spend them on (it now
buys only fancies it doesn't have, and a bag of sweets when it's flush).

## Your creature

Zix's save upgrades cleanly to the new world (tested on a copy). When you're happy, reset
with `python3 main.py --reset` so a new creature grows up through all of this.

## Ideas for next

- A short real-model run (a few hours of real time on a test creature) to see the character
  sheet and reflections working together, and check catchphrases are now sparing.
- Evening and night content: it sleeps at 17:00, so the telescope's night sky is rarely seen.
