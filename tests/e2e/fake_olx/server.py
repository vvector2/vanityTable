"""Fake OLX for the end-to-end test: serves saved fixture results instead of live OLX.

OlxScraper's browser bot reads `window.__PRERENDERED_STATE__` from the results page
(olxScraper/src/bots/olx_browser_bot.py), so this server embeds fixtures/ads.json in a page the
same way. Live OLX is never called from tests (.claude/rules/olx-adapter.md).

Routes:
- GET /oferty/q-<query>/[?page=N]  results page N; every ad of the fixture is on its own page
                                   (totalPages = number of ads), so a scan fans out into pages
- GET /img/<name>.svg              placeholder photo, so the UI shows an image
- GET /_requests                   how many results pages were served, per path and query (for test checks)
- GET /health                      healthcheck

Run: python server.py [--port 8080]
"""

import argparse
import html
import json
import threading
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

FIXTURE = Path(__file__).parent / "fixtures" / "ads.json"
PHOTO_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="400" height="300">'
    '<rect width="400" height="300" fill="#e8d9c5"/>'
    '<text x="200" y="160" font-size="28" text-anchor="middle" fill="#6b4f35">{label}</text></svg>'
)

served = Counter()
served_lock = threading.Lock()


def results_page(public_url: str, page_number: int) -> str:
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    all_ads = fixture["ads"]
    for ad in all_ads:
        ad["photos"] = [f"{public_url}/img/{ad['id']}.svg"]
        ad["url"] = f"{public_url}/d/oferta/{ad['id']}.html"
    ads = all_ads[page_number - 1 : page_number]
    state = {
        "listing": {
            "listing": {
                "ads": ads,
                "totalElements": len(all_ads),
                "visibleElements": len(all_ads),
                "totalPages": len(all_ads),
            }
        }
    }
    # Like OLX: the state is a JSON string literal holding the JSON document.
    literal = json.dumps(json.dumps(state, ensure_ascii=False), ensure_ascii=False)
    items = "".join("<li>" + html.escape(ad["title"]) + "</li>" for ad in ads)
    return (
        "<!doctype html><html lang=\"pl\"><head><meta charset=\"utf-8\"><title>Fake OLX</title></head>"
        f"<body><h1>Fake OLX results</h1><script>window.__PRERENDERED_STATE__= {literal};</script>"
        f"<ul>{items}</ul></body></html>"
    )


class Handler(BaseHTTPRequestHandler):
    public_url = "http://localhost:8081"

    def do_GET(self) -> None:
        path = self.path.split("?")[0]
        if path == "/health":
            self.send(200, "application/json", b'{"status":"ok"}')
        elif path == "/_requests":
            with served_lock:
                body = json.dumps(dict(served)).encode("utf-8")
            self.send(200, "application/json", body)
        elif path.startswith("/oferty/q-"):
            with served_lock:
                served[self.path] += 1
            query = parse_qs(urlsplit(self.path).query)
            page_number = int(query.get("page", ["1"])[0])
            self.send(200, "text/html; charset=utf-8", results_page(self.public_url, page_number).encode("utf-8"))
        elif path.startswith("/img/") and path.endswith(".svg"):
            label = html.escape(path[len("/img/"):-len(".svg")])
            self.send(200, "image/svg+xml", PHOTO_SVG.format(label=label).encode("utf-8"))
        else:
            self.send(404, "text/plain", b"not found")

    def send(self, status: int, content_type: str, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        print(f"[fake-olx] {self.address_string()} {format % args}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8080)
    # Base URL the browser on your machine uses for photos and links (host port mapping).
    parser.add_argument("--public-url", default="http://localhost:8081")
    args = parser.parse_args()
    Handler.public_url = args.public_url.rstrip("/")
    print(f"[fake-olx] listening on :{args.port}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", args.port), Handler).serve_forever()
