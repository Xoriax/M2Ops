"""Rapport de qualite du jour (markdown) et metriques (format Prometheus)."""
from collections import Counter, defaultdict
from datetime import timedelta
from zoneinfo import ZoneInfo

PARIS = ZoneInfo("Europe/Paris")


def _table(headers, rows):
    def line(cells):
        return "| " + " | ".join(str(c).replace("|", "/").replace("\n", " ") for c in cells) + " |"
    return [line(headers), line(["---"] * len(headers)), *(line(r) for r in rows)]


def _pct(part, total):
    return f"{part / total:.0%}" if total else "-"


def load(conn, start, end):
    """Items collectes dans [start, end[ : (gardes par source, rejets)."""
    kept = Counter({r["source"]: r["n"] for r in conn.execute(
        "SELECT source, count(*) AS n FROM articles_propres WHERE recupere_le >= %s AND recupere_le < %s GROUP BY 1",
        (start, end))})
    rejected = conn.execute(
        "SELECT source, titre, regle, detail FROM rejets WHERE recupere_le >= %s AND recupere_le < %s "
        "ORDER BY regle, recupere_le DESC, id", (start, end)).fetchall()
    return kept, rejected


def _all_rules(rule_ids, counts):
    """(regle, rejets) pour chaque regle, zeros compris, les plus bloquantes d'abord."""
    return sorted(((r, counts[r]) for r in set(rule_ids) | set(counts)), key=lambda x: (-x[1], x[0]))


def build(conn, passage, checks, now, rule_ids):
    """Retourne (jour, markdown). Le jour est celui de Paris."""
    local = now.astimezone(PARIS)
    start = local.replace(hour=0, minute=0, second=0, microsecond=0)
    kept, rejected = load(conn, start, start + timedelta(days=1))
    n_kept, n_rej = sum(kept.values()), len(rejected)
    total = n_kept + n_rej
    by_rule = Counter(r["regle"] for r in rejected)
    by_source = Counter(r["source"] for r in rejected)
    rule_sources = defaultdict(Counter)
    examples = defaultdict(list)
    for r in rejected:
        rule_sources[r["regle"]][r["source"]] += 1
        if len(examples[r["regle"]]) < 3:
            examples[r["regle"]].append(f"{r['titre']} ({r['source']}, {r['detail']})")
    day = local.strftime("%Y-%m-%d")

    out = [f"# Qualité du {day}", "",
           f"Mis à jour à {local:%H:%M} (Paris), passage {passage['id']}, règles `{passage['regles_version']}`.", "",
           "## Dernier passage" + (" (rejoué sur tout le bronze)" if passage["rejoue"] else ""), "",
           *_table(["Entrés", "Gardés", "Rejetés"], [[passage["entres"], passage["gardes"], passage["rejetes"]]]), ""]
    last = conn.execute("SELECT regle, source, count(*) AS n FROM rejets WHERE passage_id = %s "
                        "GROUP BY 1, 2 ORDER BY 1, 2", (passage["id"],)).fetchall()
    if last:
        out += [*_table(["Règle", "Source", "Rejets"], [[r["regle"], r["source"], r["n"]] for r in last]), ""]
    out += ["## Cumul du jour (items collectés aujourd'hui)", "",
            f"{total} entrés, {n_kept} gardés, {n_rej} rejetés ({_pct(n_rej, total)}).", "",
            "### Par source", "",
            *_table(["Source", "Entrés", "Gardés", "Rejetés", "Taux de rejet"],
                    [[s, kept[s] + by_source[s], kept[s], by_source[s], _pct(by_source[s], kept[s] + by_source[s])]
                     for s in sorted(set(kept) | set(by_source))]), "",
            "### Par règle", "",
            *_table(["Règle", "Rejets", "Part des entrés", "Part des rejets", "Sources"],
                    [[rule, n, _pct(n, total), _pct(n, n_rej),
                      ", ".join(f"{s} {k}" for s, k in rule_sources[rule].most_common()) or "-"]
                     for rule, n in _all_rules(rule_ids, by_rule)]), "",
            "### Les cinq rejets les plus fréquents (règle et source)", "",
            *_table(["Règle", "Source", "Rejets"],
                    [[rule, src, n] for (rule, src), n in
                     Counter((r["regle"], r["source"]) for r in rejected).most_common(5)]), "",
            "### Exemples par règle (pour repérer une règle trop gourmande)", ""]
    for rule in sorted(examples):
        out += [f"- `{rule}`", *(f"  - {e}" for e in examples[rule])]
    out += ["", "## Contrôles", "",
            *_table(["Contrôle", "Fait vérifié", "État", "Valeur", "Seuil", "Détail"],
                    [[c.name, c.label, "ok" if c.ok else "**FAUX**", f"{c.value:.4g}", f"{c.threshold:g}", c.detail]
                     for c in checks]), ""]
    return day, "\n".join(out)


def _label(value):
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")


def metrics(conn, passage, checks, window_h, now, rule_ids):
    """Metriques Prometheus. Les items portent sur les dernieres window_h heures."""
    kept, rejected = load(conn, now - timedelta(hours=window_h), now + timedelta(minutes=1))
    out = []

    def gauge(name, doc, samples):
        out.extend([f"# HELP {name} {doc}", f"# TYPE {name} gauge"])
        for labels, value in samples:
            text = ",".join(f'{k}="{_label(v)}"' for k, v in labels.items())
            out.append(f"{name}{{{text}}} {value}" if text else f"{name} {value}")

    by_source = Counter(r["source"] for r in rejected)
    gauge("gazette_qualite_passage_timestamp_seconds", "Date du dernier passage.", [({}, int(now.timestamp()))])
    gauge("gazette_qualite_passage_items", "Items du dernier passage.",
          [({"etat": k}, passage[k]) for k in ("entres", "gardes", "rejetes")])
    gauge("gazette_qualite_items", f"Items collectes sur {window_h} h, par source et etat.",
          [({"source": s, "etat": e}, c[s]) for s in sorted(set(kept) | set(by_source))
           for e, c in (("garde", kept), ("rejete", by_source))])
    gauge("gazette_qualite_rejets", f"Rejets sur {window_h} h, par regle et source.",
          [({"regle": r, "source": s}, n)
           for (r, s), n in sorted(Counter((x["regle"], x["source"]) for x in rejected).items())])
    # metrique a part : ajouter des zeros par source dans la precedente donnerait une serie par couple
    gauge("gazette_qualite_rejets_par_regle", f"Rejets sur {window_h} h, pour chaque regle, zeros compris.",
          [({"regle": r}, n) for r, n in sorted(_all_rules(rule_ids, Counter(x["regle"] for x in rejected)))])
    gauge("gazette_qualite_controle_ok", "1 si le fait est vrai.", [({"controle": c.name}, int(c.ok)) for c in checks])
    gauge("gazette_qualite_controle_valeur", "Valeur mesuree.", [({"controle": c.name}, c.value) for c in checks])
    return "\n".join(out) + "\n"
