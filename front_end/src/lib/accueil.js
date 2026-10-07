/**
 * Page d'accueil selon le rôle et accès rapides du tableau de bord (calculs purs, sans React),
 * testés par `npm run test:unitaires`.
 *
 * Une page n'est proposée que si son écran existe dans l'application (`disponible`) : tant que la carte
 * (piste F01), « Ma tournée » (F06) ou le bulletin (F07) ne sont pas livrés, l'accueil retombe sur le
 * tableau de bord et l'accès rapide ne pointe jamais vers une page introuvable. La piste qui livre un
 * écran passe son entrée à `disponible: true` et ajoute sa route dans App.jsx.
 */

export const PAGES = {
  tableauDeBord: { chemin: "/dashboard", libelle: "Tableau de bord", disponible: true },
  carte: { chemin: "/carte", libelle: "Carte du parc", description: "Espaces critiques repérés d'un coup d'œil", disponible: false },
  tournee: { chemin: "/tournee", libelle: "Ma tournée", description: "Arrosages du jour dans l'ordre de passage", disponible: false, permission: "interventions" },
  bulletin: { chemin: "/bulletin", libelle: "Bulletin du mois", description: "Les chiffres clés pour les élus", disponible: false },
  espaces: { chemin: "/espaces", libelle: "Espaces et zones", description: "Liste des espaces et niveaux VigiEau", disponible: true },
  rapports: { chemin: "/rapports", libelle: "Rapports", description: "Interventions et registre sécheresse", disponible: true },
};

/** Page d'accueil voulue pour chaque rôle (l'élu lit le bulletin, le technicien part en tournée). */
export const ACCUEIL_PAR_ROLE = {
  lecteur: "bulletin",
  technicien: "tournee",
  gestionnaire: "tableauDeBord",
  admin: "tableauDeBord",
};

// Ordre de l'accès rapide : les trois écrans de décision d'abord, puis les pages toujours présentes
const ORDRE_ACCES_RAPIDE = ["carte", "tournee", "bulletin", "espaces", "rapports"];

const permis = (page, user) => !page.permission || Boolean(user?.permissions?.includes(page.permission));

/** Chemin de la page d'accueil de l'utilisateur ; le tableau de bord si sa page n'existe pas encore. */
export function pageAccueil(user, pages = PAGES) {
  const cle = ACCUEIL_PAR_ROLE[user?.role] ?? "tableauDeBord";
  const page = pages[cle];
  return page?.disponible && permis(page, user) ? page.chemin : pages.tableauDeBord.chemin;
}

// Chemins qui ne sont pas une destination après connexion (l'accueil selon le rôle s'applique)
const HORS_DESTINATION = new Set(["/", "/login", "/register"]);

/**
 * Destination après la connexion : la page demandée avant la redirection vers la connexion (chemin interne
 * seulement : jamais « //autre-site » ni une URL complète), sinon l'accueil du rôle.
 */
export function destinationApresConnexion(user, demandee, pages = PAGES) {
  const interne = typeof demandee === "string" && demandee.startsWith("/") && !demandee.startsWith("//")
    && !demandee.includes("\\");
  return interne && !HORS_DESTINATION.has(demandee) ? demandee : pageAccueil(user, pages);
}

/** Entrées de l'accès rapide du tableau de bord : écrans livrés et permis au rôle, dans l'ordre. */
export function accesRapides(user, pages = PAGES) {
  return ORDRE_ACCES_RAPIDE
    .map((cle) => ({ cle, ...pages[cle] }))
    .filter((page) => page.disponible && permis(page, user));
}
