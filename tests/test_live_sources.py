"""Test en ligne : chaque source passe par la vraie pipeline (collect_source) et on
recupere la derniere news publiee. Desactive par defaut (pytest reste hors ligne).

    RUN_LIVE=1 python -m pytest tests/test_live_sources.py -s
"""
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from collector.collect import collect_source
from collector.sources import load_sources
from collector.storage import FileStorage

SOURCES = load_sources(Path(__file__).parent.parent / "config" / "sources.csv")

pytestmark = pytest.mark.skipif(os.environ.get("RUN_LIVE") != "1", reason="test en ligne : definir RUN_LIVE=1")


@pytest.mark.parametrize("source", SOURCES, ids=[s["name"] for s in SOURCES])
def test_latest_news_through_pipeline(source, tmp_path):
    now = datetime.now(timezone.utc)
    store = FileStorage(tmp_path)
    report = collect_source(source, store, now)
    assert report["status"] == "ok", report["error"]

    items = [json.loads(p.read_text(encoding="utf-8")) for p in (tmp_path / "articles_bruts").rglob("*.json")]
    dated = [i for i in items if i["publie_le"]]
    assert dated, "aucune entree datee"
    latest = max(dated, key=lambda i: i["publie_le"])
    print(f"\n[{source['name']}] {latest['publie_le']}\n  {latest['titre']}\n  {latest['lien']}")

    assert latest["titre"] and latest["lien"].startswith("http")
    assert now - datetime.fromisoformat(latest["publie_le"]) < timedelta(days=7)
    assert report["written"] == len(items)
