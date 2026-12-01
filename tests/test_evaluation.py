from datetime import date, timedelta

import pytest
from psycopg.types.json import Jsonb

import test_themes
from test_themes import CFG, NOW, OPEN, ROOT, FakeEncoder, articles, no_alert
from themes import evaluate, pipeline, registry, relecture
from themes.embed import embed

silver = test_themes.silver  # meme base de dix articles que test_themes.py
RULES = evaluate.load_rules(ROOT / "config" / "evaluation.yaml")
GOOD = {"n_articles": 300, "n_themes": 12, "taille_mediane": 9.0, "part_plus_gros": 0.15, "part_bruit": 0.55,
        "silhouette": 0.2}
TODAY = date(2026, 12, 1)
# trois rubriques que FakeEncoder sait reconnaitre (budget, wildfire, football)
SECTIONS = {"rubriques": {"prefixe": "News about ",
                          "liste": {"politique": "budget", "nature": "wildfire", "sport": "football"}}}


def cfg(**hdbscan):
    """Configuration de test, avec son empreinte recalculee (comme le ferait load_config)."""
    c = CFG | {"articles_min": 5, "hdbscan": {"min_cluster_size": 3, "min_samples": 2} | hdbscan}
    return c | {"hash": pipeline.config_hash(c)}


def strict():
    return {"seuils": {"n_themes": {"min": 10}}, "derive": {"jours": 2, "seuils": {}}}


def deploy(conn, store, c, rules=OPEN, now=NOW, sent=None):
    send = sent.append if sent is not None else no_alert
    return pipeline.deploy(conn, store, c, now, rules, make_encoder=lambda m: FakeEncoder(), send=send)


def run_production(conn, store, rules=OPEN, now=NOW, **kw):
    return pipeline.run(conn, store, registry.production_config(conn), now, FakeEncoder(), rules, send=no_alert, **kw)


# --- seuils et derive (fonctions pures) ---

def test_good_metrics_are_accepted_with_repo_rules():
    assert evaluate.judge(GOOD, RULES, {}, TODAY) == ("accepte", {"seuils": [], "derive": []})


@pytest.mark.parametrize("change, metric", [
    ({"part_plus_gros": 0.5}, "part_plus_gros"),  # un theme geant
    ({"part_bruit": 0.85}, "part_bruit"),
    ({"silhouette": None}, "silhouette"),        # moins de deux themes : pas de silhouette
    ({"n_themes": 2}, "n_themes"),
    ({"n_themes": 60}, "n_themes"),
])
def test_a_single_broken_threshold_rejects_the_run(change, metric):
    verdict, detail = evaluate.judge(GOOD | change, RULES, {}, TODAY)
    assert verdict == "recale" and [b["metrique"] for b in detail["seuils"]] == [metric]


def test_drift_needs_the_threshold_broken_on_consecutive_days():
    noisy = GOOD | {"part_bruit": 0.7}
    yesterday = TODAY - timedelta(days=1)
    assert evaluate.judge(noisy, RULES, {yesterday: noisy}, TODAY)[0] == "revue"
    assert evaluate.judge(noisy, RULES, {yesterday: GOOD}, TODAY)[0] == "accepte"
    assert evaluate.judge(noisy, RULES, {}, TODAY)[0] == "accepte"  # hier sans run : pas deux jours de suite
    two_days_ago = TODAY - timedelta(days=2)
    assert evaluate.judge(noisy, RULES, {two_days_ago: noisy}, TODAY)[0] == "accepte"


# --- evaluation dans le pipeline ---

def test_rejected_run_is_traced_but_leaves_current_themes_untouched(silver):
    conn, store = silver
    ok = pipeline.run(conn, store, cfg(), NOW, FakeEncoder(), OPEN, send=no_alert)
    sent = []
    bad = pipeline.run(conn, store, cfg(), NOW, FakeEncoder(), strict(), send=sent.append, skip_unchanged=False)

    assert bad["statut"] == "ok" and bad["verdict"] == "recale"
    assert bad["evaluation"]["seuils"] == [{"metrique": "n_themes", "valeur": 3, "min": 10}]
    assert not conn.execute("SELECT * FROM themes WHERE run_id = %s", (bad["id"],)).fetchall()
    assert {t["run_id"] for t in conn.execute("SELECT run_id FROM themes_courants")} == {ok["id"]}
    assert (store.root / "runs" / str(bad["id"]) / "themes.json").exists()  # artefacts gardes pour comprendre
    assert len(sent) == 1 and "recale" in sent[0]


