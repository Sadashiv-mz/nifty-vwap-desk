"""Start the desk with python server.py. Only localhost may access it."""
import json
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from desk import ROOT, Desk, now, FyersError

HOST = "127.0.0.1:8796"
ORIGIN = "http://" + HOST
FILES = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
         "/style.css": ("style.css", "text/css")}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, payload, status=200, kind="application/json"):
        if not isinstance(payload, bytes):
            payload = json.dumps(payload, allow_nan=False).encode("utf8")
        self.send_response(status)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        try:
            self.wfile.write(payload)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    def do_GET(self):
        if self.headers.get("Host") != HOST:
            return self.send({}, 403)
        path = urlsplit(self.path).path
        if path in FILES:
            name, kind = FILES[path]
            return self.send((ROOT / name).read_bytes(), kind=kind)
        desk = self.server.desk
        with desk.lock:
            if path == "/state":
                return self.send(desk.snapshot(now()))
            if path == "/dates":
                return self.send(sorted(desk.replays, reverse=True))
        self.send({}, 404)

    def do_POST(self):
        if (self.headers.get("Host") != HOST or self.headers.get("Origin") != ORIGIN
                or self.headers.get("Content-Type") != "application/json"):
            return self.send({}, 403)
        desk = self.server.desk
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= 24000:
                raise ValueError("Invalid input length.")
            data = json.loads(self.rfile.read(size))
            if self.path == "/login":
                desk.login(data["url"])
                return self.send({"ok": True})
            with desk.lock:
                clock = now()
                desk.rollover(clock)
                if self.path == "/auth":
                    return self.send(desk.start_login())
                if self.path == "/start":
                    desk.start(data, clock)
                elif self.path == "/stop":
                    desk.stop(clock)
                elif self.path == "/save":
                    desk.save_settings(data)
                elif self.path == "/replay":
                    return self.send(desk.replay(data["date"], data["config"]))
                else:
                    return self.send({}, 404)
                return self.send(desk.snapshot(clock))
        except FyersError:
            self.send({"error": "FYERS could not confirm the login. Try a new sign-in link and paste the entire redirect URL."}, 400)
        except ValueError as err:
            self.send({"error": str(err)}, 400)
        except (AttributeError, TypeError, KeyError):
            self.send({"error": "Check your input."}, 400)
        except OSError:
            self.send({"error": "Could not save session. Check data folder permissions."}, 500)


def main():
    try:
        server = ThreadingHTTPServer(("127.0.0.1", 8796), Handler)
    except OSError:
        print("Port 8796 is in use. Check the existing dashboard at", ORIGIN)
        if "--no-browser" not in sys.argv:
            webbrowser.open(ORIGIN)
        return
    with server:
        server.desk = Desk()
        threading.Thread(target=server.desk.worker, daemon=True).start()
        print("VWAP Desk | PAPER ONLY |", ORIGIN, flush=True)
        print("Keep this window open during market hours. Press Ctrl+C to stop.")
        if "--no-browser" not in sys.argv:
            webbrowser.open(ORIGIN)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
