import { expect } from "@playwright/test";

export const MOT_DE_PASSE = "E2e-motdepasse-solide-42";

export const emailUnique = () =>
  `e2e-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`;

/**
 * Inscrit un compte neuf (administrateur de sa propre organisation) puis s'y connecte ; renvoie son e-mail.
 * `attendu` : adresse attendue après la connexion (accueil du rôle ; tableau de bord pour un administrateur).
 */
export async function inscrireEtConnecter(page, nom = "Testeur E2E", { attendu = /\/dashboard$/ } = {}) {
  const email = emailUnique();
  await page.goto("/register");
  await page.getByLabel("Nom complet").fill(nom);
  await page.getByLabel("Adresse e-mail").fill(email);
  await page.getByRole("textbox", { name: "Mot de passe", exact: true }).fill(MOT_DE_PASSE);
  await page.getByLabel("Confirmation du mot de passe").fill(MOT_DE_PASSE);
  await page.getByRole("button", { name: "Créer mon compte" }).click();
  await expect(page.getByText("Votre compte est prêt")).toBeVisible();

  await page.goto("/login");
  await page.getByLabel("Adresse e-mail").fill(email);
  await page.getByRole("textbox", { name: "Mot de passe", exact: true }).fill(MOT_DE_PASSE);
  await page.getByRole("button", { name: "Se connecter" }).click();
  await expect(page).toHaveURL(attendu);
  return email;
}

/** Ouvre le menu latéral s'il est replié (mobile). */
export async function ouvrirMenuSiBesoin(page) {
  const bouton = page.getByRole("button", { name: "Ouvrir le menu" });
  if (await bouton.isVisible()) await bouton.click();
}

/** Route de l'API du tableau de bord (pour la simuler ou la faire échouer). */
export const ROUTE_TABLEAU_DE_BORD = "**/capteurs/dashboard**";

/**
 * Réponse de /capteurs/dashboard pour un compte qui suit deux espaces dont les mesures ont été
 * calculées à l'instant `timestamp` (ISO) : un espace sain et un espace critique (carte d'actions).
 * Un compte e2e neuf n'a aucun espace : sans cette réponse simulée, l'heure de calcul des mesures,
 * son signal « en retard » et les cartes d'espace ne seraient jamais affichés.
 */
export function tableauDeBordSimule(timestamp) {
  const espace = (espace_id, nom, statut, sante_percent) => ({
    espace_id, nom, statut, sante_percent, timestamp,
    temperature_c: 21.5, humidite_percent: statut === "Critique" ? 18 : 55, humidite_air_percent: 60,
    co2_ppm: 420, reserve_eau_mm: 30, reserve_max_mm: 60, etc_mm: 3.2,
    dose_recommandee: { mm: 12, litres: 1200, minutes: 40 },
  });
  return {
    statut: "Attention",
    message: "1 espace en état critique.",
    capteurs: [espace(1, "Parc des Tilleuls", "Optimal", 92), espace(2, "Square Voltaire", "Critique", 20)],
    metrics: {
      sante_globale_percent: 56, espaces_suivis: 2, espaces_avec_donnees: 2, espaces_stress: 1,
      espaces_critiques: 1, co2_moyen_ppm: 420, qualite_air: "Bonne",
    },
    date_calcul: timestamp.slice(0, 10),
  };
}

