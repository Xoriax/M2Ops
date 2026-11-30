"""Du flux a l'item brut : URL canonique, identifiant, rubriques, dates UTC."""
import hashlib
from datetime import datetime, timezone
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from quality.text import clean_text, truncate

TRACKING_PARAMS = {"ocid", "eafs_enabled", "gclid", "fbclid", "mc_cid", "mc_eid", "cmpid",
                   "smid", "smtyp", "mod", "cmp", "referrer", "ref", "taid", "partner", "outputtype"}


def canonical_url(url):
    parts = urlsplit((url or "").strip())
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
             if not k.lower().startswith("utm_") and k.lower() not in TRACKING_PARAMS]
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path, urlencode(query), ""))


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
    resume = truncate(clean_text(entry.get("summary")))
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
