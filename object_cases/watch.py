"""``watch(world)``: the object diagram of a live World, in a browser tab, redrawn as the
Python interpreter changes the world (object_cases/README.md → Watching a World).

    >>> from object_cases import watch
    >>> watcher = watch(world)            # opens a browser tab with the object diagram
    >>> world.create(admin, Order(...))   # the diagram redraws within a second; the Order is green
    >>> watcher.stop()

A small HTTP server on a background thread serves watch.html and answers each poll with a
fresh ``snapshot(world)`` (object_cases/examples.py), so the World needs no change and every way
of mutating it is seen. Standard library only."""
from __future__ import annotations

import json
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from object_cases.describe import describe
from object_cases.examples import diff, snapshot
from object_cases.runtime import World

PAGE = Path(__file__).with_name("watch.html")
DIAGRAM = Path(__file__).with_name("diagram.js")
DIAGRAM_MARK = "<!-- diagram.js"


def with_diagram(page: Path) -> bytes:
    """The page with diagram.js (the object diagram) inlined at its marker comment, so the page
    stays one self-contained file."""
    out = []
    for line in page.read_text(encoding="utf-8").split("\n"):
        if line.startswith(DIAGRAM_MARK):
            out += ["<script>", DIAGRAM.read_text(encoding="utf-8").rstrip("\n"), "</script>"]
        else:
            out.append(line)
    return "\n".join(out).encode("utf-8")


class Watcher:
    """The server's view of one world: the last snapshot, a version that moves when the
    snapshot differs, and what changed since the one before it."""

    def __init__(self, world: World):
        self.world = world
        self.version = 0
        self._lock = threading.Lock()
        self._objects = snapshot(world)
        self._types = self._describe()
        self._changed: dict[str, dict] = {}
        self.url: str | None = None
        self._server: ThreadingHTTPServer | None = None

    def _describe(self) -> dict[str, dict]:
        return {type(o).__name__: describe(type(o)) for o in self.world.objects()}

    def _read(self) -> list[dict] | None:
        """A fresh snapshot; a read that fails because the interpreter is writing is tried once
        more, and None keeps the last good answer."""
        for _ in range(2):
            try:
                return snapshot(self.world)
            except Exception:
                continue
        return None

    def poll(self) -> dict:
        """``{version, objects, types, changed}``: the world as it is now, ``changed`` being the
        created, updated and deleted objects since the snapshot before this one."""
        with self._lock:
            current = self._read()
            if current is not None and current != self._objects:
                self._changed = diff(self._objects, current)
                self._objects = current
                self._types = self._describe()
                self.version += 1
            return {"version": self.version, "objects": self._objects, "types": self._types, "changed": self._changed}

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None


def make_handler(watcher: Watcher):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):  # quiet: the REPL is the user's
            pass

        def _send(self, status: int, body: bytes, ctype: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            url = urlsplit(self.path)
            if url.path in ("/", "/index.html"):
                self._send(200, with_diagram(PAGE), "text/html; charset=utf-8")
            elif url.path == "/api/snapshot":
                state = watcher.poll()
                since = parse_qs(url.query).get("since", [None])[0]
                if since is not None and since.isdigit() and int(since) == state["version"]:
                    state = {"version": state["version"]}   # nothing to redraw
                self._send(200, json.dumps(state).encode(), "application/json; charset=utf-8")
            else:
                self._send(404, b"not found", "text/plain")

    return Handler


def watch(world: World, port: int = 0, open: bool = True, host: str = "127.0.0.1") -> Watcher:
    """Serve the object diagram of ``world`` on a background thread and open it in the browser
    (the URL is printed when no browser opens). ``watcher.stop()`` shuts the server down."""
    watcher = Watcher(world)
    server = ThreadingHTTPServer((host, port), make_handler(watcher))
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    watcher._server = server
    watcher.url = f"http://{host}:{server.server_address[1]}"
    if open and not webbrowser.open(watcher.url):
        print(f"watching the world on {watcher.url}/")
    return watcher
