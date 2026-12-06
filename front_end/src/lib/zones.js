/**
 * Zones intelligentes : libellés des critères et résumé des réglages (calculs purs, sans React), testés par
 * `npm run test:unitaires`. Miroir de back_end/domain/logic/zones.py.
 */
export const CRITERES_ZONES = [
  { cle: "source_eau", libelle: "Source d'eau" },
  { cle: "sol", libelle: "Type de sol" },
  { cle: "exposition", libelle: "Exposition" },
  { cle: "besoin_eau", libelle: "Besoin en eau" },
];

const formatKm = (km) => Number(km).toLocaleString("fr-FR", { maximumFractionDigits: 1 });

/** Phrase courte qui décrit le regroupement en vigueur. */
export function resumeReglagesZones(reglages) {
  if (!reglages) return "";
  const base = reglages.mode === "fixe"
    ? `${reglages.nombre_zones} zone(s) au plus`
    : `Espaces regroupés dans un rayon de ${formatKm(reglages.rayon_max_km)} km`;
  const libelles = CRITERES_ZONES.filter((c) => reglages.criteres?.includes(c.cle)).map((c) => c.libelle.toLowerCase());
  const criteres = libelles.length ? `, séparés par ${libelles.join(", ")}` : "";
  const auto = reglages.recalcul_auto ? " Recalcul automatique." : " Recalcul manuel uniquement.";
  return `${base}${criteres}.${auto}`;
}
