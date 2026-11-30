"""Parseur sur de vrais flux enregistres le 2026-11-30 (auteurs et personnes remplaces par des noms fictifs)."""
import json
from datetime import datetime, timezone
from pathlib import Path

import feedparser
import pytest

from collector.normalize import canonical_url, raw_item

FIX = Path(__file__).parent / "fixtures"
NOW = datetime(2026, 11, 30, 11, 0, tzinfo=timezone.utc)
FIELDS = ["id", "source", "lien", "titre", "resume", "publie_le", "recupere_le", "rubrique", "payload"]


def items(fixture, name):
    source = {"name": name, "type": "PQN", "region": "national"}
    return [raw_item(e, source, NOW) for e in feedparser.parse((FIX / fixture).read_bytes()).entries]


@pytest.mark.parametrize("fixture", ["nyt_recorded.xml", "wsj_recorded.xml"])
def test_recorded_feed_gives_complete_items_without_personal_data(fixture):
    got = items(fixture, "X")
    assert len(got) == 3 and len({i["id"] for i in got}) == 3
    for i in got:
        assert list(i) == FIELDS
        assert i["titre"] and i["resume"] and i["publie_le"].endswith("+00:00")
    dump = json.dumps(got)
    for forbidden in ("Fictif", "Fictive", "TEXTE INTEGRAL", "images.wsj.net"):
        assert forbidden not in dump


def test_nyt_rubrics_are_kept():
    first = items("nyt_recorded.xml", "New York Times")[0]
    assert "Europe" in first["rubrique"] and first["payload"]["tags"] == first["rubrique"]


def test_wsj_tracking_parameter_is_removed_and_guid_is_not_the_link():
    for i in items("wsj_recorded.xml", "Wall Street Journal"):
        assert "?" not in i["lien"]
        assert i["payload"]["link"].endswith("?mod=rss_worldnews")
        assert i["payload"]["id"].startswith("WP-WSJ-")


def test_mod_and_cmp_do_not_change_the_canonical_url():
    assert canonical_url("https://x.com/a?mod=rss&id=1&cmp=z") == "https://x.com/a?id=1"


def test_id_depends_on_source_and_link():
    a, b = items("wsj_recorded.xml", "A")[0], items("wsj_recorded.xml", "B")[0]
    assert a["lien"] == b["lien"] and a["id"] != b["id"]
