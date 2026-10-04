import { enDate, formaterDateHeure, formaterDateHeureLongue, formaterIlYa, formaterMoment } from "../../lib/temps";

const FORMATS = {
  relatif: (date, maintenant, secondes) => formaterIlYa(date, maintenant, { secondes }),
  moment: (date, maintenant) => formaterMoment(date, maintenant),
  "date-heure": (date) => formaterDateHeure(date),
};

/**
 * Instant affiché dans un élément <time> (date ISO lisible par les machines, date et heure complètes
 * en infobulle). `maintenant` vient de useHorloge dans le composant parent : le libellé relatif
 * (« il y a 3 min ») avance alors tout seul. Pas d'aria-live : le libellé change sans être annoncé.
 * L'infobulle (title) n'étant atteignable ni au clavier ni au toucher, le format relatif porte aussi
 * la date et l'heure exactes en texte réservé aux lecteurs d'écran.
 */
export function Horodatage({ valeur, maintenant, format = "relatif", secondes = false, className }) {
  if (!valeur) return null;
  const date = enDate(valeur);
  if (Number.isNaN(date.getTime())) return null;
  const exacte = formaterDateHeureLongue(date);
  // Sans instant courant fourni, repli sur la date et l'heure absolues (rien de relatif qui se figerait)
  const relatif = Boolean(maintenant) && format === "relatif";
  return (
    <time dateTime={date.toISOString()} title={exacte} className={className}>
      {maintenant ? FORMATS[format](date, maintenant, secondes) : formaterDateHeure(date)}
      {relatif && <span className="sr-only"> ({exacte})</span>}
    </time>
  );
}
