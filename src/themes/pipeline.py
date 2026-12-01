"""Themes du jour : python -m themes.pipeline

Vectorise les articles propres des dernieres 24 h, les regroupe, nomme les groupes, stocke themes et affectations,
et trace le run : donnees (table runs), parametres, metriques, artefacts (data/runs/<id>/). Voir docs/mlops.md.
Code de sortie : 0 si le run est ok ou saute, 1 s'il echoue.
"""
import csv
import hashlib
import io
import json
import os
import sys
import traceback
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml
from psycopg.types.json import Jsonb

from collector import alert, db
from collector.collect import log
from collector.storage import FileStorage
from themes.cluster import NOISE, cluster, keywords, metrics
from themes.embed import Encoder, article_text, embed

DATA_DIR = os.environ.get("DATA_DIR", "data")
CONFIG = Path(os.environ.get("CLUSTERING_CONFIG", "config/clustering.yaml"))
CODE_VERSION = os.environ.get("GIT_SHA", "dev")


def load_config(path=CONFIG):
    raw = Path(path).read_bytes()
    cfg = yaml.safe_load(raw)
    cfg["version"] = hashlib.sha256(raw).hexdigest()[:12]
    return cfg


def load_window(conn, end, hours):
    """Articles propres publies (ou, a defaut, recuperes) dans ]end - hours, end], dans un ordre stable."""
    return conn.execute(
        "SELECT id, source, lien, titre, resume, coalesce(publie_le, recupere_le) AS date FROM articles_propres "
        "WHERE coalesce(publie_le, recupere_le) > %s AND coalesce(publie_le, recupere_le) <= %s ORDER BY id",
        (end - timedelta(hours=hours), end)).fetchall()


def input_hash(articles, template):
    """Empreinte de l'entree : deux runs avec le meme hash ont vu exactement les memes textes."""
    h = hashlib.sha256()
    for a in articles:
        h.update(f"{a['id']}\x1f{article_text(a, template)}\x1e".encode())
    return h.hexdigest()


def build_themes(articles, texts, labels, probas, naming):
    """Themes tries du plus gros au plus petit, rang a partir de 1."""
    words = keywords(texts, labels, naming["n_mots"], naming.get("mots_vides", ()))
    themes = []
    for label, kw in words.items():
        members = [(a, float(p)) for a, g, p in zip(articles, labels, probas, strict=True) if g == label]
        themes.append({"nom": " / ".join(kw[:naming["n_mots_nom"]]), "mots_cles": kw, "taille": len(members),
                       "articles": sorted(members, key=lambda m: -m[1])})
    themes.sort(key=lambda t: (-t["taille"], t["nom"]))
    for rank, t in enumerate(themes, 1):
        t["rang"] = rank
    return themes


def write_artifacts(store, run_id, themes, articles, labels):
    """themes.json (themes nommes et leurs titres) et affectations.csv (tous les articles, bruit compris)."""
    folder = f"runs/{run_id}"
    store.write_text(f"{folder}/themes.json", json.dumps([
        {"rang": t["rang"], "nom": t["nom"], "mots_cles": t["mots_cles"], "taille": t["taille"],
         "articles": [{"id": a["id"], "source": a["source"], "titre": a["titre"], "probabilite": round(p, 4)}
                      for a, p in t["articles"]]} for t in themes], ensure_ascii=False, indent=2))
    rank_of = {a["id"]: t["rang"] for t in themes for a, _ in t["articles"]}
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["article_id", "source", "theme_rang", "titre"])
    for a, g in zip(articles, labels, strict=True):
        writer.writerow([a["id"], a["source"], "" if g == NOISE else rank_of[a["id"]], a["titre"]])
    store.write_text(f"{folder}/affectations.csv", out.getvalue())
    return str(Path(store.root) / folder)


