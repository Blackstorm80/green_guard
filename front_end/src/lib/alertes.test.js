// Tests unitaires du centre d'alertes (Node, sans dépendance : npm run test:unitaires).
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { compterNonLues, estReportee, INFORMATIONS, libelleReport, regrouperParZone, resumeAlertes, SANS_ZONE, typeAlerte } from "./alertes.js";

const note = (id, extra = {}) => ({ id, espace_id: 1, zone: null, is_read: false, type: "arrosage_a_prevoir", ...extra });

describe("regrouperParZone", () => {
  it("zones par ordre alphabétique, puis sans zone, puis informations générales", () => {
    const groupes = regrouperParZone([
      note(1, { zone: "Sud" }), note(2), note(3, { espace_id: null }), note(4, { zone: "nord", is_read: true }),
      note(5, { zone: "Sud" }), note(6, { zone: "  " }),
    ]);
    assert.deepEqual(groupes.map((g) => g.titre), ["nord", "Sud", SANS_ZONE, INFORMATIONS]);
    assert.deepEqual(groupes[1].notifications.map((n) => n.id), [1, 5]);       // ordre reçu conservé
    assert.deepEqual(groupes[2].notifications.map((n) => n.id), [2, 6]);
    assert.deepEqual(groupes.map((g) => g.nonLues), [0, 2, 2, 1]);
  });

  it("liste vide : aucun groupe", () => {
    assert.deepEqual(regrouperParZone([]), []);
    assert.deepEqual(regrouperParZone(), []);
  });
});

describe("résumé, non lues, report, type", () => {
  it("résumé accordé", () => {
    assert.equal(resumeAlertes([]), "Aucune alerte.");
    assert.equal(resumeAlertes([note(1)]), "1 alerte, dont 1 non lue.");
    assert.equal(resumeAlertes([note(1), note(2), note(3, { is_read: true })]), "3 alertes, dont 2 non lues.");
    assert.equal(resumeAlertes([note(1, { is_read: true })]), "1 alerte, toutes lues.");
    assert.equal(compterNonLues([note(1), note(2, { is_read: true })]), 1);
  });

  it("report en cours tant que l'échéance n'est pas passée", () => {
    const maintenant = new Date("2026-07-14T10:00:00Z");
    assert.equal(estReportee(note(1, { reporte_jusqu_au: "2026-07-15T09:00:00Z" }), maintenant), true);
    assert.equal(estReportee(note(1, { reporte_jusqu_au: "2026-07-14T09:00:00Z" }), maintenant), false);
    assert.equal(estReportee(note(1), maintenant), false);
    assert.equal(estReportee(note(1, { reporte_jusqu_au: "n'importe quoi" }), maintenant), false);
  });

  it("libellé de fin de report", () => {
    const maintenant = new Date(2026, 6, 14, 10, 0);
    assert.equal(libelleReport(new Date(2026, 6, 14, 18, 5), maintenant), "Reportée jusqu'à 18 h 05");
    assert.equal(libelleReport(new Date(2026, 6, 15, 9, 0), maintenant), "Reportée jusqu'au 15 juil. à 9 h 00");
    assert.equal(libelleReport("invalide", maintenant), "Reportée");
  });

  it("type inconnu : information", () => {
    assert.equal(typeAlerte("stress_hydrique").ton, "danger");
    assert.deepEqual(typeAlerte("autre"), { libelle: "Information", ton: "neutre" });
  });
});
