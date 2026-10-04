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
