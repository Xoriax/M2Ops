# Pièges des flux et choix de l'orchestrateur

Observations faites le 30 novembre 2026 sur nos 8 sources, toutes en RSS 2.0. Deux d'entre elles servent de démonstration : leurs flux sont enregistrés dans `tests/fixtures/` et vérifiés par `tests/test_recorded_feeds.py`.

## Wall Street Journal

| Piège | Réponse |
|---|---|
| Le lien porte `?mod=rss_worldnews` | Paramètre retiré de l'URL canonique, lien d'origine gardé dans `payload` |
| Le `guid` (`WP-WSJ-...`) n'est pas le lien | La clé est `(source, lien)`, pas le `guid` |
| Trois articles en double dans un même flux | Un seul fichier écrit, le doublon est compté dans `ignores` |
| Aucune rubrique | `rubrique` vide |
| Articles vieux de plusieurs mois encore dans le flux | `publie_le` conservé, `is_recent` calculé dans le silver |

## New York Times

| Piège | Réponse |
|---|---|
| Ni `ETag` ni `Last-Modified` : le flux est retéléchargé à chaque passage | L'idempotence repose sur la clé, pas sur le 304 |
| Des noms de personnes dans les catégories | Schéma `nyt_per` écarté |
| Auteurs, crédits et images dans chaque entrée | Liste blanche du `payload` |

## Ailleurs

- Sans `ETag` ni `Last-Modified` : New York Times, Washington Post, Los Angeles Times, Houston Chronicle.
- Seattle Times met plusieurs rubriques dans une seule catégorie, séparées par des virgules. On la garde telle que reçue.
- Los Angeles Times gardait en novembre des articles d'octobre 2024.
- RSS et Atom nomment autrement les mêmes choses (`pubDate` et `updated`, `description` et `summary`, `guid` et `id`). `feedparser` unifie ces noms. Aucune de nos sources n'étant en Atom, ce format est testé sur une fixture écrite à la main.

## Pourquoi Cronicle

- Décrit en code : `infra/cronicle/bootstrap_event.py` réécrit le planning à chaque démarrage.
- Relançable : bouton « Run Now », historique et journaux de chaque run.
- Pas de socket Docker, contrairement à Ofelia.
- Plus léger qu'Airflow pour un seul job, plus lisible qu'un crontab.

La collecte tourne toutes les 30 min, à chaque heure pile et demie : c'est la borne basse des 30 à 60 min jugées raisonnables pour la presse. Un verrou Postgres empêche deux collectes simultanées.
