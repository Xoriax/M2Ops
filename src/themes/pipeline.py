"""Themes du jour : python -m themes.pipeline

1. Deploiement : si config/clustering.yaml (livre avec l'image) est une configuration inconnue du registre, elle
   est enregistree comme candidate, evaluee sur les dernieres 24 h, et promue en production si elle n'est pas recalee.
2. Run : avec la version en production (lue dans le registre) : vectorise, regroupe, nomme, evalue (seuils et
   derive de config/evaluation.yaml), et trace le run. Un run recale n'ecrit pas de themes.
Voir docs/mlops.md. Code de sortie : 0 si le run s'est execute (quel que soit le verdict), 1 s'il a plante.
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
from zoneinfo import ZoneInfo

import numpy as np
import yaml
from psycopg.types.json import Jsonb

from collector import alert, db
from collector.collect import log
from collector.storage import FileStorage
from themes import evaluate, registry
from themes.cluster import NOISE, cluster, keywords, majority, metrics, sections
from themes.embed import Encoder, article_text, embed

DATA_DIR = os.environ.get("DATA_DIR", "data")
CONFIG = Path(os.environ.get("CLUSTERING_CONFIG", "config/clustering.yaml"))
CODE_VERSION = os.environ.get("GIT_SHA", "dev")
PARIS = ZoneInfo("Europe/Paris")


def config_hash(cfg):
    """Empreinte du modele et des parametres (pas des commentaires du fichier)."""
    keep = {k: cfg[k] for k in ("modele", *registry.PARAM_KEYS) if k in cfg}
    return hashlib.sha256(json.dumps(keep, sort_keys=True).encode()).hexdigest()[:12]


def load_config(path=CONFIG):
    cfg = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    cfg["hash"] = config_hash(cfg)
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


def section_vectors(cfg, encoder):
    """Vecteurs des descriptions de rubriques (quelques textes courts). None si la version n'a pas de rubriques."""
    if not cfg.get("rubriques"):
        return None
    r = cfg["rubriques"]
    return np.asarray(encoder.encode([r["prefixe"] + d for d in r["liste"].values()]), dtype=np.float32)


def compute(articles, vectors, cfg, section_vecs=None):
    """Regroupe, nomme, range en rubriques. Retourne (themes, metriques, labels, rubriques des articles).

    Partagee avec la CI. Sans rubriques (version v1), la rubrique de chaque article et de chaque theme est None.
    """
    labels, probas = cluster(vectors, cfg["hdbscan"])
    texts = [article_text(a, cfg["texte"]) for a in articles]
    themes, result = build_themes(articles, texts, labels, probas, cfg["nommage"]), metrics(vectors, labels)
    placed = [(None, None)] * len(articles)
    if section_vecs is not None:
        names, scores = sections(vectors, section_vecs, list(cfg["rubriques"]["liste"]))
        placed = list(zip(names, scores.tolist(), strict=True))
        result["rubriques"] = {n: names.count(n) for n in cfg["rubriques"]["liste"]}
    by_id = {a["id"]: r for a, (r, _) in zip(articles, placed, strict=True)}
    for t in themes:
        t["rubrique"] = majority([by_id[a["id"]] for a, _ in t["articles"]]) if section_vecs is not None else None
    return themes, result, labels, placed


def write_artifacts(store, run_id, themes, articles, labels, placed):
    """themes.json (themes nommes et leurs titres) et affectations.csv (tous les articles, bruit compris)."""
    folder = f"runs/{run_id}"
    store.write_text(f"{folder}/themes.json", json.dumps([
        {"rang": t["rang"], "nom": t["nom"], "rubrique": t["rubrique"], "mots_cles": t["mots_cles"],
         "taille": t["taille"],
         "articles": [{"id": a["id"], "source": a["source"], "titre": a["titre"], "probabilite": round(p, 4)}
                      for a, p in t["articles"]]} for t in themes], ensure_ascii=False, indent=2))
    rank_of = {a["id"]: t["rang"] for t in themes for a, _ in t["articles"]}
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["article_id", "source", "rubrique", "theme_rang", "titre"])
    for a, g, (section, _) in zip(articles, labels, placed, strict=True):
        writer.writerow([a["id"], a["source"], section or "", "" if g == NOISE else rank_of[a["id"]], a["titre"]])
    store.write_text(f"{folder}/affectations.csv", out.getvalue())
    return str(Path(store.root) / folder)


def daily_history(conn, before, days=30):
    """{jour de Paris: metriques du dernier run evalue de ce jour}, pour les jours avant `before`."""
    rows = conn.execute(
        "SELECT DISTINCT ON (jour) (debut AT TIME ZONE 'Europe/Paris')::date AS jour, metriques FROM runs "
        "WHERE statut = 'ok' AND verdict IS NOT NULL AND debut >= %s "
        "AND (debut AT TIME ZONE 'Europe/Paris')::date < %s ORDER BY jour DESC, id DESC",
        (before - timedelta(days=days), before.astimezone(PARIS).date())).fetchall()
    return {r["jour"]: r["metriques"] for r in rows}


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


