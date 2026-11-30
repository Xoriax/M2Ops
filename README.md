# M2Ops : La Gazette

Veille presse quotidienne : collecte toutes les 30 min de la presse americaine (PQN et PQR) via des flux RSS officiels, puis publication d'un resume des themes abordes. Ce depot contient le socle : collecteur, planificateur (Cronicle), Postgres, CI.

On ne garde que titre, extrait, lien et date. Jamais le texte integral, jamais de donnees personnelles.

## Lancer (deux commandes)

```
git clone https://github.com/Xoriax/M2Ops.git && cd M2Ops
bin/dev
```

`bin/dev` cree `.env` depuis `.env.example` au premier lancement, construit l'image et demarre Cronicle + Postgres. Prerequis : Docker (avec Compose).

- Interface Cronicle : http://localhost:3012 (utilisateur `admin`, mot de passe `CRONICLE_ADMIN_PASSWORD` du `.env`). L'evenement "Gazette : collecte toutes les 30 min" est cree automatiquement ; "Run Now" pour lancer une collecte tout de suite.
- Resultats : `data/articles_bruts/` (un JSON par item), table Postgres `sources`, `data/silver/` (CSV deduplique), `data/state/last_run.json`. Champs decrits dans [docs/donnees.md](docs/donnees.md).

## Tester

```
bin/test                                   # lint (ruff) + tests, hors ligne
RUN_LIVE=1 bin/test                        # + derniere news des 8 sources, en ligne
```

Sans Docker : `pip install -r requirements-dev.txt && python -m pytest` (les tests Postgres sont ignores sans `DATABASE_URL`).

## Organisation

```
config/sources.csv   catalogue des sources (name, type, region, feed_url)
src/collector/       fetch, normalize, storage, registry (table sources), db, collect, check_feeds, alert
tests/               tests et fixtures (flux RSS/Atom d'exemple)
infra/cronicle/      entrypoint et evenement planifie
infra/db/migrations/ migrations SQL versionnees
docs/                cadrage, donnees, pieges des flux, CI/CD
bin/                 dev, test
```

Commandes utiles : `docker compose exec cronicle python -m collector.check_feeds` (verifie les 8 flux), `docker compose exec cronicle python -m collector.collect` (collecte manuelle). Etat des sources : `docker compose exec postgres psql -U gazette -c "SELECT * FROM sources"`.

## Alertes

Renseigner `ALERT_WEBHOOK_URL` dans `.env` (webhook entrant Discord, Slack, Mattermost ou Teams) : un message est envoye si une source passe en sommeil (3 echecs), se reveille, ou si la collecte echoue. Pas de SMTP.

## Contribuer

Voir [CONTRIBUTING.md](CONTRIBUTING.md). CI/CD : [docs/ci-cd.md](docs/ci-cd.md).
