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
| `Card`, `Badge`, `Alert` | `Alert ton="danger"` est annoncé immédiatement (`role="alert"`), les autres tons poliment (`role="status"`). |
| `Logo`, `LogoMarque` | Marque unique « GreenGuard » (même dessin que `public/favicon.svg`). |
| `Horodatage` | Instant dans un `<time dateTime>` (date et heure complètes en infobulle) ; formats `relatif` (« il y a 3 min »), `moment` (« à 14 h 05 », « hier à 23 h 00 ») et `date-heure`. Reçoit `maintenant` de `useHorloge`. Voir § 6. |

Référentiels partagés (types de sol, rôles, statuts) : `src/lib/referentiels.js`.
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
   `formaterDateLongue`, `formaterDateFichier` (date locale d'un nom de fichier, jamais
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
