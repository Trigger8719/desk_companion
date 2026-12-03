"""The display: off while it sleeps (nights and weekends), on while it's up.

Only in fullscreen (the Pi), and only where there's a way to do it: wlopm on Wayland
(Raspberry Pi OS), else xset on X11. Both power the panel down without changing the
screen layout, so the window is just as it was when it comes back. A tap on the dark
screen lights it (that tap does nothing else); it goes dark again PEEK seconds after
the last touch.

DESK_COMPANION_SCREEN_BLANK=0 keeps the screen on; DESK_COMPANION_SCREEN_OFF and
DESK_COMPANION_SCREEN_ON give your own commands instead.
"""

import os
import shlex
import shutil
import subprocess
import time

PEEK = 30                        # seconds after the last touch


def _commands():
    off, on = os.environ.get("DESK_COMPANION_SCREEN_OFF"), os.environ.get("DESK_COMPANION_SCREEN_ON")
    if off and on:
        return shlex.split(off), shlex.split(on)
    if os.environ.get("WAYLAND_DISPLAY") and shutil.which("wlopm"):
        return ["wlopm", "--off", "*"], ["wlopm", "--on", "*"]
    if os.environ.get("DISPLAY") and shutil.which("xset"):
        return ["xset", "dpms", "force", "off"], ["xset", "dpms", "force", "on"]
    return None


class Screen:
    def __init__(self, enabled):
        enabled = enabled and os.environ.get("DESK_COMPANION_SCREEN_BLANK", "1") != "0"
        self.cmds = _commands() if enabled else None
        self.lit = None                   # unknown until the first update
        self.peek_until = 0.0

    @property
    def dark(self):
        return self.lit is False

    def peek(self):
        """A tap on the dark screen: light it for a while."""
        self.peek_until = time.time() + PEEK
        self._set(True)

    def touched(self):
        """Any touch while peeking keeps the screen lit for another PEEK seconds."""
        if time.time() < self.peek_until:
            self.peek_until = time.time() + PEEK

    def update(self, awake):
        self._set(awake or time.time() < self.peek_until)

    def restore(self):
        """On quitting: never leave the screen dark."""
        if self.lit is False:
            self._set(True)

    def _set(self, lit):
        if not self.cmds or lit == self.lit:
            return
        self.lit = lit
        try:
            subprocess.run(self.cmds[0 if not lit else 1], timeout=5,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError):
            self.cmds = None              # can't do it here: leave the screen alone from now on
