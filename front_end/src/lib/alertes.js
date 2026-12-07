/**
 * Centre d'alertes : regroupement par zone, libellés des types et des actions (calculs purs, sans React),
 * testés par `npm run test:unitaires`.
 *
 * Les champs viennent de GET /notifications/ : `zone` (zone saisie sur l'espace, sinon sa zone intelligente),
 * `espace_id`, `espace_nom`, `action_possible` (« planifier_arrosage », « voir » ou null), `arrosage_en_attente`,
 * `reporte_jusqu_au`, `is_read`, `created_at`.
 */
import { enDate, formaterMoment } from "./temps.js";

export const PLANIFIER_ARROSAGE = "planifier_arrosage";

/** Événement émis après une action sur les notifications : la cloche de l'en-tête se relit aussitôt. */
export const NOTIFICATIONS_MODIFIEES = "greenguard:notifications-modifiees";

export const SANS_ZONE = "Sans zone";
export const INFORMATIONS = "Informations générales";

/** Type d'alerte → libellé et ton de badge. */
export const TYPES_ALERTE = {
  stress_hydrique: { libelle: "Réserve critique", ton: "danger" },
  arrosage_a_prevoir: { libelle: "Arrosage à prévoir", ton: "alerte" },
  niveau_secheresse: { libelle: "Niveau sécheresse", ton: "alerte" },
  zones_modifiees: { libelle: "Zones mises à jour", ton: "info" },
};
export const typeAlerte = (type) => TYPES_ALERTE[type] ?? { libelle: "Information", ton: "neutre" };

const comparerTexte = (a, b) => a.localeCompare(b, "fr", { sensitivity: "base" });

/**
 * Groupes affichés : une zone par groupe (ordre alphabétique), puis les alertes d'espaces sans zone, puis les
 * informations sans espace. Dans un groupe, l'ordre reçu est conservé (les plus récentes d'abord).
 * Renvoie [{ cle, titre, notifications, nonLues }].
 */
export function regrouperParZone(notifications = []) {
  const groupes = new Map();
  for (const notification of notifications) {
    const titre = notification.espace_id == null ? INFORMATIONS : notification.zone?.trim() || SANS_ZONE;
    if (!groupes.has(titre)) groupes.set(titre, []);
    groupes.get(titre).push(notification);
  }
  const rang = (titre) => (titre === INFORMATIONS ? 2 : titre === SANS_ZONE ? 1 : 0);
  return [...groupes.entries()]
    .sort(([a], [b]) => rang(a) - rang(b) || comparerTexte(a, b))
    .map(([titre, liste]) => ({
      cle: titre,
      titre,
      notifications: liste,
      nonLues: liste.filter((n) => !n.is_read).length,
    }));
}

export const compterNonLues = (notifications = []) => notifications.filter((n) => !n.is_read).length;

/** Vrai si l'alerte est encore masquée par « Reporter 24 h » à l'instant `maintenant`. */
export function estReportee(notification, maintenant = new Date()) {
  if (!notification?.reporte_jusqu_au) return false;
  const fin = enDate(notification.reporte_jusqu_au);
  return !Number.isNaN(fin.getTime()) && fin.getTime() > maintenant.getTime();
}

/** « Reportée jusqu'à 14 h 05 », « Reportée jusqu'au 8 oct. à 9 h 00 » (avance avec `maintenant`). */
export function libelleReport(iso, maintenant = new Date()) {
  const moment = formaterMoment(iso, maintenant);
  if (!moment) return "Reportée";
  return moment.startsWith("le ") ? `Reportée jusqu'au ${moment.slice(3)}` : `Reportée jusqu'${moment.startsWith("à") ? "" : "à "}${moment}`;
}

/** « 3 alertes, dont 1 non lue » (résumé annoncé en tête de page). */
export function resumeAlertes(notifications = []) {
  const total = notifications.length;
  if (total === 0) return "Aucune alerte.";
  const nonLues = compterNonLues(notifications);
  const alertes = `${total} alerte${total > 1 ? "s" : ""}`;
  if (nonLues === 0) return `${alertes}, toutes lues.`;
  return `${alertes}, dont ${nonLues} non lue${nonLues > 1 ? "s" : ""}.`;
}
