# Thèmes du jour : modèle, paramètres, runs (TD 5)

À partir des articles propres des dernières 24 h, le pipeline vectorise, regroupe, nomme les groupes et stocke les thèmes avec leurs articles. Chaque exécution est un **run** tracé : données, paramètres, métriques, artefacts.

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
| Stockage | `themes/pipeline.py` `run` | `themes`, `articles_themes`, artefacts dans `data/runs/<id>/`, puis le run passe à `ok` |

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
