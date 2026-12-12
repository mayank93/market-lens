from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest
import requests

from market_lens.http import http_session


def test_transient_status_is_retried_and_permanent_error_is_not():
    calls = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            calls.append(self.path)
            status = 429 if self.path == "/temporary" and calls.count(self.path) == 1 else 200
            if self.path == "/missing":
                status = 404
            self.send_response(status)
            self.end_headers()
            self.wfile.write(b"response")

        def log_message(self, *_args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = f"http://127.0.0.1:{server.server_port}"
        with http_session() as session:
            assert session.get(url + "/temporary", timeout=2).status_code == 200
            with pytest.raises(requests.HTTPError):
                session.get(url + "/missing", timeout=2).raise_for_status()
        assert calls.count("/temporary") == 2
        assert calls.count("/missing") == 1
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
