import csv
import hashlib
import json
import runpy
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pytest
from sklearn.cluster import HDBSCAN

from collector.registry import SourceRegistry
from collector.storage import FileStorage
from themes import pipeline
from themes.cluster import NOISE, cluster, keywords, metrics
from themes.embed import Encoder, embed

ROOT = Path(__file__).parent.parent
NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
CFG = pipeline.load_config(ROOT / "config" / "clustering.yaml")

# dix articles : trois sujets de trois articles, et un article isole
TEN = [
    ("a1", "Senate passes budget bill after long night", "The budget bill heads to the president."),
    ("a2", "Budget bill: what the Senate vote changes", "Senators approved the budget in a late vote."),
    ("a3", "House to take up Senate budget bill", "The budget fight moves to the House."),
    ("b1", "Wildfire forces evacuations near Los Angeles", "Firefighters battle the wildfire overnight."),
    ("b2", "Winds push wildfire toward homes", "Evacuations ordered as the wildfire spreads."),
    ("b3", "Wildfire smoke blankets Los Angeles", "Air quality alerts as wildfire burns."),
    ("c1", "Browns beat Steelers in overtime", "Cleveland wins the football game in overtime."),
    ("c2", "Steelers lose to Browns, playoff hopes fade", "Football: Pittsburgh falls in overtime."),
    ("c3", "Browns quarterback stars against Steelers", "A football win for Cleveland."),
    ("z1", "Local bakery celebrates 100 years", "A family business turns one hundred."),
]
TOPICS = {"budget": 0, "wildfire": 1, "football": 2}
# regles d'evaluation sans borne : ces tests portent sur le run, pas sur les seuils (voir test_evaluation.py)
OPEN = {"seuils": {}, "derive": {"jours": 2, "seuils": {}}}


def no_alert(message):
    return True


class FakeEncoder:
    """Vecteur du sujet reconnu (ou d'une direction propre a l'article), plus un bruit deterministe."""

    def __init__(self, dim=16):
        self.dim, self.calls, self.texts = dim, 0, 0

    def encode(self, texts):
        self.calls += 1
        self.texts += len(texts)
        out = []
        for t in texts:
            seed = int(hashlib.sha256(t.encode()).hexdigest()[:8], 16)
            rng = np.random.default_rng(seed)
            topic = next((i for w, i in TOPICS.items() if w in t.lower()), 3 + seed % (self.dim - 3))
            v = np.zeros(self.dim)
            v[topic] = 1.0
            v += rng.normal(0, 0.05, self.dim)
            out.append(v / np.linalg.norm(v))
        return np.array(out, dtype=np.float32)


def articles(rows=TEN):
    return [{"id": k, "source": "A", "lien": f"https://x/{k}", "titre": t, "resume": r} for k, t, r in rows]


@pytest.fixture
def silver(conn, tmp_path):
    """Base avec une source et les dix articles propres, publies dans les dernieres 24 h."""
    registry = SourceRegistry(conn)
    registry.sync([{"name": "A", "type": "PQN", "region": "r", "feed_url": "https://x/A"}])
    passage = conn.execute("INSERT INTO passages (debut, regles_version) VALUES (%s, 'v') RETURNING id",
                           (NOW,)).fetchone()["id"]
    for i, a in enumerate(articles()):
        conn.execute("INSERT INTO articles_propres (id, source, lien, titre, resume, publie_le, recupere_le, "
                     "passage_id, traite_le) VALUES (%s, 'A', %s, %s, %s, %s, %s, %s, %s)",
                     (a["id"], a["lien"], a["titre"], a["resume"], NOW - timedelta(hours=i + 1), NOW, passage, NOW))
    return conn, FileStorage(tmp_path)


def small_cfg(**over):
    """Config du depot, avec des seuils adaptes a dix articles."""
    return CFG | {"version": "v1", "articles_min": 5, "hdbscan": {"min_cluster_size": 3, "min_samples": 2}} | over


# --- vectorisation et cache ---

def test_embed_ten_articles_then_cache_avoids_recomputing(conn):
    enc = FakeEncoder()
    vectors, computed = embed(conn, articles(), CFG, enc)
    assert vectors.shape == (10, 16) and computed == 10
    assert np.allclose(np.linalg.norm(vectors, axis=1), 1, atol=1e-5)

    again, computed = embed(conn, articles(), CFG, enc)
    assert computed == 0 and enc.calls == 1
    assert np.array_equal(again, vectors)


def test_embed_recomputes_only_the_changed_text(conn):
    enc = FakeEncoder()
    embed(conn, articles(), CFG, enc)
    changed = articles()
    changed[0]["titre"] = "Senate rejects budget bill"
    _, computed = embed(conn, changed, CFG, enc)
    assert computed == 1 and enc.texts == 11


