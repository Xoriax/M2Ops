-- Couche silver : articles propres, rejets, et suivi des passages qualite (voir docs/donnees.md)
CREATE TABLE passages (
    id             BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    debut          TIMESTAMPTZ NOT NULL,
    rejoue         BOOLEAN NOT NULL DEFAULT FALSE,
    regles_version TEXT NOT NULL,
    entres         INTEGER NOT NULL DEFAULT 0,
    gardes         INTEGER NOT NULL DEFAULT 0,
    rejetes        INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE articles_propres (
    id          TEXT PRIMARY KEY,
    source      TEXT NOT NULL REFERENCES sources (nom),
    lien        TEXT NOT NULL,
    titre       TEXT NOT NULL,
    resume      TEXT NOT NULL,
    publie_le   TIMESTAMPTZ,
    recupere_le TIMESTAMPTZ NOT NULL,
    rubrique    TEXT[] NOT NULL DEFAULT '{}',
    passage_id  BIGINT NOT NULL REFERENCES passages (id),
    traite_le   TIMESTAMPTZ NOT NULL,
    UNIQUE (source, lien)
);
CREATE INDEX articles_propres_recupere_le ON articles_propres (recupere_le);

CREATE TABLE rejets (
    id          TEXT PRIMARY KEY,
    source      TEXT NOT NULL REFERENCES sources (nom),
    lien        TEXT NOT NULL,
    titre       TEXT NOT NULL,
    publie_le   TIMESTAMPTZ,
    recupere_le TIMESTAMPTZ NOT NULL,
    regle       TEXT NOT NULL,
    detail      TEXT NOT NULL,
    doublon_de  TEXT,
    passage_id  BIGINT NOT NULL REFERENCES passages (id),
    traite_le   TIMESTAMPTZ NOT NULL,
    UNIQUE (source, lien)
);
CREATE INDEX rejets_recupere_le ON rejets (recupere_le);

CREATE TABLE controles (
    passage_id BIGINT NOT NULL REFERENCES passages (id),
    controle   TEXT NOT NULL,
    ok         BOOLEAN NOT NULL,
    valeur     DOUBLE PRECISION NOT NULL,
    seuil      DOUBLE PRECISION NOT NULL,
    detail     TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (passage_id, controle)
);

-- Dernier etat annonce a l'equipe : on n'alerte qu'au changement
CREATE TABLE alertes_etat (
    controle TEXT PRIMARY KEY,
    ok       BOOLEAN NOT NULL,
    le       TIMESTAMPTZ NOT NULL
);
