"""A gallery of everything it has made, as a web page on your home network.

While the app runs, http://<the Pi's address>:8080 shows its art, writing, dreams,
diary and the rest from creations/, newest first. Read-only, built fresh on every visit,
so it's always up to date. DESK_COMPANION_GALLERY_PORT picks the port (0 turns it off).
"""

import html
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote

import config

# folder in creations/ -> heading, in page order (anything else turns up at the end)
SECTIONS = [("art", "Art"), ("writing", "Writing"), ("dreams", "Dreams"), ("diary", "Diary"),
            ("research", "Research"), ("letters", "Letters"), ("bottles", "Notes in bottles"),
            ("identity", "Who it thinks it is"), ("reviews", "Weekly reviews"), ("pitches", "Pitches")]
OPEN_NEWEST = 3                     # this many in each section start unfolded

CSS = """
:root { --bg:#f5f1e6; --card:#fffdf7; --ink:#2f2a22; --soft:#7a6f5d; --line:#e3dccb; --accent:#5d8a4e; }
@media (prefers-color-scheme: dark) {
  :root { --bg:#1d1b17; --card:#26231e; --ink:#ece6d8; --soft:#a89e8a; --line:#3a352c; --accent:#8fbf7a; } }
* { box-sizing: border-box; }
body { margin:0; background:var(--bg); color:var(--ink); font:16px/1.55 Georgia, "Iowan Old Style", serif; }
header { padding:28px 20px 8px; max-width:860px; margin:auto; }
h1 { margin:0; font-size:28px; }
.sub { color:var(--soft); font-size:14px; margin-top:4px; }
nav { position:sticky; top:0; background:var(--bg); border-bottom:1px solid var(--line); z-index:1; }
nav div { max-width:860px; margin:auto; padding:10px 20px; display:flex; flex-wrap:wrap; gap:6px 16px;
          font:14px system-ui, sans-serif; }
nav a { color:var(--accent); text-decoration:none; } nav a span { color:var(--soft); }
main { max-width:860px; margin:auto; padding:8px 20px 60px; }
h2 { font-size:21px; margin:34px 0 12px; padding-top:8px; }
details { background:var(--card); border:1px solid var(--line); border-radius:8px; margin:0 0 10px; }
summary { cursor:pointer; padding:12px 16px; list-style:none; }
summary::-webkit-details-marker { display:none; }
summary b { font-size:17px; } summary .meta { display:block; color:var(--soft); font-size:13px;
          font-family:system-ui, sans-serif; }
.body { padding:0 16px 16px; white-space:pre-wrap; overflow-wrap:anywhere; }
.art img { display:block; max-width:100%; margin:4px auto 12px; image-rendering:pixelated;
           border-radius:4px; border:1px solid var(--line); }
.empty { color:var(--soft); font-style:italic; }
"""


def _items(folder):
    """(title, meta, body, picture) for each text in a creations folder, newest first."""
    out = []
    for p in sorted(folder.glob("*.txt"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            lines = p.read_text(encoding="utf-8").split("\n")
        except OSError:
            continue
        title = lines[0].strip() or p.stem
        meta, rest = "", lines[1:]
        if rest and rest[0].startswith("("):
            meta, rest = rest[0].strip("() "), rest[1:]
        body = "\n".join(rest).strip()
        png = p.with_suffix(".png")
        if png.exists():
            body = "\n".join(l for l in body.split("\n") if not l.startswith("(the picture:")).strip()
        when = datetime.fromtimestamp(p.stat().st_mtime)
        meta = (meta + " · " if meta else "") + f"{when:%a %d %b, %H:%M}"
        out.append((title, meta, body, png.relative_to(config.CREATIONS_DIR).as_posix() if png.exists() else None))
    return out


def page(name):
    root = config.CREATIONS_DIR
    known = dict(SECTIONS)
    folders = [(d, known[d]) for d, _ in SECTIONS if (root / d).is_dir()]
    if root.is_dir():
        folders += [(p.name, p.name.capitalize()) for p in sorted(root.iterdir())
                    if p.is_dir() and p.name not in known]
    sections = [(d, title, _items(root / d)) for d, title in folders]
    sections = [s for s in sections if s[2]]
    views = root / "views.md"
    e = html.escape
    who = e(name or "Your creature")
    nav = "".join(f'<a href="#{e(d)}">{e(t)} <span>{len(items)}</span></a>' for d, t, items in sections)
    if views.exists():
        nav += '<a href="#views">Views</a>'
    body = []
    for d, t, items in sections:
        body.append(f'<h2 id="{e(d)}">{e(t)}</h2>')
        for i, (title, meta, text, pic) in enumerate(items):
            img = f'<img src="/file/{e(pic)}" alt="{e(title)}" loading="lazy">' if pic else ""
            body.append(f'<details{" open" if i < OPEN_NEWEST else ""} class="{"art" if pic else ""}">'
                        f'<summary><b>{e(title)}</b><span class="meta">{e(meta)}</span></summary>'
                        f'<div class="body">{img}{e(text)}</div></details>')
    if views.exists():
        try:
            body.append(f'<h2 id="views">Views</h2><details open><summary><b>What it thinks about things</b>'
                        f'</summary><div class="body">{e(views.read_text(encoding="utf-8"))}</div></details>')
        except OSError:
            pass
    if not body:
        body.append('<p class="empty">Nothing yet. Give it a day.</p>')
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width, initial-scale=1">'
            f"<title>{who}'s gallery</title><style>{CSS}</style></head><body>"
            f"<header><h1>{who}'s gallery</h1><div class=\"sub\">Everything it has made, newest first. "
            f"As of {datetime.now():%A %d %B, %H:%M}: reload for more.</div></header>"
            f"<nav><div>{nav}</div></nav><main>{''.join(body)}</main></body></html>")


class _Handler(BaseHTTPRequestHandler):
    name = staticmethod(lambda: None)

    def do_GET(self):
        path = unquote(self.path.split("?", 1)[0])
        if path in ("/", "/index.html"):
            return self._send(200, "text/html; charset=utf-8", page(self.name()).encode("utf-8"))
        if path.startswith("/file/") and path.endswith(".png"):
            root = config.CREATIONS_DIR.resolve()
            f = (root / path[len("/file/"):]).resolve()
            if f.is_relative_to(root) and f.is_file():          # nothing outside creations/
                return self._send(200, "image/png", f.read_bytes())
        self._send(404, "text/plain", b"not here")

    def _send(self, code, kind, data):
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):          # keep the terminal quiet
        pass


def start(get_name):
    """Serve the gallery in the background. Returns the port, or None if it's off or busy."""
    port = config.GALLERY_PORT
    if not port:
        return None
    _Handler.name = staticmethod(get_name)
    try:
        server = ThreadingHTTPServer(("0.0.0.0", port), _Handler)
    except OSError:                      # port in use: run without it
        return None
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return port
