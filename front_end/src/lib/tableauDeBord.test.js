// Tests unitaires du tableau de bord et de l'accueil par rôle (Node, sans dépendance : npm run test:unitaires).
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  echeanceLisible, ecartJours, niveauxPresents, nombreEspaces, repartirAFaire, reserveMoyenne, trierParGravite,
} from "./tableauDeBord.js";
import { ACCUEIL_PAR_ROLE, accesRapides, destinationApresConnexion, pageAccueil, PAGES } from "./accueil.js";

const lecture = (id, nom, statut, extra = {}) => ({ espace_id: id, nom, statut, reserve_percent: 50, ...extra });
const JOUR = "2026-07-14";

describe("echeanceLisible", () => {
  it("aujourd'hui, demain, puis le jour en toutes lettres", () => {
    assert.equal(echeanceLisible("2026-07-14", JOUR), "aujourd'hui");
    assert.equal(echeanceLisible("2026-07-15", JOUR), "demain");
    assert.equal(echeanceLisible("2026-07-17", JOUR), "le vendredi 17 juillet");
  });

  it("échéance dépassée : aujourd'hui ; valeur absente : texte vide", () => {
    assert.equal(echeanceLisible("2026-07-12", JOUR), "aujourd'hui");
    assert.equal(echeanceLisible(null, JOUR), "");
    assert.equal(ecartJours("2026-07-14", undefined), null);
  });

  it("année précisée quand l'échéance passe à l'année suivante", () => {
    assert.equal(echeanceLisible("2027-01-02", "2026-12-30"), "le samedi 2 janvier 2027");
  });
});

