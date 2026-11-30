"""Normalisation : une fonction pure par transformation."""
import html
import re
from datetime import datetime, timezone

EXCERPT_MAX = 500

_HIDDEN = re.compile(r"<(script|style)\b.*?</\1\s*>|<!--.*?-->", re.S | re.I)
_TAG = re.compile(r"</?[a-zA-Z][^>]*>")
_SPACES = re.compile(r"\s+")
_NON_ASCII = re.compile(r"[^\x00-\x7f]+")
_MOJIBAKE = re.compile("Ã[\u0080-¿‐-›€ŒœŠšŸ]"
                       "|Â[\u0080-¿]|â€|�")
_STOPWORDS = frozenset("a an the of to in on for and or is are was be at by with from as it its this that".split())


def unescape_entities(text):
    """Entites HTML : &amp; devient &."""
    return html.unescape(text)


def strip_html(text):
    """Retire les balises, les commentaires et le contenu de script/style. Garde « 3 < 5 »."""
    return _TAG.sub(" ", _HIDDEN.sub(" ", text))


def has_html(text):
    return bool(_TAG.search(text))


def has_mojibake(text):
    """Vrai si le texte contient de l'UTF-8 relu dans un autre encodage, ou un caractere perdu."""
    return bool(_MOJIBAKE.search(text))


def fix_encoding(text):
    """Repare l'UTF-8 relu en cp1252, suite par suite. Ce qui ne se repare pas reste tel quel."""
    if not has_mojibake(text):
        return text
    return _NON_ASCII.sub(lambda m: _decode_run(m.group()), text)


def _decode_run(run):
    data = bytearray()
    for char in run:
        try:
            data += char.encode("cp1252")
        except UnicodeEncodeError:
            if ord(char) > 255:
                return run
            data.append(ord(char))
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return run


def collapse_spaces(text):
    return _SPACES.sub(" ", text).strip()


def truncate(text, limit=EXCERPT_MAX):
    return text if len(text) <= limit else text[:limit - 3].rstrip() + "..."


def clean_text(text):
    """Enchaine les transformations dans l'ordre utile."""
    return collapse_spaces(strip_html(unescape_entities(fix_encoding(text or ""))))


def to_utc(value):
    """Date ISO 8601 (ou datetime) vers UTC. Sans fuseau, on suppose UTC. None reste None."""
    if not value:
        return None
    date = value if isinstance(value, datetime) else datetime.fromisoformat(value)
    return (date if date.tzinfo else date.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)


def title_words(title):
    """Mots utiles d'un titre, en minuscules, sans apostrophes ni mots vides."""
    words = re.findall(r"\w+", re.sub("['‘’]", "", title.lower()))
    return frozenset(w for w in words if w not in _STOPWORDS)


def title_key(title):
    """Titre normalise pour le doublon exact : minuscules, sans ponctuation, ordre conserve."""
    return " ".join(re.findall(r"\w+", re.sub("['‘’]", "", title.lower())))


def jaccard(a, b):
    return len(a & b) / len(a | b) if a and b else 0.0
