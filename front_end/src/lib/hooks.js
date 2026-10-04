import { useCallback, useEffect, useRef, useState } from "react";

/** Titre de l'onglet du navigateur (WCAG 2.4.2 : chaque page a un titre qui la décrit). */
export function useTitrePage(titre) {
  useEffect(() => {
    document.title = titre ? `${titre} · GreenGuard` : "GreenGuard";
  }, [titre]);
}

const visible = () => document.visibilityState === "visible";

/**
 * Instant courant (Date), mis à jour automatiquement sans recharger la page.
 * `intervalleMs` : 1000 pour un affichage à la seconde, 60000 (défaut) pour l'heure ou « il y a 3 min ».
 * Le battement est aligné sur le changement de seconde / minute (l'heure affichée bascule au bon
 * moment, la date du jour à minuit) ; aucun rendu tant que l'onglet est masqué, rattrapage immédiat
 * à son retour ; minuterie nettoyée à la destruction du composant.
 */
export function useHorloge(intervalleMs = 60000) {
  const [maintenant, setMaintenant] = useState(() => new Date());

  useEffect(() => {
    let minuterie;
    const planifier = () => {
      clearTimeout(minuterie);
      // +20 ms : on se réveille juste après le changement de seconde / minute, jamais juste avant
      const attente = intervalleMs - (Date.now() % intervalleMs) + 20;
      minuterie = setTimeout(() => {
        setMaintenant(new Date());
        planifier();
      }, attente);
    };
    const surVisibilite = () => {
      clearTimeout(minuterie);
      if (visible()) {
        setMaintenant(new Date());
        planifier();
      }
    };
    if (visible()) planifier();
    document.addEventListener("visibilitychange", surVisibilite);
    return () => {
      clearTimeout(minuterie);
      document.removeEventListener("visibilitychange", surVisibilite);
    };
  }, [intervalleMs]);

  return maintenant;
}

/**
 * Nom de l'erreur d'une requête abandonnée faute de réponse dans le délai (DOMException « TimeoutError »).
 * Une requête ainsi abandonnée est un ÉCHEC à signaler, contrairement à l'annulation au démontage.
 */
export const DELAI_DEPASSE = "TimeoutError";

/**
 * Vrai si l'erreur vient de l'annulation volontaire de la requête (composant démonté) : rien à afficher.
 * Faux pour un délai dépassé (requête sans réponse), qui doit être signalé comme un échec.
 */
export function estAnnulation(err, signal) {
  if (signal?.aborted) return signal.reason?.name !== DELAI_DEPASSE;
  return err?.name === "AbortError";
}

/**
 * Actualise des données de l'API : tout de suite, puis toutes les `intervalleMs` tant que l'onglet est
 * visible, et immédiatement au retour sur l'onglet (visibilitychange) ou dans la fenêtre (focus).
 * - Jamais deux actualisations simultanées ; une demande explicite (fonction renvoyée) arrivée pendant
 *   une actualisation en cours est mémorisée et relancée à sa fin : une donnée écrite entre-temps
 *   (arrosage enregistré, notification lue) n'est jamais masquée par une réponse partie avant.
 * - Chaque actualisation a un délai maximal (`delaiMaxMs`, 15 s par défaut, toujours inférieur à
 *   l'intervalle) : une requête restée sans réponse est abandonnée (signal annulé avec une
 *   DOMException « TimeoutError ») et le verrou libéré, pour que les tentatives suivantes aient lieu.
 * `actualiser(signal)` gère ses propres erreurs et ignore celles où `estAnnulation(err, signal)` est vrai
 * (démontage) ; un délai dépassé lui parvient comme une erreur ordinaire, à afficher comme un échec.
 */
export function useActualisationPeriodique(actualiser, intervalleMs, { delaiMaxMs = 15000 } = {}) {
  const actualiserRef = useRef(actualiser);
  const demanderRef = useRef(() => Promise.resolve());
  useEffect(() => {
    actualiserRef.current = actualiser;
  }, [actualiser]);

  useEffect(() => {
    const demontage = new AbortController();
    const delai = Math.min(delaiMaxMs, Math.max(1000, intervalleMs - 1000));
    let enCours = null; // promesse de l'actualisation en cours
    let enAttente = null; // promesse de l'actualisation demandée pendant celle en cours
    let dernierRetour = 0;

    const executer = async () => {
      // Signal propre à cette requête : annulé au démontage (AbortError) ou au délai dépassé (TimeoutError)
      const requete = new AbortController();
      const surDemontage = () => requete.abort(demontage.signal.reason);
      demontage.signal.addEventListener("abort", surDemontage);
      let minuterie;
      const delaiDepasse = new Promise((resoudre) => {
        minuterie = setTimeout(() => {
          requete.abort(new DOMException("Le serveur ne répond pas dans le délai.", DELAI_DEPASSE));
          resoudre();
        }, delai);
      });
      try {
        // Le verrou est libéré au délai même si `actualiser` ignore le signal
        await Promise.race([Promise.resolve(actualiserRef.current(requete.signal)).catch(() => {}), delaiDepasse]);
      } finally {
        clearTimeout(minuterie);
        demontage.signal.removeEventListener("abort", surDemontage);
      }
    };

    const lancer = () => {
      if (demontage.signal.aborted) return Promise.resolve();
      if (enCours) return enCours;
      enCours = executer().finally(() => {
        enCours = null;
      });
      return enCours;
    };

    // Demande explicite : si une actualisation est en cours, une seule autre est relancée à sa fin
    const demander = () => {
      if (demontage.signal.aborted) return Promise.resolve();
      if (!enCours) return lancer();
      if (!enAttente) {
        enAttente = enCours.then(() => {
          enAttente = null;
          return lancer();
        });
      }
      return enAttente;
    };

    // Le retour sur l'onglet déclenche souvent visibilitychange ET focus : une seule actualisation
    const auRetour = () => {
      if (!visible() || Date.now() - dernierRetour < 1000) return;
      dernierRetour = Date.now();
      lancer();
    };
    demanderRef.current = demander;
    lancer();
    const minuterie = setInterval(() => {
      if (visible()) lancer();
    }, intervalleMs);
    document.addEventListener("visibilitychange", auRetour);
    window.addEventListener("focus", auRetour);
    return () => {
      demontage.abort();
      clearInterval(minuterie);
      document.removeEventListener("visibilitychange", auRetour);
      window.removeEventListener("focus", auRetour);
      demanderRef.current = () => Promise.resolve();
    };
  }, [intervalleMs, delaiMaxMs]);

  return useCallback(() => demanderRef.current(), []);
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
