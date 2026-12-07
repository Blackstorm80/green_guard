import { expect, test } from "@playwright/test";
import { inscrireEtConnecter, ROUTE_TABLEAU_DE_BORD, tableauDeBordSimule } from "./outils";

/**
 * Heure et fraîcheur des données : tout avance sans recharger la page.
 * L'horloge du navigateur est simulée (page.clock) : on avance le temps au lieu d'attendre.
 * fastForward ne déclenche qu'une fois chaque minuterie échue : on avance donc par étapes.
 */
const estRequeteTableau = (requete) => requete.url().includes("/capteurs/dashboard");
const BOUTON_ACTUALISER = { name: "Actualiser les données du tableau de bord" };

/** Simule le masquage (true) ou le retour (false) de l'onglet, comme le navigateur. */
async function masquerOnglet(page, masque) {
  await page.evaluate((m) => {
    Object.defineProperty(document, "visibilityState", { configurable: true, get: () => (m ? "hidden" : "visible") });
    Object.defineProperty(document, "hidden", { configurable: true, get: () => m });
    document.dispatchEvent(new Event("visibilitychange"));
  }, masque);
}

test.use({ timezoneId: "Europe/Paris" });

test.describe("Heure et fraîcheur des données", () => {
  test.afterEach(async ({ page }) => {
    await page.unrouteAll({ behavior: "ignoreErrors" });
  });

  test("l'heure de l'en-tête avance seule et la date bascule à minuit", async ({ page }) => {
    await inscrireEtConnecter(page);
    await page.clock.install({ time: new Date("2026-10-04T23:59:30+02:00") });
    await page.goto("/dashboard");

    const entete = page.getByRole("banner");
    await expect(entete.getByText("23:59", { exact: true })).toBeVisible();
    await expect(entete.getByText("dimanche 4 octobre 2026", { exact: true })).toBeAttached();

    await page.clock.fastForward("01:00");
    await expect(entete.getByText("00:00", { exact: true })).toBeVisible();
    await expect(entete.getByText("lundi 5 octobre 2026", { exact: true })).toBeAttached();
  });

  test("« Données mises à jour il y a … » avance seconde par seconde sans recharger", async ({ page }) => {
    await inscrireEtConnecter(page);
    await page.clock.install();
    await page.goto("/dashboard");
    await expect(page.getByText("Données mises à jour à l'instant")).toBeVisible();

    await page.clock.fastForward("00:20");
    await expect(page.getByText("Données mises à jour il y a 20 s")).toBeVisible();

    // L'actualisation automatique (toutes les 30 s) remet le compteur à zéro
    const actualisation = page.waitForRequest(estRequeteTableau);
    await page.clock.fastForward("00:15");
    await actualisation;
    await expect(page.getByText("Données mises à jour à l'instant")).toBeVisible();
  });

  test("heure de calcul des mesures : « il y a 2 min » sans recharger, puis signalée en retard", async ({ page }) => {
    await inscrireEtConnecter(page);
    // Mesures calculées à 14 h 00 (heure de Paris), page ouverte à 14 h 00 min 30 s
    await page.route(ROUTE_TABLEAU_DE_BORD, (route) => route.fulfill({ json: tableauDeBordSimule("2026-10-04T12:00:00Z") }));
    await page.clock.install({ time: new Date("2026-10-04T14:00:30+02:00") });
    await page.goto("/dashboard");

    await expect(page.getByText("Mesures calculées à 14 h 00", { exact: true })).toBeVisible();
    const espace = page.getByRole("article").filter({ has: page.getByRole("heading", { name: "Parc des Tilleuls" }) });
    await expect(espace.getByText(/^Mesure calculée à 14 h 00 \(à l'instant/)).toBeVisible();

    await page.clock.fastForward("02:00");
    await expect(espace.getByText(/^Mesure calculée à 14 h 00 \(il y a 2 min/)).toBeVisible();
    await expect(page.getByText(/en retard/)).toHaveCount(0);

    // Plus de deux cycles horaires sans nouveau calcul : signal par pictogramme ET texte
    await page.clock.fastForward("02:00:00");
    await expect(espace.getByText(/^Mesure calculée à 14 h 00 \(il y a 2 h/)).toBeVisible();
    await expect(page.getByText("Mesures calculées à 14 h 00 (en retard : calcul attendu chaque heure)")).toBeVisible();
  });

  test("requête restée sans réponse : abandonnée, avertissement, puis nouvelle tentative ; le focus reste sur le bouton", async ({ page }) => {
    await inscrireEtConnecter(page);
    await page.clock.install();
    await page.goto("/dashboard");
    await expect(page.getByText("Données mises à jour à l'instant")).toBeVisible();
    const bouton = page.getByRole("button", BOUTON_ACTUALISER);
    await bouton.focus();

    // Le serveur accepte les requêtes sans jamais répondre
    await page.route(ROUTE_TABLEAU_DE_BORD, () => {});
    await page.clock.fastForward("00:31");
    await expect(page.getByText("Actualisation…")).toBeVisible();
    await expect(bouton).toHaveAttribute("aria-busy", "true");
    await expect(bouton).toBeFocused();

    // Délai maximal dépassé : la requête est abandonnée et comptée comme un échec
    await page.clock.fastForward("00:16");
    await expect(page.getByText(/^Données non actualisées depuis \d+ s : nouvelle tentative…$/)).toBeVisible();
    await expect(page.getByRole("alert")).toContainText("Actualisation impossible : les données affichées datent de");
    await expect(page.getByText("Actualisation…")).toBeHidden();
    await expect(bouton).toBeFocused();

    // Le verrou est libéré : l'actualisation automatique suivante part bien, et réussit
    await page.unroute(ROUTE_TABLEAU_DE_BORD);
    const nouvelleTentative = page.waitForRequest(estRequeteTableau);
    await page.clock.fastForward("00:30");
    await nouvelleTentative;
    await expect(page.getByText("Données mises à jour à l'instant")).toBeVisible();
    await expect(page.getByRole("alert")).toHaveCount(0);
    await expect(bouton).toBeFocused();
  });

  test("échec d'actualisation : avertissement clair, heure de la dernière réussite conservée", async ({ page }) => {
    await inscrireEtConnecter(page);
    await page.clock.install();
    await page.goto("/dashboard");
    await expect(page.getByText("Données mises à jour à l'instant")).toBeVisible();

    await page.route(ROUTE_TABLEAU_DE_BORD, (route) => route.abort("failed"));
    await page.getByRole("button", BOUTON_ACTUALISER).click();

    await expect(page.getByRole("alert")).toContainText("Actualisation impossible : les données affichées datent de");
    await expect(page.getByText(/^Données non actualisées depuis \d+ s : nouvelle tentative…$/)).toBeVisible();

    // Le serveur répond de nouveau : l'actualisation automatique suivante efface l'avertissement
    await page.unroute(ROUTE_TABLEAU_DE_BORD);
    await page.clock.fastForward("00:31");
    await expect(page.getByText("Données mises à jour à l'instant")).toBeVisible();
    await expect(page.getByRole("alert")).toHaveCount(0);
  });

  test("premier chargement en échec : alerte seule, sans statut ni compteur trompeurs", async ({ page }) => {
    await inscrireEtConnecter(page);
    await page.route(ROUTE_TABLEAU_DE_BORD, (route) => route.abort("failed"));
    await page.goto("/dashboard");

    await expect(page.getByRole("alert")).toContainText("Impossible de récupérer les données du tableau de bord");
    await expect(page.getByText("Inconnu")).toHaveCount(0);
    await expect(page.getByText(/Espaces suivis/)).toHaveCount(0);
    await expect(page.getByText("Ajoutez un espace vert pour commencer le suivi.")).toHaveCount(0);

    await page.unroute(ROUTE_TABLEAU_DE_BORD);
    await page.getByRole("button", { name: "Réessayer maintenant" }).click();
    await expect(page.getByText("Données mises à jour à l'instant")).toBeVisible();
  });

  test("onglet masqué : aucune requête ; au retour, actualisation immédiate", async ({ page }) => {
    await inscrireEtConnecter(page);
    await page.clock.install();
    await page.goto("/dashboard");
    await expect(page.getByText("Données mises à jour à l'instant")).toBeVisible();

    await masquerOnglet(page, true);
    let requetes = 0;
    page.on("request", (requete) => {
      if (estRequeteTableau(requete)) requetes += 1;
    });
    // Deux intervalles de 30 s passent onglet masqué : l'actualisation automatique ne tire pas
    await page.clock.fastForward("00:31");
    await page.clock.fastForward("00:31");
    await page.waitForTimeout(300);
    expect(requetes).toBe(0);

    const actualisation = page.waitForRequest(estRequeteTableau);
    await masquerOnglet(page, false);
    await actualisation;
    await expect(page.getByText("Données mises à jour à l'instant")).toBeVisible();
  });

  test("notifications relues chaque minute", async ({ page }) => {
    await inscrireEtConnecter(page);
    await page.clock.install();
    await page.goto("/dashboard");
    await expect(page.getByText("Données mises à jour à l'instant")).toBeVisible();

    const notifications = page.waitForRequest((requete) => requete.url().includes("/notifications/"));
    await page.clock.fastForward("01:00");
    await notifications;
  });
});
