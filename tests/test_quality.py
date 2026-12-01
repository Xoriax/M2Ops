"""Regles, passage bronze vers silver, controles, alerte, rapport et metriques."""
import json
import threading
import urllib.request
from datetime import datetime, timedelta, timezone
from http.server import ThreadingHTTPServer

import pytest

from collector.registry import SourceRegistry
from collector.storage import FileStorage
from conftest import ROOT
from quality import metrics_server, pipeline
from quality.rules import DATA_RULES, Rules

NOW = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)
RULES = Rules(ROOT / "config" / "qualite.toml")
FIXTURE = json.loads((ROOT / "tests" / "fixtures" / "qualite_items.json").read_text(encoding="utf-8"))


def raw(key, title, source="A", link=None, hours=1, collected=NOW):
    published = None if hours is None else (collected - timedelta(hours=hours)).isoformat()
    return {"id": key, "source": source, "lien": link or f"https://x.com/{source}/{key}", "titre": title,
            "resume": "Un extrait.", "publie_le": published, "recupere_le": collected.isoformat(), "rubrique": []}


def fixture_items():
    return [raw(x["cle"], x["titre"], x.get("source", "A"), x.get("lien"), x.get("heures", 4)) for x in FIXTURE]


@pytest.fixture
def silver(conn, tmp_path):
    """Base prete, avec deux sources qui viennent de repondre."""
    registry = SourceRegistry(conn)
    registry.sync([{"name": n, "type": "PQN", "region": "r", "feed_url": f"https://x/{n}"} for n in "AB"])
    for n in "AB":
        registry.record_success(n, NOW, None, None)
    return conn, FileStorage(tmp_path)


def play(silver, items=(), now=NOW, **kw):
    conn, store = silver
    for item in items:
        store.write_raw_item(item)
    sent = []
    kw.setdefault("send", lambda m: sent.append(m) or True)
    passage, results = pipeline.run(conn, store, RULES, now, **kw)
    return passage, {c.name: c for c in results}, sent


def table(conn, name):
    return {r["id"]: r for r in conn.execute(f"SELECT * FROM {name}")}


def insert_clean(conn, key="faux", title="Un titre", published=NOW, resume="x"):
    conn.execute("INSERT INTO articles_propres SELECT %s, 'A', %s, %s, %s, %s, %s, '{}', max(id), %s FROM passages",
                 (key, key, title, resume, published, NOW, NOW))


# --- regles ---

@pytest.mark.parametrize("rule", RULES.config["regles"], ids=lambda r: r["id"])
def test_examples_and_counter_examples_of_each_pattern_rule(rule):
    assert rule["exemples"] and rule["contre_exemples"] and rule["pourquoi"]
    for ex in rule["exemples"]:
        assert RULES.match_pattern(ex["titre"], ex["lien"])[0] == rule["id"], ex
    for ex in rule["contre_exemples"]:
        assert RULES.match_pattern(ex["titre"], ex["lien"]) is None, ex


def test_rubric_is_used_by_rules():
    assert RULES.match_pattern("A title", "https://x.com/a", ["News", "Sponsored"])[0] == "R01_publi"


def test_fixture_gives_the_expected_rule_for_each_item():
    clean, rejected = pipeline.sort_articles([pipeline.to_article(i) for i in fixture_items()], RULES, [])
    got = {a["id"]: None for a in clean} | {r["id"]: r["regle"] for r in rejected}
    assert got == {x["cle"]: x["attendu"] for x in FIXTURE}


def test_every_rule_is_covered_by_the_fixture_and_documented():
    ids = {r["id"] for r in RULES.config["regles"]} | set(DATA_RULES)
    assert ids == {x["attendu"] for x in FIXTURE} - {None}
    doc = (ROOT / "docs" / "qualite.md").read_text(encoding="utf-8")
    assert [i for i in ids if i not in doc] == []


def test_dedup_keeps_the_oldest_whatever_the_input_order():
    items = [pipeline.to_article(i) for i in (raw("b", "Same headline here today", hours=1),
                                              raw("a", "Same headline here today", hours=5))]
    for order in (items, items[::-1]):
        clean, rejected = pipeline.sort_articles(order, RULES, [])
        assert [a["id"] for a in clean] == ["a"] and rejected[0]["doublon_de"] == "a"


# --- passage ---

def test_run_fills_silver_and_second_run_adds_nothing(silver):
    conn, _ = silver
    passage, results, _ = play(silver, fixture_items())
    clean, rejected = table(conn, "articles_propres"), table(conn, "rejets")
    assert passage["entres"] == len(FIXTURE) == len(clean) + len(rejected)
    assert rejected["exact"]["regle"] == "R13_doublon_exact" and rejected["exact"]["doublon_de"] == "bon"
    assert clean["reparable"]["titre"] == "Café owners protest new taxes"
    assert results["C05_tracabilite"].ok

    second, _, _ = play(silver)
    assert second["entres"] == 0 and table(conn, "articles_propres") == clean


def test_duplicate_is_found_against_a_previous_run(silver):
    conn, _ = silver
    play(silver, [raw("un", "Governor signs the housing bill")])
    play(silver, [raw("deux", "Governor signs the housing bill", "B")], NOW + timedelta(minutes=30))
    assert table(conn, "rejets")["deux"]["doublon_de"] == "un"


def test_replay_rebuilds_the_same_silver_after_a_rule_change(silver):
    conn, _ = silver
    play(silver, fixture_items())
    before = {k: r["regle"] for k, r in table(conn, "rejets").items()}
    conn.execute("UPDATE rejets SET regle = 'R99_ancienne' WHERE id = 'quiz'")
    passage, _, _ = play(silver, replay=True)
    assert passage["rejoue"] and passage["entres"] == len(FIXTURE)
    assert {k: r["regle"] for k, r in table(conn, "rejets").items()} == before


