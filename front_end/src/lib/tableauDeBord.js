/**
 * Tableau de bord orienté décision : répartition des espaces dans « À faire aujourd'hui » (calculs purs,
 * sans React), testée par `npm run test:unitaires`. Tout vient de GET /capteurs/dashboard (décision de la
 * prévision à 7 jours corrigée par le mode sécheresse, dose, statut du dernier bilan) : rien n'est supposé.
 */
import { formaterJour, jourDepuisIso } from "./temps.js";

const UN_JOUR_MS = 86400000;
const GRAVITE = { Critique: 0, "A surveiller": 1, Optimal: 2 };

/** Nombre de jours entre deux jours ISO (« 2026-07-14 ») ; null si l'un manque. */
export function ecartJours(iso, reference) {
  const jour = jourDepuisIso(iso);
  const ref = jourDepuisIso(reference);
  if (!jour || !ref) return null;
  return Math.round((jour - ref) / UN_JOUR_MS);
}

/**
 * Échéance dans une phrase, par rapport au jour métier du serveur (`dateCalcul`) : « aujourd'hui »
 * (échéance du jour ou dépassée), « demain », sinon « le mardi 14 juillet ».
 */
export function echeanceLisible(iso, dateCalcul) {
  const ecart = ecartJours(iso, dateCalcul);
  if (ecart === null) return "";
  if (ecart <= 0) return "aujourd'hui";
  if (ecart === 1) return "demain";
  return `le ${formaterJour(iso, { reference: jourDepuisIso(dateCalcul) })}`;
}

const parEcheance = (cle) => (a, b) => {
  const ea = a[cle] ?? "9999-12-31";
  const eb = b[cle] ?? "9999-12-31";
  if (ea !== eb) return ea < eb ? -1 : 1;
  const ra = a.lecture.reserve_percent ?? Infinity;
  const rb = b.lecture.reserve_percent ?? Infinity;
  return ra - rb || a.lecture.nom.localeCompare(b.lecture.nom, "fr");
};

/**
 * Espace sans décision exploitable (pas de prévision, ou décision « rien ») : un espace Critique reste à
 * arroser aujourd'hui (ou interdit d'arrosage par l'arrêté), un espace « A surveiller » reste à surveiller.
 */
function classerSelonStatut(groupes, lecture, dateCalcul, marque) {
  if (lecture.statut === "Critique") {
    if (lecture.secheresse?.interdit_toute_la_journee) {
      groupes.interdits.push({ lecture, motif: lecture.secheresse.motif, ...marque });
    } else {
      groupes.aArroser.push({
        lecture, echeance: dateCalcul ?? null, dose: lecture.dose_recommandee ?? null,
        plage: lecture.secheresse?.plage_interdite ?? null, ...marque,
      });
    }
  } else if (lecture.statut === "A surveiller") {
    groupes.aSurveiller.push({ lecture, echeance: null, ...marque });
  }
}

/**
 * Répartit les lectures du tableau de bord :
 * - `aArroser` : décision « arroser » (date limite et dose projetée à cette date) ; à défaut de prévision
 *   (météo prévue indisponible), espace déjà Critique, à arroser aujourd'hui avec la dose du dernier bilan ;
 * - `interdits` : besoin d'eau mais arrosage interdit toute la journée par l'arrêté sécheresse ;
 * - `reportes` : décision « reporter » (pluie acquise attendue) ;
 * - `aSurveiller` : décision « surveiller » (Critique prévu de J+3 à J+7, `echeance` = date de bascule), et
 *   tout espace au statut « A surveiller » sans autre décision : décision « rien » (réserve entamée, mais pas
 *   de passage en Critique prévu sur 7 jours : `sansBascule`) ou pas de prévision (`sansPrevision`). Ainsi,
 *   chaque espace compté « à surveiller » par le statut du bilan figure dans un groupe ;
 * - `sansPrevision` : espaces avec bilan mais sans décision (signalés, jamais classés « rien à faire ») ;
 * - `sansDonnee` : espaces sans bilan.
 * Seul un espace Optimal avec la décision « rien » n'apparaît dans aucun groupe. Les plages interdites
 * viennent de la décision, à défaut du niveau sécheresse de l'espace (arrosage sans prévision).
 */
