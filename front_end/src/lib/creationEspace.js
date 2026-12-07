/**
 * Création d'un espace en deux étapes : libellés des étapes et jauge de complétude (calculs purs, sans React),
 * testés par `npm run test:unitaires`.
 */
export const ETAPES_CREATION = ["L'essentiel", "Le terrain"];

// Informations qui rendent les conseils plus précis, avec leur poids (la position et le nom sont obligatoires)
const POIDS = {
  nom: 15, latitude: 15, longitude: 15,
  surface_m2: 15, type_sol: 15, ville: 5, date_plantation: 5,
  profondeur_racinaire: 5, reserve_utile_max: 5, coefficient_cultural: 5,
};

const renseigne = (valeur) => valeur !== undefined && valeur !== null && String(valeur).trim() !== "";

/** { pourcentage, message } : part pondérée des informations renseignées et encouragement associé. */
export function completudeFiche(valeurs = {}) {
  const total = Object.values(POIDS).reduce((a, b) => a + b, 0);
  const acquis = Object.entries(POIDS).reduce((somme, [cle, poids]) => somme + (renseigne(valeurs[cle]) ? poids : 0), 0);
  const pourcentage = Math.round((acquis / total) * 100);
  let message;
  if (!renseigne(valeurs.nom) || !renseigne(valeurs.latitude) || !renseigne(valeurs.longitude)) {
    message = "Nom et position pour commencer";
  } else if (!renseigne(valeurs.surface_m2) || !renseigne(valeurs.type_sol)) {
    message = "Surface et sol : doses en litres";
  } else if (pourcentage < 100) {
    message = "Très bonne fiche";
  } else {
    message = "Fiche parfaite !";
  }
  return { pourcentage, message };
}
