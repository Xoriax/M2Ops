"""Connexion Postgres et migrations SQL versionnees : python -m collector.db"""
import os
import sys
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

MIGRATIONS_DIR = Path(os.environ.get("MIGRATIONS_DIR", "infra/db/migrations"))
MIGRATION_LOCK = 720301
COLLECT_LOCK = 720302
QUALITY_LOCK = 720303
THEMES_LOCK = 720304


def connect(url=None):
    return psycopg.connect(url or os.environ["DATABASE_URL"], autocommit=True, row_factory=dict_row,
                           connect_timeout=10)


def migrate(conn, directory=None):
    """Applique les fichiers .sql pas encore passes, dans l'ordre. Retourne leurs noms."""
    applied = []
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(%s)", (MIGRATION_LOCK,))
        conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations ("
                     "version TEXT PRIMARY KEY, applied_at TIMESTAMPTZ NOT NULL DEFAULT now())")
        done = {r["version"] for r in conn.execute("SELECT version FROM schema_migrations")}
        files = sorted(Path(directory or MIGRATIONS_DIR).glob("*.sql"))
        if not files:
            raise FileNotFoundError(f"aucune migration dans {directory or MIGRATIONS_DIR}")
        for f in files:
            if f.stem not in done:
                conn.execute(f.read_text(encoding="utf-8"))
                conn.execute("INSERT INTO schema_migrations (version) VALUES (%s)", (f.stem,))
                applied.append(f.stem)
    return applied


def try_lock(conn, key=COLLECT_LOCK):
    """Verrou de session : une seule collecte (ou un seul passage qualite) a la fois."""
    return conn.execute("SELECT pg_try_advisory_lock(%s) AS ok", (key,)).fetchone()["ok"]


def main():
    with connect() as conn:
        print(f"[db] migrations appliquees : {migrate(conn) or 'aucune, base a jour'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
