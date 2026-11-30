"""Passage qualite, du bronze au silver : python -m quality.pipeline [--rejouer]

Trie les items bruts nouveaux, controle les donnees, ecrit le rapport et les metriques, alerte.
Code de sortie : 0 si tous les controles sont vrais, 1 sinon.
"""
import argparse
import os
import sys
import traceback
from datetime import datetime, timedelta, timezone

from collector import alert, db
from collector.collect import log
from collector.storage import FileStorage
from quality import checks, report
from quality.rules import Deduplicator, Rules, reference_date
from quality.text import clean_text, to_utc, truncate

DATA_DIR = os.environ.get("DATA_DIR", "data")


def to_article(item):
    """Item brut vers article normalise."""
    return {
        "id": item["id"], "source": item["source"], "lien": item["lien"],
        "titre": clean_text(item["titre"]), "resume": truncate(clean_text(item["resume"])),
        "publie_le": to_utc(item["publie_le"]), "recupere_le": to_utc(item["recupere_le"]),
        "rubrique": [clean_text(r) for r in item["rubrique"]],
    }


def sort_articles(articles, rules, kept):
    """Fonction pure. Retourne (gardes, rejets). Le plus ancien d'un groupe de doublons est garde."""
    dedup = Deduplicator(rules.thresholds, kept)
    clean, rejected = [], []
    for a in sorted(articles, key=lambda a: (reference_date(a), a["recupere_le"], a["id"])):
        found = rules.reject(a) or dedup.find(a)
        if found:
            rule, detail, *original = found
            rejected.append({**a, "regle": rule, "detail": detail, "doublon_de": original[0] if original else None})
        else:
            clean.append(a)
            dedup.add(a)
    return clean, rejected


def load_silver(conn, store, rules, now, replay=False):
    """Alimente articles_propres et rejets dans une transaction. Retourne (passage, ids du bronze)."""
    bronze_ids = store.raw_ids()
    with conn.transaction():
        if replay:
            conn.execute("DELETE FROM articles_propres")
            conn.execute("DELETE FROM rejets")
        done = {r["id"] for r in conn.execute("SELECT id FROM articles_propres UNION SELECT id FROM rejets")}
        known = {r["nom"] for r in conn.execute("SELECT nom FROM sources")}
        # une source inconnue de la table est laissee de cote : le controle C05 la signale
        articles = [to_article(i) for i in store.read_raw_items(bronze_ids - done) if i["source"] in known]
        kept = []
        if articles:
            oldest = min(reference_date(a) for a in articles)
            kept = conn.execute(
                "SELECT id, titre, publie_le, recupere_le FROM articles_propres "
                "WHERE coalesce(publie_le, recupere_le) >= %s",
                (oldest - timedelta(hours=rules.thresholds["doublon_fenetre_h"]),)).fetchall()
        clean, rejected = sort_articles(articles, rules, kept)
        passage = conn.execute(
            "INSERT INTO passages (debut, rejoue, regles_version, entres, gardes, rejetes) "
            "VALUES (%s, %s, %s, %s, %s, %s) RETURNING *",
            (now, replay, rules.version, len(articles), len(clean), len(rejected))).fetchone()
        extra = {"passage_id": passage["id"], "traite_le": now}
        for a in clean:
            conn.execute(
                "INSERT INTO articles_propres (id, source, lien, titre, resume, publie_le, recupere_le, rubrique, "
                "passage_id, traite_le) VALUES (%(id)s, %(source)s, %(lien)s, %(titre)s, %(resume)s, %(publie_le)s, "
                "%(recupere_le)s, %(rubrique)s, %(passage_id)s, %(traite_le)s)", {**a, **extra})
        for r in rejected:
            conn.execute(
                "INSERT INTO rejets (id, source, lien, titre, publie_le, recupere_le, regle, detail, doublon_de, "
                "passage_id, traite_le) VALUES (%(id)s, %(source)s, %(lien)s, %(titre)s, %(publie_le)s, "
                "%(recupere_le)s, %(regle)s, %(detail)s, %(doublon_de)s, %(passage_id)s, %(traite_le)s)",
                {**r, **extra})
    return passage, bronze_ids


def run(conn, store, rules, now, replay=False, send=alert.send):
    """Un passage complet. Retourne (passage, controles)."""
    passage, bronze_ids = load_silver(conn, store, rules, now, replay)
    results = checks.run_checks(conn, bronze_ids, rules.checks, rules.thresholds, now)
    checks.store(conn, passage["id"], results)
    day, text = report.build(conn, passage, results, now, rules.ids)
    store.write_text(f"rapports/qualite-{day}.md", text)
    store.write_text("metrics/qualite.prom",
                     report.metrics(conn, passage, results, rules.checks["fenetre_h"], now, rules.ids))
    log("qualite", passage=passage["id"], rejoue=replay, entres=passage["entres"], gardes=passage["gardes"],
        rejetes=passage["rejetes"], controles_faux=[c.name for c in results if not c.ok])
    checks.notify(conn, results, now, send)
    return passage, results


def main(argv=None):
    parser = argparse.ArgumentParser(description="Passage qualite, du bronze au silver")
    parser.add_argument("--rejouer", action="store_true", help="reconstruit tout le silver depuis le bronze")
    args = parser.parse_args(argv)
    try:
        with db.connect() as conn:
            if not db.try_lock(conn, db.QUALITY_LOCK):
                log("qualite", statut="ignore", raison="un passage est deja en cours")
                return 0
            db.migrate(conn)
            _, results = run(conn, FileStorage(DATA_DIR), Rules(), datetime.now(timezone.utc), args.rejouer)
    except Exception as exc:
        traceback.print_exc()
        alert.send(f"Gazette : le passage qualite a plante ({type(exc).__name__}: {exc})")
        return 1
    return 0 if all(c.ok for c in results) else 1


if __name__ == "__main__":
    sys.exit(main())
