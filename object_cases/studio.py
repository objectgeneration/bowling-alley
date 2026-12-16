"""Object Cases Studio: ``python -m object_cases serve <models.py>`` serves one self-contained page
(studio.html) and a small JSON API over an interpreter Session. Standard library only."""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from object_cases.errors import ObjectCasesError
from object_cases.interpreter import Session

PAGE = Path(__file__).with_name("studio.html")
DIAGRAM = Path(__file__).with_name("diagram.js")
DIAGRAM_MARK = "<!-- diagram.js"


def with_diagram(page: Path) -> bytes:
    """The page with diagram.js (the object diagram, shared with watch.html) inlined at its
    marker comment, so each page stays one self-contained file (docs/diagrams.md)."""
    lines = page.read_text(encoding="utf-8").split("\n")
    out = []
    for line in lines:
        if line.startswith(DIAGRAM_MARK):
            out += ["<script>", DIAGRAM.read_text(encoding="utf-8").rstrip("\n"), "</script>"]
        else:
            out.append(line)
    return "\n".join(out).encode("utf-8")


class Studio:
    """The session behind the server, with the lock every request takes."""

    def __init__(self, path: Path, examples: Path | None = None, log: Path | None = None):
        self.session = Session(path, examples, log)
        self.lock = threading.Lock()

    def handle(self, route: str, body: dict) -> dict:
        s = self.session
        with self.lock:
            s.reload_if_changed()
            if route == "/api/state":
                return s.state()
            if route == "/api/step":
                entry = s.step(body["text"], body.get("kind"))
                return {"entry": entry.as_dict(), "state": s.state()}
            if route == "/api/pin_changes":
                pinned = s.pin_changes(int(body["step"]))
                return {"pinned": [e.as_dict() for e in pinned], "state": s.state()}
            if route == "/api/source":
                error = s.load(body["text"], body.get("file", "models"))
                return {"error": {"message": error.message, "line": error.line, "file": error.filename} if error else None,
                        "state": s.state()}
            if route == "/api/reset":
                s.reset(keep_given=bool(body.get("keep_given")))
                return {"state": s.state()}
            if route == "/api/examples/run":
                results = s.run_examples()
                return {"results": results, "state": s.state()}
            if route == "/api/example/run":
                result = s.run_example(body["title"], adopt=bool(body.get("adopt")))
                return {"result": result, "state": s.state()}
            if route == "/api/example/save":
                owner = s.save_example(body["title"], body.get("doc", ""))
                return {"owner": owner, "state": s.state()}
            if route == "/api/example/text":
                return {"text": s.example_text(body.get("title") or "untitled", body.get("doc", "")),
                        "owner": s.example_owner()}
            if route == "/api/log":
                return {"text": s.log_text()}
        raise KeyError(route)


def make_handler(studio: Studio):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):  # quiet
            pass

        def _send(self, status: int, body: bytes, ctype: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, status: int, data: dict) -> None:
            self._send(status, json.dumps(data).encode(), "application/json; charset=utf-8")

        def do_GET(self):
            if self.path in ("/", "/index.html"):
                self._send(200, with_diagram(PAGE), "text/html; charset=utf-8")
            elif self.path == "/log.jsonl":
                try:
                    self._send(200, studio.handle("/api/log", {})["text"].encode(), "application/x-ndjson; charset=utf-8")
                except (ObjectCasesError, ValueError, RuntimeError) as e:
                    self._json(400, {"error": str(e)})
            elif self.path.startswith("/api/"):
                self._dispatch({})
            else:
                self._send(404, b"not found", "text/plain")

        def do_POST(self):
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b"{}"
            try:
                body = json.loads(raw or b"{}")
            except json.JSONDecodeError:
                self._json(400, {"error": "bad json"})
                return
            self._dispatch(body)

        def _dispatch(self, body: dict) -> None:
            route = self.path.split("?", 1)[0]
            try:
                self._json(200, studio.handle(route, body))
            except KeyError:
                self._json(404, {"error": f"no route {route}"})
            except ObjectCasesError as e:
                self._json(400, {"error": e.message, "line": e.line, "file": e.filename})
            except (ValueError, RuntimeError) as e:
                self._json(400, {"error": str(e)})

    return Handler


def serve(path: Path, port: int = 8765, host: str = "127.0.0.1",
          examples: Path | None = None, log: Path | None = None) -> ThreadingHTTPServer:
    """Build the server (not yet serving); the caller runs serve_forever."""
    studio = Studio(path, examples, log)
    return ThreadingHTTPServer((host, port), make_handler(studio))
