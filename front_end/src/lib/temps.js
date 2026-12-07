/**
 * Formatage des heures et des durées relatives, en français, pour un affichage qui avance tout seul.
 * À combiner avec useHorloge (src/lib/hooks.js) : le composant reçoit l'instant courant et le passe
 * en second argument, il est redessiné à chaque battement de l'horloge.
 */

const HEURE = new Intl.DateTimeFormat("fr-FR", { hour: "2-digit", minute: "2-digit" });
const HEURE_SECONDES = new Intl.DateTimeFormat("fr-FR", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
const DATE_LONGUE = new Intl.DateTimeFormat("fr-FR", { weekday: "long", day: "numeric", month: "long", year: "numeric" });
const MOIS_COURT = new Intl.DateTimeFormat("fr-FR", { month: "short" });
const DATE_HEURE = new Intl.DateTimeFormat("fr-FR", { dateStyle: "short", timeStyle: "short" });
const DATE_HEURE_LONGUE = new Intl.DateTimeFormat("fr-FR", { dateStyle: "full", timeStyle: "short" });

// Date et heure ISO sans fuseau (« 2026-10-04T12:00:00 ») : l'API enregistre en UTC, mais SQLite les renvoie sans décalage
const ISO_SANS_FUSEAU = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?$/;

/** Convertit une valeur de l'API (Date, texte ISO, nombre) en Date ; une heure ISO sans fuseau est lue en UTC. */
export function enDate(valeur) {
  if (valeur instanceof Date) return valeur;
  if (typeof valeur === "string" && ISO_SANS_FUSEAU.test(valeur)) return new Date(`${valeur}Z`);
  return new Date(valeur);
}

const valide = (date) => !Number.isNaN(date.getTime());

/** « 14:05 » */
export const formaterHeure = (valeur) => HEURE.format(enDate(valeur));
/** « 14:05:32 » */
export const formaterHeureSecondes = (valeur) => HEURE_SECONDES.format(enDate(valeur));
/** « dimanche 4 octobre 2026 » */
export const formaterDateLongue = (valeur) => DATE_LONGUE.format(enDate(valeur));
/** « 04/10/2026 14:05 » (tableaux, exports) */
export const formaterDateHeure = (valeur) => DATE_HEURE.format(enDate(valeur));
/** « dimanche 4 octobre 2026 à 14:05 » (infobulles, texte accessible) */
export const formaterDateHeureLongue = (valeur) => DATE_HEURE_LONGUE.format(enDate(valeur));

/** Heure dans une phrase : « 14 h 05 », « 9 h 00 ». */
export function formaterHeureLisible(valeur) {
  const parties = Object.fromEntries(HEURE.formatToParts(enDate(valeur)).map((p) => [p.type, p.value]));
  return `${Number(parties.hour)} h ${parties.minute}`;
}

const memeJour = (a, b) =>
  a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate();

/** Jour dans une phrase : « 2 oct. », « 1er oct. », avec l'année si elle diffère de l'année courante (« 28 déc. 2025 »). */
function formaterJourCourt(date, maintenant) {
  const jour = date.getDate() === 1 ? "1er" : String(date.getDate());
  const annee = date.getFullYear() !== maintenant.getFullYear() ? ` ${date.getFullYear()}` : "";
  return `${jour} ${MOIS_COURT.format(date)}${annee}`;
}

/**
 * Instant dans une phrase, par rapport au jour courant : « à 14 h 05 », « hier à 23 h 00 »,
 * « le 2 oct. à 9 h 00 », « le 28 déc. 2025 à 9 h 00 » (année affichée si ce n'est pas l'année courante).
 */
export function formaterMoment(valeur, maintenant = new Date()) {
  const date = enDate(valeur);
  if (!valide(date)) return "";
  const heure = formaterHeureLisible(date);
  if (memeJour(date, maintenant)) return `à ${heure}`;
  const hier = new Date(maintenant);
  hier.setDate(hier.getDate() - 1);
  if (memeJour(date, hier)) return `hier à ${heure}`;
  return `le ${formaterJourCourt(date, maintenant)} à ${heure}`;
}

/** Date du jour local pour un nom de fichier : « 2026-10-04 » (et non la date UTC de toISOString). */
export function formaterDateFichier(valeur = new Date()) {
  const date = enDate(valeur);
  const deux = (n) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${deux(date.getMonth() + 1)}-${deux(date.getDate())}`;
}

/** Durée écoulée, sans « il y a » : « 45 s », « 4 min », « 2 h », « 3 j ». */
export function formaterDuree(millisecondes) {
  const secondes = Math.max(0, Math.floor(millisecondes / 1000));
  if (secondes < 60) return `${secondes} s`;
  const minutes = Math.floor(secondes / 60);
  if (minutes < 60) return `${minutes} min`;
  const heures = Math.floor(minutes / 60);
  if (heures < 24) return `${heures} h`;
  return `${Math.floor(heures / 24)} j`;
}

/**
 * « à l'instant », « il y a 45 s », « il y a 3 min », « il y a 2 h », puis comme formaterMoment
 * (« hier à 14 h 05 », « le 2 oct. à 9 h 00 »).
 * Les secondes ne sont affichées qu'avec `{ secondes: true }`, c'est-à-dire avec une horloge qui
 * bat chaque seconde (useHorloge(1000)) ; avec une horloge à la minute, moins d'une minute s'affiche
 * « à l'instant », pour ne jamais laisser un nombre de secondes figé à l'écran.
 * Un instant légèrement futur (horloge du poste en retard sur le serveur) s'affiche « à l'instant ».
 */
export function formaterIlYa(valeur, maintenant = new Date(), { secondes: avecSecondes = false } = {}) {
  const date = enDate(valeur);
  if (!valide(date)) return "";
  const ecart = Math.floor((maintenant.getTime() - date.getTime()) / 1000);
  if (ecart < (avecSecondes ? 10 : 60)) return "à l'instant";
  if (ecart < 60) return `il y a ${ecart} s`;
  const minutes = Math.floor(ecart / 60);
  if (minutes < 60) return `il y a ${minutes} min`;
  const heures = Math.floor(minutes / 60);
  if (heures < 24) return `il y a ${heures} h`;
  return formaterMoment(date, maintenant);
}

/** Vrai si la valeur date de moins de `dureeMs` (24 h par défaut) avant `maintenant`. */
export function estRecent(valeur, maintenant = new Date(), dureeMs = 24 * 60 * 60 * 1000) {
  const date = enDate(valeur);
  return valide(date) && maintenant.getTime() - date.getTime() < dureeMs;
}

const JOUR_LONG = new Intl.DateTimeFormat("fr-FR", { weekday: "long", day: "numeric", month: "long" });
const JOUR_COURT = new Intl.DateTimeFormat("fr-FR", { day: "numeric", month: "short" });
const JOUR_ISO = /^(\d{4})-(\d{2})-(\d{2})$/;

/**
 * Jour calendaire de l'API (« 2026-07-14 », jour métier du serveur, sans heure ni fuseau) lu comme une
 * date locale : jamais `new Date("2026-07-14")`, qui donne minuit UTC, donc la veille à l'ouest de Greenwich.
 * Renvoie null si la valeur n'est pas une date ISO valide.
 */
export function jourDepuisIso(iso) {
  const trouve = JOUR_ISO.exec(iso ?? "");
  if (!trouve) return null;
  const date = new Date(Number(trouve[1]), Number(trouve[2]) - 1, Number(trouve[3]), 12);
  return valide(date) ? date : null;
}

/** Jour ISO local (« 2026-07-14 ») d'une Date : clé de jour calendaire. */
export function jourIso(date) {
  const deux = (n) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${deux(date.getMonth() + 1)}-${deux(date.getDate())}`;
}

/**
 * Jour calendaire de l'API dans une phrase : « mardi 14 juillet », ou « 14 juil. » avec `{ court: true }`
 * (axes de graphique, tableaux). Année ajoutée si elle diffère de celle de `reference` (défaut : aujourd'hui).
 */
export function formaterJour(iso, { court = false, reference = new Date() } = {}) {
  const date = jourDepuisIso(iso);
  if (!date) return "";
  const texte = (court ? JOUR_COURT : JOUR_LONG).format(date).replace(/(^| )1 /, "$11er ");
  return date.getFullYear() !== reference.getFullYear() ? `${texte} ${date.getFullYear()}` : texte;
}

const PLAGE_HORAIRE = /^(\d{1,2}):(\d{2})\s*[–-]\s*(\d{1,2}):(\d{2})$/;
const heureTexte = (h, m) => `${Number(h)} h${m === "00" ? "" : ` ${m}`}`;

/**
 * Plage horaire de l'API (« 11:00–18:00 », heure locale de l'arrêté sécheresse) dans une phrase, comme
 * le serveur l'écrit : « 11 h–18 h », « 8 h 30–20 h ». Valeur non reconnue : renvoyée telle quelle.
 */
export function formaterPlageHoraire(plage) {
  const trouve = PLAGE_HORAIRE.exec(plage ?? "");
  if (!trouve) return plage ?? "";
  return `${heureTexte(trouve[1], trouve[2])}–${heureTexte(trouve[3], trouve[4])}`;
}
