// Tests unitaires du carnet de santé (exécutés par Node, sans dépendance : npm run test:unitaires).
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  bilansRecentsDabord, formaterDose, formaterMm, formaterNombre, graduations, interventionsRecentes,
  joursDepuisDernierBilan, pointsHistorique, pointsPrevision, seuilsDuBilan,
} from "./carnet.js";
import { formaterJour, jourDepuisIso, jourIso } from "./temps.js";

const bilan = (date, reserve, extra = {}) => ({
  date, statut_hydrique: "Optimal", reserve_utile_fin_journee: reserve, indice_stress: 0.1,
  taw_mm: 46.5, raw_mm: 23.25, pluie_mm: 0, arrosage_mm: 0, version_modele: "fao56-paysager-1", ...extra,
});

describe("seuilsDuBilan", () => {
  it("convertit RAW et TAW en seuils de réserve (RFU, zone critique)", () => {
    assert.deepEqual(seuilsDuBilan(bilan("2026-07-01", 40)), { seuilRfu: 23.25, limiteCritique: 11.625, reserveMax: 46.5 });
  });

  it("aucun seuil pour un bilan historique sans termes", () => {
    assert.equal(seuilsDuBilan(bilan("2026-07-01", 40, { taw_mm: null, raw_mm: null })), null);
    assert.equal(seuilsDuBilan(undefined), null);
  });
});

describe("pointsHistorique", () => {
  it("un point par jour du premier au dernier bilan, les jours manquants à null", () => {
    const points = pointsHistorique([bilan("2026-07-03", 30), bilan("2026-07-01", 40, { pluie_mm: 12 })]);
    assert.deepEqual(points.map((p) => p.jour), ["2026-07-01", "2026-07-02", "2026-07-03"]);
    assert.equal(points[0].reserve, 40);
    assert.equal(points[0].pluie, 12);
    assert.equal(points[1].aBilan, false);
    assert.equal(points[1].reserve, null);
    assert.equal(points[1].seuilRfu, null);
    assert.equal(points[2].limiteCritique, 11.625);
  });

  it("traverse le passage à l'heure d'hiver sans sauter ni doubler de jour", () => {
    const points = pointsHistorique([bilan("2026-10-24", 30), bilan("2026-10-27", 28)]);
    assert.deepEqual(points.map((p) => p.jour), ["2026-10-24", "2026-10-25", "2026-10-26", "2026-10-27"]);
  });

  it("prolongée jusqu'à aujourd'hui : un calcul interrompu reste visible comme une coupure", () => {
    const points = pointsHistorique([bilan("2026-07-01", 40), bilan("2026-07-02", 37)],
      { aujourdhui: new Date(2026, 6, 5, 9) });
    assert.deepEqual(points.map((p) => p.jour), ["2026-07-01", "2026-07-02", "2026-07-03", "2026-07-04", "2026-07-05"]);
    assert.equal(points[4].aBilan, false);
    assert.equal(points[4].reserve, null);
  });

  it("bilan du jour : aucun point ajouté ; date courante invalide ignorée", () => {
    const bilans = [bilan("2026-07-01", 40), bilan("2026-07-02", 37)];
    assert.equal(pointsHistorique(bilans, { aujourdhui: new Date(2026, 6, 2, 23, 30) }).length, 2);
    assert.equal(pointsHistorique(bilans, { aujourdhui: new Date(2026, 5, 20) }).length, 2);
    assert.equal(pointsHistorique(bilans, { aujourdhui: new Date("invalide") }).length, 2);
  });

  it("jours écoulés depuis le dernier bilan", () => {
    const bilans = [bilan("2026-07-02", 37), bilan("2026-07-01", 40)];
    assert.equal(joursDepuisDernierBilan(bilans, new Date(2026, 6, 2, 8)), 0);
    assert.equal(joursDepuisDernierBilan(bilans, new Date(2026, 6, 12, 8)), 10);
    assert.equal(joursDepuisDernierBilan([bilan("2026-10-24", 30)], new Date(2026, 9, 27, 8)), 3);
    assert.equal(joursDepuisDernierBilan([], new Date()), null);
  });

  it("liste vide sans bilan", () => {
    assert.deepEqual(pointsHistorique([]), []);
    assert.deepEqual(pointsHistorique(null), []);
  });
});

