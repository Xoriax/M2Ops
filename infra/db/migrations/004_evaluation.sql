-- Evaluation des runs, registre des versions, relectures humaines (voir docs/mlops.md)
ALTER TABLE runs
    ADD COLUMN version    TEXT,
    ADD COLUMN verdict    TEXT CHECK (verdict IN ('accepte', 'recale', 'revue')),
    ADD COLUMN evaluation JSONB;
-- runs du TD 5 : produits avant les seuils, consideres comme acceptes (ils servent d'historique a la derive)
UPDATE runs SET verdict = 'accepte' WHERE statut = 'ok';

-- Une ligne par configuration (modele + parametres) deployee. Une seule en production a la fois.
CREATE TABLE versions_modele (
    version         TEXT PRIMARY KEY,
    config_hash     TEXT NOT NULL UNIQUE,
    modele          TEXT NOT NULL,
    modele_revision TEXT NOT NULL,
    params          JSONB NOT NULL,
    code_version    TEXT NOT NULL,
    statut          TEXT NOT NULL CHECK (statut IN ('candidat', 'production', 'archivee', 'recalee')),
    run_id          BIGINT REFERENCES runs (id),
    cree_le         TIMESTAMPTZ NOT NULL DEFAULT now(),
    promue_le       TIMESTAMPTZ,
    par_qui         TEXT
);
CREATE UNIQUE INDEX versions_modele_une_production ON versions_modele ((statut)) WHERE statut = 'production';

-- Journal : chaque changement de version en service, qui, quand, pourquoi
CREATE TABLE promotions (
    id      BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    le      TIMESTAMPTZ NOT NULL DEFAULT now(),
    action  TEXT NOT NULL CHECK (action IN ('init', 'promotion', 'retour_arriere')),
    de      TEXT REFERENCES versions_modele (version),
    vers    TEXT NOT NULL REFERENCES versions_modele (version),
    par_qui TEXT NOT NULL,
    raison  TEXT NOT NULL
);

-- Relecture humaine d'un echantillon : l'article est-il bien place dans son theme ?
CREATE TABLE relectures (
    run_id     BIGINT NOT NULL REFERENCES runs (id),
    article_id TEXT NOT NULL,
    theme_id   BIGINT NOT NULL REFERENCES themes (id),
    bien_place BOOLEAN NOT NULL,
    relu_par   TEXT NOT NULL,
    relu_le    TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (run_id, article_id)
);

-- Un run recale n'a pas de themes ; les themes en vigueur sont ceux du dernier run accepte (ou a revoir)
CREATE OR REPLACE VIEW themes_courants AS
SELECT t.*, r.debut AS run_debut
FROM themes t JOIN runs r ON r.id = t.run_id
WHERE t.run_id = (SELECT max(id) FROM runs WHERE statut = 'ok' AND verdict IN ('accepte', 'revue'));

CREATE VIEW version_en_service AS
SELECT * FROM versions_modele WHERE statut = 'production';