describe("repartirAFaire", () => {
  it("classe selon la décision de la prévision", () => {
    const groupes = repartirAFaire([
      lecture(1, "Arroser B", "A surveiller", { decision: { code: "arroser", texte: "…", date_limite: "2026-07-15",
        dose_recommandee: { mm: 20, litres: 2000, minutes: null }, plage_interdite: "11:00–18:00" },
        dose_recommandee: { mm: 12, litres: 1200, minutes: null } }),
      lecture(2, "Arroser A", "Critique", { decision: { code: "arroser", texte: "…", date_limite: "2026-07-14" } }),
      lecture(3, "Pluie", "A surveiller", { decision: { code: "reporter", texte: "Reporter…", jour_pluie: "2026-07-15" } }),
      lecture(4, "Plus tard", "Optimal", { decision: { code: "surveiller", texte: "…" }, date_bascule: "2026-07-18" }),
      lecture(5, "Crise", "Critique", { decision: { code: "interdit", texte: "Arrosage interdit (crise)." } }),
      lecture(6, "Tranquille", "Optimal", { decision: { code: "rien", texte: "Aucun besoin" } }),
    ], JOUR);
    assert.deepEqual(groupes.aArroser.map((e) => e.lecture.nom), ["Arroser A", "Arroser B"]);
    // Dose projetée à la date limite (décision), préférée à celle du dernier bilan ; plage sécheresse conservée
    assert.deepEqual(groupes.aArroser[1].dose, { mm: 20, litres: 2000, minutes: null });
    assert.equal(groupes.aArroser[1].plage, "11:00–18:00");
    assert.equal(groupes.aArroser[1].echeance, "2026-07-15");
    assert.deepEqual(groupes.reportes.map((e) => [e.lecture.nom, e.echeance]), [["Pluie", "2026-07-15"]]);
    assert.deepEqual(groupes.aSurveiller.map((e) => [e.lecture.nom, e.echeance]), [["Plus tard", "2026-07-18"]]);
    assert.deepEqual(groupes.interdits.map((e) => [e.lecture.nom, e.motif]), [["Crise", "Arrosage interdit (crise)."]]);
    assert.equal(groupes.sansPrevision.length, 0);
  });

  it("sans prévision : un espace critique reste à arroser aujourd'hui, jamais classé « rien à faire »", () => {
    const groupes = repartirAFaire([
      lecture(1, "Critique", "Critique", { dose_recommandee: { mm: 30, litres: null, minutes: null } }),
      lecture(2, "Critique interdit", "Critique", { secheresse: { interdit_toute_la_journee: true, motif: "Crise." } }),
      lecture(3, "Surveiller", "A surveiller"),
      lecture(4, "Optimal", "Optimal"),
      lecture(5, "Neuf", "Sans donnée"),
    ], JOUR);
    assert.deepEqual(groupes.aArroser.map((e) => [e.lecture.nom, e.echeance, e.sansPrevision]), [["Critique", JOUR, true]]);
    assert.deepEqual(groupes.aArroser[0].dose, { mm: 30, litres: null, minutes: null });
    assert.deepEqual(groupes.interdits.map((e) => [e.lecture.nom, e.motif]), [["Critique interdit", "Crise."]]);
    assert.deepEqual(groupes.aSurveiller.map((e) => e.lecture.nom), ["Surveiller"]);
    assert.equal(groupes.sansPrevision.length, 4);
    assert.deepEqual(groupes.sansDonnee.map((e) => e.lecture.nom), ["Neuf"]);
  });

  it("décision « rien » : un espace au statut « A surveiller » reste à surveiller, sans date de bascule", () => {
    const rien = { code: "rien", texte: "Aucun besoin d'arrosage prévu sur 7 jours." };
    const groupes = repartirAFaire([
      lecture(1, "Entamé B", "A surveiller", { decision: rien }),
      lecture(2, "Entamé A", "A surveiller", { decision: rien, reserve_percent: 30 }),
      lecture(3, "Tranquille", "Optimal", { decision: rien }),
      lecture(4, "Bascule", "Optimal", { decision: { code: "surveiller", texte: "…" }, date_bascule: "2026-07-18" }),
    ], JOUR);
    // Chaque espace compté « à surveiller » par le statut figure dans le groupe ; date de bascule d'abord
    assert.deepEqual(groupes.aSurveiller.map((e) => [e.lecture.nom, e.echeance, Boolean(e.sansBascule)]),
      [["Bascule", "2026-07-18", false], ["Entamé A", null, true], ["Entamé B", null, true]]);
    assert.equal(groupes.aArroser.length + groupes.interdits.length + groupes.reportes.length, 0);
  });

  it("un espace Critique n'est jamais classé « rien à faire », même avec la décision « rien »", () => {
    const groupes = repartirAFaire([
      lecture(1, "Critique", "Critique", { decision: { code: "rien", texte: "…" }, dose_recommandee: { mm: 10, litres: 500, minutes: null } }),
    ], JOUR);
    assert.deepEqual(groupes.aArroser.map((e) => [e.lecture.nom, e.echeance, e.dose.mm]), [["Critique", JOUR, 10]]);
  });

  it("plage interdite : celle de la décision, à défaut celle du niveau sécheresse de l'espace", () => {
    const alerte = { niveau: "alerte", interdit_toute_la_journee: false, plage_interdite: "11:00–18:00", motif: "…" };
    const groupes = repartirAFaire([
      lecture(1, "Sans prévision", "Critique", { secheresse: alerte }),
      lecture(2, "Avec prévision", "Critique", { secheresse: alerte, decision: { code: "arroser", texte: "…", date_limite: JOUR } }),
      lecture(3, "Sans restriction", "Critique", { decision: { code: "arroser", texte: "…", date_limite: JOUR } }),
    ], JOUR);
    assert.deepEqual(groupes.aArroser.map((e) => [e.lecture.nom, e.plage]),
      [["Avec prévision", "11:00–18:00"], ["Sans prévision", "11:00–18:00"], ["Sans restriction", null]]);
  });

  it("à échéance égale, la réserve la plus basse d'abord", () => {
    const arroser = (id, nom, reserve) => lecture(id, nom, "A surveiller", {
      reserve_percent: reserve, decision: { code: "arroser", texte: "…", date_limite: JOUR } });
    const groupes = repartirAFaire([arroser(1, "Haute", 40), arroser(2, "Basse", 20)], JOUR);
    assert.deepEqual(groupes.aArroser.map((e) => e.lecture.nom), ["Basse", "Haute"]);
  });

  it("aucune lecture : groupes vides", () => {
    const groupes = repartirAFaire(undefined, JOUR);
    assert.ok(Object.values(groupes).every((g) => g.length === 0));
  });
});

