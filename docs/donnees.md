# Dictionnaire de données

## Items bruts : `data/articles_bruts/<source>/<id>.json`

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
5. Si aucune des sources ne répond (réseau coupé de notre côté), aucun échec n'est compté.

Désactiver une source à la main, sans réveil automatique :

```sql
UPDATE sources SET actif = FALSE, en_sommeil_depuis = NULL WHERE nom = 'Seattle Times';
```

Si `data/articles_bruts/` est vidé mais pas la base, les 304 empêchent de retélécharger : `UPDATE sources SET etag = NULL, last_modified = NULL`.

## Autres sorties

- `data/silver/<jour>.csv` : lignes normalisées, dédupliquées sur `url_hash` (tous jours confondus).
- `data/state/last_run.json` : compteurs, changements d'état et détail par source du dernier run.
- Journaux (sortie standard, visibles dans Cronicle) : une ligne JSON par source (`recus`, `ecrits`, `ignores`, `duree_s`, `statut`) puis une ligne `run` avec les totaux.