def test_embed_cache_is_per_model_revision(conn):
    enc = FakeEncoder()
    embed(conn, articles(), CFG, enc)
    other = CFG | {"modele": CFG["modele"] | {"revision": "autre"}}
    _, computed = embed(conn, articles(), other, enc)
    assert computed == 10


# --- regroupement, nommage, metriques ---

def test_cluster_finds_the_three_topics_and_leaves_the_outlier_as_noise():
    vectors = FakeEncoder().encode([f"{t}. {r}" for _, t, r in TEN])
    labels, _ = cluster(vectors, {"min_cluster_size": 3, "min_samples": 2})
    groups = [set(labels[i:i + 3]) for i in (0, 3, 6)]
    assert all(len(g) == 1 and NOISE not in g for g in groups)
    assert len({g.pop() for g in groups}) == 3
    assert labels[9] == NOISE


def test_cluster_with_too_few_articles_is_all_noise():
    labels, probas = cluster(np.eye(3, dtype=np.float32), {"min_cluster_size": 5})
    assert list(labels) == [NOISE] * 3 and not probas.any()


def test_keywords_name_each_group_with_its_discriminant_words():
    texts = [f"{t}. {r}" for _, t, r in TEN]
    labels = np.array([0, 0, 0, 1, 1, 1, 2, 2, 2, NOISE])
    words = keywords(texts, labels, 3, CFG["nommage"]["mots_vides"])
    assert words[0][0] == "budget" and words[1][0] == "wildfire" and "football" in words[2]
    assert "bakery" not in sum(words.values(), [])


def test_metrics():
    vectors = FakeEncoder().encode([f"{t}. {r}" for _, t, r in TEN])
    labels = np.array([0, 0, 0, 1, 1, 1, 2, 2, 2, NOISE])
    m = metrics(vectors, labels)
    assert m["n_themes"] == 3 and m["taille_mediane"] == 3 and m["part_bruit"] == 0.1
    assert m["silhouette"] > 0.8
    assert metrics(vectors, np.full(10, NOISE))["silhouette"] is None


def test_repo_config_is_valid():
    HDBSCAN(**CFG["hdbscan"])
    assert len(CFG["modele"]["revision"]) == 40 and CFG["nommage"]["n_mots_nom"] <= CFG["nommage"]["n_mots"]


# --- run complet et tracage ---

def test_run_stores_themes_and_traces_data_params_metrics_artifacts(silver):
    conn, store = silver
    run = pipeline.run(conn, store, small_cfg(), NOW, FakeEncoder(), OPEN, send=no_alert)

    assert run["statut"] == "ok" and run["n_articles"] == 10 and run["fin"] is not None
    assert run["modele_revision"] == CFG["modele"]["revision"] and run["params"]["config_version"] == CFG["hash"]
    assert len(run["entree_hash"]) == 64
    assert run["metriques"]["n_themes"] == 3 and run["metriques"]["part_bruit"] == 0.1
    assert run["metriques"]["embeddings_calcules"] == 10

    current = conn.execute("SELECT * FROM themes_courants ORDER BY rang").fetchall()
    assert [t["taille"] for t in current] == [3, 3, 3] and {t["run_id"] for t in current} == {run["id"]}
    assigned = conn.execute("SELECT article_id FROM articles_themes WHERE run_id = %s", (run["id"],)).fetchall()
    assert len(assigned) == 9 and "z1" not in {r["article_id"] for r in assigned}

    folder = Path(run["artefacts"])
    assert len(json.loads((folder / "themes.json").read_text(encoding="utf-8"))) == 3
    rows = list(csv.DictReader((folder / "affectations.csv").open(encoding="utf-8")))
    assert len(rows) == 10 and next(r for r in rows if r["article_id"] == "z1")["theme_rang"] == ""


def test_second_run_on_same_data_reuses_cache_and_gives_same_result(silver):
    conn, store = silver
    first = pipeline.run(conn, store, small_cfg(), NOW, FakeEncoder(), OPEN, send=no_alert)
    enc = FakeEncoder()
    second = pipeline.run(conn, store, small_cfg(), NOW, enc, OPEN, send=no_alert, skip_unchanged=False)
    # aucun article revectorise : seules les descriptions des rubriques passent par le modele
    assert enc.texts == len(CFG["rubriques"]["liste"]) and second["entree_hash"] == first["entree_hash"]
    assert {k: v for k, v in second["metriques"].items() if k != "embeddings_calcules"} == \
           {k: v for k, v in first["metriques"].items() if k != "embeddings_calcules"}
    # les themes courants sont ceux du dernier run
    assert {t["run_id"] for t in conn.execute("SELECT run_id FROM themes_courants")} == {second["id"]}


