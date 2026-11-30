"""Expose data/metrics/*.prom sur /metrics, pour Prometheus (TD 8) : python -m quality.metrics_server"""
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

DATA_DIR = os.environ.get("DATA_DIR", "data")
PORT = int(os.environ.get("METRICS_PORT", "9108"))


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path != "/metrics":
            self.send_error(404)
            return
        files = sorted((Path(DATA_DIR) / "metrics").glob("*.prom"))
        body = b"".join(f.read_bytes() for f in files)
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
