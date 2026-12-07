# Design system GreenGuard

> Source : `front_end/src/index.css` (tokens) et `front_end/src/components/ui/` (composants).
> Cible d'accessibilité : **WCAG 2.1 AA**.

## 1. Règle d'or

Les composants n'utilisent **jamais** de couleur brute (`bg-slate-900`, `text-red-400`…) pour le
texte, les fonds ou les bordures. Ils utilisent les **tokens sémantiques** ci-dessous, qui changent
avec le thème. Exceptions tolérées : pictogrammes décoratifs (`text-teal-400`…), voiles de modale
(`bg-black/70`), boutons d'action colorés (bleu-600, orange-700, avec texte blanc ≥ 4,5:1).

## 2. Tokens

| Usage | Classe Tailwind | Clair | Sombre |
|---|---|---|---|
| Fond de page | `bg-canvas` | #f8fafc | #020617 |
| Carte, panneau | `bg-surface` | #ffffff | #0f172a |
| Survol, en-tête de tableau | `bg-surface-raised` | #f1f5f9 | #1e293b |
| Séparateur | `border-line` / `divide-line` | #e2e8f0 | #1e293b |
| Bordure de champ | `border-line-strong` | #cbd5e1 | #334155 |
| Texte principal | `text-fg` | #0f172a | #f8fafc |
| Texte secondaire | `text-fg-soft` | #334155 | #cbd5e1 |
| Texte d'aide, libellé discret | `text-fg-muted` | #475569 | #94a3b8 |
| Décoratif seulement | `text-fg-subtle` | #94a3b8 | #475569 |
| Action principale | `bg-primary` + `text-on-accent` | #15803d | #15803d |
| Contour de focus | `ring-focus` / `outline` | #15803d | #4ade80 |
| États | `text-success`, `text-danger`, `text-warning`, `text-info` | teintes 700-800 | teintes 400 |
| Fonds d'état | `bg-success-soft`, `bg-danger-soft`… | 8–10 % | 12 % |

Tous les textes atteignent au moins **4,5:1** sur `canvas`, `surface`, `surface-raised` **et sur leur propre fond teinté** (`*-soft`) dans les
deux thèmes (calculé lors de la phase 3). `text-fg-subtle` (≈ 2,5:1) est réservé au décor :
jamais pour une information.

## 3. Thème

`src/lib/theme.js` : `systeme` (par défaut, suit le système), `clair` ou `sombre`, mémorisé dans
le navigateur. Le thème est appliqué avant le premier rendu (`main.jsx`), via
`<html data-theme="light|dark">`. Choix dans **Paramètres**, ou par le bouton soleil/lune de l'en-tête.

## 4. Composants (`src/components/ui/`)

