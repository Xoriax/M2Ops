"""Cree ou synchronise les evenements Cronicle : collecte toutes les 30 minutes, puis qualite, puis themes.

Le depot fait foi : planning et script sont reecrits a chaque demarrage.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:3012/api"
LEGACY_IDS = [f"gazettecollect{n}" for n in range(1, 5)]  # ancien planning de 45 min
# collecte, puis alerte webhook (si ALERT_WEBHOOK_URL) ; le code de sortie de la collecte est conserve
SCRIPT = "#!/bin/sh\ncd /app\npython -m collector.collect\nrc=$?\npython -m collector.alert $rc\nexit $rc\n"
QUALITY_SCRIPT = "#!/bin/sh\ncd /app\nexec python -m quality.pipeline\n"
THEMES_SCRIPT = "#!/bin/sh\ncd /app\nexec python -m themes.pipeline\n"
# en octets. Remplace pour les themes la limite generale de Cronicle (1 Gio) : torch et le modele montent a 1,1 Gio
THEMES_MEMORY_LIMIT = 3 * 1024**3
COMMON = {
    "enabled": 1,
    "category": "general",
    "plugin": "shellplug",
    "target": "maingrp",
    "timezone": "Europe/Paris",
    "catch_up": 0,       # inutile : le run suivant arrive 30 min plus tard au maximum
    "max_children": 1,   # un verrou Postgres evite aussi deux executions simultanees
    "retries": 0,
    "timeout": 1800,
}
EVENTS = [
    # sans horaire, chaque evenement lance le suivant (reussi ou non : un controle faux n'empeche pas les themes).
    # Crees dans l'ordre inverse de la chaine, car un evenement doit exister avant qu'on y fasse reference.
    {**COMMON, "id": "gazettethemes", "title": "Gazette : themes du jour apres chaque passage qualite",
     "timing": False, "memory_limit": THEMES_MEMORY_LIMIT,
     "params": {"script": THEMES_SCRIPT, "annotate": 1, "json": 0}},
    {**COMMON, "id": "gazettequalite", "title": "Gazette : qualite apres chaque collecte", "timing": False,
     "chain": "gazettethemes", "chain_error": "gazettethemes",
     "params": {"script": QUALITY_SCRIPT, "annotate": 1, "json": 0}},
    {**COMMON, "id": "gazettecollect", "title": "Gazette : collecte toutes les 30 min",
     "timing": {"minutes": [0, 30]}, "chain": "gazettequalite", "chain_error": "gazettequalite",
     "params": {"script": SCRIPT, "annotate": 1, "json": 0}},
]


def call(path, payload=None, params=None):
    url = f"{BASE}/{path}"
    if params:
        url += "?" + "&".join(f"{k}={v}" for k, v in params.items())
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.load(r)


def login(password):
    for _ in range(90):
        try:
            res = call("user/login", {"username": "admin", "password": password})
        except (urllib.error.URLError, ConnectionError, TimeoutError):
            time.sleep(2)
            continue
        if res.get("code") == 0:
            return res["session_id"]
        # identifiants refuses : on s'arrete (reessayer verrouillerait le compte)
        print(f"[bootstrap] login refuse : {res.get('description')}", file=sys.stderr)
        return None
    print("[bootstrap] Cronicle injoignable", file=sys.stderr)
    return None


def sync(sid):
    """Retourne une erreur (texte), ou None si tout est a jour."""
    for event in EVENTS:
        existing = call("app/get_event/v1", params={"id": event["id"], "session_id": sid})
        action = "update_event" if existing.get("code") == 0 else "create_event"
        res = call(f"app/{action}/v1", {**event, "session_id": sid})
        if res.get("code") != 0:
            return res.get("description")
    for legacy in LEGACY_IDS:
        if call("app/get_event/v1", params={"id": legacy, "session_id": sid}).get("code") == 0:
            res = call("app/delete_event/v1", {"id": legacy, "session_id": sid})
            if res.get("code") != 0:
                return res.get("description")
    return None


def main():
    sid = login(os.environ["CRONICLE_ADMIN_PASSWORD"])
    if not sid:
        return 1
    for _ in range(60):  # Cronicle met jusqu'a ~1 min a devenir primaire, et refuse les ecritures avant
        error = sync(sid)
        if error is None:
            print("[bootstrap] evenements synchronises (collecte toutes les 30 min, puis qualite, puis themes)")
            return 0
        print(f"[bootstrap] attente : {error}")
        time.sleep(3)
    return 1


if __name__ == "__main__":
    sys.exit(main())
