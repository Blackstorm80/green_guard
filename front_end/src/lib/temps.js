/** Formatage des heures et des durées relatives, en français, pour un affichage qui avance tout seul (voir useHorloge). */

const HEURE = new Intl.DateTimeFormat("fr-FR", { hour: "2-digit", minute: "2-digit" });
const HEURE_SECONDES = new Intl.DateTimeFormat("fr-FR", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
const DATE_LONGUE = new Intl.DateTimeFormat("fr-FR", { weekday: "long", day: "numeric", month: "long", year: "numeric" });
const DATE_COURTE = new Intl.DateTimeFormat("fr-FR", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

const enDate = (valeur) => (valeur instanceof Date ? valeur : new Date(valeur));

export const formaterHeure = (valeur) => HEURE.format(enDate(valeur));
export const formaterHeureSecondes = (valeur) => HEURE_SECONDES.format(enDate(valeur));
export const formaterDateLongue = (valeur) => DATE_LONGUE.format(enDate(valeur));

/** « à l'instant », « il y a 45 s », « il y a 3 min », « il y a 2 h », puis la date. */
export function formaterIlYa(valeur, maintenant = new Date()) {
  const date = enDate(valeur);
  if (Number.isNaN(date.getTime())) return "";
  const secondes = Math.round((maintenant.getTime() - date.getTime()) / 1000);
  if (secondes < 10) return "à l'instant";
  if (secondes < 60) return `il y a ${secondes} s`;
  const minutes = Math.floor(secondes / 60);
  if (minutes < 60) return `il y a ${minutes} min`;
  const heures = Math.floor(minutes / 60);
  if (heures < 24) return `il y a ${heures} h`;
  return `le ${DATE_COURTE.format(date)}`;
}
