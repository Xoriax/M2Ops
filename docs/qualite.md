# Qualité des données brutes

Relevé fait le 30 novembre 2026 sur les 338 items des collectes de 12 h 30 et 15 h (heure de Paris), en préparation du TD 4. Le choix s'appuie sur le titre, le lien et, au besoin, le résumé. Les pages des articles n'ont pas été ouvertes.

## Dix items à écarter d'une gazette

| N° | Source | Titre (lien) | Catégorie | Pourquoi l'écarter | Indice pour un filtre |
|---|---|---|---|---|---|
| 1 | Plain Dealer | [Today’s horoscope: Leo - Walk away from manipulators (Nov. 30, 2026)](https://www.cleveland.com/advice/2026/11/todays-horoscope-leo-walk-away-from-manipulators-nov-30-2026.html) | Horoscope | Ce n'est pas une information | `horoscope` dans le titre ou le lien |
| 2 | Wall Street Journal | [News Quiz for Nov. 28, 2026](https://www.wsj.com/articles/news-quiz-for-nov-28-2026-62cce1b4) | Jeu | Quiz sur l'actualité de la semaine | titre qui commence par `News Quiz` |
| 3 | New York Post | [Cyber Monday 2026: Bloomingdale’s is a one-stop shop for holiday gifting](https://nypost.com/2026/11/30/shopping/bloomingdales-cyber-monday-deals-2026/) | Contenu commercial | Met en avant les offres d'une seule enseigne | `/shopping/` dans le lien |
| 4 | Plain Dealer | [Amazon’s Cyber Monday deals wrap up its biggest sale of the year - which to grab before they’re gone](https://www.cleveland.com/shopping/2026/11/amazons-cyber-monday-deals-wrap-up-its-biggest-sale-of-the-year-which-to-grab-before-theyre-gone.html) | Bons plans | Incite à acheter | `/shopping/` dans le lien |
| 5 | Wall Street Journal | [Best Car Insurance Companies of 2026](https://www.wsj.com/buyside/personal-finance/auto-insurance/best-car-insurance) | Comparatif commercial | Aide à choisir un assureur, sans fait d'actualité | `/buyside/` dans le lien |
| 6 | Plain Dealer | [Today’s famous birthdays list for November 30, 2026 includes celebrities Kaley Cuoco, Billy Idol](https://www.cleveland.com/entertainment/2026/11/todays-famous-birthdays-list-for-november-30-2026-includes-celebrities-kaley-cuoco-billy-idol.html) | Éphéméride | Liste d'anniversaires de célébrités | `famous birthdays` dans le titre |
| 7 | Plain Dealer | [The Plain Dealer’s front page for November 30, 2026](https://www.cleveland.com/metro/2026/11/the-plain-dealers-front-page-for-november-30-2026.html) | Autopromotion | Présente la une du journal, pas un sujet | `front page for` dans le titre |
| 8 | Plain Dealer | [Dear Abby: My late fiancé’s son isn’t my child. I need him out of my house](https://www.cleveland.com/advice/2026/11/dear-abby-my-late-fiances-son-isnt-my-child-i-need-him-out-of-my-house.html) | Courrier du cœur | Cas personnel d'un lecteur | titre qui commence par `Dear Abby` |
| 9 | New York Post | [Want more happiness? Here’s how to give your brain a natural dopamine boost](https://nypost.com/video/want-more-happiness-heres-how-to-give-your-brain-a-natural-dopamine-boost/) | Vidéo bien-être | Conseils sans actualité, au format vidéo | `/video/` dans le lien |
| 10 | Los Angeles Times | [The L.A. Times 2026 Gift Guide](https://www.latimes.com/lifestyle/story/2026-11-01/la-times-gift-guide-2026) | Guide cadeaux | Guide d'achat daté du 1er novembre | `Gift Guide` dans le titre |

## Ce qu'on en retient pour le TD 4

- **Volume du commercial :** 17 liens du New York Post (15) et du Plain Dealer (2) relèvent des rubriques d'achat (`/shopping/` ou `/style/cyber`), et 3 liens du Wall Street Journal contiennent `/buyside/`. Le relevé tombe pendant le Cyber Monday : cette part est sans doute plus forte que d'habitude.
- **Filtres à vérifier :** ces indices ne sont pas encore testés. Par exemple, `/advice/` contient aussi la rubrique santé `Dear Doctor`, et `/video/` peut contenir de vrais sujets d'actualité. Il faut regarder ce que chaque règle écarte avant de l'appliquer.
- **Rubriques :** elles n'ont pas servi au choix, et certains flux n'en fournissent pas. Les indices proposés reposent sur le titre et le lien.
- **Titres vides :** aucun parmi les items stockés. Le collecteur rejette les entrées sans titre ou sans lien, et les compte dans `ignores` avec les doublons.
- **Programme TV :** aucune grille de programmes repérée en parcourant les titres.

# Du bronze au silver (TD 4)

## Reprise : la collecte a-t-elle tourné ?

Oui, mais avec des interruptions le 30 novembre (heures de Paris, sur la machine qui fait tourner la collecte) :

- Des items ont été écrits aux collectes de 12 h 30, 15 h, 15 h 30, 16 h et 16 h 30, ainsi qu'à deux collectes lancées à la main à 16 h 28 et 16 h 49.
- La collecte de 13 h 30 a échoué sur les 8 sources (résolution DNS). Docker ne tournait pas lors d'une vérification à 14 h 46, après un redémarrage de la machine à 13 h 53.
- À 16 h, 5 sources ont encore échoué. Depuis, la majorité des sources sans réponse HTTP n'est plus comptée en échec.
- Au relevé de 16 h 50, les 8 sources sont actives, sans échec en cours ni sommeil.

Relevé après le passage qualité de 16 h 50, sur 418 items :

| Source | Entrés | Gardés | Rejetés | Taux de rejet |
|---|---|---|---|---|
| Houston Chronicle | 15 | 15 | 0 | 0 % |
| Los Angeles Times | 80 | 60 | 20 | 25 % |
| New York Post | 75 | 52 | 23 | 31 % |
| New York Times | 21 | 21 | 0 | 0 % |
| Plain Dealer | 98 | 86 | 12 | 12 % |
| Seattle Times | 42 | 42 | 0 | 0 % |
| Wall Street Journal | 72 | 50 | 22 | 31 % |
| Washington Post | 15 | 15 | 0 | 0 % |

Sur les 77 rejets, 36 viennent de `R12_perime`, qui écarte sur l'âge seul. Les titres des 41 autres ont été relus : aucun article d'information écarté à tort n'a été repéré (les articles n'ont pas été ouverts). Les dix items du relevé ci-dessus sont tous rejetés.

Une copie figée du rapport de ce relevé est dans [rapports/qualite-2026-11-30.md](../rapports/qualite-2026-11-30.md). Les rapports mis à jour à chaque passage restent dans `data/rapports/`.

### Alerte déclenchée

Exercice du 30 novembre à 16 h 29, avec une fausse ligne ajoutée puis supprimée : `C01_date_future` et `C05_tracabilite` signalés faux sur Discord, puis revenus à la normale.

## Règles d'exclusion

Les motifs sont dans `config/qualite.toml`, le code dans `src/quality/rules.py`. La première règle qui correspond l'emporte, dans cet ordre : `R09`, `R11`, `R01` à `R08`, `R10`, `R12`, `R13`, `R14`.

| Règle | Ce qu'elle écarte | Pourquoi | Exemple |
|---|---|---|---|
| `R01_publi` | Publi-reportages, contenus partenaires | Payé par un annonceur | « Paid post: How our bank helps you save » (fictif) |
| `R02_horoscope` | Horoscopes | Pas une information | « Today’s horoscope: Leo » (Plain Dealer) |
| `R03_jeux` | Quiz, mots croisés, loteries, concours | Jeu | « News Quiz for Nov. 28, 2026 » (WSJ) |
| `R04_programme_tv` | Programmes TV, « how to watch » | Mode d'emploi | « How to watch Browns vs. Steelers » (fictif) |
| `R05_commercial` | Rubriques d'achat, guides cadeaux, codes promo | Incite à acheter | « Best Car Insurance Companies of 2026 » (WSJ) |
| `R06_ephemeride` | Anniversaires de célébrités, une du journal | Liste ou autopromotion | « The Plain Dealer’s front page for November 30, 2026 » |
| `R07_courrier` | Courrier du cœur | Cas personnel d'un lecteur | « Dear Abby: My late fiancé’s son... » (Plain Dealer) |
| `R08_video_conseil` | Conseils en vidéo | Sans actualité | « Want more happiness? Here’s how... » (New York Post) |
| `R09_titre_vide` | Titre vide après nettoyage | Inutilisable | `<p> ... </p>` (fictif) |
| `R10_date_future` | Date plus de 15 min après la collecte | Date fausse | article daté du lendemain (fictif) |
| `R11_encodage` | Encodage cassé non réparable | Illisible | titre contenant U+FFFD (fictif) |
| `R12_perime` | Plus de 7 jours à la collecte | Hors de l'actualité du jour | « Several People Missing After Landslide... », 311 jours (WSJ) |
| `R13_doublon_exact` | Même titre normalisé, à moins de 72 h | Reprise à l'identique | « Hegseth Is Eager to Bring Back Firing Squads... », deux liens (NYT) |
| `R14_doublon_approx` | Jaccard d'au moins 0,6 sur les mots utiles | Même titre à deux mots près | « Senate passes (the) budget after long (tense) night » (fictif) |

Choix à connaître :

- **Doublons :** on garde le plus ancien, et `doublon_de` désigne l'article gardé. Le TD 5 pourra donc compter les reprises d'une dépêche.
- **Nombres différents, articles différents :** « Ohio Big 25 for Nov. 30, 2026 » et « Ohio Top 25 for Nov. 30 » ont un Jaccard de 0,67 mais ne disent pas la même chose. `R14` exige les mêmes nombres.
- **Pas de filtre sur un seul mot :** « Galleria’s new parking fees isn't slowing down Black Friday masses » et « Netflix to buy Radford Studio Center in $380-million deal » sont gardés.
- **`/advice/` et `/video/` :** pas de rejet sur la rubrique seule. « Dear Doctor » est gardé.
- **Tolérance de 15 min :** un article publié pendant le run a une date légèrement postérieure au début de la collecte.

Après un changement de règle : `docker compose exec cronicle python -m quality.pipeline --rejouer`.

### Journal des ajustements

| Date | Règle | Changement | Pourquoi |
|---|---|---|---|
| 30 novembre 2026 | `R05_commercial` | Le motif « nombre + deals you » accepte un `+` après le nombre | « Travel Tuesday is almost here! Here are 15+ travel deals you can’t miss this week » (Plain Dealer) était gardé |

## Contrôles de qualité

Ils tournent après chaque collecte (événement Cronicle `gazettequalite`, enchaîné par `chain` et `chain_error`). La CI, elle, teste le code des règles sur une fixture.

| Contrôle | Fait vérifié |
|---|---|
| `C01_date_future` | Aucune date future dans `articles_propres` |
| `C02_titre_vide` | Aucun titre vide |
| `C03_rejet_source` | Aucune source rejetée à plus de 80 % (24 h, 10 items minimum) |
| `C04_doublon` | Aucun titre en double à moins de 72 h |
| `C05_tracabilite` | Chaque item bronze est dans `articles_propres` ou `rejets`, et réciproquement |
| `C06_fraicheur` | Dernière collecte réussie il y a moins de 2 h |
| `C07_encodage` | Aucun encodage cassé |
| `C08_extrait` | Ni HTML, ni extrait de plus de 500 caractères |
| `C09_regle_gourmande` | Aucune règle ne rejette plus de 50 % des items (24 h) |

**Pourquoi des assertions maison :** neuf faits sur deux tables, en SQL et Python que l'équipe sait lire. Great Expectations ou Soda ajouteraient des dépendances et une configuration plus longue que les contrôles.

- **Métriques :** http://127.0.0.1:9108/metrics, au format Prometheus. `gazette_qualite_rejets_par_regle` donne les 14 règles, zéros compris. `gazette_qualite_rejets` détaille par règle et par source, sans les zéros. Le tableau « Par règle » du rapport liste aussi les 14 règles.
- **Alerte :** webhook Discord (`ALERT_WEBHOOK_URL`), seulement quand un contrôle devient faux puis quand il redevient vrai. Un envoi raté est retenté au passage suivant.
- **Rapport :** `data/rapports/qualite-YYYY-MM-DD.md`, réécrit à chaque passage, un fichier par jour.

### Déclencher l'alerte pour de vrai

```
docker compose exec postgres psql -U gazette -c "INSERT INTO articles_propres SELECT 'exercice', nom, 'exercice', 'Exercice alerte', '', now() + interval '1 day', now(), '{}', (SELECT max(id) FROM passages), now() FROM sources LIMIT 1"
docker compose exec cronicle python -m quality.pipeline     # alerte : C01 et C05 FAUX
docker compose exec postgres psql -U gazette -c "DELETE FROM articles_propres WHERE id = 'exercice'"
docker compose exec cronicle python -m quality.pipeline     # alerte : retour a la normale
```
