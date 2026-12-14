/**
 * Import du patrimoine depuis un tableur : contrôles avant envoi, résumés et filtres du rapport renvoyé par
 * POST /espaces-verts/import (calculs purs, sans React), testés par `npm run test:unitaires`.
 */
export const ETAPES_IMPORT = ["Le fichier", "L'aperçu", "Le bilan"];

// Mêmes limites que le serveur (domain/logic/import_espaces.py) : refus immédiat, sans envoi inutile
export const TAILLE_MAX_OCTETS = 2 * 1024 * 1024;
// Au-delà, le tableau de l'aperçu n'affiche que les premières lignes (les filtres restent complets)
export const LIGNES_AFFICHEES_MAX = 200;

const CLASSEUR = /\.(xlsx|xlsm|xls|ods|numbers)$/i;

export const pluriel = (n, singulier, plurielForme) => (Math.abs(n) <= 1 ? singulier : plurielForme);

/** Message d'erreur si le fichier ne peut pas être envoyé, sinon null. */
export function verifierFichier(fichier) {
  if (!fichier) return "Choisissez un fichier CSV.";
  if (CLASSEUR.test(fichier.name ?? "")) {
    return "Classeur détecté : enregistrez-le d'abord au format CSV (Fichier › Enregistrer sous › CSV UTF-8).";
  }
  if (fichier.size === 0) return "Le fichier est vide.";
  if (fichier.size > TAILLE_MAX_OCTETS) return "Fichier trop volumineux : 2 Mo au plus. Découpez-le en plusieurs fichiers.";
  return null;
}

const ENCODAGES = { "utf-8": "UTF-8", "windows-1252": "Windows-1252 (Excel)" };

/** « Encodage UTF-8, séparateur point-virgule, 5 colonnes reconnues. » */
export function descriptionFichier({ encodage, separateur, colonnes_reconnues: colonnes = {} }) {
  const n = Object.keys(colonnes).length;
  return `Encodage ${ENCODAGES[encodage] ?? encodage}, séparateur ${separateur}, ${n} ${pluriel(n, "colonne reconnue", "colonnes reconnues")}.`;
}

/** « 3 lignes lues : 2 prêtes à importer ; 1 avec erreur, non importée ; 1 à vérifier. » */
export function resumeApercu({ total, valides, avec_erreur: erreurs, avec_avertissement: avertissements }) {
  const parties = [`${valides} ${pluriel(valides, "prête", "prêtes")} à importer`];
  if (erreurs) parties.push(`${erreurs} avec erreur, non ${pluriel(erreurs, "importée", "importées")}`);
  if (avertissements) parties.push(`${avertissements} à vérifier`);
  return `${total} ${pluriel(total, "ligne lue", "lignes lues")} : ${parties.join(" ; ")}.`;
}

/** Libellé du bouton de validation : « Importer 2 espaces ». */
export const libelleValidation = (valides) => `Importer ${valides} ${pluriel(valides, "espace", "espaces")}`;

/** Bilan après validation : espaces créés et lignes restées dans le fichier. */
export function bilanImport({ crees, total }) {
  const restantes = total - crees;
  const titre = crees
    ? `${crees} ${pluriel(crees, "espace créé", "espaces créés")}. Les zones ont été recalculées.`
    : "Aucun espace créé.";
  if (!restantes) return { titre, detail: null };
  return {
    titre,
    detail: `${restantes} ${pluriel(restantes, "ligne non importée", "lignes non importées")} : corrigez le fichier puis `
      + "importez-le de nouveau ; les espaces déjà créés seront signalés comme doublons et ignorés.",
  };
}

export const FILTRES_LIGNES = [
  { cle: "toutes", libelle: "Toutes" },
  { cle: "erreurs", libelle: "Avec erreur" },
  { cle: "avertissements", libelle: "À vérifier" },
];

export function filtrerLignes(lignes, filtre) {
  if (filtre === "erreurs") return lignes.filter((l) => l.statut === "erreur");
  if (filtre === "avertissements") return lignes.filter((l) => l.avertissements.length > 0);
  return lignes;
}

/** Nombre de lignes par filtre, pour les libellés « Avec erreur (2) ». */
export const compterParFiltre = (lignes) =>
  Object.fromEntries(FILTRES_LIGNES.map(({ cle }) => [cle, filtrerLignes(lignes, cle).length]));

export const formaterScore = (score) => (typeof score === "number" ? `${Math.round(score * 100)} %` : "inconnue");

/** D'où vient la position de la ligne : le fichier, l'adresse géocodée (avec confiance), ou rien. */
export function libellePosition(ligne) {
  if (ligne.origine_position === "fichier") return "Coordonnées du fichier";
  if (ligne.origine_position === "geocodage") return `Adresse trouvée (confiance ${formaterScore(ligne.geocodage_score)})`;
  return "Sans position";
}

/** Phrase sur le géocodage, ou null s'il n'a pas servi. */
export function resumeGeocodage({ demandes, trouves, indisponible }) {
  if (!demandes) return null;
  if (indisponible) {
    return "Géocodage des adresses momentanément indisponible : les lignes sans coordonnées ne peuvent pas être "
      + "importées pour l'instant. Réessayez plus tard, ou ajoutez latitude et longitude au fichier.";
  }
  return `${trouves} ${pluriel(trouves, "adresse trouvée", "adresses trouvées")} sur ${demandes}.`;
}
