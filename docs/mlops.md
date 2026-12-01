# Thèmes du jour : modèle, runs, évaluation, versions (TD 5 et 6)

À partir des articles propres des dernières 24 h, le pipeline vectorise, regroupe, nomme les groupes et stocke les thèmes avec leurs articles. Chaque exécution est un **run** tracé : données, paramètres, métriques, artefacts. Depuis le TD 6, chaque run est évalué (seuils et dérive), les paramètres viennent du registre des versions, et un changement de paramètres passe par une PR, la CI et une promotion tracée. Fiche modèle : [fiche-modele.md](fiche-modele.md).

## La chaîne

```
collecte (toutes les 30 min) -> qualité (silver) -> themes.pipeline (gold)
```

`python -m themes.pipeline` est lancé par Cronicle après chaque passage qualité (événement `gazettethemes`, chaîné à `gazettequalite`, que le passage réussisse ou non : un contrôle faux n'empêche pas les thèmes). On ne le lance pas à la main.

| Étape | Code | Ce qu'elle fait |
|---|---|---|
| Fenêtre | `themes/pipeline.py` `load_window` | Articles de `articles_propres` publiés (ou, à défaut, récupérés) dans les `fenetre_h` dernières heures |
| Vecteurs | `themes/embed.py` | `titre. resume` vers un vecteur de 384 nombres, normalisé. Cache : table `embeddings` |
| Regroupement | `themes/cluster.py` `cluster` | HDBSCAN. Label `-1` : bruit, l'article ne se rattache à aucun thème |
| Nommage | `themes/cluster.py` `keywords` | c-TF-IDF : les 5 mots les plus discriminants du groupe, les 3 premiers forment le nom |
| Rubriques | `themes/cluster.py` `sections` | Chaque article va à la rubrique fixe la plus proche (11 rubriques), chaque thème à la rubrique majoritaire de ses articles (depuis v2) |
| Évaluation | `themes/evaluate.py` `judge` | Seuils et dérive de `config/evaluation.yaml` : verdict `accepte`, `recale` ou `revue` (TD 6) |
| Stockage | `themes/pipeline.py` `run` | `themes`, `articles_themes` (sauf run recalé), artefacts dans `data/runs/<id>/`, puis le run passe à `ok` |

## Modèle

| | |
|---|---|
| Modèle | [`sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`](https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2) |
| Version | révision Hugging Face `e8f8c211226b894fcb81acc59f3b34ba3efd5f42`, fixée dans `config/clustering.yaml` |
| Où | téléchargé à la construction de l'image (`HF_HOME=/opt/hf`), puis `HF_HUB_OFFLINE=1` : un run ne télécharge jamais rien |
| Coût | CPU, quelques secondes pour quelques centaines d'articles sans cache ; le run 1, tout en cache, a pris 0,12 s. Pas de clé d'API, pas de fine-tuning |

Pourquoi lui : léger, il tourne sur CPU en quelques secondes, et il est multilingue (les sources sont anglophones aujourd'hui, une source française n'imposerait pas de changer de modèle).

Le cache est indexé par `(article_id, modele, modele_revision)` et garde l'empreinte du texte : un vecteur n'est recalculé que s'il manque pour cette version du modèle ou si le titre ou le résumé a changé. Changer de révision recalcule tout, sans écraser les vecteurs de l'ancienne.

## Regroupement : pourquoi HDBSCAN

Comparaison du 1er décembre 2026 (11 h 30, Paris) sur les 268 articles des dernières 24 h, même vecteurs pour les trois (`python -m themes.comparer`) :

| Méthode | Principe | Thèmes | Taille médiane | Bruit | Silhouette |
|---|---|---|---|---|---|
| KMeans | on fixe k (ici le meilleur entre 5 et 40 : 40) | 40 | 6,5 | 0 % | 0,09 |
| **HDBSCAN** | trouve seul le nombre de groupes, accepte le bruit | 11 | 10 | 60 % | 0,22 |
| BERTopic | toute la chaîne (UMAP, HDBSCAN, c-TF-IDF) | 14 | 13 | 21 % | 0,11 |

- **KMeans** force chaque article dans un groupe : un groupe « theft / war / album » mêle une pièce aux enchères, la BO de GTA VI et un t-shirt en promo. Et il faut choisir k, qu'on ne connaît pas d'un jour à l'autre.
- **BERTopic** a moins de bruit mais des groupes plus larges et moins cohérents (« health / council / medina », 35 articles hétéroclites). La réduction UMAP ajoute du hasard et une couche de paramètres de plus à expliquer.
- **HDBSCAN** : pas de k, et une journée d'actualité contient beaucoup de sujets isolés qui ne forment pas de thème. Les déclarer bruit est honnête. Ses groupes sont les plus nets (meilleure silhouette). Le prix : 60 % de bruit, à discuter au TD 6.

Sur des vecteurs normalisés, la distance euclidienne de HDBSCAN suit le cosinus : pas besoin de changer de métrique.

## Paramètres : `config/clustering.yaml`

Depuis le TD 6, ce fichier est la **configuration proposée** : le pipeline tourne avec la version en production dans le registre. Le fichier ne prend effet qu'après évaluation et promotion (voir « Circuit de promotion »).

| Paramètre | Valeur | Effet |
|---|---|---|
| `fenetre_h` | 24 | Fenêtre de données |
| `articles_min` | 20 | En dessous, le run est tracé `saute` et aucun thème n'est écrit |
| `texte` | `{titre}. {resume}` | Texte vectorisé |
| `hdbscan.min_cluster_size` | 5 | Taille minimale d'un thème |
| `hdbscan.min_samples` | 3 | Plus il est haut, plus HDBSCAN est prudent (plus de bruit) |
| `hdbscan.cluster_selection_method` | `eom` | Groupes stables plutôt que feuilles fines |
| `nommage.n_mots`, `n_mots_nom` | 5, 3 | Mots-clés gardés, mots repris dans le nom |
| `nommage.mots_vides` | said, says, new... | Ajoutés aux mots vides anglais de scikit-learn |

Toute modification du fichier change `config_version` (début du sha256 du fichier), enregistrée dans chaque run.

## Ce qu'un run trace

| Quoi | Où |
|---|---|
| Données | `runs.fenetre_debut`, `fenetre_fin`, `n_articles`, `entree_hash` (sha256 des id et textes, triés par id : deux runs au même hash ont vu exactement la même entrée) |
| Modèle | `runs.modele`, `runs.modele_revision` |
| Paramètres | `runs.params` (JSON : fenêtre, texte, hdbscan, nommage, `config_version`) |
| Code | `runs.code_version` : sha du commit (`git describe` en local via `bin/dev`, sha complet dans l'image de la CI) |
| Métriques | `runs.metriques` : `n_themes`, `taille_mediane`, `part_bruit`, `silhouette` (cosinus, hors bruit), `n_articles`, `embeddings_calcules` |
| Artefacts | `runs.artefacts` : `data/runs/<id>/themes.json` (thèmes nommés et leurs titres) et `affectations.csv` (chaque article et son thème, vide si bruit) |
| Résultat | `themes` (run_id, rang, nom, mots_cles, taille) et `articles_themes` (run_id, article_id, theme_id, probabilite) |
| Statut | `en_cours`, puis `ok`, `saute` ou `echec` (avec `erreur`). Un run en échec ne touche pas aux thèmes en vigueur |

Le run est créé **avant** le calcul : un plantage laisse donc une trace. Les thèmes et le passage à `ok` sont écrits dans la même transaction. Un verrou Postgres empêche deux runs simultanés.

### Mémoire et runs interrompus

Par défaut, Cronicle arrête un job qui dépasse 1 Gio. L'événement `gazettethemes` a sa propre limite, **3 Gio** (`THEMES_MEMORY_LIMIT` dans `infra/cronicle/bootstrap_event.py`). Mesure du 1er décembre 2026, vrai modèle sur des textes fictifs d'environ 600 caractères : pic de 841 Mio au chargement du modèle, puis 1 096 Mio pour 400 articles et 1 099 Mio pour 1 000 articles sur toute la chaîne.

Panne du 1er décembre 2026 : au premier passage après le déploiement, Cronicle a arrêté le run 1 (`Exceeded memory limit of 1 GB`) avant l'écriture du cache des vecteurs. Un run dont tous les vecteurs sont déjà en cache ne charge pas le modèle : sa réussite ne prouve pas que la limite suffit.

Un processus arrêté de l'extérieur (mémoire, délai, redémarrage) ne peut ni noter son échec ni alerter : son run reste `en_cours`. Le run suivant, une fois le verrou pris et **avant** de charger le modèle, le passe en `echec` et envoie une alerte sur le webhook. L'alerte arrive donc au passage suivant, 30 minutes plus tard au maximum si la collecte tourne. Elle n'est envoyée qu'une fois : si l'envoi échoue, il reste le statut en base et le journal Cronicle.

Pourquoi une table `runs` plutôt que MLflow : Postgres est déjà là, rien à ajouter au déploiement, et `themes.run_id` relie directement les thèmes en base au run qui les a produits. MLflow apporterait une interface de comparaison, utile quand on testera plusieurs modèles.

## Où regarder

```sh
docker compose exec postgres psql -U gazette
```

```sql
-- Les derniers runs
SELECT id, debut, statut, n_articles, left(entree_hash, 12) AS entree, code_version,
       metriques->>'n_themes' AS themes, metriques->>'part_bruit' AS bruit, metriques->>'silhouette' AS silhouette
FROM runs ORDER BY id DESC LIMIT 10;

-- Les thèmes en vigueur (ceux du dernier run ok) et le run qui les a produits
SELECT run_id, rang, nom, taille, mots_cles FROM themes_courants ORDER BY rang;

-- Les articles d'un thème
SELECT a.titre, a.source, at.probabilite
FROM articles_themes at JOIN articles_propres a ON a.id = at.article_id
WHERE at.theme_id = 42 ORDER BY at.probabilite DESC;

-- Deux runs ont-ils vu les mêmes données avec les mêmes paramètres ?
SELECT id, entree_hash, params->>'config_version', modele_revision, metriques FROM runs WHERE id IN (1, 2);
```

Aussi : le journal Cronicle de l'événement « Gazette : thèmes du jour » (une ligne JSON `"event": "themes"` par run) et `data/runs/<id>/themes.json`.

## Thèmes du jour : 1er décembre 2026, run 1

Run 1, lancé par la chaîne Cronicle à 11 h 32 (Paris) : 268 articles, entrée `9f5fb7526ecd...`, modèle à la révision `e8f8c21`, 11 thèmes, taille médiane 10, bruit 60 %, silhouette 0,22. Artefacts : `data/runs/1/`.

| Rang | Thème | Articles |
|---|---|---|
| 1 | storm / earthquake / southern | 21 |
| 2 | netanyahu / iran / israel | 13 |
| 3 | browns / watson / deshaun | 12 |
| 4 | prince / trial / court | 12 |
| 5 | christmas / kim / jong | 10 |
| 6 | ohio / girls / basketball | 10 |
| 7 | dead / crash / shooting | 7 |
| 8 | lakers / doncic / luka | 6 |
| 9 | police / blotter / driver | 6 |
| 10 | john / stamos / hunting | 5 |
| 11 | medina / council / data | 5 |

Ce qu'on voit déjà : la tempête et le séisme en Californie forment un seul thème « catastrophes naturelles » ; « christmas / kim / jong » mêle les décorations de la Maison-Blanche et la visite de Kim Jong-un en Chine ; « prince / trial / court » est un thème « justice » assez large.

## Pour le TD 6

Qu'est-ce qu'un « bon » regroupement ? La silhouette préfère HDBSCAN, mais 60 % des articles n'ont pas de thème, et deux thèmes sur onze mélangent des sujets. Pistes à évaluer : jugement humain sur un échantillon, stabilité d'un run à l'autre (même entrée à 30 min d'écart), effet de `min_samples` sur le bruit.

## Rubriques (v2)

La relecture du run 16 (6 articles sur 10 bien placés) a montré que les « sujets du jour » seuls ne suffisent pas à une gazette : le lecteur attend des rubriques stables. Depuis v2, au-dessus du regroupement :

- 11 rubriques fixes dans `config/clustering.yaml` (`rubriques.liste`) : entertainment, politics, business, tech, food, health, lifestyle, science, sports, world, crime. Sports, world et crime ont été ajoutées à la liste de départ : sans elles, au moins 31 articles de sport et 28 de faits divers ou de justice tombaient dans des rubriques fausses (sport rangé en « food »).
- Chaque article (bruit compris) va à la rubrique dont la description est la plus proche (cosinus, même modèle que les articles, sans entraînement). Table `articles_rubriques` (run, article, rubrique, score).
- Chaque thème prend la rubrique majoritaire de ses articles (`themes.rubrique`).
- La répartition est dans les métriques du run (`metriques->'rubriques'`). Les descriptions font partie de la version : les changer passe par une PR.
- Vue `articles_courants` : tous les articles du run en vigueur, avec rubrique et thème (vide si bruit). C'est la matière de la gazette (TD 7).

Les versions sans rubriques (v1) tournent toujours : un retour arrière vers v1 laisse les rubriques vides.

Sur les articles du 30 novembre : sports 51, crime 37, entertainment 35, politics 34, science 25, world 19, health 15, lifestyle 13, tech 9, food 9, business 6. Erreurs repérées : « christmas / melania » rangé en food, « travel / flights » en science (vols retardés par la tempête).

## Évaluation de chaque run (TD 6)

Pas de vérité terrain : on juge un regroupement sur des métriques internes, des garde-fous et une relecture humaine.

**Ce qu'on peut mesurer** : la cohésion des groupes (silhouette), la part d'articles sans thème (bruit), le nombre et la taille des thèmes, la part du plus gros thème. **Ce qu'on ne peut pas mesurer automatiquement** : qu'un thème corresponde à un vrai sujet pour un lecteur, qu'un nom soit compréhensible, qu'un article isolé méritait un thème. D'où la relecture.

Après le regroupement, `themes/evaluate.py` compare les métriques à `config/evaluation.yaml` :

| Verdict | Quand | Thèmes en base | Alerte |
|---|---|---|---|
| `accepte` | aucune borne franchie | écrits, deviennent les thèmes en vigueur | non |
| `recale` | une borne de `seuils` franchie | **non écrits** : les thèmes en vigueur restent ceux du run précédent | oui |
| `revue` | seuils tenus, mais une borne de `derive` franchie `jours` jours de suite | écrits | oui, demande une relecture ou un ajustement |

Garde-fous retenus (relevés sur les runs du 1er décembre : silhouette 0,18 à 0,22, bruit 55 à 60 %, plus gros thème 14 à 32 % des articles classés) :

| Métrique | Borne | Pourquoi |
|---|---|---|
| `silhouette` | min 0,10 | En dessous, les groupes se distinguent à peine |
| `part_bruit` | max 0,80 | 8 articles sur 10 sans thème : le regroupement n'a rien trouvé |
| `part_plus_gros` | max 0,25 | Pas un thème géant qui avale le quart des articles classés |
| `n_themes` | 5 à 40 | Une gazette de 2 thèmes, ou de 60, n'est pas lisible |

Dérive (`derive`, 2 jours de suite, jours de Paris) : bruit au-dessus de 0,65 ou silhouette sous 0,15. La presse change de sujets tous les jours : un seul jour hors bornes vient de l'actualité, deux jours de suite demandent un regard humain. Le pipeline compare au dernier run évalué de chaque jour précédent (`daily_history`). Le détail (bornes franchies, valeurs) est dans `runs.evaluation`.

Constat du premier jour : la configuration v1 franchit la borne du plus gros thème les jours de match (Browns : 28 % le 30 novembre, 32 % au run 2). La version `min_samples: 2` reste sous la borne sur les mêmes données (22 %), voir « Circuit de promotion ».

### Relecture humaine

```sh
docker compose exec -it cronicle python -m themes.relecture --par <prenom>          # 10 articles du run en vigueur
docker compose exec cronicle python -m themes.relecture --par <prenom> --bilan      # résultat
```

Tire 10 articles classés (tirage fixé par le numéro de run : le relancer montre le même échantillon), les montre avec leur thème, et enregistre « bien placé : oui/non » dans la table `relectures` (run, article, thème, réponse, qui, quand).

## Registre des versions

Une **version** = un modèle (nom et révision) et ses paramètres. Tables :

- `versions_modele` : `version` (v1, v2...), `config_hash`, `modele`, `modele_revision`, `params`, `code_version` (commit qui l'a livrée), `statut` (`candidat`, `production`, `archivee`, `recalee`), `run_id` (run d'évaluation), `promue_le`, `par_qui`. Un index unique garantit **une seule version en production**.
- `promotions` : le journal. Chaque changement de version en service (`init`, `promotion`, `retour_arriere`), de quelle version vers laquelle, par qui, pourquoi.
- `runs.version` : la version qui a produit chaque run.

Le pipeline lit la version en production au démarrage (`registry.production_config`) : les paramètres ne sont plus lus directement dans le fichier.

« Quelle version tourne ce matin, avec quels paramètres ? »

```sql
SELECT version, params, promue_le, par_qui FROM version_en_service;
```

Ou : `docker compose exec cronicle python -m themes.registry etat` (versions et journal).

## Circuit de promotion

Changer un paramètre ou le modèle, c'est une PR. Personne ne modifie la production à la main.

```
1. branche + PR     config/clustering.yaml modifié, bin/snapshot (articles d'hier -> eval/snapshot.jsonl.gz)
2. CI (PR)          lint, tests, puis python -m themes.evaluate verifier : la configuration candidate est
                    évaluée sur les articles d'hier avec les seuils ; recalée, la PR est rouge
3. revue + merge    la PR verte est relue et fusionnée dans main
4. CI (main)        image construite et publiée (tag horodaté + sha)
5. déploiement      bin/deploy, lancé par un minuteur sur le poste : seulement si la CI de ce commit de main est verte
6. promotion        au run de thèmes suivant, themes.pipeline voit une configuration inconnue du registre :
                    elle est enregistrée (candidat) puis évaluée sur les dernières 24 h ;
                    acceptée -> promue (par_qui = deploiement:<sha>), l'ancienne est archivée ;
                    recalée -> statut recalee, alerte, la production ne change pas
```

Pourquoi un snapshot : GitHub ne voit pas la base Postgres locale. `bin/snapshot` exporte les articles d'hier **avec leurs vecteurs** (moins de 400 Ko compressés) : la CI évalue en quelques secondes sans télécharger le modèle. Si la PR change de modèle, la CI recalcule les vecteurs avec le nouveau.

Une configuration déjà connue du registre n'est jamais re-promue automatiquement : après un retour arrière, le fichier livré désigne toujours la version écartée, mais elle reste écartée.

### Déploiement automatique (`bin/deploy`)

La pile tourne sur un poste : GitHub ne peut pas la redémarrer. C'est donc le poste qui vient chercher la nouvelle version. `bin/deploy` ne fait rien hors de `main` ou avec des modifications locales. La version déployée est notée dans `data/state/deploy_sha` : le script redéploie dès que `origin/main` en diffère, même si on a fait `git pull` avant. Il enchaîne :

1. **CI du commit visé** (`infra/deploy/ci_gate.py`, API publique de GitHub, sans jeton) : le dernier run du workflow `CI` déclenché par le push sur `main` doit être réussi, image comprise. CI en cours : on attend le passage suivant. CI rouge, ou API illisible : rien ne change et le script sort en erreur. `--force` redéploie la version en place mais ne contourne pas ce contrôle.
2. **Mise à jour du dépôt et construction de l'image** : les conteneurs en service continuent de tourner. Si la construction échoue, rien n'est redémarré et la version n'est pas notée : nouvel essai au passage suivant.
3. **Redémarrage au calme** : entre les minutes 3 et 26 ou 33 et 56, et quand aucune collecte, passage qualité ou run de thèmes ne tient son verrou Postgres (si Postgres ne répond pas, la pile est considérée comme libre). Après 20 minutes sans moment libre, le script abandonne et réessaiera.

#### Installer le déploiement sans geste manuel (Linux)

À faire une fois, depuis `main` à jour :

```sh
bin/deploy-auto installer    # minuteur systemd de l'utilisateur, toutes les 5 min
bin/deploy-auto etat         # prochain passage et journal des derniers déploiements
bin/deploy-auto retirer
```

Après l'installation, un merge dont la CI est verte arrive en production sans commande : déploiement dans les minutes qui suivent la fin de la CI, puis évaluation et promotion au run de thèmes suivant.

Limites :

- le poste doit être allumé, la session ouverte et Docker démarré ;
- le dépôt déployé est le dépôt de travail : tant qu'il est sur une autre branche que `main` ou contient des modifications, rien n'est déployé ;
- un échec n'envoie pas d'alerte : il se lit avec `bin/deploy-auto etat` ;
- le minuteur n'existe que pour Linux. Sur un poste Windows, `bin/deploy` se lance à la main ou avec un planificateur à configurer (non testé) ;
- `bin/dev` ne met pas à jour `data/state/deploy_sha`.

Le déploiement sur Azure est prévu et remplacera ce mécanisme (la CI publiera l'image et la plateforme la déploiera).

Pas de tâche Cronicle pour ça : il faudrait donner au conteneur l'accès au démon Docker, c'est-à-dire le contrôle de la machine depuis une interface web.

## Retour arrière

```sh
docker compose exec cronicle python -m themes.registry retour-arriere --par <prenom> --raison "<pourquoi>" --relancer
docker compose exec cronicle python -m themes.registry promouvoir v2 --par <prenom> --raison "<pourquoi>" --relancer
```

`retour-arriere` remet en service la version qui tournait avant l'actuelle (lue dans le journal `promotions`), archive l'actuelle et trace le changement. `promouvoir` remet une version précise. `--relancer` lance un run tout de suite avec la version remise en service (sinon : au prochain passage, dans 30 min au plus). Le test automatique (`tests/test_evaluation.py`) fait l'aller-retour v1, v2, v1, v2 et vérifie le journal et les paramètres lus par le pipeline.

### Exécuté le 1er décembre 2026

Après le merge de la PR #15 et `bin/deploy`, la chaîne Cronicle (qualité puis thèmes) a enregistré v2, l'a évaluée (run 19 : 16 thèmes, bruit 50 %, plus gros thème 11 %, `accepte`) et promue. Puis l'aller-retour, à la main :

```
$ python -m themes.registry retour-arriere --par Vince --raison "test du retour arriere (TD 6)" --relancer
[registre] retour arriere : v2 -> v1
-> run 20 en v1 : 13 thèmes, bruit 56 %, sans rubriques (v1 n'en a pas)
$ python -m themes.registry promouvoir v2 --par Vince --raison "fin du test : retour a la version actuelle (TD 6)" --relancer
[registre] promotion : v1 -> v2
-> run 21 en v2 : 16 thèmes, bruit 50 %, 11 rubriques
```

Journal `promotions` (heures UTC) :

```
2026-12-01 14:12  init           - -> v1  par init : premiere version du registre
2026-12-01 14:58  promotion      v1 -> v2  par deploiement:28f5bb4 : run 19 accepte apres deploiement
2026-12-01 14:58  retour_arriere v2 -> v1  par Vince : test du retour arriere (TD 6)
2026-12-01 14:58  promotion      v1 -> v2  par Vince : fin du test : retour a la version actuelle (TD 6)
```

Pendant le retour arrière, l'image livrée contenait toujours la configuration v2 : elle n'a pas été re-promue, le registre l'avait déjà vue.

### Rejoué le 1er décembre 2026 sur un second poste (Linux)

Chaque poste a sa propre base : les numéros de runs, les chiffres et le journal ci-dessous sont indépendants de ceux de la section précédente.

**Créer la version précédente sur un registre vide.** La première configuration vue devient la référence (`init`). Un déploiement direct de la configuration v2 l'aurait enregistrée comme seule version, sans retour arrière possible. Sur ce poste, la configuration du TD 5 a donc été enregistrée en premier, entre le déploiement et le passage Cronicle suivant :

```sh
git show 97542a2:config/clustering.yaml > data/v1-clustering.yaml
bin/deploy --force
docker compose exec -e CLUSTERING_CONFIG=data/v1-clustering.yaml cronicle python -m themes.pipeline
```

La configuration livrée a ensuite été évaluée au run 7 (`accepte`) et promue en v2.

**Aller-retour**, avec `--relancer` :

```sh
docker compose exec cronicle python -m themes.registry retour-arriere --par Xoriax --raison "test du retour arriere (TD 6)" --relancer
docker compose exec cronicle python -m themes.registry promouvoir v2 --par Xoriax --raison "fin du test : retour a la version actuelle (TD 6)" --relancer
```

| Run | Heure (Paris) | Version | Verdict | Articles | Thèmes | Bruit | Plus gros thème | Silhouette |
|---|---|---|---|---|---|---|---|---|
| 6 | 16:22 | v1 (création) | `accepte` | 283 | 11 | 57,2 % | 19,0 % | 0,187 |
| 7 | 16:28 | v2 (évaluation avant promotion) | `accepte` | 282 | 14 | 46,8 % | 16,0 % | 0,161 |
| 8 | 16:30 | v2 (passage Cronicle) | `accepte` | 317 | 15 | 48,9 % | 11,7 % | 0,169 |
| 9 | 16:43 | v1 (retour arrière) | `accepte` | 311 | 13 | 60,5 % | 16,3 % | 0,212 |
| 10 | 16:43 | v2 (remise en service) | `accepte` | 311 | 15 | 49,5 % | 12,1 % | 0,174 |

Journal `promotions` (heures UTC) :

```
2026-12-01 15:22  init           - -> v1  par init : premiere version du registre
2026-12-01 15:28  promotion      v1 -> v2  par deploiement:0dac3bc : run 7 accepte apres deploiement
2026-12-01 15:43  retour_arriere v2 -> v1  par Xoriax : test du retour arriere (TD 6)
2026-12-01 15:43  promotion      v1 -> v2  par Xoriax : fin du test : retour a la version actuelle (TD 6)
```

Vérifié après chaque étape : la version en service et ses paramètres, puis les thèmes en vigueur (run 9 : 13 thèmes sans rubrique ; run 10 : 15 thèmes avec rubrique). À la fin, v2 est la seule version en production ; la vue `articles_courants` contient les 311 articles du run 10, répartis dans 11 rubriques, dont 157 dans un thème.

Les runs 9 et 10 ont la même empreinte d'entrée (`6f4c9b37b668e2c8`) : sur les mêmes textes, v2 laisse moins de bruit (49,5 % contre 60,5 %) et son plus gros thème est plus petit, mais sa silhouette est plus basse (0,174 contre 0,212, plus près du seuil de dérive de 0,15). Les métriques ne disent pas lequel des deux regroupements est le meilleur : aucune relecture humaine n'a encore été enregistrée sur ce poste.

## Horloge de la VM Docker

Le 1er décembre, chaque créneau de collecte a tourné 2 à 4 fois : l'horloge de la VM Docker (WSL2) avait 76 s d'avance sur Windows et reculait par à-coups, et Cronicle relançait la même minute. Correctif : `wsl --shutdown` puis relancer Docker Desktop. Garde-fou dans le code : un run de thèmes dont l'entrée et la version sont identiques au run précédent est ignoré (journal : `"statut": "ignore"`).