def run(conn, store, cfg, now, encoder, rules, send=alert.send, skip_unchanged=True):
    """Un run complet, trace du debut a la fin. Retourne la ligne runs finale, ou None s'il est ignore."""
    close_interrupted_runs(conn, send)  # avant le calcul, qui peut etre arrete a son tour
    articles = load_window(conn, now, cfg["fenetre_h"])
    digest = input_hash(articles, cfg["texte"])
    if skip_unchanged:
        # un meme creneau relance (horloge de la VM Docker qui recule) ne refait pas un run identique
        last = conn.execute("SELECT id, version, entree_hash, statut FROM runs ORDER BY id DESC LIMIT 1").fetchone()
        if last and (last["version"], last["entree_hash"], last["statut"]) == (cfg.get("version"), digest, "ok"):
            log("themes", statut="ignore", raison=f"entree et version identiques au run {last['id']}")
            return None
    params = {k: cfg[k] for k in registry.PARAM_KEYS if k in cfg} | {"config_version": cfg["hash"]}
    run_id = conn.execute(
        "INSERT INTO runs (debut, statut, fenetre_debut, fenetre_fin, n_articles, entree_hash, modele, "
        "modele_revision, params, code_version, version) "
        "VALUES (%s, 'en_cours', %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
        (now, now - timedelta(hours=cfg["fenetre_h"]), now, len(articles), digest, cfg["modele"]["nom"],
         cfg["modele"]["revision"], Jsonb(params), CODE_VERSION, cfg.get("version"))).fetchone()["id"]
    try:
        if len(articles) < cfg["articles_min"]:
            return finish(conn, run_id, "saute", {"n_articles": len(articles)})
        vectors, computed = embed(conn, articles, cfg, encoder)
        themes, result, labels, placed = compute(articles, vectors, cfg, section_vectors(cfg, encoder))
        result["embeddings_calcules"] = computed
        verdict, detail = evaluate.judge(result, rules, daily_history(conn, now), now.astimezone(PARIS).date())
        folder = write_artifacts(store, run_id, themes, articles, labels, placed)
        with conn.transaction():
            if verdict != "recale":
                store_themes(conn, run_id, themes, articles, placed)
            row = finish(conn, run_id, "ok", result, folder, verdict=verdict, detail=detail)
    except Exception as exc:
        finish(conn, run_id, "echec", erreur=f"{type(exc).__name__}: {exc}")
        raise
    if verdict != "accepte":
        what = "recale, themes en base inchanges" if verdict == "recale" else "a revoir (derive)"
        send(f"Gazette : run de themes {run_id} ({cfg.get('version')}) {what}. {evaluate.summary(verdict, detail)}")
    return row


def store_themes(conn, run_id, themes, articles, placed):
    for t in themes:
        theme_id = conn.execute(
            "INSERT INTO themes (run_id, rang, nom, mots_cles, taille, rubrique) VALUES (%s, %s, %s, %s, %s, %s) "
            "RETURNING id", (run_id, t["rang"], t["nom"], t["mots_cles"], t["taille"], t["rubrique"])).fetchone()["id"]
        with conn.cursor() as cur:
            cur.executemany("INSERT INTO articles_themes (run_id, article_id, theme_id, probabilite) "
                            "VALUES (%s, %s, %s, %s)", [(run_id, a["id"], theme_id, p) for a, p in t["articles"]])
    with conn.cursor() as cur:
        cur.executemany("INSERT INTO articles_rubriques (run_id, article_id, rubrique, score) VALUES (%s, %s, %s, %s)",
                        [(run_id, a["id"], r, sc) for a, (r, sc) in zip(articles, placed, strict=True) if r])


def finish(conn, run_id, status, result=None, folder=None, erreur=None, verdict=None, detail=None):
    row = conn.execute(
        "UPDATE runs SET statut = %s, fin = now(), metriques = %s, artefacts = %s, erreur = %s, verdict = %s, "
        "evaluation = %s WHERE id = %s RETURNING *",
        (status, Jsonb(result) if result is not None else None, folder, erreur, verdict,
         Jsonb(detail) if detail is not None else None, run_id)).fetchone()
    log("themes", run=run_id, version=row["version"], statut=status, verdict=verdict, **(result or {}),
        **({"erreur": erreur} if erreur else {}))
    return row


def deploy(conn, store, candidate, now, rules, make_encoder=Encoder, send=alert.send):
    """Enregistre, evalue et promeut la configuration livree si elle est nouvelle. Retourne le run d'evaluation.

    Une configuration deja connue n'est jamais re-promue automatiquement : apres un retour arriere, la version
    ecartee reste ecartee meme si le fichier n'a pas change.
    """
    known = registry.find(conn, candidate["hash"])
    if known and known["statut"] != "candidat":
        return None
    version = known["version"] if known else registry.register(conn, candidate, CODE_VERSION)
    if registry.production(conn) is None:  # premiere version : rien a comparer, elle devient la reference
        registry.promote(conn, version, "init", "premiere version du registre", action="init")
        return None
    cfg = candidate | {"version": version}
    result = run(conn, store, cfg, now, make_encoder(cfg["modele"]), rules, send, skip_unchanged=False)
    if result["statut"] != "ok":  # pas assez d'articles : reste candidate, reevaluee au prochain run
        return result
    if result["verdict"] == "recale":
        registry.set_status(conn, version, "recalee", result["id"])
        send(f"Gazette : la configuration {version} ({CODE_VERSION}) est recalee, la production ne change pas")
    else:
        registry.promote(conn, version, f"deploiement:{CODE_VERSION}",
                         f"run {result['id']} {result['verdict']} apres deploiement", run_id=result["id"])
    return result


def main(argv=None):
    try:
        with db.connect() as conn:
            if not db.try_lock(conn, db.THEMES_LOCK):
                log("themes", statut="ignore", raison="un run est deja en cours")
                return 0
            db.migrate(conn)
            store, rules, now = FileStorage(DATA_DIR), evaluate.load_rules(), datetime.now(timezone.utc)
            deploy(conn, store, load_config(), now, rules)
            cfg = registry.production_config(conn)
            run(conn, store, cfg, now, Encoder(cfg["modele"]), rules)
    except Exception as exc:
        traceback.print_exc()
        alert.send(f"Gazette : le calcul des themes a plante ({type(exc).__name__}: {exc})")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
