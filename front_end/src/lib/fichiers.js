/**
 * Enregistre un fichier reçu de l'API (`request(…, { fichier: true })` renvoie { blob, nom }) : le nom proposé
 * par le serveur, sinon `nomParDefaut`. L'URL temporaire est libérée après le début du téléchargement (la
 * libérer aussitôt après le clic interrompt le téléchargement dans certains navigateurs).
 */
export function enregistrerFichier({ blob, nom }, nomParDefaut = "export.csv") {
  const lien = document.createElement("a");
  lien.href = URL.createObjectURL(blob);
  lien.download = nom ?? nomParDefaut;
  lien.click();
  setTimeout(() => URL.revokeObjectURL(lien.href), 1000);
}
