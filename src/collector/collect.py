"""Point d'entree : python -m collector.collect"""
import json
import os
import sys
import time
import traceback
from datetime import datetime, timezone

import feedparser
import requests

from collector import db
from collector.fetch import fetch_feed
from collector.normalize import raw_item
from collector.registry import SourceRegistry
from collector.sources import load_sources
from collector.storage import FileStorage, StorageError

DATA_DIR = os.environ.get("DATA_DIR", "data")
PAUSE_BETWEEN_SOURCES = 1.0


def log(event, **fields):
    """Journal structure : une ligne JSON par evenement."""
    ts = datetime.now(timezone.utc).isoformat(timespec="seconds")
    print(json.dumps({"ts": ts, "event": event, **fields}, ensure_ascii=False), flush=True)


def collect_source(source, store, now):
    """Telecharge une source et ecrit ses items. Ne touche pas a la table sources."""
    t0 = time.monotonic()
    rep = {"status": "error", "http_code": None, "received": 0, "written": 0, "ignored": 0,
           "error": None, "etag": None, "last_modified": None}
    try:
        res = fetch_feed(source["feed_url"], source.get("etag"), source.get("last_modified"))
        rep.update(status=res.status, http_code=res.http_code, error=res.error,
                   etag=res.etag, last_modified=res.last_modified)
        if res.status == "ok":
            entries = feedparser.parse(res.content).entries
            rep["received"] = len(entries)
            if not entries:
                rep.update(status="error", error="flux vide ou illisible")
            items = [i for e in entries if (i := raw_item(e, source, now))]
            rep["written"] = sum(store.write_raw_item(i) for i in items)
            rep["ignored"] = rep["received"] - rep["written"]
    except StorageError:  # panne de notre cote : le passage echoue, sans compter d'echec a la source
        raise
    except Exception as exc:  # une source ne bloque jamais les autres
        rep.update(status="error", error=f"{type(exc).__name__}: {exc}")
    rep["duration_s"] = round(time.monotonic() - t0, 2)
    return rep


def record(registry, source, rep, now):
    """Met a jour la table sources. Retourne le message a signaler (sommeil, reveil), ou None."""
    name = source["name"]
    if rep["status"] != "error":
        registry.record_success(name, now, rep["etag"], rep["last_modified"])
        return f"{name} : source reveillee" if source["asleep"] else None
    if registry.record_failure(name, now, rep["error"]):
        return f"{name} : mise en sommeil ({rep['error']})"
    return None


def run(conn, store, sources, now):
    """Une collecte complete. Retourne le contenu de last_run.json."""
    registry = SourceRegistry(conn)
    registry.sync(sources)
    due = registry.due([s["name"] for s in sources], now)
    reports, events = {}, []

    for i, source in enumerate(due):
        if i:
            time.sleep(PAUSE_BETWEEN_SOURCES)
        reports[source["name"]] = collect_source(source, store, now)

    # au moins deux sources et plus de la moitie sans reponse HTTP : la panne est probablement de notre cote
    unanswered = {n for n, r in reports.items() if r["status"] == "error" and r["http_code"] is None}
    local_outage = len(unanswered) >= 2 and len(unanswered) > len(reports) / 2

    for source in due:
        rep = reports[source["name"]]
        spared = local_outage and source["name"] in unanswered
        message = None if spared else record(registry, source, rep, now)
        if message:
            events.append(message)
        del rep["etag"], rep["last_modified"]
        log("source", source=source["name"], statut=rep["status"], http=rep["http_code"], recus=rep["received"],
            ecrits=rep["written"], ignores=rep["ignored"], duree_s=rep["duration_s"], erreur=rep["error"])
    done = [reports[s["name"]] for s in due]
    for s in sources:
        if s["name"] not in reports:
            reports[s["name"]] = {"status": "asleep"}
            log("source", source=s["name"], statut="asleep")

    counters = {k: sum(r[k] for r in done) for k in ("received", "written", "ignored")}
    for status in ("ok", "not_modified", "error", "asleep"):
        counters[status] = sum(r["status"] == status for r in reports.values())
    success = any(r["status"] != "error" for r in done)
    log("run", succes=success, panne_locale=local_outage, evenements=events, **counters)
    return {"started_at_utc": now.isoformat(), "finished_at_utc": datetime.now(timezone.utc).isoformat(),
            "success": success, "local_outage": local_outage, "counters": counters, "events": events,
            "sources": reports}


def main():
    store = FileStorage(DATA_DIR)
    started = datetime.now(timezone.utc)
    try:
        with db.connect() as conn:
            if not db.try_lock(conn):
                log("run", statut="ignore", raison="une collecte est deja en cours")
                return 0
            db.migrate(conn)
            result = run(conn, store, load_sources(), started)
    except Exception as exc:
        traceback.print_exc()
        result = {"started_at_utc": started.isoformat(), "finished_at_utc": datetime.now(timezone.utc).isoformat(),
                  "success": False, "error": f"{type(exc).__name__}: {exc}", "events": [], "sources": {}}
    store.write_state("last_run.json", result)

    url = os.environ.get("HEALTHCHECK_URL")
    if result["success"] and url:
        try:
            requests.get(url, timeout=10).raise_for_status()
        except requests.RequestException as exc:
            # le message de l'exception contient l'URL de ping, qui est un secret
            log("healthcheck", erreur=type(exc).__name__)
    return 0 if result["success"] else 1


if __name__ == "__main__":
    sys.exit(main())
