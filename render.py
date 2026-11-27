"""Drawing the world with pygame. All art is generated in code (no image files).

To swap in a real tileset later, replace the _draw_* functions with blits.
"""

import math
import random
import time

import pygame

import config
from world import (BED, BENCH, CHEST, CROPS, DESK, HOUSE, HOUSE_DOOR, INSIDE, MAILBOX, OAK, PLANT, POND_C,
                   POND_R, RUG, SHELVES, in_house)

MAP_W, MAP_H = config.MAP_W, config.MAP_H     # one screen: one area of the world

T = config.TILE
SW, SH = config.SCREEN_W, config.SCREEN_H
BAR = SH - MAP_H * T   # status bar height
SPRITE, SCALE = 48, 14   # creature drawn at 48px, shown at 1.4x with chunky pixels

GRASS = {"spring": (112, 186, 82), "summer": (96, 168, 70), "autumn": (156, 164, 86), "winter": (222, 230, 238)}
OUTLINE = (52, 38, 42)
WOOD, WOOD_D, WOOD_L = (176, 120, 78), (122, 80, 52), (204, 154, 104)
FLOOR = (196, 152, 104)
WALLPAPER = (232, 214, 182)
LEAVES = {"spring": [(70, 150, 60), (95, 175, 70)], "summer": [(50, 125, 50), (70, 150, 55)],
          "autumn": [(205, 110, 40), (225, 160, 50)], "winter": [(200, 215, 225), (240, 245, 250)]}
COLOURS = {"teal": (60, 190, 180), "blue": (90, 150, 235), "red": (230, 90, 80), "green": (110, 200, 100),
           "purple": (165, 110, 220), "pink": (240, 140, 190), "orange": (245, 160, 60),
           "yellow": (250, 210, 70), "white": (240, 240, 240), "grey": (170, 170, 180), "gray": (170, 170, 180),
           "black": (70, 70, 80), "brown": (170, 120, 80), "gold": (235, 190, 60)}
PLACE_GROUND = {"void", "forest", "heath", "rock", "minefloor", "rails", "twall", "stonefloor"}
FORAGE_COL = {"daffodil": (250, 220, 60), "wild leek": (120, 200, 90), "dandelion": (250, 230, 80),
              "wild berries": (150, 40, 120), "sweet pea": (230, 140, 200), "feather": (245, 245, 250),
              "mushroom": (200, 70, 60), "hazelnut": (160, 110, 60), "red leaf": (210, 60, 40),
              "winter root": (190, 140, 110), "holly sprig": (200, 30, 40), "icicle": (200, 235, 255),
              "shiny pebble": (200, 210, 230), "snail shell": (220, 180, 130), "lost button": (90, 120, 220)}


def colour_for(name):
    if not name:
        return (250, 200, 80)
    name = str(name).strip().lower()
    if name.startswith("#") and len(name) == 7:
        try:
            return tuple(int(name[i:i + 2], 16) for i in (1, 3, 5))
        except ValueError:
            pass
    for k, v in COLOURS.items():
        if k in name:
            return v
    rnd = random.Random(name)
    return (rnd.randint(80, 240), rnd.randint(80, 240), rnd.randint(80, 240))


_shadows = {}


def shadow(surface, rect, alpha):
    """Soft see-through ellipse (pygame.draw ignores alpha on normal surfaces)."""
    x, y, w, h = (int(v) for v in rect)
    key = (w, h, alpha)
    if key not in _shadows:
        sh = pygame.Surface((w, h), pygame.SRCALPHA)
        pygame.draw.ellipse(sh, (0, 0, 0, alpha), (0, 0, w, h))
        _shadows[key] = sh
    surface.blit(_shadows[key], (x, y))


def shade(c, f):
    return tuple(max(0, min(255, int(v * f))) for v in c)