def test_window_excludes_articles_older_than_24h(silver):
    conn, store = silver
    run = pipeline.run(conn, store, small_cfg(), NOW + timedelta(hours=17), FakeEncoder(), OPEN, send=no_alert)
    assert run["n_articles"] == 6  # publies de NOW-1h a NOW-10h : fenetre ]NOW-7h, NOW+17h], les 6 plus recents


def test_too_few_articles_is_traced_as_skipped(silver):
    conn, store = silver
    run = pipeline.run(conn, store, small_cfg(articles_min=50), NOW, FakeEncoder(), OPEN, send=no_alert)
    assert run["statut"] == "saute" and run["metriques"] == {"n_articles": 10}
    assert not conn.execute("SELECT * FROM themes").fetchall()


def test_failed_run_is_traced_and_keeps_previous_themes(silver):
    conn, store = silver
    ok = pipeline.run(conn, store, small_cfg(), NOW, FakeEncoder(), OPEN, send=no_alert)

    class Broken:
        def encode(self, texts):
            raise RuntimeError("modele absent")

    conn.execute("DELETE FROM embeddings")
    with pytest.raises(RuntimeError):
        pipeline.run(conn, store, small_cfg(), NOW, Broken(), OPEN, send=no_alert, skip_unchanged=False)
    failed = conn.execute("SELECT * FROM runs ORDER BY id DESC LIMIT 1").fetchone()
    assert failed["statut"] == "echec" and "modele absent" in failed["erreur"]
    assert {t["run_id"] for t in conn.execute("SELECT run_id FROM themes_courants")} == {ok["id"]}


# --- run arrete de l'exterieur (memoire, delai, redemarrage) ---

class Killed:
    """Arret brutal pendant le calcul : BaseException echappe au except du run, qui reste en_cours."""

    def encode(self, texts):
        raise KeyboardInterrupt


def kill_one_run(conn, store, send):
    conn.execute("DELETE FROM embeddings")  # sans cache, le run doit passer par le modele
    with pytest.raises(KeyboardInterrupt):
        pipeline.run(conn, store, small_cfg(), NOW, Killed(), OPEN, send=send)


def statuses(conn):
    return [r["statut"] for r in conn.execute("SELECT statut FROM runs ORDER BY id")]


def test_next_run_closes_the_interrupted_one_and_alerts_once(silver):
    conn, store = silver
    sent = []
    kill_one_run(conn, store, sent.append)
    assert statuses(conn) == ["en_cours"] and not sent

    pipeline.run(conn, store, small_cfg(), NOW, FakeEncoder(), OPEN, send=sent.append)
    # meme entree : sans skip_unchanged=False, ce second run serait ignore (garde-fou du TD 6)
    pipeline.run(conn, store, small_cfg(), NOW, FakeEncoder(), OPEN, send=sent.append, skip_unchanged=False)

    first = conn.execute("SELECT * FROM runs ORDER BY id LIMIT 1").fetchone()
    assert statuses(conn) == ["echec", "ok", "ok"]
    assert first["fin"] is not None and "interrompu" in first["erreur"]
    assert len(sent) == 1 and f"run {first['id']}" in sent[0]


def test_interrupted_run_is_alerted_even_if_the_next_one_is_killed_too(silver):
    conn, store = silver
    sent = []
    kill_one_run(conn, store, sent.append)
    kill_one_run(conn, store, sent.append)  # l'alerte part avant le calcul, qui est arrete a son tour
    assert statuses(conn) == ["echec", "en_cours"] and len(sent) == 1


def test_themes_event_may_use_more_than_the_cronicle_default_memory():
    events = {e["id"]: e for e in runpy.run_path(str(ROOT / "infra" / "cronicle" / "bootstrap_event.py"))["EVENTS"]}
    # Cronicle arrete par defaut un job au-dela de 1 Gio (job_memory_max) : trop peu pour charger torch et le modele
    assert events["gazettethemes"]["memory_limit"] == 3 * 1024**3
    assert [i for i, e in events.items() if "memory_limit" in e] == ["gazettethemes"]


# --- vrai modele (present dans l'image Docker ; ignore ailleurs s'il n'est pas deja telecharge) ---

def test_real_model_on_ten_articles(conn):
    pytest.importorskip("sentence_transformers")
    from sentence_transformers import SentenceTransformer
    try:
        SentenceTransformer(CFG["modele"]["nom"], revision=CFG["modele"]["revision"], local_files_only=True)
    except Exception:
        pytest.skip("modele d'embedding absent du cache local")
    vectors, computed = embed(conn, articles(), CFG, Encoder(CFG["modele"]))
    assert vectors.shape == (10, 384) and computed == 10
    sim = vectors @ vectors.T
    # deux articles du meme sujet sont plus proches que deux articles de sujets differents
    assert sim[0, 1] > sim[0, 3] and sim[3, 4] > sim[3, 6] and sim[6, 7] > sim[6, 0]
