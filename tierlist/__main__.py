"""Run with python -m tierlist. Binds to loopback only."""

import argparse
import json
import mimetypes
import os
import threading
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from analytics.config import get_settings
from chaos.chat import StreamerBotClient
from chaos.eventlog import EventLog
from streamui.hub import sse_stream

from .catalogue import HERE, library, templates
from .desk import Desk


def handler(desk, urls, dates):
    assets = {"/" + p.name: p for p in (HERE / "web").iterdir() if p.is_file()}
    assets["/"] = assets["/obs"] = assets["/record"] = assets["/index.html"]
    assets["/MontserratVariable.ttf"] = HERE.parent / "streamui/web/fonts/MontserratVariable.ttf"
    catalogue = json.dumps(dict(cards=desk.cards, templates=list(desk.templates), dates=dates)).encode()
    cache = desk.path.parent.parent / "tierlist" / "art"
    cache.mkdir(exist_ok=True)
    locks = {key: threading.Lock() for key in urls}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send(self, data, mime="application/json", status=200, cacheable=False):
            self.send_response(status)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "max-age=86400" if cacheable else "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            path = urlsplit(self.path).path
            if path in assets:
                file = assets[path]
                mime = {".js": "text/javascript", ".css": "text/css", ".html": "text/html"}.get(file.suffix)
                self.send(file.read_bytes(), mime or mimetypes.guess_type(file.name)[0] or "font/ttf")
            elif path == "/catalogue":
                self.send(catalogue)
            elif path == "/events":
                sse_stream(self, desk.hub, "event")
            elif path.startswith("/art/") and path[5:] in urls:
                key = path[5:]
                file = cache / (key + ".png")
                with locks[key]:
                    try:
                        if not file.exists():
                            with urllib.request.urlopen(urls[key], timeout=8) as response:
                                image = response.read()
                            if not image.startswith(b"\x89PNG"):
                                return self.send_error(502)
                            temp = file.with_suffix(".tmp")
                            temp.write_bytes(image)
                            temp.replace(file)
                        self.send(file.read_bytes(), "image/png", cacheable=True)
                    except OSError:
                        self.send_error(503)
            else:
                self.send_error(404)

        def do_POST(self):
            port = self.server.server_port
            if (
                self.path not in ("/command", "/pointer")
                or self.headers.get("Content-Type") != "application/json"
                or self.headers.get("Origin") not in (f"http://localhost:{port}", f"http://127.0.0.1:{port}")
            ):
                return self.send_error(403)
            try:
                length = int(self.headers.get("Content-Length", 0))
                if not 0 < length <= 100000:
                    raise ValueError("Invalid request size")
                payload = json.loads(self.rfile.read(length))
                if self.path == "/pointer":
                    if not isinstance(payload, dict) or length > 512:
                        raise ValueError("Invalid pointer")
                    desk.hub.publish_event({"type": "pointer", "position": payload})
                    return self.send(b"{}")
                desk.command(payload)
            except (ValueError, KeyError, TypeError, AttributeError, OSError) as exc:
                return self.send(json.dumps({"error": str(exc)}).encode(), status=400)
            self.send(json.dumps(desk.hub.state()).encode())

    return Handler


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8770)
    parser.add_argument("--open", action="store_true")
    parser.add_argument("--practice", action="store_true", help="Separate boards and logs, no chat")
    args = parser.parse_args()
    root = get_settings().data_dir
    folder = root / ("tierlist-practice" if args.practice else "tierlist")
    cards, urls, dates = library(root)
    log = EventLog.for_session(folder / "logs")
    desk = Desk(folder, templates(cards), cards, log)
    chat = StreamerBotClient(
        os.getenv("STREAMERBOT_URL", "ws://127.0.0.1:8080/"),
        desk.chat,
        desk.connection,
        password=os.getenv("STREAMERBOT_PASSWORD", ""),
    )
    if args.practice:
        desk.connection("practice")
    else:
        chat.start()
    url = f"http://127.0.0.1:{args.port}"
    with ThreadingHTTPServer(("127.0.0.1", args.port), handler(desk, urls, dates)) as server:
        print(f"Desk {url}/    OBS {url}/obs    Ctrl+C to stop", flush=True)
        if args.open:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            chat.stop()
            log.close()


if __name__ == "__main__":
    main()
