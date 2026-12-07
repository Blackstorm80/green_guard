import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";
import {
  alertesSimulees, bilansSimules, creerEspace, estRouteListeNotifications, estRouteInterventionsEspace, inscrireEtConnecter, previsionSimulee, ROUTE_BILANS,
  ROUTE_DIAGNOSTIC, ROUTE_PREVISION, ROUTE_TABLEAU_DE_BORD, simulerTableauDeBordDecisions, tableauDeBordSimule,
} from "./outils";

/**
 * Carnet de santé complet : lecture du jour (décision « arroser », niveau VigiEau « alerte », dose), phrase
 * explicative, 90 jours de bilans, prévision et deux interventions, toutes simulées pour l'espace ouvert.
 */
async function simulerCarnet(page) {
  const maintenant = new Date().toISOString();
  await page.route(ROUTE_TABLEAU_DE_BORD, (route) => {
    const id = Number(new URL(route.request().url()).searchParams.get("espace_ids"));
    const base = tableauDeBordSimule(maintenant);
    const lecture = {
      ...base.capteurs[1], espace_id: id, nom: "Square Audit E2E", statut: "A surveiller",
      decision: { code: "arroser", texte: "Arroser au plus tard demain : critique prévu dans 2 jours. Pour remplir la réserve : 26 mm.",
                  date_limite: base.date_calcul, dose_recommandee: { mm: 26, litres: 2600, minutes: 52 } },
      date_bascule: base.date_calcul,
      secheresse: { niveau: "alerte", autorise_maintenant: false, interdit_toute_la_journee: false,
                    plage_interdite: "11:00–18:00", motif: "Arrosage interdit de 11 h à 18 h (alerte).", derogation: null,
                    type_zone: "AEP", zone_nom: "Rhône amont", arrete_url: null, releve_le: maintenant,
                    releve_du: base.date_calcul, priorite_secheresse: 4, priorite_libelle: "Gazons et autres" },
    };
    return route.fulfill({ json: { ...base, capteurs: [lecture] } });
  });
  await page.route(ROUTE_DIAGNOSTIC, (route) => route.fulfill({ json: {
    statut: "A surveiller", message: "Réserve en baisse : arrosage à prévoir.",
    explication: "Réserve à 43 % : il a manqué 26 mm depuis la dernière pluie (20 mm, il y a 7 jours) ; évapotranspiration de 3 mm/j.",
    dose_recommandee: { mm: 26, litres: 2600, minutes: 52 }, conseil_arrosage: "Pour remplir la réserve : 26 mm, soit 2 600 L (52 min au débit de l'arrosage).",
    mesures: tableauDeBordSimule(maintenant).capteurs[1],
  } }));
  await page.route(ROUTE_BILANS, (route) => route.fulfill({ json: bilansSimules(90) }));
  await page.route(ROUTE_PREVISION, (route) => route.fulfill({ json: previsionSimulee() }));
  await page.route(estRouteInterventionsEspace, (route) => route.fulfill({ json: [
    { id: 2, espace_id: 1, type: "arrosage", description: "Planifiée depuis le carnet de santé", volume_eau_l: 2600,
      statut: "planifiee", planifiee_le: null, realisee_le: null, cree_le: maintenant, cree_par: 1, arrosage_compte_mm: null },
    { id: 1, espace_id: 1, type: "arrosage", description: null, volume_eau_l: 1500, statut: "terminee", planifiee_le: null,
      realisee_le: "2026-09-20T07:00:00Z", cree_le: "2026-09-20T07:05:00Z", cree_par: 1, arrosage_compte_mm: 15,
      secheresse_niveau: "vigilance" },
  ] }));
}

/** Audit axe-core WCAG 2.1 A/AA : aucune violation « serious » ou « critical » tolérée. */
async function auditer(page, contexte) {
  const resultat = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
  const graves = resultat.violations.filter((v) => ["serious", "critical"].includes(v.impact));
  const detail = (n) => `${n.target.join(" ")} : ${(n.failureSummary ?? "").split("\n").pop().trim()}`;
  const resume = graves.map((v) => `${v.id} (${v.impact}) : ${v.help} — ${v.nodes.map(detail).join(" | ")}`);
  expect(resume, `Violations d'accessibilité sur ${contexte}`).toEqual([]);
}

