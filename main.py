"""Run the desk companion.

    python3 main.py                 normal: lives 9-5 on weekdays, sleeps and dreams otherwise
    python3 main.py --awake         ignore the schedule (stay up, for testing evenings/weekends)
    python3 main.py --offline       fake brain, no API calls
    python3 main.py --speed 60      fast-forward time (1 real minute = 1 hour); best with --offline
    python3 main.py --fullscreen    for the Pi's screen (or DESK_COMPANION_FULLSCREEN=1); it goes dark
                                    while the creature sleeps (see screen.py)
    python3 main.py --models        show which Groq models your key has and how they're used
    python3 main.py --feed          fetch today's new books from Wikipedia now (see feed.py)
    python3 main.py --budget        what each model spent today, by job (see pacer.py)
    python3 main.py --reset         put this creature away in archive/ so a new one hatches (see reset.py)
    python3 main.py --simulate 7    fast-forward a week offline, no window, and report (see simulate.py)
    python3 main.py --simulate 28 --compare   three month-long lives, checked against the balance targets

Controls: tap the creature to pat it, tap the mailbox (or Gift) to leave a present or
grant one of its requests, drag things it has built or made to move them, Chat / Enter
to talk, Info / Tab for its inner life (tap again for its things, its discoveries, its works, then its views), Esc to
close, Ctrl+Q to quit. A white envelope on the mailbox is a letter from it: tap the mailbox to read it (a design it
 wants to build comes with Yes / Not now / No).
"""

import argparse
import os
import sys

import config
from brain import BrainError, GroqBrain, OfflineBrain
from world import Clock


def build_brain(args):
    if args.offline:
        return OfflineBrain()
    key = config.find_api_key()
    if not key:
        print("No Groq API key found. Looked in:\n"
              "  the GROQ_API_KEY environment variable\n"
              f"  {config.KEY_LOCATION}\n"
              "  ~/.config/desk_companion/groq_key\n"
              "Tip: in 'API Keys', put it in a file with 'groq' in the name, or label it GROQ_API_KEY=gsk_...\n"
              "(or run with --offline to test without one)")
        sys.exit(1)
    return GroqBrain(key)


