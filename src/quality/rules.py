"""Regles d'exclusion (config/qualite.toml). La premiere regle qui correspond l'emporte."""
import hashlib
import os
import re
import tomllib
from datetime import timedelta
from pathlib import Path

from quality.text import has_mojibake, jaccard, title_key, title_words

CONFIG_PATH = Path(os.environ.get("QUALITE_FILE", "config/qualite.toml"))
DATA_RULES = ("R09_titre_vide", "R10_date_future", "R11_encodage", "R12_perime", "R13_doublon_exact",
              "R14_doublon_approx")


class Rules:
    def __init__(self, path=None):
        raw = Path(path or CONFIG_PATH).read_bytes().replace(b"\r\n", b"\n")
        self.config = tomllib.loads(raw.decode("utf-8"))
        self.version = hashlib.sha256(raw).hexdigest()[:12]
        self.thresholds = self.config["seuils"]
        self.checks = self.config["controles"]
        self.patterns = [(r["id"], [{f: re.compile(p, re.I) for f, p in m.items()} for m in r["motifs"]])
                         for r in self.config["regles"]]
        # toutes les regles, motifs et donnees : le rapport et les metriques les listent meme a zero
        self.ids = tuple(sorted([rule for rule, _ in self.patterns] + list(DATA_RULES)))

    def match_pattern(self, title, link, rubrics=()):
        """Retourne (regle, champs qui correspondent), ou None."""
        fields = {"titre": [title], "lien": [link], "rubrique": list(rubrics)}
        for rule, patterns in self.patterns:
            for pattern in patterns:
                if all(any(rx.search(v) for v in fields[f]) for f, rx in pattern.items()):
                    return rule, " et ".join(pattern)
        return None

    def reject(self, article):
        """Regles qui ne regardent que l'article. Retourne (regle, detail), ou None."""
        t = self.thresholds
        if not re.search(r"\w", article["titre"]):
            return "R09_titre_vide", "titre vide"
        if has_mojibake(article["titre"]) or has_mojibake(article["resume"]):
            return "R11_encodage", "caracteres illisibles"
        found = self.match_pattern(article["titre"], article["lien"], article["rubrique"])
        if found:
            return found
        published, collected = article["publie_le"], article["recupere_le"]
        if published:
            if published > collected + timedelta(minutes=t["tolerance_future_min"]):
                return "R10_date_future", f"publie le {published.isoformat()}"
            if collected - published > timedelta(days=t["perime_jours"]):
                return "R12_perime", f"{(collected - published).days} jours a la collecte"
        return None


class Deduplicator:
    """Compare un article aux articles gardes, dans une fenetre de temps."""

    def __init__(self, thresholds, kept=()):
        self.window = timedelta(hours=thresholds["doublon_fenetre_h"])
        self.min_jaccard = thresholds["doublon_jaccard"]
        self.min_words = thresholds["doublon_mots_min"]
        self.kept = []
        for article in kept:
            self.add(article)

    def add(self, article):
        words = title_words(article["titre"])
        self.kept.append((article["id"], reference_date(article), title_key(article["titre"]), words, numbers(words)))

    def find(self, article):
        """Retourne (regle, detail, id de l'article garde), ou None."""
        words, key, date = title_words(article["titre"]), title_key(article["titre"]), reference_date(article)
        nums = numbers(words)
        best = None
        for kept_id, kept_date, kept_key, kept_words, kept_nums in self.kept:
            if abs(date - kept_date) > self.window:
                continue
            if key == kept_key:
                return "R13_doublon_exact", "meme titre", kept_id
            # des nombres differents (dates, classements) designent des articles differents
            if min(len(words), len(kept_words)) < self.min_words or nums != kept_nums:
                continue
            score = jaccard(words, kept_words)
            if score >= self.min_jaccard and (best is None or score > best[0]):
                best = (score, kept_id)
        return ("R14_doublon_approx", f"Jaccard {best[0]:.2f}", best[1]) if best else None


def reference_date(article):
    return article["publie_le"] or article["recupere_le"]


def numbers(words):
    return frozenset(w for w in words if any(c.isdigit() for c in w))
