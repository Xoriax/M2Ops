"""Deploiement automatique : feu vert de la CI, moment du redemarrage, script bin/deploy."""
import json
import os
import runpy
import shutil
import subprocess
import urllib.error
from io import BytesIO
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
GATE_PATH = ROOT / "infra" / "deploy" / "ci_gate.py"


@pytest.fixture(scope="module")
def gate():
    return runpy.run_path(str(GATE_PATH))


def runs(*rows):
    return [{"id": i, "status": status, "conclusion": conclusion} for i, status, conclusion in rows]


@pytest.mark.parametrize("rows, expected", [
    ([], "attente"),  # la CI n'a pas encore demarre
    ([(1, "queued", None)], "attente"),
    ([(1, "in_progress", None)], "attente"),
    ([(1, "completed", "success")], "verte"),
    ([(1, "completed", "failure")], "rouge"),
    ([(1, "completed", "cancelled")], "rouge"),
    ([(1, "completed", "success"), (2, "completed", "failure")], "rouge"),  # le run le plus recent fait foi
    ([(2, "completed", "success"), (1, "completed", "failure")], "verte"),
])
def test_ci_state_follows_the_latest_run(gate, rows, expected):
    assert gate["state"](runs(*rows)) == expected


def test_ci_gate_asks_for_the_exact_commit_pushed_on_main(gate):
    asked = []

    def opener(request, timeout):
        asked.append(request.full_url)
        return BytesIO(json.dumps({"workflow_runs": runs((1, "completed", "success"))}).encode())

    assert gate["check"]("https://github.com/org/depot.git", "abc123", opener) == "verte"
    assert asked == ["https://api.github.com/repos/org/depot/actions/workflows/ci.yml/runs"
                     "?head_sha=abc123&event=push&per_page=20"]


@pytest.mark.parametrize("remote", ["git@github.com:org/depot.git", "https://github.com/org/depot"])
def test_repository_is_read_from_the_remote_url(gate, remote):
    assert gate["repository"](remote) == "org/depot"


def test_unreachable_or_unreadable_api_never_means_green(gate):
    def down(request, timeout):
        raise urllib.error.URLError("reseau coupe")

    check = gate["check"]
    assert check("https://github.com/org/depot", "abc", down) == "inconnue"
    assert check("https://github.com/org/depot", "abc", lambda r, timeout: BytesIO(b"<html>")) == "inconnue"
    assert check("https://github.com/org/depot", "abc", lambda r, timeout: BytesIO(b"{}")) == "inconnue"
    assert check("https://exemple.org/depot", "abc", down) == "inconnue"


def test_restart_is_only_allowed_away_from_the_scheduled_passes(gate):
    allowed = [minute for minute in range(60) if gate["quiet"](minute)]
    assert allowed == [*range(3, 27), *range(33, 57)]


# --- bin/deploy, sur un depot jetable, avec un faux docker et une fausse CI ---

needs_shell = pytest.mark.skipif(
    os.name != "posix" or not shutil.which("git") or not (ROOT / "bin" / "deploy").exists(),
    reason="git et bin/deploy requis (absents de l'image Docker, presents en CI)")

FAKE_GATE = """import os, sys
if sys.argv[1] == "ci":
    sys.exit(int(os.environ.get("FAKE_CI", "0")))
sys.exit(0)
"""

FAKE_DOCKER = """#!/bin/sh
echo "$*" >> "$DOCKER_LOG"
case "$*" in
  *pg_locks*) echo 0 ;;
  "compose build") exit "${FAKE_BUILD:-0}" ;;
esac
"""


def git(cwd, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=cwd, check=True,
                          capture_output=True, text=True).stdout.strip()


