import { expect, test } from "@playwright/test";
import { pageAccueil } from "../src/lib/accueil.js";
import { inscrireEtConnecter, MOT_DE_PASSE, ouvrirMenuSiBesoin, simulerRole, simulerTableauDeBordDecisions } from "./outils";

/** Accueil attendu d'un rôle : tableau de bord tant que sa page (bulletin, ma tournée) n'est pas livrée. */
const accueilDe = (role, permissions) => new RegExp(`${pageAccueil({ role, permissions })}$`);

test.describe("Tableau de bord orienté décision", () => {
  test.afterEach(async ({ page }) => {
    await page.unrouteAll({ behavior: "ignoreErrors" });
  });

  test("gestionnaire : « À faire aujourd'hui », synthèse sécheresse, indicateurs, accès rapide", async ({ page }) => {
    await inscrireEtConnecter(page);
    await simulerTableauDeBordDecisions(page);
    await page.goto("/dashboard");

    await expect(page.getByRole("heading", { level: 1, name: "Tableau de bord" })).toBeVisible();
    for (const titre of ["À faire aujourd'hui", "Sécheresse (VigiEau)", "Accès rapide", "Indicateurs clés", "État des espaces"]) {
      await expect(page.getByRole("heading", { level: 2, name: titre })).toBeVisible();
    }

    const aArroser = page.getByRole("region", { name: /^À arroser/ });
    await expect(aArroser.getByRole("link", { name: "Square Voltaire" })).toBeVisible();
    await expect(aArroser.getByText(/^Au plus tard aujourd'hui/)).toBeVisible();
    await expect(aArroser.getByText("Dose : 26 mm, soit 2 600 L (52 min au débit de l'arrosage)")).toBeVisible();
    await expect(aArroser.getByText("Arroser hors 11 h–18 h (arrêté sécheresse).")).toBeVisible();

    await expect(page.getByRole("region", { name: /^Besoin d'eau, arrosage interdit/ }).getByText(/arrosage interdit \(crise/)).toBeVisible();
    await expect(page.getByRole("region", { name: /^Reportés : pluie attendue/ }).getByText(/^Reporter l'arrosage : pluie de 12 mm/)).toBeVisible();
    // « À surveiller » : passage en Critique prévu (Mail Central), et réserve entamée sans bascule prévue
    // (Square des Lilas, statut « A surveiller », décision « rien ») : aucun espace compté à surveiller n'est omis
    const aSurveiller = page.getByRole("region", { name: /^À surveiller/ });
    await expect(aSurveiller.getByRole("link", { name: "Mail Central" })).toBeVisible();
    await expect(aSurveiller.getByRole("listitem").filter({ hasText: "Square des Lilas" })
      .getByText(/aucun passage en Critique n'est prévu sur les 7 prochains jours/)).toBeVisible();
    await expect(aSurveiller.getByRole("button", { name: "Diagnostic : Square des Lilas" })).toBeVisible();
    // Un espace sans besoin n'apparaît dans aucun groupe ; un espace sans bilan est signalé, sans chiffre inventé
    await expect(page.getByRole("region", { name: /^À arroser/ }).getByText("Parc des Tilleuls")).toHaveCount(0);
    await expect(page.getByText("1 espace sans bilan pour l'instant : premier calcul au prochain passage horaire.")).toBeVisible();

    const secheresse = page.getByRole("region", { name: "Sécheresse (VigiEau)" });
    await expect(secheresse.getByText("1 espace interdit d'arrosage toute la journée.")).toBeVisible();
    await expect(secheresse.getByRole("list", { name: "Espaces par niveau VigiEau" }).getByRole("listitem")).toHaveCount(4);

    // Indicateurs : intitulé lu avant la valeur (liste de définitions)
    const indicateurs = page.getByRole("region", { name: "Indicateurs clés" });
    await expect(indicateurs.getByRole("term").first()).toHaveText("Espaces critiques");
    await expect(indicateurs.getByRole("definition").first()).toHaveText("2");

    const acces = page.getByRole("navigation", { name: "Accès rapide" });
    await expect(acces.getByRole("link", { name: /^Espaces et zones/ })).toBeVisible();
    // Aucune mesure simulée (CO₂, humidité) parmi les indicateurs
    await expect(page.getByText(/ppm/)).toHaveCount(0);

    // Arroser depuis « À faire aujourd'hui » : volume pré-rempli avec la dose projetée à la date limite
    await page.getByRole("button", { name: "Arroser : Square Voltaire" }).click();
    const dialogue = page.getByRole("dialog", { name: "Arroser « Square Voltaire »" });
    await expect(dialogue).toBeVisible();
    await expect(dialogue.getByLabel("Volume d'eau (litres)")).toHaveValue("2600");
    await page.keyboard.press("Escape");
    await expect(dialogue).toBeHidden();
  });

  test("au clavier, l'espace arrosé quitte « À arroser » : le focus reste dans la page", async ({ page }) => {
    await inscrireEtConnecter(page);
    let arrose = false;
    await simulerTableauDeBordDecisions(page, { arrose: () => arrose });
    await page.route((url) => url.pathname.endsWith("/interventions/"), (route) => {
      if (route.request().method() !== "POST") return route.fallback();
      arrose = true;
      return route.fulfill({ status: 201, json: {
        id: 999, espace_id: 2, type: "arrosage", statut: "terminee", volume_eau_l: 2600, arrosage_compte_mm: 26,
        secheresse_derogation: null, avertissement_secheresse: null,
      } });
    });
    await page.goto("/dashboard");

    const bouton = page.getByRole("button", { name: "Arroser : Square Voltaire" });
    await bouton.focus();
    await page.keyboard.press("Enter");
    const dialogue = page.getByRole("dialog", { name: "Arroser « Square Voltaire »" });
    await expect(dialogue).toBeVisible();
    await dialogue.getByRole("checkbox", { name: /Arrosage déjà effectué/ }).check();
    await dialogue.getByRole("button", { name: "Enregistrer l'arrosage" }).press("Enter");

    await expect(dialogue).toBeHidden();
    await expect(page.getByText(/^Arrosage de Square Voltaire enregistré : 26 mm comptés dans le bilan/)).toBeVisible();
    // Le bouton a disparu avec le groupe : le focus est sur le titre de la section, pas perdu sur <body>
    await expect(page.getByRole("region", { name: /^À arroser/ })).toHaveCount(0);
    await expect(page.getByRole("heading", { level: 2, name: "À faire aujourd'hui" })).toBeFocused();
  });

  test("Ombrager : le bouton garde son nom et le focus pendant l'envoi", async ({ page }) => {
    await inscrireEtConnecter(page);
    await simulerTableauDeBordDecisions(page);
    let liberer;
    const attente = new Promise((resolve) => {
      liberer = resolve;
    });
    await page.route((url) => url.pathname.endsWith("/interventions/"), async (route) => {
      if (route.request().method() !== "POST") return route.fallback();
      await attente;
      return route.fulfill({ status: 201, json: { id: 998, espace_id: 2, type: "ombrage", statut: "planifiee" } });
    });
    await page.goto("/dashboard");

    const bouton = page.getByRole("button", { name: "Ombrager : Square Voltaire" });
    await bouton.focus();
    await page.keyboard.press("Enter");
    await expect(bouton).toHaveAttribute("aria-busy", "true");
    await expect(bouton).toHaveText("Ombrager");
    await expect(bouton).toBeFocused();
    liberer();
    await expect(page.getByText("Intervention « Ombrager » planifiée pour Square Voltaire.")).toBeVisible();
    await expect(bouton).not.toHaveAttribute("aria-busy", "true");
    await expect(bouton).toBeFocused();
  });

  test("compte neuf : premiers pas au lieu de sections vides, premier espace créé sur place", async ({ page }) => {
    await inscrireEtConnecter(page);
    const premiersPas = page.getByRole("region", { name: /Bienvenue sur GreenGuard/ });
    await expect(premiersPas).toBeVisible();
    await expect(premiersPas.getByRole("progressbar", { name: "Premiers pas" })).toHaveAttribute("aria-valuenow", "0");
    for (const titre of ["À faire aujourd'hui", "Sécheresse (VigiEau)", "Indicateurs clés", "État des espaces"]) {
      await expect(page.getByRole("heading", { name: titre })).toHaveCount(0);
    }
    await expect(page.getByText("Pas encore de bilan hydrique")).toHaveCount(0);

    await premiersPas.getByRole("button", { name: "Ajouter un espace" }).click();
    const dialogue = page.getByRole("dialog", { name: "Nouvel espace vert" });
    await dialogue.getByLabel(/Nom de l'espace/).fill("Premier square");
    await dialogue.getByLabel(/Latitude/).fill("45.7640");
    await dialogue.getByLabel(/Longitude/).fill("4.8357");
    await dialogue.getByRole("button", { name: "Créer maintenant" }).click();
    await expect(premiersPas).toBeHidden();
    await expect(page.getByRole("heading", { level: 2, name: "À faire aujourd'hui" })).toBeVisible();
  });

  test("synthèse sécheresse indisponible : message honnête, le reste du tableau de bord est servi", async ({ page }) => {
    await inscrireEtConnecter(page);
    await simulerTableauDeBordDecisions(page);
    await page.unroute("**/secheresse/etat");
    await page.route("**/secheresse/etat", (route) => route.fulfill({ status: 500, json: { detail: "Erreur simulée." } }));
    await page.goto("/dashboard");
    await expect(page.getByText("Niveaux sécheresse indisponibles pour le moment : nouvelle tentative automatique.")).toBeVisible();
    await expect(page.getByRole("region", { name: /^À arroser/ })).toBeVisible();
  });

  test("compte neuf et synthèse sécheresse en échec : pas de bloc sécheresse sans objet", async ({ page }) => {
    await page.route("**/secheresse/etat", (route) => route.fulfill({ status: 500, json: { detail: "Erreur simulée." } }));
    await inscrireEtConnecter(page);
    await expect(page.getByRole("region", { name: /Bienvenue sur GreenGuard/ })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Sécheresse (VigiEau)" })).toHaveCount(0);
  });

  test("page introuvable : retour à l'accueil du rôle", async ({ page }) => {
    await inscrireEtConnecter(page);
    await page.goto("/adresse-inconnue");
    await expect(page.getByRole("heading", { level: 1, name: "Page introuvable" })).toBeVisible();
    await page.getByRole("link", { name: "Retour à l'accueil" }).click();
    await expect(page).toHaveURL(accueilDe("admin", []));
  });

  test("lecteur : accueil de son rôle après connexion, décisions visibles sans action terrain", async ({ page }) => {
    await simulerRole(page, "lecteur");
    await inscrireEtConnecter(page, "Élu E2E", { attendu: accueilDe("lecteur", []) });
    await page.goto("/");
    await expect(page).toHaveURL(accueilDe("lecteur", []));

    await simulerTableauDeBordDecisions(page);
    await page.goto("/dashboard");
    await expect(page.getByRole("region", { name: /^À arroser/ }).getByRole("link", { name: "Square Voltaire" })).toBeVisible();
    await expect(page.getByRole("button", { name: /^(Arroser|Ombrager|Diagnostic) : / })).toHaveCount(0);
  });

  test("technicien : accueil de son rôle après connexion", async ({ page }) => {
    await simulerRole(page, "technicien");
    await inscrireEtConnecter(page, "Agent E2E", { attendu: accueilDe("technicien", ["interventions"]) });
    await page.goto("/");
    await expect(page).toHaveURL(accueilDe("technicien", ["interventions"]));
  });

  test("la page demandée avant la connexion reste prioritaire sur l'accueil du rôle", async ({ page }) => {
    const email = await inscrireEtConnecter(page);
    await ouvrirMenuSiBesoin(page);
    await page.getByRole("button", { name: "Se déconnecter" }).click();
    await expect(page).toHaveURL(/\/login$/);
    await page.goto("/rapports");
    await expect(page).toHaveURL(/\/login$/);
    await page.getByLabel("Adresse e-mail").fill(email);
    await page.getByRole("textbox", { name: "Mot de passe", exact: true }).fill(MOT_DE_PASSE);
    await page.getByRole("button", { name: "Se connecter" }).click();
    await expect(page).toHaveURL(/\/rapports$/);
  });
});
