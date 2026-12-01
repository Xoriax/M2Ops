"""Compare trois approches de regroupement sur les articles des dernieres 24 h : python -m themes.comparer

KMeans (on fixe k), HDBSCAN (trouve seul le nombre de groupes, accepte le bruit), BERTopic (enchaine toute la chaine,
s'il est installe). Outil d'exploration, hors pipeline : n'ecrit rien en base hors du cache des vecteurs.
"""
import sys
from datetime import datetime, timezone

import numpy as np
from sklearn.cluster import KMeans

from collector import db
from themes.cluster import cluster, keywords, metrics
from themes.embed import Encoder, article_text, embed
from themes.pipeline import load_config, load_window


def show(name, vectors, texts, titles, labels, nommage, extra=""):
    m = metrics(vectors, labels)
    print(f"\n## {name}{extra}\n{m}")
    words = keywords(texts, labels, nommage["n_mots"], nommage["mots_vides"])
    for label in sorted(words, key=lambda g: -(labels == g).sum()):
        members = [t for t, g in zip(titles, labels, strict=True) if g == label]
        print(f"- [{len(members)}] {' / '.join(words[label][:3])} : " + " | ".join(members[:3]))


def main():
    cfg = load_config()
    with db.connect() as conn:
        db.migrate(conn)
        articles = load_window(conn, datetime.now(timezone.utc), cfg["fenetre_h"])
        vectors, _ = embed(conn, articles, cfg, Encoder(cfg["modele"]))
    texts = [article_text(a, cfg["texte"]) for a in articles]
    titles = [a["titre"] for a in articles]
    print(f"{len(articles)} articles, modele {cfg['modele']['nom']}")

    # KMeans : k choisi par la meilleure silhouette, ce qui est deja un choix a justifier
    best = max(range(5, 41, 5), key=lambda k: metrics(vectors, KMeans(k, n_init=10, random_state=0)
                                                      .fit_predict(vectors))["silhouette"])
    show("KMeans", vectors, texts, titles, KMeans(best, n_init=10, random_state=0).fit_predict(vectors), cfg["nommage"],
         f" (k = {best}, meilleure silhouette entre 5 et 40)")

    show("HDBSCAN", vectors, texts, titles, cluster(vectors, cfg["hdbscan"])[0], cfg["nommage"], f" {cfg['hdbscan']}")

    try:
        from bertopic import BERTopic
    except ImportError:
        print("\n## BERTopic\nnon installe (pip install bertopic) : ignore")
        return 0
    topics, _ = BERTopic(min_topic_size=cfg["hdbscan"]["min_cluster_size"]).fit_transform(texts, vectors)
    show("BERTopic (UMAP + HDBSCAN + c-TF-IDF)", vectors, texts, titles, np.asarray(topics), cfg["nommage"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