def test_failed_run_leaves_silver_untouched(silver):
    conn, store = silver
    play(silver, [raw("un", "Governor signs the housing bill")])
    store.write_raw_item({**raw("casse", "Bad item"), "publie_le": "pas une date"})
    with pytest.raises(ValueError):
        pipeline.load_silver(conn, store, RULES, NOW, replay=True)
    assert set(table(conn, "articles_propres")) == {"un"}


# --- controles ---

def test_all_checks_are_true_on_healthy_data(silver):
    _, results, sent = play(silver, [raw("un", "Governor signs the housing bill")])
    assert len(results) == 9 and all(c.ok for c in results.values()) and sent == []


@pytest.mark.parametrize("check, row", [
    ("C01_date_future", {"published": NOW + timedelta(days=1)}),
    ("C02_titre_vide", {"title": "  "}),
    ("C04_doublon", {"title": "GOVERNOR signs the housing bill"}),
    ("C05_tracabilite", {}),
    ("C07_encodage", {"title": "CafÃ©"}),
    ("C08_extrait", {"resume": "<b>x</b>"}),
    ("C08_extrait", {"resume": "x" * 501}),
])
def test_check_is_false_on_a_bad_row(silver, check, row):
    conn, _ = silver
    play(silver, [raw("un", "Governor signs the housing bill")])
    insert_clean(conn, **row)
    _, results, _ = play(silver)
    assert not results[check].ok and results[check].value > 0


def test_unknown_source_is_reported_not_lost(silver):
    _, results, _ = play(silver, [raw("x", "Some title", "Inconnue")])
    assert not results["C05_tracabilite"].ok


def test_reject_rates_and_freshness(silver):
    items = [raw(f"q{n}", f"News Quiz for day {n}") for n in range(9)] + [raw("ok", "A real story today")]
    _, results, _ = play(silver, items)
    assert results["C03_rejet_source"].value == 0.9 and not results["C03_rejet_source"].ok
    assert "A 90%" in results["C03_rejet_source"].detail
    assert not results["C09_regle_gourmande"].ok and "R03_jeux" in results["C09_regle_gourmande"].detail
    _, results, _ = play(silver, now=NOW + timedelta(hours=3))
    assert not results["C06_fraicheur"].ok


# --- alerte ---

def test_alert_only_when_a_check_changes_state(silver):
    conn, _ = silver
    play(silver, [raw("un", "Governor signs the housing bill")])
    insert_clean(conn, published=NOW + timedelta(days=1))
    _, _, sent = play(silver)
    assert len(sent) == 1 and "C01_date_future" in sent[0] and "FAUX" in sent[0]
    assert play(silver)[2] == []
    conn.execute("DELETE FROM articles_propres WHERE id = 'faux'")
    _, _, sent = play(silver)
    assert len(sent) == 1 and "retour a la normale" in sent[0]


def test_alert_is_retried_when_sending_fails(silver):
    conn, _ = silver
    play(silver, [raw("un", "Governor signs the housing bill")])
    insert_clean(conn, published=NOW + timedelta(days=1))
    play(silver, send=lambda m: False)
    assert len(play(silver)[2]) == 1


# --- rapport et metriques ---

def test_report_counts_by_rule_and_source(silver):
    _, store = silver
    play(silver, fixture_items())
    text = (store.root / "rapports" / "qualite-2026-11-30.md").read_text(encoding="utf-8")
    kept = sum(x["attendu"] is None for x in FIXTURE)
    assert f"{len(FIXTURE)} entrés, {kept} gardés, {len(FIXTURE) - kept} rejetés" in text
    for rule in {x["attendu"] for x in FIXTURE} - {None}:
        assert f"`{rule}`" in text
    assert "| B | 2 | 0 | 2 | 100% |" in text
    top = text.split("### Les cinq")[1].split("###")[0]
    assert top.count("| R0") == 5


def test_report_and_metrics_list_every_rule_even_at_zero(silver):
    _, store = silver
    play(silver, [raw("quiz", "News Quiz for Nov. 28, 2026"), raw("ok", "A real story today")])
    report_text = (store.root / "rapports" / "qualite-2026-11-30.md").read_text(encoding="utf-8")
    by_rule = report_text.split("### Par règle")[1].split("###")[0]
    rows = [line.split("|")[1:3] for line in by_rule.splitlines() if line.startswith("| R")]
    counts = {rule.strip(): int(n) for rule, n in rows if rule.strip() != "Règle"}
    assert counts == {rule: int(rule == "R03_jeux") for rule in RULES.ids} and len(counts) == 14
    assert "| R01_publi | 0 | 0% | 0% | - |" in by_rule

    prom = (store.root / "metrics" / "qualite.prom").read_text(encoding="utf-8")
    samples = [line for line in prom.splitlines() if line.startswith("gazette_qualite_rejets_par_regle{")]
    assert sorted(samples) == sorted(
        f'gazette_qualite_rejets_par_regle{{regle="{rule}"}} {int(rule == "R03_jeux")}' for rule in RULES.ids)


def test_metrics_are_served_over_http(silver, monkeypatch):
    _, store = silver
    play(silver, fixture_items())
    monkeypatch.setattr(metrics_server, "DATA_DIR", str(store.root))
    server = ThreadingHTTPServer(("127.0.0.1", 0), metrics_server.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{server.server_port}/metrics") as r:
            body = r.read().decode()
    finally:
        server.shutdown()
        server.server_close()
    assert 'gazette_qualite_rejets{regle="R03_jeux",source="A"} 1' in body
    assert 'gazette_qualite_controle_ok{controle="C01_date_future"} 1' in body
