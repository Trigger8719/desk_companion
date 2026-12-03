# desk_companion

A small AI creature living on a little Stardew-style farm on your desk. It names itself,
farms, forages, writes stories and letters, draws and paints, forms opinions, gets grumpy when ignored, and
grows into its own personality: a little each night, and a lot over each weekend's dream.

Designed for a Raspberry Pi with the 7" (800×480) touchscreen, running 9–5 on weekdays.

## Setup

```bash
pip install pygame            # on Raspberry Pi OS:  sudo apt install python3-pygame
python3 main.py --models      # check the key and see which model does which job
python3 main.py               # go
```

**API key:** read from `~/Desktop/Python/API Keys` (a file or a folder; the Groq key is
found inside, other services' keys are ignored). `GROQ_API_KEY` overrides it. On the Pi,
keep the same folder layout under the Pi user's home, or set `GROQ_KEY_FILE`.

## Options

| | |
|---|---|
| `--fullscreen` | for the Pi screen (hides the cursor, fills the screen, goes dark while it sleeps) |
| `--awake` | ignore the 9–5 schedule (testing in evenings/weekends) |
| `--offline` | fake brain, no API calls, no budget used |
| `--speed 60` | fast-forward time (1 min = 1 hour); pair with `--offline` |
| `--feed` | fetch today's new library books from Wikipedia now, and show what came |
| `--budget` | what each model spent today (or `--budget 2026-11-27`), by job, real tokens against the estimates |
| `--reset` | put this creature away in `archive/` so a new one hatches (see below) |
| `--simulate 7` | fast-forward a week offline with no window and print how it grew (see below) |

**Touch / keys:** tap the creature to pat it · tap the mailbox or **Gift** (or G) to grant
one of its requests, leave a surprise, or **choose something** yourself (seeds, food, materials,
art things, trinkets, odd mushrooms; pick how many, and leave several parcels at once) (a white envelope on the mailbox means it has posted
you a letter: the first tap opens that) · drag anything it has built or made to move it ·
**Chat** or Enter to talk · **Info** or Tab for its inner life, tap again for its skills,
interests and belongings, its discoveries, its works, then its views · Ctrl+Q quits.

## Its day

- **9:00 Mon–Fri** it wakes. Crops grow overnight if they were watered (rain waters them).
  New weather, new things to forage. If the Pi was off over the weekend, it first
  dreams the dreams it missed.
- **During the day** its body runs on instinct at 20 fps: watering, harvesting, planting
  the crops it likes, digging plots, foraging, sitting by the pond, napping, dancing,
  putting its creations out in the garden, checking the mailbox. Every few minutes the AI
  steers: it picks a focus, has a thought, maybe says something, forms opinions.
- **Reading.** Its house is a cutaway you can see into: bed, rug, desk and a bookshelf.
  When it's curious (or it's raining) it pulls a book off the shelf, reads it, and the AI
  reacts in character: it remembers a takeaway, wonders about things, grows fond of the
  book's topics and may tell you about it. See [The library](#the-library).
- **17:00** it goes to bed and **sleeps**: the day's events are condensed into a diary
  entry, a few lifelong memories, a temperament nudge, maybe a new trait, and a wish for
  tomorrow. If the Pi was off at 17:00, it catches up next time it starts.