class Renderer:
    def __init__(self, screen):
        self.screen = screen
        pygame.font.init()
        self.font = pygame.font.Font(None, 20)
        self.small = pygame.font.Font(None, 16)
        self.big = pygame.font.Font(None, 26)
        try:
            self.mono = pygame.font.SysFont("dejavusansmono,monospace", 12)
        except Exception:
            self.mono = self.small
        self.bg = None
        self.bg_sig = None
        self.view = None         # the whole world, drawn in world coordinates; the screen shows one area of it
        self.cam = (0, 0)        # top-left of the area on screen, in world pixels
        self.rain = [(random.uniform(0, SW), random.uniform(0, SH)) for _ in range(90)]
        self.buttons = {}        # name -> rect, for touch
        self.typing = None       # current chat text, or None
        self.panel = 0           # 0 closed, 1 = its self, 2 = its things, 3 = its discoveries, 4 = its works
        self.letter = None       # a letter from the mailbox, open on screen
        self.gift_menu = False
        self.gift_pick = None        # with the gift menu open: the kind of thing you're choosing from
        self.gift_qty = 1
        self.dragging = None     # a build/decoration being moved by touch
        self.drag_pos = (0, 0)

    # ================================================================ background
    def _signature(self, world, n_books=0):
        things = tuple((d["x"], d["y"], d.get("kind")) for d in world.d["decor"] + world.d["builds"])
        fix = tuple(sorted((k, f["state"]) for k, f in world.d.get("fixtures", {}).items()))
        bits = (tuple(sorted(world.d.get("rubble", {}))), tuple(sorted(k for k, s in world.d.get("seams", {}).items()
                                                                       if s["hp"] > 0)))
        return (world.season, tuple(tuple(r) for r in world.d["ground"]), things, n_books, fix, bits)

    def _build_bg(self, world, n_books=0):
        ww, wh = len(world.d["ground"][0]), len(world.d["ground"])
        bg = pygame.Surface((ww * T, wh * T))
        season = world.season
        for y in range(wh):
            for x in range(ww):
                self._ground(bg, world, x, y, season)
        self._places(bg, world, season)
        self._pond(bg, season)
        for f in world.d["flowers"]:
            self._flower(bg, f[0], f[1], season)
        self._house(bg, n_books)
        self._mailbox(bg)
        self._bench(bg)
        for tx, ty in sorted(world.d["trees"], key=lambda t: t[1]):     # back to front
            self._tree(bg, tx, ty, season, big=(tx, ty) == tuple(OAK))
        for dec in world.d["decor"]:
            if dec is not self.dragging:
                self._decor(bg, dec)
        for b in sorted(world.d["builds"], key=lambda b: b["y"]):
            if b is not self.dragging:
                self._build(bg, b)
        self.bg = bg

    # ---------------------------------------------------------------- the other places (areas.py)
    def _place_ground(self, s, g, r, rnd, season):
        if g == "void":
            pygame.draw.rect(s, (12, 10, 16), r)
        elif g == "forest":
            base = shade(LEAVES[season][0], 0.62) if season != "winter" else (205, 214, 224)
            pygame.draw.rect(s, base, r)
            for _ in range(5):                       # leaf litter, needles, twigs
                px, py = r.x + rnd.randint(2, T - 3), r.y + rnd.randint(2, T - 3)
                c = rnd.choice(((150, 110, 60), (120, 90, 50), shade(base, 1.25), shade(base, 0.8)))
                pygame.draw.circle(s, c, (px, py), rnd.choice((1, 1, 2)))
        elif g == "heath":
            base = shade(GRASS[season], 1.06)
            pygame.draw.rect(s, base, r)
            if rnd.random() < 0.35:
                pygame.draw.ellipse(s, (150, 150, 140), (r.x + rnd.randint(2, 18), r.y + rnd.randint(4, 20), 9, 6))
            for _ in range(3):
                px, py = r.x + rnd.randint(3, T - 5), r.y + rnd.randint(5, T - 3)
                pygame.draw.line(s, shade(base, 0.78), (px, py), (px + 1, py - 4))
        elif g == "rock":
            base = (64, 56, 52)
            pygame.draw.rect(s, base, r)
            for _ in range(2):
                x0, y0 = r.x + rnd.randint(2, T - 8), r.y + rnd.randint(2, T - 8)
                pygame.draw.line(s, (44, 38, 36), (x0, y0), (x0 + rnd.randint(3, 8), y0 + rnd.randint(2, 7)), 1)
            pygame.draw.circle(s, (80, 72, 66), (r.x + rnd.randint(4, T - 4), r.y + rnd.randint(4, T - 4)), 2)
        elif g in ("minefloor", "rails"):
            base = (110, 92, 74)
            pygame.draw.rect(s, base, r)
            for _ in range(4):
                pygame.draw.circle(s, shade(base, rnd.choice((0.85, 1.15))),
                                   (r.x + rnd.randint(2, T - 3), r.y + rnd.randint(2, T - 3)), 1)
            if g == "rails":
                for xx in range(r.x + 3, r.right, 8):          # sleepers
                    pygame.draw.rect(s, (90, 64, 42), (xx, r.y + 9, 4, 15))
                for yy in (r.y + 11, r.y + 21):                 # rails
                    pygame.draw.line(s, (150, 150, 160), (r.x, yy), (r.right, yy), 2)
        elif g == "twall":
            pygame.draw.rect(s, (118, 112, 124), r)
            for row in range(4):
                yy = r.y + row * 8
                off = 0 if row % 2 else 8
                pygame.draw.line(s, (88, 82, 96), (r.x, yy), (r.right, yy))
                for xx in range(r.x + off, r.right, 16):
                    pygame.draw.line(s, (88, 82, 96), (xx, yy), (xx, yy + 8))
        elif g == "stonefloor":
            pygame.draw.rect(s, (150, 144, 150), r)
            pygame.draw.rect(s, (126, 120, 128), r, 1)
            if rnd.random() < 0.3:
                pygame.draw.line(s, (126, 120, 128), (r.x + 4, r.y + rnd.randint(6, 26)), (r.x + rnd.randint(10, 28), r.y + 16))

    ORE_COL = {"coal": (30, 30, 34), "copper ore": (214, 120, 60), "iron ore": (170, 90, 80), "gem": (120, 230, 240),
               "fossil": (236, 228, 200), "stone": (150, 146, 140)}

    def _places(self, s, world, season):
        """Logs, rubble, ore seams and the gates and workstations of the other areas."""
        d = world.d
        import areas
        rx, ry = areas.RING                              # a fairy ring of little mushrooms in the clearing
        for i in range(10):
            a = i / 10 * math.tau
            mx, my = int((rx + 0.5) * T + math.cos(a) * 46), int((ry + 0.5) * T + math.sin(a) * 34)
            pygame.draw.rect(s, (235, 225, 210), (mx - 1, my, 3, 5))
            pygame.draw.ellipse(s, (200, 70, 60) if i % 3 else (230, 200, 120), (mx - 4, my - 4, 9, 6))
            pygame.draw.circle(s, (255, 245, 235), (mx - 1, my - 2), 1)
        for k in d.get("logs", {}):
            x, y = (int(v) * T for v in k.split(","))
            pygame.draw.ellipse(s, OUTLINE, (x + 1, y + 11, 30, 14))
            pygame.draw.ellipse(s, (128, 90, 58), (x + 2, y + 12, 28, 12))
            pygame.draw.ellipse(s, (196, 158, 110), (x + 22, y + 12, 9, 12))
            pygame.draw.ellipse(s, (150, 110, 70), (x + 24, y + 15, 5, 6), 1)
        for k in d.get("rubble", {}):
            self._rubble(s, *(int(v) * T for v in k.split(",")))
        for k, seam in d.get("seams", {}).items():
            if seam["hp"] <= 0:
                continue
            x, y = (int(v) * T for v in k.split(","))
            rnd = random.Random(x * 3 + y)
            col = self.ORE_COL.get(seam["ore"], (200, 200, 200))
            for _ in range(4):
                cx, cy = x + rnd.randint(6, T - 6), y + rnd.randint(6, T - 6)
                pygame.draw.polygon(s, col, [(cx, cy - 3), (cx + 3, cy), (cx, cy + 3), (cx - 3, cy)])
                if seam["ore"] == "gem":
                    pygame.draw.circle(s, (255, 255, 255), (cx, cy - 1), 1)
        for name, f in d.get("fixtures", {}).items():
            x, y, st = f["x"] * T, f["y"] * T, f["state"]
            cx = x + T // 2
            if name == "bramble" and st == "closed":
                for i in range(7):
                    rnd = random.Random(i)
                    pygame.draw.circle(s, (46, 80, 40), (x + 4 + rnd.randint(0, 24), y + 6 + rnd.randint(0, 20)), 7)
                for i in range(6):
                    rnd = random.Random(i + 9)
                    px, py = x + rnd.randint(3, 29), y + rnd.randint(3, 29)
                    pygame.draw.line(s, (120, 80, 60), (px, py), (px + 3, py - 3), 1)
                    pygame.draw.circle(s, (110, 40, 90), (px, py), 2)
            elif name == "mine rubble":
                pygame.draw.rect(s, (24, 20, 22), (x + 4, y + 4, T - 8, T - 4), border_radius=6)   # the shaft
                pygame.draw.rect(s, WOOD_D, (x + 2, y + 2, 4, T - 2))
                pygame.draw.rect(s, WOOD_D, (x + T - 6, y + 2, 4, T - 2))
                pygame.draw.rect(s, WOOD_D, (x, y, T, 5))
                if st == "closed":
                    self._rubble(s, x, y + 4, big=True)
            elif name == "cave-in":
                if st == "closed":
                    self._rubble(s, x, y, big=True, dark=True)
                else:
                    pygame.draw.rect(s, WOOD_D, (x + 2, y, 4, T))
                    pygame.draw.rect(s, WOOD_D, (x + T - 6, y, 4, T))
                    pygame.draw.rect(s, WOOD_D, (x, y, T, 4))
            elif name == "tower door":
                if st == "closed":
                    pygame.draw.rect(s, OUTLINE, (x + 3, y, T - 6, T), border_radius=4)
                    pygame.draw.rect(s, (110, 76, 48), (x + 5, y + 2, T - 10, T - 2), border_radius=3)
                    for xx in (x + 11, x + 17):
                        pygame.draw.line(s, (80, 54, 34), (xx, y + 3), (xx, y + T - 1))
                    pygame.draw.rect(s, (90, 90, 100), (x + 5, y + 9, T - 10, 3))
                    pygame.draw.rect(s, (200, 170, 60), (cx - 3, y + 15, 6, 6), border_radius=1)   # padlock
                else:
                    pygame.draw.rect(s, (40, 34, 40), (x + 5, y, T - 10, T))
            elif name == "forge":
                pygame.draw.rect(s, OUTLINE, (x + 1, y + 4, T - 2, T - 4), border_radius=3)
                pygame.draw.rect(s, (150, 80, 60), (x + 2, y + 5, T - 4, T - 6), border_radius=3)
                for yy in range(y + 9, y + T, 6):
                    pygame.draw.line(s, (110, 56, 44), (x + 2, yy), (x + T - 3, yy))
                pygame.draw.rect(s, (40, 30, 30) if st == "broken" else (250, 150, 50), (x + 9, y + 16, 14, 9), border_radius=3)
                if st == "broken":
                    pygame.draw.line(s, (60, 40, 40), (x + 6, y + 6), (x + 14, y + 14), 2)
            elif name == "alembic":
                pygame.draw.rect(s, WOOD_D, (x + 4, y + 24, T - 8, 4))
                pygame.draw.circle(s, OUTLINE, (cx - 4, y + 18), 8)
                pygame.draw.circle(s, (190, 230, 200) if st == "broken" else (120, 220, 140), (cx - 4, y + 18), 7)
                pygame.draw.line(s, OUTLINE, (cx, y + 12), (cx + 10, y + 5), 3)
                if st == "broken":
                    pygame.draw.line(s, OUTLINE, (cx - 8, y + 14), (cx - 2, y + 22), 1)
                    pygame.draw.line(s, OUTLINE, (cx - 2, y + 14), (cx - 6, y + 20), 1)
            elif name == "stairs":
                for i in range(4):
                    if st == "broken" and i == 2:
                        continue
                    pygame.draw.rect(s, (110, 84, 60), (x + 2 + i * 7, y + 22 - i * 6, 8, 6 + i * 6))
                    pygame.draw.rect(s, OUTLINE, (x + 2 + i * 7, y + 22 - i * 6, 8, 6 + i * 6), 1)
            elif name == "telescope":
                pygame.draw.line(s, WOOD_D, (cx, y + 18), (cx - 7, y + 30), 2)
                pygame.draw.line(s, WOOD_D, (cx, y + 18), (cx + 7, y + 30), 2)
                pygame.draw.line(s, OUTLINE, (cx - 10, y + 22), (cx + 10, y + 6), 7)
                pygame.draw.line(s, (200, 170, 80), (cx - 10, y + 22), (cx + 10, y + 6), 5)
            elif name.startswith("tomes"):
                pygame.draw.rect(s, (90, 62, 40), (x + 1, y + 2, T - 2, T - 4))
                for i in range(2):
                    for j, c in enumerate(((120, 60, 140), (60, 110, 90), (140, 50, 50), (60, 70, 140), (170, 140, 60))):
                        pygame.draw.rect(s, c, (x + 3 + j * 5, y + 4 + i * 13, 4, 11))
            elif name == "minecart":
                wheel = [(x + 8, y + 26), (x + 24, y + 26)] if st != "broken" else [(x + 8, y + 26)]
                tilt = 0 if st != "broken" else 4
                pygame.draw.polygon(s, OUTLINE, [(x + 2, y + 8 + tilt), (x + 30, y + 8), (x + 27, y + 24), (x + 5, y + 24 + tilt // 2)])
                pygame.draw.polygon(s, (120, 110, 104), [(x + 4, y + 10 + tilt), (x + 28, y + 10), (x + 25, y + 22), (x + 7, y + 22 + tilt // 2)])
                for wx, wy in wheel:
                    pygame.draw.circle(s, OUTLINE, (wx, wy), 4)

    def _peddler(self, life):
        """The travelling peddler's cart, on Wednesdays (peddler.py)."""
        import peddler
        p = life.world.d.get("peddler") or {}
        if not peddler.here(life.world, life.clock) or p.get("day") != life.clock.now().date().isoformat():
            return
        s, (x, y) = self.screen, (peddler.SPOT[0] * T, peddler.SPOT[1] * T)
        shadow(s, (x - 6, y + 24, T + 16, 8), 70)
        pygame.draw.rect(s, OUTLINE, (x - 6, y + 6, T + 8, 18), border_radius=3)
        pygame.draw.rect(s, (150, 60, 70), (x - 5, y + 7, T + 6, 16), border_radius=3)
        for i, c in enumerate(((240, 200, 90), (120, 180, 220), (200, 120, 200))):
            pygame.draw.rect(s, c, (x - 2 + i * 10, y + 2, 8, 6), border_radius=2)
        for wx in (x + 1, x + T - 3):
            pygame.draw.circle(s, OUTLINE, (wx, y + 25), 5)
            pygame.draw.circle(s, WOOD, (wx, y + 25), 3)
        hx = x + T + 10                                   # the peddler: a hooded figure with a lantern
        pygame.draw.polygon(s, OUTLINE, [(hx - 8, y + 28), (hx, y + 2), (hx + 8, y + 28)])
        pygame.draw.polygon(s, (80, 70, 120), [(hx - 7, y + 27), (hx, y + 4), (hx + 7, y + 27)])
        pygame.draw.circle(s, (30, 26, 40), (hx, y + 10), 4)
        pygame.draw.circle(s, (250, 230, 140), (hx - 1, y + 9), 1)
        pygame.draw.circle(s, (250, 230, 140), (hx + 2, y + 9), 1)

    def _rubble(self, s, x, y, big=False, dark=False):
        rnd = random.Random(x + y * 7)
        for _ in range(9 if big else 6):
            c = rnd.choice(((120, 116, 110), (150, 146, 140), (100, 96, 92))) if not dark else (80, 72, 66)
            r = rnd.randint(4, 7 if big else 6)
            cx, cy = x + rnd.randint(6, T - 6), y + rnd.randint(10, T - 4)
            pygame.draw.circle(s, OUTLINE, (cx, cy), r + 1)
            pygame.draw.circle(s, c, (cx, cy), r)

    # ---------------------------------------------------------------- builds
    def _build(self, s, b, x=None, y=None):
        x = b["x"] * T if x is None else x
        y = b["y"] * T if y is None else y
        e, kind = b.get("effect"), b.get("kind", "")
        cx = x + T // 2
        shadow(s, (x + 5, y + 24, T - 10, 7), 60)
        if b.get("shapes"):                          # one it designed itself (pitches.py)
            import art
            art.draw_art(s, "design", b["shapes"], pygame.Rect(x + 1, y - 4, T - 2, T + 2), ground=False)
            return
        if e == "storage":
            r = pygame.Rect(x + 4, y + 8, T - 8, 21)
            pygame.draw.rect(s, OUTLINE, r.inflate(2, 2), border_radius=2)
            pygame.draw.rect(s, WOOD_L, r, border_radius=2)
            for yy in (r.y + 7, r.y + 14):
                pygame.draw.line(s, WOOD_D, (r.x, yy), (r.right - 1, yy))
            pygame.draw.line(s, WOOD_D, (r.x + 2, r.y + 2), (r.right - 3, r.bottom - 3), 2)
        elif e == "seat":
            pygame.draw.rect(s, OUTLINE, (cx - 7, y + 17, 3, 11))
            pygame.draw.rect(s, OUTLINE, (cx + 4, y + 17, 3, 11))
            pygame.draw.ellipse(s, OUTLINE, (cx - 10, y + 11, 20, 10))
            pygame.draw.ellipse(s, WOOD_L, (cx - 9, y + 12, 18, 8))
        elif e == "scarecrow":
            pygame.draw.line(s, WOOD_D, (cx, y + 30), (cx, y + 2), 3)
            pygame.draw.line(s, WOOD_D, (cx - 12, y + 13), (cx + 12, y + 13), 3)
            pygame.draw.rect(s, (90, 120, 170), (cx - 6, y + 11, 12, 11))
            for dx in (-12, 12):
                pygame.draw.line(s, (230, 200, 90), (cx + dx, y + 13), (cx + dx + (2 if dx > 0 else -2), y + 18), 2)
            pygame.draw.circle(s, (235, 205, 120), (cx, y + 6), 5)
            pygame.draw.rect(s, (80, 60, 50), (cx - 7, y + 1, 14, 3))
            pygame.draw.rect(s, (80, 60, 50), (cx - 4, y - 3, 8, 5))
        elif e == "compost":
            r = pygame.Rect(x + 6, y + 9, T - 12, 20)
            pygame.draw.rect(s, OUTLINE, r.inflate(2, 2), border_radius=3)
            pygame.draw.rect(s, (80, 130, 80), r, border_radius=3)
            pygame.draw.rect(s, (60, 105, 62), (r.x - 1, r.y - 2, r.width + 2, 5), border_radius=2)
            for i in range(3):
                pygame.draw.line(s, (60, 105, 62), (r.x + 4 + i * 6, r.y + 6), (r.x + 4 + i * 6, r.bottom - 3))
        elif e == "bird_feeder":
            pygame.draw.line(s, WOOD_D, (cx, y + 30), (cx, y + 10), 3)
            pygame.draw.polygon(s, OUTLINE, [(cx - 11, y + 9), (cx, y), (cx + 11, y + 9)])
            pygame.draw.polygon(s, (190, 80, 70), [(cx - 9, y + 8), (cx, y + 2), (cx + 9, y + 8)])
            pygame.draw.rect(s, WOOD, (cx - 8, y + 9, 16, 7))
            pygame.draw.rect(s, (200, 170, 100), (cx - 6, y + 11, 12, 3))
        elif e == "lantern":
            pygame.draw.line(s, (60, 60, 70), (cx, y + 30), (cx, y + 4), 2)
            pygame.draw.line(s, (60, 60, 70), (cx, y + 4), (cx + 7, y + 4), 2)
            pygame.draw.rect(s, OUTLINE, (cx + 3, y + 5, 9, 12), border_radius=2)
            pygame.draw.rect(s, (250, 215, 120), (cx + 4, y + 7, 7, 9), border_radius=2)
        elif e == "campfire":
            for i, (dx, dy) in enumerate(((-9, 4), (-4, 7), (3, 7), (8, 4), (0, 1))):
                pygame.draw.circle(s, (120, 120, 125), (cx + dx, y + 20 + dy), 4)
            pygame.draw.line(s, WOOD_D, (cx - 7, y + 24), (cx + 7, y + 20), 3)
            pygame.draw.line(s, WOOD_D, (cx - 7, y + 20), (cx + 7, y + 24), 3)
            flick = int(math.sin(time.time() * 9) * 2)
            pygame.draw.polygon(s, (240, 120, 40), [(cx - 6, y + 21), (cx, y + 7 + flick), (cx + 6, y + 21)])
            pygame.draw.polygon(s, (250, 210, 80), [(cx - 3, y + 21), (cx, y + 12 - flick), (cx + 3, y + 21)])
        elif e == "net":
            pygame.draw.line(s, WOOD_D, (cx - 10, y + 28), (cx - 10, y + 8), 2)
            pygame.draw.line(s, WOOD_D, (cx + 10, y + 28), (cx + 10, y + 8), 2)
            for yy in range(10, 27, 4):
                pygame.draw.line(s, (200, 190, 150), (cx - 10, y + yy), (cx + 10, y + yy), 1)
            for xx in range(-6, 9, 4):
                pygame.draw.line(s, (200, 190, 150), (cx + xx, y + 9), (cx + xx, y + 27), 1)
        elif e == "sprinkler":
            pygame.draw.circle(s, OUTLINE, (cx, y + 20), 6)
            pygame.draw.circle(s, (170, 175, 185), (cx, y + 20), 5)
            pygame.draw.rect(s, (120, 125, 135), (cx - 1, y + 10, 3, 10))
            pygame.draw.circle(s, (150, 200, 240), (cx, y + 9), 3)
        elif "chime" in kind:
            pygame.draw.line(s, WOOD_D, (cx, y + 30), (cx, y + 2), 2)
            pygame.draw.line(s, WOOD_D, (cx - 10, y + 4), (cx + 10, y + 4), 2)
            for i, dx in enumerate((-8, -3, 2, 7)):
                pygame.draw.line(s, (200, 205, 215), (cx + dx, y + 5), (cx + dx, y + 13 + (i % 2) * 4), 2)
        elif "sculpture" in kind or "statue" in kind:
            pygame.draw.rect(s, OUTLINE, (cx - 9, y + 21, 18, 9))
            pygame.draw.rect(s, (160, 160, 165), (cx - 8, y + 22, 16, 7))
            pygame.draw.ellipse(s, OUTLINE, (cx - 8, y + 3, 16, 20))
            pygame.draw.ellipse(s, (185, 185, 190), (cx - 7, y + 4, 14, 18))
            pygame.draw.circle(s, (150, 150, 155), (cx + 2, y + 9), 2)
        else:   # something from a recipe this renderer doesn't know: a crafted thing in its own colour
            col = colour_for(kind)
            pygame.draw.rect(s, OUTLINE, (cx - 9, y + 9, 18, 20), border_radius=4)
            pygame.draw.rect(s, col, (cx - 8, y + 10, 16, 18), border_radius=4)
            pygame.draw.circle(s, shade(col, 1.3), (cx, y + 16), 4)

    def _build_life(self, life):
        """Birds at the feeder, lanterns glowing."""
        t = time.time()
        for b in life.world.builds("bird_feeder"):
            if life.clock.light() > 0.3:
                for i in range(2):
                    ph = t * 0.4 + i * 2.1 + b["x"]
                    if math.sin(ph) > -0.2:
                        bx = b["x"] * T + 16 + int(math.cos(ph * 0.7) * 14)
                        by = b["y"] * T + 26 + int(abs(math.sin(ph * 5)) * -3)
                        col = (120, 90, 70) if i else (200, 80, 60)
                        pygame.draw.circle(self.screen, col, (bx, by), 3)
                        pygame.draw.circle(self.screen, (240, 200, 90), (bx + (2 if i else -2), by), 1)

    def _work_site(self, life):
        """A project under way (crafting.progress): a frame of posts and planks at the site,
        growing with each session, and its materials stacked beside it."""
        work = life.mind.s.get("project_work") or {}
        if not work.get("laid") or not work.get("tile"):
            return
        x, y = work["tile"][0] * T, work["tile"][1] * T
        f = work["done"] / max(1, work["of"])
        s = self.screen
        shadow(s, (x + 3, y + 25, T - 6, 6), 50)
        top = y + 30 - int(4 + 22 * f)                       # the frame rises as the work goes on
        for px in (x + 5, x + T - 8):
            pygame.draw.rect(s, OUTLINE, (px - 1, top - 1, 5, y + 30 - top + 1))
            pygame.draw.rect(s, WOOD_L, (px, top, 3, y + 30 - top))
        for i in range(1 + int(f * 4)):
            yy = y + 27 - i * 6
            if yy >= top:
                pygame.draw.rect(s, WOOD_D, (x + 4, yy, T - 10, 3))
        pygame.draw.rect(s, WOOD, (x + T - 6, y + 22, 7, 3))   # a little stack of timber
        pygame.draw.rect(s, WOOD_D, (x + T - 6, y + 25, 7, 3))

    def _lantern_glow(self, life):
        dark = 1 - life.clock.light()
        if dark < 0.2:
            return
        for b in life.world.builds("lantern"):
            if not hasattr(self, "_lglow"):
                g = pygame.Surface((90, 90))
                for i in range(15, 0, -1):
                    f = i / 15
                    pygame.draw.circle(g, (int(130 * (1 - f)), int(95 * (1 - f)), int(35 * (1 - f))), (45, 45), int(45 * f))
                self._lglow = g
            g = self._lglow.copy()
            g.fill((int(255 * dark),) * 3, special_flags=pygame.BLEND_RGB_MULT)
            self.screen.blit(g, (b["x"] * T + 24 - 45, b["y"] * T + 11 - 45), special_flags=pygame.BLEND_RGB_ADD)
            pygame.draw.rect(self.screen, (255, 230, 150), (b["x"] * T + 20, b["y"] * T + 7, 7, 9), border_radius=2)

    def _pond(self, bg, season):
        cx, cy = POND_C[0] * T, POND_C[1] * T
        def ell(rx, ry, col, width=0, dy=0):
            pygame.draw.ellipse(bg, col, (cx - rx * T, cy - ry * T + dy, 2 * rx * T, 2 * ry * T), width)
        frozen = season == "winter"
        ell(POND_R[0] + 0.9, POND_R[1] + 0.9, (226, 206, 150))                        # sand
        ell(POND_R[0] + 0.9, POND_R[1] + 0.9, (204, 182, 126), 2)
        ell(POND_R[0] + 0.2, POND_R[1] + 0.2, (96, 84, 70))                           # muddy bank
        ell(POND_R[0], POND_R[1], (176, 214, 236) if frozen else (66, 132, 206))      # water
        ell(POND_R[0] - 0.5, POND_R[1] - 0.45, (196, 226, 244) if frozen else (82, 150, 220), dy=6)
        rnd = random.Random(5)
        if not frozen:
            for _ in range(4):                                                        # lily pads
                a = rnd.uniform(0, math.tau)
                px = cx + math.cos(a) * (POND_R[0] - 0.9) * T
                py = cy + math.sin(a) * (POND_R[1] - 0.7) * T
                pygame.draw.circle(bg, (60, 140, 70), (int(px), int(py)), 7)
                pygame.draw.polygon(bg, (82, 150, 220), [(px, py), (px + 8, py - 3), (px + 8, py + 3)])
                if rnd.random() < 0.5:
                    pygame.draw.circle(bg, (245, 170, 200), (int(px - 2), int(py - 2)), 3)
            for _ in range(7):                                                        # reeds on the bank
                a = rnd.uniform(math.pi * 0.1, math.pi * 0.9) + (math.pi if rnd.random() < 0.4 else 0)
                px = cx + math.cos(a) * (POND_R[0] + 0.25) * T
                py = cy + math.sin(a) * (POND_R[1] + 0.25) * T
                for k in (-3, 0, 3):
                    pygame.draw.line(bg, (70, 120, 55), (px + k, py), (px + k * 1.6, py - 12 - abs(k)), 2)
                pygame.draw.rect(bg, (120, 80, 50), (px - 1, py - 15, 3, 6))
        else:
            for i in range(5):
                x0 = cx - 50 + rnd.randint(0, 90)
                y0 = cy - 25 + rnd.randint(0, 45)
                pygame.draw.line(bg, (235, 245, 252), (x0, y0), (x0 + 16, y0 - 5), 2)

    def _ground(self, s, world, x, y, season):
        g = world.ground(x, y)
        r = pygame.Rect(x * T, y * T, T, T)
        rnd = random.Random(x * 131 + y * 7)
        grass = GRASS[season]
        if g in ("floor", "wall"):
            return                                   # the house draws itself
        if g in PLACE_GROUND:                        # the woods, the mine, the tower (see _place_ground)
            return self._place_ground(s, g, r, rnd, season)
        pygame.draw.rect(s, grass, r)                # everything sits on grass
        if g in ("water", "sand"):
            return                                   # the pond is drawn as smooth ellipses afterwards
        if g == "grass":
            if rnd.random() < 0.3:                   # soft darker patches break up the grid
                pygame.draw.ellipse(s, shade(grass, 0.95), (r.x + rnd.randint(-4, 12), r.y + rnd.randint(0, 16),
                                                           rnd.randint(14, 24), rnd.randint(8, 12)))
            for _ in range(4):
                px, py = r.x + rnd.randint(3, T - 5), r.y + rnd.randint(5, T - 3)
                c = shade(grass, 0.8)
                pygame.draw.line(s, c, (px, py), (px - 2, py - 4))
                pygame.draw.line(s, c, (px + 1, py), (px + 3, py - 5))
            if rnd.random() < 0.35:
                pygame.draw.circle(s, shade(grass, 1.12), (r.x + rnd.randint(4, T - 4), r.y + rnd.randint(4, T - 4)), 1)
        elif g == "path":
            def is_path(nx, ny):
                if (nx, ny) == HOUSE_DOOR:
                    return True
                return 0 <= ny < len(world.d["ground"]) and 0 <= nx < len(world.d["ground"][0]) \
                    and world.ground(nx, ny) == "path"
            col, edge = (206, 172, 120), (180, 146, 98)
            core = r.inflate(-6, -6)
            pygame.draw.rect(s, edge, core.inflate(2, 2), border_radius=7)
            pygame.draw.rect(s, col, core, border_radius=6)
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                if is_path(x + dx, y + dy):
                    ext = core.copy()
                    if dx: ext.width += 4; ext.x -= 4 if dx < 0 else 0
                    if dy: ext.height += 4; ext.y -= 4 if dy < 0 else 0
                    pygame.draw.rect(s, col, ext)
                    if dx:
                        pygame.draw.line(s, edge, (ext.x, ext.y - 1), (ext.right, ext.y - 1))
                        pygame.draw.line(s, edge, (ext.x, ext.bottom), (ext.right, ext.bottom))
                    else:
                        pygame.draw.line(s, edge, (ext.x - 1, ext.y), (ext.x - 1, ext.bottom))
                        pygame.draw.line(s, edge, (ext.right, ext.y), (ext.right, ext.bottom))
            for _ in range(3):
                px, py = r.x + rnd.randint(6, T - 7), r.y + rnd.randint(6, T - 7)
                pygame.draw.circle(s, shade(col, 0.84), (px, py), rnd.choice((1, 2)))
        elif g == "soil":
            base = (118, 80, 54)
            pygame.draw.rect(s, base, r.inflate(-2, -2), border_radius=3)
            for i in range(4):
                yy = r.y + 6 + i * 7
                pygame.draw.line(s, shade(base, 0.72), (r.x + 4, yy), (r.right - 5, yy), 2)
                pygame.draw.line(s, shade(base, 1.18), (r.x + 4, yy - 2), (r.right - 5, yy - 2))
            pygame.draw.rect(s, shade(base, 0.68), r.inflate(-2, -2), 1, border_radius=3)

    def _flower(self, s, x, y, season):
        if season == "winter":
            return
        rnd = random.Random(x * 17 + y)
        col = rnd.choice([(250, 240, 250), (250, 210, 60), (240, 120, 160), (170, 140, 240)])
        for _ in range(2):
            cx, cy = x * T + rnd.randint(6, 26), y * T + rnd.randint(8, 26)
            for dx, dy in ((-2, 0), (2, 0), (0, -2), (0, 2)):
                pygame.draw.circle(s, col, (cx + dx, cy + dy), 2)
            pygame.draw.circle(s, (250, 220, 80), (cx, cy), 1)

    def _tree(self, s, x, y, season, big=False):
        cx, cy = x * T + T // 2, y * T + T // 2
        rnd = random.Random(x * 31 + y * 17)
        k = 1.5 if big else rnd.uniform(0.9, 1.1)
        shadow(s, (cx - 13 * k, cy + 7, 26 * k, 9), 70)
        if not big and rnd.random() < 0.3:                      # a pine now and then
            dark = (40, 96, 72) if season != "winter" else (70, 110, 95)
            pygame.draw.rect(s, OUTLINE, (cx - 3, cy + 2, 6, 12))
            pygame.draw.rect(s, (110, 72, 44), (cx - 2, cy + 2, 4, 11))
            for i, (w, yy) in enumerate(((13, 4), (11, -4), (8, -12))):
                pts = [(cx - w, cy + yy), (cx + w, cy + yy), (cx, cy + yy - 14)]
                pygame.draw.polygon(s, OUTLINE, [(px, py + (1 if py > cy + yy - 14 else -1)) for px, py in pts])
                pygame.draw.polygon(s, shade(dark, 1 + i * 0.08), pts)
                if season == "winter":
                    pygame.draw.polygon(s, (245, 248, 252), [(cx - w * 0.4, cy + yy - 8), (cx + w * 0.4, cy + yy - 8),
                                                             (cx, cy + yy - 14)])
            return
        pygame.draw.rect(s, OUTLINE, (cx - 3 * k - 1, cy - 2, 6 * k + 2, 15))
        pygame.draw.rect(s, (118, 78, 48), (cx - 3 * k, cy - 2, 6 * k, 14))
        pygame.draw.line(s, (92, 60, 38), (cx + k, cy), (cx + k, cy + 10))
        c1, c2 = LEAVES[season]
        blobs = [(0, -9, 13), (-7, -6, 9), (7, -6, 9), (-3, -15, 9), (4, -14, 8)]
        for dx, dy, r in blobs:                                    # outline pass
            pygame.draw.circle(s, OUTLINE, (cx + dx * k, cy + dy * k), int(r * k) + 1)
        for dx, dy, r in blobs:
            pygame.draw.circle(s, shade(c1, 0.9), (cx + dx * k, cy + dy * k), int(r * k))
        for dx, dy, r in blobs[3:] + [(-1, -10, 7)]:
            pygame.draw.circle(s, c2, (cx + (dx - 1) * k, cy + (dy - 2) * k), int(r * 0.75 * k))
        pygame.draw.circle(s, shade(c2, 1.15), (cx - 4 * k, cy - 17 * k), int(3 * k))
        if season == "autumn" and rnd.random() < 0.6:
            for _ in range(3):
                pygame.draw.circle(s, (215, 90, 40), (cx + rnd.randint(-14, 14), cy + rnd.randint(8, 13)), 2)
        if season == "winter":
            pygame.draw.ellipse(s, (250, 252, 255), (cx - 9 * k, cy - 24 * k, 16 * k, 7 * k))
        elif season == "summer" and big:
            for dx, dy in ((-8, -6), (6, -11), (2, -3)):
                pygame.draw.circle(s, (220, 60, 60), (cx + dx * k, cy + dy * k), 3)

    def _house(self, s, n_books=0):
        """A roofless cutaway, so you can see the creature at home."""
        hx, hy, hw, hh = HOUSE
        X, Y, W, H = hx * T, hy * T, hw * T, hh * T
        shadow(s, (X - 4, Y + H - 10, W + 8, 18), 60)
        # floorboards
        fl = pygame.Rect(X + T, Y + T, W - 2 * T, H - 2 * T)
        pygame.draw.rect(s, FLOOR, fl)
        rnd = random.Random(3)
        for i, yy in enumerate(range(fl.y, fl.bottom, 8)):
            pygame.draw.line(s, shade(FLOOR, 0.82), (fl.x, yy), (fl.right, yy))
            off = (i * 23) % 40
            for xx in range(fl.x + off, fl.right, 40):
                pygame.draw.line(s, shade(FLOOR, 0.86), (xx, yy), (xx, yy + 7))
            if rnd.random() < 0.5:
                pygame.draw.circle(s, shade(FLOOR, 0.9), (fl.x + rnd.randint(4, fl.width - 4), yy + 4), 1)
        # light from the doorway / soft shadow under the back wall
        pygame.draw.rect(s, shade(FLOOR, 0.8), (fl.x, fl.y, fl.width, 5))
        # back wall face with wallpaper
        bw = pygame.Rect(X + T, Y, W - 2 * T, T)
        pygame.draw.rect(s, WALLPAPER, bw)
        for xx in range(bw.x + 6, bw.right, 12):
            pygame.draw.line(s, shade(WALLPAPER, 0.93), (xx, bw.y + 6), (xx, bw.bottom - 5))
        pygame.draw.rect(s, WOOD_D, (bw.x, bw.y, bw.width, 6))                    # top beam
        pygame.draw.rect(s, WOOD, (bw.x, bw.bottom - 5, bw.width, 5))             # skirting
        # window over the bed, picture over the desk
        win = pygame.Rect(3 * T + 4, Y + 8, T - 8, 17)
        pygame.draw.rect(s, OUTLINE, win.inflate(4, 4))
        pygame.draw.rect(s, (150, 200, 240), win)
        pygame.draw.line(s, (220, 240, 255), (win.x + 3, win.bottom - 4), (win.x + 9, win.y + 3), 2)
        pygame.draw.line(s, WOOD_L, (win.centerx, win.y), (win.centerx, win.bottom), 2)
        pygame.draw.line(s, WOOD_L, (win.x, win.centery), (win.right, win.centery), 2)
        self.window = win
        pic = pygame.Rect(7 * T + 7, Y + 9, 18, 14)
        pygame.draw.rect(s, (160, 110, 60), pic.inflate(4, 4))
        pygame.draw.rect(s, (150, 200, 150), pic)
        pygame.draw.polygon(s, (90, 150, 90), [(pic.x, pic.bottom), (pic.x + 7, pic.y + 5), (pic.right, pic.bottom)])
        pygame.draw.circle(s, (250, 220, 90), (pic.right - 4, pic.y + 4), 2)
        # wall tops: sides and front, drawn as thick timber walls
        cap = (138, 94, 62)
        for (rx, ry, rw, rh) in ((X, Y, T, H), (X + W - T, Y, T, H)):
            r = pygame.Rect(rx, ry, rw, rh)
            pygame.draw.rect(s, OUTLINE, r)
            pygame.draw.rect(s, cap, r.inflate(-4, -4))
            pygame.draw.line(s, shade(cap, 1.2), (r.x + 4, r.y + 4), (r.x + 4, r.bottom - 6), 2)
            for yy in range(r.y + 12, r.bottom - 4, 14):
                pygame.draw.line(s, shade(cap, 0.8), (r.x + 4, yy), (r.right - 5, yy))
        pygame.draw.rect(s, OUTLINE, (X, Y, W, 4))
        # front wall: low, so you can see over it; door gap left open
        fy = Y + H - T
        dx0 = HOUSE_DOOR[0] * T
        for x0, x1 in ((X + T, dx0), (dx0 + T, X + W - T)):
            r = pygame.Rect(x0, fy + 8, x1 - x0, T - 8)
            pygame.draw.rect(s, WOOD, r)
            for yy in range(r.y + 6, r.bottom, 6):
                pygame.draw.line(s, shade(WOOD, 0.82), (r.x, yy), (r.right, yy))
            pygame.draw.rect(s, cap, (x0, fy + 2, x1 - x0, 8))
            pygame.draw.line(s, OUTLINE, (x0, fy + 1), (x1, fy + 1), 2)
            pygame.draw.line(s, OUTLINE, (x0, fy + T - 1), (x1, fy + T - 1), 2)
            pygame.draw.line(s, shade(cap, 1.2), (x0, fy + 3), (x1, fy + 3))
        # window on the front wall, right of the door
        fw = pygame.Rect(6 * T + 4, fy + 12, T - 8, 12)
        pygame.draw.rect(s, OUTLINE, fw.inflate(4, 4))
        pygame.draw.rect(s, (150, 200, 240), fw)
        pygame.draw.line(s, WOOD_L, (fw.centerx, fw.y), (fw.centerx, fw.bottom), 2)
        self.front_window = fw
        # open doorway, a mat outside
        pygame.draw.rect(s, OUTLINE, (dx0 - 2, fy, 4, T))
        pygame.draw.rect(s, OUTLINE, (dx0 + T - 2, fy, 4, T))
        pygame.draw.rect(s, FLOOR, (dx0 + 2, fy, T - 4, T))
        pygame.draw.rect(s, (175, 70, 60), (dx0 + 4, fy + T + 2, T - 8, 9), border_radius=2)  # doormat
        # furniture
        self._rug(s)
        self._bed(s)
        self._shelves(s, n_books)
        self._desk(s)
        self._plant(s)
        self._chest(s)

    def _rug(self, s):
        rx, ry, rw, rh = RUG
        r = pygame.Rect(rx * T + 4, ry * T + 4, rw * T - 8, rh * T - 8)
        pygame.draw.ellipse(s, (120, 50, 60), r)
        pygame.draw.ellipse(s, (180, 80, 80), r.inflate(-6, -6))
        pygame.draw.ellipse(s, (230, 190, 120), r.inflate(-16, -14), 2)
        pygame.draw.ellipse(s, (90, 140, 150), r.inflate(-34, -28))

    def _bed(self, s):
        x, y = BED[0] * T, BED[1] * T
        r = pygame.Rect(x + 2, y + 1, T - 4, 2 * T - 4)
        shadow(s, (r.x - 2, r.bottom - 6, r.width + 4, 10), 70)
        pygame.draw.rect(s, OUTLINE, r.inflate(2, 2), border_radius=4)
        pygame.draw.rect(s, WOOD_D, r, border_radius=4)
        pygame.draw.rect(s, (245, 242, 235), (r.x + 3, r.y + 3, r.width - 6, r.height - 8), border_radius=3)
        pygame.draw.rect(s, (250, 250, 255), (r.x + 5, r.y + 4, r.width - 10, 10), border_radius=4)   # pillow
        pygame.draw.rect(s, (215, 215, 230), (r.x + 5, r.y + 4, r.width - 10, 10), 1, border_radius=4)
        self._blanket(s)
        pygame.draw.rect(s, WOOD, (r.x, r.y - 3, r.width, 6), border_radius=2)                       # headboard

    def _blanket(self, s):
        x, y = BED[0] * T, BED[1] * T
        b = pygame.Rect(x + 4, y + 20, T - 8, 2 * T - 26)
        pygame.draw.rect(s, (90, 120, 190), b, border_radius=3)
        pygame.draw.rect(s, (230, 232, 245), (b.x, b.y, b.width, 4), border_radius=2)
        for i in range(1, 4):
            pygame.draw.line(s, (120, 150, 215), (b.x + 1, b.y + 4 + i * 8), (b.right - 2, b.y + 4 + i * 8))
        pygame.draw.line(s, (120, 150, 215), (b.centerx, b.y + 4), (b.centerx, b.bottom - 2))

    def _shelves(self, s, n_books):
        x0, y0 = SHELVES[0][0] * T, SHELVES[0][1] * T
        r = pygame.Rect(x0 + 2, y0 - 18, len(SHELVES) * T - 4, T + 14)
        shadow(s, (r.x, r.bottom - 5, r.width, 9), 70)
        pygame.draw.rect(s, OUTLINE, r.inflate(2, 2), border_radius=2)
        pygame.draw.rect(s, WOOD_D, r)
        pygame.draw.rect(s, WOOD, (r.x, r.y, r.width, 4))
        rows = [r.y + 5 + i * 11 for i in range(4)]
        capacity = sum(1 for _ in range((r.width - 8) // 5)) * len(rows)
        shown = min(capacity, 4 + n_books * 5) if n_books else 3
        rnd = random.Random(11)
        spines = [(210, 80, 70), (80, 130, 200), (230, 190, 80), (100, 170, 110), (170, 110, 190),
                  (235, 235, 220), (200, 120, 60)]
        k = 0
        for row in rows:
            pygame.draw.rect(s, shade(WOOD_D, 0.7), (r.x + 3, row, r.width - 6, 9))
            bx = r.x + 4
            while bx < r.right - 8 and k < shown:
                w = rnd.choice((3, 4, 4, 5))
                h = rnd.randint(6, 9)
                if rnd.random() < 0.12:            # a little gap now and then
                    bx += 3
                    continue
                c = rnd.choice(spines)
                pygame.draw.rect(s, c, (bx, row + 9 - h, w, h))
                pygame.draw.line(s, shade(c, 0.7), (bx + w - 1, row + 9 - h), (bx + w - 1, row + 8))
                bx += w + 1
                k += 1
            pygame.draw.rect(s, WOOD, (r.x + 2, row + 9, r.width - 4, 2))

    def _desk(self, s):
        x, y = DESK[0] * T, DESK[1] * T
        top = pygame.Rect(x + 1, y + 2, T - 2, 20)
        shadow(s, (x, y + 24, T, 8), 70)
        pygame.draw.rect(s, OUTLINE, (x + 3, y + 18, 4, 12))
        pygame.draw.rect(s, OUTLINE, (x + T - 7, y + 18, 4, 12))
        pygame.draw.rect(s, OUTLINE, top.inflate(2, 2), border_radius=2)
        pygame.draw.rect(s, WOOD, top, border_radius=2)
        pygame.draw.rect(s, shade(WOOD, 0.8), (top.x, top.bottom - 5, top.width, 5))
        pygame.draw.rect(s, (245, 242, 230), (x + 5, y + 6, 12, 9))                 # paper
        pygame.draw.line(s, (150, 150, 160), (x + 7, y + 9), (x + 14, y + 9))
        pygame.draw.line(s, (150, 150, 160), (x + 7, y + 12), (x + 12, y + 12))
        pygame.draw.line(s, (240, 240, 240), (x + 17, y + 15), (x + 22, y + 4), 2)  # quill
        pygame.draw.rect(s, (60, 60, 70), (x + 18, y + 12, 4, 4))                    # ink
        pygame.draw.circle(s, (240, 200, 90), (x + 26, y + 6), 4)                    # lamp
        pygame.draw.rect(s, (90, 90, 100), (x + 25, y + 9, 3, 6))
        # chair below the desk
        cx, cy = INSIDE["desk"][0] * T, INSIDE["desk"][1] * T
        pygame.draw.rect(s, OUTLINE, (cx + 7, cy + 10, 18, 18), border_radius=3)
        pygame.draw.rect(s, WOOD_L, (cx + 8, cy + 11, 16, 16), border_radius=3)
        self.lamp = (x + 26, y + 6)

    def _plant(self, s):
        x, y = PLANT[0] * T + T // 2, PLANT[1] * T + T // 2
        shadow(s, (x - 9, y + 8, 18, 6), 70)
        pygame.draw.polygon(s, OUTLINE, [(x - 8, y + 1), (x + 8, y + 1), (x + 6, y + 13), (x - 6, y + 13)])
        pygame.draw.polygon(s, (200, 110, 70), [(x - 7, y + 2), (x + 7, y + 2), (x + 5, y + 12), (x - 5, y + 12)])
        for a in range(-60, 61, 30):
            ex = x + math.sin(math.radians(a)) * 12
            ey = y - math.cos(math.radians(a)) * 14 + 2
            pygame.draw.line(s, (60, 130, 70), (x, y + 2), (ex, ey), 3)
            pygame.draw.circle(s, (80, 160, 85), (int(ex), int(ey)), 4)

    def _chest(self, s):
        x, y = CHEST[0] * T, CHEST[1] * T
        r = pygame.Rect(x + 3, y + 8, T - 6, 20)
        shadow(s, (r.x, r.bottom - 4, r.width, 8), 70)
        pygame.draw.rect(s, OUTLINE, r.inflate(2, 2), border_radius=3)
        pygame.draw.rect(s, WOOD, r, border_radius=3)
        pygame.draw.rect(s, shade(WOOD, 1.15), (r.x, r.y, r.width, 7), border_radius=3)
        pygame.draw.line(s, OUTLINE, (r.x, r.y + 7), (r.right, r.y + 7))
        pygame.draw.rect(s, (220, 180, 70), (r.centerx - 2, r.y + 5, 5, 6))

    def _mailbox(self, s):
        mx, my = MAILBOX[0] * T, MAILBOX[1] * T
        shadow(s, (mx + 8, my + 26, 16, 6), 60)
        pygame.draw.rect(s, OUTLINE, (mx + 13, my + 12, 6, 20))
        pygame.draw.rect(s, (120, 85, 55), (mx + 14, my + 12, 4, 19))
        pygame.draw.rect(s, OUTLINE, (mx + 5, my + 3, 22, 15), border_radius=5)
        pygame.draw.rect(s, (80, 110, 190), (mx + 6, my + 4, 20, 13), border_radius=4)
        pygame.draw.rect(s, (110, 140, 215), (mx + 6, my + 4, 20, 4), border_radius=4)

    def _bench(self, s):
        bx, by = BENCH[0] * T, BENCH[1] * T
        for i in range(3):
            pygame.draw.rect(s, (160, 110, 65), (bx + 1, by + 8 + i * 5, T - 2, 3))
        pygame.draw.rect(s, (110, 75, 45), (bx + 3, by + 20, 3, 9))
        pygame.draw.rect(s, (110, 75, 45), (bx + T - 6, by + 20, 3, 9))

    def _decor(self, s, d):
        x, y = d["x"] * T, d["y"] * T
        k = d["kind"]
        if k == "art_easel":                       # its painting is drawn on it each frame (_art)
            pygame.draw.line(s, (110, 78, 50), (x + 7, y + 31), (x + 13, y + 6), 2)
            pygame.draw.line(s, (110, 78, 50), (x + 25, y + 31), (x + 19, y + 6), 2)
            pygame.draw.line(s, (110, 78, 50), (x + 16, y + 20), (x + 20, y + 31), 2)
            pygame.draw.rect(s, (110, 78, 50), (x + 4, y + 20, 24, 3))
        elif k == "sculpture":                     # a plinth; the sculpture on it is drawn by _art
            shadow(s, (x + 4, y + 26, 24, 6), 60)
            pygame.draw.rect(s, OUTLINE, (x + 6, y + 17, 20, 13))
            pygame.draw.rect(s, (205, 200, 190), (x + 7, y + 18, 18, 11))
            pygame.draw.rect(s, (225, 220, 212), (x + 7, y + 18, 18, 3))
        elif k == "signpost":
            pygame.draw.rect(s, (120, 85, 55), (x + 14, y + 12, 4, 20))
            pygame.draw.rect(s, (215, 180, 120), (x + 3, y + 4, 26, 13))
            pygame.draw.line(s, (120, 90, 60), (x + 7, y + 9), (x + 24, y + 9))
            pygame.draw.line(s, (120, 90, 60), (x + 7, y + 13), (x + 20, y + 13))
        elif k == "easel":
            pygame.draw.line(s, (120, 85, 55), (x + 8, y + 30), (x + 16, y + 4), 2)
            pygame.draw.line(s, (120, 85, 55), (x + 24, y + 30), (x + 16, y + 4), 2)
            pygame.draw.rect(s, (245, 245, 235), (x + 7, y + 7, 18, 14))
            pygame.draw.circle(s, colour_for(d["title"]), (x + 16, y + 14), 4)
        elif k == "snowman":
            pygame.draw.circle(s, OUTLINE, (x + 16, y + 23), 9)
            pygame.draw.circle(s, (250, 250, 255), (x + 16, y + 23), 8)
            pygame.draw.circle(s, OUTLINE, (x + 16, y + 11), 7)
            pygame.draw.circle(s, (250, 250, 255), (x + 16, y + 11), 6)
            pygame.draw.circle(s, (30, 30, 30), (x + 14, y + 10), 1)
            pygame.draw.circle(s, (30, 30, 30), (x + 18, y + 10), 1)
            pygame.draw.polygon(s, (240, 130, 40), [(x + 16, y + 12), (x + 22, y + 13), (x + 16, y + 14)])
        elif k == "contraption":
            pygame.draw.rect(s, (150, 150, 165), (x + 6, y + 12, 20, 16))
            pygame.draw.circle(s, (200, 170, 70), (x + 16, y + 10), 6, 2)
            pygame.draw.line(s, (90, 90, 100), (x + 22, y + 12), (x + 28, y + 2), 2)
        else:
            pygame.draw.rect(s, (170, 170, 175), (x + 9, y + 22, 14, 8))
            pygame.draw.circle(s, colour_for(d["title"]), (x + 16, y + 15), 7)

    # ================================================================ dynamic layers
    def _crops(self, world):
        s = self.screen
        for key, c in world.d["crops"].items():
            x, y = map(int, key.split(","))
            px, py = x * T, y * T
            if c["watered"]:
                pygame.draw.rect(s, (90, 58, 38), (px + 2, py + 2, T - 4, T - 4))
            st, ripe = world.stage(c), world.ripe(c)
            green = (70, 160, 60)
            cx, cy = px + T // 2, py + T // 2 + 4
            if st == 0 and not ripe:
                for dx in (-5, 0, 5):
                    pygame.draw.circle(s, (70, 45, 30), (cx + dx, cy), 2)
            elif st == 1 and not ripe:
                pygame.draw.line(s, green, (cx, cy + 4), (cx, cy - 4), 2)
                pygame.draw.ellipse(s, green, (cx - 6, cy - 7, 6, 4))
                pygame.draw.ellipse(s, green, (cx, cy - 7, 6, 4))
            else:
                h = 10 if not ripe else 12
                for dx in (-6, 0, 6):
                    pygame.draw.line(s, green, (cx, cy + 5), (cx + dx, cy - h), 3)
                if ripe:
                    col = CROPS[c["type"]][1]
                    if c["type"] == "sunflower":
                        pygame.draw.line(s, green, (cx, cy + 5), (cx, cy - 16), 3)
                        pygame.draw.circle(s, col, (cx, cy - 16), 7)
                        pygame.draw.circle(s, (120, 70, 30), (cx, cy - 16), 3)
                    elif c["type"] in ("strawberry", "blueberry"):
                        for dx, dy in ((-5, -4), (4, -6), (0, 0)):
                            pygame.draw.circle(s, col, (cx + dx, cy + dy), 3)
                    else:
                        r = 8 if c["type"] == "pumpkin" else 5
                        pygame.draw.circle(s, col, (cx, cy + 2), r)
                    t = time.time() * 3 + x
                    pygame.draw.circle(s, (255, 255, 220), (px + 26, py + 5 + int(math.sin(t) * 2)), 2)

    def _forage(self, world):
        t = time.time()
        for f in world.d["forage"]:
            col = FORAGE_COL.get(f["item"], (230, 230, 230))
            cx, cy = f["x"] * T + T // 2, f["y"] * T + T // 2 + 4
            shadow(self.screen, (cx - 6, cy + 3, 12, 4), 50)
            pygame.draw.circle(self.screen, col, (cx, cy), 4)
            pygame.draw.circle(self.screen, shade(col, 0.7), (cx, cy), 4, 1)
            if int(t * 2 + f["x"]) % 4 == 0:
                pygame.draw.line(self.screen, (255, 255, 230), (cx + 6, cy - 9), (cx + 6, cy - 3))
                pygame.draw.line(self.screen, (255, 255, 230), (cx + 3, cy - 6), (cx + 9, cy - 6))

    def _water_shimmer(self, world):
        if world.season == "winter":
            return
        t = time.time()
        for y in range(MAP_H):
            for x in range(MAP_W):
                if world.ground(x, y) == "water" and (x + y + int(t)) % 3 == 0 and \
                        ((x + .5 - POND_C[0]) / (POND_R[0] - .6)) ** 2 + ((y + .5 - POND_C[1]) / (POND_R[1] - .6)) ** 2 < 1:
                    ox = int((math.sin(t + x) + 1) * 6)
                    pygame.draw.line(self.screen, (130, 185, 235), (x * T + 6 + ox, y * T + 14),
                                     (x * T + 14 + ox, y * T + 14), 2)

    def _creature(self, body, mind):
        if not body.visible:
            return
        s = self.screen
        m = mind.mood
        col = colour_for(mind.s.get("colour"))
        bob = 0
        pose = body.pose
        if pose == "walk":
            bob = abs(math.sin(body.anim * 10)) * 3
        elif pose == "dance":
            bob = abs(math.sin(body.anim * 8)) * 7
        elif pose == "work":
            bob = abs(math.sin(body.anim * 6)) * 2
        elif pose in ("idle", "sit", "read"):
            bob = math.sin(body.anim * 2) * 1
        px, py = int(body.x * T + T / 2), int(body.y * T + T / 2)
        if not (pose == "sleep" and (round(body.x), round(body.y)) == tuple(BED)):
            shadow(self.screen, (px - 15, py + 11, 30, 8), 70)
        fx = body.effect["kind"] if body.effect else None       # a potion's effect (potions.py)
        if fx == "float":
            py -= int(8 + math.sin(body.anim * 2) * 2)
        elif fx == "featherfall":
            py -= int(10 + math.sin(body.anim * 1.3) * 5)
            px += int(math.sin(body.anim * 0.9) * 6)
        elif fx == "statue":
            bob = 0
        elif fx == "bounce" and pose == "walk":
            bob = abs(math.sin(body.anim * 7)) * 10
        elif fx == "jelly":
            px += int(math.sin(body.anim * 9) * 2)
        if fx in ("glow", "bright"):
            r = 26 if fx == "glow" else 36
            halo = pygame.Surface((r * 2, r * 2), pygame.SRCALPHA)
            for i in range(4):
                pygame.draw.circle(halo, (255, 240, 150, 28 + i * 12), (r, r), r - i * r // 5)
            self.screen.blit(halo, (px - r, py - r - 4))
        s = pygame.Surface((SPRITE, SPRITE), pygame.SRCALPHA)       # draw small, scale up
        cx, cy = SPRITE // 2, int(SPRITE // 2 + 4 - bob)
        f = body.facing if pose != "dance" else (1 if int(body.anim * 4) % 2 else -1)
        self._body(s, cx, cy, f, pose, body, mind, col)
        big = pygame.transform.scale(s, (SPRITE * SCALE // 10, SPRITE * SCALE // 10))
        in_bed = pose == "sleep" and (round(body.x), round(body.y)) == tuple(BED)
        if in_bed:
            py += 4
        self.screen.blit(big, (px - big.get_width() // 2, py - big.get_width() // 2 - 4))
        if in_bed:
            self._blanket(self.screen)          # tucked in
        cx, cy = px, py - 6
        if pose == "sleep" or (body.asleep_for_night and body.visible):
            self._zzz(cx + 12, cy - 22)
        if body.pose == "sit" and body.activity.startswith("fishing"):   # a rod and a line into the pond
            tip = (cx + 22 * body.facing, cy - 22)
            pygame.draw.line(self.screen, WOOD_D, (cx + 6 * body.facing, cy - 2), tip, 2)
            bob_y = cy + 8 + int(math.sin(body.anim * 3) * 2)
            pygame.draw.line(self.screen, (220, 220, 220), tip, (tip[0] + 6 * body.facing, bob_y), 1)
            pygame.draw.circle(self.screen, (230, 60, 60), (tip[0] + 6 * body.facing, bob_y), 2)
        if fx == "cart":                                     # riding the minecart
            pygame.draw.rect(self.screen, OUTLINE, (cx - 15, cy, 30, 14), border_radius=2)
            pygame.draw.rect(self.screen, (120, 110, 104), (cx - 14, cy + 1, 28, 12), border_radius=2)
            for wx in (cx - 9, cx + 9):
                pygame.draw.circle(self.screen, OUTLINE, (wx, cy + 15), 4)
        elif fx == "sneeze":
            for i in range(5):
                ph = (body.anim * 1.5 + i / 5) % 1
                pygame.draw.circle(self.screen, (255, 200 - int(120 * ph), 60), (int(cx + 10 * body.facing + ph * 22 * body.facing),
                                   int(cy - 12 + math.sin(i * 2.3) * 10 * ph)), 2)
        elif fx == "statue":
            grey = pygame.Surface((36, 36), pygame.SRCALPHA)
            pygame.draw.circle(grey, (150, 150, 160, 140), (18, 18), 17)
            self.screen.blit(grey, (cx - 18, cy - 24))
        elif fx == "starlight":
            for i in range(6):
                ph = body.anim * 2 + i
                sx, sy = int(cx + math.cos(ph) * 18), int(cy - 12 + math.sin(ph * 1.3) * 14)
                pygame.draw.line(self.screen, (255, 250, 200), (sx - 2, sy), (sx + 2, sy))
                pygame.draw.line(self.screen, (255, 250, 200), (sx, sy - 2), (sx, sy + 2))
        if fx == "hiccups":
            for i in range(3):
                ph = (body.anim * 0.7 + i / 3) % 1
                bx, by = int(cx + 8 + math.sin(ph * 6 + i) * 5), int(cy - 14 - ph * 34)
                pygame.draw.circle(self.screen, (200, 235, 255), (bx, by), 2 + i % 2, 1)
        elif fx == "smoke":
            for i in range(4):
                ph = (body.anim * 0.9 + i / 4) % 1
                g = int(150 - 60 * ph)
                pygame.draw.circle(self.screen, (g, g, g), (int(cx - 6 + i * 4), int(cy - 16 - ph * 26)), int(3 + ph * 6))
        if body.carrying:
            pygame.draw.rect(self.screen, OUTLINE, (cx - 7, cy - 32, 14, 11), border_radius=2)
            pygame.draw.rect(self.screen, WOOD_L, (cx - 6, cy - 31, 12, 9), border_radius=2)
        if body.emote:
            sym = body.emote[0]
            colr = {"♥": (235, 70, 90), "!": (250, 220, 60), "?": (240, 240, 255), "♪": (150, 120, 240), "~": (150, 160, 180)}.get(sym, (240, 240, 240))
            self._emote(cx, cy - 30, sym, colr)

    def _body(self, s, cx, cy, f, pose, body, mind, col):
        """Its body, drawn from appearance.json (sculpted by hand, never by the creature)."""
        import appearance
        look = appearance.look()
        if look["body"]["colour"]:
            col = colour_for(look["body"]["colour"])
        m, t, dark = mind.mood, body.anim, shade(col, 0.8)
        asleep = pose == "sleep" or body.asleep_for_night
        squash = 2 if pose in ("sit", "sleep", "read") else 0
        bd = look["body"]
        bw, bh = 14 + bd["w"] * 14, 12 + bd["h"] * 14 - squash
        mid = cy + 10 - bh / 2

        def colour(name):
            if not name or name == "body":
                return col
            if name == "dark":
                return dark
            return colour_for(name)

        eyes = []

        def part(i, p):
            px, py = cx + f * p["x"] * bw / 2, mid + p["y"] * bh / 2
            sz = max(1.5, p["size"] * bw)
            ang = p["angle"]
            mv = p.get("move")
            if mv == "wiggle":
                ang += math.sin(t * 3 + i) * 12
            elif mv == "flap":
                ang += math.sin(t * 14) * 25 if pose == "dance" else math.sin(t * 2 + i) * 5
            elif mv == "walk" and pose == "walk":
                ang += math.sin(t * 10 + i * math.pi) * 22
            rad = math.radians(ang)
            dx, dy = math.sin(rad) * f, -math.cos(rad)          # 0 = up, 90 = forward
            c = colour(p.get("colour"))
            shape = p["shape"]
            if shape == "eye":
                eyes.append((px, py, max(2, min(4, sz / 2))))
            elif shape == "circle":
                pygame.draw.circle(s, c, (px, py), max(1, sz / 2))
            elif shape == "oval":
                w, h = sz, sz * p["stretch"]
                pygame.draw.ellipse(s, c, (px - w / 2, py - h / 2, w, h))
            elif shape == "triangle":
                half = sz * 0.3 * p["stretch"]
                tip = (px + dx * sz, py + dy * sz)
                base = [(px - dy * half, py + dx * half), (px + dy * half, py - dx * half)]
                pygame.draw.polygon(s, c, [base[0], tip, base[1]])
                pygame.draw.polygon(s, shade(c, 0.8), [base[0], tip, base[1]], 1)
            elif shape == "line":
                pygame.draw.line(s, c, (px, py), (px + dx * sz, py + dy * sz), 2 if p["size"] > 0.15 else 1)
            elif shape == "mouth":
                if asleep or m["happiness"] < 0.35:
                    pygame.draw.line(s, dark if c == col else c, (px - sz / 2, py), (px + sz / 2, py), 1)
                else:
                    pygame.draw.arc(s, dark if c == col else c, (px - sz / 2, py - 2, sz, 4), math.pi, math.tau, 1)

        parts = look["parts"]
        for i, p in enumerate(parts):
            if p.get("behind"):
                part(i, p)
        # the body: an ellipse that wobbles as much as it feels unsettled
        wob = 0.18 * bd["wobble"]
        pts = []
        for i in range(28):
            a = math.tau * i / 28
            r = 1 + wob * (0.6 * math.sin(3 * a + t * 2.1) + 0.4 * math.sin(5 * a - t * 1.3))
            pts.append((cx + math.cos(a) * bw / 2 * r, mid + math.sin(a) * bh / 2 * r))
        pygame.draw.polygon(s, col, pts)
        pygame.draw.ellipse(s, shade(col, 1.2), (cx - bw * 0.3 + f * 2, mid, bw * 0.55, bh * 0.45))   # belly
        pygame.draw.polygon(s, dark, pts, 1)
        for i, p in enumerate(parts):
            if not p.get("behind"):
                part(i, p)
        for n, (ex, ey, r) in enumerate(eyes):                  # eyes carry its mood
            if asleep:
                pygame.draw.line(s, (40, 40, 40), (ex - r, ey), (ex + r, ey), 2)
                continue
            pygame.draw.circle(s, (30, 30, 35), (ex, ey), r)
            pygame.draw.circle(s, (255, 255, 255), (ex + 1, ey - 1), 1)
            if n == 0 and m["grumpiness"] > 0.55:
                pygame.draw.line(s, (40, 30, 30), (ex - (r + 1) * f, ey - r - 3), (ex + r * f, ey - r - 1), 2)
            if n == 0 and m["happiness"] > 0.6:
                pygame.draw.circle(s, (250, 140, 150), (ex - f * 3, ey + r + 1), 2)
        if m["energy"] < 0.2 and pose != "sleep":
            sx = cx - f * bw / 2 + f * 2
            pygame.draw.line(s, (130, 160, 220), (sx, mid - bh / 2 + 2), (sx, mid - bh / 2 + 5), 2)   # sweat
        if pose == "read":                                      # an open book in front of it
            bk = (cx + 3 * f - 7, mid + 1)
            pygame.draw.polygon(s, (120, 60, 50), [(bk[0] - 1, bk[1] + 1), (bk[0] + 15, bk[1] + 1),
                                                   (bk[0] + 15, bk[1] + 9), (bk[0] - 1, bk[1] + 9)])
            pygame.draw.rect(s, (250, 246, 232), (bk[0], bk[1], 7, 8))
            pygame.draw.rect(s, (240, 234, 215), (bk[0] + 7, bk[1], 7, 8))
            for i in (2, 4, 6):
                pygame.draw.line(s, (170, 170, 180), (bk[0] + 1, bk[1] + i), (bk[0] + 5, bk[1] + i))
                pygame.draw.line(s, (170, 170, 180), (bk[0] + 9, bk[1] + i), (bk[0] + 13, bk[1] + i))

    def _zzz(self, x, y):
        t = time.time()
        for i in range(3):
            phase = (t * 0.7 + i / 3) % 1
            txt = self.small.render("z", True, (230, 230, 255))
            self.screen.blit(txt, (x + i * 5 + int(phase * 6), y - int(phase * 14) - i * 4))

    def _emote(self, x, y, sym, col):
        pygame.draw.circle(self.screen, (40, 40, 50), (x, y), 9)
        pygame.draw.circle(self.screen, col, (x, y), 8)
        if sym == "♥":
            pygame.draw.circle(self.screen, (255, 255, 255), (x - 2, y - 1), 2)
            pygame.draw.circle(self.screen, (255, 255, 255), (x + 2, y - 1), 2)
            pygame.draw.polygon(self.screen, (255, 255, 255), [(x - 4, y), (x + 4, y), (x, y + 4)])
        elif sym == "♪":
            pygame.draw.line(self.screen, (255, 255, 255), (x + 1, y - 5), (x + 1, y + 3), 2)
            pygame.draw.circle(self.screen, (255, 255, 255), (x - 1, y + 3), 2)
        else:
            t = self.font.render(sym if sym in "!?" else "~", True, (40, 40, 50))
            self.screen.blit(t, (x - t.get_width() // 2, y - t.get_height() // 2))

    def _weather_and_light(self, world, clock, life=None):
        s = self.screen
        w = world.weather
        ox, oy = self.cam
        place = world.area_of(life.body.x, life.body.y) if life else "farm"
        import areas
        if place == "mine":                          # dark down there, but for the lamp it carries
            dark = pygame.Surface((MAP_W * T, MAP_H * T), pygame.SRCALPHA)
            dark.fill((8, 6, 12, 215))
            if life:
                bx, by = int(life.body.x * T + T / 2 - ox), int(life.body.y * T + T / 2 - oy)
                for i, r in enumerate((150, 110, 80, 55)):
                    pygame.draw.circle(dark, (8, 6, 12, 160 - i * 50 if i < 3 else 0), (bx, by), r)
            s.blit(dark, (ox, oy))
            return
        if place == "tower" and areas.in_tower(int(round(life.body.x)), int(round(life.body.y))):
            dim = pygame.Surface((MAP_W * T, MAP_H * T), pygame.SRCALPHA)
            dim.fill((40, 30, 60, 70))
            s.blit(dim, (ox, oy))
            w = "indoors"
        if place != "farm":                          # the house's window and lamp are only on the farm
            light = clock.light()
            if light < 1 and w != "indoors":
                o = pygame.Surface((MAP_W * T, MAP_H * T), pygame.SRCALPHA)
                o.fill((15, 20, 60, int((1 - light) * 165)))
                s.blit(o, (ox, oy))
            if w in ("rain", "snow"):
                for i, (x, y) in enumerate(self.rain):
                    if w == "rain":
                        y, x = (y + 9) % (MAP_H * T), (x - 2) % SW
                        pygame.draw.line(s, (170, 190, 230), (x + ox, y + oy), (x - 2 + ox, y + 6 + oy))
                    else:
                        y, x = (y + 1.2) % (MAP_H * T), (x + math.sin(time.time() + i) * 0.5) % SW
                        pygame.draw.circle(s, (250, 250, 255), (int(x + ox), int(y + oy)), 2)
                    self.rain[i] = (x, y)
            return
        hx, hy, hw, hh = HOUSE
        roof = pygame.Rect(hx * T, hy * T, hw * T, (hh - 1) * T)
        if w in ("rain", "snow"):
            for i, (x, y) in enumerate(self.rain):
                if w == "rain":
                    y = (y + 9) % (MAP_H * T)
                    x = (x - 2) % SW
                    if not roof.collidepoint(x, y):
                        pygame.draw.line(s, (170, 190, 230), (x, y), (x - 2, y + 6))
                else:
                    y = (y + 1.2) % (MAP_H * T)
                    x = (x + math.sin(time.time() + i) * 0.5) % SW
                    if not roof.collidepoint(x, y):
                        pygame.draw.circle(s, (250, 250, 255), (int(x), int(y)), 2)
                self.rain[i] = (x, y)
        overlay = pygame.Surface((MAP_W * T, MAP_H * T), pygame.SRCALPHA)
        light = clock.light()
        hour = clock.now().hour + clock.now().minute / 60
        if w in ("rain", "cloudy", "snow"):
            overlay.fill((90, 100, 120, 45))
            s.blit(overlay, (0, 0))
        if 15 <= hour < 18 and light > 0:
            overlay.fill((255, 150, 60, int(35 * (1 - abs(hour - 16.5) / 1.5))))
            s.blit(overlay, (0, 0))
        if light < 1:
            overlay.fill((15, 20, 60, int((1 - light) * 165)))
            s.blit(overlay, (0, 0))
            dark = 1 - light
            glow = self._glow()
            g = glow.copy()
            g.fill((int(255 * dark),) * 3, special_flags=pygame.BLEND_RGB_MULT)
            s.blit(g, (roof.centerx - g.get_width() // 2, roof.centery - g.get_height() // 2 + 6),
                   special_flags=pygame.BLEND_RGB_ADD)
            win = self.front_window
            pygame.draw.rect(s, (255, 210, 110), win)
            pygame.draw.line(s, (150, 100, 60), (win.centerx, win.y), (win.centerx, win.bottom), 2)
            if dark > 0.3:
                pygame.draw.circle(s, (255, 230, 150), self.lamp, 4)

    def _glow(self):
        """Warm lamplight that fills the house after dark (built once)."""
        if getattr(self, "_glow_surf", None) is None:
            hx, hy, hw, hh = HOUSE
            w, h = hw * T + 40, hh * T + 20
            surf = pygame.Surface((w, h))
            for i in range(24, 0, -1):
                f = i / 24
                c = (int(150 * (1 - f) ** 0.8), int(105 * (1 - f) ** 0.8), int(45 * (1 - f) ** 0.8))
                pygame.draw.ellipse(surf, c, (w / 2 - w / 2 * f, h / 2 - h / 2 * f, w * f, h * f))
            self._glow_surf = surf
        return self._glow_surf

    def _mailbox_flag(self, world):
        if any(not l["read"] for l in world.d.get("outbox", [])):     # a letter for you: white envelope
            mx, my = MAILBOX[0] * T, MAILBOX[1] * T
            pygame.draw.rect(self.screen, (245, 245, 240), (mx + 6, my - 6, 14, 9))
            pygame.draw.lines(self.screen, (150, 140, 130), False, [(mx + 6, my - 6), (mx + 13, my - 1), (mx + 20, my - 6)], 1)
        if world.d["mailbox"]:
            mx, my = MAILBOX[0] * T, MAILBOX[1] * T
            pygame.draw.rect(self.screen, (230, 60, 60), (mx + 24, my - 2, 3, 10))
            pygame.draw.rect(self.screen, (230, 60, 60), (mx + 24, my - 2, 7, 4))

    # ================================================================ text
    def wrap(self, text, font, width):
        words, lines, cur = text.split(), [], ""
        for w in words:
            test = (cur + " " + w).strip()
            if font.size(test)[0] <= width:
                cur = test
            else:
                if cur:
                    lines.append(cur)
                cur = w
        if cur:
            lines.append(cur)
        return lines

    def _bubble(self, body):
        if not body.bubble:
            return
        text, kind, _ = body.bubble
        lines = self.wrap(text, self.font, 230)[:5]
        w = max(self.font.size(l)[0] for l in lines) + 16
        h = len(lines) * 17 + 10
        bx, by = body.x * T - self.cam[0], body.y * T - self.cam[1]      # on screen
        cx = int(bx + T / 2)
        top = int(by) - h - 26
        if top < 4:
            top = int(by) + T + 10
        x = max(4, min(SW - w - 4, cx - w // 2))
        think = kind == "think"
        fill = (236, 240, 250) if think else (255, 255, 255)
        pygame.draw.rect(self.screen, (40, 40, 50), (x - 2, top - 2, w + 4, h + 4), border_radius=10)
        pygame.draw.rect(self.screen, fill, (x, top, w, h), border_radius=9)
        if think:
            for i, r in enumerate((4, 3)):
                pygame.draw.circle(self.screen, fill, (cx + 4, top + h + 6 + i * 7), r)
        else:
            tail_y = top + h if top < by else top
            dy = 8 if top < by else -8
            pygame.draw.polygon(self.screen, fill, [(cx - 6, tail_y - (1 if dy > 0 else -1)),
                                                    (cx + 6, tail_y - (1 if dy > 0 else -1)), (cx, tail_y + dy)])
        colr = (80, 80, 110) if think else (30, 30, 40)
        for i, line in enumerate(lines):
            self.screen.blit(self.font.render(line, True, colr), (x + 8, top + 6 + i * 17))

    def _toast(self, life):
        if not life.toast or time.time() > life.toast[1]:
            return
        lines = self.wrap(life.toast[0], self.small, 560)[:2]
        w = max(self.small.size(l)[0] for l in lines) + 20
        h = len(lines) * 14 + 10
        surf = pygame.Surface((w, h), pygame.SRCALPHA)
        surf.fill((20, 20, 30, 200))
        for i, l in enumerate(lines):
            surf.blit(self.small.render(l, True, (240, 240, 240)), (10, 5 + i * 14))
        self.screen.blit(surf, ((SW - w) // 2, 6))

    # ================================================================ HUD
    def _hud(self, life):
        s, m, w = self.screen, life.mind, life.world
        y0 = MAP_H * T
        pygame.draw.rect(s, (40, 34, 46), (0, y0, SW, BAR))
        pygame.draw.line(s, (90, 75, 95), (0, y0), (SW, y0), 2)
        now = life.clock.now()
        icon = {"sunny": "sun", "cloudy": "cloud", "rain": "rain", "snow": "snow"}[w.weather]
        name = m.s["name"] or "an egg"
        import areas
        place = areas.NAMES.get(w.area_of(life.body.x, life.body.y), "")
        left = f"{name}  {now:%a %H:%M}  {w.season}, {icon}" + (f"  ·  {place}" if place and place != "the farm" else "")
        s.blit(self.font.render(left, True, (245, 235, 210)), (8, y0 + 4))
        act = life.status or life.body.activity
        s.blit(self.small.render(act[:34], True, (190, 180, 200)), (8, y0 + 19))
        full = len(w.inventory) >= w.pocket_slots()
        s.blit(self.small.render(f"bag {len(w.inventory)}/{w.pocket_slots()}", True,
                                 (250, 170, 150) if full else (190, 180, 200)), (238, y0 + 19))
        # mood bars
        x = 300
        for k, lab, col in (("energy", "E", (120, 200, 120)), ("happiness", "H", (250, 200, 80)),
                            ("grumpiness", "G", (220, 90, 80)), ("silliness", "S", (190, 120, 230)),
                            ("curiosity", "C", (100, 170, 240))):
            s.blit(self.small.render(lab, True, (200, 190, 210)), (x, y0 + 10))
            pygame.draw.rect(s, (70, 60, 80), (x + 10, y0 + 10, 40, 10))
            pygame.draw.rect(s, col, (x + 10, y0 + 10, int(40 * m.mood[k]), 10))
            x += 56
        # touch buttons
        self.buttons = {}
        bx = SW - 3 * 66 - 6
        for label in ("Chat", "Gift", "Info"):
            r = pygame.Rect(bx, y0 + 4, 60, BAR - 8)
            pygame.draw.rect(s, (85, 70, 100), r, border_radius=6)
            t = self.font.render(label, True, (245, 235, 220))
            s.blit(t, (r.centerx - t.get_width() // 2, r.centery - t.get_height() // 2))
            self.buttons[label.lower()] = r
            if label == "Gift" and life.mind.open_requests():           # it's asked for something
                pygame.draw.circle(s, (240, 80, 80), (r.right - 6, r.y + 6), 6)
                t = self.small.render(str(len(life.mind.open_requests())), True, (255, 255, 255))
                s.blit(t, (r.right - 6 - t.get_width() // 2, r.y + 6 - t.get_height() // 2))
            bx += 66

    def _chat_box(self):
        if self.typing is None:
            return
        y = MAP_H * T - 34
        pygame.draw.rect(self.screen, (30, 26, 36), (6, y, SW - 12, 28), border_radius=6)
        cursor = "_" if int(time.time() * 2) % 2 else " "
        txt = self.font.render("> " + self.typing[-80:] + cursor, True, (250, 245, 230))
        self.screen.blit(txt, (14, y + 7))

    def _panel(self, life):
        if not self.panel:
            return
        if self.panel == 2:
            return self._things_panel(life)
        if self.panel == 3:
            return self._discoveries_panel(life)
        if self.panel == 4:
            return self._works_panel(life)
        if self.panel == 5:
            return self._views_panel(life)
        s, m = self.screen, life.mind.s
        surf = pygame.Surface((SW - 40, MAP_H * T - 40), pygame.SRCALPHA)
        surf.fill((25, 22, 32, 230))
        s.blit(surf, (20, 20))
        x, y = 34, 30
        def line(text, font=None, col=(240, 235, 225), width=360):
            nonlocal y
            for l in self.wrap(text, font or self.small, width):
                s.blit((font or self.small).render(l, True, col), (x, y))
                y += (font or self.small).get_height() + 1
        line(f"{m['name'] or '(unhatched)'}, {m['workdays_lived']} days old", self.big, (255, 220, 150))
        y += 4
        line(m["self_story"])
        import identity
        f = identity.form(m)
        line(f"Becoming: {f['kind'] or 'not sure yet'}. {f['description']}"[:260], col=(230, 200, 255))
        if f["notes"]:
            line(f"Last night: {f['notes'][-1]['text']}"[:200], col=(230, 200, 255))
        y += 6
        from mind import QUIRKS
        sh = m.get("sheet") or {}
        manner = life.mind.manner() + (f", in a {m['manner_patch']} patch" if m.get("manner_patch") else "")
        line(f"{manner.capitalize()}." + (f" {sh['voice']}" if sh.get("voice") else ""), col=(255, 200, 150))
        if sh.get("catchphrases"):
            line("Says: " + "  ".join(f'"{c}"' for c in sh["catchphrases"]), col=(255, 200, 150))
        if sh.get("running_jokes") or sh.get("pet_peeves"):
            line("; ".join(x for x in (sh.get("running_jokes") or [])[:1] + [f"can't stand {p}" for p in
                                                                             (sh.get("pet_peeves") or [])[:1]]),
                 col=(255, 200, 150))
        line("Quirks: " + (", ".join(m["quirks"]) or "none"), col=(200, 220, 255))
        line("Traits: " + (", ".join(m["traits"][-6:]) or "none yet"), col=(200, 220, 255))
        top = lambda d: ", ".join(k for k, _ in sorted(d.items(), key=lambda kv: -kv[1])[:6]) or "nothing yet"
        line("Likes: " + top(m["likes"]), col=(180, 240, 180))
        line("Dislikes: " + top(m["dislikes"]), col=(250, 180, 170))
        line("Obsession: " + (m["obsession"] or "none"))
        y += 6
        line("Recent memories:", col=(255, 220, 150))
        for mem in m["core_memories"][-4:]:
            line("- " + mem["text"])
        y += 6
        inv = ", ".join(f"{k} x{v}" for k, v in life.world.inventory.items()) or "nothing"
        line("Carrying: " + inv)
        y += 6
        lib = life.library
        books = lib.books()
        line(f"Bookshelf: {len(books)} books" + (f" ({', '.join(lib.tags()[:6])})" if books else
                                                " - add .md/.txt files to library/"), col=(255, 220, 150))
        reads = sorted(m["reading"].values(), key=lambda r: r.get("last", 0))
        if reads:
            r = reads[-1]
            line(f"Last read '{r['title']}': {r.get('takeaway', '')}"[:160])
        if m.get("want_to_read"):
            line(f"Wants to read about: {m['want_to_read']}")
        long = lib.too_long()
        if long:
            line(f"Cut off at {config.LIBRARY_MAX_CHARS} chars: " + ", ".join(b.id for b in long[:3]),
                 col=(250, 180, 170))
        y += 6
        x, y = 420, MAP_H * T - 46 - 4 * (self.small.get_height() + 1)    # foot of the right column
        line("Thinking today (of about 170k a model):", col=(255, 220, 150))
        for role, (model, frac) in life.brain.status().items():
            jobs = (life.pacer._book()[0].get(role) or {})
            top = ", ".join(f"{j} {v / 1000:.0f}k" for j, v in sorted(jobs.items(), key=lambda kv: -kv[1])[:3] if v >= 500)
            total = max(life.brain.spent_today(role), sum(jobs.values()))
            line(f"  {role}: {total / 1000:.0f}k" + (f" ({top})" if top else "")
                 + f"  {model.split('/')[-1]}")
        # right column: latest creation or dream
        x, y = 420, 30
        if life.latest_creation:
            kind, title, content = life.latest_creation
        elif m["creations"]:
            c = m["creations"][-1]
            kind, title = c["kind"], c["title"]
            try:
                content = (config.CREATIONS_DIR / c["file"]).read_text(encoding="utf-8").split("\n", 3)[-1]
            except OSError:
                content = ""
        else:
            kind, title, content = "", "Nothing made yet", ""
        line(f"Latest {kind}: {title}", self.font, (255, 220, 150))
        y += 4
        for raw in content.splitlines()[:16]:
            if kind == "doodle":
                s.blit(self.mono.render(raw[:40], True, (240, 235, 225)), (x, y))
                y += 14
            else:
                line(raw or " ", width=340)
        if m["diary"]:
            y += 8
            line(f"Diary ({m['diary'][-1]['day']}):", col=(255, 220, 150))
            line(m["diary"][-1]["text"][:400], width=340)

    def _discoveries_panel(self, life):
        """Its recipe trees: what it has worked out, and ??? for what it hasn't yet."""
        import crafting
        import potions
        s, mind = self.screen, life.mind
        surf = pygame.Surface((SW - 40, MAP_H * T - 40), pygame.SRCALPHA)
        surf.fill((25, 22, 32, 230))
        s.blit(surf, (20, 20))
        known = set(mind.s.get("recipes_known", []))
        ready = {r["name"] for r in crafting.discoverable(mind, life.world)}
        columns = ((30, ["building", "fishing", "mining"]), (282, ["gathering", "alchemy", "art"]),
                   (534, ["cooking", "smithing"]))
        for x, trees in columns:
          y = 30
          for tree in trees:
            rs = [r for r in crafting.recipes() if r["tree"] == tree]
            got = sum(r["name"] in known for r in rs)
            head = f"{tree.title()} (lv {crafting.tree_level(mind, tree)}, {got}/{len(rs)})"
            s.blit(self.font.render(head, True, (255, 220, 150)), (x, y))
            y += self.font.get_height() + 1
            for r in sorted(rs, key=lambda r: (r["level"], r["name"])):
                if r["name"] in known:
                    fx = potions.EFFECTS.get(r.get("potion"), (0, ""))[1] if r["place"] == "brew" else r["desc"]
                    text, col = f"{r['name']}: {fx}", (180, 240, 180)
                elif r["name"] in ready:
                    text, col = f"???  ({r['hint']}ing might find it)", (250, 220, 120)
                else:
                    if r.get("where") and r["where"] != "farm" and not life.world.is_open(r["where"]):
                        why = "somewhere it hasn't been yet"
                    elif crafting.tree_level(mind, r["tree"]) < r["level"]:
                        why = f"needs {crafting.TREES[r['tree']]} level {r['level']}"
                    else:
                        why = "comes after the " + ", ".join(a for a in r["after"] if a not in known)
                    text, col = f"???  ({why})", (150, 140, 160)
                for l in self.wrap(text, self.small, 240)[:1]:
                    s.blit(self.small.render(l, True, col), (x + 8, y))
                    y += self.small.get_height()
            y += 8
        hint = self.small.render("Tap to close", True, (160, 150, 170))
        s.blit(hint, (SW - 30 - hint.get_width(), MAP_H * T - 34))

    def _works_panel(self, life):
        """Its works (works.py): what it's on, how keen it is, its ideas and what it's finished."""
        import works
        s, mind = self.screen, life.mind
        surf = pygame.Surface((SW - 40, MAP_H * T - 40), pygame.SRCALPHA)
        surf.fill((25, 22, 32, 230))
        s.blit(surf, (20, 20))
        x, y = 34, 30

        def line(text, font=None, col=(240, 235, 225), width=350, most=3):
            nonlocal y
            for l in self.wrap(text, font or self.small, width)[:most]:
                s.blit((font or self.small).render(l, True, col), (x, y))
                y += (font or self.small).get_height() + 1
        d, share, want = works.drive(mind), works.busy_share(mind), works.target(mind)
        mood = "itching to get on with something" if d > 0.7 else "happy to laze for a bit" if d < 0.3 else "pottering"
        line("Works", self.font, (255, 220, 150))
        line(f"{mood}: busy {share:.0%} of the last hour or so (it likes about {want:.0%})", col=(200, 190, 210))
        y += 4
        on = works.active(mind)
        for w in on:
            at, n = w["at"], len(w["stages"])
            line(f"{w['kind'].title()}: '{w['title']}'", col=(180, 240, 180))
            pygame.draw.rect(s, (70, 60, 80), (x, y + 4, 90, 7))
            pygame.draw.rect(s, (120, 200, 140), (x, y + 4, int(90 * at / max(1, n)), 7))
            s.blit(self.small.render(f"{at}/{n}  next: {works.label(w)}"[:52], True, (200, 190, 210)), (x + 98, y))
            y += self.small.get_height() + 2
            for l in works.excerpt(w, 3):
                line(l, col=(225, 215, 195), most=1)
            y += 6
        if not on:
            line("nothing on the go right now", col=(160, 150, 170))
            y += 6
        line("Ideas", self.font, (255, 220, 150))
        for i in sorted(works.ideas(mind), key=lambda i: -i["t"])[:6]:
            line(f"{i['kind']}: {i['about']}", col=(220, 215, 225), most=1)
        if not works.ideas(mind):
            line("none yet", col=(160, 150, 170))
        x, y = 410, 30
        import art
        pieces = [w for w in works.works(mind) if w["kind"] in art.KINDS and w.get("shapes")]
        if pieces:                                       # its latest picture, large
            p = next((w for w in pieces if w["status"] == "active"), pieces[-1])
            cw, ch = art.CANVAS[p["kind"]]
            r = pygame.Rect(x, y + 2, int(132 * cw / ch), 132)
            pygame.draw.rect(s, (245, 240, 228) if p["kind"] == "sculpture" else OUTLINE, r.inflate(4, 4))
            if p["kind"] == "sculpture":
                pygame.draw.rect(s, (245, 240, 228), r)
            art.draw_art(s, p["kind"], p["shapes"], r, art.shown(p))
            tx, ty = r.right + 10, y + 2
            for i, l in enumerate(self.wrap(f"'{p['title']}', {p['kind']} of {p.get('topic') or p['idea']}"
                                            + (" (in progress)" if p["status"] == "active" else ""), self.small, 360 - r.width - 14)[:3]
                                  + self.wrap(p.get("blurb") or p.get("premise") or "", self.small, 360 - r.width - 14)[:4]):
                s.blit(self.small.render(l, True, (255, 220, 150) if i == 0 else (215, 205, 220)), (tx, ty))
                ty += self.small.get_height() + 1
            y = r.bottom + 10
        line("Finished", self.font, (255, 220, 150), width=360)
        done = [w for w in works.works(mind) if w["status"] == "done"][::-1]
        for w in done[:9 if not pieces else 5]:
            line(f"{w['kind'] if w['kind'] != 'thread' else 'inquiry'} '{w['title']}' ({w.get('finished', '')[5:]})",
                 col=(220, 215, 225), width=360, most=1)
            if w.get("finding") or w.get("blurb"):
                line(w.get("finding") or w.get("blurb"), col=(170, 160, 180), width=350, most=1)
        if not done:
            line("nothing yet", col=(160, 150, 170))
        unread = sum(not l["read"] for l in life.world.d.get("outbox", []))
        if unread:
            y += 6
            line(f"{unread} letter{'s' if unread > 1 else ''} for you in the mailbox", col=(250, 220, 120))
        hint = self.small.render("Saved in creations/  ·  tap to close", True, (160, 150, 170))
        s.blit(hint, (SW - 30 - hint.get_width(), MAP_H * T - 34))

    def _views_panel(self, life):
        """What it thinks (views.py): each view, how sure it is, and how it has changed; and its
        pitches (pitches.py)."""
        import views
        import pitches
        s, mind = self.screen, life.mind
        surf = pygame.Surface((SW - 40, MAP_H * T - 40), pygame.SRCALPHA)
        surf.fill((25, 22, 32, 230))
        s.blit(surf, (20, 20))
        x, y = 34, 30
        bottom = MAP_H * T - 44

        def line(text, font=None, col=(240, 235, 225), width=350, most=2):
            nonlocal y
            for l in self.wrap(text, font or self.small, width)[:most]:
                if y > bottom:
                    return
                s.blit((font or self.small).render(l, True, col), (x, y))
                y += (font or self.small).get_height() + 1
        line("What it thinks", self.font, (255, 220, 150))
        vs = sorted(views.views(mind), key=lambda v: -v["sure"])
        if not vs:
            line("nothing it's made its mind up about yet", col=(160, 150, 170))
        for i, v in enumerate(vs):
            if i == (len(vs) + 1) // 2 and x == 34:
                x, y = 410, 30 + self.font.get_height() + 1
            line(v["topic"].capitalize(), col=(180, 240, 180), most=1)
            pygame.draw.rect(s, (70, 60, 80), (x + 290, y - 10, 50, 6))
            pygame.draw.rect(s, (230, 190, 110), (x + 290, y - 10, int(50 * v["sure"]), 6))
            line(v["stance"], col=(225, 215, 195))
            if v["history"]:
                line(f"used to think: {v['history'][-1]['was']}", col=(165, 155, 180), most=1)
            y += 4
        p = pitches.open_pitch(mind) or next(iter(pitches.pitches(mind)[::-1]), None)
        if p and y < bottom - 40:
            y += 4
            state = {"posted": "waiting for your answer (in the mailbox)", "approved": "you said yes",
                     "declined": "you said no", "lapsed": "never answered"}.get(p["status"], p["status"])
            line(f"Its latest design: the {p['name']}, {state}", col=(250, 220, 120), most=2)
        hint = self.small.render(f"changed its mind {mind.s.get('minds_changed', 0)} times  ·  creations/views.md"
                                 "  ·  tap to close", True, (160, 150, 170))
        s.blit(hint, (SW - 30 - hint.get_width(), MAP_H * T - 34))

    def _letter(self, life):
        """A letter it posted, opened from the mailbox. A pitch (pitches.py) comes with its sketch
        and three answers."""
        import pitches
        if not self.letter:
            return
        l = self.letter
        p = pitches.get(life.mind, l["pitch"]) if l.get("pitch") else None
        w, h = 520 if not p else 640, MAP_H * T - 60
        x0, y0 = (SW - w) // 2, 30
        text_w = w - 40 - (150 if p else 0)
        pygame.draw.rect(self.screen, (238, 228, 205), (x0, y0, w, h), border_radius=4)
        pygame.draw.rect(self.screen, (170, 150, 120), (x0, y0, w, h), 2, border_radius=4)
        y = y0 + 14
        head = f"To {l['to']}  ·  {l['day']}"
        self.screen.blit(self.small.render(head, True, (110, 90, 70)), (x0 + 18, y))
        y += self.small.get_height() + 8
        for para in l["text"].splitlines():
            for ln in self.wrap(para, self.font, text_w) or [""]:
                if y > y0 + h - (36 if not p else 120):
                    break
                self.screen.blit(self.font.render(ln, True, (50, 40, 35)), (x0 + 18, y))
                y += self.font.get_height() + 2
        for k in ("pitch:approve", "pitch:later", "pitch:no"):
            self.buttons.pop(k, None)
        if p:
            import art
            r = pygame.Rect(x0 + w - 150, y0 + 20, 128, 128)
            pygame.draw.rect(self.screen, (250, 247, 238), r)
            pygame.draw.rect(self.screen, (170, 150, 120), r, 1)
            art.draw_art(self.screen, "design", p["shapes"], r, ground=False)
            ty = r.bottom + 8
            mats = ", ".join(f"{v} {k}" for k, v in p["materials"].items())
            for ln in self.wrap(f"{p['name']}: {pitches.EFFECTS[p['effect']][0]}. In the {p['place']}. "
                                f"Made of {mats}." + (f" Wishes it could: {p['wish']}" if p.get("wish") else ""),
                                self.small, 132)[:9]:
                self.screen.blit(self.small.render(ln, True, (110, 90, 70)), (r.x - 2, ty))
                ty += self.small.get_height() + 1
            if p["status"] == "posted":
                bx = x0 + 18
                for key, label, col in (("approve", "Yes, build it", (90, 150, 90)), ("later", "Not now", (150, 130, 90)),
                                        ("no", "No", (160, 90, 80))):
                    br = pygame.Rect(bx, y0 + h - 64, 130, 34)
                    pygame.draw.rect(self.screen, col, br, border_radius=6)
                    t = self.font.render(label, True, (250, 245, 235))
                    self.screen.blit(t, (br.centerx - t.get_width() // 2, br.centery - t.get_height() // 2))
                    self.buttons[f"pitch:{key}"] = br
                    bx += 142
            else:
                said = {"approved": "You said yes.", "declined": "You said no.", "lapsed": "It let this one go."}
                self.screen.blit(self.font.render(said.get(p["status"], ""), True, (110, 90, 70)), (x0 + 18, y0 + h - 56))
        hint = self.small.render("tap elsewhere to fold it up", True, (130, 110, 90))
        self.screen.blit(hint, (x0 + w - 16 - hint.get_width(), y0 + h - 22))

    def _art(self, life):
        """Its art where it lives: the painting on the easel (filling in as it works), the
        sculptures on their plinths, and its latest two paintings on the house wall."""
        import art
        import works
        w, mind = life.world, life.mind
        def progress(d):
            wk = works.get(mind, d.get("work")) if d.get("work") else None
            return art.shown(wk) if wk and wk["status"] == "active" else None
        for d in w.d["decor"]:
            if d is self.dragging or not d.get("shapes"):
                continue
            x, y = d["x"] * T, d["y"] * T
            if d["kind"] == "art_easel":
                r = pygame.Rect(x + 3, y - 2, 26, 20)
                pygame.draw.rect(self.screen, OUTLINE, r.inflate(2, 2))
                art.draw_art(self.screen, "painting", d["shapes"], r, progress(d))
            elif d["kind"] == "sculpture":
                art.draw_art(self.screen, "sculpture", d["shapes"], pygame.Rect(x + 6, y - 12, 20, 30), progress(d))
        hy = HOUSE[1] * T
        for col, g in zip((7, 2), reversed(w.d.get("gallery", []))):
            r = pygame.Rect(col * T + 6, hy + 8, 20, 15)
            pygame.draw.rect(self.screen, (160, 110, 60), r.inflate(4, 4))
            art.draw_art(self.screen, "painting", g["shapes"], r)

    def _things_panel(self, life):
        s, mind, w = self.screen, life.mind, life.world
        m = mind.s
        surf = pygame.Surface((SW - 40, MAP_H * T - 40), pygame.SRCALPHA)
        surf.fill((25, 22, 32, 230))
        s.blit(surf, (20, 20))
        x, y = 34, 30
        def line(text, font=None, col=(240, 235, 225), width=350):
            nonlocal y
            for l in self.wrap(text, font or self.small, width):
                s.blit((font or self.small).render(l, True, col), (x, y))
                y += (font or self.small).get_height() + 1
        def bar(label, frac, col, right=""):
            nonlocal y
            s.blit(self.small.render(label, True, (220, 215, 225)), (x, y))
            pygame.draw.rect(s, (70, 60, 80), (x + 110, y + 2, 140, 8))
            pygame.draw.rect(s, col, (x + 110, y + 2, int(140 * max(0, min(1, frac))), 8))
            if right:
                s.blit(self.small.render(right, True, (200, 190, 210)), (x + 258, y))
            y += 14
        line("Skills", self.font, (255, 220, 150))
        from mind import SKILLS
        for k in SKILLS:
            lvl = mind.level(k)
            xp = m["skills"].get(k, 0)
            lo, hi = 10 * lvl ** 2, 10 * (lvl + 1) ** 2
            bar(k, (xp - lo) / (hi - lo), (120, 200, 140), f"level {lvl}")
        y += 6
        line("Interests", self.font, (255, 220, 150))
        ints = sorted(m["interests"].items(), key=lambda kv: -kv[1])[:8]
        for k, v in ints:
            bar(k[:18], v, (120, 170, 240))
        if not ints:
            line("none yet: they grow from what it does each day")
        y += 6
        import crafting
        line("Building", self.font, (255, 220, 150))
        proj = crafting.get(m.get("project"))
        if proj:
            work = crafting.progress(mind, proj)
            line(f"Working on: {proj['name']} ({proj['desc']})")
            if work["laid"]:
                line(f"Under way: {work['done']} of {work['of']} sessions; next: "
                     f"{crafting.stage_label(proj, work['done'], work['of'])}", col=(180, 240, 180))
            else:
                miss = crafting.missing(proj, w)
                line("Still needs: " + (", ".join(f"{v} {k}" for k, v in miss.items()) or "nothing, ready to start"),
                     col=(250, 200, 160) if miss else (180, 240, 180))
            bar("locked in", m.get("commitment", 0.0), (240, 190, 110))
        else:
            line("No project right now.")
        known = crafting.known(mind)
        line(f"Knows {len(known)} of {len(crafting.recipes())} recipes: " + ", ".join(r["name"] for r in known))
        for err in crafting.errors()[:2]:
            line(err, col=(250, 150, 150))
        # right column
        x, y = 420, 30
        line(f"Pockets {len(w.inventory)}/{w.pocket_slots()}" + (f"   ·   {w.d.get('coins', 0)} coins" if config.PEDDLER else ""),
             self.font, (255, 220, 150))
        line(", ".join(f"{k} x{v}" for k, v in w.inventory.items()) or "empty", width=340)
        if w.d["tools"]:
            line("Tools: " + ", ".join(t["kind"] for t in w.d["tools"]), col=(200, 220, 255))
        y += 6
        line(f"Chest {len(w.chest)}/{w.chest_slots()}", self.font, (255, 220, 150))
        line(", ".join(f"{k} x{v}" for k, v in w.chest.items()) or "empty", width=340)
        y += 6
        import art
        line("Art box", self.font, (255, 220, 150))
        line(art.describe_box(w)[9:].rstrip("."), width=340)
        y += 6
        line("Built", self.font, (255, 220, 150))
        counts = {}
        for b in w.d["builds"]:
            counts[b["kind"]] = counts.get(b["kind"], 0) + 1
        line(", ".join(f"{k} x{v}" if v > 1 else k for k, v in counts.items()) or "nothing yet", width=340)
        y += 6
        left = config.MAX_REQUESTS_PER_DAY - life.daily()["requests"]
        line(f"Requests ({left} left today)", self.font, (255, 220, 150))
        reqs = m["requests"][-5:]
        for r in reversed(reqs):
            col = {"open": (250, 220, 120), "granted": (170, 230, 170)}.get(r["status"], (170, 160, 170))
            line(f"{r['status']}: {r['qty']} {r['item']}" + (f" - {r['reason']}" if r.get("reason") else ""),
                 col=col, width=340)
        if not reqs:
            line("hasn't asked for anything yet")
        hint = self.small.render("Tap for its discoveries  |  drag its things to move them", True, (160, 150, 170))
        s.blit(hint, (SW - 30 - hint.get_width(), MAP_H * T - 34))

    def _gift_menu(self, life):
        if not self.gift_menu:
            return
        if self.gift_pick:
            return self._gift_picker(life)
        reqs = life.mind.open_requests()[:4]
        w, h = 380, 70 + 40 * (len(reqs) + 3)
        x0, y0 = (SW - w) // 2, max(10, (MAP_H * T - h) // 2)
        surf = pygame.Surface((w, h), pygame.SRCALPHA)
        surf.fill((25, 22, 32, 240))
        self.screen.blit(surf, (x0, y0))
        pygame.draw.rect(self.screen, (110, 95, 125), (x0, y0, w, h), 2, border_radius=6)
        title = "It asked for:" if reqs else "Leave something in the mailbox"
        self.screen.blit(self.font.render(title, True, (255, 220, 150)), (x0 + 16, y0 + 14))
        y = y0 + 42
        options = [(f"give:{i}", f"Give {r['qty']} {r['item']}", r.get("reason", "")) for i, r in enumerate(reqs)]
        options += [("surprise", "A surprise gift", ""), ("choose", "Choose something...", ""),
                    ("close_gift", "Never mind", "")]
        for key, label, sub in options:
            r = pygame.Rect(x0 + 14, y, w - 28, 34)
            pygame.draw.rect(self.screen, (85, 70, 100) if key != "close_gift" else (60, 52, 70), r, border_radius=6)
            self.screen.blit(self.font.render(label, True, (245, 235, 220)), (r.x + 10, r.y + 4))
            if sub:
                self.screen.blit(self.small.render(sub[:52], True, (200, 190, 210)), (r.x + 10, r.y + 19))
            self.buttons[key] = r
            y += 40

    def _gift_picker(self, life):
        """Choosing a gift yourself: a tab for each kind of thing, the things, and how many."""
        kinds = life.giftable()
        if self.gift_pick not in kinds:
            self.gift_pick = next(iter(kinds))
        w, h = 600, MAP_H * T - 24
        x0, y0 = (SW - w) // 2, 12
        surf = pygame.Surface((w, h), pygame.SRCALPHA)
        surf.fill((25, 22, 32, 244))
        self.screen.blit(surf, (x0, y0))
        pygame.draw.rect(self.screen, (110, 95, 125), (x0, y0, w, h), 2, border_radius=6)
        for k in [k for k in self.buttons if k.startswith(("tab:", "pick:", "qty"))]:
            del self.buttons[k]
        self.screen.blit(self.font.render("Leave it something of your choice", True, (255, 220, 150)), (x0 + 16, y0 + 10))
        tx, ty = x0 + 12, y0 + 36
        for kind in kinds:                                  # tabs
            label = self.small.render(kind, True, (245, 235, 220))
            r = pygame.Rect(tx, ty, label.get_width() + 18, 24)
            pygame.draw.rect(self.screen, (120, 95, 140) if kind == self.gift_pick else (60, 52, 70), r, border_radius=5)
            self.screen.blit(label, (r.x + 9, r.centery - label.get_height() // 2))
            self.buttons[f"tab:{kind}"] = r
            tx = r.right + 6
        cols, bw, bh = 3, (w - 24 - 2 * 8) // 3, 28
        box = {g["item"]: g["qty"] for g in life.world.d["mailbox"]}
        for i, item in enumerate(kinds[self.gift_pick]):
            r = pygame.Rect(x0 + 12 + (i % cols) * (bw + 8), ty + 34 + (i // cols) * (bh + 6), bw, bh)
            if r.bottom > y0 + h - 56:
                break
            pygame.draw.rect(self.screen, (85, 70, 100), r, border_radius=6)
            self.screen.blit(self.small.render(item, True, (245, 235, 220)), (r.x + 9, r.centery - self.small.get_height() // 2))
            if item in box:                                  # already in the mailbox
                t = self.small.render(f"x{box[item]}", True, (250, 220, 120))
                self.screen.blit(t, (r.right - 8 - t.get_width(), r.centery - t.get_height() // 2))
            self.buttons[f"pick:{item}"] = r
        by = y0 + h - 46
        self.screen.blit(self.font.render("How many:", True, (220, 210, 230)), (x0 + 16, by + 7))
        for j, (key, label) in enumerate((("qty-", "-"), ("qty_n", str(self.gift_qty)), ("qty+", "+"))):
            r = pygame.Rect(x0 + 120 + j * 44, by, 38, 32)
            pygame.draw.rect(self.screen, (60, 52, 70) if key == "qty_n" else (85, 70, 100), r, border_radius=6)
            t = self.font.render(label, True, (245, 235, 220))
            self.screen.blit(t, (r.centerx - t.get_width() // 2, r.centery - t.get_height() // 2))
            self.buttons[key] = r
        n = len(life.world.d["mailbox"])
        for i, l in enumerate(("tap a thing to put it", f"in the mailbox ({n} of 6 parcels)")):
            self.screen.blit(self.small.render(l, True, (180, 170, 190)), (x0 + 270, by + 1 + i * (self.small.get_height() + 1)))
        r = pygame.Rect(x0 + w - 110, by, 96, 32)
        pygame.draw.rect(self.screen, (60, 52, 70), r, border_radius=6)
        t = self.font.render("Done", True, (245, 235, 220))
        self.screen.blit(t, (r.centerx - t.get_width() // 2, r.centery - t.get_height() // 2))
        self.buttons["close_gift"] = r

    def _drag_ghost(self):
        if not self.dragging:
            return
        px, py = self.drag_pos
        tx, ty = px // T, py // T
        pygame.draw.rect(self.screen, (255, 255, 255), (tx * T, ty * T, T, T), 2, border_radius=4)
        if "effect" in self.dragging:
            self._build(self.screen, self.dragging, px - T // 2, py - T // 2)
        else:
            d = dict(self.dragging, x=0, y=0)
            surf = pygame.Surface((T, T), pygame.SRCALPHA)
            self._decor(surf, d)
            self.screen.blit(surf, (px - T // 2, py - T // 2))

    def thing_at(self, life, pos):
        if pos[1] >= MAP_H * T:
            return None
        return life.world.movable_at(*self.to_tile(pos))

    # ================================================================ frame
    def draw(self, life):
        w = life.world
        n_books = len(life.library.books())
        sig = (self._signature(w, n_books), id(self.dragging))
        if sig != self.bg_sig:
            self._build_bg(w, n_books)
            self.bg_sig = sig
            if self.view is None or self.view.get_size() != self.bg.get_size():
                self.view = pygame.Surface(self.bg.get_size())
        # The view follows the creature from area to area: draw the world in world coordinates
        # onto self.view (refreshing only the area on screen), then show that area.
        ax, ay = int(round(life.body.x)) // MAP_W, int(round(life.body.y)) // MAP_H
        self.cam = (ax * MAP_W * T, ay * MAP_H * T)
        area = pygame.Rect(self.cam, (MAP_W * T, MAP_H * T))
        self.view.blit(self.bg, self.cam, area)
        screen, self.screen = self.screen, self.view
        try:
            self._water_shimmer(w)
            self._crops(w)
            self._forage(w)
            self._mailbox_flag(w)
            self._build_life(life)
            self._work_site(life)
            self._peddler(life)
            self._creature(life.body, life.mind)
            self._weather_and_light(w, life.clock, life)
            self._lantern_glow(life)
            self._art(life)
        finally:
            self.screen = screen
        self.screen.blit(self.view, (0, 0), area)
        self._drag_ghost()
        self._bubble(life.body)
        self._toast(life)
        self._chat_box()
        self._panel(life)
        self._letter(life)
        self._hud(life)
        self._gift_menu(life)

    def to_world(self, pos):
        """A point on screen -> the same point in world pixels (the view shows one area)."""
        return pos[0] + self.cam[0], pos[1] + self.cam[1]

    def to_tile(self, pos):
        x, y = self.to_world(pos)
        return int(x // T), int(y // T)

    def creature_hit(self, life, pos):
        b = life.body
        px, py = self.to_world(pos)
        return b.visible and math.hypot(px - (b.x * T + T / 2), py - (b.y * T + T / 2)) < 22

    def mailbox_hit(self, pos):
        return pygame.Rect(MAILBOX[0] * T, MAILBOX[1] * T, T, T).collidepoint(self.to_world(pos))