/** Crée un espace vert depuis la page Espaces : première étape de la modale « Nouvel espace vert » seulement. */
export async function creerEspace(page, nom, { ville = "Lyon", latitude = "45.7640", longitude = "4.8357" } = {}) {
  await page.goto("/espaces");
  await page.getByRole("button", { name: "Ajouter un espace" }).first().click();
  const dialogue = page.getByRole("dialog", { name: "Nouvel espace vert" });
  await expect(dialogue).toBeVisible();
  await dialogue.getByLabel(/Nom de l'espace/).fill(nom);
  await dialogue.getByLabel("Ville ou commune").fill(ville);
  await dialogue.getByLabel(/Latitude/).fill(latitude);
  await dialogue.getByLabel(/Longitude/).fill(longitude);
  await dialogue.getByRole("button", { name: "Créer maintenant" }).click();
  await expect(dialogue).toBeHidden();
}

/** Routes de l'API lues par le carnet de santé (pour les simuler). */
export const ROUTE_BILANS = "**/espaces-verts/*/bilans**";
export const ROUTE_PREVISION = "**/espaces-verts/*/prevision";
export const ROUTE_DIAGNOSTIC = "**/health/diagnostic";
export const estRouteInterventionsEspace = (url) => url.pathname.endsWith("/interventions/") && url.searchParams.has("espace_id");

const jourLocal = (decalage) => {
  const d = new Date();
  d.setDate(d.getDate() + decalage);
  const deux = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${deux(d.getMonth() + 1)}-${deux(d.getDate())}`;
};
const TAW = 46.5;
const RAW = 23.25;
const statutDe = (reserve) => (reserve >= TAW - RAW ? "Optimal" : reserve >= (TAW - RAW) / 2 ? "A surveiller" : "Critique");

/**
 * `jours` bilans FAO-56 quotidiens jusqu'à aujourd'hui (gazon sur limon : TAW 46,5 mm, RAW 23,25 mm) :
 * la réserve baisse de 3 mm par jour, une pluie de 20 mm tous les 12 jours, un arrosage de 15 mm tous les 20 jours.
 * Un compte e2e neuf n'a aucun bilan (le worker n'est pas passé) : sans cette réponse, la courbe et ses
 * tableaux ne seraient jamais affichés.
 */
export function bilansSimules(jours = 90) {
  let reserve = TAW;
  return Array.from({ length: jours }, (_, i) => {
    const pluie = i % 12 === 5 ? 20 : 0;
    const arrosage = i % 20 === 10 ? 15 : 0;
    const debut = TAW - reserve;
    reserve = Math.min(TAW, Math.max(0, reserve - 3 + pluie + arrosage));
    return {
      date: jourLocal(i - jours + 1), statut_hydrique: statutDe(reserve), reserve_utile_fin_journee: reserve,
      indice_stress: (TAW - reserve) / TAW, et0_mm: 3.75, kl: 0.8, ks: 1, etc_mm: 3, pluie_mm: pluie,
      pluie_efficace_mm: pluie, arrosage_mm: arrosage, drainage_mm: 0, epuisement_debut_mm: debut,
      epuisement_fin_mm: TAW - reserve, taw_mm: TAW, raw_mm: RAW, version_modele: "fao56-paysager-1",
      source_meteo: "open-meteo",
    };
  });
}

/** Prévision J..J+7 (réponse de GET /espaces-verts/{id}/prevision) : bascule en Critique à J+3. */
export function previsionSimulee(espaceId = 1) {
  const reserves = [20, 17, 14, 11, 8, 18, 15, 12];
  return {
    espace_id: espaceId, date_calcul: jourLocal(0), date_bilan: jourLocal(0), reserve_max_mm: TAW,
    jours: reserves.map((reserve, i) => ({
      jour: jourLocal(i), reserve_mm: reserve, reserve_percent: (reserve / TAW) * 100, statut: statutDe(reserve),
      et0_mm: 3.75, pluie_mm: i === 5 ? 14 : 0, probabilite_pluie_pct: i === 5 ? 60 : 10, pluie_comptee_mm: i === 5 ? 8.4 : 0,
      pluie_acquise: false, indicatif: i > 3, issu_du_bilan: i === 0,
    })),
    date_bascule_a_surveiller: jourLocal(0), date_bascule_critique: jourLocal(3),
    decision: { code: "surveiller", texte: "Critique prévu dans 3 jours : à surveiller (prévision indicative)." },
    avertissement: "Prévision indicative au-delà de J+3 ; probabilité de pluie régionale (environ 27 km).",
    source_meteo: "open-meteo",
  };
}

/** Routes de l'API lues par le tableau de bord orienté décision (pour les simuler). */
export const ROUTE_ETAT_SECHERESSE = "**/secheresse/etat";
export const ROUTE_UTILISATEUR = "**/users/me";

/**
 * Réponse de /capteurs/dashboard couvrant chaque groupe de « À faire aujourd'hui » : un espace à arroser
 * aujourd'hui (dose, plage interdite en alerte), un arrosage interdit (crise), un report pour pluie, un
 * espace dont le passage en Critique est prévu (décision « surveiller »), un espace au statut « A surveiller »
 * sans besoin prévu (décision « rien »), un espace sans besoin et un espace sans bilan. Mesures calculées à
 * `timestamp` (ISO). `arrose` : Square Voltaire vient d'être arrosé (Optimal, plus rien à faire).
 */
export function tableauDeBordDecisions(timestamp = new Date().toISOString(), { arrose = false } = {}) {
  const base = tableauDeBordSimule(timestamp);
  const aujourdhui = jourLocal(0);
  const espace = (espace_id, nom, statut, extra = {}) => ({
    espace_id, nom, statut, timestamp, sante_percent: statut === "Critique" ? 20 : 70, temperature_c: 24,
    reserve_eau_mm: statut === "Critique" ? 8 : 30, reserve_max_mm: 46.5, reserve_percent: statut === "Critique" ? 17 : 65,
    etc_mm: 3.2, dose_recommandee: { mm: 12, litres: 1200, minutes: 40 }, ...extra,
  });
  const secheresse = (niveau, extra = {}) => ({
    niveau, autorise_maintenant: true, interdit_toute_la_journee: false, plage_interdite: null,
    motif: "Aucune restriction en vigueur.", derogation: null, type_zone: "AEP", zone_nom: "Rhône amont", arrete_url: null,
    releve_le: timestamp, releve_du: aujourdhui, priorite_secheresse: 4, priorite_libelle: "Gazons et autres", ...extra,
  });
  const voltaire = arrose
    ? espace(2, "Square Voltaire", "Optimal", {
      decision: { code: "rien", texte: "Aucun besoin d'arrosage prévu sur 7 jours." }, secheresse: secheresse("aucune"),
    })
    : espace(2, "Square Voltaire", "Critique", {
      decision: { code: "arroser", texte: "Arroser au plus tard aujourd'hui.", date_limite: aujourdhui,
                  dose_recommandee: { mm: 26, litres: 2600, minutes: 52 }, plage_interdite: "11:00–18:00" },
      date_bascule: aujourdhui,
      secheresse: secheresse("alerte", { autorise_maintenant: false, plage_interdite: "11:00–18:00",
                                         motif: "Arrosage interdit de 11 h à 18 h (alerte)." }),
    });
  const capteurs = [
    voltaire,
    espace(3, "Square de la Crise", "Critique", {
      dose_recommandee: null,
      decision: { code: "interdit", texte: "Besoin d'eau, mais arrosage interdit (crise, arrêté sécheresse)." },
      date_bascule: aujourdhui,
      secheresse: secheresse("crise", { autorise_maintenant: false, interdit_toute_la_journee: true,
                                        motif: "Arrosage interdit toute la journée (crise)." }),
    }),
    espace(4, "Jardin des Plantes", "A surveiller", {
      decision: { code: "reporter", texte: "Reporter l'arrosage : pluie de 12 mm attendue demain (probabilité 80 %).",
                  jour_pluie: jourLocal(1), pluie_attendue_mm: 12 },
      date_bascule: jourLocal(2), secheresse: secheresse("aucune"),
    }),
    espace(5, "Mail Central", "Optimal", {
      decision: { code: "surveiller", texte: "Critique prévu dans 4 jours : à surveiller (prévision indicative)." },
      date_bascule: jourLocal(4), secheresse: secheresse("aucune"),
    }),
    espace(1, "Parc des Tilleuls", "Optimal", {
      decision: { code: "rien", texte: "Aucun besoin d'arrosage prévu sur 7 jours." }, secheresse: secheresse("aucune"),
    }),
    espace(7, "Square des Lilas", "A surveiller", {
      decision: { code: "rien", texte: "Aucun besoin d'arrosage prévu sur 7 jours." }, secheresse: secheresse("aucune"),
    }),
    { espace_id: 6, nom: "Square Neuf", statut: "Sans donnée", timestamp: null },
  ];
  return {
    ...base,
    statut: "Critique",
    message: "2 espace(s) en stress hydrique critique.",
    capteurs,
    metrics: { sante_globale_percent: 50, espaces_suivis: 7, espaces_avec_donnees: 6, espaces_stress: arrose ? 3 : 4,
               espaces_critiques: arrose ? 1 : 2, co2_moyen_ppm: null, qualite_air: "Inconnue" },
    date_calcul: aujourdhui,
  };
}

/** Réponse de GET /secheresse/etat : un espace en crise, un en alerte, quatre sans restriction, un inconnu. */
export function etatSecheresseSimule(timestamp = new Date().toISOString()) {
  const espace = (espace_id, nom, niveau) => ({
    espace_id, nom, ville: "Lyon", source_eau: "reseau", niveau, autorise_maintenant: niveau === "aucune",
    interdit_toute_la_journee: niveau === "crise", plage_interdite: niveau === "alerte" ? "11:00–18:00" : null,
    motif: "Motif simulé.", derogation: null, type_zone: "AEP", zone_nom: null, arrete_url: null, releve_le: timestamp,
    releve_du: jourLocal(0), priorite_secheresse: 4, priorite_libelle: "Gazons et autres",
  });
  return {
    date: jourLocal(0),
    synthese: { niveau_max: "crise", par_niveau: { crise: 1, alerte: 1, aucune: 4, inconnu: 1 }, espaces_interdits: 1,
                espaces_avec_plage: 1, espaces_niveau_inconnu: 1, derniere_actualisation: timestamp },
    espaces: [espace(3, "Square de la Crise", "crise"), espace(2, "Square Voltaire", "alerte"),
      espace(1, "Parc des Tilleuls", "aucune"), espace(4, "Jardin des Plantes", "aucune"), espace(5, "Mail Central", "aucune"),
      espace(7, "Square des Lilas", "aucune"), espace(6, "Square Neuf", "inconnu")],
    avertissement: null,
    source: "VigiEau (api.vigieau.gouv.fr)",
  };
}

/**
 * Simule le tableau de bord orienté décision (lectures et synthèse sécheresse). `arrose()` : appelée à chaque
 * lecture, vraie une fois Square Voltaire arrosé (le bilan recalculé le sort de « À arroser »).
 */
export async function simulerTableauDeBordDecisions(page, { arrose = () => false } = {}) {
  const maintenant = new Date().toISOString();
  await page.route(ROUTE_TABLEAU_DE_BORD,
    (route) => route.fulfill({ json: tableauDeBordDecisions(maintenant, { arrose: arrose() }) }));
  await page.route(ROUTE_ETAT_SECHERESSE, (route) => route.fulfill({ json: etatSecheresseSimule(maintenant) }));
}

/**
 * Fait passer le compte connecté pour un autre rôle côté navigateur (réponse réelle de /users/me, rôle et
 * permissions remplacés). L'API n'offre aucun moyen de créer un lecteur ou un technicien depuis un test (pas
 * d'invitation, inscription = administrateur d'une nouvelle organisation) : seul l'accueil côté navigateur
 * est vérifié ainsi, le serveur gardant les droits réels du compte.
 */
export async function simulerRole(page, role) {
  const permissions = { lecteur: [], technicien: ["interventions"], gestionnaire: ["interventions", "gestion"] }[role];
  await page.route(ROUTE_UTILISATEUR, async (route) => {
    const reponse = await route.fetch();
    const utilisateur = await reponse.json();
    await route.fulfill({ response: reponse, json: { ...utilisateur, role, permissions } });
  });
}

/** Liste des notifications (GET /notifications/, avec ou sans ?reportees=true) : à simuler par route. */
export const estRouteListeNotifications = (url) => url.pathname.endsWith("/notifications/");

/**
 * Alertes du centre d'alertes (réponse de GET /notifications/) : deux alertes en zone « Nord » (dont une à
 * planifier), une alerte d'un espace sans zone déjà planifiée, une information générale déjà lue.
 * `traitees` : identifiants des alertes déjà lues ; `planifiee` : l'arrosage de Square Voltaire est planifié.
 */
export function alertesSimulees({ traitees = [], planifiee = false } = {}) {
  const maintenant = Date.now();
  const ilYa = (minutes) => new Date(maintenant - minutes * 60000).toISOString();
  const alerte = (id, extra) => ({
    id, type: "arrosage_a_prevoir", espace_id: id, zone: "Nord", action_possible: "planifier_arrosage",
    arrosage_en_attente: false, reporte_jusqu_au: null, is_read: traitees.includes(id), created_at: ilYa(5 * id), ...extra,
  });
  return [
    alerte(1, {
      message: "Arrosage à prévoir sur « Square Voltaire » au plus tard aujourd'hui. Pour remplir la réserve : 26 mm, soit 2 600 L.",
      espace_nom: "Square Voltaire",
      ...(planifiee ? { action_possible: "voir", arrosage_en_attente: true, is_read: true } : {}),
    }),
    alerte(2, { type: "stress_hydrique", message: "Stress hydrique critique sur « Mail Central » : arrosage recommandé.",
                espace_nom: "Mail Central" }),
    alerte(3, { message: "Arrosage à prévoir sur « Square des Lilas » au plus tard le jeudi 8 octobre.",
                espace_nom: "Square des Lilas", zone: null, action_possible: "voir", arrosage_en_attente: true }),
    { id: 4, type: "info", message: "Bienvenue dans GreenGuard.", espace_id: null, espace_nom: null, zone: null,
      action_possible: null, arrosage_en_attente: false, reporte_jusqu_au: null, is_read: true, created_at: ilYa(120) },
  ];
}
