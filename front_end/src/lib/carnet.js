/**
 * Carnet de santé d'un espace : calculs d'affichage purs (sans React), testés par `npm run test:unitaires`.
 * Les valeurs viennent toutes de l'API (bilans FAO-56, prévision) : rien n'est inventé ni extrapolé.
 */
import { jourDepuisIso, jourIso } from "./temps.js";

const NOMBRE = (decimales) => new Intl.NumberFormat("fr-FR", { maximumFractionDigits: decimales });

/** Nombre en français (« 1 234,5 ») ; « — » si la valeur manque. */
export function formaterNombre(valeur, decimales = 1) {
  return typeof valeur === "number" && Number.isFinite(valeur) ? NOMBRE(decimales).format(valeur) : "—";
}

/** Hauteur d'eau : « 12,5 mm », ou « — ». */
export const formaterMm = (valeur) => (typeof valeur === "number" ? `${formaterNombre(valeur, 1)} mm` : "—");

/** Dose recommandée {mm, litres, minutes} en phrase : « 12,5 mm, soit 1 200 L (40 min au débit de l'arrosage) ». */
export function formaterDose(dose) {
  if (!dose || typeof dose.mm !== "number") return null;
  let texte = formaterMm(dose.mm);
  if (typeof dose.litres === "number") texte += `, soit ${formaterNombre(dose.litres, 0)} L`;
  if (typeof dose.minutes === "number") texte += ` (${formaterNombre(dose.minutes, 0)} min au débit de l'arrosage)`;
  return texte;
}

/**
 * Seuils d'un bilan exprimés en RÉSERVE restante (mm), comme la courbe :
 * - seuil de réserve facilement utilisable (RFU) : réserve = TAW − RAW ; en dessous, l'espace passe « A surveiller » ;
 * - limite de la zone critique : réserve = (TAW − RAW) / 2 ; en dessous, « Critique »
 *   (Critique au-delà d'un épuisement de RAW + (TAW − RAW) / 2, règle du moteur FAO-56 du back).
 * null pour un bilan sans termes (modèle historique-v1).
 */
export function seuilsDuBilan(bilan) {
  if (!bilan || typeof bilan.taw_mm !== "number" || typeof bilan.raw_mm !== "number") return null;
  const marge = bilan.taw_mm - bilan.raw_mm;
  return { seuilRfu: marge, limiteCritique: marge / 2, reserveMax: bilan.taw_mm };
}

const nombreOuNull = (v) => (typeof v === "number" && Number.isFinite(v) ? v : null);

/**
 * Points quotidiens de l'historique, du premier bilan jusqu'à `aujourdhui` (Date, jour local) ou à défaut
 * jusqu'au dernier bilan, jours sans bilan compris (valeurs null) : un trou (worker arrêté) reste visible
 * comme une coupure de la courbe au lieu d'être resserré, y compris quand il dure encore aujourd'hui.
 */
export function pointsHistorique(bilans, { aujourdhui } = {}) {
  if (!bilans?.length) return [];
  const parJour = new Map(bilans.map((b) => [b.date, b]));
  const tries = [...parJour.keys()].sort();
  const debut = jourDepuisIso(tries[0]);
  const dernier = jourDepuisIso(tries[tries.length - 1]);
  if (!debut || !dernier) return [];
  const jourCourant = aujourdhui instanceof Date && !Number.isNaN(aujourdhui.getTime())
    ? jourDepuisIso(jourIso(aujourdhui))
    : null;
  const fin = jourCourant && jourCourant > dernier ? jourCourant : dernier;
  const points = [];
  for (const jour = new Date(debut); jour <= fin; jour.setDate(jour.getDate() + 1)) {
    const cle = jourIso(jour);
    const bilan = parJour.get(cle);
    const seuils = seuilsDuBilan(bilan);
    points.push({
      jour: cle,
      aBilan: Boolean(bilan),
      statut: bilan?.statut_hydrique ?? null,
      reserve: nombreOuNull(bilan?.reserve_utile_fin_journee),
      seuilRfu: seuils?.seuilRfu ?? null,
      limiteCritique: seuils?.limiteCritique ?? null,
      pluie: nombreOuNull(bilan?.pluie_mm),
      arrosage: nombreOuNull(bilan?.arrosage_mm),
    });
  }
  return points;
}

/**
 * Nombre de jours entiers écoulés depuis le dernier bilan (0 : bilan du jour), ou null sans bilan.
 * Sert à signaler un calcul interrompu (worker arrêté) : la courbe s'arrête alors avant aujourd'hui.
 */
export function joursDepuisDernierBilan(bilans, aujourdhui = new Date()) {
  const dates = (bilans ?? []).map((b) => b.date).filter(Boolean).sort();
  const dernier = jourDepuisIso(dates[dates.length - 1]);
  const jour = jourDepuisIso(jourIso(aujourdhui));
  if (!dernier || !jour) return null;
  return Math.max(0, Math.round((jour - dernier) / 86400000));
}

/** Bilans du plus récent au plus ancien (tableau des termes). */
export const bilansRecentsDabord = (bilans) => [...(bilans ?? [])].sort((a, b) => (a.date < b.date ? 1 : -1));

/**
 * Points de la prévision J..J+7. Les seuils viennent du dernier bilan FAO-56 (même réserve que la projection) ;
 * sans lui, ils sont absents plutôt que supposés.
 */
export function pointsPrevision(prevision, dernierBilan) {
  if (!prevision?.jours?.length) return [];
  const seuils = seuilsDuBilan(dernierBilan);
  return prevision.jours.map((j) => ({
    jour: j.jour,
    reserve: nombreOuNull(j.reserve_mm),
    reservePourcent: nombreOuNull(j.reserve_percent),
    statut: j.statut,
    pluie: nombreOuNull(j.pluie_mm),
    probabilite: nombreOuNull(j.probabilite_pluie_pct),
    pluieComptee: nombreOuNull(j.pluie_comptee_mm),
    pluieAcquise: Boolean(j.pluie_acquise),
    indicatif: Boolean(j.indicatif),
    seuilRfu: seuils?.seuilRfu ?? null,
    limiteCritique: seuils?.limiteCritique ?? null,
  }));
}

/** Les `nombre` interventions les plus récentes (date de création décroissante). */
export function interventionsRecentes(interventions, nombre = 10) {
  return [...(interventions ?? [])]
    .sort((a, b) => String(b.cree_le).localeCompare(String(a.cree_le)) || b.id - a.id)
    .slice(0, nombre);
}

/**
 * Graduations « rondes » d'un axe de 0 à `max` (environ `cible` intervalles) : 0, 10, 20… ou 0, 2,5, 5…
 * Renvoie { pas, max } où max est arrondi au pas supérieur.
 */
export function graduations(max, cible = 4) {
  if (!(max > 0)) return { pas: 1, max: 1, valeurs: [0, 1] };
  const brut = max / cible;
  const puissance = 10 ** Math.floor(Math.log10(brut));
  const pas = [1, 2, 2.5, 5, 10].map((m) => m * puissance).find((p) => p >= brut);
  const haut = Math.ceil(max / pas - 1e-9) * pas;
  const valeurs = [];
  for (let v = 0; v <= haut + pas / 2; v += pas) valeurs.push(Math.round(v * 1000) / 1000);
  return { pas, max: haut, valeurs };
}
