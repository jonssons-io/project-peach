"""A fake recipe site for the integration tests of the recipe import (#247), so they never use the internet.

Run by the compose service `fake-recipe-site` (stdlib only), which mounts tests/fixtures/recipe_pages at /pages. The API
may fetch it because LOCAL_IMPORT_FETCH_ORIGINS names its origin (local only).

  /ica, /koket, /arla, /coop   the saved pages (tests/fixtures/recipe_pages)
  /forbidden                   403, like ICA answers a client it doesn't like
  /missing                     404
  /slow                        starts answering after 30 s (longer than the import's 10 s limit)
  /big                         an HTML page of 4 MB (over the import's 3 MB limit)
  /json                        a JSON answer, not a page
  /redirect                    302 to /ica
  /redirect-loop               302 to itself
  /redirect-to-metadata        302 to the cloud metadata address, which the import must refuse
  /redirect-to-localhost       302 to localhost
"""

import os
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PAGES = "/pages"
SITE = {"/ica": "ica.html", "/koket": "koket.html", "/arla": "arla.html", "/coop": "coop.html"}
REDIRECTS = {
    "/redirect": "/ica",
    "/redirect-loop": "/redirect-loop",
    "/redirect-to-metadata": "http://169.254.169.254/latest/meta-data/",
    "/redirect-to-localhost": "http://localhost:8000/health",
}


class Handler(BaseHTTPRequestHandler):
    def _send(self, status, body=b"", content_type="text/html; charset=utf-8", headers=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path == "/health":
            self._send(200, b"ok", "text/plain")
        elif path in SITE:
            with open(os.path.join(PAGES, SITE[path]), "rb") as page:
                self._send(200, page.read())
        elif path in REDIRECTS:
            self._send(302, headers={"Location": REDIRECTS[path]})
        elif path == "/forbidden":
            self._send(403, b"Access Denied")
        elif path == "/slow":
            time.sleep(30)
            self._send(200, b"<html></html>")
        elif path == "/big":
            # Streamed, so the API must stop reading at its limit rather than trust a Content-Length.
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Connection", "close")
            self.end_headers()
            try:
                for _ in range(4 * 1024):
                    self.wfile.write(b"x" * 1024)
            except (BrokenPipeError, ConnectionResetError):
                pass
        elif path == "/json":
            self._send(200, b'{"recipe": false}', "application/json")
        else:
            self._send(404, b"Not found")

    def log_message(self, format, *args):  # noqa: A002 - the base class's name
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
