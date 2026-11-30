"""Alerte par webhook (sans SMTP) : python -m collector.alert <code_de_sortie_de_collect>

Poste un message JSON sur ALERT_WEBHOOK_URL si le run a echoue, ou si une source passe en sommeil
ou se reveille. Une erreur isolee n'alerte pas : elle est comptee dans la table sources.
Le corps contient "text" (Slack, Mattermost, Teams) et "content" (Discord).
Sans ALERT_WEBHOOK_URL, ne fait rien.
"""
import json
import os
import sys
from pathlib import Path

import requests

from collector.storage import FileStorage

DATA_DIR = os.environ.get("DATA_DIR", "data")


def build_message(exit_code, last_run):
    lines = [f"- {e}" for e in last_run.get("events", [])]
    if exit_code:
        lines += [f"- {n} : {r.get('error')}" for n, r in last_run.get("sources", {}).items()
                  if r.get("status") == "error"]
        lines.append(f"- le script s'est termine avec le code {exit_code} : {last_run.get('error') or 'voir les logs'}")
    if not lines:
        return None
    title = "Gazette : collecte en echec" if exit_code else "Gazette : changement d'etat des sources"
    return "\n".join([title, *lines])


def mark_sent(last_run):
    """Vide les evenements envoyes : un run ignore (collecte deja en cours) ne doit pas les renvoyer."""
    if last_run.get("events"):
        FileStorage(DATA_DIR).write_state("last_run.json", {**last_run, "events": []})


def send(message):
    """Envoie le message sur le webhook. Retourne True si l'envoi a reussi."""
    print(message)
    url = os.environ.get("ALERT_WEBHOOK_URL")
    if not url:
        print("ALERT_WEBHOOK_URL non defini : alerte non envoyee")
        return False
    message = message[:1900]  # Discord refuse au-dela de 2000 caracteres
    # allowed_mentions : un titre contenant @everyone ne doit notifier personne
    body = {"text": message, "content": message, "allowed_mentions": {"parse": []}}
    try:
        requests.post(url, json=body, timeout=10).raise_for_status()
    except requests.RequestException as exc:
        # le message de l'exception contient l'URL du webhook, qui est un secret
        print(f"envoi de l'alerte impossible : {type(exc).__name__}")
        return False
    return True


def main(argv):
    exit_code = int(argv[1]) if len(argv) > 1 else 0
    try:
        last_run = json.loads((Path(DATA_DIR) / "state" / "last_run.json").read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        last_run = {}
    message = build_message(exit_code, last_run)
    if message and send(message):
        mark_sent(last_run)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
