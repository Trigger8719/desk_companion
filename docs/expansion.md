# Expansion design: new areas, discoverable recipes, tech trees

Status: phase 1 (discovery, tools, mushroom alchemy), fishing and cooking, and the AI-written
character sheet (section 6) are built. The areas (woods, mine, tower) and the economy are the plan.

The aim is an entertaining creature to glance at while working. Everything below is there to
give it (a) visible, comic things to do, (b) a sense of progress it works towards, and (c)
enough different paths that different creatures become different characters.

## 1. Discovery, not automatic recipes

Today every recipe is known as soon as the building level allows. Instead, **every recipe has
to be discovered**, and each belongs to one skill's tree.

A recipe in `recipes.json` gains:

| field | meaning |
|---|---|
| `tree` | which skill it belongs to: gathering, building, mining, smithing, alchemy, fishing, cooking, farming |
| `level` | the level of that skill needed before it can even be discovered |
| `after` | recipes that must be known first (the tree's branches) |
| `hint` | how it tends to be found: `tinker`, `read`, `find`, `experiment` |

Ways it discovers things (each a visible moment, a diary line, and a `!` over its head):

- **Tinkering.** At its desk or workbench, it fiddles with what's in its pockets. If those
  materials are (most of) an undiscovered recipe in a tree it has the level for, there's a
  chance it works it out. The chance grows with that skill and its curiosity. Holding wood
  and stone is how it works out the **axe, pickaxe and spade**.
- **Reading.** A book whose tags match a recipe's tree (e.g. `mining`, `alchemy`) can give
  it the idea. This ties the library, the morning feed and passions into progress.
- **Finding.** Picking up something new for the first time (its first unusual mushroom, its
  first ore) makes it wonder what it's for, which raises the chance of discovering recipes
  that use it.
- **Experimenting.** Alchemy and cooking let it *try* combinations it doesn't know. Mostly
  they fail comically (smoke, a scorch mark, a dreadful smell) but sometimes it finds a recipe.

The Info panel would show each tree with discovered recipes named and undiscovered ones as
`???`, so you can watch it fill in. Discovered recipes are part of what makes each creature
different: two creatures a month in will know different things.

Things it can't make or find (string, glass jars, leather) still come from **requests**, and
later from the economy (section 5).

## 2. Areas

One area on screen at a time, each a 25×14 grid like the farm, joined at the edges. The view
follows the creature. Walking between areas takes time, so trips have to be worth it. They
open up over weeks as projects, not all at once:

| area | opens when | what's there |
|---|---|---|
| **Farm** (now) | from the start | house, crops, pond, two trees, meadow |
| **Woods & rubble** | it runs short of wood and finds the path | fallen trees, mushroom rings, moss, berry bushes, rubble piles, odd junk |
| **Abandoned mine** | rubble cleared (needs a **pickaxe**) and it has a **lantern** | ore seams, coal, gems, fossils, a broken minecart, spooky dark |
| **Arcane tower** | door forced and stairs repaired | broken forge, broken alchemy set, a shelf of arcane tomes, a telescope |

## 3. Tech trees

Levels come from practising that skill, as skills do now. Tiers line up with the areas:
**T1** farm, **T2** woods, **T3** mine, **T4** tower. Each tree's first recipes are on the farm,
so progress starts on day one.

### Gathering (and tools)
| recipe | from | level | after | unlocks |
|---|---|---|---|---|
| **axe** | 2 wood, 1 stone | 1 | | logs from trees (more wood per chop), fallen trees in the woods |
| **pickaxe** | 2 wood, 2 stone | 1 | | stone chunks, clearing rubble, ore in the mine |
| **spade** | 2 wood, 1 stone | 1 | | clay without the pond, roots, faster digging of plots, buried junk |
| basket | reeds, straw | 2 | | more pocket space (exists) |
| foraging satchel | basket, moss, string* | 3 | basket | still more pockets |
| copper tools | axe/pickaxe/spade + copper ingots | 3 (smithing 2) | the tool, forge | double yields |

Without tools it still gets twigs, pebbles and fallen branches (a little wood), so it can
always make its first tool.

### Mushrooms and alchemy
Foraging a mushroom has a chance (8% + 2% per gathering level) of an **unusual mushroom**
instead of a normal one (which is for cooking). Unusual ones can't be eaten; they're for
alchemy. Each kind has a comic effect, and adding a second ingredient changes it:

| unusual mushroom | + water | + water + moss | + water + something else |
|---|---|---|---|
| **glowcap** | *Glow tonic*: glows for an hour | *Lantern draught*: glows and lights the dark mine | + coal: *Ember sneeze*: sneezes sparks |
| **puffball** | *Bubble hiccups*: hiccups bubbles | *Floaty draught*: hovers a little off the ground | + feather: *Featherfall*: drifts about like a leaf |
| **wobblecap** | *Jelly legs*: extra wobble, can't walk straight | *Bounce*: hops everywhere | + clay: *Statue*: freezes mid-pose for a while |
| **moon mushroom** | *Blink*: vanishes and pops up at home by accident | *Homing*: blinks home on purpose (useful from the mine) | + gem: *Starlight*: sparkles and talks nonsense |
| any two unusuals | *Muddle*: walks backwards, says things in reverse | | |

Effects are **comic and temporary** (minutes to an hour), drawn as effects over the creature,
so `appearance.json` stays yours. A failed brew is a puff of smoke, a scorch mark on the desk
and a small setback.

| recipe | level | after | notes |
|---|---|---|---|
| **clay flask** | alchemy 0 (building 1) | | carries pond water; the base of every brew |
| **mortar and pestle** | alchemy 1 | | starter kit at the desk: water-only brews |
| moss + water brews | alchemy 2 | mortar | the second column above |
| **mended alembic** (tower) | alchemy 3 | tower open | the third column, and experimenting with anything |
| potion shelf | alchemy 3 | alembic | keeps brews; it might drink one when bored |

### Building (carpentry)
The existing recipes (crate, stool, scarecrow, compost bin, bird feeder, lantern, wind chime,
sculpture) move into this tree with discovery. New:
| recipe | level | notes |
|---|---|---|
| **workbench** | 1 | a better place to tinker: raises discovery chances |
| rubble barrow | 2 | carries rubble away faster (opens the mine sooner) |
| pit props | 3 | needed to go deeper into the mine |
| stair repairs | 3 | part of opening the tower (needs requested rope*) |
| silly contraption | 4 | a pointless Rube Goldberg machine in the garden that it shows off |

### Mining (T3)
| recipe or find | level | notes |
|---|---|---|
| clearing rubble | 0 | with a pickaxe: a multi-day project, chunks of stone |
| coal, copper ore, iron ore | 1–3 | seams deeper in need higher levels and pit props |
| gems, fossils | any | rare finds: fossils make it wonder, gems are for alchemy and showing off |
| **minecart repair** | 2 | then it rides the minecart (purely for fun) |
| ore sorting tray | 2 | more ore per trip |

### Smithing (T4)
| recipe | level | after | notes |
|---|---|---|---|
| **mend the forge** | 0 | tower open | needs stone, clay and requested bellows* |
| copper ingot, iron ingot | 1, 2 | forge | smelted from ore with coal |
| **copper pipe** | 1 | copper ingot | the sprinkler's part, which today has to be requested |
| fish hook | 1 | copper ingot | for the better rod |
| copper tools | 2 | ingots | double yields |
| weather vane, bell | 3 | | decorations to show off |

### Fishing (pond, early)
| recipe or find | level | notes |
|---|---|---|
| **fishing rod** | 0 | twig, string* (its first request with a real purpose) |
| fishing | | fish (for cooking), an old boot, weed, **a bottle with a note in it** (a short story or mystery for the AI to write, kept in its creations) |
| reed net | 2 | catches minnows and frogs without sitting |
| hooked rod | 3 | needs a fish hook from the forge: rare fish |

The bottle gives the alchemy tree its water flask without a request, too.

### Cooking
| recipe | level | notes |
|---|---|---|
| **campfire** | 0 | stones and wood in the garden; toasting things |
| dishes | 1–3 | combinations of crops, normal mushrooms, fish, berries; each has a mood effect, and the ones it likes become favourites |
| stew pot | 2 | bigger dishes, more energy |
Cooking goes with the `gourmand` quirk, and gives a use for crops beyond eating them raw.

### Farming and art
Farming keeps its crops and gains a greenhouse (winter growing, level 3) and a beehive (level 2,
ties into bees). Art and research stay as they are: making things and writing up what it learns.

## 4. Quirks, passions and personality

New habit quirks (only from substantive activities, as now): `woodsman`, `prospector`,
`smith`, `alchemist`, `angler`, `cook`. New subjects for passions: minerals, fossils, alchemy,
old magic, fish. New temperament links ("you become what you do"): alchemy and experimenting
build curiosity; mining and smithing build seriousness; fishing builds patience (less
curiosity); cooking builds happiness. Arcane books for the shelf and the morning feed.

Each tree suits a different kind of creature, so personalities spread: a curious absurdist
drifts to alchemy, a pompous one to smithing, an irreverent one to contraptions and potions.

## 5. Later: a small economy

Selling what it doesn't need (spare crops, junk, fish, gems) for coins, and buying things it
wants or needs (the things it would otherwise request). A travelling peddler who visits
once a week would be visible and comic, and would add its own opinions. Requests to you stay,
for the things the peddler doesn't have.

## 6. A more fluid personality, written by the AI

Today personality is mostly numbers the code moves, which the AI only nudges. The deep
model is barely used (a nightly sleep is 1.5-3.5k tokens and a weekend dream about 10k, of
200k a day), so it can afford to do more of the work:

- **A character sheet it owns.** About 150 words in its own words: voice, catchphrases,
  running jokes, pet peeves, current preoccupation, how it feels about you, what's changed
  lately. The five manners are where it starts, not a box ("sarcastic, except about frogs").
- **Moments of reflection.** After something notable (a discovery, a disaster at the
  mortar, a gift, an ignored request, a crow raid), a short deep-model call: how does this
  change you? At most 2-3 a day, about 3k tokens each. The nightly sleep edits the sheet a
  little too.
- **Numbers follow words.** Each reflection also returns small temperament nudges and maybe
  a new quirk, trait, passion or catchphrase, checked by code; the core and soft limits stop
  it running away or turning bland.
- **The quick model gets a one-line digest** (about 40 tokens), the voice and deep models
  the full sheet.
- The prompt pushes against the models' drift towards nice and bland: stay funny, keep its
  contradictions. The offline simulation can't judge this, so it's tested with a few days
  of real calls on a test creature first.

Best after phase 2 of the build order, when there are more notable moments to reflect on.

## 7. Build order

Each phase is sim-tested (`--simulate`, `--diversity`) before the next.

1. **Discovery and tools, on the farm.** Recipe trees and discovery, the axe, pickaxe and
   spade, tool-gated gathering, unusual mushrooms, the clay flask and mortar with water-only
   brews and their comic effects. Gives progress right away, before any new area exists.
2. **Fishing and cooking at the pond.** Rod, bottles with notes, campfire, dishes.
   Then **the character sheet** (section 6).
3. **Multi-area engine and the woods.** The map moves out of code into data; pathfinding and
   drawing learn about areas; the woods path opens when it runs short of wood.
4. **The mine.** Rubble, lantern, digging, ores, minecart.
5. **The tower.** Repairs, forge and smithing, alembic and the full alchemy table, tomes.
6. **The economy**, when there's enough to trade.

Then reset the creature and let a new one grow up through all of it.

*\* requested from you (or bought from the peddler, once there is one)*