| Composant | Points clés |
|---|---|
| `Button` | Variantes `primaire`, `secondaire`, `fantome`, `danger` ; tailles `sm`, `md`, `lg` ; `chargement` (aria-busy). Bouton avec icône seule : `aria-label` obligatoire. |
| `Field` | Libellé relié au champ (`htmlFor`/`id`), aide et erreur reliées par `aria-describedby`, `aria-invalid`, astérisque si `required`. Pour un `<select>` : passer une fonction enfant qui reçoit les props d'accessibilité. |
| `Modal` | `role="dialog"`, `aria-modal`, titre relié, focus piégé, Échap et clic sur le voile pour fermer, focus rendu à l'élément d'origine. |
| `Card`, `Badge`, `Alert` | `Alert ton="danger"` est annoncé immédiatement (`role="alert"`), les autres tons poliment (`role="status"`). `role={null}` : aucun rôle, pour un message inséré dans une région live **déjà montée** (un lecteur d'écran n'annonce pas toujours une région live ajoutée en même temps que son texte). |
| `Logo`, `LogoMarque` | Marque unique « GreenGuard » (même dessin que `public/favicon.svg`). |
| `Graphique` | Graphique SVG léger, sans dépendance : séries `courbe`, `barres`, `seuil` (pointillés), `zone` (surface de 0 à la valeur) ; valeur `null` = coupure (jour sans donnée). Dessiné à la largeur réelle du conteneur (textes à 12 px, jamais réduits par un `viewBox`). Couleurs par tokens (`currentColor`), légende avec formes distinctes : courbe en trait plein, seuil en pointillés, zone bordée d'un trait plein (contraste ≥ 3:1 même si la surface est pâle), barres pleines, et `motif: "hachures"` pour une deuxième série de barres (hachures, contour et losange au sommet, distincts même sur des barres de 2 px). `libelleValeur` : libellé de l'info-bulle et du tableau quand il précise celui de la légende (« Limite de la zone critique »). Espacement des libellés de l'axe horizontal calculé sur le plus long (« 28 déc. 2025 »). Alternative accessible : **tableau de données équivalent** (bouton afficher/masquer, `aria-expanded`, `caption`, en-têtes de ligne et de colonne). Zone du graphique atteignable en une tabulation : flèches (un jour), Page précédente/suivante (7 jours), Début/Fin, Échap ; consignes clavier **affichées** sous le graphique (12 px) et reliées par `aria-describedby`. Info-bulle au survol, au toucher (jour touché, pas le dernier) **et** au focus ; Échap la ferme aussi quand elle est ouverte au simple survol, sans focus (WCAG 1.4.13) ; point atteint annoncé poliment au clavier seulement. `colonnesSupplementaires` : colonnes texte (info-bulle et tableau). |
| `PastilleVigieau`, `MotifVigieau` | Niveau VigiEau en badge (une icône par niveau, en plus de la couleur) ; `MotifVigieau` : ce que le niveau permet, dérogation, zone d'alerte et lien vers l'arrêté (nouvel onglet annoncé « (nouvel onglet) » aux lecteurs d'écran). Une seule implémentation, reprise par `PastilleVigieau detail` et le carnet de santé. |
| `Horodatage` | Instant dans un `<time dateTime>` (date et heure complètes en infobulle) ; formats `relatif` (« il y a 3 min »), `moment` (« à 14 h 05 », « hier à 23 h 00 ») et `date-heure`. Reçoit `maintenant` de `useHorloge`. Voir § 6. |

Référentiels partagés (types de sol, rôles, statuts, sources d'eau, publics sensibles à la chaleur) :
`src/lib/referentiels.js`.
Bandeau « Épisode de chaleur prévu » du tableau de bord : `Alert ton="alerte"` (annoncé poliment), titre en gras
et phrase calculée par l'API (`canicule.texte`), pictogramme thermomètre décoratif (`aria-hidden`) ; absent sans
épisode prévu.
Hooks : `useTitrePage(titre)` (titre d'onglet), `useRequete(charger)` (chargement annulable),
`useHorloge(intervalleMs)` et `useActualisationPeriodique(actualiser, intervalleMs)` (§ 6).

## 5. Règles d'accessibilité appliquées

- Langue `fr`, titre d'onglet propre à chaque page, un seul `<h1>` par page.
- Lien d'évitement « Aller au contenu », repères `nav` / `main` / `header`, fil d'Ariane avec `aria-current`.
- Taille de texte minimale : 12 px (`text-xs`).
- Focus visible partout (`:focus-visible`) ; préférence « réduire les animations » respectée.
- Pas de `div` cliquable : boutons ou liens, avec état (`aria-pressed`, `aria-expanded`, `aria-selected`).
- Images : texte alternatif, ou pictogramme `role="img"` avec libellé si la photo manque.
- Tableaux : `caption`, en-têtes `scope="col"`.

### Carnet de santé de l'espace (`/espaces/:id`)

Page chargée à la demande (`React.lazy`). Chaque section (`useSection`) se charge seule : une panne de la
météo prévue (502) ou l'absence de bilan récent (409, cas normal d'un espace neuf) n'empêche pas le reste de
s'afficher, avec un état vide ou d'erreur explicite. Sources : `GET /espaces-verts/{id}` (informations
agronomiques), `GET /capteurs/dashboard?espace_ids={id}` (statut, VigiEau, décision, bascule, dose),
`POST /health/diagnostic` (phrase « pourquoi »), `GET /espaces-verts/{id}/bilans?jours=90`,
`GET /espaces-verts/{id}/prevision`, `GET /interventions?espace_id={id}`. Seuils de la courbe exprimés en réserve
restante (`src/lib/carnet.js`, tests `npm run test:unitaires`) : RFU = TAW − RAW, zone critique sous
(TAW − RAW) / 2, comme le moteur FAO-56. La courbe va du premier bilan jusqu'à **aujourd'hui** : un calcul
interrompu laisse des jours vides en fin de courbe et un message le signale au-delà d'un jour sans bilan.
Abréviations du tableau des termes (ET0, KL, Ks, ETc) développées sous le titre et dans les en-têtes
(`abbr` et texte pour lecteurs d'écran). Rôles : lecteur en lecture seule ; technicien « Planifier
l'arrosage » (volume pré-rempli avec la dose) et « Terminer » ; gestionnaire « Modifier l'espace ». Le nom
accessible de chaque « Terminer » commence par le texte visible et désigne l'intervention (« Terminer : Arrosage
à 14 h 05, 2 600 L », WCAG 2.5.3). Retours d'action dans deux régions live toujours montées : succès poli
(`role="status"`), échec immédiat (`role="alert"`, ton danger). Actualisation automatique toutes les 5 minutes
et au retour sur l'onglet (sauf modale ouverte) : la décision du jour, formulée en termes relatifs (« demain »),
reste juste après minuit. Sections dont le module serveur n'est pas encore livré (plantations, simulateur de
conversion, contour) : carte « Bientôt dans le carnet » avec un badge « En attente », jamais de donnée simulée.
Dans la liste des espaces, le nom est le seul lien du carnet atteignable au clavier (« Voir le carnet de santé »
est un doublon pour la souris, hors tabulation et masqué aux lecteurs d'écran).

### Tableau de bord orienté décision (`/dashboard`)

Sources : `GET /capteurs/dashboard` et `GET /secheresse/etat`, lus en parallèle toutes les 30 s (l'échec de l'un
ne prive pas l'autre ; synthèse sécheresse en échec : « Niveaux sécheresse indisponibles », sans niveau supposé).
Ordre : barre de fraîcheur, statut et santé globale, **« À faire aujourd'hui »**, synthèse sécheresse et accès
rapide, indicateurs clés, état des espaces. Répartition calculée par `src/lib/tableauDeBord.js` (tests
`npm run test:unitaires`) :

| Groupe (`h3`, région nommée) | Contenu |
|---|---|
| À arroser | décision `arroser` : « Au plus tard aujourd'hui / demain / le … » (`date_limite` comparée à `date_calcul`, jour métier du serveur), dose projetée à la date limite (`decision.dose_recommandee`, sinon celle du dernier bilan), plage interdite écrite comme le serveur (« Arroser hors 11 h–18 h », `formaterPlageHoraire` de `lib/temps.js` ; celle de la décision, à défaut celle du niveau sécheresse de l'espace) ; sans plage à rappeler, motif VigiEau écrit en clair ; sans prévision (ou décision `rien`), espace déjà **Critique** |
| Besoin d'eau, arrosage interdit | décision `interdit` (ou Critique sans prévision sous interdiction totale) : motif de l'arrêté ; actions Ombrager et Diagnostic seulement |
| Reportés : pluie attendue | décision `reporter` : phrase du serveur (pluie, probabilité) |
| À surveiller | décision `surveiller` (« Critique prévu le … », J+3 à J+7) et **tout espace au statut « A surveiller »** sans autre décision : décision `rien` (« réserve entamée, mais aucun passage en Critique prévu sur 7 jours ») ou pas de prévision ; badge de statut, actions Ombrager et Diagnostic |

Ainsi, chaque espace compté « à surveiller » par le statut du bilan (indicateur, message du serveur) figure
dans un groupe : seul un espace **Optimal** avec la décision `rien` n'apparaît nulle part. « Rien à faire
aujourd'hui » (vert) n'est affiché que si tous les espaces ont une décision et qu'aucun n'est à suivre ; si une
prévision ou un bilan manque, « Aucune action connue » en ton neutre (jamais le vert du « tout va bien »).
Espaces sans prévision ou sans bilan : signalés en note, jamais comptés comme « rien à faire ». Actions
(technicien et plus) : boutons dont le nom accessible commence par le texte visible (« Arroser : Square Gare »),
texte inchangé pendant l'envoi (état porté par `aria-busy` et une icône qui tourne) et jamais désactivés (le
focus serait perdu ; un clic pendant un envoi est sans effet) ; l'arrosage ouvre `ModaleArrosage`, volume
pré-rempli. Si l'élément qui avait le focus dans « À faire aujourd'hui » disparaît (l'espace change de groupe
après un arrosage ou une actualisation), le focus est placé sur le titre de la section (`tabIndex={-1}`), jamais
perdu sur `<body>`. Retour d'action dans une région `role="status"` toujours montée. Indicateurs clés, en liste
de définitions (intitulé lu avant la valeur) : critiques et à surveiller (statut du dernier bilan), réserve
moyenne (espaces ayant un bilan), sans bilan ; aucune mesure simulée (le CO₂ n'est jamais mesuré, l'« humidité du sol » n'était que
la réserve renommée, le « stress thermique » un seuil arbitraire sur la température de l'air). Un bloc sans
donnée n'est pas affiché (compte sans espace : invitation à ajouter un espace, ni synthèse sécheresse ni
indicateurs). État des espaces : motif VigiEau écrit en clair (l'infobulle de la pastille n'est atteignable ni
au clavier ni au toucher). Bandeau canicule : en attente
du lot B09 (détection des épisodes de chaleur), rien n'est affiché d'ici là.

**Accueil selon le rôle** (`src/lib/accueil.js`, `components/auth/AccueilSelonRole.jsx`) : après connexion et
sur « / », lecteur → `/bulletin`, technicien → `/tournee`, gestionnaire et admin → `/dashboard`. Une page
n'est utilisée que si son écran est livré (`PAGES.*.disponible`) : d'ici les pistes F06 (tournée) et F07
(bulletin), tout le monde arrive sur le tableau de bord. La page demandée avant la connexion reste prioritaire
(chemin interne seulement). L'accès rapide du tableau de bord suit la même liste (carte, tournée, bulletin quand
ils existent, puis Espaces et Rapports) : jamais de lien vers une page introuvable. La page introuvable
renvoie vers « / » (« Retour à l'accueil »), donc vers l'accueil du rôle.

### Centre d'alertes (`/alertes`) et point du matin

Source : `GET /notifications/` (relu chaque minute et au retour sur l'onglet ; `?reportees=true` quand « Afficher
les alertes reportées » est cochée). Page chargée à la demande (`React.lazy`), entrée « Alertes » du menu, lien
« Ouvrir le centre d'alertes » en bas de la cloche (qui gagne « Tout marquer comme lu »). Regroupement par
`src/lib/alertes.js` (tests `npm run test:unitaires`) : une carte (région nommée par son `h2`, « Nord (2 alertes,
1 non lue) ») par zone, ordre alphabétique, puis « Sans zone », puis « Informations générales » (alertes sans
espace) ; dans un groupe, les plus récentes d'abord. Chaque alerte : badges (type « Réserve critique » `danger` /
« Arrosage à prévoir » `alerte` / « Information » `neutre`, « Non lue », « Arrosage déjà planifié »,
« Reportée jusqu'à … » qui avance avec `useHorloge`), message en gras tant qu'il n'est pas lu, lien vers le
carnet de l'espace, ancienneté (`Horodatage` relatif). Actions, au nom accessible commençant par le texte
visible : « Planifier l'arrosage : Square Gare » (seulement si `action_possible` vaut `planifier_arrosage` et que
l'utilisateur a la permission `interventions`), « Reporter 24 h : … » (toute alerte d'espace non reportée),
« Voir l'espace : … » (`action_possible` `voir`), « Marquer lue : … ». Boutons jamais désactivés pendant un envoi
(`aria-busy`, second clic ignoré) ; le résultat (« Arrosage planifié pour « Square Gare » : 2 600 L, le 8 oct. à
6 h 00. », refus 409 du serveur avec son motif) s'affiche dans une `Alert` (`status`, ou `alert` en erreur) qui
reçoit le focus : l'alerte traitée peut quitter la liste sans perdre le focus. Après chaque action, l'événement
`NOTIFICATIONS_MODIFIEES` fait relire la cloche de l'en-tête. États : chargement (`role="status"`), erreur
(« Alertes indisponibles », dernière liste conservée), vide (« Aucune alerte à traiter pour le moment »).