describe("indicateurs", () => {
  it("tri par gravité puis par nom", () => {
    const tries = trierParGravite([lecture(1, "B", "Optimal"), lecture(2, "Z", "Sans donnée"), lecture(3, "A", "Critique"),
      lecture(4, "A", "Optimal")]);
    assert.deepEqual(tries.map((l) => l.espace_id), [3, 4, 1, 2]);
  });

  it("réserve moyenne des seuls espaces qui la donnent", () => {
    assert.equal(reserveMoyenne([{ reserve_percent: 40 }, { reserve_percent: 60 }, { reserve_percent: null }]), 50);
    assert.equal(reserveMoyenne([{ reserve_percent: null }]), null);
  });

  it("niveaux VigiEau présents, du plus sévère au plus léger", () => {
    assert.deepEqual(niveauxPresents({ aucune: 2, crise: 1, alerte: 0, inconnu: 1 }),
      [{ niveau: "crise", nombre: 1 }, { niveau: "aucune", nombre: 2 }, { niveau: "inconnu", nombre: 1 }]);
    assert.deepEqual(niveauxPresents(undefined), []);
  });

  it("accord de « espace »", () => {
    assert.equal(nombreEspaces(1), "1 espace");
    assert.equal(nombreEspaces(3), "3 espaces");
  });
});

describe("accueil selon le rôle", () => {
  const toutesDisponibles = Object.fromEntries(Object.entries(PAGES).map(([cle, p]) => [cle, { ...p, disponible: true }]));
  const technicien = { role: "technicien", permissions: ["interventions"] };

  it("chaque rôle a sa page : bulletin pour le lecteur, tournée pour le technicien, tableau de bord sinon", () => {
    assert.equal(pageAccueil({ role: "lecteur", permissions: [] }, toutesDisponibles), "/bulletin");
    assert.equal(pageAccueil(technicien, toutesDisponibles), "/tournee");
    assert.equal(pageAccueil({ role: "gestionnaire", permissions: ["interventions", "gestion"] }, toutesDisponibles), "/dashboard");
    assert.equal(pageAccueil({ role: "admin" }, toutesDisponibles), "/dashboard");
    assert.deepEqual(Object.keys(ACCUEIL_PAR_ROLE).sort(), ["admin", "gestionnaire", "lecteur", "technicien"]);
  });

  it("page pas encore livrée ou rôle inconnu : tableau de bord", () => {
    assert.equal(pageAccueil({ role: "lecteur" }, { ...toutesDisponibles, bulletin: { ...PAGES.bulletin, disponible: false } }), "/dashboard");
    assert.equal(pageAccueil({ role: "inconnu" }, toutesDisponibles), "/dashboard");
    assert.equal(pageAccueil(null, toutesDisponibles), "/dashboard");
    // Tournée sans le droit d'intervenir (permissions incohérentes) : jamais une page refusée par le serveur
    assert.equal(pageAccueil({ role: "technicien", permissions: [] }, toutesDisponibles), "/dashboard");
  });

  it("après connexion : la page demandée si elle est interne, sinon l'accueil du rôle", () => {
    assert.equal(destinationApresConnexion(technicien, "/rapports", toutesDisponibles), "/rapports");
    assert.equal(destinationApresConnexion(technicien, "/", toutesDisponibles), "/tournee");
    assert.equal(destinationApresConnexion(technicien, "/login", toutesDisponibles), "/tournee");
    assert.equal(destinationApresConnexion(technicien, "//exemple.org", toutesDisponibles), "/tournee");
    assert.equal(destinationApresConnexion(technicien, "https://exemple.org", toutesDisponibles), "/tournee");
    assert.equal(destinationApresConnexion(technicien, undefined, toutesDisponibles), "/tournee");
  });

  it("accès rapide : écrans livrés et permis seulement", () => {
    assert.deepEqual(accesRapides({ role: "lecteur", permissions: [] }, toutesDisponibles).map((p) => p.cle),
      ["carte", "bulletin", "espaces", "rapports"]);
    assert.deepEqual(accesRapides(technicien, toutesDisponibles).map((p) => p.cle),
      ["carte", "tournee", "bulletin", "espaces", "rapports"]);
    // Aujourd'hui : seules les pages présentes dans l'application
    assert.ok(accesRapides(technicien).every((p) => p.disponible));
  });
});