export function repartirAFaire(capteurs, dateCalcul) {
  const groupes = { aArroser: [], interdits: [], reportes: [], aSurveiller: [], sansPrevision: [], sansDonnee: [] };
  for (const lecture of capteurs ?? []) {
    const decision = lecture.decision;
    if (!(lecture.statut in GRAVITE)) {
      groupes.sansDonnee.push({ lecture });
      continue;
    }
    if (!decision) {
      groupes.sansPrevision.push({ lecture });
      classerSelonStatut(groupes, lecture, dateCalcul, { sansPrevision: true });
      continue;
    }
    switch (decision.code) {
      case "arroser":
        groupes.aArroser.push({
          lecture, echeance: decision.date_limite ?? dateCalcul ?? null,
          dose: decision.dose_recommandee ?? lecture.dose_recommandee ?? null,
          plage: decision.plage_interdite ?? lecture.secheresse?.plage_interdite ?? null,
        });
        break;
      case "interdit":
        groupes.interdits.push({ lecture, motif: decision.texte });
        break;
      case "reporter":
        groupes.reportes.push({ lecture, echeance: decision.jour_pluie ?? null });
        break;
      case "surveiller":
        groupes.aSurveiller.push({ lecture, echeance: lecture.date_bascule ?? null });
        break;
      default:
        // « rien » (ou décision inconnue) : le statut du bilan décide s'il reste quelque chose à suivre
        classerSelonStatut(groupes, lecture, dateCalcul, { sansBascule: true });
        break;
    }
  }
  groupes.aArroser.sort(parEcheance("echeance"));
  groupes.reportes.sort(parEcheance("echeance"));
  groupes.aSurveiller.sort(parEcheance("echeance"));
  groupes.interdits.sort((a, b) => (GRAVITE[a.lecture.statut] - GRAVITE[b.lecture.statut])
    || a.lecture.nom.localeCompare(b.lecture.nom, "fr"));
  return groupes;
}

/** Lectures par gravité (Critique, A surveiller, Optimal, sans donnée), puis par nom. */
export function trierParGravite(capteurs) {
  return [...(capteurs ?? [])].sort((a, b) => ((GRAVITE[a.statut] ?? 3) - (GRAVITE[b.statut] ?? 3))
    || a.nom.localeCompare(b.nom, "fr"));
}

/** Réserve moyenne (%) des espaces dont le dernier bilan la donne ; null s'il n'y en a aucun. */
export function reserveMoyenne(capteurs) {
  const valeurs = (capteurs ?? []).map((c) => c.reserve_percent).filter((v) => typeof v === "number" && Number.isFinite(v));
  return valeurs.length ? valeurs.reduce((a, b) => a + b, 0) / valeurs.length : null;
}

// Du plus sévère au plus léger : ordre d'affichage de la synthèse sécheresse
export const ORDRE_NIVEAUX_VIGIEAU = ["crise", "alerte_renforcee", "alerte", "vigilance", "aucune", "inconnu"];

/** Niveaux VigiEau présents (nombre > 0) de la synthèse de GET /secheresse/etat, du plus sévère au plus léger. */
export function niveauxPresents(parNiveau) {
  const connus = ORDRE_NIVEAUX_VIGIEAU.filter((n) => (parNiveau?.[n] ?? 0) > 0);
  const autres = Object.keys(parNiveau ?? {}).filter((n) => !ORDRE_NIVEAUX_VIGIEAU.includes(n) && parNiveau[n] > 0);
  return [...connus, ...autres].map((niveau) => ({ niveau, nombre: parNiveau[niveau] }));
}

/** « 1 espace », « 3 espaces ». */
export const nombreEspaces = (n) => `${n} espace${n > 1 ? "s" : ""}`;
