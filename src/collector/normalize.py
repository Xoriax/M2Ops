"""Nettoyage des entrees : URL canonique, hash, extrait, dates UTC."""
import hashlib
import html
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

EXCERPT_MAX = 500
RECENT_WINDOW = timedelta(hours=24)
TRACKING_PARAMS = {"ocid", "eafs_enabled", "gclid", "fbclid", "mc_cid", "mc_eid", "cmpid",
                   "smid", "smtyp", "mod", "cmp", "referrer", "ref", "taid", "partner", "outputtype"}
COLUMNS = ["source", "type", "region", "title", "excerpt", "url", "url_hash",
           "published_at_utc", "collected_at_utc", "is_recent"]

_TAG = re.compile(r"<[^>]+>")
_SPACES = re.compile(r"\s+")


def canonical_url(url):
    parts = urlsplit((url or "").strip())
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
             if not k.lower().startswith("utm_") and k.lower() not in TRACKING_PARAMS]
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path, urlencode(query), ""))


def url_hash(canonical):
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def clean_text(text):
    text = html.unescape(_TAG.sub(" ", text or ""))
    return _SPACES.sub(" ", text).strip()


def make_excerpt(summary):
    text = clean_text(summary)
    if len(text) <= EXCERPT_MAX:
        return text
    return text[:EXCERPT_MAX - 3].rstrip() + "..."


def parse_date(struct_time):
    """struct_time UTC de feedparser -> datetime UTC, ou None (on n'invente rien)."""
    if not struct_time:
        return None
    try:
        return datetime(*struct_time[:6], tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def rubrics(entry):
    """Categories du flux. Les noms de personnes (schema nyt_per du New York Times) sont ecartes."""
    terms = [clean_text(t.get("term")) for t in entry.get("tags", [])
             if not (t.get("scheme") or "").endswith("/nyt_per")]
    return list(dict.fromkeys(t for t in terms if t))


def raw_item(entry, source, collected_at):
    """Item brut (articles_bruts/), ou None sans lien ni titre. Cle : (source, lien).

    Le payload est une liste blanche : ni texte integral, ni auteur, ni image, ni commentaire.
    """
    link = entry.get("link")
    title = clean_text(entry.get("title"))
    if not link or not title:
        return None
    lien = canonical_url(link)
    published = parse_date(entry.get("published_parsed") or entry.get("updated_parsed"))
    rubrique = rubrics(entry)
    resume = make_excerpt(entry.get("summary"))
    return {
        "id": hashlib.sha256(f"{source['name']}|{lien}".encode()).hexdigest(),
        "source": source["name"], "lien": lien, "titre": title, "resume": resume,
        "publie_le": published.isoformat() if published else None,
        "recupere_le": collected_at.isoformat(),
        "rubrique": rubrique,
        "payload": {"title": entry.get("title"), "link": link, "id": entry.get("id"),
                    "published": entry.get("published"), "updated": dict.get(entry, "updated"),
                    "summary": resume, "tags": rubrique},
    }


def normalize_entry(entry, source, collected_at):
    """Retourne une ligne (dict) ou None si l'entree n'a ni lien ni titre."""
    link = entry.get("link")
    title = clean_text(entry.get("title"))
    if not link or not title:
        return None
    url = canonical_url(link)
    published = parse_date(entry.get("published_parsed") or entry.get("updated_parsed"))
    is_recent = bool(published and timedelta(0) <= collected_at - published < RECENT_WINDOW)
    return {
        "source": source["name"], "type": source["type"], "region": source["region"],
        "title": title, "excerpt": make_excerpt(entry.get("summary")),
        "url": url, "url_hash": url_hash(url),
        "published_at_utc": published.isoformat() if published else "",
        "collected_at_utc": collected_at.isoformat(),
        "is_recent": is_recent,
    }