for (const theme of ["clair", "sombre"]) {
  test.describe(`Accessibilité — thème ${theme}`, () => {
    test.beforeEach(async ({ page }) => {
      await page.addInitScript((t) => localStorage.setItem("greenguard:theme", t), theme);
    });

    test("pages publiques", async ({ page }) => {
      for (const chemin of ["/login", "/register", "/desabonnement?jeton=lien-falsifie", "/desabonnement"]) {
        await page.goto(chemin);
        await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
        await auditer(page, `${chemin} (${theme})`);
      }
    });

    test("pages de l'application", async ({ page }) => {
      await inscrireEtConnecter(page);
      const pages = [
        ["/dashboard", "Tableau de bord"],
        ["/espaces", "Espaces et zones"],
        ["/espaces/999999999", "Espace introuvable"],
        ["/catalogues", "Catalogue botanique"],
        ["/rapports", "Rapports"],
        ["/parametres", "Paramètres"],
        ["/alertes", "Centre d'alertes"],
      ];
      for (const [chemin, titre] of pages) {
        await page.goto(chemin);
        await expect(page.getByRole("heading", { level: 1, name: titre })).toBeVisible();
        await page.waitForLoadState("networkidle");
        await auditer(page, `${chemin} (${theme})`);
      }
    });

    test("centre d'alertes : groupes par zone, actions, résultat d'une action, désabonnement en erreur", async ({ page }) => {
      await inscrireEtConnecter(page);
      await page.route(estRouteListeNotifications, (route) => route.fulfill({ json: alertesSimulees() }));
      await page.route("**/notifications/2/reporter", (route) => route.fulfill({ json: { notification: alertesSimulees()[1], reportees: 1 } }));
      await page.goto("/alertes");
      await expect(page.getByRole("region", { name: /^Nord/ })).toBeVisible();
      await page.waitForLoadState("networkidle");
      await auditer(page, `centre d'alertes (${theme})`);

      await page.getByRole("button", { name: "Reporter 24 h : Mail Central" }).click();
      await expect(page.getByRole("status").filter({ hasText: "reportée de 24 h" })).toBeVisible();
      await auditer(page, `centre d'alertes après une action (${theme})`);
      await page.unrouteAll({ behavior: "ignoreErrors" });

      await page.goto("/desabonnement?jeton=lien-falsifie");
      await page.getByRole("button", { name: "Me désabonner du point du matin" }).click();
      await expect(page.getByRole("alert")).toBeVisible();
      await auditer(page, `désabonnement en erreur (${theme})`);
    });

    test("modales d'ajout et d'import d'espaces", async ({ page }) => {
      await inscrireEtConnecter(page);
      await page.goto("/espaces");
      await page.getByRole("button", { name: "Ajouter un espace" }).first().click();
      await expect(page.getByRole("dialog")).toBeVisible();
      await auditer(page, `modale d'ajout (${theme})`);
      await page.keyboard.press("Escape");

      // Assistant d'import : choix du fichier, puis aperçu (badges, erreurs et avertissements en couleur)
      await page.getByRole("button", { name: "Importer", exact: true }).click();
      const dialogue = page.getByRole("dialog", { name: "Importer des espaces" });
      await expect(dialogue).toBeVisible();
      await auditer(page, `import, choix du fichier (${theme})`);
      const csv = "nom;latitude;longitude;type_sol\nSquare A11y;45,76;4,83;tourbe\nSans position;;;\nSquare Net;45,75;4,84;Argileux\n";
      await dialogue.getByLabel("Fichier CSV").setInputFiles({ name: "a11y.csv", mimeType: "text/csv", buffer: Buffer.from(csv) });
      await dialogue.getByRole("button", { name: "Analyser le fichier" }).click();
      await expect(dialogue.getByRole("table", { name: "Lignes du fichier et leur contrôle" })).toBeVisible();
      await auditer(page, `import, aperçu (${theme})`);
    });

    test("tableau de bord : actualisation en échec et notifications", async ({ page }) => {
      await inscrireEtConnecter(page);
      await expect(page.getByText(/^Données mises à jour/)).toBeVisible();
      await page.route(ROUTE_TABLEAU_DE_BORD, (route) => route.abort("failed"));
      await page.getByRole("button", { name: "Actualiser les données du tableau de bord" }).click();
      await expect(page.getByRole("alert")).toContainText("Actualisation impossible");
      await page.getByRole("button", { name: /^Notifications/ }).click();
      await expect(page.getByRole("heading", { name: "Notifications" })).toBeVisible();
      await auditer(page, `tableau de bord en échec d'actualisation (${theme})`);
      await page.unrouteAll({ behavior: "ignoreErrors" });
    });

    test("tableau de bord avec espaces : heure de calcul des mesures, en retard, cartes d'actions", async ({ page }) => {
      await inscrireEtConnecter(page);
      // Mesures calculées il y a 3 h : signal « en retard » affiché, en plus des cartes d'espace
      const ilYa3h = new Date(Date.now() - 3 * 3600 * 1000).toISOString();
      await page.route(ROUTE_TABLEAU_DE_BORD, (route) => route.fulfill({ json: tableauDeBordSimule(ilYa3h) }));
      await page.goto("/dashboard");
      await expect(page.getByText(/^Mesures calculées .*\(en retard/)).toBeVisible();
      await expect(page.getByText(/^Mesure calculée .*\(il y a 3 h/).first()).toBeVisible();
      await expect(page.getByRole("heading", { name: "À faire aujourd'hui" })).toBeVisible();
      await expect(page.getByRole("region", { name: /^À arroser/ })).toBeVisible();
      await auditer(page, `tableau de bord avec espaces (${theme})`);
      await page.unrouteAll({ behavior: "ignoreErrors" });
    });

    test("tableau de bord orienté décision : à faire, sécheresse, indicateurs, accès rapide, modale d'arrosage", async ({ page }) => {
      await inscrireEtConnecter(page);
      await simulerTableauDeBordDecisions(page);
      await page.goto("/dashboard");
      await expect(page.getByRole("heading", { level: 2, name: "Sécheresse (VigiEau)" })).toBeVisible();
      await expect(page.getByRole("region", { name: /^Reportés : pluie attendue/ })).toBeVisible();
      await page.waitForLoadState("networkidle");
      await auditer(page, `tableau de bord orienté décision (${theme})`);

      await page.getByRole("button", { name: "Arroser : Square Voltaire" }).click();
      await expect(page.getByRole("dialog", { name: "Arroser « Square Voltaire »" })).toBeVisible();
      await auditer(page, `tableau de bord, modale d'arrosage (${theme})`);
      await page.unrouteAll({ behavior: "ignoreErrors" });
    });

    test("carnet de santé d'un espace : sections, tableau de données et info-bulle", async ({ page }) => {
      await inscrireEtConnecter(page);
      await creerEspace(page, "Square Audit E2E");
      await simulerCarnet(page);
      await page.getByRole("link", { name: "Square Audit E2E", exact: true }).click();
      await expect(page.getByRole("heading", { level: 1, name: "Square Audit E2E" })).toBeVisible();
      await expect(page.getByText(/Décision du jour : Arroser/)).toBeVisible();
      await expect(page.getByText(/^Réserve à 43 %/)).toBeVisible();
      await page.waitForLoadState("networkidle");
      await auditer(page, `carnet de santé (${theme})`);

      const figure = page.getByRole("figure", { name: "Réserve en eau sur 90 jours" });
      await figure.getByRole("button", { name: "Afficher le tableau de données" }).click();
      await figure.getByRole("group", { name: /^Réserve en eau sur 90 jours/ }).focus();
      await page.keyboard.press("End");
      await expect(figure.locator('[aria-live="polite"]')).toContainText("Réserve en eau");
      await auditer(page, `carnet de santé, tableau et info-bulle (${theme})`);

      await page.getByRole("button", { name: "Planifier l'arrosage" }).click();
      await expect(page.getByRole("dialog", { name: "Arroser « Square Audit E2E »" })).toBeVisible();
      await auditer(page, `carnet de santé, modale d'arrosage (${theme})`);
      await page.unrouteAll({ behavior: "ignoreErrors" });
    });

    test("le bouton Actualiser garde le focus pendant et après une actualisation", async ({ page }) => {
      await inscrireEtConnecter(page);
      await expect(page.getByText(/^Données mises à jour/)).toBeVisible();
      // Réponse retardée : l'état « en cours » dure assez longtemps pour être observé
      await page.route(ROUTE_TABLEAU_DE_BORD, async (route) => {
        await new Promise((resoudre) => setTimeout(resoudre, 800));
        await route.continue();
      });
      const bouton = page.getByRole("button", { name: "Actualiser les données du tableau de bord" });
      await bouton.focus();
      await page.keyboard.press("Enter");
      await expect(page.getByText("Actualisation…")).toBeVisible();
      await expect(bouton).toHaveAttribute("aria-busy", "true");
      await expect(bouton).toBeFocused();
      await expect(page.getByText("Actualisation…")).toBeHidden();
      await expect(bouton).toHaveAttribute("aria-busy", "false");
      await expect(bouton).toBeFocused();
      await page.unrouteAll({ behavior: "ignoreErrors" });
    });
  });
}