def close_interrupted_runs(conn, send):
    """Passe en echec les runs restes en_cours et alerte. A appeler avec le verrou des themes.

    Un processus arrete de l'exterieur (memoire, delai, redemarrage) ne peut ni noter son echec ni alerter.
    """
    stale = [r["id"] for r in conn.execute("SELECT id FROM runs WHERE statut = 'en_cours' ORDER BY id")]
    for run_id in stale:
        finish(conn, run_id, "echec", erreur="run interrompu avant la fin : voir le journal Cronicle")
    if stale:
        names = ", ".join(f"run {i}" for i in stale)
        send(f"Gazette : calcul des themes interrompu avant la fin ({names}). Voir le journal Cronicle.")


def run(conn, store, cfg, now, encoder, send=alert.send):
    """Un run complet, trace du debut a la fin. Retourne la ligne runs finale."""
    close_interrupted_runs(conn, send)  # avant le calcul, qui peut etre arrete a son tour
    articles = load_window(conn, now, cfg["fenetre_h"])
    params = {k: cfg[k] for k in ("fenetre_h", "articles_min", "texte", "hdbscan", "nommage")}
    params["config_version"] = cfg["version"]
    run_id = conn.execute(
        "INSERT INTO runs (debut, statut, fenetre_debut, fenetre_fin, n_articles, entree_hash, modele, "
        "modele_revision, params, code_version) VALUES (%s, 'en_cours', %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
        (now, now - timedelta(hours=cfg["fenetre_h"]), now, len(articles), input_hash(articles, cfg["texte"]),
         cfg["modele"]["nom"], cfg["modele"]["revision"], Jsonb(params), CODE_VERSION)).fetchone()["id"]
    try:
        if len(articles) < cfg["articles_min"]:
            return finish(conn, run_id, "saute", {"n_articles": len(articles)})
        vectors, computed = embed(conn, articles, cfg, encoder)
        labels, probas = cluster(vectors, cfg["hdbscan"])
        texts = [article_text(a, cfg["texte"]) for a in articles]
        themes = build_themes(articles, texts, labels, probas, cfg["nommage"])
        result = metrics(vectors, labels) | {"embeddings_calcules": computed}
        folder = write_artifacts(store, run_id, themes, articles, labels)
        with conn.transaction():
            for t in themes:
                theme_id = conn.execute(
                    "INSERT INTO themes (run_id, rang, nom, mots_cles, taille) VALUES (%s, %s, %s, %s, %s) "
                    "RETURNING id", (run_id, t["rang"], t["nom"], t["mots_cles"], t["taille"])).fetchone()["id"]
                with conn.cursor() as cur:
                    cur.executemany(
                        "INSERT INTO articles_themes (run_id, article_id, theme_id, probabilite) "
                        "VALUES (%s, %s, %s, %s)", [(run_id, a["id"], theme_id, p) for a, p in t["articles"]])
            return finish(conn, run_id, "ok", result, folder)
    except Exception as exc:
        finish(conn, run_id, "echec", erreur=f"{type(exc).__name__}: {exc}")
        raise


def finish(conn, run_id, status, result=None, folder=None, erreur=None):
    row = conn.execute(
        "UPDATE runs SET statut = %s, fin = now(), metriques = %s, artefacts = %s, erreur = %s WHERE id = %s "
        "RETURNING *", (status, Jsonb(result) if result is not None else None, folder, erreur, run_id)).fetchone()
    log("themes", run=run_id, statut=status, **(result or {}), **({"erreur": erreur} if erreur else {}))
    return row


def main():
    try:
        cfg = load_config()
        with db.connect() as conn:
            if not db.try_lock(conn, db.THEMES_LOCK):
                log("themes", statut="ignore", raison="un run est deja en cours")
                return 0
            db.migrate(conn)
            run(conn, FileStorage(DATA_DIR), cfg, datetime.now(timezone.utc), Encoder(cfg["modele"]))
    except Exception as exc:
        traceback.print_exc()
        alert.send(f"Gazette : le calcul des themes a plante ({type(exc).__name__}: {exc})")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
