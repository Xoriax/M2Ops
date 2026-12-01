"""Relecture humaine d'un echantillon : python -m themes.relecture --par <qui> [--run N] [--n 10]

Tire n articles classes du run (par defaut le dernier run dont les themes sont en vigueur), montre chacun avec son
theme, et enregistre la reponse (bien place : o/n) dans la table relectures. Le tirage depend du numero de run :
le relancer montre le meme echantillon. --bilan affiche le resultat des relectures d'un run.
"""
import argparse
import random
import sys

from collector import db


def sample(conn, run_id, n):
    rows = conn.execute(
        "SELECT at.article_id, at.theme_id, t.rang, t.nom, t.mots_cles, a.titre, a.source "
        "FROM articles_themes at JOIN themes t ON t.id = at.theme_id JOIN articles_propres a ON a.id = at.article_id "
        "WHERE at.run_id = %s ORDER BY at.article_id", (run_id,)).fetchall()
    return random.Random(run_id).sample(rows, min(n, len(rows)))


def review(conn, run_id, rows, by, ask):
    """ask(ligne) -> True/False/None (None : passer). Retourne le nombre de reponses enregistrees."""
    done = 0
    for r in rows:
        answer = ask(r)
        if answer is None:
            continue
        conn.execute("INSERT INTO relectures (run_id, article_id, theme_id, bien_place, relu_par) "
                     "VALUES (%s, %s, %s, %s, %s) ON CONFLICT (run_id, article_id) DO UPDATE "
                     "SET bien_place = EXCLUDED.bien_place, relu_par = EXCLUDED.relu_par, relu_le = now()",
                     (run_id, r["article_id"], r["theme_id"], answer, by))
        done += 1
    return done


def balance(conn, run_id):
    return conn.execute("SELECT count(*) AS relus, count(*) FILTER (WHERE bien_place) AS bien_places, "
                        "string_agg(DISTINCT relu_par, ', ') AS par FROM relectures WHERE run_id = %s",
                        (run_id,)).fetchone()


def ask_terminal(r):
    print(f"\nTheme {r['rang']} : {r['nom']}  ({', '.join(r['mots_cles'])})\n  Article : {r['titre']} ({r['source']})")
    while True:
        a = input("  Bien place ? [o/n, s pour passer] ").strip().lower()
        if a in ("o", "n", "s"):
            return None if a == "s" else a == "o"


def main(argv=None):
    parser = argparse.ArgumentParser(description="Relecture humaine d'un echantillon de themes")
    parser.add_argument("--par", required=True, help="qui relit")
    parser.add_argument("--run", type=int, help="run a relire (defaut : celui des themes en vigueur)")
    parser.add_argument("--n", type=int, default=10)
    parser.add_argument("--bilan", action="store_true", help="affiche le resultat sans relire")
    args = parser.parse_args(argv)
    with db.connect() as conn:
        db.migrate(conn)
        run_id = args.run or (conn.execute("SELECT max(run_id) AS r FROM themes_courants").fetchone()["r"])
        if run_id is None:
            print("aucun theme en vigueur", file=sys.stderr)
            return 1
        if not args.bilan:
            print(f"Relecture du run {run_id}, {args.n} articles")
            review(conn, run_id, sample(conn, run_id, args.n), args.par, ask_terminal)
        b = balance(conn, run_id)
        print(f"\nRun {run_id} : {b['bien_places']}/{b['relus']} articles bien places (relu par {b['par']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
