"""Collecte de bout en bout : vrai serveur HTTP local et vraie base Postgres."""
import contextlib
import json
import runpy
from datetime import datetime, timedelta, timezone

import pytest

from collector import collect, db, storage
from collector.registry import MAX_FAILURES, WAKE_AFTER, SourceRegistry
from collector.storage import FileStorage
from conftest import ROOT

NOW = datetime(2026, 11, 30, 9, 0, tzinfo=timezone.utc)
STEP = timedelta(minutes=30)

pytestmark = pytest.mark.usefixtures("no_wait")


def source(url, name="Demo"):
    return {"name": name, "type": "PQN", "region": "national", "feed_url": url}


def state(conn, name="Demo"):
    return next(r for r in SourceRegistry(conn).all() if r["nom"] == name)


def raw_files(root):
    return sorted((root / "bronze" / "articles_bruts").rglob("*.json"))


def test_two_runs_create_no_duplicate(conn, feed_server, tmp_path):
    store, sources = FileStorage(tmp_path), [source(feed_server.url)]
    first = collect.run(conn, store, sources, NOW)
    before = {p: p.read_bytes() for p in raw_files(tmp_path)}
    second = collect.run(conn, store, sources, NOW + STEP)

    assert first["counters"]["written"] == len(before) == 2
    assert second["counters"]["written"] == 0
    assert second["counters"]["ignored"] == second["counters"]["received"] == 3
    assert {p: p.read_bytes() for p in raw_files(tmp_path)} == before


def test_same_link_in_two_sources_is_kept_once_per_source(conn, feed_server, tmp_path):
    sources = [source(feed_server.url, "A"), source(feed_server.url, "B")]
    collect.run(conn, FileStorage(tmp_path), sources, NOW)
    assert len(raw_files(tmp_path)) == 4


def test_etag_is_stored_and_sent_back(conn, feed_server, tmp_path):
    feed_server.etag = '"v1"'
    store, sources = FileStorage(tmp_path), [source(feed_server.url)]
    collect.run(conn, store, sources, NOW)
    second = collect.run(conn, store, sources, NOW + STEP)

    assert feed_server.requests[-1]["If-None-Match"] == '"v1"'
    assert second["sources"]["Demo"]["status"] == "not_modified" and second["success"]
    assert state(conn)["etag"] == '"v1"' and state(conn)["derniere_reussite"] == NOW + STEP


def test_broken_source_sleeps_after_three_failures_then_wakes_alone(conn, feed_server, tmp_path):
    feed_server.status = 503
    store, sources = FileStorage(tmp_path), [source(feed_server.url)]
    now = NOW
    for n in range(1, MAX_FAILURES + 1):
        result = collect.run(conn, store, sources, now)
        assert state(conn)["echecs_consecutifs"] == n
        assert state(conn)["actif"] is (n < MAX_FAILURES)
        now += STEP
    assert len(feed_server.requests) == 3 * MAX_FAILURES  # 3 essais par run
    assert result["events"] == ["Demo : mise en sommeil (HTTP 503)"] and not result["success"]
    slept_at = now - STEP

    # endormie : plus aucune requete
    count = len(feed_server.requests)
    assert collect.run(conn, store, sources, now)["sources"]["Demo"] == {"status": "asleep"}
    assert len(feed_server.requests) == count

    # essai de reveil rate : elle se rendort, sans nouvelle alerte
    probe = slept_at + WAKE_AFTER
    assert collect.run(conn, store, sources, probe)["events"] == []
    assert not state(conn)["actif"] and state(conn)["en_sommeil_depuis"] == probe

    # la source revient : reveil automatique
    feed_server.status = 200
    result = collect.run(conn, store, sources, probe + WAKE_AFTER)
    assert result["events"] == ["Demo : source reveillee"] and result["success"]
    row = state(conn)
    assert row["actif"] and row["echecs_consecutifs"] == 0 and row["derniere_erreur"] is None


@pytest.mark.parametrize("status, body, error", [(404, b"", "HTTP 404"), (200, b"<html>", "flux vide ou illisible")])
def test_permanent_error_is_not_retried_but_counts(conn, feed_server, tmp_path, status, body, error):
    feed_server.status, feed_server.body = status, body
    collect.run(conn, FileStorage(tmp_path), [source(feed_server.url)], NOW)
    assert len(feed_server.requests) == 1
    assert state(conn)["echecs_consecutifs"] == 1 and state(conn)["derniere_erreur"] == error


def test_success_resets_failures_and_one_broken_source_does_not_block_others(conn, feed_server, tmp_path):
    feed_server.status = 503
    store, demo = FileStorage(tmp_path), source(feed_server.url)
    collect.run(conn, store, [demo], NOW)
    feed_server.status = 200
    result = collect.run(conn, store, [source("http://127.0.0.1:1/rss", "Coupee"), demo], NOW + STEP)
    assert result["success"] and not result["local_outage"]
    assert state(conn)["echecs_consecutifs"] == 0 and state(conn, "Coupee")["echecs_consecutifs"] == 1


def test_local_network_outage_puts_nobody_to_sleep(conn, tmp_path):
    sources = [source("http://127.0.0.1:1/rss", "A"), source("http://127.0.0.1:1/rss", "B")]
    result = collect.run(conn, FileStorage(tmp_path), sources, NOW)
    assert result["local_outage"] and not result["success"]
    assert state(conn, "A")["echecs_consecutifs"] == 0


