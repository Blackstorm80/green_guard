import { expect, test } from "@playwright/test";
import { creerEspace, inscrireEtConnecter, MOT_DE_PASSE, ouvrirMenuSiBesoin } from "./outils";

test.describe("Parcours critiques", () => {
  test("une route protégée renvoie vers la connexion", async ({ page }) => {
    await page.goto("/rapports");
    await expect(page).toHaveURL(/\/login$/);
    await expect(page).toHaveTitle("Connexion · GreenGuard");
  });

  test("identifiants incorrects : message d'erreur sans connexion", async ({ page }) => {
    await page.goto("/login");
    await page.getByLabel("Adresse e-mail").fill("inconnu@example.com");
    await page.getByRole("textbox", { name: "Mot de passe", exact: true }).fill(MOT_DE_PASSE);
    await page.getByRole("button", { name: "Se connecter" }).click();
    await expect(page.getByRole("alert")).toContainText("incorrect");
    await expect(page).toHaveURL(/\/login$/);
  });

  test("inscription, tableau de bord vide, déconnexion", async ({ page, context }) => {
    await inscrireEtConnecter(page);
    await expect(page.getByRole("heading", { level: 1, name: "Tableau de bord" })).toBeVisible();
    // Organisation sans espace : premiers pas à la place des indicateurs, vides de sens à zéro espace
    await expect(page.getByRole("region", { name: /Bienvenue sur GreenGuard/ })).toBeVisible();

    // La session vit dans un cookie httpOnly : rien n'est lisible côté JavaScript
    expect(await page.evaluate(() => document.cookie)).toBe("");
    const cookies = await context.cookies();
    expect(cookies.find((c) => c.name === "gg_session")?.httpOnly).toBe(true);

    await ouvrirMenuSiBesoin(page);
    await page.getByRole("button", { name: "Se déconnecter" }).click();
    await expect(page).toHaveURL(/\/login$/);
    await page.goto("/dashboard");
    await expect(page).toHaveURL(/\/login$/);
  });

  test("créer, modifier, archiver, restaurer puis supprimer un espace vert", async ({ page }) => {
    await inscrireEtConnecter(page);
    await page.goto("/espaces");
    await page.getByRole("button", { name: "Ajouter un espace" }).first().click();

    const dialogue = page.getByRole("dialog", { name: "Nouvel espace vert" });
    await expect(dialogue).toBeVisible();
    await expect(dialogue.getByLabel(/Nom de l'espace/)).toBeFocused();
    await dialogue.getByLabel(/Nom de l'espace/).fill("Parc E2E");
    await dialogue.getByLabel("Ville ou commune").fill("Lyon");
    await dialogue.getByLabel(/Latitude/).fill("45.7640");
    await dialogue.getByLabel(/Longitude/).fill("4.8357");
    // Deuxième étape (le terrain) : la saisie de la première est conservée
    await dialogue.getByRole("button", { name: "Continuer" }).click();
    await expect(dialogue.getByRole("listitem").filter({ hasText: "Le terrain" })).toHaveAttribute("aria-current", "step");
    await dialogue.getByLabel("Public sensible à la chaleur").selectOption("ecole");
    await dialogue.getByRole("button", { name: "Retour" }).click();
    await expect(dialogue.getByLabel(/Nom de l'espace/)).toHaveValue("Parc E2E");
    await dialogue.getByRole("button", { name: "Continuer" }).click();
    await dialogue.getByRole("button", { name: "Créer l'espace" }).click();
    await expect(dialogue).toBeHidden();

    const carte = page.getByRole("button", { name: "Modifier Parc E2E" });
    await expect(carte).toBeVisible();
    await carte.click();
    const edition = page.getByRole("dialog", { name: "Modifier « Parc E2E »" });
    await expect(edition.getByLabel("Public sensible à la chaleur")).toHaveValue("ecole");
    await edition.getByLabel(/^Nom/).fill("Parc E2E renommé");
    await edition.getByRole("button", { name: "Enregistrer", exact: true }).click();
    await expect(page.getByRole("button", { name: "Modifier Parc E2E renommé" })).toBeVisible();

    await page.getByRole("button", { name: "Modifier Parc E2E renommé" }).click();
    const archivage = page.getByRole("dialog");
    await archivage.getByRole("button", { name: "Archiver l'espace" }).click();
    await archivage.getByRole("button", { name: "Oui, archiver" }).click();
    await expect(page.getByText("Aucun espace vert pour le moment")).toBeVisible();

    // L'administrateur retrouve l'espace dans les archives et le restaure
    await page.getByRole("button", { name: "Archives" }).click();
    const archives = page.getByRole("region", { name: "Espaces archivés" });
    await archives.getByRole("button", { name: "Restaurer Parc E2E renommé" }).click();
    await expect(page.getByRole("button", { name: "Modifier Parc E2E renommé" })).toBeVisible();
    await expect(archives.getByText("Aucun espace archivé.")).toBeVisible();

    // Archivé de nouveau puis supprimé définitivement, confirmation par le nom exact
    await page.getByRole("button", { name: "Modifier Parc E2E renommé" }).click();
    await page.getByRole("dialog").getByRole("button", { name: "Archiver l'espace" }).click();
    await page.getByRole("dialog").getByRole("button", { name: "Oui, archiver" }).click();
    await archives.getByRole("button", { name: "Supprimer définitivement Parc E2E renommé" }).click();
    await archives.getByLabel(/Recopiez/).fill("Parc E2E renommé");
    await archives.getByRole("button", { name: "Supprimer définitivement", exact: true }).click();
    await expect(archives.getByText("Aucun espace archivé.")).toBeVisible();
  });

  test("importer des espaces depuis un tableur : aperçu, validation, bilan", async ({ page }) => {
    await inscrireEtConnecter(page);
    await page.goto("/espaces");
    await page.getByRole("button", { name: "Importer", exact: true }).click();
    const dialogue = page.getByRole("dialog", { name: "Importer des espaces" });
    await expect(dialogue).toBeVisible();

    // Coordonnées dans le fichier (format Excel français) : aucun appel au géocodage de l'IGN
    const csv = "Nom;Commune;Latitude;Longitude;Surface (m²);Type de sol\n"
      + "Parc Import E2E;Lyon;45,7640;4,8357;1 200;Limoneux\n"
      + "Square Import E2E;Lyon;45,7590;4,8420;;\n"
      + "Jardin sans position;;;;;\n";
    await dialogue.getByLabel("Fichier CSV").setInputFiles({ name: "patrimoine.csv", mimeType: "text/csv", buffer: Buffer.from(csv) });
    await dialogue.getByRole("button", { name: "Analyser le fichier" }).click();

    // Aperçu : rien n'est encore créé, chaque ligne est contrôlée
    await expect(dialogue.getByRole("heading", { name: /^3 lignes lues : 2 prêtes à importer ; 1 avec erreur/ })).toBeFocused();
    await expect(dialogue.getByRole("listitem").filter({ hasText: "L'aperçu" })).toHaveAttribute("aria-current", "step");
    const tableau = dialogue.getByRole("table", { name: "Lignes du fichier et leur contrôle" });
    await expect(tableau.getByRole("row")).toHaveCount(4);
    await dialogue.getByRole("button", { name: /^Avec erreur/ }).click();
    await expect(tableau.getByRole("row")).toHaveCount(2);
    await expect(tableau).toContainText("Position manquante");

    await dialogue.getByRole("button", { name: "Importer 2 espaces" }).click();
    await expect(dialogue.getByRole("status").filter({ hasText: "2 espaces créés" })).toBeVisible();
    await expect(dialogue.getByRole("link", { name: "Parc Import E2E" })).toBeVisible();
    await expect(dialogue.getByRole("table", { name: "Lignes non importées et leur contrôle" })).toContainText("Jardin sans position");
    await dialogue.getByRole("button", { name: "Terminer" }).click();
    await expect(dialogue).toBeHidden();
    await expect(page.getByRole("button", { name: "Modifier Parc Import E2E" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Modifier Square Import E2E" })).toBeVisible();
  });

  test("carnet de santé : ouvrir la fiche d'un espace qui vient d'être créé", async ({ page }) => {
    await inscrireEtConnecter(page);
    await creerEspace(page, "Parc Carnet E2E");
    await page.getByRole("link", { name: "Parc Carnet E2E", exact: true }).click();

    await expect(page).toHaveURL(/\/espaces\/\d+$/);
    await expect(page.getByRole("heading", { level: 1, name: "Parc Carnet E2E" })).toBeVisible();
    await expect(page).toHaveTitle("Parc Carnet E2E : carnet de santé · GreenGuard");
    if (test.info().project.name === "bureau") {
      // Fil d'Ariane avec le nom réel (sur mobile, seul le parent direct est affiché)
      await expect(page.getByRole("navigation", { name: "Fil d'Ariane" }).locator('[aria-current="page"]'))
        .toHaveText("Parc Carnet E2E");
    }
    for (const section of ["Pourquoi ce statut ?", "Réserve en eau sur 90 jours", "Prévision à 7 jours",
      "Termes du bilan", "Interventions récentes", "Informations agronomiques"]) {
      await expect(page.getByRole("heading", { name: section, exact: true })).toBeVisible();
    }
    // Espace neuf (aucun passage du worker) : états vides honnêtes, aucune valeur inventée
    await expect(page.getByText(/^Aucun bilan hydrique pour l'instant : le premier/)).toBeVisible();
    await expect(page.getByText(/^Prévision indisponible/)).toBeVisible();
    await expect(page.getByText("Aucune intervention enregistrée sur cet espace.")).toBeVisible();
    // Le compte inscrit administre son organisation : il peut planifier un arrosage et modifier l'espace
    await page.getByRole("button", { name: "Planifier l'arrosage" }).click();
    const dialogue = page.getByRole("dialog", { name: "Arroser « Parc Carnet E2E »" });
    await expect(dialogue).toBeVisible();
    await dialogue.getByRole("button", { name: "Enregistrer l'arrosage" }).click();
    // Premier arrosage du jour : le serveur relève d'abord le niveau VigiEau réel de l'espace (10 s au plus).
    // Sous arrêté de crise, le refus (409) est affiché dans la modale : les deux issues sont légitimes.
    const refus = dialogue.getByRole("alert");
    await expect(page.getByText("Arrosage planifié.").or(refus)).toBeVisible({ timeout: 20_000 });
    if (await refus.isVisible()) {
      await expect(refus).toContainText("Arrosage refusé (arrêté sécheresse)");
      await dialogue.getByRole("button", { name: "Annuler" }).click();
    } else {
      await expect(page.getByRole("button", { name: /^Terminer : Arrosage / })).toBeVisible();
    }

    await page.getByRole("button", { name: "Modifier l'espace" }).click();
    const edition = page.getByRole("dialog", { name: "Modifier « Parc Carnet E2E »" });
    await edition.getByLabel(/^Nom/).fill("Parc Carnet renommé");
    await edition.getByRole("button", { name: "Enregistrer", exact: true }).click();
    await expect(page.getByRole("heading", { level: 1, name: "Parc Carnet renommé" })).toBeVisible();
  });

  test("la modale se ferme avec Échap et rend le focus", async ({ page }) => {
    await inscrireEtConnecter(page);
    await page.goto("/espaces");
    const ouvrir = page.getByRole("button", { name: "Ajouter un espace" }).first();
    await ouvrir.click();
    await expect(page.getByRole("dialog")).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(page.getByRole("dialog")).toBeHidden();
    await expect(ouvrir).toBeFocused();
  });

  test("le choix du thème est conservé après rechargement", async ({ page }) => {
    await inscrireEtConnecter(page);
    await page.goto("/parametres");
    await page.getByText("Sombre", { exact: true }).click();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
    await page.reload();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
    await page.getByText("Clair", { exact: true }).click();
    await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
  });

  test("page inconnue : 404 dans l'application", async ({ page }) => {
    await inscrireEtConnecter(page);
    await page.goto("/cette-page-n-existe-pas");
    await expect(page.getByRole("heading", { name: "Page introuvable" })).toBeVisible();
  });
});
