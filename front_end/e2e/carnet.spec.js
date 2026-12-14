import { expect, test } from "@playwright/test";
import {
  bilansSimules, creerEspace, estRouteInterventionsEspace, inscrireEtConnecter, previsionSimulee, ROUTE_BILANS,
  ROUTE_PREVISION,
} from "./outils";

/**
 * Carnet de santé d'un espace (/espaces/:id). Un compte e2e neuf n'a aucun bilan (le worker n'est pas passé) :
 * l'historique et la prévision sont simulés pour afficher la courbe, ses info-bulles et ses tableaux.
 */
async function ouvrirCarnet(page, nom) {
  await creerEspace(page, nom);
  await page.getByRole("link", { name: nom, exact: true }).click();
  await expect(page.getByRole("heading", { level: 1, name: nom })).toBeVisible();
}

test.describe("Carnet de santé", () => {
  test.afterEach(async ({ page }) => {
    await page.unrouteAll({ behavior: "ignoreErrors" });
  });

  test("courbe sur 90 jours : tableau de données alternatif et info-bulle au clavier", async ({ page }) => {
    await inscrireEtConnecter(page);
    await page.route(ROUTE_BILANS, (route) => route.fulfill({ json: bilansSimules(90) }));
    await page.route(ROUTE_PREVISION, (route) => route.fulfill({ json: previsionSimulee() }));
    await ouvrirCarnet(page, "Square Courbe E2E");

    const figure = page.getByRole("figure", { name: "Réserve en eau sur 90 jours" });
    await expect(figure).toBeVisible();
    // Le tableau équivalent est masqué par défaut, affichable puis masquable
    const bouton = figure.getByRole("button", { name: "Afficher le tableau de données" });
    await expect(bouton).toHaveAttribute("aria-expanded", "false");
    await bouton.click();
    const tableau = figure.getByRole("region", { name: "Tableau de données : Réserve en eau sur 90 jours" });
    await expect(tableau).toBeVisible();
    await expect(tableau.getByRole("row")).toHaveCount(91);
    await expect(tableau.getByRole("columnheader", { name: "Seuil de réserve facilement utilisable (mm)" })).toBeVisible();
    await figure.getByRole("button", { name: "Masquer le tableau de données" }).click();
    await expect(tableau).toBeHidden();

    // Consignes clavier visibles ; info-bulle ouverte au simple survol, fermée par Échap sans focus (WCAG 1.4.13)
    await expect(figure.getByText(/^Au clavier : flèches gauche et droite/)).toBeVisible();
    const graphique = figure.getByRole("group", { name: /^Réserve en eau sur 90 jours/ });
    await graphique.hover();
    const infoBulle = figure.getByText("Limite de la zone critique", { exact: true });
    await expect(infoBulle).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(infoBulle).toBeHidden();

    // Info-bulle au focus clavier : flèches, Début, Fin ; le point atteint est annoncé (région live)
    await graphique.focus();
    await page.keyboard.press("Home");
    const annonce = figure.locator('[aria-live="polite"]');
    await expect(annonce).toContainText("Réserve en eau");
    await expect(annonce).toContainText("Limite de la zone critique");
    await page.keyboard.press("ArrowRight");
    await expect(annonce).toContainText(/Statut (Optimal|A surveiller|Critique)/);
    await page.keyboard.press("Escape");
    await expect(annonce).toHaveText("");

    // Prévision : tableau affiché d'emblée, avec la probabilité de pluie
    const prevision = page.getByRole("figure", { name: "Réserve projetée de J à J+7" });
    await expect(prevision.getByRole("region", { name: /^Tableau de données/ }).getByRole("row")).toHaveCount(9);
    await expect(prevision.getByRole("cell", { name: "60 %" })).toBeVisible();

    // Termes du bilan : 7 derniers jours, puis les 90
    const termes = page.getByRole("region", { name: "Termes du bilan (défilement horizontal)" });
    await expect(termes.getByRole("row")).toHaveCount(8);
    await page.getByRole("button", { name: "Afficher les 90 jours" }).click();
    await expect(termes.getByRole("row")).toHaveCount(91);
    // Abréviations du bilan développées pour les lecteurs d'écran
    await expect(termes.getByRole("columnheader", { name: "ET0 (évapotranspiration de référence)" })).toBeVisible();

    // Sections dont le module n'est pas encore livré : annoncées « en attente », sans donnée inventée
    const aVenir = page.getByRole("region", { name: "Bientôt dans le carnet" });
    for (const section of ["Plantations", "Simulateur de conversion", "Contour de l'espace"]) {
      await expect(aVenir.getByText(section, { exact: true })).toBeVisible();
    }
    await expect(aVenir.getByText("En attente")).toHaveCount(3);
  });

  test("calcul interrompu : la courbe va jusqu'à aujourd'hui et l'arrêt est signalé", async ({ page }) => {
    await inscrireEtConnecter(page);
    // 80 bilans, le dernier il y a 10 jours : les 10 derniers jours restent vides jusqu'à aujourd'hui
    await page.route(ROUTE_BILANS, (route) => route.fulfill({ json: bilansSimules(90).slice(0, 80) }));
    await ouvrirCarnet(page, "Square Arrêt E2E");
    const figure = page.getByRole("figure", { name: "Réserve en eau sur 90 jours" });
    await expect(page.getByText(/^Aucun bilan calculé depuis le .*\(10 jours\)/)).toBeVisible();
    await figure.getByRole("button", { name: "Afficher le tableau de données" }).click();
    const tableau = figure.getByRole("region", { name: "Tableau de données : Réserve en eau sur 90 jours" });
    await expect(tableau.getByRole("row")).toHaveCount(91);
    await expect(tableau.getByRole("cell", { name: "pas de bilan ce jour" })).toHaveCount(10);
  });

  test("rôle technicien : planifier et terminer, sans modifier l'espace ; un échec est annoncé comme une erreur", async ({ page }) => {
    await inscrireEtConnecter(page);
    await creerEspace(page, "Parc Terrain E2E");
    await page.route("**/users/me", async (route) => {
      const reponse = await route.fetch();
      const moi = await reponse.json();
      await route.fulfill({ response: reponse, json: { ...moi, role: "technicien", permissions: ["interventions", "registre"] } });
    });
    const maintenant = new Date().toISOString();
    const hier = new Date(Date.now() - 24 * 3600 * 1000).toISOString();
    const intervention = (id, type, volume, creeLe) => ({
      id, espace_id: 1, type, description: null, volume_eau_l: volume, statut: "planifiee", planifiee_le: null,
      realisee_le: null, cree_le: creeLe, cree_par: 1, arrosage_compte_mm: null,
    });
    await page.route(estRouteInterventionsEspace, (route) => route.fulfill({ json: [
      intervention(12, "arrosage", 2600, maintenant), intervention(11, "arrosage", 1500, hier),
      intervention(10, "taille", null, hier),
    ] }));
    await page.route("**/interventions/10", (route) => (route.request().method() === "PUT"
      ? route.fulfill({ status: 500, json: { detail: "Erreur simulée du serveur." } })
      : route.fallback()));
    await page.goto("/espaces");
    await page.getByRole("link", { name: "Parc Terrain E2E", exact: true }).click();
    await expect(page.getByRole("heading", { level: 1, name: "Parc Terrain E2E" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Planifier l'arrosage" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Modifier l'espace" })).toHaveCount(0);

    // Chaque bouton commence par son texte visible « Terminer » et désigne une intervention précise
    await expect(page.getByRole("button", { name: /^Terminer : Arrosage / })).toHaveCount(2);
    await expect(page.getByRole("button", { name: /^Terminer : Arrosage à .*, 2\s600 L$/ })).toBeVisible();
    await expect(page.getByRole("button", { name: /^Terminer : Arrosage hier à .*, 1\s500 L$/ })).toBeVisible();

    await page.getByRole("button", { name: /^Terminer : Taille / }).click();
    await expect(page.getByRole("alert").filter({ hasText: "Impossible de terminer l'intervention : Erreur simulée du serveur." }))
      .toBeVisible();
    await expect(page.getByRole("status").filter({ hasText: "Impossible de terminer" })).toHaveCount(0);
  });

  test("rôle lecteur : consultation seule, sans action", async ({ page }) => {
    await inscrireEtConnecter(page);
    await creerEspace(page, "Parc Lecture E2E");
    // Le serveur reste seul juge des droits ; on simule ici le profil d'un élu (lecteur) côté interface
    await page.route("**/users/me", async (route) => {
      const reponse = await route.fetch();
      const moi = await reponse.json();
      await route.fulfill({ response: reponse, json: { ...moi, role: "lecteur", permissions: ["registre"] } });
    });
    await page.goto("/espaces");
    await page.getByRole("link", { name: "Parc Lecture E2E", exact: true }).click();
    await expect(page.getByRole("heading", { level: 1, name: "Parc Lecture E2E" })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Informations agronomiques" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Planifier l'arrosage" })).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Modifier l'espace" })).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Actualiser", exact: true })).toBeVisible();
    await expect(page.getByRole("button", { name: /^Terminer/ })).toHaveCount(0);
  });

  test("identifiant inconnu : espace introuvable", async ({ page }) => {
    await inscrireEtConnecter(page);
    await page.goto("/espaces/999999999");
    await expect(page.getByRole("heading", { level: 1, name: "Espace introuvable" })).toBeVisible();
    await expect(page.getByRole("link", { name: "Retour aux espaces" })).toBeVisible();
  });
});
