import { expect } from "@playwright/test";

export const MOT_DE_PASSE = "E2e-motdepasse-solide-42";

export const emailUnique = () =>
  `e2e-${Date.now()}-${Math.random().toString(36).slice(2, 8)}@example.com`;

/** Inscrit un compte neuf puis s'y connecte ; renvoie son e-mail. */
export async function inscrireEtConnecter(page, nom = "Testeur E2E") {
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
  await expect(page).toHaveURL(/\/dashboard$/);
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
    capteurs: [espace(1, "Parc des Tilleuls", "Sain", 92), espace(2, "Square Voltaire", "Critique", 20)],
    metrics: {
      sante_globale_percent: 56, espaces_suivis: 2, espaces_avec_donnees: 2, espaces_stress: 1,
      espaces_critiques: 1, co2_moyen_ppm: 420, qualite_air: "Bonne",
    },
    date_calcul: timestamp.slice(0, 10),
  };
}

/** Crée un espace vert depuis la page Espaces (modale « Nouvel espace vert »). */
export async function creerEspace(page, nom, { ville = "Lyon", latitude = "45.7640", longitude = "4.8357" } = {}) {
  await page.goto("/espaces");
  await page.getByRole("button", { name: "Ajouter un espace" }).first().click();
  const dialogue = page.getByRole("dialog", { name: "Nouvel espace vert" });
  await expect(dialogue).toBeVisible();
  await dialogue.getByLabel(/Nom de l'espace/).fill(nom);
  await dialogue.getByLabel("Ville ou commune").fill(ville);
  await dialogue.getByLabel(/Latitude/).fill(latitude);
  await dialogue.getByLabel(/Longitude/).fill(longitude);
  await dialogue.getByRole("button", { name: "Enregistrer l'espace" }).click();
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