@pytest.fixture
def machine(tmp_path):
    """Un depot distant et le poste deploye, en retard d'un commit."""
    source, origin, host, tools = (tmp_path / n for n in ("source", "origin.git", "host", "outils"))
    (source / "bin").mkdir(parents=True)
    (source / "infra" / "deploy").mkdir(parents=True)
    shutil.copy(ROOT / "bin" / "deploy", source / "bin" / "deploy")
    (source / "infra" / "deploy" / "ci_gate.py").write_text(FAKE_GATE)
    (source / ".gitignore").write_text("data/\n")
    git(source, "init", "-q", "-b", "main")
    git(source, "add", ".")
    git(source, "commit", "-q", "-m", "un")
    git(tmp_path, "clone", "-q", "--bare", str(source), str(origin))
    git(tmp_path, "clone", "-q", str(origin), str(host))
    (source / "nouveau").write_text("x")
    git(source, "add", ".")
    git(source, "commit", "-q", "-m", "deux")
    git(source, "push", "-q", str(origin), "main")
    tools.mkdir()
    (tools / "docker").write_text(FAKE_DOCKER)
    (tools / "docker").chmod(0o755)
    log = tmp_path / "docker.log"

    def deploy(*args, **env):
        log.write_text("")
        full_env = os.environ | {"PATH": f"{tools}{os.pathsep}{os.environ['PATH']}", "DOCKER_LOG": str(log)}
        done = subprocess.run(["sh", str(host / "bin" / "deploy"), *args], env=full_env | env,
                              capture_output=True, text=True, timeout=60)
        return done, log.read_text().splitlines()

    return host, git(source, "rev-parse", "HEAD"), deploy


def deployed_sha(host):
    path = host / "data" / "state" / "deploy_sha"
    return path.read_text().strip() if path.exists() else None


@needs_shell
def test_green_ci_is_built_restarted_and_recorded_once(machine):
    host, target, deploy = machine
    done, docker = deploy()
    assert done.returncode == 0, done.stderr
    assert docker[0] == "compose build" and docker[-1] == "compose up -d"
    assert deployed_sha(host) == target == git(host, "rev-parse", "HEAD")
    done, docker = deploy()
    assert done.returncode == 0 and docker == [] and "a jour" in done.stdout


@needs_shell
@pytest.mark.parametrize("ci, code, message", [("3", 0, "attente"), ("1", 1, "refuse"), ("4", 1, "refuse")])
def test_nothing_changes_without_a_green_ci(machine, ci, code, message):
    host, _, deploy = machine
    before = git(host, "rev-parse", "HEAD")
    for args in ((), ("--force",)):  # --force ne contourne pas la CI
        done, docker = deploy(*args, FAKE_CI=ci)
        assert done.returncode == code and message in done.stdout
        assert docker == [] and deployed_sha(host) is None and git(host, "rev-parse", "HEAD") == before


@needs_shell
def test_failed_build_restarts_nothing_and_is_retried(machine):
    host, target, deploy = machine
    done, docker = deploy(FAKE_BUILD="1")
    assert done.returncode != 0 and docker == ["compose build"] and deployed_sha(host) is None
    done, _ = deploy()
    assert done.returncode == 0 and deployed_sha(host) == target


@needs_shell
def test_work_in_progress_is_never_deployed(machine):
    host, _, deploy = machine
    (host / "brouillon").write_text("x")
    done, docker = deploy()
    assert done.returncode == 0 and "modifications locales" in done.stdout and docker == []
    (host / "brouillon").unlink()
    git(host, "switch", "-q", "-c", "essai")
    done, docker = deploy()
    assert done.returncode == 0 and "pas main" in done.stdout and docker == []


@needs_shell
def test_timer_units_run_the_deploy_script_every_five_minutes():
    out = subprocess.run(["sh", str(ROOT / "bin" / "deploy-auto"), "afficher"], capture_output=True, text=True,
                         check=True).stdout
    assert f"ExecStart={ROOT}/bin/deploy" in out and f"WorkingDirectory={ROOT}" in out
    assert "OnUnitInactiveSec=5min" in out and "Type=oneshot" in out
