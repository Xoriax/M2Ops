"""Feux du deploiement automatique (bin/deploy). Bibliotheque standard seule : s'execute sur le poste, hors conteneur.

  python3 infra/deploy/ci_gate.py ci <url du depot> <sha>    0 verte, 3 en attente, 1 rouge, 4 inconnue
  python3 infra/deploy/ci_gate.py fenetre                    0 si on peut redemarrer maintenant, 1 sinon

L'etat de la CI est lu dans l'API publique de GitHub, sans jeton (depot public, 60 appels par heure au plus).
"""
import json
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime

API = "https://api.github.com/repos/{repo}/actions/workflows/ci.yml/runs?head_sha={sha}&event=push&per_page=20"
EXIT_CODES = {"verte": 0, "rouge": 1, "attente": 3, "inconnue": 4}
# la collecte part a :00 et :30. Marge apres, pour la chaine, et avant, car Cronicle met environ 1 min a repartir
PASS_EVERY_MIN, QUIET_FROM_MIN, QUIET_TO_MIN = 30, 3, 26


def repository(remote_url):
    """'proprietaire/depot' depuis l'adresse du remote GitHub, ou None."""
    found = re.search(r"github\.com[:/]([\w.-]+/[\w.-]+?)(?:\.git)?/?$", remote_url)
    return found.group(1) if found else None


def state(workflow_runs):
    """Etat de la CI d'un commit : le run le plus recent fait foi."""
    if not workflow_runs:
        return "attente"
    latest = max(workflow_runs, key=lambda r: r["id"])
    if latest["status"] != "completed":
        return "attente"
    return "verte" if latest["conclusion"] == "success" else "rouge"


def check(remote_url, sha, opener=urllib.request.urlopen):
    """Etat de la CI du commit pousse sur main. 'inconnue' si on ne peut pas le savoir : jamais 'verte' par defaut."""
    repo = repository(remote_url)
    if repo is None:
        print(f"[ci] depot GitHub non reconnu : {remote_url.split('@')[-1]}", file=sys.stderr)
        return "inconnue"
    request = urllib.request.Request(API.format(repo=repo, sha=sha),
                                     headers={"Accept": "application/vnd.github+json", "User-Agent": "bin-deploy"})
    try:
        with opener(request, timeout=15) as response:
            return state(json.load(response)["workflow_runs"])
    except (urllib.error.URLError, OSError, ValueError, KeyError, TypeError) as exc:
        print(f"[ci] etat illisible : {type(exc).__name__}", file=sys.stderr)
        return "inconnue"


def quiet(minute):
    return QUIET_FROM_MIN <= minute % PASS_EVERY_MIN <= QUIET_TO_MIN


def main(argv):
    if argv[:1] == ["fenetre"]:
        return 0 if quiet(datetime.now().minute) else 1
    if len(argv) == 3 and argv[0] == "ci":
        return EXIT_CODES[check(argv[1], argv[2])]
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
