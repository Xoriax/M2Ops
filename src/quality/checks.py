"""Controles de qualite : des faits verifies sur les vraies donnees, apres chaque passage."""
from datetime import timedelta
from typing import NamedTuple

from quality.text import EXCERPT_MAX, has_html, has_mojibake


class Check(NamedTuple):
    name: str
    label: str
    ok: bool
    value: float
    threshold: float
    detail: str = ""


def _none(name, label, bad):
    """Fait de la forme « aucun ... » : bad est la liste des contrevenants."""
    return Check(name, label, not bad, len(bad), 0, ", ".join(str(b) for b in bad[:3]))


def _rates(conn, column, since):
    """Par source (ou par regle) : nombre d'items collectes depuis since, et nombre de rejets."""
    return conn.execute(
        f"""
        WITH tout AS (
            SELECT source, NULL AS regle FROM articles_propres WHERE recupere_le >= %(since)s
            UNION ALL
            SELECT source, regle FROM rejets WHERE recupere_le >= %(since)s)
        SELECT {column} AS cle, count(*) AS total, count(regle) AS rejetes FROM tout GROUP BY 1
        """, {"since": since}).fetchall()


def _max_rate(name, label, rates, threshold):
    worst = max(rates, key=lambda r: r[1], default=("", 0.0))
    over = [f"{k} {v:.0%}" for k, v in rates if v > threshold]
    return Check(name, label, not over, worst[1], threshold, ", ".join(over) or f"maximum : {worst[0] or 'aucun'}")


def run_checks(conn, bronze_ids, cfg, thresholds, now):
    since = now - timedelta(hours=cfg["fenetre_h"])
    articles = conn.execute("SELECT id, titre, resume FROM articles_propres").fetchall()
    silver = {r["id"] for r in articles} | {r["id"] for r in conn.execute("SELECT id FROM rejets")}

    future = conn.execute("SELECT titre FROM articles_propres "
                          "WHERE publie_le > recupere_le + make_interval(mins => %s)",
                          (thresholds["tolerance_future_min"],)).fetchall()
    duplicates = conn.execute(
        """
        SELECT a.titre FROM articles_propres a JOIN articles_propres b
          ON lower(a.titre) = lower(b.titre) AND a.id < b.id
         AND abs(extract(epoch FROM coalesce(a.publie_le, a.recupere_le) - coalesce(b.publie_le, b.recupere_le)))
             <= %s * 3600
        """, (thresholds["doublon_fenetre_h"],)).fetchall()
    last = conn.execute("SELECT max(derniere_reussite) AS le FROM sources").fetchone()["le"]
    age_h = (now - last).total_seconds() / 3600 if last else 9999.0

    by_source = [(r["cle"], r["rejetes"] / r["total"]) for r in _rates(conn, "source", since)
                 if r["total"] >= cfg["items_min"]]
    by_rule = _rates(conn, "regle", since)
    total = sum(r["total"] for r in by_rule)
    rule_rates = [(r["cle"], r["rejetes"] / total) for r in by_rule if r["cle"] and total >= cfg["items_min"]]
    missing = [f"{i[:12]} absent du silver" for i in sorted(bronze_ids - silver)]
    orphans = [f"{i[:12]} absent du bronze" for i in sorted(silver - bronze_ids)]

    return [
        _none("C01_date_future", "aucune date future", [r["titre"] for r in future]),
        _none("C02_titre_vide", "aucun titre vide", [r["id"][:12] for r in articles if not r["titre"].strip()]),
        _max_rate("C03_rejet_source", "taux de rejet par source", by_source, cfg["rejet_source_max"]),
        _none("C04_doublon", "aucun titre en double", [r["titre"] for r in duplicates]),
        _none("C05_tracabilite", "bronze = propres + rejets", missing + orphans),
        Check("C06_fraicheur", "derniere collecte reussie (heures)", age_h <= cfg["fraicheur_max_h"],
              round(age_h, 2), cfg["fraicheur_max_h"]),
        _none("C07_encodage", "aucun encodage casse",
              [r["titre"] for r in articles if has_mojibake(r["titre"] + " " + r["resume"])]),
        _none("C08_extrait", "ni HTML ni extrait trop long",
              [r["titre"] for r in articles
               if has_html(r["titre"]) or has_html(r["resume"]) or len(r["resume"]) > EXCERPT_MAX]),
        _max_rate("C09_regle_gourmande", "part des items rejetee par une seule regle", rule_rates,
                  cfg["rejet_regle_max"]),
    ]


def store(conn, passage_id, checks):
    for c in checks:
        conn.execute("INSERT INTO controles (passage_id, controle, ok, valeur, seuil, detail) "
                     "VALUES (%s, %s, %s, %s, %s, %s)", (passage_id, c.name, c.ok, c.value, c.threshold, c.detail))


def notify(conn, checks, now, send):
    """Alerte au changement d'etat seulement. L'etat n'est retenu que si l'envoi a reussi."""
    known = {r["controle"]: r["ok"] for r in conn.execute("SELECT controle, ok FROM alertes_etat")}
    changed = [c for c in checks if c.ok != known.get(c.name, True)]
    if not changed:
        return None
    lines = ["Gazette : controles de qualite"]
    for c in changed:
        state = "retour a la normale" if c.ok else "FAUX"
        lines.append(f"- {c.name} ({c.label}) : {state}, valeur {c.value:.4g}, seuil {c.threshold:g}"
                     + (f" [{c.detail}]" if c.detail and not c.ok else ""))
    message = "\n".join(lines)
    if send(message):
        for c in changed:
            conn.execute("INSERT INTO alertes_etat (controle, ok, le) VALUES (%s, %s, %s) "
                         "ON CONFLICT (controle) DO UPDATE SET ok = excluded.ok, le = excluded.le",
                         (c.name, c.ok, now))
    return message
