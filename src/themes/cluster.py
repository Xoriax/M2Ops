"""Regroupement (HDBSCAN), nommage par mots-cles (c-TF-IDF) et metriques d'un run. Fonctions pures."""
import numpy as np
from sklearn.cluster import HDBSCAN
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS, TfidfVectorizer
from sklearn.metrics import silhouette_score

NOISE = -1


def cluster(vectors, params):
    """Retourne (labels, probabilites). Label -1 : bruit, l'article ne se rattache a aucun theme."""
    n = len(vectors)
    if n < max(params.get("min_cluster_size", 5), 2):
        return np.full(n, NOISE), np.zeros(n)
    model = HDBSCAN(**params, copy=True).fit(vectors)
    return model.labels_, model.probabilities_


def keywords(texts, labels, n_words, extra_stop_words=()):
    """Retourne {label: [mots]} : les mots les plus discriminants de chaque groupe, le bruit est ignore.

    c-TF-IDF : chaque groupe est concatene en un seul document, puis TF-IDF entre ces documents.
    """
    groups = sorted({int(g) for g in labels if g != NOISE})
    if not groups:
        return {}
    docs = [" ".join(t for t, g in zip(texts, labels, strict=True) if g == label) for label in groups]
    vectorizer = TfidfVectorizer(stop_words=list(ENGLISH_STOP_WORDS | set(extra_stop_words)), sublinear_tf=True,
                                 token_pattern=r"(?u)\b[^\W\d_]{2,}\b")
    scores = vectorizer.fit_transform(docs).toarray()
    vocab = vectorizer.get_feature_names_out()
    # tri stable : a score egal, l'ordre alphabetique du vocabulaire departage (resultat reproductible)
    return {label: [str(vocab[j]) for j in np.argsort(-row, kind="stable")[:n_words] if row[j] > 0]
            for label, row in zip(groups, scores, strict=True)}


def metrics(vectors, labels):
    """Nombre de themes, taille mediane, part du plus gros theme (parmi les classes), bruit, silhouette (cosinus)."""
    labels = np.asarray(labels)
    assigned = labels != NOISE
    sizes = np.bincount(labels[assigned]) if assigned.any() else np.array([], dtype=int)
    sizes = sizes[sizes > 0]
    n_themes = len(sizes)
    silhouette = None
    if 2 <= n_themes < assigned.sum():
        silhouette = round(float(silhouette_score(vectors[assigned], labels[assigned], metric="cosine")), 4)
    return {
        "n_articles": int(len(labels)),
        "n_themes": n_themes,
        "taille_mediane": float(np.median(sizes)) if n_themes else 0.0,
        "part_plus_gros": round(float(sizes.max() / sizes.sum()), 4) if n_themes else 0.0,
        "part_bruit": round(float((~assigned).mean()), 4) if len(labels) else 0.0,
        "silhouette": silhouette,
    }
