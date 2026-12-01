# Fiche modèle : thèmes du jour

Détails techniques, circuit de promotion et commandes : [mlops.md](mlops.md).

## Ce que fait le modèle

Chaque demi-heure, il regroupe les articles de presse des dernières 24 h en **thèmes** (sujets traités par plusieurs articles), nomme chaque thème par ses mots-clés, et range chaque article et chaque thème dans une des 11 **rubriques** fixes de la gazette (depuis v2). Les thèmes en vigueur (vue `themes_courants`) alimenteront la gazette (TD 7).

| Étape | Choix |
|---|---|
| Représentation | `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`, révision `e8f8c21`, sur `titre. résumé`, vecteurs de 384 nombres, CPU |
| Regroupement | HDBSCAN (scikit-learn), sans nombre de groupes fixé ; les articles isolés sont classés en bruit |
| Nommage | c-TF-IDF : les 5 mots les plus discriminants du groupe, les 3 premiers forment le nom |
| Rubriques | 11 rubriques décrites en quelques mots ; l'article va à la description la plus proche, le thème à la rubrique majoritaire (sans entraînement) |
| Entraînement | Aucun : modèle pré-entraîné, pas de fine-tuning. Une « version » = modèle + paramètres de regroupement et de nommage |

Ce qu'il ne fait pas : il ne résume pas les articles, il ne juge pas leur importance, il ne suit pas un thème d'un jour à l'autre.

## Données

- **Entrée** : `articles_propres` (couche silver), articles publiés (ou, à défaut, récupérés) dans les 24 dernières heures, environ 250 à 320 par fenêtre.
- **Sources** : 8 journaux américains (NYT, WSJ, Washington Post, New York Post, Los Angeles Times, Houston Chronicle, Seattle Times, Plain Dealer), flux RSS. Tous en anglais.
- **Nettoyage en amont** : règles R01 à R14 (publicité, jeux, horoscopes, bons plans, doublons, articles périmés), voir [qualite.md](qualite.md).
- **Traçabilité** : chaque run garde la fenêtre, le nombre d'articles et l'empreinte exacte de l'entrée (`runs.entree_hash`).

## Métriques et seuils

| Métrique | Seuil (recalé si franchi) | Dérive (revue si 2 jours de suite) | Version v1, 1er déc. |
|---|---|---|---|
| Silhouette (cosinus, hors bruit) | min 0,10 | min 0,15 | 0,18 à 0,22 |
| Part de bruit | max 0,80 | max 0,65 | 55 à 60 % |
| Part du plus gros thème | max 0,25 | | 14 à 32 % |
| Nombre de thèmes | 5 à 40 | | 11 à 16 |
| Relecture humaine (articles bien placés sur 10) | suivie, pas bloquante | | 6/10 (run 16) |

Seuils dans `config/evaluation.yaml`. Un run recalé ne remplace pas les thèmes en vigueur.

## Limites connues

- **Beaucoup de bruit** : 55 à 60 % des articles n'ont pas de thème avec v1. Ce sont surtout de vraies informations isolées (faits divers locaux, people), pas des déchets. La gazette ne doit pas en conclure qu'ils sont sans intérêt.
- **Thèmes mélangés** : deux sujets proches dans l'espace des vecteurs peuvent fusionner (le 1er décembre : décorations de Noël de la Maison-Blanche et visite de Kim Jong-un en Chine).
- **Un sujet peut écraser les autres** : les jours de match, un thème sportif dépasse 25 % des articles classés (Browns, 30 novembre) et le run est recalé avec v1.
- **Rubriques approximatives** : l'affectation repose sur la proximité avec une description de quelques mots. Erreurs vues le 30 novembre : décorations de Noël de la Maison-Blanche rangées en food, vols retardés par la tempête en science. Les rubriques business, tech et food sont petites (6 à 9 articles par jour).
- **Noms de thèmes bruts** : trois mots-clés en minuscules (« browns / watson / deshaun »), pas une phrase.
- **Biais des sources** : la presse régionale (Plain Dealer, Seattle Times) pèse lourd et apporte beaucoup de sujets locaux ; tous les journaux sont américains et anglophones.
- **Silhouette en grande dimension** : avec 384 dimensions, les distances se ressemblent ; la silhouette reste basse même pour des groupes que la relecture juge bons. Elle sert à comparer des versions entre elles, pas à juger dans l'absolu.

## Relecture humaine

Run 16 (v1), 1er décembre 2026 : **6 articles sur 10 bien placés** (relu par Vince). Avis du relecteur : les thèmes sont des « sujets du jour » trop fins et trop mêlés pour une gazette ; il attend plutôt des rubriques stables (divertissement, politique, économie, tech, cuisine, santé, mode de vie, science). Suite donnée : les 11 rubriques fixes de v2 (sa liste, plus sports, world et crime).

## Qui décide d'une promotion

| Décision | Qui | Comment |
|---|---|---|
| Proposer une version | tout membre de l'équipe | PR qui modifie `config/clustering.yaml`, avec `bin/snapshot` |
| Valider techniquement | la CI | évaluation sur les articles d'hier : recalée, la PR ne peut pas être fusionnée |
| Accepter la version | un autre membre de l'équipe | relecture et merge de la PR |
| Mettre en production | le pipeline, automatiquement | après déploiement (`bin/deploy`, automatique sur le poste où le minuteur est installé, si la CI de `main` est verte), évaluée sur les 24 dernières heures puis promue si elle passe les seuils (`par_qui = deploiement:<sha>`) |
| Revenir en arrière | tout membre de l'équipe, en cas de problème | `themes.registry retour-arriere --par <prenom> --raison "..."`, tracé dans `promotions` |
| Changer les seuils | l'équipe, ensemble | PR sur `config/evaluation.yaml` |

## Historique des versions

| Version | Paramètres | En service | Par | Raison |
|---|---|---|---|---|
| v1 | `min_cluster_size` 5, `min_samples` 3 | 1er décembre 2026, 15 h 12 à 15 h 58 (Paris), puis le temps du test de retour arrière | init | première version du registre (TD 5) |
| v2 | `min_samples` 2, 11 rubriques | depuis le 1er décembre 2026, 15 h 58 (Paris), run d'évaluation 19 | deploiement:28f5bb4, puis Vince après le test de retour arrière | moins de bruit (48 %), reste sous la borne du plus gros thème les jours de match, rubriques demandées à la relecture |
