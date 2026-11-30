"""Table sources : sources a collecter, en-tetes conditionnels, echecs, sommeil et reveil."""
import os
from datetime import timedelta

MAX_FAILURES = int(os.environ.get("MAX_FAILURES", "3"))
WAKE_AFTER = timedelta(hours=float(os.environ.get("WAKE_AFTER_HOURS", "6")))


class SourceRegistry:
    def __init__(self, conn):
        self.conn = conn

    def sync(self, sources):
        """Reporte sources.csv dans la table. Un changement d'URL remet l'etat de la source a zero."""
        for s in sources:
            self.conn.execute(
                """
                INSERT INTO sources AS t (nom, type, region, url_flux)
                VALUES (%(name)s, %(type)s, %(region)s, %(feed_url)s)
                ON CONFLICT (nom) DO UPDATE SET
                    type = excluded.type,
                    region = excluded.region,
                    url_flux = excluded.url_flux,
                    etag = CASE WHEN t.url_flux = excluded.url_flux THEN t.etag END,
                    last_modified = CASE WHEN t.url_flux = excluded.url_flux THEN t.last_modified END,
                    echecs_consecutifs = CASE WHEN t.url_flux = excluded.url_flux THEN t.echecs_consecutifs ELSE 0 END,
                    actif = t.actif OR (t.url_flux <> excluded.url_flux AND t.en_sommeil_depuis IS NOT NULL),
                    en_sommeil_depuis = CASE WHEN t.url_flux = excluded.url_flux THEN t.en_sommeil_depuis END
                """, s)

    def due(self, names, now):
        """Sources actives, plus celles endormies depuis WAKE_AFTER (essai de reveil).

        actif = false sans en_sommeil_depuis : source desactivee a la main, jamais reveillee.
        """
        return self.conn.execute(
            """
            SELECT nom AS name, type, region, url_flux AS feed_url, etag, last_modified, NOT actif AS asleep
            FROM sources
            WHERE nom = ANY(%s) AND (actif OR en_sommeil_depuis <= %s)
            ORDER BY type, nom
            """, (list(names), now - WAKE_AFTER)).fetchall()

    def record_success(self, name, now, etag, last_modified):
        self.conn.execute(
            """
            UPDATE sources SET actif = TRUE, en_sommeil_depuis = NULL, echecs_consecutifs = 0,
                   derniere_erreur = NULL, derniere_reussite = %s, etag = %s, last_modified = %s
            WHERE nom = %s
            """, (now, etag, last_modified, name))

    def record_failure(self, name, now, error):
        """Compte l'echec. Retourne True si la source vient de passer en sommeil."""
        row = self.conn.execute(
            """
            UPDATE sources SET
                echecs_consecutifs = echecs_consecutifs + 1,
                derniere_erreur = %(error)s,
                actif = actif AND echecs_consecutifs + 1 < %(max)s,
                en_sommeil_depuis = CASE WHEN NOT actif OR echecs_consecutifs + 1 >= %(max)s
                                         THEN %(now)s::timestamptz END
            WHERE nom = %(name)s
            RETURNING actif, echecs_consecutifs
            """, {"name": name, "now": now, "error": error, "max": MAX_FAILURES}).fetchone()
        return not row["actif"] and row["echecs_consecutifs"] == MAX_FAILURES

    def all(self):
        return self.conn.execute("SELECT * FROM sources ORDER BY type, nom").fetchall()
