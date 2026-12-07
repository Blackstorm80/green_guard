# Documentation technique du back-end GreenGuard

> À jour au 2026-10-07 (phase 3, multi-organisations ; comptabilité de l'eau et rapport d'impact ; priorités canicule et simulateur de conversion). Le **contrat d'API de référence** est le schéma OpenAPI
> généré par FastAPI : `http://localhost:8000/docs` (Swagger) ou `/openapi.json`, servis
> uniquement si `ENABLE_DOCS=true` (développement ; 404 sinon).

## 1. Architecture

Architecture en couches (Onion) : les dépendances vont toujours vers le domaine.

| Couche | Dossier | Rôle |
|---|---|---|
| Domaine | `domain/logic/`, `domain/ports/`, `domain/models.py` | Calculs purs (moteur hydrique FAO-56, bilan hydrique, prévision à 7 jours et décision, mode sécheresse, plantations et taux de reprise, tournée d'arrosage, comptabilité de l'eau et impact, priorités canicule, simulateur de conversion, stress, clustering, arrosage, carbone, droits par rôle, slugs d'organisation) et interfaces (ports) |
| Application | `application/use_cases/`, `application/dto/` | Orchestration des cas d'usage, objets de sortie |
| Infrastructure | `infrastructure/` | Base de données, repositories, services externes (Open-Meteo), job planifié, logs |
| API | `api/`, `schema/`, `main.py` | Routes FastAPI, authentification, middlewares, schémas de validation |

Écart connu (ADR-3, post-v1) : les entités du domaine sont encore des modèles SQLAlchemy
(`domain/models.py`). La logique de `domain/logic/` n'accède jamais à la base, ce qui la
rend testable sans base (voir `tests/test_domaine.py`).

```text
back_end/
├── main.py                      # Application FastAPI : middlewares, CORS, routes (préfixe unique /api/v1)
├── worker.py                    # Service worker : tâches planifiées (une seule instance)
├── config.py                    # Seul module qui lit les variables d'environnement
├── api/
│   ├── deps/auth.py             # bcrypt, JWT (PyJWT), cookie de session, CSRF, exiger_role / exiger_superadmin
│   ├── deps/rate_limit.py       # Limitation de débit (login, inscription, actualisation sécheresse, impact)
│   ├── middleware.py            # En-têtes de sécurité, X-Request-ID, journal d'accès, erreur 500 générique
│   └── v1/endpoints/            # Une ressource par fichier
├── application/use_cases/       # capteurs, interventions, zones, météo, végétal, bilans journaliers (génération,
│                                # rattrapage), bilans hydriques (historique, diagnostic expliqué), prévision, organisations,
│                                # sécheresse, plantations, tournées, notifications (alertes actionnables), point du matin,
│                                # impact (rapport, bulletin mensuel), canicule (épisode de chaleur, espaces prioritaires),
│                                # conversion (simulateur)
├── domain/logic/                # fao56 (moteur hydrique), bilan_hydrique, prevision (7 jours, décision), stress_sanitaire,
│                                # arrosage, bilan_carbone, clustering,
│                                # droits (rôles → permissions), organisations (slug, nom par défaut), secheresse,
│                                # plantations (garantie, taux de reprise), tournees (priorités, rotations, plus proche voisin),
│                                # notifications (action proposée, zone, report), point_du_matin (rédaction de l'e-mail),
│                                # impact (besoin, volumes, économies, climat constant, énergie de rafraîchissement, bulletin)
│                                # canicule (sensibilité, vigilance J..J+2), conversion (couverts WUCOLS, besoin annuel)
├── infrastructure/
│   ├── database.py              # Moteur SQLAlchemy, convention de nommage des contraintes
│   ├── rls.py                   # Contexte d'organisation des transactions PostgreSQL (Row Level Security)
│   ├── jobs/mise_a_jour_capteurs.py   # niveau VigiEau du jour, bilans du jour, mesures, alertes (stress critique, arrosage à prévoir)
│   ├── jobs/point_du_matin.py   # point du matin par e-mail aux abonnés (chaque jour) ; jobs/planification.py : horaires
│   ├── repositories/            # espaces verts, bilans hydriques, apports d'eau (arrosages), organisations et membres,
│   │                            # restrictions sécheresse, plantations, interventions (arrosages réalisés, en attente), notifications
│   └── services/                # Open-Meteo (conditions, série passée, prévision ; cache par point), VigiEau (niveau sécheresse ; cache par point et par jour), lecture capteurs groupée,
│                                # courriel (SMTP), jeton de désabonnement (JWT signé)
├── alembic/                     # Migrations : seule source du schéma
├── scripts/load/taxonomy.py     # Chargement du catalogue iNaturalist
└── tests/                       # pytest (SQLite par défaut, PostgreSQL via TEST_DATABASE_URL)
```

## 2. Ressources de l'API (`/api/v1`)

Une instance sert plusieurs **organisations** (collectivités) totalement cloisonnées ; les membres
d'une même organisation partagent son patrimoine. Lecture : tout membre. Écriture : selon le rôle (§ 3).

| Préfixe | Lecture | Écriture | Contenu |
|---|---|---|---|
| `/auth` | public (limité en débit) | public | `POST /login` (formulaire OAuth2), `POST /register` (JSON, crée une organisation), `POST /logout` |
| `/users` | connecté | connecté (soi-même) | `GET /me` (dont `organisation {id, nom}`, `role`, `permissions`, `est_superadmin`, `point_du_matin`), `PUT /me/preferences` (`point_du_matin` : point du matin par e-mail, tous les rôles ; `null` ou absent : inchangé), `GET /me/notifications?limit=10` (mêmes champs que `GET /notifications/`) |
| `/organisations` | connecté | voir colonne Contenu | `GET /moi` ; `PUT /moi` (paramètres : gestionnaire ; nom : admin ; clés de la tournée validées, 422 sinon : `depot_lat` et `depot_lon` ensemble, de -90 à 90 et de -180 à 180, `capacite_citerne_l` de 0 exclu à 100 000 L, `seuil_canicule_c` de 25 à 45 °C (défaut 33), `et0_annuelle_defaut_mm` de 300 à 2 000 mm (défaut 750) ; les clés `secheresse`, `impact` et `zones` y sont ignorées et conservées) ; `GET /moi/zones` (tout membre : réglages des zones intelligentes, `personnalises`, zones actuelles) ; `PUT /moi/zones` (gestionnaire : réglages validés, 422 sinon ; zones recalculées aussitôt et renvoyées, § 4) ; `GET /moi/impact` (paramètres du rapport d'impact, tout membre) ; `PUT /moi/impact` (gestionnaire : prix du m³, référence d'arrosage, saison, § 4) ; `GET /moi/secheresse` (règles sécheresse effectives, lisibles par tout membre : écart assumé au cahier des charges « lecture admin », les techniciens doivent connaître la plage autorisée) ; `PUT /moi/secheresse` (admin : règles par niveau et dérogations, § 4) ; `GET /moi/membres` ; `PUT /moi/membres/{id}` (admin : rôle, désactivation) ; `POST /` (superadmin : organisation + premier admin) |
| `/espaces-verts` | connecté | gestionnaire | CRUD ; `DELETE /{id}` **archive** l'espace (`archive_le` ; historique, bilans, arrosages et registre conservés ; il sort des listes et des calculs), `GET /archives` et `POST /{id}/restaurer` (gestionnaire), `DELETE /{id}?definitif=true&confirmation=<nom exact>` : suppression définitive réservée à l'admin, sur un espace archivé (403 / 409 / 422) ; champs (`reserve_utile_effective_mm` en lecture, `debit_arrosage_l_min` facultatif, `source_eau` `reseau`/`forage`/`recuperation`/`riviere` (défaut `reseau`), `date_plantation` facultative, `sensibilite` `aucune`/`ecole`/`creche`/`ehpad`/`hopital`/`autre` (défaut `aucune`, jamais vide)) ; `GET /{id}/bilans?jours=30` (historique des bilans et de leurs termes, 1 à 365 jours, par date croissante) ; `GET /{id}/prevision` (réserve projetée J..J+7, dates de bascule, décision, `temperature_max_c` par jour et `canicule` ; 409 sans bilan FAO-56 récent, 502 si la météo prévue est indisponible ; § 4) ; `POST /{id}/simulation-conversion` `{couvert_cible}` (gestionnaire) et `GET /{id}/simulation-conversion?couvert_cible=` (tout membre, élu compris) : simulateur de conversion, calcul seul (§ 4) |
| `/espaces-verts/import` | connecté | gestionnaire | `GET /import/modele.csv` (modèle UTF-8 avec BOM, séparateur « ; », deux exemples) ; `POST /import?mode=apercu\|validation` (multipart, champ `fichier`) : rapport ligne par ligne (valeurs normalisées, origine de la position, score de géocodage, erreurs, avertissements), rien n'est écrit en aperçu ; `validation` crée les lignes valides en une transaction puis recalcule les zones une fois (`espace_id` de chaque ligne créée) ; 413 au-delà de 2 Mo, 422 pour un fichier refusé en entier, 429 au-delà de 20 analyses par organisation et par 10 minutes ; § 4 |
| `/espaces-verts/{id}/plantations` | connecté | gestionnaire (création, suppression, tous champs) ; technicien (`statut` seul, 403 sinon) | CRUD des plantations de l'espace (`espece_libelle`, `nombre`, `date_plantation` non future, `fin_garantie` défaut + 1 an, `statut` `en_garantie`/`reprise`/`echec`/`remplacee`, `notes`) ; `garantie_a_constater` en lecture (garantie échue, statut encore `en_garantie`) ; § 4 |
| `/plantations` | connecté | — | `GET /?statut=` (plantations de l'organisation, avec `espace_nom`) ; `GET /taux-reprise` (par année de plantation et `ensemble`, pondéré par le nombre de végétaux, `methode`) |
| `/tournees` | technicien | technicien | `GET /aujourdhui?capacite_citerne_l=` (tournée d'arrosage du jour : rotations, arrêts ordonnés, dose en litres, exclus, arrosages déjà faits, avertissements, `canicule` ; lecteur 403) ; `POST /aujourdhui/arrets/{espace_id}/fait` (`volume_eau_l` > 0, `realisee_le` et `description` facultatifs : crée l'intervention d'arrosage terminée, mêmes contrôles et mêmes effets qu'un `POST /interventions/`, 201) ; § 4 |
| `/zones` | connecté | gestionnaire | `GET /` (zones de l'organisation) ; `POST /clustering/rebuild` (recalcul immédiat selon les réglages ; 400 sans espace actif). Le recalcul est par ailleurs automatique (§ 4) |
| `/capteurs` | connecté | — | `GET /dashboard` (synthèse, lectures avec `dose_recommandee`, `decision` et `date_bascule` de la prévision à 7 jours, `secheresse` (niveau VigiEau du jour, priorité d'arrosage, `prioritaire_canicule`), `date_calcul`, météo extérieure, `canicule` : « épisode de chaleur prévu » et espaces prioritaires) |
| `/interventions` | connecté | technicien (création, suivi) ; gestionnaire (suppression) | `GET /urgent`, CRUD ; un arrosage terminé avec un volume est compté dans le bilan (`arrosage_compte_mm` en lecture, § 4) ; un arrosage interdit par l'arrêté sécheresse est refusé (**409**, motif dans `detail`), sinon son registre est figé (`realisee_par`, `secheresse_*`, `avertissement_secheresse`) |
| `/secheresse` | connecté | voir colonne Contenu | `GET /etat` (tout membre : niveau VigiEau du jour par espace, par priorité d'arrosage, canicule d'abord, synthèse et `canicule`) ; `POST /actualiser` (gestionnaire, admin : relevé immédiat) ; `GET /registre?du&au` (CSV ; gestionnaire, admin **et lecteur**, technicien exclu ; dates de 2000-01-01 à 2100-12-31, 3 ans au plus) |
| `/impact` | connecté (lecteur compris) | — | `GET /?du&au` (comptabilité de l'eau de la période : synthèse de l'organisation, chaque chiffre avec `methode` et `fiabilite`, détail par espace ; défaut du 1er janvier à aujourd'hui, `au` ramené à aujourd'hui, 3 ans au plus) ; `GET /bulletin?mois=AAAA-MM` (bulletin pour l'élu : 4 chiffres clés, phrases, comparaison au mois précédent ; défaut : mois précédent ; mois futur 422) ; 30 lectures par utilisateur et par minute, rapport et bulletin confondus (429 et `Retry-After` au-delà) ; § 4 |
| `/notifications` | connecté (les siennes) | connecté (les siennes) ; planifier : technicien | `GET /?reportees=false&limite=200` (les plus récentes d'abord : `espace_id`, `espace_nom`, `zone` de regroupement, `action_possible` `planifier_arrosage`/`voir`/`null`, `arrosage_en_attente`, `reporte_jusqu_au`, `is_read`, `created_at` ; alertes reportées omises sauf `reportees=true`) ; `POST /{id}/mark-as-read` ; `POST /tout-marquer-lu` (`{marquees}`) ; `POST /{id}/reporter` (masque 24 h, `{notification, reportees}`) ; `POST /{id}/planifier` (technicien, 201 : `{intervention, notification}` ; 409 si l'action n'est plus proposée ou si l'arrêté l'interdit, motif dans `detail`) ; `POST /desabonnement` (**public**, `{jeton}` du lien de l'e-mail, 400 si invalide ou expiré, 20 essais par IP et par 10 min) ; § 4 |
| `/catalogue` | connecté | — | `GET /plantes`, `GET /auxiliaires` (pagination `offset`/`limit`) |
| `/meteo` | connecté | — | `GET /actuelle?lat&lon`, `GET /{ville}` |
| `/vegetal` | gestionnaire | — | `GET /etat-global`, `GET /impact-carbone` (patrimoine de l'organisation) |
| `/health` | public / connecté | admin (`/worker`) | `GET /live`, `GET /ready` (base et signal de vie du worker : `status` `ok`/`degrade`, `worker.age_secondes` ; 200 même dégradé, 503 si la base est injoignable), `GET /worker` (détail du dernier passage ; compteurs et message au superadmin seulement), `POST /diagnostic` (lecture seule : statut, message, `explication` calculée, `dose_recommandee`, `conseil_arrosage`, mesures et termes du dernier bilan) |

« gestionnaire » se lit « gestionnaire ou admin », « technicien » « technicien, gestionnaire ou admin ».

Règle d'isolation : toute ressource est filtrée sur l'**organisation** de l'utilisateur (directement,
ou via l'espace auquel elle est rattachée) ; les notifications restent personnelles. Un objet d'une
autre organisation répond **404** (et non 403), pour ne pas révéler son existence.

**Inscription (provisoire)** : `POST /auth/register` crée une nouvelle organisation (`organisation`,
facultatif, sinon « Organisation de <nom> ») dont le compte est administrateur. Rejoindre une
organisation existante passera par une invitation (lot Confiance) ; d'ici là, l'admin de la plateforme
ajoute les agents avec `create_user.py --organisation <slug> --role <rôle>`.

## 3. Sécurité

- **Session** : JWT HS256 (60 min, `iat`, `jti`, `type`) dans le cookie `gg_session`
  (`HttpOnly`, `Secure`, `SameSite=Lax`, chemin `/api`). L'en-tête `Authorization: Bearer`
  reste accepté pour Swagger et les scripts.
- **CSRF** : une écriture authentifiée par cookie exige l'en-tête `X-Requested-With`.
- **Mots de passe** : bcrypt, 12 caractères minimum. **`SECRET_KEY`** : 32 caractères minimum.
- **Rôles** dans l'organisation, relus en base à chaque requête (jamais depuis le jeton) ; un compte
  désactivé perd l'accès immédiatement. Dépendance `exiger_role(*roles)` sur toutes les routes d'écriture
  (`domain/logic/droits.py`) :

  | Rôle | Droits |
  |---|---|
  | `lecteur` (élu) | consultation seule |
  | `technicien` | + créer et suivre (terminer) une intervention, tournée du jour, statut d'une plantation |
  | `gestionnaire` | + espaces, plantations, zones, suppression d'intervention, paramètres métier (dont ceux de l'impact), indicateurs végétaux |
  | `admin` | + nom de l'organisation, membres (rôle, désactivation) ; l'organisation garde toujours un admin actif |

  `est_superadmin` (administrateur de la plateforme, indépendant du rôle) : création d'organisations.
- **Isolation par la base** (défense en profondeur, PostgreSQL) : Row Level Security avec
  `FORCE ROW LEVEL SECURITY` (migration `0002_organisations`). Politique :
  `organisation_id = app.organisation_id OR app.contourner_rls = 'on'` sur `organisations`, `users`,
  `espaces_verts`, `zones_intelligentes`, `clustering_configs` (la configuration d'instance, sans
  organisation, reste lisible par tous) ; sous-requête sur `espaces_verts` pour les tables rattachées
  à un espace (mesures, bilans, capteurs, interventions, alertes, arrosages, zone_espaces, ainsi que
  restrictions_secheresse et plantations, migrations 0006 et 0007) ; sur `users`
  pour les notifications. Le contexte est posé en local à la transaction (`set_config(…, true)`, comme
  `SET LOCAL`) et donc **reposé au début de chaque transaction** par l'événement `after_begin` de la
  fabrique de sessions, à partir de `session.info` renseigné par l'authentification (`infrastructure/rls.py`).
  Contournement explicite et limité : lecture du compte à l'authentification, inscription, création
  d'organisation, liste des organisations par le worker (chaque organisation est ensuite traitée dans
  son contexte), scripts d'administration, migrations Alembic. **La RLS ne s'applique pas à un
  superutilisateur ni à un rôle `BYPASSRLS`** : l'API doit se connecter avec un rôle dédié
  (voir `exploitation.md`) ; sinon elle l'indique au démarrage par un avertissement. Sous SQLite, seul le
  filtrage applicatif s'applique.
- **Limitation de débit** (en mémoire, fenêtre `AUTH_RATE_WINDOW_S`) : la connexion est limitée
  par identifiant (e-mail en minuscules, `AUTH_RATE_LIMIT`) **et** par IP (`AUTH_RATE_LIMIT_IP`, large :
  toute une collectivité peut sortir par la même IP) ; l'inscription par IP (`AUTH_RATE_LIMIT`).
  Le 429 est identique que le compte existe ou non. Derrière un reverse proxy, l'IP du client n'est
  connue que si ce proxy figure dans `TRUSTED_PROXIES` (`--forwarded-allow-ips` d'uvicorn).
  Lectures coûteuses : `GET /impact` et `GET /impact/bulletin`, 30 par utilisateur et par minute (§ Comptabilité
  de l'eau) ; `POST /secheresse/actualiser`, 5 par organisation et par tranche de 10 minutes.
- **Documentation interactive** (`/docs`, `/redoc`, `/openapi.json`) : fermée par défaut (`ENABLE_DOCS`).
- **En-têtes** : CSP stricte (sauf `/docs` quand elle est ouverte), `X-Frame-Options: DENY`, `nosniff`,
  `Referrer-Policy`, HSTS si `HSTS=true`. Les erreurs 500 ne renvoient qu'un message
  générique et un `request_id` à retrouver dans les logs.

## 4. Métier

### Bilan hydrique journalier (moteur FAO-56 paysager)
`domain/logic/fao56.py` (calcul pur) et `application/use_cases/generer_bilans_hydriques_journaliers.py`,
appelé chaque heure par le worker. Référence : FAO Irrigation and Drainage Paper 56 (1998), chapitre 8.

Le « jour » est celui de `FUSEAU_HORAIRE` (Europe/Paris par défaut), pour le bilan comme pour les
cumuls météo demandés à Open-Meteo : un passage à 0 h 30 (heure de Paris) produit le bilan du jour
qui commence sans écraser celui de la veille. Arrosages et notifications sont comptés sur ce même jour
(voir « Boucle arrosage → bilan » pour l'origine des arrosages).

**Réserve de l'espace.** `TAW = Δθ × Zr × 1000` (mm). Δθ par texture (FAO-56 tableau 19, milieu de
fourchette) : Sableux 0,08 ; Limoneux 0,155 ; Limon-Argileux 0,155 ; Argileux 0,16 ; inconnue 0,14.
Zr = `profondeur_racinaire` (cm / 100) si renseignée, sinon selon le type d'espace : gazon, pelouse,
Square 0,3 m ; Jardin, massif 0,4 ; Parc 0,5 ; arbres, Rue 0,8 ; Toiture 0,15 ; autre 0,4.
`RAW = p × TAW`, p = 0,5. **Règle de surcharge** : `reserve_utile_max` est facultatif ; NULL (cas par
défaut) = TAW calculée ; une valeur saisie la remplace. `reserve_utile_effective_mm` (lecture) donne
la réserve réellement utilisée. `coefficient_cultural` est le coefficient paysager KL (défaut 0,8, gazon).

**Bilan d'une journée** sur l'épuisement racinaire Dr (mm, 0 = réserve pleine) :
1. Météo du jour (Open-Meteo) : ET0 et cumul de pluie, mis en cache par point (~10 km, 15 min).
2. Point de départ : `epuisement_fin_mm` du dernier bilan **antérieur** au jour (réserve pleine s'il
   n'y en a pas ; pour un bilan `historique-v1`, indice de stress × TAW actuelle).
3. Pluie efficace Pe = pluie si pluie ≥ 2 mm, sinon 0 (petite pluie interceptée et ré-évaporée ;
   ruissellement négligé). Ks = 1 si Dr ≤ RAW, sinon (TAW − Dr) / (TAW − RAW), évalué sur Dr de début
   de journée. ETc = ET0 × KL × Ks.
4. `Dr_fin = Dr_début − Pe − arrosage + ETc + DP`, borné à [0, TAW] ; DP = drainage profond (eau au-delà
   de la capacité au champ), calculé et conservé. ETc est bornée par l'eau restante : le bilan est fermé.
5. Statut : *Optimal* si Dr ≤ RAW ; *A surveiller* jusqu'à RAW + (TAW − RAW) / 2 ; *Critique* au-delà.
   `indice_stress = Dr / TAW` ; `reserve_utile_fin_journee = TAW − Dr`.
6. Tous les termes sont **conservés** dans `bilans_hydriques` (`et0_mm`, `kl`, `ks`, `etc_mm`, `pluie_mm`,
   `pluie_efficace_mm`, `arrosage_mm`, `drainage_mm`, `epuisement_debut_mm`, `epuisement_fin_mm`,
   `taw_mm`, `raw_mm`, `version_modele` = `fao56-paysager-1`, `source_meteo`). Les bilans antérieurs
   (migration `0003_moteur_fao56`) portent `version_modele = historique-v1` et des termes NULL.
7. Le bilan du jour est **remplacé** s'il existe déjà (idempotent : relancer ne décompte pas deux fois).
8. Une mesure est enregistrée ; un espace *Critique* déclenche une notification (une par jour).

**Rattrapage.** Si le dernier bilan date de plus d'un jour (worker arrêté…), chaque jour manquant est
recalculé dans l'ordre avec la série journalière passée d'Open-Meteo (`start_date`/`end_date`, ET0 et
pluie dans le fuseau métier) et les arrosages de chaque jour, puis le jour courant. 92 jours au plus
(limite d'Open-Meteo) : au-delà, la chaîne repart du dernier bilan connu. Si la série est indisponible
ou incomplète, rien n'est écrit pour l'espace (ni le jour courant, pour ne pas enchaîner sur un trou) ;
le rattrapage est retenté au passage suivant.

**Diagnostic expliqué.** `POST /health/diagnostic` ajoute une phrase calculée sur les 30 derniers bilans,
par exemple « Réserve à 34 % : il a manqué 18 mm depuis la dernière pluie (9 mm, il y a 2 jours) ;
évapotranspiration de 4,2 mm/j. » (ETc moyenne sur 7 jours ; absente pour un bilan `historique-v1`).

Comparé à l'ancien modèle (réserve fixe de 100 mm, facteur de sol empirique, seuils 0,3 / 0,6 sur la
réserve), un gazon sur limon (Zr 0,3 m, TAW 46,5 mm) à ET0 4 mm/j sans pluie passe « A surveiller » au
jour 8 au lieu de 10 et « Critique » au jour 12 au lieu de 19 (même coefficient 0,8). Les tables de sols
et de profondeurs restent **à faire valider par un agronome partenaire**.

### Boucle arrosage → bilan
`application/use_cases/interventions.py` (`synchroniser_action_irrigation`), appelé par chaque écriture
d'une intervention (`POST`, `PUT`, `DELETE /interventions`), dans la même transaction.

- Une intervention de type `arrosage` **terminée** (passée à `terminee`, ou créée directement avec
  `statut: "terminee"`) avec `volume_eau_l > 0` crée un apport `actions_irrigation` :
  `quantite_mm = volume_eau_l / surface_m2` (1 L/m² = 1 mm), horodaté à `realisee_le` (posée à
  l'instant de la saisie si absente). Le volume saisi est le volume réellement versé : l'efficacité du
  système n'est pas déduite, l'excédent éventuel sort du bilan par drainage.
- `actions_irrigation.intervention_id` est **unique** : terminer de nouveau, ou corriger le volume, met
  à jour l'apport existant, jamais de double comptage. Repasser l'intervention en `planifiee` ou
  `en_cours` (annulation : `realisee_le` est effacée), changer son type, ramener le volume à 0 ou la
  supprimer retire l'apport.
- **Surface inconnue** (nulle ou absente) : refus **422** avec un message clair (« Surface de l'espace
  inconnue : renseignez sa surface… »), rien n'est enregistré. Choix retenu plutôt qu'une hauteur d'eau
  saisie à la main : une seule source de vérité (le volume), et la surface sert aussi à la dose.
  Un arrosage terminé **sans** volume reste accepté et ne compte rien. `realisee_le` dans le futur
  (au-delà de 5 min de décalage d'horloge) : 422. Volume borné à 10 000 m³.
- **Recalcul immédiat** (`recalculer_bilan_espace`) après validation : bilan du jour de l'espace
  recalculé avec le cas d'usage du worker (météo du cache Open-Meteo, 15 min). Pour un arrosage daté
  d'un jour passé, les bilans existants depuis ce jour sont d'abord recalculés dans l'ordre avec la série
  journalière (92 jours au plus). Si la météo est indisponible, l'intervention est tout de même validée :
  le passage horaire suivant recompte l'apport du jour (un jour passé non corrigé garde son bilan).
- Migration `0004_boucle_arrosage` : les arrosages déjà terminés avec un volume (et une surface connue)
  reçoivent leur apport ; les bilans passés ne sont pas recalculés.

### Dose recommandée
`domain/logic/arrosage.py` (`dose_recommandee`, calcul pur), exposée dans chaque lecture de
`GET /capteurs/dashboard` et dans `POST /health/diagnostic` : `dose_recommandee: {mm, litres, minutes}`.

- `mm` = épuisement Dr du dernier bilan (quantité qui ramène la réserve à la capacité au champ),
  plafonné à la TAW, au dixième.
- `litres` = mm × `surface_m2` / efficacité, arrondi au litre ; efficacité selon `type_irrigation` :
  goutte-à-goutte 0,9 ; aspersion 0,75 ; manuel / tuyau 0,7 ; autre ou non renseigné 0,75.
  `null` si la surface est inconnue.
- `minutes` = litres / `debit_arrosage_l_min` (débit de l'espace, facultatif), à la minute supérieure ;
  `null` sans débit.
- `null` pour un bilan `historique-v1` (termes inconnus) ou sans bilan.
- Exemple : Dr 30 mm sur 1 000 m² en aspersion → 40 000 L ; à 100 L/min → 400 min.
  Le diagnostic ajoute `conseil_arrosage`, par exemple « Pour remplir la réserve : 30 mm, soit 40 000 L
  (400 min au débit de l'arrosage). » (`null` si la réserve est pleine).

Le front pré-remplit le volume d'un arrosage déclenché depuis le tableau de bord avec `litres`
(modifiable ; pour une décision `arroser`, la dose de la décision, projetée à la date limite, est préférée) et demande le volume réel au moment de « Terminer » (page Rapports).

### Prévision à 7 jours et décision d'arrosage
`domain/logic/prevision.py` (calcul pur), `application/use_cases/prevision.py`.

- **Météo prévue** : `OpenMeteoService.recuperer_prevision_journaliere` interroge l'API de prévision
  d'Open-Meteo (`daily=et0_fao_evapotranspiration,precipitation_sum,precipitation_probability_max`,
  `timezone=FUSEAU_HORAIRE`, `forecast_days=8` : le premier jour renvoyé est aujourd'hui, il en faut donc
  8 pour couvrir J..J+7). Même cache par point (~10 km, 15 min) et même verrou anti-appels concurrents
  que les conditions du jour, délai d'attente de 10 s ; `temperature_2m_max` est lue aussi (vigilance canicule) : une température absente ou hors de -60..60 °C est ignorée (`null`) sans rendre la prévision inexploitable ; la clé de cache contient le **jour métier**, si bien
  qu'une prévision mise en cache avant minuit n'est pas resservie le lendemain. Un **échec est mémorisé
  60 s** pour ce point, afin qu'un fournisseur en panne ne coûte pas un délai d'attente à chaque lecture du
  tableau de bord. Les valeurs reçues sont contrôlées (nombres finis ; ET0 de 0 à 30 mm, pluie de 0 à
  1 000 mm, probabilité de 0 à 100 %) : une réponse aberrante est traitée comme une panne et n'est pas mise
  en cache. Au-delà de 1 000 entrées, chaque écriture purge les entrées expirées du cache.
- **Projection** : à partir du dernier bilan FAO-56 (du jour, repris tel quel ; ou de la veille, auquel cas
  le jour courant est projeté avec la météo du jour), même moteur que le bilan (`calculer_journee`),
  jour par jour jusqu'à J+7, **sans arrosage futur**. Bilan plus ancien, bilan `historique-v1` ou jour de
  prévision sans ET0 : pas de prévision.
- **Pluie comptée (règle prudente)** : J : cumul du jour (comme le bilan) ; J+1 et J+2 (fenêtre de la
  consigne d'arrosage) : cumul compté seulement si la pluie est **acquise** (probabilité ≥ 70 % **et**
  cumul ≥ 5 mm), sinon 0 ; J+3 à J+7 (indicatif) : cumul × probabilité (probabilité inconnue : 0). Le seuil
  de pluie efficace (2 mm) s'applique ensuite. Sous-estimer la pluie fait au pire arroser un peu tôt ; la
  surestimer laisserait un espace sans eau : une pluie seulement probable ne supprime jamais la consigne.
- **Dates de bascule** : premier jour de la série en « A surveiller » (ou pire) et premier jour en
  « Critique » (J s'il l'est déjà). `date_bascule` du tableau de bord = bascule en Critique.
- **Décision** (horizon de décision J+3 ; au-delà, la prévision est indicative) :

  | Code | Condition | Texte (exemple) |
  |---|---|---|
  | `arroser` | Critique à J+2 ou avant, pluie acquise comprise | « Arroser au plus tard le mardi 14 juillet : critique prévu le mercredi 15 juillet. Pour remplir la réserve : 32,8 mm, soit 43 785 L (438 min au débit de l'arrosage). » |
  | `reporter` | sans pluie, Critique à J+2 ou avant, **mais** la pluie acquise de J+1 ou J+2 maintient l'espace hors Critique jusqu'à J+2 au moins | « Reporter l'arrosage : pluie de 12 mm attendue demain (probabilité 80 %). » (+ « Critique prévu ensuite le … : à surveiller. » si la bascule tombe à J+3) |
  | `surveiller` | Critique entre J+3 et J+7 | « Critique prévu le samedi 18 juillet : à surveiller (prévision indicative). » |
  | `rien` | aucune bascule en Critique sur 7 jours | « Aucun besoin d'arrosage prévu sur 7 jours. » (+ date de passage « à surveiller » éventuelle) |

  `arroser` porte `date_limite` (veille de la bascule, au plus tôt aujourd'hui) et `dose_recommandee`
  (§ Dose recommandée) calculée sur l'épuisement projeté au jour limite ; `reporter` porte `jour_pluie`
  et `pluie_attendue_mm`. La décision est recalculée à chaque lecture : si la pluie annoncée n'est pas
  tombée, le bilan du lendemain le constate et la décision repasse d'elle-même à `arroser`.
- **`GET /espaces-verts/{id}/prevision`** : `jours[]` (J..J+7 : `reserve_mm`, `reserve_percent`, `statut`,
  `et0_mm`, `pluie_mm`, `probabilite_pluie_pct`, `pluie_comptee_mm`, `pluie_acquise`, `indicatif`,
  `issu_du_bilan`), `date_bascule_a_surveiller`, `date_bascule_critique`, `decision`, `avertissement`
  (incertitude : indicative au-delà de J+3, probabilité régionale ~27 km), `source_meteo`.
- **Tableau de bord** : chaque lecture porte `decision` et `date_bascule` ; la réponse porte `date_calcul`
  (jour métier du serveur, référence du front pour situer `date_bascule`). La météo prévue est lue par
  point (un appel pour tous les espaces d'un même point de ~10 km, grâce au cache). Au premier échec du
  fournisseur, les points suivants ne sont pas interrogés : les champs restent `null` et le reste du
  tableau de bord est servi normalement ; toute autre erreur de prévision ne prive que l'espace concerné.
- **Alerte du worker** : quand la décision d'un espace est `arroser`, une notification
  `arrosage_a_prevoir` (« Arrosage à prévoir sur « Square Gare » au plus tard le mardi 14 juillet. Pour
  remplir la réserve : … ») est émise **une fois par espace, par destinataire et par jour** (membres
  pouvant intervenir), même si la date limite change dans la journée. Un espace déjà Critique ne la reçoit
  pas (l'alerte de stress critique suffit). Météo prévue indisponible, ou toute autre erreur de prévision
  (journalisée) : rien n'est émis, les bilans, mesures et alertes de stress sont tout de même enregistrés. Les alertes portent `notifications.espace_id` (migration `0005_prevision_notifications`,
  `ON DELETE SET NULL` : l'historique survit à la suppression de l'espace ; les alertes de stress déjà
  émises y sont rattachées quand leur message désigne sans ambiguïté un espace de l'organisation).

### Mode sécheresse (VigiEau)
`domain/logic/secheresse.py` (règles, calcul pur), `application/use_cases/secheresse.py`,
`infrastructure/services/vigieau.py`. Objectif : ne jamais recommander un arrosage interdit, et tenir un
registre prêt pour un contrôle.

- **Source** : API publique VigiEau (dépôt MTES-MCT/vigieau-api, vérifié le 2026-10-04),
  `GET https://api.vigieau.gouv.fr/api/zones?lon&lat&profil=collectivite&zoneType=AEP|SOU|SUP`. Réponse :
  liste des zones d'alerte contenant le point (vide : aucune restriction), avec `type`, `niveauGravite`
  (`vigilance`, `alerte`, `alerte_renforcee`, `crise`), `nom`, `code` et `arrete` (`id`,
  `cheminFichier`). 400 : coordonnées invalides ; 500 : plusieurs zones de même type au point (données
  VigiEau). Dans le code source (`src/zones/zones.service.ts`, branche master), la recherche par lon/lat ne
  lève jamais 404 (liste vide sans zone), bien que le README annonce un 404 « aucune zone d'alerte en
  vigueur » : un 404 (route inconnue, `VIGIEAU_URL` mal saisie, ou changement de comportement de l'API) est
  une **erreur pour ce point**, jamais « aucune restriction » ; seule une liste JSON vaut réponse. Le profil
  `collectivite` existe ; il ne filtre que la liste des usages, pas le niveau (les usages détaillés de
  l'arrêté ne sont pas exploités : seules les règles de l'organisation s'appliquent).
- **Type de zone selon la source d'eau** (`espaces_verts.source_eau`) : `reseau` → `AEP` (eau potable),
  `forage` → `SOU` (souterraine), `riviere` → `SUP` (superficielle), `recuperation` → aucun type
  (zone la plus sévère, affichée pour information ; la dérogation s'applique).
- **Client** : délai `VIGIEAU_TIMEOUT_S`, aucune redirection suivie, URL fixée par l'exploitant (https
  imposé) : seules latitude et longitude (bornées) varient, aucune URL fournie par un utilisateur.
  Cache par point (5 décimales) et par jour métier ; échec mémorisé 60 s. Niveau inconnu, lien d'arrêté non
  https (jamais affiché) ou réponse illisible : erreur explicite (`VigieauIndisponibleError`) ; réseau,
  délai dépassé, 502, 503, 504 : `VigieauInjoignableError`, les espaces suivants ne sont pas
  interrogés ; trois erreurs de suite (404 compris) arrêtent aussi l'actualisation. Une actualisation qui
  ne lit aucun niveau est journalisée en **erreur** (panne durable ou changement d'API à surveiller).
- **Relevé quotidien** : table `restrictions_secheresse` (unique par espace et par jour : niveau, `aucune`
  compris, type et nom de zone, identifiant et lien de l'arrêté, `recupere_le`). Le passage horaire du
  worker ne relit que les espaces sans relevé du jour (une lecture par espace et par jour, échecs retentés
  l'heure suivante) ; `POST /secheresse/actualiser` relit tout de suite (bouton « Actualiser VigiEau » de
  la page Espaces ; 5 fois par organisation et par 10 minutes au plus, 429 au-delà) ; un arrosage saisi sans
  relevé du jour le déclenche pour son espace (relevé conservé même si l'arrosage est refusé). Tous les
  niveaux sont lus avant d'écrire (aucun verrou pendant les appels HTTP) ; la transaction de lecture est
  validée avant le premier appel (la connexion revient au pool au lieu de rester « idle in transaction ») et
  les appels d'une actualisation sont plafonnés en durée (60 s pour `POST /actualiser`, 300 s par
  organisation pour le worker ; les espaces restants sont relevés au passage suivant). L'écriture est un
  `INSERT … ON CONFLICT (espace_id, date) DO UPDATE` : le worker et une requête qui relèvent le même espace
  le même jour ne se heurtent pas.
- **Relevé du jour manquant** (VigiEau en panne, worker pas encore passé) : le **dernier relevé de moins de
  7 jours** est appliqué (état, tableau de bord, prévision, diagnostic, alertes du worker, contrôle des
  arrosages), signalé dans le motif (« Niveau relevé le … »), dans `releve_du` (date du relevé retenu) et
  dans l'avertissement de `GET /secheresse/etat` ; un arrosage refusé ou enregistré sur cette base le dit
  dans la zone du registre « (niveau relevé le …) ». Un arrêté couvre en général plusieurs semaines : une
  panne VigiEau ne doit pas faire conseiller un arrosage interdit la veille. Aucun relevé récent : niveau
  **inconnu**, rien n'est bloqué, mais c'est signalé (état, tableau de bord, registre).
- **Règles par défaut** (guide national de mise en œuvre des mesures de restriction des usages de l'eau
  en période de sécheresse, ministère de la Transition écologique, mai 2023 ; **à confronter à
  l'arrêté-cadre du département**, qui fait foi et peut être plus souple ou plus strict) :

  | Niveau | Arrosage des espaces verts |
  |---|---|
  | vigilance | autorisé (sensibilisation) |
  | alerte | interdit de 11 h à 18 h |
  | alerte renforcée, crise | interdit, sauf dérogation |

  Dérogations par défaut : **jeunes plantations** de moins de 2 ans (`date_plantation`), arrosage permis
  hors 11 h–18 h ; **eau de récupération** (`source_eau = recuperation`), non prélevée dans la ressource,
  sans plage. Paramétrables par l'administrateur (`PUT /organisations/moi/secheresse`, stockées dans
  `organisations.parametres.secheresse`) : pour chaque niveau `interdit` et/ou `plage_interdite`
  (`{debut, fin}`, HH:MM), et `derogations` (`jeunes_plantations_ans` de 0 à 10, 0 ou null :
  désactivée ; `plage_interdite_jeunes_plantations` ; `eau_recuperation`). Chaque niveau exige `interdit`
  **et** `plage_interdite` (null explicite pour « aucune plage ») : une règle incomplète est refusée
  (422), tout comme un champ inconnu. Une dérogation omise prend la valeur du guide (plage 11:00–18:00 des
  jeunes plantations comprise). En base, une clé absente prend le défaut champ par champ, une valeur
  illisible fait retomber sur les défauts (jamais « aucune règle »). « Moins de N ans » se compte au
  calendrier : la dérogation cesse le jour du N-ième anniversaire de la plantation.
- **Évaluation** : `autorise` (à l'heure locale évaluée), `interdit_toute_la_journee`, `plage_interdite`
  (« 11:00–18:00 »), `motif` (phrase), `derogation` (texte ou `null`). Priorité de l'eau
  (`priorite_secheresse`) : 0 public sensible en vigilance canicule (§ Priorités canicule), 1 jeunes
  plantations, 2 arbres (type `Rue`, `Arbres`), 3 massifs (`Jardin`, `Massif`), 4 gazons et autres. Approximation : la végétation réelle n'est pas modélisée, un parc arboré
  est classé « gazons et autres » (un champ « végétation dominante » affinerait ce classement).
- **Date de plantation** : refusée dans le futur (422, un jour de marge pour le fuseau) : une erreur de
  saisie (2062 pour 2026) priverait sinon l'espace de sa dérogation sans le signaler. Espace sans date de
  plantation propre : la plus récente de ses plantations **encore en place** (`en_garantie` ou `reprise`,
  table `plantations`) en tient lieu (`date_derniere_plantation` en lecture sur l'espace) ; une plantation en
  échec ou remplacée n'ouvre pas la dérogation. La date propre de l'espace reste prioritaire.
- **Décision et dose** : la décision de la prévision passe par `appliquer_restriction` : `arroser` devient
  `interdit` (sans dose) sous interdiction totale, ou reste `arroser` avec « Arroser hors 11 h–18 h
  (alerte). » et `plage_interdite` ; la dérogation retenue est citée. Le niveau du jour est supposé
  toujours en vigueur à la date limite. Tableau de bord : `dose_recommandee` à `null` sous interdiction
  totale ; diagnostic : pas de `conseil_arrosage`. Worker : pas d'alerte « arrosage à prévoir » pour un
  espace interdit ; l'alerte de stress critique y dit « arrosage interdit (crise, arrêté sécheresse), sauf
  dérogation ».
- **Contrôle des arrosages** : à la création d'une intervention d'arrosage, ou quand son type, son statut ou
  ses dates changent. Réalisé : évalué à `realisee_le` (niveau relevé ce jour-là ; jour sans relevé,
  worker ou VigiEau en panne : relevé le plus proche à 7 jours près, à égalité le plus sévère, signalé dans
  la zone du registre « (niveau relevé le …) » ; aucun : inconnu). Le front transmet l'heure réelle de
  l'arrosage (champ « Date et heure de l'arrosage », pré-rempli à l'ouverture de la saisie) : un arrosage
  fait à 7 h et saisi à 14 h en alerte est accepté et inscrit à 7 h ; sans `realisee_le`, l'heure de la
  saisie est retenue ; planifié : à `planifiee_le`, sinon sur la journée
  (refusé seulement sous interdiction totale). Réalisation datée dans le futur (au-delà de 5 min de
  tolérance d'horloge) ou de plus de 30 jours → **422**, avec ou sans volume : l'heure déclarée ne doit pas
  permettre d'échapper à une interdiction (antidatage).
  Interdit → **409** avec le motif (et la zone d'alerte), rien n'est enregistré. Sinon, un arrosage terminé
  fige son **registre** sur l'intervention (migration `0006_mode_secheresse`) : `realisee_par` (agent qui
  le termine), `secheresse_niveau` (`inconnu` compris), `secheresse_plage_interdite`,
  `secheresse_derogation`, `secheresse_zone`. Tant qu'il reste réalisé, ce registre n'est ni recontrôlé ni
  réécrit (règles, niveau ou espace modifiés ensuite) et sa `realisee_le` n'est plus modifiable (**409**) :
  pour la corriger, repasser l'intervention en planifiée (ce qui efface son registre), puis la terminer à
  nouveau, contrôlée à la nouvelle date. Cette **annulation** (terminée → planifiée ou en cours, sans
  nouvelle `planifiee_le`) n'est pas contrôlée : elle reste possible en crise ; la replanifier à une
  nouvelle date ou la terminer à nouveau l'est.
- **Registre** `GET /secheresse/registre?du&au` (défaut : du 1er janvier de l'année de `au` à aujourd'hui) :
  CSV UTF-8 avec BOM, séparateur « ; », virgule décimale ; colonnes Date/heure (fuseau métier), Espace,
  Commune, Volume (L), Niveau VigiEau, Plage autorisée (« hors 11:00–18:00 », « toute la journée », « non
  vérifiée (niveau inconnu) »), Dérogation, Zone d'alerte, Agent. Les cellules commençant par `=`, `+`,
  `-`, `@` sont préfixées d'une apostrophe (pas de formule exécutée par le tableur). Arrosages antérieurs
  au registre : « non enregistré (antérieur au registre) ». Agent dont le compte a été supprimé : « inconnu
  (compte supprimé ou non renseigné) », jamais le créateur de l'intervention à sa place (arrosages
  antérieurs à la migration `0006` compris : leur agent n'est pas renseigné).
- **Limite connue (valeur probante)** : le registre est lu sur les interventions, sans journal en ajout
  seul. Annuler un arrosage réalisé (repasser en planifié), changer son type (technicien) ou le supprimer
  (gestionnaire) le retire de l'export. Un journal horodaté des modifications reste à faire si le registre
  doit faire foi devant un contrôle. Le volume d'un arrosage réalisé reste corrigeable.
- **Limite connue (disponibilité)** : un arrosage saisi sans relevé du jour interroge VigiEau dans la
  requête (jusqu'à `VIGIEAU_TIMEOUT_S`, sans écriture en attente : contrôle sans autoflush) ; atténué par
  le cache (échec mémorisé 60 s) et la limitation de `POST /secheresse/actualiser` (limiteur en mémoire,
  propre à chaque processus).
- **Données personnelles (RGPD)** : le registre CSV cite le nom de l'agent (`users.name`) qui a réalisé
  chaque arrosage, y compris pour le rôle lecteur (élu), comme le prévoit le cahier des charges. Finalité :
  justifier du respect des arrêtés sécheresse lors d'un contrôle (police de l'eau, DDT) ; base légale :
  mission d'intérêt public / obligation légale de la collectivité. Conservation : celle des interventions
  (aucune purge automatique à ce jour ; à fixer par la collectivité, par exemple 3 ans, durée maximale d'un
  export). Aucune minimisation n'est appliquée (initiales pour le lecteur, par exemple) : à décider avec
  le DPO de la collectivité et à inscrire au registre des traitements.
- **Isolation** : la table `restrictions_secheresse` est soumise à la RLS PostgreSQL (via l'espace) ;
  l'état et le registre sont filtrés sur l'organisation.
- **Changement de niveau notifié** : au premier relevé du jour d'un espace, le worker compare le niveau au dernier
  niveau connu des 7 jours précédents ; s'il diffère, notification `niveau_secheresse` (« Square Gare : niveau
  sécheresse passé de vigilance à alerte renforcée (restrictions renforcées). ») aux destinataires des alertes de
  l'organisation, une fois par jour. Pas de notification au tout premier relevé. Le front relève lui-même les
  niveaux manquants du jour (`POST /secheresse/actualiser`, silencieux) quand un espace n'en a pas encore.

### Plantations sous garantie
`domain/logic/plantations.py`, `application/use_cases/plantations.py`, table `plantations` (migration
`0007_plantations`, rattachée à l'espace : cascade à sa suppression, RLS PostgreSQL via l'espace).

- **Statuts** : `en_garantie` (défaut), `reprise` (reprise constatée, garantie levée), `echec` (morts, non
  remplacés), `remplacee` (morts, remplacés au titre de la garantie : le remplacement se saisit comme une
  nouvelle plantation, avec sa propre garantie). Le statut n'évolue jamais seul : `garantie_a_constater`
  signale une garantie échue sans constat, à visiter avant de lever la garantie auprès de l'entreprise.
- **Fin de garantie** : par défaut un an après la plantation (garantie de reprise usuelle, une année de
  végétation), modifiable ; jamais avant la plantation (422, contrainte CHECK en base).
- **Taux de reprise** (`GET /plantations/taux-reprise`) : végétaux repris / végétaux dont l'issue est connue
  (repris, en échec, remplacés), pondéré par `nombre`, par année de plantation et toutes années confondues ;
  `null` sans issue connue. Les végétaux encore en garantie sont comptés à part (`en_garantie`).
- **Droits** : lecture par tout membre (élu compris) ; création, suppression et modification complète par le
  gestionnaire ; le technicien ne change que le `statut` (constat de terrain), 403 pour tout autre champ.
- **Dérogation sécheresse** : voir « Date de plantation » (mode sécheresse) ; la plantation la plus récente
  encore en place sert aussi la priorité « jeunes plantations » (état sécheresse, tableau de bord, tournée).
- **Données existantes** : la migration ne crée aucune plantation (espèce et nombre inconnus) ; la date de
  plantation saisie sur un espace est conservée et reste prioritaire.

### Tournée d'arrosage du jour
`domain/logic/tournees.py` (calcul pur), `application/use_cases/tournees.py`, `GET /tournees/aujourdhui`.

- **Arrêts** : espaces de l'organisation dont le dernier bilan est **Critique**, ou dont la prévision à 7 jours
  conclut « arroser » (échéance aujourd'hui ou demain). Un espace sous **interdiction totale** (crise, alerte
  renforcée, sans dérogation) est écarté dans `exclus` avec son motif ; sous **plage interdite** (alerte, ou
  dérogation jeunes plantations), il reste avec `plage_interdite` (« 11:00–18:00 ») ; niveau inconnu : retenu
  et signalé. Prévision indisponible (météo) : seuls les espaces déjà critiques sont retenus, c'est signalé.
- **Dose** (`litres`, `mm`, `minutes`) : retour à la capacité au champ à la fin de la journée (projection du jour
  de la prévision), sinon dose du dernier bilan ; litres `null` sans surface (arrêt compté à 0 dans le volume
  et signalé).
- **Priorité** : priorité sécheresse de l'eau (0 public sensible en vigilance canicule, 1 jeunes plantations,
  2 arbres, 3 massifs, 4 gazons et autres ; § Priorités canicule), puis criticité (0 critique aujourd'hui, 1 à arroser aujourd'hui, 2 demain au plus tard),
  puis réserve la plus basse.
- **Rotations** : capacité de la tonne à eau `capacite_citerne_l` (paramètre de requête, sinon
  `organisations.parametres.capacite_citerne_l`, sinon aucune : une seule rotation). Les arrêts remplissent la
  citerne dans l'ordre de priorité ; un arrêt qui ne tient plus ouvre la rotation suivante (retour au dépôt) :
  la première rotation sert toujours les plus prioritaires. Un arrêt plus gros que la citerne occupe seul sa
  rotation (`depasse_citerne`, `pleins_necessaires`, avertissement).
- **Ordre de passage** : dans chaque rotation, heuristique du **plus proche voisin** depuis le dépôt
  (`organisations.parametres.depot_lat` / `depot_lon`), sinon depuis l'arrêt le plus prioritaire de la
  rotation (`source_depart = premier_arret`, avertissement). Distances à vol d'oiseau (haversine), indicatives :
  `distance_depuis_precedent_km`, `distance_km` et `retour_depot_km` par rotation, `distance_totale_km`
  (retours au dépôt compris). Heuristique sans solveur, souvent 15 à 25 % plus longue que le circuit optimal.
- **Arrêt « fait »** : `POST /tournees/aujourdhui/arrets/{espace_id}/fait` crée et termine l'intervention
  d'arrosage avec le volume versé (pré-rempli par le front avec `litres`) : même code que
  `POST /interventions/` (contrôle sécheresse 409, 422 surface inconnue ou date invalide, registre figé, apport
  compté dans le bilan, bilan recalculé aussitôt). La tournée relue liste ces arrosages dans `faits` et
  `deja_arrose_aujourd_hui_l` ; un espace dont la réserve est remplie en sort.
- **Limites connues** : pas d'idempotence sur « fait » (un double envoi crée deux arrosages, à annuler depuis
  les interventions) ; la tournée est recalculée à chaque lecture (après un arrêt fait, l'ordre repart du
  dépôt) ; aucun écran front pour l'instant (mode terrain « Ma tournée », piste front).

### Comptabilité de l'eau et rapport d'impact
`domain/logic/impact.py` (calcul pur), `application/use_cases/impact.py`, `GET /impact`, `GET /impact/bulletin`.
Objectif : prouver les économies d'eau, chaque chiffre avec sa méthode (texte court) et son niveau de
fiabilité : `mesure` (volumes saisis), `calcul` (moteur FAO-56 et météo, ou différence de chiffres connus),
`declaratif` (référence saisie par la collectivité), `estimation` (hypothèse par défaut, facteur physique).

- **Paramètres** (`organisations.parametres.impact`, `GET`/`PUT /organisations/moi/impact`, écriture
  gestionnaire, champ inconnu refusé) : `prix_m3_eur` (défaut **3,50 €**, de 0 exclu à 50 : ordre de grandeur
  du prix de l'eau potable, à remplacer par le tarif réellement payé ; un prix jamais saisi est signalé comme
  défaut et rend les euros « estimation ») ; `reference_arrosage` (pratique d'avant GreenGuard, `null` : non
  renseignée) : `{type: "mm_semaine", valeur}` (mm par semaine pendant la saison, au plus 200) ou
  `{type: "volume_annuel_m3", valeur}` (volume annuel historique, factures ou compteurs, au plus 10 000 000) ;
  `saison` `{mois_debut, mois_fin}` (défaut avril à octobre ; une saison à cheval sur deux années est permise).
  Le `PUT` remplace l'ensemble : un champ omis reprend son défaut. En base, une valeur illisible prend le défaut
  champ par champ (une référence illisible vaut « non renseignée », jamais une valeur inventée). Les trois
  écrivains de `organisations.parametres` (`PUT /moi`, `PUT /moi/secheresse`, `PUT /moi/impact`) relisent
  l'organisation sous verrou de ligne (`SELECT … FOR UPDATE`, `IOrganisationRepository.verrouiller`) avant de
  réécrire la colonne JSON : deux écritures concurrentes de clés différentes ne s'écrasent plus.
- **Calculs par espace** sur la période (`du`..`au` inclus, jour métier) :

  | Chiffre | Méthode | Fiabilité |
  |---|---|---|
  | Besoin théorique | Σ jour par jour de max(0, ET0 × KL − pluie efficace) × surface, bilans FAO-56 de la période (bilan `historique-v1` ou jour sans bilan : non compté ; espace sans aucun bilan FAO-56 : `null`, besoin inconnu et non nul). **Écart assumé au cahier des charges** (« somme ETc − Pe ») : ET0 × KL est l'évapotranspiration sans stress, alors que l'ETc stockée dans le bilan vaut Ks × KL × ET0 et baisse quand la plante manque d'eau ; c'est une consommation, pas un besoin (la méthode renvoyée le dit) | calcul |
  | Volume recommandé | réserve rejouée sans arrosage (ET0 × KL − Pe, bornée à [0, TAW]) ; dès que l'épuisement dépasse la RFU, dose = retour à la capacité au champ ; ÷ efficacité du système (§ Dose recommandée) | calcul |
  | Volume réel | arrosages comptés (`actions_irrigation`) horodatés dans la période : volume saisi sur l'intervention d'origine, sinon hauteur × surface | mesure |
  | Volume de référence | `mm_semaine` : valeur × jours de saison de la période ÷ 7 × surface ; `volume_annuel_m3` : valeur × jours de saison de la période ÷ jours de saison d'une année (214 pour avril–octobre), réparti entre les espaces au prorata de leur surface ; **non renseignée** : besoin théorique ÷ efficacité (arrosage qui compenserait chaque jour l'évapotranspiration), `null` pour un espace sans aucun bilan FAO-56 sur la période (besoin inconnu, pas nul) | declaratif ; **estimation** sans référence |
  | Volume réel comparé | volume réel des seuls espaces comparés à la référence (`volume_reel_compare`) : référence − réel comparé = économies | mesure |
  | Économies (m³) | référence − réel des espaces comparés (négatif : surconsommation). Espaces comparés : `mm_semaine`, surface connue ; référence estimée, surface connue et au moins un bilan FAO-56 ; `volume_annuel_m3`, tous (le volume annuel couvre tout le patrimoine : l'eau versée sur un espace sans surface est retranchée aussi). Aucun espace comparé : `null` | calcul ; estimation sans référence |
  | Économies (€) | économies des espaces `source_eau = reseau` × prix du m³ (forage, rivière, récupération : 0) | idem ; estimation si le prix est celui par défaut |
  | Eau versée les jours ayant un bilan | volume réel des seuls jours ayant un bilan FAO-56 (`volume_reel_jours_bilan`), sur les espaces de surface connue qui en ont au moins un : même périmètre que le besoin | mesure |
  | Taux de couverture | eau versée les jours ayant un bilan FAO-56 ÷ besoin théorique de ces mêmes jours (efficacité non déduite), sur les espaces de surface connue ayant au moins un bilan FAO-56. Un espace sans bilan FAO-56 n'y entre ni au numérateur ni au dénominateur ; pour un espace dont les bilans ne couvrent qu'une partie de la période (moteur FAO-56 introduit en cours d'année), l'eau des jours sans bilan n'est pas comptée (signalé, avec le volume laissé de côté) | calcul |
  | « Climat constant » | même périmètre que le taux de couverture (jours ayant un bilan FAO-56) : `rapport_reel_besoin` = eau versée ÷ besoin (indépendant du climat : l'indicateur à suivre d'une période à l'autre), `rapport_reference_besoin` = référence des mêmes jours ÷ besoin (référence déclarée : sa part par jour de saison × jours de saison ayant un bilan), `economie_pct` = 1 − réel comparé ÷ référence (le besoin s'annule entre les deux rapports). `climat_neutralise` vrai **seulement pour une référence estimée**, qui suit le besoin de la période ; une référence en mm par semaine est un calendrier fixe (ce qu'aurait versé l'ancienne pratique, mais une saison plus sèche réduit les économies à gestion égale) et un volume annuel a été versé sous le climat d'une autre année, inconnu : aucune correction climatique dans ces deux cas, la méthode le dit | calcul ; estimation sans référence |
  | Énergie de rafraîchissement | Σ ETc réelle (mm) × surface × **0,68 kWh/(mm·m²)** (1 mm sur 1 m² = 1 kg d'eau ; chaleur latente 2,45 MJ/kg ÷ 3,6) : énergie soustraite à l'air, pas une économie de climatisation ; `null` sans bilan FAO-56 | estimation |
  | Carbone | estimation B01 (§ Impact carbone) appliquée à chaque jour de bilan de la période, avec sa mention « majorant » | estimation |

  Espace sans surface : volumes calculés `null` (son volume réel reste compté), signalé dans `avertissements`,
  comme les espaces sans bilan FAO-56 sur la période, une référence non renseignée, le périmètre des économies
  quand il exclut des espaces (« Économies calculées sur N espace(s) sur M : X m³ versés sur les autres ne sont
  pas comparés ») et, **quel que soit le type de référence**, les espaces dont les bilans FAO-56 ne couvrent
  qu'une partie de la période (taux de couverture et rapports au besoin limités aux jours ayant un bilan, avec
  le volume versé les autres jours ; pour une référence estimée, en plus : la référence ne couvre que ces jours,
  le réel toute la période, économies sous-estimées).
- **`GET /impact?du&au`** : `du`, `au`, `jours`, `jours_en_saison`, `parametres` (effectifs), `reference_estimee`,
  `synthese` (chaque chiffre `{valeur, unite, methode, fiabilite}`, dont `volume_reel_compare`, et
  `correction_climat` avec `climat_neutralise`), `espaces[]` (mêmes
  grandeurs par espace, valeurs brutes sans méthode répétée : chacune suit la méthode et la fiabilité du chiffre
  de même nom de la synthèse, à rappeler par le front ; `besoin_mm`, `besoin_m3`, `volume_recommande_m3`,
  `volume_reel_m3`, `volume_reel_jours_bilan_m3`, `volume_reference_m3`, `economies_m3`, `economies_eur`, `taux_couverture_pct`, `energie_rafraichissement_kwh`,
  `carbone_kg_co2`, `jours_avec_bilan`, `arrosages`, `dernier_statut`), `avertissements`. Dates de 2000-01-01 à
  2100-12-31 ; `au` dans le futur ramené à aujourd'hui ; `du` après `au` (ou dans le futur) ou plus de 3 ans : 422.
- **`GET /impact/bulletin?mois=AAAA-MM`** (défaut : mois précédent ; de 2000-01 à 2100-12) : `eau_consommee` (m³),
  `eau_economisee` (m³, mêmes règles de périmètre que le rapport),
  `euros_economises`, `espaces_bonne_sante` (espaces dont le dernier bilan du mois est « Optimal », avec
  `espaces_suivis` et `pourcentage`) ; chacun avec `valeur`, `mois_precedent`, `variation_pct` (`null` si le
  mois précédent est nul), `methode`, `fiabilite`. `phrases` en langage clair, par exemple « En juillet 2026,
  80 m³ d'eau ont été versés sur les espaces verts, soit 20 % de moins qu'en juin 2026. », « Par rapport à la
  pratique d'arrosage de référence, 20 m³ ont été économisés, soit environ 70 € (au prix indicatif de
  3,50 €/m³). », la mention d'estimation sans référence, puis la santé. Économies non calculables : la phrase
  dit pourquoi (aucun espace enregistré ; surfaces non renseignées ; référence non renseignée et aucun bilan
  FAO-56 pour l'estimer) ; calcul partiel : « Calcul limité à N espace(s) sur M » et, pour une référence estimée,
  « Estimation partielle ». Période comparée dans `precedent_du`/`precedent_au` : le mois précédent entier ; pour
  le mois en cours (`mois_en_cours`, arrêté à aujourd'hui), les mêmes jours du mois précédent (du 1er au même
  quantième, borné à sa fin), avec la phrase « … que sur la période du 1er au 7 septembre 2026 », la santé « à ce
  jour » et « Mois en cours : chiffres arrêtés au …, comparés aux mêmes jours de … ». Mois futur ou format
  invalide : 422.
- **Limites connues** : le climat de l'année de référence n'est pas connu, aucune correction climatique d'une
  référence déclarée n'est donc tentée (seule la référence estimée suit le climat de la période) ; la référence en volume annuel
  est répartie uniformément sur la saison et au prorata des surfaces actuelles ; le volume recommandé suppose un
  arrosage au seuil de la RFU (plus tôt que la décision « arroser », qui attend l'approche du Critique) ; seuls
  les arrosages saisis avec un volume sont comptés. Aucun écran front pour l'instant (bulletin pour l'élu : piste
  front). Coût : un rapport sur 3 ans lit tous les bilans de la période (environ 219 000 lignes pour
  200 espaces) et calcule dans le processus de la requête, d'où la limite de 30 lectures par utilisateur et par
  minute (limiteur en mémoire, comme la connexion : à porter sur Redis en multi-instances).
- **Isolation** : espaces, bilans et arrosages filtrés sur l'organisation (et RLS PostgreSQL des tables
  existantes) ; aucune nouvelle table, aucune migration (paramètres dans la colonne JSON existante).

### Priorités canicule
`domain/logic/canicule.py` (calcul pur), `application/use_cases/canicule.py`. Objectif : réserver l'eau, pendant
une vague de chaleur, aux espaces fréquentés par les publics les plus exposés.

- **Sensibilité d'usage** (`espaces_verts.sensibilite`, migration `0008_canicule_sensibilite`, saisie manuelle) :
  `aucune` (défaut), `ecole`, `creche`, `ehpad`, `hopital`, `autre`. Aucune valeur n'est devinée (les espaces
  existants reçoivent `aucune`).
- **Vigilance** : température maximale prévue au point de l'espace (`temperature_2m_max` de la prévision à
  7 jours, même cache par point) au moins égale au seuil de l'organisation (`organisations.parametres.
  seuil_canicule_c`, défaut **33 °C**, de 25 à 45 ; valeur illisible en base : défaut) **aujourd'hui, demain ou
  après-demain** (J..J+2). Le défaut est un ordre de grandeur des seuils de température maximale du dispositif
  national de vigilance canicule (de l'ordre de 31 à 36 °C selon le département) : à aligner sur le seuil du
  département. Écart assumé : une seule journée suffit (pas de moyenne sur trois jours ni de température
  minimale), c'est une alerte d'anticipation, pas la vigilance officielle.
- **Priorité** : un espace sensible en vigilance prend la priorité sécheresse **0** (« Public sensible
  (canicule) »), avant les jeunes plantations : tournée du jour (premier plein de la citerne), tri de
  `GET /secheresse/etat` et champ `secheresse` du tableau de bord. La chaleur ne change ni la décision
  d'arrosage, ni la dose, ni les restrictions : un arrosage interdit le reste.
- **Exposition** : `GET /espaces-verts/{id}/prevision` : `jours[].temperature_max_c` et `canicule` (`texte`,
  `jour`, `temperature_max_c`, `jour_le_plus_chaud`, `jours`, `seuil_c`, `sensibilite`, `sensibilite_libelle`,
  `prioritaire`), `null` sans chaleur au seuil. Tableau de bord, tournée et état sécheresse : `canicule`
  (`texte` « Épisode de chaleur prévu : 36,5 °C attendus demain (seuil 33 °C). 2 espace(s) fréquenté(s) par
  un public sensible à arroser en priorité : … », `jour`, `temperature_max_c`, `jour_le_plus_chaud`, `seuil_c`,
  `espaces_concernes`, `espaces_prioritaires[]` du plus chaud au moins chaud, `methode`), `null` sans épisode.
  Arrêts de la tournée : `sensibilite`, `sensibilite_libelle`, `prioritaire_canicule`, `temperature_max_c`.
- **Appels météo** : tableau de bord et tournée lisent la prévision des espaces qui ont un bilan FAO-56 **ou** un
  public sensible (un espace sensible sans bilan est signalé quand même) ; l'état sécheresse ne la lit que pour
  les espaces sensibles (aucun appel sans espace sensible). Au premier échec du fournisseur, les espaces suivants
  ne sont pas interrogés ; la vigilance est alors absente et c'est signalé (avertissement de la tournée et de
  l'état sécheresse).
- **Isolation** : calculée sur les espaces de l'organisation seulement ; aucune nouvelle table (la colonne est
  couverte par la RLS de `espaces_verts`).

### Simulateur de conversion
`domain/logic/conversion.py` (calcul pur), `application/use_cases/conversion.py`,
`POST /espaces-verts/{id}/simulation-conversion` (`{couvert_cible}`, gestionnaire et admin) et
`GET /espaces-verts/{id}/simulation-conversion?couvert_cible=` (tout membre, élu compris ; mêmes chiffres).
Calcul seul : rien n'est enregistré, l'espace n'est pas modifié. Couvert inconnu, champ en trop ou couvert
absent : 422 ; espace d'une autre organisation : 404.

- **Couverts cibles et KL** (catégories WUCOLS, université de Californie à Davis ; méthode Costello, Matheny et
  Clark, 2000 ; **à faire valider par un agronome**, le climat californien n'étant pas le nôtre) : `gazon` 0,8
  (catégorie élevée 0,7–0,9) ; `prairie_fauche_tardive` 0,4 (bas de la catégorie modérée 0,4–0,6) ;
  `paillage_arbustif` 0,35 (arbustes sur paillage, entre modérée et faible) ; `massif_sec` 0,3 (vivaces
  méditerranéennes, haut de la catégorie faible 0,1–0,3). KL actuel : `coefficient_cultural` de l'espace.
- **Besoin annuel** (méthode WUCOLS) : `mm/an = ET0 annuelle × KL` ; `m³/an = mm × surface ÷ efficacité ÷ 1 000`
  (efficacité selon `type_irrigation`, § Dose recommandée). La pluie n'est **pas** déduite : besoin brut d'un
  arrosage qui couvrirait seul l'évapotranspiration, majorant du volume réellement versé ; l'économie relative
  `economie_pct = 1 − KL cible ÷ KL actuel` ne dépend ni du climat ni de la surface. Fiabilité : `estimation`.
- **ET0 annuelle de référence** : somme de l'ET0 des bilans FAO-56 conservés de l'espace sur les 365 derniers
  jours (bilans `historique-v1` sans ET0 non comptés) s'il y en a **au moins 300**, ramenée à 365 jours
  (`source: bilans`) ; sinon l'ET0 climatique par défaut de l'organisation (`organisations.parametres.
  et0_annuelle_defaut_mm`, défaut **750 mm/an**, de 300 à 2 000 ; `source: defaut`, signalé). 750 mm : ordre de
  grandeur de l'ET0 Penman-Monteith annuelle en France métropolitaine (environ 600 mm dans le Nord-Ouest, plus de
  1 000 mm sur le pourtour méditerranéen) : une collectivité du Sud doit la relever.
- **Euros** : économie en m³ × `prix_m3_eur` des paramètres de l'impact, pour l'eau du réseau seulement (forage,
  rivière, récupération : 0 €, comme le rapport d'impact) ; prix par défaut signalé (`prix_m3_par_defaut`).
- **Réponse** : `couvert_cible`, `et0_annuelle` (`valeur_mm`, `source`, `jours_bilans`, `du`, `au`, `methode`),
  `efficacite_arrosage`, `actuel` et `apres_conversion` (`kl`, `mm_par_an`, `m3_par_an`), `economie_mm_par_an`,
  `economie_m3_par_an`, `economie_eur_par_an`, `economie_pct`, `prix_m3_eur`, `source_eau`, `texte` (« Convertir
  « Pelouse de la mairie » (KL 0,8) en prairie, fauche tardive (KL 0,4) économiserait environ 800 m³ d'eau par an
  (50 % du besoin), soit environ 2 800 € par an (au prix de 3,50 €/m³). »), `scenarios[]` (les quatre couverts,
  du plus au moins gourmand), `avertissements`, `methode`, `fiabilite`. Surface inconnue : m³ et € `null`, seul
  le besoin en mm est donné. Couvert cible plus gourmand : économies négatives, signalé.
- **Exemple** : 2 000 m² de gazon en aspersion, ET0 750 mm : 750 × 0,8 × 2 000 ÷ 0,75 = 1 600 m³/an ; en prairie
  800 m³/an ; 800 m³ et 2 800 € économisés par an à 3,50 €/m³.

### Impact carbone (estimation grossière)
`domain/logic/bilan_carbone.py` : séquestration des arbres urbains selon Nowak & Crane (2002),
0,306 kg C par m² de couvert arboré et par an, soit ≈ 1,12 kg CO₂/m²/an (× 44/12), appliquée comme
**majorant** (surface supposée entièrement arborée), réduite par le stress du jour puis projetée sur
l'année (× 365). `GET /vegetal/impact-carbone` renvoie `estimation_grossiere: true` et `methode`
(texte court à afficher avec le chiffre) ; totaux et détail par zone portent sur la même période.

### Alertes actionnables et point du matin par e-mail
Alertes émises par le worker (`stress_hydrique`, `arrosage_a_prevoir`, une par espace, par destinataire et par jour)
et rendues actionnables par `domain/logic/notifications.py` et `application/use_cases/notifications.py` :
- **Zone de regroupement** (`zone`) : zone saisie sur l'espace, sinon sa zone intelligente ; `null` sans espace.
- **Action proposée** (`action_possible`) : `planifier_arrosage` pour une alerte d'arrosage **émise aujourd'hui**, lue
  par un technicien (ou plus), sur un espace où l'arrosage n'est pas interdit toute la journée (relevé VigiEau du
  jour en base) et sans arrosage déjà planifié ou en cours (`arrosage_en_attente`, partagé par toute
  l'organisation : un collègue l'a peut-être déjà planifié depuis sa propre alerte) ; `voir` sinon ; `null` sans
  espace. Une alerte d'un jour passé ne propose plus de planifier : le worker réémet chaque jour celles qui restent
  utiles.
- **Planifier** : dose de la prévision à 7 jours corrigée par le mode sécheresse (dose à la date limite), sinon
  dose du dernier bilan (réserve critique ou prévision indisponible) ; 409 « Plus d'arrosage à prévoir » si le
  bilan et la prévision ne demandent plus d'eau. L'intervention `arrosage` / `planifiee` est créée par le même
  chemin qu'un `POST /interventions/` (organisation, contrôle sécheresse, 409 si interdit) avec `volume_eau_l` =
  litres de la dose (null sans surface), `planifiee_le` = date limite à 6 h (heure locale, hors plages
  interdites ; null si cet instant est passé : « dans la journée ») et une description qui reprend la dose et la
  plage à éviter. L'alerte est marquée lue.
- **Reporter 24 h** : `reporte_jusqu_au` = maintenant + 24 h sur l'alerte et sur les autres alertes d'arrosage de
  l'utilisateur pour le même espace ; les alertes de cet espace que le worker émet d'ici là naissent déjà
  reportées jusqu'à la même échéance (sinon l'alerte du lendemain réapparaîtrait avant la fin des 24 h). Une
  alerte reportée est masquée de `GET /notifications/` (et du compte des non lues côté front) jusqu'à l'échéance.
- **Point du matin** (`infrastructure/jobs/point_du_matin.py`, tâche du worker chaque jour à `POINT_DU_MATIN_HEURE`,
  7 h par défaut, fuseau `FUSEAU_HORAIRE`) : pour chaque organisation ayant au moins un abonné actif
  (`users.point_du_matin`), la tournée du jour et l'état sécheresse sont calculés une fois
  (`application/use_cases/point_du_matin.py`), puis chaque abonné reçoit un e-mail texte + HTML simple
  (`domain/logic/point_du_matin.py`) : espaces à arroser aujourd'hui (critiques d'abord, litres, plage à éviter),
  nombre à arroser demain, arrosages interdits par l'arrêté, niveau sécheresse le plus élevé, lien vers
  l'application (`APP_URL`) et lien de désabonnement (en-tête `List-Unsubscribe` aussi). Aucune donnée personnelle
  (ni nom ni adresse), saisies échappées dans le HTML, listes limitées à 15 lignes. Un abonné n'est servi qu'une
  fois par jour (`users.point_du_matin_envoye_le`) ; sans SMTP configuré rien n'est marqué envoyé ; sans
  `APP_URL` ni `FRONTEND_URL`, rien n'est envoyé (avertissement journalisé). Démarré après l'heure prévue mais
  avant midi, le worker rattrape le point du jour. Une organisation en échec n'empêche pas les autres.
- **Désabonnement** : jeton JWT HS256 signé par `SECRET_KEY` (`infrastructure/services/jeton_desabonnement.py`),
  type `desabonnement`, porte seulement l'identifiant du compte, valable un an ; il n'ouvre aucune session (et un
  jeton de session n'est pas accepté comme jeton de désabonnement). Le lien mène à la page `/desabonnement` du
  front, qui n'appelle `POST /notifications/desabonnement` qu'au clic (les analyseurs de liens des messageries ne
  désabonnent personne).
- **Envoi** : `infrastructure/services/courriel.py` (`smtplib`, STARTTLS, SSL implicite ou relais local sans
  chiffrement ; délai `SMTP_TIMEOUT_S` ; serveur fixé par l'exploitant). Sans `SMTP_HOST`, destinataire (masqué)
  et sujet sont journalisés, le corps en `DEBUG` seulement ; un échec est journalisé et n'interrompt jamais
  l'appelant. En-têtes nettoyés des sauts de ligne (pas d'injection), `Auto-Submitted: auto-generated`. Service
  partagé avec les e-mails du compte (lot Confiance).
- Migration `f01_alertes_point_du_matin` : `notifications.reporte_jusqu_au`, `users.point_du_matin` (faux pour
  tous les comptes existants : l'abonnement n'est jamais présumé), `users.point_du_matin_envoye_le`.

### Zones intelligentes
`domain/logic/zones.py` (calculs purs), `application/use_cases/zones.py`, réglages dans
`organisations.parametres.zones` (`GET`/`PUT /organisations/moi/zones`, écriture sous `verrouiller` comme les autres
clés dédiées).
- **Regroupement** : classification hiérarchique à lien complet (scikit-learn, distances précalculées) sur la
  distance réelle entre espaces (haversine, km) augmentée d'une pénalité par critère choisi qui diffère :
  `source_eau`, `sol`, `exposition`, `besoin_eau` (classe du coefficient paysager : < 0,5 faible, ≤ 0,8 moyen,
  fort au-delà). Une valeur inconnue d'un côté ne sépare pas. Mode `auto` (défaut) : le nombre de zones découle du
  rayon maximal `rayon_max_km` (0,2 à 20, défaut 1,5) ; deux espaces d'une zone sont à moins de 2 × rayon et deux
  espaces séparés par un critère choisi ne sont jamais réunis. Mode `fixe` : exactement `nombre_zones` (1 à 30,
  au plus une par espace). Critère par défaut : `source_eau` (deux ressources, deux arrêtés VigiEau possibles).
- **Noms** : quartier saisi le plus fréquent (champ `zone` de l'espace, préfixé de la ville : « Lyon — Croix-Rousse »),
  sinon ville, sinon « Zone N » ; doublons numérotés. Zones ordonnées du nord au sud (noms stables).
- **Recalcul automatique** (`recalcul_auto`, défaut vrai) après la création d'un espace, sa modification (seulement si
  un champ utile au regroupement change : position, ville, quartier, source d'eau, sol, exposition, coefficient),
  son archivage, sa restauration ou sa suppression définitive, et à chaque enregistrement des réglages. Il ne fait
  jamais échouer l'action qui l'a déclenché (erreur journalisée, transaction annulée). Les zones appartiennent à
  l'organisation : un recalcul remplace toutes les siennes ; aucune zone sans espace. Le worker met à jour la santé
  moyenne des zones après chaque passage, sans changer le découpage.
- **Notification** (`notifier`, défaut vrai) : quand le découpage change (nombre de zones, ou espaces déjà zonés dont
  les compagnons de zone changent ; un espace ajouté dans une zone existante ne compte pas), notification
  `zones_modifiees` (« Zones recalculées automatiquement : 3 zone(s) (avant : 2). ») aux gestionnaires et
  administrateurs actifs, sauf l'auteur de l'action.
- `domain/logic/clustering.py` ne fournit plus que la distance (haversine) et la couleur des jauges ; l'ancien K-Means
  n'est plus appelé et la table `clustering_configs` n'est plus lue (conservée, à retirer avec une migration).

### Import du patrimoine (tableur CSV)
`domain/logic/import_espaces.py` (lecture et contrôles, calculs purs), `application/use_cases/import_espaces.py`,
`infrastructure/services/geocodage.py` (port `domain/ports/geocodage.py`), route `api/v1/endpoints/import_espaces.py`,
déclarée avant celle des espaces (`/import` n'est pas un identifiant d'espace).
- **Fichier** : CSV seulement (un classeur Excel est refusé avec la marche à suivre), UTF-8 avec ou sans BOM, ou
  Windows-1252 (Excel français) ; séparateur détecté sur l'en-tête (« ; », « , » ou tabulation) ; 2 Mo, 2 000 lignes,
  60 colonnes et 500 caractères par cellule au plus. En-têtes reconnus sans accents ni casse, avec synonymes
  (« Ville » pour la commune, « Quartier » pour le secteur, « Superficie » pour la surface…) ; colonnes inconnues
  ignorées et listées dans le rapport. Seule la colonne `nom` est obligatoire.
- **Contrôles par ligne** : une **erreur** écarte la ligne (nom manquant, ou déjà porté par un espace actif de
  l'organisation ou par une ligne précédente du fichier ; texte commençant comme une formule de tableur ; latitude
  sans longitude ; coordonnées hors bornes ou en Lambert 93 ; latitude et longitude inversées ; position manquante ;
  surface ou profondeur invalide ; source d'eau ou public sensible inconnu ; date de plantation illisible ou future).
  Un **avertissement** laisse la ligne importable, à vérifier (type de sol ou d'espace non reconnu, code postal
  inhabituel, année de plantation seule, géocodage peu sûr). Nombres au format français ou anglais (« 1 200,5 »,
  « 1,200.5 », unités m² et cm tolérées) ; dates AAAA-MM-JJ ou JJ/MM/AAAA ; longitudes négatives (ouest de la France)
  et coordonnées d'outre-mer acceptées.
- **Position** : latitude et longitude du fichier (degrés décimaux WGS84) en priorité ; sinon l'adresse, le code
  postal et la commune sont géocodés en **une seule requête par fichier** (`POST {GEOCODAGE_URL}/search/csv`,
  Géoplateforme de l'IGN, Base Adresse Nationale, Licence ouverte 2.0, citée dans le rapport). Le score de
  confiance (0 à 1) est conservé (`geocodage_score`) : sous 0,6, ou position au centre de la commune, avertissement ;
  adresse introuvable : erreur. Géocodage injoignable : les lignes sans coordonnées passent en erreur, les autres
  restent importables. Cache de 24 h par adresse (l'aperçu puis la validation n'interrogent l'IGN qu'une fois),
  jamais pour une panne ; aucune redirection suivie.
- **Aperçu puis validation** : le serveur ne conserve rien entre les deux ; le même fichier est renvoyé et réanalysé
  (un espace créé entre-temps sous le même nom devient un doublon). La validation crée toutes les lignes valides
  dans une transaction (tout ou rien), puis recalcule les zones une seule fois. `adresse` et `code_postal` restent
  modifiables ; corriger la position à la main efface `geocodage_score`.
- **Données transmises** : seules l'adresse, le code postal et la commune d'espaces publics partent vers l'IGN
  (service public, sans clé ni compte), avec un numéro de ligne ; aucun nom de personne. Le nom du fichier envoyé
  n'est ni utilisé ni journalisé.

## 5. Configuration (variables d'environnement)

| Variable | Défaut | Rôle |
|---|---|---|
| `DATABASE_URL` | — (obligatoire) | Connexion PostgreSQL |
| `SECRET_KEY` | — (obligatoire, ≥ 32) | Signature des JWT |
| `FRONTEND_URL` | — | Origine CORS supplémentaire |
| `COOKIE_SECURE` | `true` | Cookie de session réservé à HTTPS (localhost accepté) |
| `ACCESS_TOKEN_MINUTES` | `60` | Durée de session |
| `AUTH_RATE_LIMIT` / `AUTH_RATE_WINDOW_S` | `10` / `60` | Connexion : tentatives par identifiant ; inscription : par IP (par fenêtre, en s) |
| `AUTH_RATE_LIMIT_IP` | `100` | Connexion : tentatives par IP et par fenêtre |
| `TRUSTED_PROXIES` | `127.0.0.1` | Proxys (adresses ou CIDR) dont `X-Forwarded-For` est cru (CMD du Dockerfile) |
| `ENABLE_DOCS` | `false` | Ouvre `/docs`, `/redoc`, `/openapi.json` (développement) |
| `FUSEAU_HORAIRE` | `Europe/Paris` | Jour métier du bilan et des cumuls météo (nom IANA) |
| `ENABLE_SCHEDULER` | `false` | Job intégré à l'API (développement sans worker) |
| `LOG_FORMAT` / `LOG_LEVEL` | `text` / `INFO` | `json` en production |
| `HSTS` | `false` | À activer derrière HTTPS |
| `VIGIEAU_URL` | `https://api.vigieau.gouv.fr/api/zones` | Mode sécheresse : point d'entrée VigiEau (https obligatoire) |
| `VIGIEAU_TIMEOUT_S` | `10` | Délai d'attente d'un appel VigiEau (0 à 60 s) |
| `GEOCODAGE_URL` | `https://data.geopf.fr/geocodage` | Import du patrimoine : géocodage de l'IGN (https obligatoire ; `/search/csv` ajouté) |
| `GEOCODAGE_TIMEOUT_S` | `30` | Délai d'attente du géocodage par lot (0 à 120 s) |
| `SMTP_HOST` | — | Serveur SMTP des e-mails ; vide : e-mails seulement journalisés |
| `SMTP_PORT` / `SMTP_SECURITE` | `587` / `starttls` | `starttls` (587), `ssl` (465) ou `aucune` (relais local, Mailpit) |
| `SMTP_UTILISATEUR` / `SMTP_MOT_DE_PASSE` | — | Authentification SMTP (facultative) |
| `SMTP_EXPEDITEUR` | `GreenGuard <ne-pas-repondre@localhost>` | Adresse `From` |
| `SMTP_TIMEOUT_S` | `10` | Délai d'attente SMTP (0 à 60 s) |
| `APP_URL` | `FRONTEND_URL` | Adresse de l'application dans les e-mails (http ou https) |
| `POINT_DU_MATIN_HEURE` | `7` | Heure d'envoi du point du matin (0 à 23, fuseau `FUSEAU_HORAIRE`) |
| `ENVIRONNEMENT` | `production` | `production`, `developpement` ou `test` (avertissement de licence météo, environnement du suivi des erreurs) |
| `OPEN_METEO_API_KEY` | — | Offre commerciale Open-Meteo : `customer-api.open-meteo.com` + `apikey` ; sinon point d'accès gratuit (non commercial) |
| `SENTRY_DSN` | — | Suivi des erreurs Sentry/GlitchTip (API et worker), sans données personnelles |

## 6. Exploitation

- **Migrations** : `alembic upgrade head` (lancé automatiquement au démarrage du conteneur).
  Après toute modification de `domain/models.py` : `alembic revision --autogenerate -m "…"`,
  relire le fichier généré, puis vérifier `alembic check`.
- **Worker** : un seul `python worker.py` (service `worker` de docker-compose) : bilan et alertes chaque heure,
  point du matin chaque jour (`python -m infrastructure.jobs.point_du_matin` pour l'envoyer à la main).
- **Catalogue** : `python -m scripts.load.taxonomy [--dry-run]` (idempotent).
- **Comptes** : `python create_user.py --email … --password … [--organisation <slug>] [--nom-organisation …]
  [--role admin|gestionnaire|technicien|lecteur] [--superadmin]` (organisation `defaut` si non précisée,
  créée si absente ; rôle `admin` par défaut).
- **Sondes** : `/api/v1/health/live` (processus) et `/api/v1/health/ready` (base, et âge du dernier passage du
  worker : `degrade` au-delà de 2 h ou après un échec, sans faire échouer la sonde). Signal de vie : table
  `travaux_planifies` (début, fin, statut `en_cours`/`succes`/`partiel`/`echec`, espaces traités et ignorés),
  écrite dans sa propre session à chaque passage ; détail `GET /health/worker` (admin).
- **Mesures** : `mesures.source` `modele` (une seule ligne par espace et par jour, mise à jour à chaque passage)
  ou `capteur` (préférée à la lecture tant qu'elle a moins de 6 h ; `source_mesure` dans les lectures).
- **Archivage** : les espaces archivés sont exclus des listes, du tableau de bord, du worker, de la prévision, de
  l'impact, de la tournée et des zones ; le registre sécheresse continue de lister leurs arrosages.
- **Qualité** : `ruff check .` et `pytest --cov=…` (seuil CI : 85 %). La CI rejoue les tests et
  les migrations sur PostgreSQL et audite les dépendances.

## 7. Dépannage

| Symptôme | Cause probable |
|---|---|
| L'API refuse de démarrer : « SECRET_KEY trop courte » | Générer une clé de 64 caractères hexadécimaux |
| 401 alors que l'utilisateur vient de se connecter | Cookie `Secure` sur une origine HTTP autre que localhost : `COOKIE_SECURE=false` en local |
| 403 « protection CSRF » | Requête par cookie sans en-tête `X-Requested-With` |
| 429 sur la connexion | Limitation de débit : attendre la durée de `Retry-After` |
| Point du matin jamais reçu | `SMTP_HOST` vide (« SMTP non configuré » dans les journaux du worker), `APP_URL`/`FRONTEND_URL` absente, abonnement désactivé dans Paramètres, ou déjà envoyé ce jour-là |
| Tableau de bord « En attente » | Aucun passage du worker encore : `python -m infrastructure.jobs.mise_a_jour_capteurs` |
| Décision de prévision absente du tableau de bord | Pas encore de bilan FAO-56 du jour ou de la veille, ou Open-Meteo injoignable (échec mémorisé 60 s) |
| `Can't locate revision ab36bd25cc59` | Base créée avant la migration v1 : recréer la base de développement |
| Avertissement « RLS inopérante » au démarrage | L'API se connecte en superutilisateur : créer le rôle applicatif (`exploitation.md`) |
| 403 « Permissions insuffisantes » | Rôle insuffisant pour l'action (lecteur, technicien) : à changer par un admin de l'organisation |
| Requêtes SQL manuelles sans résultat (rôle applicatif) | Normal sous RLS : `SELECT set_config('app.organisation_id', '<id>', false)` ou `set_config('app.contourner_rls', 'on', false)` dans la session psql |