def test_drift_gives_review_verdict_and_themes_still_go_live(silver):
    conn, store = silver
    yesterday = NOW - timedelta(days=1)
    conn.execute("INSERT INTO runs (debut, statut, fenetre_debut, fenetre_fin, n_articles, entree_hash, modele, "
                 "modele_revision, params, code_version, metriques, verdict) "
                 "VALUES (%s, 'ok', %s, %s, 10, 'x', 'm', 'r', '{}', 't', %s, 'accepte')",
                 (yesterday, yesterday, yesterday, Jsonb({"part_bruit": 0.3})))
    rules = {"seuils": {}, "derive": {"jours": 2, "seuils": {"part_bruit": {"max": 0.05}}}}
    sent = []
    run = pipeline.run(conn, store, cfg(), NOW, FakeEncoder(), rules, send=sent.append)

    assert run["verdict"] == "revue" and run["evaluation"]["derive"][0]["metrique"] == "part_bruit"
    assert {t["run_id"] for t in conn.execute("SELECT run_id FROM themes_courants")} == {run["id"]}
    assert "derive" in sent[0]


def test_same_input_and_version_is_not_run_twice(silver):
    conn, store = silver
    pipeline.run(conn, store, cfg() | {"version": "v1"}, NOW, FakeEncoder(), OPEN, send=no_alert)
    again = pipeline.run(conn, store, cfg() | {"version": "v1"}, NOW, FakeEncoder(), OPEN, send=no_alert)
    assert again is None and conn.execute("SELECT count(*) AS n FROM runs").fetchone()["n"] == 1


# --- registre : deploiement, promotion, retour arriere ---

def test_first_config_becomes_production_and_pipeline_reads_it(silver):
    conn, store = silver
    deploy(conn, store, cfg())
    prod = registry.production(conn)
    assert prod["version"] == "v1" and prod["par_qui"] == "init"
    run = run_production(conn, store)
    assert run["version"] == "v1" and run["params"]["hdbscan"] == cfg()["hdbscan"]


def test_new_config_is_evaluated_promoted_then_rolled_back_and_forward(silver):
    conn, store = silver
    v1, v2 = cfg(), cfg(min_samples=1)
    deploy(conn, store, v1)
    evaluation = deploy(conn, store, v2)

    assert evaluation["version"] == "v2" and evaluation["verdict"] == "accepte"
    prod = registry.production(conn)
    assert prod["version"] == "v2" and prod["run_id"] == evaluation["id"]
    assert prod["par_qui"] == f"deploiement:{pipeline.CODE_VERSION}"
    assert conn.execute("SELECT statut FROM versions_modele WHERE version = 'v1'").fetchone()["statut"] == "archivee"
    assert deploy(conn, store, v2) is None  # deja connue : rien a refaire
    assert run_production(conn, store) is None  # le run d'evaluation a deja tout fait pour cette entree

    assert registry.rollback(conn, "equipe", "test du retour arriere") == ("v2", "v1")
    assert registry.production_config(conn)["hdbscan"] == v1["hdbscan"]
    assert deploy(conn, store, v2) is None  # le fichier dit toujours v2, mais il n'est pas re-promu
    assert run_production(conn, store)["version"] == "v1"

    registry.promote(conn, "v2", "equipe", "retour a la version actuelle")
    assert run_production(conn, store)["version"] == "v2"
    journal = conn.execute("SELECT action, de, vers, par_qui FROM promotions ORDER BY id").fetchall()
    assert [(j["action"], j["de"], j["vers"]) for j in journal] == [
        ("init", None, "v1"), ("promotion", "v1", "v2"), ("retour_arriere", "v2", "v1"), ("promotion", "v1", "v2")]


