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
- Resultats : bronze `data/bronze/articles_bruts/` (un JSON par item), silver dans Postgres (`articles_propres`, `rejets`), rapport `data/rapports/qualite-<jour>.md`, themes du jour dans la vue `themes_courants` (runs traces dans `runs`, voir [docs/mlops.md](docs/mlops.md)), metriques http://127.0.0.1:9108/metrics, table `sources`, `data/state/last_run.json`. Champs decrits dans [docs/donnees.md](docs/donnees.md).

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
src/quality/         text, rules, pipeline (bronze vers silver), checks, report, metrics_server
src/themes/          embed (vecteurs + cache), cluster (HDBSCAN, mots-cles, metriques), pipeline (run trace),
                     evaluate (seuils, derive, CI), registry (versions, retour arriere), relecture, comparer
config/clustering.yaml modele et parametres proposes (en service : registre, voir docs/mlops.md)
config/evaluation.yaml seuils et regles de derive des themes
eval/                snapshot des articles d'hier pour l'evaluation en CI (bin/snapshot)
config/qualite.toml  regles d'exclusion et seuils
tests/               tests et fixtures (flux RSS/Atom d'exemple)
infra/cronicle/      entrypoint et evenements (collecte, puis qualite, puis themes)
infra/db/migrations/ migrations SQL versionnees
docs/                cadrage, donnees, qualite, mlops, fiche modele, pieges des flux, CI/CD
bin/                 dev, test, snapshot (avant une PR de modele), deploy (deploiement continu)
```

Commandes utiles : `docker compose exec cronicle python -m collector.check_feeds` (verifie les 8 flux), `docker compose exec cronicle python -m collector.collect` (collecte manuelle), `docker compose exec cronicle python -m quality.pipeline` (passage qualite, `--rejouer` apres un changement de regle), `docker compose exec cronicle python -m themes.comparer` (KMeans, HDBSCAN, BERTopic sur les dernieres 24 h). Etat des sources : `docker compose exec postgres psql -U gazette -c "SELECT * FROM sources"`.

## Alertes

Renseigner `ALERT_WEBHOOK_URL` dans `.env` (webhook entrant Discord, Slack, Mattermost ou Teams) : un message est envoye si une source passe en sommeil (3 echecs), se reveille, si la collecte echoue, ou si un controle de qualite change d'etat. Pas de SMTP.

## Contribuer

Voir [CONTRIBUTING.md](CONTRIBUTING.md). CI/CD : [docs/ci-cd.md](docs/ci-cd.md).