def main():
    ap = argparse.ArgumentParser(description="A little AI creature living on a farm on your desk.")
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--awake", action="store_true", help="ignore the 9-5 schedule")
    ap.add_argument("--speed", type=float, default=1.0, help="time multiplier for testing")
    ap.add_argument("--fullscreen", action="store_true")
    ap.add_argument("--models", action="store_true")
    ap.add_argument("--budget", nargs="?", const="", metavar="DAY",
                    help="what each model spent today (or DAY, e.g. 2026-11-27), by job, from the call log")
    ap.add_argument("--feed", action="store_true", help="fetch today's new library books now")
    ap.add_argument("--reset", action="store_true", help="archive this creature so a new one hatches")
    ap.add_argument("--yes", action="store_true", help="with --reset: don't ask to confirm")
    ap.add_argument("--keep-look", action="store_true", help="with --reset: keep your appearance.json drawing")
    ap.add_argument("--simulate", type=int, metavar="DAYS", help="fast-forward DAYS days offline, no window")
    ap.add_argument("--sim-from-save", action="store_true", help="simulate a copy of your current creature")
    ap.add_argument("--you", choices=("away", "requests", "attentive"), default="away",
                    help="in the simulation: do nothing, grant most requests most days, or pat/chat/grant all")
    ap.add_argument("--compare", action="store_true", help="with --simulate: three lives side by side, checked against the balance targets")
    ap.add_argument("--diversity", action="store_true", help="with --simulate: eight lives, checked for variety")
    ap.add_argument("--seed", type=int)
    ap.add_argument("--sim-dir")
    ap.add_argument("--sim-summary", help=argparse.SUPPRESS)   # used by --compare
    ap.add_argument("--sim-manner", help=argparse.SUPPRESS)    # used by --diversity
    ap.add_argument("--frames", type=int, default=0, help=argparse.SUPPRESS)  # headless testing
    args = ap.parse_args()

    if args.budget is not None:
        import pacer
        pacer.report(args.budget or None)
        return
    if args.reset:
        import reset
        reset.reset(yes=args.yes, keep_look=args.keep_look)
        return
    if args.simulate:
        import simulate
        if args.diversity:
            sys.exit(0 if simulate.diversity(args.simulate, seed=args.seed or 1) else 1)
        if args.compare:
            sys.exit(0 if simulate.compare(args.simulate, seed=args.seed or 1) else 1)
        ok = simulate.run(args.simulate, from_save=args.sim_from_save, you=args.you,
                          seed=args.seed, sim_dir=args.sim_dir, summary_path=args.sim_summary,
                          manner=args.sim_manner)
        sys.exit(0 if ok else 1)

    if args.feed:
        import json
        import feed
        try:
            state = json.loads(config.STATE_FILE.read_text())
        except (OSError, ValueError):
            state = {}
        print("Asking for: " + (", ".join(feed.interest_topics(state, config.FEED_INTEREST_PER_DAY)) or "nothing yet"))
        for b in feed.deliver(state):
            print(f"  {b['why']:>11}: {b['title']}" + (f"  ({b['topic']})" if b["topic"] else ""))
        print(f"Saved in {config.FEED_DIR}")
        return

    brain = build_brain(args)
    try:
        roles = brain.setup()
    except BrainError as e:
        print(f"Problem talking to Groq: {e}")
        sys.exit(1)
    if args.models:
        print("Models this key can use:\n  " + "\n  ".join(brain.list_models()))
        print(f"\nJobs: {roles}")
        print("(quick = routine thoughts, voice = chatting and making things, deep = sleep and dreams)")
        return
    print(f"Brain: {roles}")

    try:
        import pygame                 # imported late so --models works without pygame
    except ImportError:
        print("pygame isn't installed. Run:  pip install pygame\n"
              "(on Raspberry Pi OS:  sudo apt install python3-pygame)")
        sys.exit(1)
    from life import Life
    from render import Renderer
    from screen import Screen

    pygame.init()
    # SCALED: draw at 800x480 and let SDL stretch that to fill whatever screen it's on
    # (keeping its shape, so a 16:9 screen gets thin bars at the sides); taps and
    # clicks are mapped back to 800x480, so nothing else needs to know the real size.
    flags = (pygame.FULLSCREEN | pygame.SCALED) if (args.fullscreen or config.FULLSCREEN) else 0
    screen = pygame.display.set_mode((config.SCREEN_W, config.SCREEN_H), flags)
    pygame.display.set_caption("desk companion")
    if flags:
        pygame.mouse.set_visible(False)   # touchscreen: no cursor needed
    clock_fps = pygame.time.Clock()

    life = Life(brain, Clock(speed=args.speed), always_awake=args.awake)
    view = Renderer(screen)
    display = Screen(enabled=bool(flags))          # dark while it sleeps (screen.py)
    import gallery
    port = gallery.start(lambda: life.mind.s.get("name"))
    if port:
        print(f"Gallery of its creations: http://<this machine's address>:{port}  (gallery.py)")
    pygame.key.set_repeat(400, 40)

    running, frame = True, 0
    while running:
        dt = clock_fps.tick(config.FPS) / 1000
        for ev in pygame.event.get():
            if ev.type in (pygame.MOUSEBUTTONDOWN, pygame.KEYDOWN) or \
                    (ev.type == pygame.MOUSEMOTION and ev.buttons[0]):
                display.touched()                        # still looking: keep a peek lit
            if ev.type == pygame.QUIT:
                running = False
            elif ev.type == pygame.KEYDOWN:
                ctrl = ev.mod & pygame.KMOD_CTRL
                if ctrl and ev.key == pygame.K_q:
                    running = False
                elif view.typing is not None:           # typing a chat message
                    if ev.key == pygame.K_RETURN:
                        if view.typing.strip():
                            life.chat(view.typing.strip())
                        view.typing = None
                    elif ev.key == pygame.K_ESCAPE:
                        view.typing = None
                    elif ev.key == pygame.K_BACKSPACE:
                        view.typing = view.typing[:-1]
                    elif ev.unicode and ev.unicode.isprintable() and len(view.typing) < 200:
                        view.typing += ev.unicode
                elif ev.key == pygame.K_RETURN:
                    view.typing = ""
                    view.panel = 0
                elif ev.key in (pygame.K_TAB, pygame.K_i):
                    view.panel = (view.panel + 1) % 6
                elif ev.key == pygame.K_ESCAPE:
                    view.panel = 0
                    view.gift_menu, view.gift_pick = False, None
                    if view.letter:
                        life.read_letter(view.letter)
                        view.letter = None
                elif ev.key == pygame.K_g:
                    view.gift_menu, view.gift_pick = not view.gift_menu, None
                elif ev.key == pygame.K_F11:
                    pygame.display.toggle_fullscreen()
            elif ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1 and display.dark:
                display.peek()                                    # a tap on the dark screen only lights it
            elif ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:   # also touch taps
                pos = ev.pos
                b = view.buttons
                hit = lambda k: b.get(k) and b[k].collidepoint(pos)
                if view.letter:
                    for ans in ("approve", "later", "no"):
                        if hit(f"pitch:{ans}"):
                            life.answer_pitch(view.letter["pitch"], ans)
                    life.read_letter(view.letter)
                    view.letter = None
                elif view.gift_menu and view.gift_pick:          # choosing a gift yourself
                    picked = next((k for k in view.buttons if k.startswith(("tab:", "pick:", "qty")) and hit(k)), None)
                    if picked and picked.startswith("tab:"):
                        view.gift_pick = picked[4:]
                    elif picked and picked.startswith("pick:"):
                        life.gift(picked[5:], view.gift_qty)
                    elif picked == "qty-":
                        view.gift_qty = max(1, view.gift_qty - 1)
                    elif picked == "qty+":
                        view.gift_qty = min(10, view.gift_qty + 1)
                    elif not picked:                             # Done, or anywhere else
                        view.gift_menu, view.gift_pick = False, None
                elif view.gift_menu:
                    if hit("choose"):
                        view.gift_pick, view.gift_qty = "Seeds", 1
                        continue
                    reqs = life.mind.open_requests()
                    for i, r in enumerate(reqs[:4]):
                        if hit(f"give:{i}"):
                            life.gift(r["item"], r["qty"])
                    if hit("surprise"):
                        life.gift()
                    view.gift_menu = False
                elif hit("chat"):
                    view.typing = "" if view.typing is None else None
                    view.panel = 0
                elif hit("gift"):
                    view.gift_menu, view.panel = True, 0
                elif hit("info"):
                    view.panel = 0 if view.panel else 1
                elif view.panel:
                    view.panel = (view.panel + 1) % 6
                elif view.creature_hit(life, pos):
                    life.pat()
                elif view.mailbox_hit(pos):
                    import pitches
                    box = life.world.d.get("outbox", [])
                    p = pitches.open_pitch(life.mind)
                    unread = [l for l in box if not l["read"]] + [l for l in box if p and l.get("pitch") == p["id"]]
                    if unread:
                        view.letter = unread[0]           # letters first (and a pitch waiting for an answer); then gifts
                    else:
                        view.gift_menu = True
                elif view.thing_at(life, pos):
                    view.dragging, view.drag_pos = view.thing_at(life, pos), pos
            elif ev.type == pygame.MOUSEMOTION and view.dragging:
                view.drag_pos = ev.pos
            elif ev.type == pygame.MOUSEBUTTONUP and ev.button == 1 and view.dragging:
                thing, view.dragging = view.dragging, None
                tx, ty = view.to_tile(ev.pos)
                if (tx, ty) != (thing["x"], thing["y"]):
                    if life.world.move_thing(thing, tx, ty):
                        life.mind.event(f"Aaron moved my {thing.get('kind')}")
                    else:
                        life.notice("It can't go there.", 3)
        life.update(dt)
        display.update(life.awake_time())
        view.draw(life)
        pygame.display.flip()
        frame += 1
        if args.frames and frame >= args.frames:
            running = False

    life.save()
    display.restore()
    pygame.quit()


if __name__ == "__main__":
    main()
