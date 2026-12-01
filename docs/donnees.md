# Dictionnaire et contrat de données

## Architecture médaillon

| Couche | Où | Contenu |
|---|---|---|
| Bronze | `data/bronze/articles_bruts/` | Items tels que reçus, jamais réécrits |
| Silver | Postgres : `articles_propres`, `rejets` | Articles triés et normalisés, rejets avec leur règle |
| Gold | Postgres : `runs`, `themes`, `articles_themes` (cache : `embeddings`) ; `data/runs/<id>/` | Thèmes du jour et le run qui les a produits ([docs/mlops.md](mlops.md)). Éditions : TD suivants |

## Items bruts : `data/bronze/articles_bruts/<source>/<id>.json`

Un fichier par item. Un item déjà écrit pour `(source, lien)` n'est jamais réécrit : la première version reçue fait foi.

| Champ | Type | Description |
|---|---|---|
| `id` | texte | SHA-256 de `source` et `lien`. C'est le nom du fichier, donc la clé de déduplication. |
| `source` | texte | Nom de la source, comme dans `config/sources.csv`. |
| `lien` | texte | URL canonique : sans paramètres de tracking (`utm_*`, `mod`, `cmp`...) ni fragment. |
| `titre` | texte | Titre sans HTML. |
| `resume` | texte | Extrait sans HTML, 500 caractères au maximum, vide si absent. |
| `publie_le` | date ISO 8601 UTC ou `null` | Date annoncée par le flux. Jamais inventée. |
| `recupere_le` | date ISO 8601 UTC | Début de la collecte qui a écrit l'item. |
| `rubrique` | liste de textes | Catégories du flux, vide si absentes. Séparateurs laissés tels que reçus. |
| `payload` | objet | Valeurs telles que reçues : `title`, `link`, `id` (guid), `published`, `updated`, `tags`, plus `summary` nettoyé. |

`payload` est une liste blanche. N'y entrent jamais : texte intégral, auteur, crédits, images, commentaires. Les catégories de personnes du New York Times (`nyt_per`) sont écartées.

## Table `sources` (Postgres, migration `infra/db/migrations/001_sources.sql`)

| Colonne | Type | Description |
|---|---|---|
| `nom` | texte, clé primaire | Nom de la source. |
| `type` | `PQN` ou `PQR` | Presse nationale ou régionale. |
| `region` | texte | Zone couverte. |
| `url_flux` | texte | Adresse du flux. Si elle change dans le CSV, l'état de la source repart à zéro. |
| `actif` | booléen | Faux si la source est en sommeil ou désactivée à la main. |
| `derniere_reussite` | date ou `NULL` | Dernière collecte réussie (200 ou 304). |
| `echecs_consecutifs` | entier | Remis à 0 à chaque réussite. |
| `etag`, `last_modified` | texte ou `NULL` | En-têtes renvoyés à l'éditeur au passage suivant. |
| `en_sommeil_depuis` | date ou `NULL` | Mise en sommeil ou dernier essai de réveil raté. |
| `derniere_erreur` | texte ou `NULL` | Dernier message d'erreur. |

`config/sources.csv` décide quelles sources existent, la table garde leur état. `region`, `en_sommeil_depuis` et `derniere_erreur` complètent les colonnes demandées par le TD.

### Cycle de vie d'une source

1. Erreur transitoire (réseau, 5xx, 429) : 3 essais dans le même run, avec 1 s puis 4 s d'attente.
2. Échec final, 404 ou flux illisible : `echecs_consecutifs` augmente de 1.
3. À 3 échecs (`MAX_FAILURES`) : `actif = false` et alerte webhook.
4. Toutes les 6 h (`WAKE_AFTER_HOURS`) : un essai de réveil automatique, sans heure fixe. Réussi, la source redevient active et une alerte le signale. Raté, elle se rendort sans nouvelle alerte.
5. Si au moins deux sources, et plus de la moitié de celles essayées, ne donnent aucune réponse HTTP (réseau ou DNS probablement en panne de notre côté), leurs échecs ne sont pas comptés. Les réponses des autres sources sont enregistrées normalement, et les erreurs HTTP comptent toujours. Limite : si plusieurs éditeurs sont réellement injoignables en même temps et forment cette majorité, ils ne sont pas mis en sommeil tant que cela dure.

Si l'écriture d'un item brut échoue (disque plein, droits refusés), le passage s'arrête en erreur et l'alerte part si le webhook est configuré. La table `sources` n'est pas mise à jour pour ce passage : aucun échec n'est compté, et aucun nouvel `etag` n'est retenu.

Désactiver une source à la main, sans réveil automatique :

```sql
UPDATE sources SET actif = FALSE, en_sommeil_depuis = NULL WHERE nom = 'Seattle Times';
```

Si `data/bronze/articles_bruts/` est vidé mais pas la base, les 304 empêchent de retélécharger : `UPDATE sources SET etag = NULL, last_modified = NULL`.

## Silver (migration `infra/db/migrations/002_qualite.sql`)

### `articles_propres`

| Colonne | Description |
|---|---|
| `id` | Celui de l'item bronze |
| `source`, `lien` | Source (clé étrangère vers `sources`) et URL canonique, uniques ensemble |
| `titre`, `resume` | Sans HTML, encodage réparé, `resume` de 500 caractères au maximum |
| `publie_le` | UTC, `NULL` si le flux ne la donne pas |
| `recupere_le` | UTC, début de la collecte |
| `rubrique` | Liste de textes |
| `passage_id`, `traite_le` | Passage qualité qui a gardé l'article, et sa date |

### `rejets`

Mêmes colonnes sans `resume` ni `rubrique`, plus `regle` (voir `docs/qualite.md`), `detail` (ce qui a correspondu) et `doublon_de` (article gardé à la place).

### Suivi

- `passages` : date, entrés, gardés, rejetés, empreinte du fichier de règles.
- `controles` : résultat de chaque contrôle à chaque passage.
- `alertes_etat` : dernier état annoncé à l'équipe.

## Contrat

- **Fraîcheur :** collecte toutes les 30 min, qualité juste après. Alerte si aucune collecte n'a réussi depuis 2 h.
- **Traçabilité :** l'`id` d'un article propre ou rejeté est le nom de son fichier bronze, dont le `payload` garde le lien d'origine. `source` renvoie à `sources`. Le contrôle `C05` le vérifie à chaque passage.
- **Ce qu'on ne stocke pas :** texte intégral, auteurs, crédits, images, commentaires, profils, catégories de personnes du NYT. Les titres et extraits peuvent citer des personnes publiques, tels que publiés.
- **Rétention :** 90 jours pour le bronze et le silver. Les éditions de plus d'un mois iront vers un stockage froid (MinIO prévu). Cette durée est une règle écrite : **la purge automatique n'existe pas encore**.

## Autres sorties

- `data/rapports/qualite-<jour>.md` : rapport de qualité du jour.
- `data/metrics/qualite.prom` : métriques, servies sur http://127.0.0.1:9108/metrics.
- `data/state/last_run.json` : compteurs, changements d'état et détail par source du dernier run.
- Journaux (sortie standard, visibles dans Cronicle) : une ligne JSON par source (`recus`, `ecrits`, `ignores`, `duree_s`, `statut`) puis une ligne `run` avec les totaux.