def test_partial_network_outage_only_spares_unanswered_sources(conn, feed_server, tmp_path):
    dead = [source("http://127.0.0.1:1/rss", n) for n in ("A", "B")]
    result = collect.run(conn, FileStorage(tmp_path), [*dead, source(feed_server.url)], NOW)
    assert result["local_outage"] and result["success"]
    assert [state(conn, n)["echecs_consecutifs"] for n in ("A", "B")] == [0, 0]
    assert state(conn)["derniere_reussite"] == NOW


def test_half_of_sources_unanswered_still_counts(conn, feed_server, tmp_path):
    dead = [source("http://127.0.0.1:1/rss", n) for n in ("A", "B")]
    alive = [source(feed_server.url, n) for n in ("C", "D")]
    result = collect.run(conn, FileStorage(tmp_path), [*dead, *alive], NOW)
    assert not result["local_outage"]
    assert [state(conn, n)["echecs_consecutifs"] for n in ("A", "B")] == [1, 1]


def test_http_errors_count_even_when_most_sources_fail(conn, feed_server, tmp_path):
    feed_server.status = 404
    sources = [source(feed_server.url, n) for n in ("A", "B", "C")]
    result = collect.run(conn, FileStorage(tmp_path), sources, NOW)
    assert not result["local_outage"]
    assert [state(conn, n)["echecs_consecutifs"] for n in ("A", "B", "C")] == [1, 1, 1]


def test_manually_disabled_source_never_wakes_and_new_url_resets_state(conn, feed_server, tmp_path):
    store, demo = FileStorage(tmp_path), source(feed_server.url)
    collect.run(conn, store, [demo], NOW)
    conn.execute("UPDATE sources SET actif = FALSE")
    collect.run(conn, store, [demo], NOW + timedelta(days=30))
    assert len(feed_server.requests) == 1

    conn.execute("UPDATE sources SET en_sommeil_depuis = %s, echecs_consecutifs = 3", (NOW,))
    SourceRegistry(conn).sync([source(feed_server.url + "2")])
    assert state(conn)["actif"] and state(conn)["echecs_consecutifs"] == 0


def test_storage_failure_fails_the_run_without_blaming_the_source(conn, feed_server, tmp_path):
    feed_server.etag = '"v1"'
    (tmp_path / "bronze").write_text("un fichier a la place du dossier", encoding="utf-8")
    with pytest.raises(storage.StorageError):
        collect.run(conn, FileStorage(tmp_path), [source(feed_server.url)], NOW)
    row = state(conn)
    assert row["actif"] and row["echecs_consecutifs"] == 0
    # ni reussite ni etag : le flux sera retelecharge au passage suivant
    assert row["derniere_reussite"] is None and row["etag"] is None


@pytest.fixture
def successful_run(monkeypatch, tmp_path):
    """main() sans base ni flux : la collecte est reputee reussie."""
    monkeypatch.setattr(collect, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(collect.db, "connect", lambda: contextlib.nullcontext())
    monkeypatch.setattr(collect.db, "try_lock", lambda conn: True)
    monkeypatch.setattr(collect.db, "migrate", lambda conn: [])
    monkeypatch.setattr(collect, "load_sources", lambda: [])
    monkeypatch.setattr(collect, "run", lambda *args: {"success": True})


@pytest.mark.parametrize("url, error", [("http://127.0.0.1:1/ping/JETON-SECRET", "ConnectionError"),
                                        (None, "HTTPError")])
def test_failed_healthcheck_is_logged_without_its_url(successful_run, feed_server, monkeypatch, capsys, url, error):
    feed_server.status = 500
    monkeypatch.setenv("HEALTHCHECK_URL", url or f"{feed_server.url}/JETON-SECRET")
    assert collect.main() == 0  # le ping rate ne fait pas echouer la collecte
    out = capsys.readouterr().out
    assert json.loads(out.splitlines()[-1])["erreur"] == error
    assert "JETON-SECRET" not in out


def test_one_structured_log_line_per_source(conn, feed_server, tmp_path, capsys):
    collect.run(conn, FileStorage(tmp_path), [source(feed_server.url)], NOW)
    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    [src] = [x for x in lines if x["event"] == "source"]
    assert (src["recus"], src["ecrits"], src["ignores"]) == (3, 2, 1) and "duree_s" in src
    assert lines[-1]["event"] == "run"


def test_migrations_run_once(conn):
    assert db.migrate(conn, ROOT / "infra" / "db" / "migrations") == []


def test_main_reports_database_failure(tmp_path, monkeypatch):
    monkeypatch.setattr(collect, "DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DATABASE_URL", "postgresql://x:x@127.0.0.1:1/x")
    assert collect.main() == 1
    last = json.loads((tmp_path / "state" / "last_run.json").read_text(encoding="utf-8"))
    assert last["success"] is False and last["error"]


def test_cronicle_schedule_is_every_30_minutes_then_quality_then_themes():
    themes, quality, event = runpy.run_path(str(ROOT / "infra" / "cronicle" / "bootstrap_event.py"))["EVENTS"]
    assert event["chain"] == event["chain_error"] == quality["id"] and quality["timing"] is False
    assert quality["chain"] == quality["chain_error"] == themes["id"] and themes["timing"] is False
    assert "themes.pipeline" in themes["params"]["script"]
    assert event["timing"] == {"minutes": [0, 30]}  # sans "hours" : toutes les heures
    assert event["enabled"] == 1 and event["max_children"] == 1
