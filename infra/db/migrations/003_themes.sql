-- Themes du jour : runs traces, cache des vecteurs, themes et affectations (voir docs/mlops.md)
CREATE TABLE runs (
    id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    debut           TIMESTAMPTZ NOT NULL,
    fin             TIMESTAMPTZ,
    statut          TEXT NOT NULL CHECK (statut IN ('en_cours', 'ok', 'saute', 'echec')),
    -- donnees : fenetre, volume et empreinte exacte de l'entree
    fenetre_debut   TIMESTAMPTZ NOT NULL,
    fenetre_fin     TIMESTAMPTZ NOT NULL,
    n_articles      INTEGER NOT NULL,
    entree_hash     TEXT NOT NULL,
    -- modele et parametres
    modele          TEXT NOT NULL,
    modele_revision TEXT NOT NULL,
    params          JSONB NOT NULL,
    code_version    TEXT NOT NULL,
    -- resultats
    metriques       JSONB,
    artefacts       TEXT,
    erreur          TEXT
);

-- Pas de cle etrangere vers articles_propres : un rejeu qualite vide puis reecrit le silver avec les memes id,
-- le cache et l'historique des runs doivent survivre.
CREATE TABLE embeddings (
    article_id      TEXT NOT NULL,
    modele          TEXT NOT NULL,
    modele_revision TEXT NOT NULL,
    texte_hash      TEXT NOT NULL,
    vecteur         REAL[] NOT NULL,
    calcule_le      TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (article_id, modele, modele_revision)
);

CREATE TABLE themes (
    id        BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id    BIGINT NOT NULL REFERENCES runs (id),
    rang      INTEGER NOT NULL,
    nom       TEXT NOT NULL,
    mots_cles TEXT[] NOT NULL,
    taille    INTEGER NOT NULL,
    UNIQUE (run_id, rang)
);

-- Les articles classes en bruit n'y figurent pas (ils sont dans affectations.csv du run)
CREATE TABLE articles_themes (
    run_id      BIGINT NOT NULL REFERENCES runs (id),
    article_id  TEXT NOT NULL,
    theme_id    BIGINT NOT NULL REFERENCES themes (id),
    probabilite REAL NOT NULL,
    PRIMARY KEY (run_id, article_id)
);
CREATE INDEX articles_themes_theme ON articles_themes (theme_id);

-- Les themes en vigueur : ceux du dernier run reussi
CREATE VIEW themes_courants AS
SELECT t.*, r.debut AS run_debut
FROM themes t JOIN runs r ON r.id = t.run_id
WHERE t.run_id = (SELECT max(id) FROM runs WHERE statut = 'ok');
