// Tests unitaires du formatage des heures (exécutés par Node, sans dépendance : npm run test:unitaires).
// Les instants sont construits en heure locale : le résultat ne dépend pas du fuseau de la machine.
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  enDate, estRecent, formaterDateFichier, formaterDuree, formaterHeure, formaterHeureLisible, formaterIlYa, formaterMoment,
  formaterPlageHoraire,
} from "./temps.js";

const MAINTENANT = new Date(2026, 9, 4, 14, 30, 0);
const avant = (secondes) => new Date(MAINTENANT.getTime() - secondes * 1000);

describe("formaterIlYa", () => {
  it("à la minute (défaut) : moins d'une minute s'affiche « à l'instant »", () => {
    assert.equal(formaterIlYa(avant(0), MAINTENANT), "à l'instant");
    assert.equal(formaterIlYa(avant(59), MAINTENANT), "à l'instant");
    assert.equal(formaterIlYa(avant(60), MAINTENANT), "il y a 1 min");
  });

  it("à la seconde : « à l'instant » sous 10 s, puis les secondes", () => {
    assert.equal(formaterIlYa(avant(9), MAINTENANT, { secondes: true }), "à l'instant");
    assert.equal(formaterIlYa(avant(10), MAINTENANT, { secondes: true }), "il y a 10 s");
    assert.equal(formaterIlYa(avant(45), MAINTENANT, { secondes: true }), "il y a 45 s");
  });

  it("minutes, heures, puis la date", () => {
    assert.equal(formaterIlYa(avant(120), MAINTENANT), "il y a 2 min");
    assert.equal(formaterIlYa(avant(59 * 60 + 59), MAINTENANT), "il y a 59 min");
    assert.equal(formaterIlYa(avant(2 * 3600), MAINTENANT), "il y a 2 h");
    assert.equal(formaterIlYa(avant(23 * 3600 + 3599), MAINTENANT), "il y a 23 h");
    assert.equal(formaterIlYa(new Date(2026, 9, 3, 9, 5), MAINTENANT), "hier à 9 h 05");
    assert.equal(formaterIlYa(new Date(2026, 9, 2, 9, 5), MAINTENANT), "le 2 oct. à 9 h 05");
  });

  it("le libellé avance avec l'instant courant fourni", () => {
    const evenement = avant(30);
    assert.equal(formaterIlYa(evenement, MAINTENANT), "à l'instant");
    assert.equal(formaterIlYa(evenement, new Date(MAINTENANT.getTime() + 2 * 60 * 1000)), "il y a 2 min");
  });

  it("instant futur (horloge du poste en retard) et valeur invalide", () => {
    assert.equal(formaterIlYa(new Date(MAINTENANT.getTime() + 5000), MAINTENANT), "à l'instant");
    assert.equal(formaterIlYa("pas une date", MAINTENANT), "");
  });
});

describe("enDate", () => {
  it("lit une heure ISO sans fuseau comme de l'UTC (valeurs SQLite de l'API)", () => {
    assert.equal(enDate("2026-10-04T12:00:00").toISOString(), "2026-10-04T12:00:00.000Z");
    assert.equal(enDate("2026-10-04T12:00:00.123456").getTime(), Date.UTC(2026, 9, 4, 12, 0, 0, 123));
  });

  it("respecte un fuseau explicite", () => {
    assert.equal(enDate("2026-10-04T14:00:00+02:00").toISOString(), "2026-10-04T12:00:00.000Z");
    assert.equal(enDate("2026-10-04T12:00:00Z").toISOString(), "2026-10-04T12:00:00.000Z");
  });
});

describe("heures et durées", () => {
  it("heure sur deux chiffres et heure dans une phrase", () => {
    assert.equal(formaterHeure(new Date(2026, 9, 4, 9, 5)), "09:05");
    assert.equal(formaterHeureLisible(new Date(2026, 9, 4, 14, 0)), "14 h 00");
    assert.equal(formaterHeureLisible(new Date(2026, 9, 4, 9, 5)), "9 h 05");
  });

  it("instant situé par rapport au jour courant", () => {
    assert.equal(formaterMoment(new Date(2026, 9, 4, 14, 0), MAINTENANT), "à 14 h 00");
    assert.equal(formaterMoment(new Date(2026, 9, 3, 23, 0), MAINTENANT), "hier à 23 h 00");
    assert.equal(formaterMoment(new Date(2026, 9, 1, 9, 0), MAINTENANT), "le 1er oct. à 9 h 00");
    assert.equal(formaterMoment(new Date(2026, 9, 2, 9, 0), MAINTENANT), "le 2 oct. à 9 h 00");
    // Une autre année est précisée : le 1er janvier, « le 28 déc. » serait ambigu
    assert.equal(formaterMoment(new Date(2025, 11, 28, 9, 0), new Date(2026, 0, 1, 10, 0)), "le 28 déc. 2025 à 9 h 00");
    // La veille bascule à minuit : à 0 h 01, 23 h 59 est « hier »
    assert.equal(formaterMoment(new Date(2026, 9, 4, 23, 59), new Date(2026, 9, 5, 0, 1)), "hier à 23 h 59");
  });

  it("date du jour local pour un nom de fichier", () => {
    // 0 h 30 heure locale : la date UTC peut être celle de la veille, pas celle du fichier
    assert.equal(formaterDateFichier(new Date(2026, 9, 5, 0, 30)), "2026-10-05");
    assert.equal(formaterDateFichier(new Date(2026, 0, 3, 23, 59)), "2026-01-03");
  });

  it("durée écoulée", () => {
    assert.equal(formaterDuree(-500), "0 s");
    assert.equal(formaterDuree(45_000), "45 s");
    assert.equal(formaterDuree(4 * 60_000 + 59_000), "4 min");
    assert.equal(formaterDuree(2 * 3_600_000), "2 h");
    assert.equal(formaterDuree(3 * 86_400_000), "3 j");
  });

  it("récent : moins de 24 h par défaut", () => {
    assert.equal(estRecent(avant(23 * 3600), MAINTENANT), true);
    assert.equal(estRecent(avant(24 * 3600), MAINTENANT), false);
    assert.equal(estRecent("invalide", MAINTENANT), false);
  });
});

describe("formaterPlageHoraire", () => {
  it("plage de l'arrêté sécheresse écrite en français, comme le serveur", () => {
    assert.equal(formaterPlageHoraire("11:00–18:00"), "11 h–18 h");
    assert.equal(formaterPlageHoraire("08:30–20:00"), "8 h 30–20 h");
    assert.equal(formaterPlageHoraire("9:05-12:45"), "9 h 05–12 h 45");
  });

  it("valeur absente ou non reconnue : vide ou telle quelle", () => {
    assert.equal(formaterPlageHoraire(null), "");
    assert.equal(formaterPlageHoraire("matin"), "matin");
  });
});
