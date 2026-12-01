"""Evaluation d'un run : seuils (garde-fous) et derive. Verdict : accepte, recale ou revue.

En ligne de commande (CI et preparation d'une PR) :
  python -m themes.evaluate exporter [--jour AAAA-MM-JJ] [--sortie data/snapshot.jsonl.gz]
      articles d'un jour (hier par defaut) et leurs vecteurs, pour evaluer sans base
  python -m themes.evaluate verifier [--config config/clustering.yaml] [--regles config/evaluation.yaml]
                                    [--snapshot eval/snapshot.jsonl.gz]
      evalue la configuration candidate sur le snapshot ; code de sortie 1 si elle est recalee
"""
import argparse
import gzip
import json
import os
import sys
from datetime import date, datetime, time, timedelta
from pathlib import Path

import numpy as np
import yaml

PARIS = "Europe/Paris"
RULES = Path(os.environ.get("EVALUATION_CONFIG", "config/evaluation.yaml"))


def load_rules(path=RULES):
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def breaches(metrics, bounds):
    """Bornes franchies : [{metrique, valeur, min|max}]. Une metrique absente (None) franchit sa borne."""
    out = []
    for name, bound in bounds.items():
        value = metrics.get(name)
        for side, limit in bound.items():
            if value is None or (value < limit if side == "min" else value > limit):
                out.append({"metrique": name, "valeur": value, side: limit})
    return out


def drift(metrics, history, rules, today):
    """Bornes de derive franchies aujourd'hui ET chacun des jours precedents (jours consecutifs).

    history : {date: metriques du dernier run evalue de ce jour}, aujourd'hui exclu.
    """
    days = [today - timedelta(days=i) for i in range(1, rules["jours"])]
    out = []
    for b in breaches(metrics, rules["seuils"]):
        name = b["metrique"]
        bound = {name: rules["seuils"][name]}
        if all(d in history and breaches(history[d], bound) for d in days):
            out.append(b | {"jours": rules["jours"]})
    return out


def judge(metrics, rules, history=None, today=None):
    """Retourne (verdict, detail). Les seuils d'abord : un run recale n'est pas examine pour la derive."""
    failed = breaches(metrics, rules["seuils"])
    if failed:
        return "recale", {"seuils": failed, "derive": []}
    drifted = drift(metrics, history or {}, rules["derive"], today) if today else []
    return ("revue" if drifted else "accepte"), {"seuils": [], "derive": drifted}


def summary(verdict, detail):
    parts = [f"{b['metrique']}={b['valeur']} (" + ", ".join(f"{k} {v}" for k, v in b.items()
                                                            if k in ("min", "max", "jours")) + ")"
             for b in detail["seuils"] + detail["derive"]]
    return verdict + (" : " + "; ".join(parts) if parts else "")


# --- snapshot pour la CI ---

def export(conn, cfg, day, path):
    """Ecrit les articles du jour (heure de Paris) et leurs vecteurs. Retourne le nombre d'articles."""
    from themes.embed import Encoder, embed
    start = datetime.combine(day, time(), tzinfo=_paris())
    articles = conn.execute(
        "SELECT id, source, lien, titre, resume FROM articles_propres "
        "WHERE coalesce(publie_le, recupere_le) >= %s AND coalesce(publie_le, recupere_le) < %s ORDER BY id",
        (start, start + timedelta(days=1))).fetchall()
    vectors, _ = embed(conn, articles, cfg, Encoder(cfg["modele"]))
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt", encoding="utf-8") as f:
        f.write(json.dumps({"jour": day.isoformat(), "modele": cfg["modele"]["nom"],
                            "modele_revision": cfg["modele"]["revision"], "n": len(articles)}) + "\n")
        for a, v in zip(articles, vectors, strict=True):
            f.write(json.dumps({**a, "vecteur": [round(float(x), 6) for x in v]}, ensure_ascii=False) + "\n")
    return len(articles)


def load_snapshot(path):
    with gzip.open(path, "rt", encoding="utf-8") as f:
        head = json.loads(f.readline())
        rows = [json.loads(line) for line in f]
    vectors = np.array([r.pop("vecteur") for r in rows], dtype=np.float32)
    return head, rows, vectors


def check_candidate(cfg, rules, snapshot, encoder=None):
    """Evalue une configuration sur un snapshot (seuils seulement : pas d'historique hors base)."""
    from themes.embed import Encoder, article_text
    from themes.pipeline import compute, section_vectors
    head, articles, vectors = load_snapshot(snapshot)
    encoder = encoder or Encoder(cfg["modele"])  # le modele n'est charge que s'il sert (rubriques, autre modele)
    if (head["modele"], head["modele_revision"]) != (cfg["modele"]["nom"], cfg["modele"]["revision"]):
        vectors = np.asarray(encoder.encode([article_text(a, cfg["texte"]) for a in articles]), dtype=np.float32)
    themes, metrics, _, _ = compute(articles, vectors, cfg, section_vectors(cfg, encoder))
    verdict, detail = judge(metrics, rules)
    return head, themes, metrics, verdict, detail


def report(cfg, head, themes, metrics, verdict, detail):
    lines = [f"## Evaluation de la configuration candidate `{cfg['hash']}`", "",
             f"Donnees : {head['n']} articles du {head['jour']} (snapshot). Modele `{cfg['modele']['nom']}`.", "",
             f"**Verdict : {summary(verdict, detail)}**", "", "| Metrique | Valeur |", "|---|---|",
             *(f"| {k} | {v} |" for k, v in metrics.items()), "",
             "| Rang | Theme | Rubrique | Articles |", "|---|---|---|---|",
             *(f"| {t['rang']} | {t['nom']} | {t['rubrique'] or ''} | {t['taille']} |" for t in themes)]
    return "\n".join(lines) + "\n"


def _paris():
    from zoneinfo import ZoneInfo
    return ZoneInfo(PARIS)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Evaluation des themes (snapshot et CI)")
    sub = parser.add_subparsers(dest="cmd", required=True)
    exp = sub.add_parser("exporter")
    exp.add_argument("--jour", type=date.fromisoformat)
    exp.add_argument("--sortie", default="data/snapshot.jsonl.gz")
    ver = sub.add_parser("verifier")
    ver.add_argument("--config", default="config/clustering.yaml")
    ver.add_argument("--snapshot", default="eval/snapshot.jsonl.gz")
    ver.add_argument("--regles", default=str(RULES))
    args = parser.parse_args(argv)

    from themes.pipeline import load_config
    if args.cmd == "exporter":
        from collector import db
        from themes import registry
        day = args.jour or (datetime.now(_paris()).date() - timedelta(days=1))
        with db.connect() as conn:
            cfg = registry.production_config(conn) or load_config()
            n = export(conn, cfg, day, args.sortie)
        print(f"[snapshot] {n} articles du {day} -> {args.sortie}")
        return 0

    cfg = load_config(args.config)
    head, themes, metrics, verdict, detail = check_candidate(cfg, load_rules(args.regles), args.snapshot)
    text = report(cfg, head, themes, metrics, verdict, detail)
    print(text)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(text)
    return 1 if verdict == "recale" else 0


if __name__ == "__main__":
    sys.exit(main())