def test_rejected_candidate_does_not_replace_production(silver):
    conn, store = silver
    deploy(conn, store, cfg())
    sent = []
    evaluation = deploy(conn, store, cfg(min_samples=1), rules=strict(), sent=sent)
    assert evaluation["verdict"] == "recale"
    assert registry.production(conn)["version"] == "v1"
    assert conn.execute("SELECT statut FROM versions_modele WHERE version = 'v2'").fetchone()["statut"] == "recalee"
    assert any("v2" in m and "recalee" in m for m in sent)


def test_rollback_without_previous_version_is_refused(silver):
    conn, store = silver
    deploy(conn, store, cfg())
    with pytest.raises(registry.RegistryError):
        registry.rollback(conn, "equipe", "rien avant v1")
    with pytest.raises(registry.RegistryError):
        registry.promote(conn, "v1", "equipe", "deja en production")


# --- snapshot et verification de la CI ---

def test_snapshot_roundtrip_and_ci_check(silver, tmp_path, monkeypatch):
    conn, _ = silver
    monkeypatch.setattr("themes.embed.Encoder", lambda model: FakeEncoder())  # rubriques : pas le vrai modele
    embed(conn, articles(), CFG, FakeEncoder())  # vecteurs en cache : l'export ne recalcule rien
    path = tmp_path / "snapshot.jsonl.gz"
    assert evaluate.export(conn, CFG, date(2026, 12, 1), path) == 10

    head, themes, metrics, verdict, _ = evaluate.check_candidate(cfg() | SECTIONS, OPEN, path)
    assert head["n"] == 10 and metrics["n_themes"] == 3 and verdict == "accepte"
    assert sorted(t["rubrique"] for t in themes) == ["nature", "politique", "sport"]
    # la configuration du depot (min_cluster_size 5) ne trouve aucun theme sur 10 articles : la CI echoue
    assert evaluate.main(["verifier", "--snapshot", str(path)]) == 1


# --- rubriques ---

def test_every_article_gets_a_section_and_each_theme_its_majority_section(silver):
    conn, store = silver
    run = pipeline.run(conn, store, cfg() | SECTIONS, NOW, FakeEncoder(), OPEN, send=no_alert)

    assert run["metriques"]["rubriques"]["politique"] == 3 and sum(run["metriques"]["rubriques"].values()) == 10
    themes = {t["nom"].split(" / ")[0]: t["rubrique"] for t in conn.execute("SELECT * FROM themes_courants")}
    assert themes["budget"] == "politique" and themes["wildfire"] == "nature"
    current = {a["id"]: a for a in conn.execute("SELECT * FROM articles_courants")}
    assert len(current) == 10 and current["z1"]["theme_id"] is None and current["z1"]["rubrique"]  # bruit compris
    assert current["c1"]["rubrique"] == "sport" and current["c1"]["theme_id"] is not None


def test_version_without_sections_still_runs(silver):
    conn, store = silver
    v1 = {k: v for k, v in cfg().items() if k != "rubriques"}  # comme v1 dans le registre (avant les rubriques)
    run = pipeline.run(conn, store, v1, NOW, FakeEncoder(), OPEN, send=no_alert)
    assert run["verdict"] == "accepte" and "rubriques" not in run["metriques"] and "rubriques" not in run["params"]
    assert {t["rubrique"] for t in conn.execute("SELECT rubrique FROM themes_courants")} == {None}
    assert not conn.execute("SELECT * FROM articles_rubriques").fetchall()


def test_repo_sections_are_valid():
    sections = CFG["rubriques"]["liste"]
    assert len(sections) == 11 and {"sports", "world", "crime"} <= set(sections) and all(sections.values())


# --- relecture humaine ---

def test_review_sample_is_reproducible_and_answers_are_stored(silver):
    conn, store = silver
    run = pipeline.run(conn, store, cfg(), NOW, FakeEncoder(), OPEN, send=no_alert)
    rows = relecture.sample(conn, run["id"], 5)
    assert [r["article_id"] for r in rows] == [r["article_id"] for r in relecture.sample(conn, run["id"], 5)]
    answers = iter([True, True, False, None, True])
    assert relecture.review(conn, run["id"], rows, "equipe", lambda r: next(answers)) == 4
    b = relecture.balance(conn, run["id"])
    assert (b["relus"], b["bien_places"], b["par"]) == (4, 3, "equipe")
