// Tests unitaires des réglages des zones intelligentes (Node, sans dépendance : npm run test:unitaires).
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { resumeReglagesZones } from "./zones.js";

describe("resumeReglagesZones", () => {
  it("mode automatique avec critères", () => {
    assert.equal(
      resumeReglagesZones({ mode: "auto", rayon_max_km: 1.5, criteres: ["sol", "source_eau"], recalcul_auto: true }),
      "Espaces regroupés dans un rayon de 1,5 km, séparés par source d'eau, type de sol. Recalcul automatique.",
    );
  });

  it("nombre fixe, sans critère, recalcul manuel", () => {
    assert.equal(resumeReglagesZones({ mode: "fixe", nombre_zones: 4, criteres: [], recalcul_auto: false }),
      "4 zone(s) au plus. Recalcul manuel uniquement.");
  });

  it("réglages absents : rien", () => assert.equal(resumeReglagesZones(null), ""));
});
