"""Un test par fonction de normalisation."""
from datetime import datetime, timezone

import pytest

from quality import text


def test_unescape_entities():
    assert text.unescape_entities("AT&amp;T &#8217; &eacute;") == "AT&T ’ é"


def test_strip_html_removes_tags_comments_and_scripts_but_keeps_comparisons():
    assert text.strip_html("<p>a<b>b</b></p>").split() == ["a", "b"]
    assert text.strip_html("x<script>alert(1)</script><!-- c -->y").split() == ["x", "y"]
    assert text.strip_html("3 < 5 et 7 > 2") == "3 < 5 et 7 > 2"


def test_has_html():
    assert text.has_html("<b>x</b>") and not text.has_html("3 < 5")


@pytest.mark.parametrize("good", ["été", "l’école", "“quote”", "naïve À É"])
def test_fix_encoding_repairs_utf8_read_as_cp1252(good):
    raw = good.encode("utf-8")
    broken = "".join(bytes([b]).decode("cp1252", "ignore") or chr(b) for b in raw)
    assert text.has_mojibake(broken)
    assert text.fix_encoding(broken) == good
    assert text.fix_encoding(good) == good


def test_has_mojibake_ignores_correct_accents():
    assert not text.has_mojibake("El Niño, Beyoncé, Ão, SÃO PAULO ’")
    assert text.has_mojibake("perdu �")


def test_collapse_spaces():
    assert text.collapse_spaces("  a\n\t b  c ") == "a b c"


def test_truncate():
    assert text.truncate("abc", 5) == "abc"
    assert text.truncate("a" * 600) == "a" * 497 + "..."


def test_clean_text_chains_everything_and_accepts_none():
    assert text.clean_text("<p>lâ€™Ã©tÃ© &amp;  plus</p>") == "l’été & plus"
    assert text.clean_text(None) == ""


def test_to_utc():
    expected = datetime(2026, 11, 30, 8, 0, tzinfo=timezone.utc)
    assert text.to_utc("2026-11-30T09:00:00+01:00") == expected
    assert text.to_utc("2026-11-30T08:00:00") == expected
    assert text.to_utc(None) is None


def test_title_words_and_key():
    assert text.title_words("The Mayor’s plan for 2026") == {"mayors", "plan", "2026"}
    assert text.title_key("Hello, World!") == text.title_key("hello world")


def test_jaccard():
    assert text.jaccard({1, 2, 3}, {2, 3, 4}) == 0.5
    assert text.jaccard(set(), set()) == 0.0