describe("pointsPrevision", () => {
  const prevision = {
    jours: [
      { jour: "2026-07-14", reserve_mm: 20, reserve_percent: 43, statut: "A surveiller", pluie_mm: 0,
        probabilite_pluie_pct: 10, pluie_comptee_mm: 0, pluie_acquise: false, indicatif: false },
      { jour: "2026-07-18", reserve_mm: 8, reserve_percent: 17, statut: "Critique", pluie_mm: 6,
        probabilite_pluie_pct: null, pluie_comptee_mm: 0, pluie_acquise: false, indicatif: true },
    ],
  };

  it("reprend la prévision et les seuils du dernier bilan", () => {
    const points = pointsPrevision(prevision, bilan("2026-07-14", 20));
    assert.equal(points.length, 2);
    assert.equal(points[0].seuilRfu, 23.25);
    assert.equal(points[1].probabilite, null);
    assert.equal(points[1].indicatif, true);
  });

  it("sans bilan FAO-56, les seuils sont absents (jamais supposés)", () => {
    assert.equal(pointsPrevision(prevision, null)[0].seuilRfu, null);
    assert.deepEqual(pointsPrevision(null, null), []);
  });
});

describe("formatage", () => {
  it("nombres, hauteurs d'eau et dose", () => {
    assert.equal(formaterNombre(1234.56, 1).replace(/\s/g, " "), "1 234,6");
    assert.equal(formaterNombre(null), "—");
    assert.equal(formaterMm(12.34), "12,3 mm");
    assert.equal(formaterDose({ mm: 12.5, litres: 1200, minutes: 40 }).replace(/\s/g, " "),
      "12,5 mm, soit 1 200 L (40 min au débit de l'arrosage)");
    assert.equal(formaterDose({ mm: 3, litres: null, minutes: null }), "3 mm");
    assert.equal(formaterDose(null), null);
  });

  it("jour calendaire de l'API lu en date locale", () => {
    assert.equal(jourIso(jourDepuisIso("2026-03-29")), "2026-03-29");
    assert.equal(jourDepuisIso("29/03/2026"), null);
    const reference = new Date(2026, 6, 1);
    assert.equal(formaterJour("2026-07-14", { reference }), "mardi 14 juillet");
    assert.equal(formaterJour("2026-10-01", { reference }), "jeudi 1er octobre");
    assert.equal(formaterJour("2026-08-01", { court: true, reference }), "1er août");
    assert.equal(formaterJour("2025-12-28", { court: true, reference }), "28 déc. 2025");
  });
});

describe("graduations et interventions", () => {
  it("graduations rondes jusqu'au maximum", () => {
    assert.deepEqual(graduations(46.5).valeurs, [0, 20, 40, 60]);
    assert.deepEqual(graduations(9).valeurs, [0, 2.5, 5, 7.5, 10]);
    assert.equal(graduations(0).max, 1);
  });

  it("interventions les plus récentes d'abord", () => {
    const liste = [{ id: 1, cree_le: "2026-07-01T08:00:00" }, { id: 2, cree_le: "2026-07-03T08:00:00" },
                   { id: 3, cree_le: "2026-07-02T08:00:00" }];
    assert.deepEqual(interventionsRecentes(liste, 2).map((i) => i.id), [2, 3]);
  });

  it("bilans du plus récent au plus ancien", () => {
    assert.deepEqual(bilansRecentsDabord([bilan("2026-07-01", 1), bilan("2026-07-02", 2)]).map((b) => b.date),
      ["2026-07-02", "2026-07-01"]);
  });
});
