"""Vecteurs des articles (titre + resume), mis en cache dans la table embeddings."""
import hashlib

import numpy as np


def article_text(article, template):
    return template.format(titre=article["titre"], resume=article["resume"]).strip()


def text_hash(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class Encoder:
    """Modele sentence-transformers, charge au premier appel (quelques secondes sur CPU)."""

    def __init__(self, model_cfg):
        self.name, self.revision, self.batch = model_cfg["nom"], model_cfg["revision"], model_cfg.get("lot", 64)
        self._model = None

    def encode(self, texts):
        if self._model is None:
            from sentence_transformers import SentenceTransformer
            self._model = SentenceTransformer(self.name, revision=self.revision, device="cpu")
        return self._model.encode(list(texts), batch_size=self.batch, normalize_embeddings=True,
                                  convert_to_numpy=True, show_progress_bar=False)


def embed(conn, articles, cfg, encoder):
    """Retourne (matrice n x d dans l'ordre des articles, nombre de vecteurs calcules).

    Un vecteur est recalcule seulement s'il manque pour ce modele et cette revision, ou si le texte a change.
    """
    name, revision = cfg["modele"]["nom"], cfg["modele"]["revision"]
    texts = {a["id"]: article_text(a, cfg["texte"]) for a in articles}
    hashes = {k: text_hash(t) for k, t in texts.items()}
    cached = {r["article_id"]: r for r in conn.execute(
        "SELECT article_id, texte_hash, vecteur FROM embeddings "
        "WHERE modele = %s AND modele_revision = %s AND article_id = ANY(%s)", (name, revision, list(texts)))}
    vectors = {k: np.asarray(r["vecteur"], dtype=np.float32)
               for k, r in cached.items() if r["texte_hash"] == hashes[k]}
    missing = [k for k in texts if k not in vectors]
    if missing:
        computed = np.asarray(encoder.encode([texts[k] for k in missing]), dtype=np.float32)
        with conn.transaction(), conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO embeddings (article_id, modele, modele_revision, texte_hash, vecteur) "
                "VALUES (%s, %s, %s, %s, %s) ON CONFLICT (article_id, modele, modele_revision) DO UPDATE "
                "SET texte_hash = EXCLUDED.texte_hash, vecteur = EXCLUDED.vecteur, calcule_le = now()",
                [(k, name, revision, hashes[k], v.tolist()) for k, v in zip(missing, computed, strict=True)])
        vectors.update(zip(missing, computed, strict=True))
    if not articles:
        return np.empty((0, 0), dtype=np.float32), 0
    return np.vstack([vectors[a["id"]] for a in articles]), len(missing)
