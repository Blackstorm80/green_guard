import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";
import { inscrireEtConnecter, ROUTE_TABLEAU_DE_BORD, tableauDeBordSimule } from "./outils";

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
      for (const chemin of ["/login", "/register"]) {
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
        ["/catalogues", "Catalogue botanique"],
        ["/rapports", "Rapports"],
        ["/parametres", "Paramètres"],
      ];
      for (const [chemin, titre] of pages) {
        await page.goto(chemin);
        await expect(page.getByRole("heading", { level: 1, name: titre })).toBeVisible();
        await page.waitForLoadState("networkidle");
        await auditer(page, `${chemin} (${theme})`);
      }
    });

    test("modale d'ajout d'espace", async ({ page }) => {
      await inscrireEtConnecter(page);
      await page.goto("/espaces");
      await page.getByRole("button", { name: "Ajouter un espace" }).first().click();
      await expect(page.getByRole("dialog")).toBeVisible();
      await auditer(page, `modale d'ajout (${theme})`);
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
      await expect(page.getByRole("heading", { name: "Interventions requises" })).toBeVisible();
      await auditer(page, `tableau de bord avec espaces (${theme})`);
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