**Paramètres → Notifications par e-mail** : interrupteur natif (`<input type="checkbox" role="switch">`,
libellé relié, aide reliée par `aria-describedby`) « Point du matin par e-mail », enregistré dès qu'il change
(`PUT /users/me/preferences`), jamais désactivé pendant l'enregistrement ; confirmation ou erreur dans une région
`aria-live` ; en cas d'échec, l'interrupteur revient à l'état enregistré.

**Désabonnement** (`/desabonnement?jeton=…`, page publique au gabarit des pages de connexion) : le jeton est lu
puis retiré de la barre d'adresse ; le désabonnement n'a lieu qu'au clic sur « Me désabonner du point du matin »
(un analyseur de liens ne désabonne personne) ; lien incomplet, invalide ou expiré signalé en clair.

### Espaces et zones (`/espaces`), création d'un espace, premiers pas

- **En-tête** sur une ligne : titre et état « Zones et niveaux VigiEau mis à jour automatiquement » avec le lien
  « Régler les zones » (`/parametres#zones`) ; actions à droite, sans retour à la ligne (`whitespace-nowrap`) :
  « Archives » (administrateur, visible aussi sur mobile), « Importer » et « Ajouter un espace » (bouton flottant sur
  mobile).
  Aucun bouton de recalcul ni d'actualisation : ce sont des tâches automatiques. Recherche dans un seul cadre.
