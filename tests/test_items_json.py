"""Sortie JSON des items issus du parseur : data/items/<jour>.json."""
import json
from pathlib import Path

import pytest

from collector import collect
from collector.fetch import FetchResult
from collector.normalize import COLUMNS
from collector.storage import FileStorage

FIX = Path(__file__).parent / "fixtures"
DAY = "2026-11-13"


def row(url_hash, title="Titre"):
    return {"url_hash": url_hash, "title": title}


def read_items(root, day=DAY):
    return json.loads((root / "items" / f"{day}.json").read_text(encoding="utf-8"))


def test_write_items_creates_json_file_without_duplicates(tmp_path):
    FileStorage(tmp_path).write_items(DAY, [row("a", "Été"), row("a", "Été"), row("b")])
    assert read_items(tmp_path) == [row("a", "Été"), row("b")]


def test_write_items_keeps_earlier_items_of_the_day(tmp_path):
    """Un second run (ex. reponses 304, donc aucune ligne) ne doit rien effacer."""
    store = FileStorage(tmp_path)
    store.write_items(DAY, [row("a")])
    store.write_items(DAY, [])
    store.write_items(DAY, [row("a"), row("b")])
    assert read_items(tmp_path) == [row("a"), row("b")]


def test_write_items_does_not_overwrite_a_corrupt_file(tmp_path):
    path = tmp_path / "items" / f"{DAY}.json"
    path.parent.mkdir()
    path.write_text("{", encoding="utf-8")
    with pytest.raises(json.JSONDecodeError):
        FileStorage(tmp_path).write_items(DAY, [row("a")])
    assert path.read_text(encoding="utf-8") == "{"


def test_main_writes_parsed_items_as_json(tmp_path, monkeypatch):
    content = (FIX / "sample_rss.xml").read_bytes()
    source = {"name": "Demo", "type": "PQN", "region": "national", "feed_url": "https://example.com/rss"}
    monkeypatch.setattr(collect, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(collect, "load_sources", lambda: [source])
    monkeypatch.setattr(collect, "fetch_feed", lambda *a: FetchResult("ok", 200, content=content))
    monkeypatch.delenv("HEALTHCHECK_URL", raising=False)

    assert collect.main() == 0

    [path] = (tmp_path / "items").glob("*.json")
    items = json.loads(path.read_text(encoding="utf-8"))
    assert [i["title"] for i in items] == ["Premier article", "Sans date"]
    assert all(list(i) == COLUMNS for i in items)
    assert items[0]["excerpt"] == "Du texte gras & plus"
