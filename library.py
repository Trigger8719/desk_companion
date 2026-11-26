"""The creature's library: research material you drop into the `library/` folder.

Each book is a .md or .txt file. An optional header gives it a title and tags:

    ---
    title: How bees talk
    tags: nature, insects, communication
    ---
    The waggle dance is...

or, for plain text files, just the first lines:

    Title: How bees talk
    Tags: nature, insects

Subfolders also count as tags, so `library/science/bees.md` is tagged "science".
Only the first LIBRARY_MAX_CHARS characters of a book's text (after the header)
are ever read; longer files are cut off there and flagged in the Info panel.
"""

import re
import time
from pathlib import Path

import config

EXTENSIONS = {".md", ".txt"}
_HEADER_LINE = re.compile(r"^\s*(title|tags?)\s*:\s*(.*)$", re.IGNORECASE)


def _split_tags(text):
    text = text.strip().strip("[]")
    return [t.strip().strip("\"'#").lower() for t in re.split(r"[,;]", text) if t.strip().strip("\"'#")]


def parse(text, fallback_title):
    """Return (title, tags, body) from a book's raw text."""
    title, tags = None, []
    lines = text.splitlines()
    body_start = 0
    if lines and lines[0].strip() == "---":                       # front matter
        for i, line in enumerate(lines[1:40], start=1):
            if line.strip() == "---":
                body_start = i + 1
                break
            m = _HEADER_LINE.match(line)
            if m:
                if m.group(1).lower() == "title":
                    title = m.group(2).strip().strip("\"'") or None
                else:
                    tags += _split_tags(m.group(2))
        else:
            body_start = 0                                        # no closing ---: treat as plain text
    if body_start == 0:                                           # "Title:" / "Tags:" lines at the top
        i = 0
        while i < min(len(lines), 6):
            line = lines[i]
            m = _HEADER_LINE.match(line)
            if m:
                if m.group(1).lower() == "title":
                    title = m.group(2).strip() or title
                else:
                    tags += _split_tags(m.group(2))
                i += 1
            elif not line.strip() and (title or tags):
                i += 1
            else:
                break
        body_start = i
    body = "\n".join(lines[body_start:]).strip()
    if not title:                                                 # first markdown heading, else file name
        h = re.search(r"^#\s+(.+)$", body, re.MULTILINE)
        title = h.group(1).strip() if h else fallback_title.replace("_", " ").replace("-", " ")
    return title[:80], list(dict.fromkeys(tags)), body


class Book:
    def __init__(self, path, root):
        self.path = path
        self.id = path.relative_to(root).as_posix()
        raw = path.read_text(encoding="utf-8", errors="replace")
        self.title, tags, body = parse(raw, path.stem)
        folder_tags = [p.lower() for p in path.relative_to(root).parent.parts]
        self.tags = list(dict.fromkeys(folder_tags + tags))
        self.length = len(body)
        self.too_long = self.length > config.LIBRARY_MAX_CHARS
        self.text = body[:config.LIBRARY_MAX_CHARS]

    def label(self):
        return f"'{self.title}'" + (f" [{', '.join(self.tags)}]" if self.tags else "")


class Library:
    """Scans the library folder (at most every RESCAN seconds), so you can add
    books while it's running."""

    RESCAN = 30

    def __init__(self, root=None):
        self.root = Path(root or config.LIBRARY_DIR)
        self._books, self._sig, self._scanned = [], None, 0

    def books(self):
        if time.time() - self._scanned > self.RESCAN:
            self._scan()
        return self._books

    def _scan(self):
        self._scanned = time.time()
        if not self.root.is_dir():
            self._books, self._sig = [], None
            return
        files = sorted(p for p in self.root.rglob("*")
                       if p.is_file() and p.suffix.lower() in EXTENSIONS and not p.name.startswith((".", "_")))
        sig = tuple((str(p), p.stat().st_mtime, p.stat().st_size) for p in files)
        if sig == self._sig:
            return
        books = []
        for p in files:
            try:
                b = Book(p, self.root)
            except OSError:
                continue
            if b.text.strip():
                books.append(b)
        self._books, self._sig = books, sig

    def get(self, book_id):
        return next((b for b in self.books() if b.id == book_id), None)

    def tags(self):
        counts = {}
        for b in self.books():
            for t in b.tags:
                counts[t] = counts.get(t, 0) + 1
        return sorted(counts, key=lambda t: (-counts[t], t))

    def too_long(self):
        return [b for b in self.books() if b.too_long]

    def describe(self):
        books = self.books()
        if not books:
            return "Your bookshelf is empty."
        tags = self.tags()[:12]
        return (f"Your bookshelf has {len(books)} books" +
                (f" on: {', '.join(tags)}." if tags else "."))