- **Création en deux étapes** (`AddSpaceModal`, libellés et jauge dans `src/lib/creationEspace.js`, tests
  `npm run test:unitaires`) : indicateur d'étapes (`<ol>`, étape courante `aria-current="step"`, étape franchie
  annoncée « (terminée) »), jauge « Fiche complète à X % » (`role="progressbar"`) avec un encouragement court.
  Étape 1 « L'essentiel » : nom, type, ville, latitude et longitude, bouton « Ma position » ; « Créer maintenant »
  ou « Continuer » (validation native du formulaire avant de passer). Étape 2 « Le terrain » : surface, sol,
  source d'eau, public sensible, date de plantation, « Réglages experts » repliés (`<details>`, champs vides =
  « Auto »). La saisie est conservée en revenant en arrière.
- **Import d'un tableur** (`ImportModal`, résumés et filtres dans `src/lib/importEspaces.js`, tests
  `npm run test:unitaires`) : assistant en trois étapes avec le même indicateur que la création
  (`components/ui/Etapes.jsx` ; sur mobile, seul le libellé de l'étape courante est visible, les autres restent lus).
  « Le fichier » : consignes au-dessus du champ, « Télécharger le modèle », champ fichier CSV ; taille et format
  contrôlés avant l'envoi. « L'aperçu » : phrase de synthèse qui reçoit le focus, encodage et séparateur lus,
  colonnes ignorées, géocodage (adresses trouvées, source IGN citée), filtres « Toutes », « Avec erreur »,
  « À vérifier » (boutons `aria-pressed` avec leur nombre de lignes), tableau avec légende (`caption`), en-tête figé,
  200 lignes affichées au plus, statut en badge (« Prête », « À vérifier », « Erreur ») et motifs en couleur ;
  « Importer N espaces » désactivé quand rien n'est importable. « Le bilan » : espaces créés (liens vers leur
  carnet), lignes non importées avec leur motif. Accès : bouton « Importer » de l'en-tête, lien de l'état vide.
