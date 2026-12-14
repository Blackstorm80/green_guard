// Tests unitaires de la création d'un espace en deux étapes (Node, sans dépendance : npm run test:unitaires).
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { completudeFiche, ETAPES_CREATION } from "./creationEspace.js";

describe("completudeFiche", () => {
  it("fiche vide : 0 % et invitation à commencer", () => {
    assert.deepEqual(completudeFiche({}), { pourcentage: 0, message: "Nom et position pour commencer" });
  });

  it("l'essentiel saisi : on invite à préciser surface et sol", () => {
    const r = completudeFiche({ nom: "Square", latitude: "45.7", longitude: "4.8" });
    assert.equal(r.pourcentage, 45);
    assert.equal(r.message, "Surface et sol : doses en litres");
  });

  it("valeurs vides ou blanches ne comptent pas", () => {
    assert.equal(completudeFiche({ nom: "  ", latitude: null, longitude: undefined }).pourcentage, 0);
  });

  it("fiche complète : 100 %", () => {
    const toutes = { nom: "a", latitude: 1, longitude: 2, surface_m2: 3, type_sol: "x", ville: "v", date_plantation: "d",
      profondeur_racinaire: 4, reserve_utile_max: 5, coefficient_cultural: 6 };
    assert.deepEqual(completudeFiche(toutes), { pourcentage: 100, message: "Fiche parfaite !" });
  });

  it("deux étapes", () => assert.equal(ETAPES_CREATION.length, 2));
});
