import { expect, test } from "@playwright/test";
import { alertesSimulees, estRouteListeNotifications, inscrireEtConnecter, ouvrirMenuSiBesoin, simulerRole } from "./outils";

/**
 * Centre d'alertes : regroupement par zone, « Planifier », « Reporter 24 h », « Tout marquer comme lu ».
 * Un compte e2e neuf n'a aucune alerte (le worker ne tourne pas) : la liste et les actions sont simulées ; la
 * préférence « Point du matin » et la page de désabonnement parlent au vrai serveur.
 */
async function simulerAlertes(page) {
  const etat = { traitees: [], planifiee: false, reportee: false };
  await page.route(estRouteListeNotifications, (route) => {
    const liste = alertesSimulees(etat).filter((n) => !(etat.reportee && n.id === 2));
    return route.fulfill({ json: liste });
  });
  return etat;
}

test.describe("Centre d'alertes", () => {
  test.afterEach(async ({ page }) => {
    await page.unrouteAll({ behavior: "ignoreErrors" });
  });

  test("regroupement par zone, planifier, reporter et tout marquer comme lu", async ({ page }) => {
    await inscrireEtConnecter(page);
    const etat = await simulerAlertes(page);
    await page.route("**/notifications/1/planifier", (route) => {
      etat.planifiee = true;
      return route.fulfill({ status: 201, json: {
        intervention: { id: 10, espace_id: 1, type: "arrosage", statut: "planifiee", volume_eau_l: 2600,
                        planifiee_le: null, description: "Planifié depuis l'alerte", cree_le: new Date().toISOString() },
        notification: alertesSimulees({ planifiee: true })[0],
      } });
    });
    await page.route("**/notifications/2/reporter", (route) => {
      etat.reportee = true;
      return route.fulfill({ json: { notification: alertesSimulees()[1], reportees: 1 } });
    });
    await page.route("**/notifications/tout-marquer-lu", (route) => {
      etat.traitees = [1, 2, 3, 4];
      return route.fulfill({ json: { marquees: 2 } });
    });

    await page.goto("/alertes");
    await expect(page.getByRole("heading", { level: 1, name: "Centre d'alertes" })).toBeVisible();
    await expect(page.getByText("4 alertes, dont 3 non lues.")).toBeVisible();
    await expect(page.getByRole("main").getByRole("heading", { level: 2 }))
      .toHaveText([/^Nord/, /^Sans zone/, /^Informations générales/]);

    const nord = page.getByRole("region", { name: /^Nord/ });
    await expect(nord.getByRole("listitem")).toHaveCount(2);
    await expect(nord.getByRole("link", { name: "Square Voltaire" })).toHaveAttribute("href", "/espaces/1");
    await expect(nord.getByText("Réserve critique")).toBeVisible();
    // Déjà planifié : plus de bouton « Planifier », seulement « Voir »
    const sansZone = page.getByRole("region", { name: /^Sans zone/ });
    await expect(sansZone.getByText("Arrosage déjà planifié")).toBeVisible();
    await expect(sansZone.getByRole("button", { name: /^Planifier/ })).toHaveCount(0);
    await expect(sansZone.getByRole("link", { name: "Voir l'espace : Square des Lilas" })).toBeVisible();
    // Information sans espace : aucune action
    await expect(page.getByRole("region", { name: /^Informations générales/ }).getByRole("button")).toHaveCount(0);

    // Planifier au clavier : le résultat reçoit le focus et s'annonce
    await page.getByRole("button", { name: "Planifier l'arrosage : Square Voltaire" }).focus();
    await page.keyboard.press("Enter");
    await expect(page.getByRole("status").filter({ hasText: "Arrosage planifié pour « Square Voltaire » : 2 600 L, dans la journée." }))
      .toBeVisible();
    await expect(page.locator(":focus")).toContainText("Arrosage planifié");
    await expect(page.getByRole("button", { name: "Planifier l'arrosage : Square Voltaire" })).toHaveCount(0);

    // Reporter 24 h : l'alerte quitte la liste
    await page.getByRole("button", { name: "Reporter 24 h : Mail Central" }).click();
    await expect(page.getByRole("status").filter({ hasText: "Alerte de « Mail Central » reportée de 24 h." })).toBeVisible();
    await expect(page.getByText(/Stress hydrique critique sur « Mail Central »/)).toHaveCount(0);

    await page.getByRole("button", { name: "Tout marquer comme lu" }).click();
    await expect(page.getByRole("status").filter({ hasText: "2 alertes marquées comme lues." })).toBeVisible();
    await expect(page.getByText(/alertes?, toutes lues\./)).toBeVisible();
    await expect(page.getByRole("button", { name: "Tout marquer comme lu" })).toBeDisabled();
  });

  test("refus du serveur annoncé, lecteur sans bouton « Planifier », accès depuis la cloche", async ({ page }) => {
    await inscrireEtConnecter(page);
    await simulerAlertes(page);
    await page.route("**/notifications/1/planifier", (route) => route.fulfill({
      status: 409, json: { detail: "Arrosage interdit toute la journée (crise), sauf dérogation." },
    }));
    await page.goto("/dashboard");
    await page.getByRole("button", { name: /^Notifications/ }).click();
    await page.getByRole("link", { name: "Ouvrir le centre d'alertes" }).click();
    await expect(page).toHaveURL(/\/alertes$/);
    await page.getByRole("button", { name: "Planifier l'arrosage : Square Voltaire" }).click();
    await expect(page.getByRole("alert")).toContainText("Arrosage interdit toute la journée (crise)");

    await simulerRole(page, "lecteur");
    await page.reload();
    await expect(page.getByRole("heading", { level: 1, name: "Centre d'alertes" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Reporter 24 h : Square Voltaire" })).toBeVisible();
    await expect(page.getByRole("button", { name: /^Planifier/ })).toHaveCount(0);
  });

  test("lien du menu, liste vide et erreur de chargement", async ({ page }) => {
    await inscrireEtConnecter(page);
    await ouvrirMenuSiBesoin(page);
    await page.getByRole("navigation", { name: "Navigation principale" }).getByRole("link", { name: "Alertes" }).click();
    await expect(page.getByRole("heading", { level: 1, name: "Centre d'alertes" })).toBeVisible();
    // Compte neuf, données réelles : aucune alerte
    await expect(page.getByText("Aucune alerte à traiter pour le moment.")).toBeVisible();

    await page.route(estRouteListeNotifications, (route) => route.abort("failed"));
    await page.getByRole("button", { name: "Actualiser les alertes" }).click();
    await expect(page.getByRole("alert")).toContainText("Alertes indisponibles");
  });
});

test.describe("Point du matin par e-mail", () => {
  test("préférence enregistrée dans Paramètres, au clavier", async ({ page }) => {
    await inscrireEtConnecter(page);
    await page.goto("/parametres");
    const interrupteur = page.getByRole("switch", { name: "Point du matin par e-mail" });
    await expect(interrupteur).not.toBeChecked();
    await interrupteur.focus();
    await page.keyboard.press("Space");
    await expect(page.getByText(/^Point du matin activé/)).toBeVisible();
    await expect(interrupteur).toBeChecked();
    await expect(interrupteur).toBeFocused();
    await page.reload();
    await expect(page.getByRole("switch", { name: "Point du matin par e-mail" })).toBeChecked();
    await page.getByRole("switch", { name: "Point du matin par e-mail" }).click();
    await expect(page.getByText(/^Point du matin désactivé/)).toBeVisible();
  });

  test("page de désabonnement : lien invalide refusé, lien incomplet signalé", async ({ page }) => {
    await page.goto("/desabonnement?jeton=lien-falsifie");
    await expect(page.getByRole("heading", { level: 1, name: "Point du matin par e-mail" })).toBeVisible();
    await expect(page).toHaveURL(/\/desabonnement$/);                 // jeton retiré de la barre d'adresse
    await page.getByRole("button", { name: "Me désabonner du point du matin" }).click();
    await expect(page.getByRole("alert")).toHaveText("Lien de désabonnement invalide ou expiré.");

    await page.goto("/desabonnement");
    await expect(page.getByText(/Ce lien de désabonnement est incomplet/)).toBeVisible();
    await expect(page.getByRole("button", { name: "Me désabonner du point du matin" })).toHaveCount(0);
  });

  test("désabonnement réussi", async ({ page }) => {
    await page.route("**/notifications/desabonnement", (route) => route.fulfill({ json: { point_du_matin: false } }));
    await page.goto("/desabonnement?jeton=jeton-simule");
    await page.getByRole("button", { name: "Me désabonner du point du matin" }).click();
    await expect(page.getByRole("status").filter({ hasText: "vous ne recevrez plus le point du matin" })).toBeVisible();
    await page.unrouteAll({ behavior: "ignoreErrors" });
  });
});