- **Pas d'aide sous les champs** : un exemple dans le `placeholder` (« Ex. Square de la Mairie », « Auto : 52 mm »)
  suffit ; une explication indispensable va dans le libellé, jamais dans un paragraphe sous le champ.
- **Premiers pas** (tableau de bord d'une organisation sans espace, `PremiersPas.jsx`) : région « Bienvenue sur
  GreenGuard », progression « 0 / 3 » (`role="progressbar"`), trois étapes numérotées (ajouter un espace, sur place ;
  premières doses ; point du matin), étape faite cochée et annoncée « (fait) ». Les cartes de statut, santé et
  indicateurs, vides de sens à zéro espace, ne sont pas affichées. Rôles sans gestion : message simple.
- **États vides distincts** : distinguer « rien n'existe encore » (catalogue non installé : explication et qui
  contacter) de « aucun résultat pour cette recherche » (rappel du terme et bouton « Effacer la recherche »).
- **Libellé « Actualisation… »** : affiché seulement si l'actualisation dure plus de 800 ms (pas de clignotement
  toutes les 30 s), place toujours réservée.

**Paramètres → Zones intelligentes** (`#zones`, `ZonesIntelligentes.jsx`, résumé et critères dans `src/lib/zones.js`) :
phrase de résumé des réglages en vigueur, choix du mode en cartes radio (« Automatique » / « Nombre fixe »),
curseur du rayon (0,2 à 10 km, valeur affichée) ou nombre de zones, critères en pastilles à cocher, deux
interrupteurs (`role="switch"`) pour le recalcul automatique et la notification, « Enregistrer et recalculer » et
« Recalculer maintenant » ; résultat dans une région `aria-live`, zones actuelles en pastilles. Lecture seule
(`fieldset disabled`) pour les rôles sans gestion. Un lien `/parametres#…` fait défiler jusqu'à la section, une
fois ses données chargées.

