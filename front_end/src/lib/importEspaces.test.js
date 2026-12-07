// Tests unitaires de l'import du patrimoine (Node, sans dépendance : npm run test:unitaires).
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  bilanImport, compterParFiltre, descriptionFichier, filtrerLignes, libellePosition, libelleValidation,
  resumeApercu, resumeGeocodage, TAILLE_MAX_OCTETS, verifierFichier,
} from "./importEspaces.js";

const LIGNES = [
  { numero: 2, statut: "valide", avertissements: [], origine_position: "fichier" },
  { numero: 3, statut: "valide", avertissements: ["Type de sol inconnu"], origine_position: "geocodage", geocodage_score: 0.954 },
  { numero: 4, statut: "erreur", avertissements: [], origine_position: null },
];

describe("verifierFichier", () => {
  it("accepte un CSV raisonnable", () => {
    assert.equal(verifierFichier({ name: "patrimoine.csv", size: 1200 }), null);
  });

  it("refuse l'absence de fichier, les classeurs, les fichiers vides ou trop gros", () => {
    assert.match(verifierFichier(null), /Choisissez/);
    assert.match(verifierFichier({ name: "Patrimoine.XLSX", size: 10 }), /enregistrez-le d'abord au format CSV/);
    assert.match(verifierFichier({ name: "a.csv", size: 0 }), /vide/);
    assert.match(verifierFichier({ name: "a.csv", size: TAILLE_MAX_OCTETS + 1 }), /2 Mo/);
  });
});

describe("résumés", () => {
  it("décrit le fichier lu", () => {
    assert.equal(
      descriptionFichier({ encodage: "windows-1252", separateur: "virgule", colonnes_reconnues: { nom: "Nom" } }),
      "Encodage Windows-1252 (Excel), séparateur virgule, 1 colonne reconnue.",
    );
  });

  it("résume l'aperçu, accords compris", () => {
    assert.equal(resumeApercu({ total: 3, valides: 2, avec_erreur: 1, avec_avertissement: 1 }),
      "3 lignes lues : 2 prêtes à importer ; 1 avec erreur, non importée ; 1 à vérifier.");
    assert.equal(resumeApercu({ total: 1, valides: 1, avec_erreur: 0, avec_avertissement: 0 }),
      "1 ligne lue : 1 prête à importer.");
    assert.equal(libelleValidation(1), "Importer 1 espace");
    assert.equal(libelleValidation(12), "Importer 12 espaces");
  });

  it("dresse le bilan de la validation", () => {
    assert.deepEqual(bilanImport({ crees: 2, total: 2 }),
      { titre: "2 espaces créés. Les zones ont été recalculées.", detail: null });
    const partiel = bilanImport({ crees: 1, total: 3 });
    assert.equal(partiel.titre, "1 espace créé. Les zones ont été recalculées.");
    assert.match(partiel.detail, /^2 lignes non importées : corrigez le fichier/);
    assert.equal(bilanImport({ crees: 0, total: 1 }).titre, "Aucun espace créé.");
  });

  it("résume le géocodage, ou rien s'il n'a pas servi", () => {
    assert.equal(resumeGeocodage({ demandes: 0, trouves: 0, indisponible: false }), null);
    assert.equal(resumeGeocodage({ demandes: 3, trouves: 2, indisponible: false }), "2 adresses trouvées sur 3.");
    assert.match(resumeGeocodage({ demandes: 3, trouves: 0, indisponible: true }), /momentanément indisponible/);
  });
});

describe("lignes de l'aperçu", () => {
  it("filtre par statut et compte chaque filtre", () => {
    assert.deepEqual(filtrerLignes(LIGNES, "erreurs").map((l) => l.numero), [4]);
    assert.deepEqual(filtrerLignes(LIGNES, "avertissements").map((l) => l.numero), [3]);
    assert.equal(filtrerLignes(LIGNES, "toutes").length, 3);
    assert.deepEqual(compterParFiltre(LIGNES), { toutes: 3, erreurs: 1, avertissements: 1 });
  });

  it("indique l'origine de la position", () => {
    assert.deepEqual(LIGNES.map(libellePosition),
      ["Coordonnées du fichier", "Adresse trouvée (confiance 95 %)", "Sans position"]);
  });
});
