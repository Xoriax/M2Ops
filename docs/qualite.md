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