- **Weekend dreams**: it sleeps all weekend and dreams at 10:00, 15:00 and 20:00 on
  Saturday and Sunday (`WEEKEND_DREAM_HOURS` in `config.py`), each dream built from its
  memories and the dreams before it (saved in `creations/dreams/`). After Sunday's last
  comes an **evolution** from all of them: it can gain or lose a *quirk* (these change
  behaviour: e.g. `green_thumb` farms more, `bookworm` reads, `artist` creates, `recluse`
  talks less), shift temperament more deeply, compact its whole memory, and greet you about
  it on Monday. Weekends have a whole day's allowance each and nothing else to spend it on,
  so this costs the week nothing. If the Pi was off, whatever it missed is dreamt when it's
  switched on (on a Monday that comes out of Monday's allowance: about 35k deep tokens).

## Growing up

It changes a lot over time, and mostly from what it actually does:

- **Skills** (farming, foraging, building, art, writing, research and more) level up with practice.
  Skill levels open up its recipe trees (below); art and research levels make its
  creations bigger.
- **Interests** (activities like building or reading, and subjects like bees or the moon)
  make it choose those things more. Every night they're condensed: old ones fade 15%,
  what the day was spent on moves the way it *felt* (see below), and the sleep model adds
  what the day sparked.
- **Habits become quirks.** Only things with substance count: farming, foraging, building,
  reading, art, writing, inquiring, eating and the like. Wandering about, lounging at home,
  tidying and sitting by the pond fill most of every creature's day on a small farm, so they'd
  make every creature the same. Each counts against what's typical for a creature, and its
  works (writing, inquiring, art) are ranked apart from its smaller pastimes, since they take
  most of its time and would crowd every other habit out. Its strongest work, or one of its two
  strongest smaller pastimes, on 3 of the last 5 days earns the matching quirk (writing →
  `scribbler`, inquiring → `scholar`, art → `artist`; building → `tinkerer`, reading →
  `bookworm`, farming → `green_thumb`, foraging → `hoarder`, eating → `gourmand`, fishing →
  `angler`...). A habit quirk whose activity it barely does 4 days out of 5 fades away. Other
  quirks (`dancer`, `homebody`, `chatterbox`...) come at birth or from the weekend dream.
- **Temperament shapes what it reaches for.** Curious creatures read and forage more,
  playful ones make things and dance, serious ones build, incurious ones farm, grumpy ones
  sulk at home or by the pond (from 0.4× to 1.6× as likely). Birth temperaments vary widely,
  so creatures start out different.
- **Interests compete.** They can't add up to more than 3, so taking up something new
  pushes the others down. Filler (wandering, home, the pond) doesn't build interests.
- **Passions.** A subject it learns about (from books, research, what it makes) that stays a
  strong interest (0.4+) on 3 of 5 nights becomes a passion, up to 2. Passions pull it to
  books on that subject, into making things about it, and into wanting things to do with it;
  the morning feed fetches books on them first. A passion fades when the interest goes.
- **Manner.** It's here to entertain, so it always has a comic voice, set from its nature
  (its core temperament, below): `sarcastic` (grumpy and silly: deadpan one-liners),
  `curmudgeon` (grumpy and serious: grand outrage at turnips), `irreverent` (happy and
  silly: cheeky chaos), `pompous` (happy and serious: a tiny expert, confidently wrong) or
  `absurdist` (curiosity stands out: odd logic, talks to objects). Every AI prompt asks it
  to speak and think that way. When its day-to-day temperament points at another manner 3
  nights running it goes through a "patch" of it; the manner itself only changes if its
  core moves far enough, at a weekend.
- **Its character, in its own words.** Most of who it is lives in a character sheet the AI
  writes and keeps: its voice, catchphrases, running jokes, pet peeves, what it's
  preoccupied with, what it makes of you, and how it's changed lately. It's written when it
  hatches (in the manner it was dealt), edited a little in each night's sleep, and after
  notable moments (a discovery, a disaster at the mortar, a gift, an ignored request, a crow
  raid, a golden carp) the deep model reflects on how that changes it, at most 3 times a
  day and 90 minutes apart. Reflections also shift its temperament. The weekend dream can
  say it's become a different sort of character altogether: that takes if its temperament
  agrees, or if it says so two weekends running. The first Info page shows its manner,
  voice and catchphrases. Reflections use the deep model, which otherwise sits mostly idle
  (a few thousand tokens each, under 10k a day).
- **Nature and nurture.** Its birth temperament is kept as its core. Temperament only
  creeps after its moods (about 3% of the gap a day), is pulled 5% back towards the core
  each night, and moves with what it does: reading and foraging more than its other
  pastimes make it more curious, making things and dancing sillier, building more serious,
  farming less curious. The AI's nudges are softened near the ends and capped at
  0.3 a week. Each weekend the core moves 15% towards how it's been living. Without this,
  every creature, living on the same farm, ended up the same personality within weeks.
  The AI's nudges (nightly and in reflections) can move a trait up to 0.3 a week; the
  code's own "you become what you do" drift is kept small, so the AI does most of the
  steering and the core keeps it from turning bland.
- **Ups and downs.** A good mood and sunshine make it sillier; small comic setbacks dent its
  mood: crows taking a crop, a build that fails, being out in the rain, the odd stumble
  over a rude turnip.

## Getting bored, and how things feel

- **Doing the same thing over and over gets dull.** Once one activity has taken up a big
  share of its recent time (40% of roughly the last hour, at least 15 minutes) it finds it
  dull: happiness drops, boredom builds (`~` over its head) and it goes looking for
  something else. **Something it hasn't done for 2 hours feels fresh** (`!`): a happiness
  boost, and boredom eases. The penalty is 2× the boost (`REPEAT_COST` 2.0 vs
  `NOVELTY_GAIN` 1.3 in `mind.py`), because losses loom larger than gains, as they do for
  people (loss aversion). An activity's own pleasures (sitting by the pond, a dance) also
  count for less each time it repeats, ×1.3 when fresh down to ×0.25 once dull.
- **When it's bored, its favourite things cheer it up** (`♪`) instead of wearing it down.
- **Mood colours what it learns.** How it felt while doing something (its mood at the time,
  and whether that thing had got dull) is added up through the day. At night, enjoyed
  activities grow as interests and can become likes; dull or miserable ones fade and can
  sour into dislikes, however long it spent on them. Opinions it forms are warmer in a good
  mood and harsher in a bad one, and the AI is told to let mood colour its thoughts. The
  sleep model sees how each activity felt, so the diary does too.
- Moods have soft limits: a push counts for less the closer that feeling already is to its
  top or bottom, so moods keep moving instead of pinning at 0 or 1.

## What it is becoming

Nothing decides what kind of creature it is. It hatches as a wobbly blob with one eye and
works out what it is in words:

- **Each night** (part of the sleep call, so only a few extra tokens): a short paragraph
  on how it thinks it should look now, or how it feels it has changed. These go in its
  diary and build up through the week.
- **Each weekend** (after the evolution, when there are more tokens to spare, one extra deep
  call): it reads the week's notes and writes a full description of how it imagines
  itself, plus what it thinks it is. Saved in `creations/identity/` with the notes it
  came from. Next week's notes build on it.

The Info panel shows its current description and last night's note.

**How it's drawn is up to you.** The creature never changes its own drawing. Sculpt
`appearance.json` by hand as it becomes clearer what it is: a body (width, height,
wobble, colour) and a list of simple shapes (circle, oval, triangle, line, eye, mouth)
with positions, sizes, angles, colours and movement. The field guide is at the top of
`appearance.py`. Saved changes show up while it runs; if the file has a mistake, it keeps
the last good drawing.

## Beyond the farm

The farm is one of four places, each a screen of its own; the view follows the creature
from one to the next (the status bar says where it is). They open up over weeks, each by
something it does (`areas.py`):

- **The woods**, east of the farm, behind a bramble it pushes through one day when it's
  curious or short of wood. Fallen logs (wood without an axe), rubble piles (stone, with a
  pickaxe), mushroom rings (more mushrooms, and more odd ones), moss on every tree, berries
  and nuts.
- **The mine**, under a heap of rubble in the woods that takes a pickaxe and a few sessions
  to clear. It's pitch dark: it needs a **miner's lamp** (a glass jar, moss and wood) to go
  in. It digs coal, copper and stone from the seams; past a cave-in (it needs **pit props**)
  are iron, gems and fossils. A broken minecart can be mended for rides. Somewhere in the
  rock is a **rusty old key**...
- **The tower**, beyond the woods, locked until it finds that key. Inside: a broken
  **forge** (mend it, with bellows it asks you for, to smelt copper and iron and make pipe,
  hooks and bells), a cracked **alembic** (mend it with glass jars and a copper pipe for
  stranger brews: sneezing sparks, drifting like a leaf, freezing like a statue, sparkling
  nonsense), a shelf of **arcane tomes** (books in `library/arcane/`, only read up there),
  and broken **stairs** up to a **telescope** (rope from you, and it can stargaze).
- **Weather play:** it jumps in puddles when it rains and builds snowmen when it snows.
- **The travelling peddler** (parked for now: off with `PEDDLER = False` in `config.py`, to be replaced by a stall of wares you choose) parks a cart by the farm path every Wednesday, 10:00 to 15:00
  (`peddler.py`). It sells what it would otherwise throw out in a clear-out (junk, excess,
  spare treasures: a gem fetches 6 coins, a golden carp 8) and buys what it needs: parts for
  its project, things it has asked you for (the request closes), seeds, or a hat it simply
  fancies. String and glass jars are always in stock, so it can get by even if you never
  grant a request. Coins show on the second Info page.

Screenshots of each place are in `docs/screenshots/`.

## Works: writing and finding things out

Most of a creature's pastimes last a minute or two. **Works** last days (`works.py`):

- **Writing:** stories in 3-5 chapters, poems (drafted, then revised), essays in parts, and
  **letters**: to you mostly, sometimes to the moon or the ducks. It walks a finished letter
  to the mailbox; a white envelope shows on it, and tapping the mailbox opens the letter.
  It's pleased when you've read it.
- **Lines of inquiry:** it follows a question of its own. It looks something up, makes notes,
  follows up what the notes raise, and after 2-4 sources writes up a little paper with a
  finding (which feeds its later thinking) and new questions. Looking things up fetches a
  Wikipedia article **in code**: the model only ever names a search phrase and never touches the
  internet itself. Articles it fetches go in `library/wikipedia/` (tagged `research`) and are
  taken off the shelf after `FEED_KEEP_DAYS` like the morning's books. Offline, or with the feed
  off, it uses a book from its shelf instead.

**Depth.** Each chapter is written with the latest chapters in front of it in full (about 4,000
characters) and the rest summarised. Before a story or essay is finished it reads the draft back
as an editor and rewrites the part that most needs it (twice for a long story). On Friday
afternoons it reads back the week's finished works as a critic and writes a note
(`creations/reviews/`): what it's proudest of, what worked least, and up to three lessons, which
go into its writing prompts the next week.

Each session is a few minutes at its desk, the bench, the bookshelf or a quiet spot in the
woods, labelled on screen ("writing chapter 2: 'The Moon's Pantry'"). The piece grows in
`creations/writing/`, `creations/letters/` or `creations/research/` as it goes, and the
**Works** page (the fourth Info page) shows what it's on, its latest lines, its ideas and what
it has finished.

**Ideas** come from what it wonders while reading, the questions a line of inquiry leaves,
its routine thoughts, gifts (a thank-you letter) and ignored requests (a complaint), sequels to
what it finished, and, when the pool runs low, its passions, interests, dreams and findings.

**Drive: works against lounging.** Before works it lounged about 90% of its waking day
(wandering, the pond, home, naps, idling, dancing), mostly because nothing else was on offer.
Each creature now has a balance it likes between being busy and lazing (31-53% busy from works
alone, from its temperament: curious and cheerful creatures are busier, grumpy and sleepy ones
less, and the homebody, napper and pond philosopher quirks lazier). Drive rises when the last
hour or so has gone mostly on lounging and falls when it's been busy, and multiplies how
attractive its works are. In four-week simulations it lounges about half its day (41-59%):
writing takes about a quarter (up to two pieces on the go, plus a letter), art 6-10% (see
[Art](#art)), and inquiry follows its curiosity, from a few percent of its day for an incurious
creature to a quarter for a curious one.

**Tokens.** Works have their share of each model's day from the pacer (see
[Groq free-plan budget](#groq-free-plan-budget)): writing and art on voice, inquiry notes and
write-ups on deep. A session when its share is ahead of schedule is still work on screen: it
mulls the piece over.

## Art

Art is a kind of work too (`art.py`), made over several sessions:

- **Drawings** at its desk, or out at the bench, the pond or a quiet spot in the woods.
- **Paintings** at an easel it puts up in the garden. Its latest two hang on the house wall.
- **Sculptures** on plinths in the garden (up to 6; a new one replaces the oldest).

**It only makes art of its own life**: its passions and interests, books it has read and what it
found out, what it's preoccupied with, its dreams, scenes from its own stories. Never random
objects. One call plans the picture (its subject, what it's trying to capture, and a composition
of simple shapes on a small canvas); the sessions after that put it down a few shapes at a time,
on screen; a last call names it and says what it thinks of it. Each piece is saved as a picture
and a note in `creations/art/`, and the Works page shows the latest one large.

**Supplies run out.** Its art box (on the second Info page) holds paper, pencils, canvas and pots
of paint, one colour each:

| | uses up |
|---|---|
| drawing | a sheet of paper; a pencil lasts 5 drawings (grey), a lump of charcoal 2 (black) |
| painting | a canvas; each pot of a colour lasts 2 paintings, and it can only paint in colours it has |
| sculpture | 3 clay (it digs it at the pond) or 3 stone; never runs out, so it's its fallback |

A new creature finds an old box of art things at home: 6 sheets of paper, a pencil, 2 canvases
and red, yellow and blue paint. After that they come from you: when it's short it asks (once a
day at most, counting towards its 2 requests), saying what it wanted them for ("I've no green
left: a painting of the big oak"). A painting that needed a colour it hadn't got makes it wish
for that one. Ignored, it makes do: drawings in charcoal from its cooking mishaps, sculpture in
clay, or a painting idea becomes a drawing. "A surprise gift" may be art things too. Art things
live in the art box, so they never fill up its pockets or chest.

It can also learn to make some itself, in the **art tree** (on the discoveries page, the third Info page):
charcoal sticks (charcoal and a twig), a reed brush, berry ink (purple, with the brush) and earth
paint (brown, from clay).

## Views: what it thinks

Likes and dislikes are feelings: they come and go. A **view** is a thought (`views.py`): a
position on something ("the moon is lonely on purpose"), with its reason, how sure it is, what
would change its mind, and a history of what it used to think. It holds up to 12.

Views come out of its own life: an inquiry's write-up, an essay or story it finished, a book it
read, a chat with you. Something new on a subject it already has a view about becomes evidence,
waiting to be thought over.

**Pondering.** A few times a day (at most 8, 30 minutes apart) it sits somewhere quiet (the
bench, the pond, the woods, or by the window when it rains) and thinks one view through: the
one with most new evidence, or the one it's least sure of, or, before it has any, something
that's been on its mind. One deep call weighs it up, and it holds firm, grows surer, softens,
changes its mind, or decides it doesn't really know. Its temperament colours how much: a grumpy
creature digs in (and sometimes refuses to admit it's been shaken), a curious one is readily
moved. A changed mind is a moment it reflects on, and often an idea: an essay to argue it, a
letter, a question to look into. Pondering counts as being busy, not lounging.

**What views do.** The ones closest to the subject go into its prompts, so its thoughts, works
and nightly diary come from what it believes. **When you chat, it answers from its
personality and views, and can disagree with you**: a good reason or something new can win it
round, insisting can't. The **Views** page (the fifth Info page) lists them with how sure it is;
`creations/views.md` is its commonplace book.

## Its own designs

Now and then it wants something none of its recipes give it: a need that keeps nagging, a view
it holds strongly, a passion. Then it sits at its desk and **designs something to build**
(`pitches.py`, one deep call): a name, what it's for, materials, where it goes, how long it'll
take, and a sketch. What it does once built is one of the game's existing effects (a seat,
something lovely to look at, a bird feeder, a lantern, more storage, a scarecrow); if it wishes
for more, the pitch says so, for you to code if you like.

The design comes as a **letter in the mailbox**, sketch and all, with three buttons: **Yes,
build it** (it becomes a recipe of its own in `data/own_recipes.json`, beside your
`recipes.json`, and it builds it the usual way, drawn from its sketch), **Not now** (it waits a
week, then lets it go), or **No** (it takes that as its temperament makes it, and won't pitch the
same thing again). One pitch at a time, at most one every 6 days, from its fourth day on.
Pitches are saved in `creations/pitches/` too.

## Belongings, building and requests

- **Pockets** hold 6 kinds of thing, 10 of each (a basket adds more). When they're full it
  goes home and empties them into the **chest** (12 kinds; crates add more). It keeps
  seeds, a snack and whatever its current project needs.
- **Discoveries.** No recipe is given: it has to work each one out. Every recipe belongs to
  a tree (building, gathering, alchemy) and needs a level in that tree's skill, and some
  come after others. It finds them by **tinkering** at its desk with what's in its pockets
  (holding wood and stone is how it invents the axe), by **reading** a book on the subject,
  by **finding** something new (it wonders what it's for), or by **experimenting** at the
  mortar. At most one discovery a day, so the trees fill in over weeks. The third Info page
  shows each tree, with `???` for what it hasn't found yet. See `discovery.py`.
- **Tools.** Without tools it only manages fallen branches, pebbles and handfuls of clay.
  An axe gets proper logs, a pickaxe breaks up rock, a spade digs clay (and plots) quickly.
- **Mushrooms and brews.** Foraging a mushroom sometimes turns up an odd one (8%, plus 2%
  per foraging level): glowcap, puffball, wobblecap or moon mushroom. With a clay flask of
  pond water and a mortar and pestle it brews them; moss makes stronger brews later. It
  learns brews by experimenting, which mostly ends in a puff of smoke. It drinks them when
  it's bored or feeling silly: it glows, hiccups bubbles, gets jelly legs, floats, bounces,
  or blinks home by accident. Two odd mushrooms at once make a muddle (it walks and talks
  backwards). The effects are drawn over it, so your `appearance.json` stays as it is.
  See `potions.py`.
- **Building** follows `recipes.json`. It only builds something when it has a real *need*
  for it (crows got a crop → scarecrow, chest filling up → crate, lots of crops → watering
  can...), at most 2 builds a day. It plans the project at its desk, gathers what it can
  (wood from trees, twigs, stones, reeds and clay at the pond, straw from harvests and the
  meadow) and asks you for the rest. Builds do things: crates add storage, the scarecrow
  stops crows, the sprinkler waters crops overnight, the compost bin turns junk into seeds,
  the bird feeder brings birds, lanterns glow at night.
- **Requests:** at most 2 a day (`MAX_REQUESTS_PER_DAY`), for project parts or things it
  just wants. A red badge on **Gift** shows open requests; tap it to grant one. Ones you
  ignore lapse after 3 workdays, and it's a bit hurt.
- **Adding recipes:** add an entry to `recipes.json`; the top of `crafting.py` lists every
  field, the needs and the effects you can use. Unknown kinds are drawn as a generic
  crafted object in their own colour. Changes are picked up while it runs.

## The library

Put `.md` or `.txt` files in `library/` (subfolders are fine) and they appear on its
bookshelf within 30 seconds, no restart needed. Give each a title and tags at the top:

```markdown
---
title: How honeybees talk
tags: nature, insects, communication
---
The waggle dance is...
```

or, in a plain `.txt` file, `Title: ...` and `Tags: ...` as the first lines. Subfolder
names count as tags too (`library/space/moon.txt` is tagged `space`). Without a title it
uses the first `# heading`, or the file name. Files starting with `_` or `.` are ignored.

- **Character limit:** only the first `LIBRARY_MAX_CHARS` (3000) characters of a book's
  text, after the header, are read. Longer books are cut off there and listed in red in
  the Info panel, so split long material into several books.
- **Tags as subjects:** it picks books it hasn't read, on topics it likes, matching its
  obsession, or a topic its brain asked for. Reading a book makes it like that book's
  tags a little more, so its interests grow from what you give it.
- **Budget:** each reading is one call to the `quick` model, at most `MAX_READS_PER_DAY`
  (5) per workday.

### New books every morning

At the first wake-up of each workday, 5 new books arrive from Wikipedia (no key needed,
and no Groq budget used):

- **2 it asked for:** the topic on its want-to-read list first, then its strongest
  interests (subjects like bees before activities like farming). Tagged `requested` and
  the topic, so it's keen to read them.
- **3 surprises:** today's featured article, something that happened on this day, and
  random articles. Stubs, lists and disambiguation pages are skipped. Tagged `new`.

They're saved in `library/wikipedia/`, trimmed to fit the character limit, each with a
link to its source page (Wikipedia text is CC BY-SA). Books the feed added are taken off
the shelf after `FEED_KEEP_DAYS` (21); move one into another folder to keep it. It never
fetches the same article twice, and skips topics you've already given it a book on.
Counts are `FEED_NEW_PER_DAY` and `FEED_INTEREST_PER_DAY` in `config.py`. Turn it off
with `DESK_COMPANION_FEED=0`; it doesn't run with `--offline`. If there's no internet, it
tries again the next time it starts.

## Groq free-plan budget

Your three models get a job each (`--models` shows the mapping):

| job | used for | default model |
|---|---|---|
| quick | routine thoughts, reading | gpt-oss-20b |
| voice | chatting, naming, writing and art | qwen3.8-27b |
| deep | nightly sleep, weekend dreams, reflecting, inquiry notes and write-ups, pondering, designs, the weekly review | gpt-oss-120b |

**The pacer** (`pacer.py`) plans each model's day: `TOKEN_PLAN` in `config.py` gives each job its
tokens a day. Routine thoughts get whatever quick has left, after what reading will still want.
Voice: 30k for chat (never refused; a chatty day comes out of works'), 125k for writing and art.
Deep: 55k for inquiry notes and write-ups, 55k for pondering, designs and the weekly review,
20k for reflecting, and the night's 40k reserve. A job's share is spread evenly over the waking
day; works and pondering keep 90 seconds between calls on a model, and nothing is sent that
would push a model past 6.8k tokens in a rolling minute (85% of the free plan's 8k). The first
Info page shows each model's spend today and what it went on. `python3 main.py --budget`
prints a day's real spend from the call log, by job, with real tokens against the pacer's
estimates.

Each model's requests and tokens (per minute and per day) are tracked in
`data/budget.json` and checked *before* every call. Routine thinking is spaced out so the
quick model's daily tokens last until 17:00. If a model runs dry, others take the overflow,
but 40k tokens on the deep model are always kept for sleep and dreams. When everything's
used up, it just runs on instinct. Real limits are read from Groq's response headers.
Override a job's model with e.g. `DESK_COMPANION_MODEL_VOICE=...`.

## Seeing what it sends to Groq

Every AI call is written to `data/groq_calls.log`: the time, job (quick/voice/deep),
model, settings, the full system prompt and messages sent, the raw reply, the parsed
JSON, tokens used and how long it took. Failed calls and calls skipped for budget
reasons are logged too. The API key is never written. Follow it live with:

```bash
tail -f data/groq_calls.log
```

At 2 MB it moves to `groq_calls.log.1` and starts a fresh file, so it never grows past
about 4 MB. Turn it off with `DESK_COMPANION_CALL_LOG=0`. `--offline` runs log their
fake replies the same way.

## Files

| | |
|---|---|
| `main.py` | window, input, main loop |
| `life.py` | schedule, AI jobs (on a background thread), chat, gifts |
| `creature.py` | the body: local activity choice, pathfinding, actions |
| `mind.py` | mood, temperament, quirks, likes, memories |
| `sleep.py` | nightly consolidation, weekend dreams + evolution + identity review |
| `screen.py` | the display: dark while it sleeps, a tap lights it for a peek (30s after the last touch) |
| `gallery.py` | a web page of everything it has made, at http://<the Pi>:8080 |
| `identity.py` | how it imagines itself: nightly notes, weekend descriptions |
| `appearance.py` + `appearance.json` | how it's drawn (yours to sculpt by hand) |
| `world.py` | map, house layout, crops, forage, weather, seasons, clock |
| `library.py` | reads the `library/` books: titles, tags, character limit |
| `feed.py` | each morning's new books from Wikipedia (`data/feed.json` remembers them) |
| `crafting.py` + `recipes.json` | recipes and their trees, needs, what it's missing |
| `discovery.py` | how it works recipes out: tinkering, reading, finding, experimenting |
| `potions.py` | what its brews do |
| `works.py` | long works: writing, letters, lines of inquiry, art; ideas; drive against lounging |
| `art.py` | drawings, paintings, sculptures: supplies, subjects, shapes, drawing them |
| `pacer.py` | each model's day by job: shares, pacing, `--budget` |
| `views.py` | its views, pondering them, and what it brings to chat |
| `pitches.py` | things it designs itself and asks you to approve |
| `render.py` | all drawing (art generated in code; swap in a tileset later) |
| `brain.py` | Groq client, model roles, budget tracking |
| `config.py` | settings, key lookup |
| `reset.py` | `--reset`: archives the creature so a new one hatches |
| `simulate.py` | `--simulate`: fast-forwards days offline and reports how it grew |

Its life is saved in `data/`; what it makes, its diary, dreams and identity reviews are
in `creations/`.

## Starting over

Quit it first, then:

```bash
python3 main.py --reset
```

It asks you to type the creature's name to confirm. Nothing is deleted: `data/`,
`creations/`, the Wikipedia books it was sent and a copy of `appearance.json` are moved into
`archive/<date>_<name>/`, and `appearance.json` goes back to the one-eyed blob (add
`--keep-look` to keep your drawing). `data/budget.json` stays where it is, because today's
Groq usage belongs to your key, not the creature. Don't just delete `data/`: that would
throw the budget away too. A new creature hatches next time it starts. To bring an old
one back, quit and move its archived folders back.

## Fast-forwarding to test changes

```bash
python3 main.py --simulate 7               # a week, from a new hatchling
python3 main.py --simulate 7 --you requests   # ...with you dropping in most of what it asks for, most days, and answering its pitches
python3 main.py --simulate 7 --you attentive  # ...or patting it, chatting and granting everything
python3 main.py --simulate 3 --sim-from-save   # a copy of your current creature
python3 main.py --simulate 28 --compare    # three month-long lives, checked against the balance targets
```

This runs the real body, mind, schedule, sleep and weekend dream with the offline brain on
a pretend clock, with no window and no API calls, at about 15 seconds per workday. After
each night it prints what it did most, how much of the day it lounged, its works, skill
levels, quirks, interests, builds, requests, creations, mood and temperament (its baseline
personality). At the end: where its time went over the whole run (lounging by week), what it
finished, its views and pitches, the tokens a real day (by job, and how often the pacer said not now) would have used per model (estimated from the prompts; daily
average, most, and the busiest minute of the working day), how its temperament moved, and any
errors.

`--compare` checks long-term balance: it runs three lives at once (one seed alone, another
seed alone, the first seed with you granting most of its requests) and checks the targets:
no trait stuck at the very top or bottom for more than 3 nights, a typical day's happiness
swinging by 0.25 or more, two creatures ending up different, and a creature whose requests
are ignored ending up grumpier than one whose requests are mostly granted. Four weeks takes
about 10 minutes; each life's full report is kept.

`--diversity` runs eight creatures (half ignored, half with requests mostly granted) and
checks they grow into different characters: at least 4 manners with none on more than 3
creatures, at least 4 different habit quirks between them, and their personalities further
apart at the end than at birth. Four weeks takes about half an hour.

Your real creature is never touched; the simulated life is kept in a temporary folder (or
`--sim-dir`) so you can read its diary and call log. `--seed 3` repeats a run more or less
exactly. The offline brain stands in for the real models: it picks focuses and suggests
interests the way they would for that creature, but its words are canned, so this checks
behaviour, pacing and personality numbers, not how funny it is.

## Starting it automatically on the Pi

`run_pi.sh` starts it fullscreen. To launch on login, create
`~/.config/autostart/desk_companion.desktop`:

```
[Desktop Entry]
Type=Application
Name=Desk Companion
Exec=/home/pi/desk_companion/run_pi.sh
```
(adjust the path). It can be left running all the time: outside 9–5 it sleeps in its house
and the screen goes dark (`wlopm` on Raspberry Pi OS, `xset` on X11; see `screen.py`). Tap the
dark screen to look in on it: it goes dark again 30 seconds after your last touch. `DESK_COMPANION_SCREEN_BLANK=0` keeps it lit.

**Its gallery:** while it runs, open `http://<the Pi's address>:8080` in a browser on your
home network (PC or phone) to see its art, writing, dreams, diary and the rest, newest first.
`DESK_COMPANION_GALLERY_PORT` changes the port; `0` turns it off.
