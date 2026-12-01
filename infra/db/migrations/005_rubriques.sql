-- Rubriques fixes (sport, politique...) : une par article du run, et la rubrique majoritaire de chaque theme.
-- Les versions sans rubriques (v1) laissent ces colonnes vides.
ALTER TABLE themes ADD COLUMN rubrique TEXT;

-- Tous les articles de la fenetre, bruit compris : un article sans theme a quand meme une rubrique
CREATE TABLE articles_rubriques (
    run_id     BIGINT NOT NULL REFERENCES runs (id),
    article_id TEXT NOT NULL,
    rubrique   TEXT NOT NULL,
    score      REAL NOT NULL,
    PRIMARY KEY (run_id, article_id)
);
CREATE INDEX articles_rubriques_rubrique ON articles_rubriques (run_id, rubrique);

-- la vue doit etre recreee pour exposer la nouvelle colonne de themes
DROP VIEW themes_courants;
CREATE VIEW themes_courants AS
SELECT t.*, r.debut AS run_debut
FROM themes t JOIN runs r ON r.id = t.run_id
WHERE t.run_id = (SELECT max(id) FROM runs WHERE statut = 'ok' AND verdict IN ('accepte', 'revue'));

-- Les articles du run en vigueur, avec leur rubrique et leur theme (vide si bruit) : la matiere de la gazette
CREATE VIEW articles_courants AS
SELECT a.id, a.source, a.lien, a.titre, a.resume, coalesce(a.publie_le, a.recupere_le) AS date,
       ar.rubrique, ar.score, at.theme_id, ar.run_id
FROM articles_rubriques ar
JOIN articles_propres a ON a.id = ar.article_id
LEFT JOIN articles_themes at ON at.run_id = ar.run_id AND at.article_id = ar.article_id
WHERE ar.run_id = (SELECT max(id) FROM runs WHERE statut = 'ok' AND verdict IN ('accepte', 'revue'));
