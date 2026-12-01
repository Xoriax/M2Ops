"""Stockage fichier : bronze, rapports, metriques, etat. Interface isolee, remplacable par MinIO."""
import json
import os
from pathlib import Path


class StorageError(Exception):
    """Ecriture impossible de notre cote (disque plein, droits refuses) : la source n'y est pour rien."""


def _atomic_write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="")
    os.replace(tmp, path)


def _slug(name):
    return "".join(c.lower() if c.isalnum() else "_" for c in name).strip("_")


class FileStorage:
    def __init__(self, root="data"):
        self.root = Path(root)
        self.raw = self.root / "bronze" / "articles_bruts"
        self._move_legacy_raw()

    def _move_legacy_raw(self):
        """Avant le TD 4, les items etaient dans data/articles_bruts/ (hors bronze/)."""
        legacy = self.root / "articles_bruts"
        for old in legacy.glob("*/*.json"):
            new = self.raw / old.parent.name / old.name
            new.parent.mkdir(parents=True, exist_ok=True)
            try:
                if not new.exists():
                    os.replace(old, new)
            except FileNotFoundError:
                pass  # deja deplace par un autre processus

    def write_raw_item(self, item):
        """Ecrit bronze/articles_bruts/<source>/<id>.json. Retourne False si l'item existe deja."""
        path = self.raw / _slug(item["source"]) / f"{item['id']}.json"
        try:
            if path.exists():
                return False
            _atomic_write(path, json.dumps(item, ensure_ascii=False, indent=2))
        except OSError as exc:
            raise StorageError(f"ecriture impossible de {path} : {type(exc).__name__}: {exc}") from exc
        return True

    def raw_ids(self):
        return {p.stem for p in self.raw.glob("*/*.json")}

    def read_raw_items(self, ids):
        return [json.loads(p.read_text(encoding="utf-8")) for p in self.raw.glob("*/*.json") if p.stem in ids]

    def write_text(self, name, text):
        _atomic_write(self.root / name, text)

    def read_state(self, name):
        p = self.root / "state" / name
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            return {}

    def write_state(self, name, data):
        _atomic_write(self.root / "state" / name, json.dumps(data, ensure_ascii=False, indent=2))