## 6. Heures, durées et fraîcheur des données

Règle : **toute heure, date du jour ou durée relative affichée avance toute seule**, sans recharger la
page. Une heure figée (« 14:32:05 » qui ne bouge plus) est un défaut. Pour toute nouvelle page :

1. **Instant courant** : `const maintenant = useHorloge(60000)` (ou `useHorloge(1000)` pour un
   affichage à la seconde, réservé à un petit composant pour ne pas redessiner toute la page).
   Le battement est aligné sur la minute (la date bascule à minuit), suspendu onglet masqué et
   rattrapé à son retour.
2. **Formatage** : uniquement `src/lib/temps.js` (Intl, `fr-FR`) — `formaterIlYa(valeur, maintenant)`
   (« à l'instant », « il y a 3 min », « il y a 2 h », puis comme `formaterMoment` ; secondes
   seulement avec `{ secondes: true }` et une horloge à la seconde), `formaterMoment` (« à 14 h 05 »,
   « hier à 23 h 00 », « le 1er oct. à 9 h 00 », « le 28 déc. 2025 à 9 h 00 » : année précisée hors
   année courante), `formaterHeureLisible`, `formaterDuree` (« 4 min »), `formaterDateHeure`,
   `formaterDateLongue`, `formaterJour` (jour calendaire de l'API, « mardi 14 juillet » ou « 14 juil. » ; lu en
   date locale par `jourDepuisIso`, jamais `new Date("2026-07-14")` qui vaut minuit UTC), `formaterDateFichier` (date locale d'un nom de fichier, jamais
   `toISOString().slice(0, 10)` qui donne la date UTC).
   Les valeurs de l'API passent par `enDate` : une heure ISO sans fuseau (SQLite) est lue en UTC.
   Pas de `toLocaleString` dispersé dans les pages.
3. **Affichage** : `<Horodatage valeur={iso} maintenant={maintenant} />` — un `<time dateTime>`,
   date et heure complètes en infobulle et, pour le format relatif, en texte `sr-only` (l'infobulle
   n'est atteignable ni au clavier ni au toucher). Pas d'`aria-live` sur une heure qui change : le lecteur
   d'écran ne doit pas parler chaque minute. Les alertes (`Alert ton="danger"`) gardent un texte fixe
   (heure exacte, pas de durée qui avance) pour n'être annoncées qu'une fois.
4. **Données rafraîchies** : `useActualisationPeriodique(actualiser, intervalleMs)` — chargement
   immédiat, puis à intervalle onglet visible, et tout de suite au retour sur l'onglet ou dans la
   fenêtre ; jamais deux requêtes simultanées. Chaque requête a un délai maximal (`delaiMaxMs`,
   15 s) : une requête sans réponse est abandonnée (signal annulé avec une `TimeoutError`) et doit
   être affichée comme un échec — dans `actualiser(signal)`, n'ignorer que les erreurs pour
   lesquelles `estAnnulation(err, signal)` est vrai (démontage). Une demande explicite (fonction
   renvoyée, par exemple après une écriture) arrivée pendant une actualisation est relancée à sa fin.
   Le bouton « Actualiser » n'est jamais `disabled` (le focus serait renvoyé sur `<body>` à chaque
   actualisation automatique) : nom accessible stable, état porté par `aria-busy` et un texte
   visible « Actualisation… », clic sans effet pendant le chargement. Afficher la fraîcheur (« Données mises à jour il y a
   X »), conserver l'instant de la dernière réussite en cas d'échec, signaler les données anciennes
   par un pictogramme **et** un texte (« Données non actualisées depuis 4 min : nouvelle tentative… »).
   Distinguer la fraîcheur de l'affichage de l'heure de calcul des mesures (bilan horaire :
   « Mesures calculées à 14 h 00 »).
5. **Tests** : formatage dans `src/lib/temps.test.js` (`npm run test:unitaires`, Node sans
   dépendance) ; comportement dans le navigateur avec l'horloge simulée de Playwright
   (`page.clock.install()` puis `page.clock.fastForward("02:00")`), comme `e2e/horloge.spec.js`.
