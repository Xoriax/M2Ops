import os
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from collector import collect, db, fetch

ROOT = Path(__file__).parent.parent


@pytest.fixture
def conn():
    """Connexion Postgres dans un schema jetable, migrations appliquees."""
    url = os.environ.get("DATABASE_URL")
    if not url:
        pytest.skip("DATABASE_URL non defini (lancer bin/test)")
    schema = f"test_{uuid.uuid4().hex}"
    with db.connect(url) as c:
        c.execute(f"CREATE SCHEMA {schema}")
        c.execute(f"SET search_path TO {schema}")
        try:
            db.migrate(c, ROOT / "infra" / "db" / "migrations")
            yield c
        finally:
            c.execute(f"DROP SCHEMA {schema} CASCADE")


@pytest.fixture
def feed_server():
    """Vrai serveur HTTP local. server.status, .body et .etag sont modifiables en cours de test."""
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            s = self.server
            s.requests.append(dict(self.headers))
            if s.etag and self.headers.get("If-None-Match") == s.etag:
                self.send_response(304)
                self.end_headers()
                return
            self.send_response(s.status)
            if s.etag:
                self.send_header("ETag", s.etag)
            self.end_headers()
            self.wfile.write(s.body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.status, server.etag, server.requests = 200, None, []
    server.body = (ROOT / "tests" / "fixtures" / "sample_rss.xml").read_bytes()
    server.url = f"http://127.0.0.1:{server.server_port}/rss"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def no_wait(monkeypatch):
    monkeypatch.setattr(fetch, "BACKOFFS", (0, 0))
    monkeypatch.setattr(collect, "PAUSE_BETWEEN_SOURCES", 0)
