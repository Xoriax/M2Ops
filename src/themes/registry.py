"""Registre des versions du modele de themes (tables versions_modele et promotions).

  python -m themes.registry etat
  python -m themes.registry promouvoir v2 --par <qui> --raison "..." [--relancer]
  python -m themes.registry retour-arriere --par <qui> --raison "..." [--relancer]

--relancer lance un run de themes tout de suite avec la version mise en service (sinon : au prochain passage).
"""
import argparse
import sys

from psycopg.types.json import Jsonb

from collector import db

PARAM_KEYS = ("fenetre_h", "articles_min", "texte", "hdbscan", "nommage", "rubriques")  # rubriques : depuis v2


class RegistryError(Exception):
    pass


def find(conn, config_hash):
    return conn.execute("SELECT * FROM versions_modele WHERE config_hash = %s", (config_hash,)).fetchone()


def production(conn):
    return conn.execute("SELECT * FROM versions_modele WHERE statut = 'production'").fetchone()


def as_config(row):
    """Ligne du registre vers la configuration utilisee par le pipeline."""
    return {**row["params"], "version": row["version"], "hash": row["config_hash"]}


def production_config(conn):
    row = production(conn)
    return as_config(row) if row else None


def register(conn, cfg, code_version):
    """Enregistre une configuration candidate. Retourne son nom de version (v1, v2...)."""
    with conn.transaction():
        conn.execute("LOCK TABLE versions_modele IN EXCLUSIVE MODE")
        n = conn.execute("SELECT count(*) AS n FROM versions_modele").fetchone()["n"]
        version = f"v{n + 1}"
        conn.execute(
            "INSERT INTO versions_modele (version, config_hash, modele, modele_revision, params, code_version, statut) "
            "VALUES (%s, %s, %s, %s, %s, %s, 'candidat')",
            (version, cfg["hash"], cfg["modele"]["nom"], cfg["modele"]["revision"],
             Jsonb({k: cfg[k] for k in ("modele", *PARAM_KEYS) if k in cfg}), code_version))
    return version


def set_status(conn, version, status, run_id=None):
    conn.execute("UPDATE versions_modele SET statut = %s, run_id = coalesce(%s, run_id) WHERE version = %s",
                 (status, run_id, version))


def promote(conn, version, by, reason, action="promotion", run_id=None):
    """Met une version en service, archive la precedente, trace le changement. Retourne l'ancienne version."""
    with conn.transaction():
        target = conn.execute("SELECT statut FROM versions_modele WHERE version = %s FOR UPDATE",
                              (version,)).fetchone()
        if target is None:
            raise RegistryError(f"version inconnue : {version}")
        current = production(conn)
        if current and current["version"] == version:
            raise RegistryError(f"{version} est deja en production")
        if current:
            set_status(conn, current["version"], "archivee")
        conn.execute("UPDATE versions_modele SET statut = 'production', promue_le = now(), par_qui = %s, "
                     "run_id = coalesce(%s, run_id) WHERE version = %s", (by, run_id, version))
        conn.execute("INSERT INTO promotions (action, de, vers, par_qui, raison) VALUES (%s, %s, %s, %s, %s)",
                     (action, current["version"] if current else None, version, by, reason))
    return current["version"] if current else None


def rollback(conn, by, reason):
    """Remet en service la version qui tournait avant la version actuelle. Retourne (de, vers)."""
    current = production(conn)
    if current is None:
        raise RegistryError("aucune version en production")
    last = conn.execute("SELECT de FROM promotions WHERE vers = %s ORDER BY id DESC LIMIT 1",
                        (current["version"],)).fetchone()
    if last is None or last["de"] is None:
        raise RegistryError(f"{current['version']} n'a pas de version precedente")
    promote(conn, last["de"], by, reason, action="retour_arriere")
    return current["version"], last["de"]


def state(conn):
    versions = conn.execute("SELECT version, statut, config_hash, params->'hdbscan' AS hdbscan, code_version, "
                            "run_id, promue_le, par_qui FROM versions_modele ORDER BY cree_le, version").fetchall()
    journal = conn.execute("SELECT * FROM promotions ORDER BY id DESC LIMIT 10").fetchall()
    out = ["Versions :"]
    out += [f"  {v['version']:>4}  {v['statut']:<10} {v['config_hash']}  hdbscan={v['hdbscan']}  "
            f"code={v['code_version']}  run={v['run_id']}  par={v['par_qui']}" for v in versions]
    out.append("Journal (10 derniers) :")
    out += [f"  {p['le']:%Y-%m-%d %H:%M}  {p['action']:<14} {p['de'] or '-'} -> {p['vers']}  "
            f"par {p['par_qui']} : {p['raison']}" for p in journal]
    return "\n".join(out)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Registre des versions du modele de themes")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("etat")
    for name in ("promouvoir", "retour-arriere"):
        p = sub.add_parser(name)
        if name == "promouvoir":
            p.add_argument("version")
        p.add_argument("--par", required=True, help="qui decide (trace dans le journal)")
        p.add_argument("--raison", required=True)
        p.add_argument("--relancer", action="store_true", help="lance un run tout de suite")
    args = parser.parse_args(argv)

    with db.connect() as conn:
        db.migrate(conn)
        try:
            if args.cmd == "promouvoir":
                old = promote(conn, args.version, args.par, args.raison)
                print(f"[registre] promotion : {old} -> {args.version}")
            elif args.cmd == "retour-arriere":
                old, new = rollback(conn, args.par, args.raison)
                print(f"[registre] retour arriere : {old} -> {new}")
        except RegistryError as exc:
            print(f"[registre] refuse : {exc}", file=sys.stderr)
            return 1
        print(state(conn))
    if getattr(args, "relancer", False):
        from themes import pipeline
        return pipeline.main([])
    return 0


if __name__ == "__main__":
    sys.exit(main())
