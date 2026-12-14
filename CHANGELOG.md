# Journal des versions

Format inspiré de [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/) ; versions selon [SemVer](https://semver.org/lang/fr/).

## [Non publié]

### Ajouté
- Import du patrimoine depuis un tableur CSV (`GET /espaces-verts/import/modele.csv`, `POST
  /espaces-verts/import?mode=apercu|validation`, gestionnaire) : encodage et séparateur détectés, en-têtes synonymes,
  contrôles par ligne (erreurs et avertissements), géocodage des adresses par la Géoplateforme de l'IGN en une requête
  par fichier, aperçu sans écriture puis création des lignes valides en une transaction et recalcul des zones.
  Champs `adresse`, `code_postal` et `geocodage_score` des espaces (migration `f02_import_patrimoine`), variables
  `GEOCODAGE_URL` et `GEOCODAGE_TIMEOUT_S`. Front : assistant « Importer » en trois étapes dans la page Espaces.
- Zones intelligentes automatiques : regroupement hiérarchique par distance réelle (rayon maximal, ou nombre fixe de
  zones) avec critères de séparation (source d'eau, sol, exposition, besoin en eau), noms tirés des quartiers et des
  villes, recalcul automatique à chaque création, modification utile, archivage, restauration ou suppression d'un
  espace, notification `zones_modifiees` aux gestionnaires (sauf l'auteur). Réglages `GET`/`PUT
  /organisations/moi/zones` et rubrique « Zones intelligentes » dans Paramètres (« Enregistrer et recalculer »,
  « Recalculer maintenant »). `POST /zones/clustering/rebuild` répond 400 sans espace actif.
- Mode sécheresse : changement de niveau VigiEau d'un espace notifié par le worker (`niveau_secheresse`, une fois
  par jour) ; niveaux manquants du jour relevés automatiquement par la page Espaces.
- Front : création d'un espace en deux étapes (« L'essentiel », « Le terrain ») avec jauge de complétude, bouton
  « Ma position » et réglages experts repliés ; premiers pas sur le tableau de bord d'une organisation sans espace ;
  états vides distincts dans le catalogue (non installé / recherche sans résultat).
- Feuille de route : la végétation de chaque espace au cœur de l'arrosage (inventaire, arrosage calibré, catalogue
  enrichi, conception d'espaces à partir du catalogue), `documentation/pistes_evolution.md` § 3.
- Alertes actionnables et point du matin par e-mail : notifications enrichies (espace, zone de regroupement,
  `action_possible` `planifier_arrosage`/`voir`, `arrosage_en_attente`, `reporte_jusqu_au`) ; `POST
  /notifications/{id}/planifier` (technicien et plus : arrosage planifié avec la dose recommandée, contrôle
  sécheresse), `POST /notifications/{id}/reporter` (masque 24 h, alertes du même espace comprises, y compris celles
  émises entre-temps par le worker), `POST /notifications/tout-marquer-lu`. Préférence personnelle
  `point_du_matin` (`PUT /users/me/preferences`, désactivée par défaut) et tâche quotidienne du worker
  (`POINT_DU_MATIN_HEURE`, 7 h) : récapitulatif texte + HTML (espaces à arroser aujourd'hui, critiques, arrosages
  interdits, niveau sécheresse, lien `APP_URL`), un envoi par jour et par abonné, lien de désabonnement signé
  (`POST /notifications/desabonnement`, page `/desabonnement`). Service `infrastructure/services/courriel.py`
  (SMTP STARTTLS/SSL, `SMTP_*` ; sans configuration : journalisation seulement, jamais d'échec). Service
  docker-compose `mailpit` (profil `dev`). Front : centre d'alertes `/alertes` (regroupement par zone,
  « Planifier », « Reporter 24 h », « Tout marquer comme lu »), cloche avec « Tout marquer comme lu » et lien vers
  le centre, interrupteur « Point du matin par e-mail » dans Paramètres. Migration `f01_alertes_point_du_matin`.
- Front : tableau de bord orienté décision — bloc « À faire aujourd'hui » (espaces à arroser avec date limite et
  dose, arrosages interdits par l'arrêté, reports dus à la pluie, espaces à surveiller ; espaces sans prévision ou
  sans bilan signalés), synthèse sécheresse (niveaux VigiEau, `GET /secheresse/etat`), indicateurs clés calculés
  par le bilan, accès rapide, état de chaque espace ; mesures simulées (CO₂, « humidité du sol », stress
  thermique) retirées. Accueil selon le rôle après connexion et sur « / » (lecteur → bulletin, technicien →
  ma tournée, gestionnaire et admin → tableau de bord ; tableau de bord tant que ces pages ne sont pas livrées).
  « À surveiller » inclut tout espace au statut « A surveiller » (même sans passage en Critique prévu), plages
  interdites écrites « 11 h–18 h », focus clavier gardé quand un espace change de groupe, page introuvable
  renvoyant à l'accueil du rôle. Bandeau canicule en attente du lot B09.
- Front : carnet de santé de l'espace (`/espaces/:id`, liens depuis la liste des espaces et le tableau de bord) :
  statut, niveau VigiEau, décision du jour avec date de bascule et dose, « Pourquoi ce statut ? », réserve en eau
  sur 90 jours (seuil RFU, zone critique, pluie et arrosages), prévision J à J+7 avec probabilité de pluie, termes
  du bilan, interventions récentes, informations agronomiques ; arrosage pré-rempli (technicien), modification
  de l'espace (gestionnaire). Composant `Graphique` (SVG sans dépendance, tableau de données équivalent,
  info-bulles au survol, au toucher et au clavier, consignes clavier affichées, Échap au survol, barres hachurées
  pour la deuxième série). Courbe prolongée jusqu'à aujourd'hui (calcul interrompu signalé), actualisation
  automatique toutes les 5 minutes, échecs annoncés comme des erreurs. Sections en attente du back affichées
  « En attente » : plantations (B07), simulateur de conversion (B09), contour de l'espace (B11) ; lien depuis
  la carte à la piste F01.
- Multi-organisations : une instance sert plusieurs collectivités cloisonnées ; les agents d'une même
  organisation partagent son patrimoine. Rôles `admin`, `gestionnaire`, `technicien`, `lecteur` (élu, lecture
  seule) appliqués à toutes les routes d'écriture ; administrateur de la plateforme (`est_superadmin`).
- Routes `/organisations/moi` (nom, paramètres métier), `/organisations/moi/membres` (rôle, désactivation ;
  dernier admin protégé) et `POST /organisations` (superadmin). `create_user.py --organisation --role --superadmin`.
- Front : nom de l'organisation dans la barre latérale, gestion des membres dans Paramètres, actions
  masquées selon le rôle ; champ facultatif « collectivité » à l'inscription.
- Plantations sous garantie (`/espaces-verts/{id}/plantations`, `/plantations`, taux de reprise par année ;
  migration `0007_plantations`) et tournée d'arrosage du jour (`GET /tournees/aujourdhui` : priorités,
  rotations de la tonne à eau, ordre du plus proche voisin depuis le dépôt ; arrêt « fait » = arrosage terminé).
- Comptabilité de l'eau et rapport d'impact : `GET /impact?du&au` (besoin théorique, volumes recommandé, réel et
  de référence, économies en m³ et en € sur un périmètre explicite, taux de couverture et rapports au besoin
  « à climat constant » limités aux jours ayant un bilan FAO-56 des espaces de surface connue (climat neutralisé
  seulement pour une référence estimée ; couverture partielle signalée), énergie de rafraîchissement,
  carbone ; chaque chiffre avec sa méthode et sa fiabilité ; économies non calculables plutôt qu'inventées sans
  bilan FAO-56 ; détail par espace), `GET /impact/bulletin?mois=AAAA-MM` (4 chiffres clés pour l'élu, phrases,
  comparaison au mois précédent, aux mêmes jours pour le mois en cours) et
  paramètres `GET`/`PUT /organisations/moi/impact` (prix du m³, pratique d'arrosage de référence, saison) ;
  lectures limitées à 30 par utilisateur et par minute ; écritures de `organisations.parametres` sous verrou de
  ligne (plus d'écrasement entre `PUT /moi`, `/moi/secheresse` et `/moi/impact`).
- Priorités canicule et simulateur de conversion : sensibilité d'usage des espaces (`sensibilite` : école, crèche,
  EHPAD, hôpital, autre ; migration `0008_canicule_sensibilite`) ; vigilance quand la température maximale prévue
  atteint le seuil de l'organisation (`seuil_canicule_c`, défaut 33 °C) sur J..J+2 : espaces sensibles en tête de
  la tournée et du tri sécheresse, « épisode de chaleur prévu » au tableau de bord, `canicule` et
  `temperature_max_c` dans la prévision ; `POST`/`GET /espaces-verts/{id}/simulation-conversion` (besoin annuel
  avant et après conversion vers prairie, massif sec ou arbustes paillés, coefficients WUCOLS, m³ et €/an ; ET0 des
  bilans conservés si au moins 300 jours, sinon `et0_annuelle_defaut_mm`, défaut 750 mm/an). Front : champ
  « Public sensible à la chaleur » des espaces et bandeau « Épisode de chaleur prévu » du tableau de bord.
- Exploitation (migration `0009_exploitation`) : archivage des espaces au lieu de la suppression (`archive_le` ;
  `GET /espaces-verts/archives`, `POST /espaces-verts/{id}/restaurer` ; suppression définitive réservée à l'admin
  avec `?definitif=true&confirmation=<nom>`) ; `mesures.source` (`modele`/`capteur`), une seule mesure « modèle »
  par espace et par jour, mesure capteur de moins de 6 h préférée ; signal de vie du worker (`travaux_planifies`,
  `GET /health/worker`, âge du dernier passage dans `/health/ready`) ; suivi des erreurs Sentry/GlitchTip
  optionnel (`SENTRY_DSN`, sans données personnelles) ; clé Open-Meteo commerciale optionnelle
  (`OPEN_METEO_API_KEY`). Front : « Archiver l'espace » et vue « Espaces archivés » de l'administrateur.

### Modifié
- Page Espaces : boutons « Recalculer les zones » et « Actualiser VigiEau » retirés (tâches automatiques), en-tête
  sur une ligne avec lien vers les réglages des zones, bouton « Archives » accessible sur mobile ; aides sous les
  champs retirées des fenêtres de création et de modification ; libellé « Actualisation… » du tableau de bord
  différé de 800 ms.
- Migration `0002_organisations` : « Organisation par défaut » pour les données existantes ; rôles
  `manager` et `user` → `gestionnaire` ; l'ancien propriétaire d'un espace devient son créateur (`cree_par`).
- L'inscription crée une nouvelle organisation dont le compte est administrateur (provisoire, avant l'invitation).
- `GET /espaces-verts` : `user_id` remplacé par `organisation_id` et `cree_par`.
- `DELETE /espaces-verts/{id}` archive l'espace (historique conservé) au lieu de le supprimer ; `GET /health/ready`
  renvoie `{status, base, worker}` (`status` `degrade` si le worker est en retard, toujours 200).
- `/vegetal/*` : ouvert au gestionnaire, limité au patrimoine de son organisation (et non plus à toute la base).
- Alerte de stress critique envoyée aux membres actifs qui interviennent (admin, gestionnaire, technicien).

### Sécurité
- Isolation par la base (PostgreSQL) : Row Level Security forcée sur les tables métier, contexte
  d'organisation reposé à chaque transaction ; avertissement au démarrage si le rôle de connexion
  l'ignore (superutilisateur).
- API et front publiés sur `127.0.0.1` par défaut (`API_BIND`, `FRONT_BIND`) : en production, seul le
  reverse proxy TLS y accède.
- Proxys de confiance configurables (`TRUSTED_PROXIES` → `--forwarded-allow-ips`) ; connexion limitée par
  identifiant (`AUTH_RATE_LIMIT`) et par IP (`AUTH_RATE_LIMIT_IP`, 100) : 10 mauvais mots de passe ne
  bloquent plus toute une collectivité derrière la même IP.
- Documentation interactive fermée par défaut (`ENABLE_DOCS=false` : `/docs`, `/redoc`, `/openapi.json` en 404).

### Corrigé
- Front : l'heure et la fraîcheur des données avancent seules, sans recharger la page. Horloge de
  l'en-tête (la date bascule à minuit) ; tableau de bord « Données mises à jour il y a X » distinct de
  « Mesures calculées à 14 h 00 », actualisation immédiate au retour sur l'onglet, avertissement si
  l'actualisation échoue ou si les données datent de plus de 2 min ; notifications relues chaque minute ;
  interventions récentes datées « il y a … » dans Rapports. Heures ISO sans fuseau lues en UTC.
  Hooks `useHorloge` et `useActualisationPeriodique`, composant `Horodatage`, tests unitaires
  (`npm run test:unitaires`) et de bout en bout avec horloge simulée (`e2e/horloge.spec.js`).
  Une requête restée sans réponse est abandonnée après 15 s et signalée comme un échec (elle ne
  bloque plus les actualisations suivantes) ; une actualisation demandée pendant une autre est
  relancée à sa fin ; le bouton Actualiser garde le focus ; premier chargement en échec sans état
  vide trompeur ; heure exacte en texte accessible ; dates d'une autre année précisées, nom de
  l'export CSV à la date locale.
- Jour du bilan hydrique calculé dans le fuseau métier (`FUSEAU_HORAIRE`, Europe/Paris) et non en UTC,
  comme les cumuls météo Open-Meteo : entre 0 h et 2 h, le bilan de la veille n'est plus écrasé.
- Impact carbone : facteur sourcé (Nowak & Crane, 2002 : ≈ 1,12 kg CO₂/m²/an, majorant) au lieu
  d'environ 18 kg/m²/an ; l'API indique `estimation_grossiere` et `methode`. Le détail par zone est
  désormais projeté sur l'année, comme les totaux.

## [1.0.0-rc1] — 2026-10-04 (version candidate)

Première version candidate après la reprise du projet. Plan et décisions :
`PLAN_ARCHITECTE_2026-10-03.md` ; rapport de recette : `documentation/recette_v1.0.0-rc1.md`.

### Sécurité
- Secrets retirés du code et des fichiers versionnés (clé OpenWeather, secret JWT, base SQLite
  contenant des comptes) ; scan de secrets en CI. **Rotation des clés et purge de l'historique
  restent à faire** (voir le guide d'exploitation).
- Session par cookie `httpOnly` + `SameSite=Lax` + `Secure`, protection CSRF, PyJWT (remplace
  python-jose), limitation de débit sur la connexion et l'inscription, mot de passe de 12 caractères
  minimum, `SECRET_KEY` de 32 caractères minimum.
- Isolation stricte entre comptes (plusieurs accès aux données d'autres utilisateurs corrigés),
  plus d'escalade de privilèges à l'inscription, comptes désactivés bloqués immédiatement.
- En-têtes de sécurité et CSP sur l'API et le front, erreurs 500 génériques, images Docker non root.
- Dépendances : CVE corrigées (PyJWT, python-multipart, python-dotenv, requests, react-router,
  postcss…) ; pip-audit et npm audit à zéro.

### Corrigé
- API réellement fonctionnelle : préfixes de routes doublés, une dizaine de routes en erreur 500,
  modules qui ne s'importaient pas, création et édition d'espace impossibles côté front.
- Bilan hydrique : la réserve en eau était décomptée à chaque passage du job (720 fois par jour) ;
  calcul journalier idempotent à partir de la météo réelle.
- Interblocage de l'API sous charge (dépendance `async` bloquant la boucle d'événements) ; requêtes
  N+1 sur les espaces, le tableau de bord et les zones.
- Clustering : centroïdes enregistrés en coordonnées normalisées (fausses positions).
- Données inventées supprimées (valeurs aléatoires, O₂ constant, notifications et rapports factices).
- Conteneur front marqué « unhealthy » en permanence ; bouton mobile animé en boucle.

### Ajouté
- Schéma PostgreSQL v1 piloté par Alembic : contraintes d'intégrité, cascades, index, dates avec fuseau.
- Service worker dédié aux tâches planifiées ; notifications de stress hydrique critique.
- CRUD des interventions (repris de la branche de Lucresse) ; boutons d'action du tableau de bord.
- Page Rapports (historique réel, filtres, export CSV, impression) ; page Paramètres.
- Design system (tokens sémantiques, thèmes clair et sombre), accessibilité WCAG 2.1 AA vérifiée
  par audit automatique (axe-core).
- Catalogue iNaturalist rechargé proprement (1 258 plantes, 80 auxiliaires).
- Tests : 70 tests back (96 % de couverture, SQLite et PostgreSQL), 20 tests de bout en bout
  Playwright (bureau et mobile) ; CI complète ; test de charge ; scripts de sauvegarde et restauration.

### Retiré
- Environ 80 fichiers de code mort ou cassé ; `node_modules`, `dist/` et la base SQLite du dépôt ;
  dépendances inutilisées (passlib, python-jose, python-weather, websockets, framer-motion).

### Notes de migration
- Toute base de développement créée avant octobre 2026 doit être recréée (`docker compose down -v`) :
  la migration de référence a été remplacée par `0001_schema_v1`.
- Nouvelles variables d'environnement : voir `.env.example` et `documentation/Doc_back_end.md`.
