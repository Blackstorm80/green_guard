import { useCallback, useEffect, useState } from "react";

/** Titre de l'onglet du navigateur (WCAG 2.4.2 : chaque page a un titre qui la décrit). */
export function useTitrePage(titre) {
  useEffect(() => {
    document.title = titre ? `${titre} · GreenGuard` : "GreenGuard";
  }, [titre]);
}

/**
 * Instant courant, mis à jour automatiquement (sans recharger la page) au changement de seconde
 * ou de minute selon `intervalleMs`. En pause quand l'onglet est masqué, rattrapé dès son retour.
 */
export function useHorloge(intervalleMs = 60000) {
  const [maintenant, setMaintenant] = useState(() => new Date());

  useEffect(() => {
    let minuterie;
    const planifier = () => {
      // Aligné sur le prochain changement de seconde / minute, pour que l'affichage bascule au bon moment
      const attente = intervalleMs - (Date.now() % intervalleMs) + 20;
      minuterie = setTimeout(() => {
        setMaintenant(new Date());
        planifier();
      }, attente);
    };
    const surVisibilite = () => {
      clearTimeout(minuterie);
      if (document.visibilityState === "visible") {
        setMaintenant(new Date());
        planifier();
      }
    };
    planifier();
    document.addEventListener("visibilitychange", surVisibilite);
    return () => {
      clearTimeout(minuterie);
      document.removeEventListener("visibilitychange", surVisibilite);
    };
  }, [intervalleMs]);

  return maintenant;
}

/**
 * Charge une ressource de l'API : état de chargement, erreur lisible, rechargement,
 * annulation automatique si le composant est démonté (AbortController).
 * `charger` reçoit le signal d'annulation et doit être stable (fonction de module ou useCallback).
 */
export function useRequete(charger, valeurInitiale = null) {
  const [donnees, setDonnees] = useState(valeurInitiale);
  const [chargement, setChargement] = useState(true);
  const [erreur, setErreur] = useState(null);
  const [version, setVersion] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    charger(controller.signal)
      .then((resultat) => {
        setDonnees(resultat);
        setErreur(null);
      })
      .catch((err) => {
        if (err.name !== "AbortError") setErreur(err.message || "Erreur de chargement.");
      })
      .finally(() => {
        if (!controller.signal.aborted) setChargement(false);
      });
    return () => controller.abort();
  }, [charger, version]);

  const recharger = useCallback(() => setVersion((v) => v + 1), []);
  return { donnees, setDonnees, chargement, erreur, recharger };
}
