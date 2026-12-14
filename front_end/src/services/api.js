const BASE_URL = import.meta.env.VITE_API_URL || "http://localhost:8000/api/v1";

/** Événement émis sur toute réponse 401 : AuthContext déconnecte et redirige. */
export const SESSION_EXPIREE = "greenguard:session-expiree";

export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

/** Transforme une erreur FastAPI (texte ou liste Pydantic 422) en message lisible. */
function messageErreur(detail, status) {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((e) => {
        const champ = Array.isArray(e.loc) ? e.loc.filter((p) => p !== "body").join(".") : "";
        return champ ? `${champ} : ${e.msg}` : e.msg;
      })
      .join(" ; ");
  }
  return `Erreur ${status}`;
}

/**
 * Session : cookie httpOnly posé par le serveur (illisible par JavaScript, donc à l'abri d'un vol par XSS).
 * X-Requested-With est exigé par l'API pour toute écriture authentifiée par cookie (protection CSRF).
 */
async function request(path, { method = "GET", body, form, multipart, signalerExpiration = true, signal, fichier = false } = {}) {
  const headers = { "X-Requested-With": "greenguard" };

  let payload;
  if (form) {
    headers["Content-Type"] = "application/x-www-form-urlencoded";
    payload = new URLSearchParams(form);
  } else if (multipart) {
    // FormData (envoi de fichier) : aucun Content-Type imposé, le navigateur pose multipart/form-data et sa
    // frontière (boundary), sans laquelle le serveur ne saurait pas découper le corps
    payload = multipart;
  } else if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }

  let response;
  try {
    response = await fetch(`${BASE_URL}${path}`, { method, headers, body: payload, signal, credentials: "include" });
  } catch (err) {
    // Requête abandonnée faute de réponse (délai de useActualisationPeriodique) : un échec à afficher
    if (signal?.aborted && signal.reason?.name === "TimeoutError") {
      throw new ApiError("Le serveur ne répond pas. Vérifiez votre connexion.", 0);
    }
    if (err.name === "AbortError") throw err;
    throw new ApiError("Serveur injoignable. Vérifiez votre connexion.", 0);
  }

  if (response.status === 401 && signalerExpiration) {
    window.dispatchEvent(new Event(SESSION_EXPIREE));
  }
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new ApiError(messageErreur(data.detail, response.status), response.status);
  }
  if (fichier) return { blob: await response.blob(), nom: nomFichier(response.headers.get("Content-Disposition")) };
  return response.status === 204 ? null : response.json();
}

/** Nom proposé par le serveur (Content-Disposition), sinon null. */
function nomFichier(disposition) {
  const trouve = /filename="([^"]+)"/.exec(disposition ?? "");
  return trouve ? trouve[1] : null;
}

const query = (params) => {
  const qs = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (Array.isArray(v)) v.forEach((x) => qs.append(k, x));
    else if (v !== undefined && v !== null) qs.append(k, v);
  });
  const s = qs.toString();
  return s ? `?${s}` : "";
};

export const api = {
  // --- AUTHENTIFICATION & UTILISATEURS ---
  // Le jeton renvoyé dans le corps (pour Swagger/scripts) est volontairement ignoré : seul le cookie sert.
  login: (email, password) =>
    request("/auth/login", { method: "POST", form: { username: email, password }, signalerExpiration: false }),
  // Provisoire : l'inscription crée une nouvelle organisation dont le compte est administrateur
  register: ({ name, email, password, organisation }) =>
    request("/auth/register", {
      method: "POST",
      body: { name, email, password, organisation: organisation || undefined },
      signalerExpiration: false,
    }),
  // Vérification de session au chargement : un 401 signifie simplement « non connecté »
  getCurrentUser: (signal) => request("/users/me", { signal, signalerExpiration: false }),
  logout: () => request("/auth/logout", { method: "POST", signalerExpiration: false }),

  // --- ORGANISATION & MEMBRES ---
  getOrganisation: (signal) => request("/organisations/moi", { signal }),
  updateOrganisation: (data) => request("/organisations/moi", { method: "PUT", body: data }),
  getMembres: (signal) => request("/organisations/moi/membres", { signal }),
  updateMembre: (id, data) => request(`/organisations/moi/membres/${id}`, { method: "PUT", body: data }),

  // --- DASHBOARD & CAPTEURS ---
  // Chaque lecture porte dose_recommandee {mm, litres|null, minutes|null} (bilan FAO-56 seulement)
  getDashboardStats: (espaceIds = [], signal) =>
    request(`/capteurs/dashboard${query({ espace_ids: espaceIds })}`, { signal }),
  // Lecture seule (POST pour le corps) : statut, phrase « pourquoi » calculée sur les bilans, conseil d'arrosage
  diagnostiquerEspace: (espaceId, signal) =>
    request("/health/diagnostic", { method: "POST", body: { espace_id: espaceId }, signal }),

  // --- ESPACES VERTS ---
  getEspacesVerts: (signal) => request("/espaces-verts/", { signal }),
  getEspaceVertById: (id, signal) => request(`/espaces-verts/${id}`, { signal }),
  createEspace: (data) => request("/espaces-verts/", { method: "POST", body: data }),
  updateEspace: (id, data) => request(`/espaces-verts/${id}`, { method: "PUT", body: data }),
  // Archivage (gestionnaire, admin) : l'espace sort des listes et des calculs, son historique est conservé
  archiverEspace: (id) => request(`/espaces-verts/${id}`, { method: "DELETE" }),
  getEspacesArchives: (signal) => request("/espaces-verts/archives", { signal }),
  restaurerEspace: (id) => request(`/espaces-verts/${id}/restaurer`, { method: "POST" }),
  // Suppression définitive (admin, espace archivé) : confirmée par le nom exact de l'espace
  supprimerEspaceDefinitivement: (id, confirmation) =>
    request(`/espaces-verts/${id}${query({ definitif: true, confirmation })}`, { method: "DELETE" }),
  // Import du patrimoine depuis un tableur CSV (gestionnaire, admin). mode=apercu : rien n'est écrit, rapport
  // ligne par ligne ; mode=validation : création des lignes valides (le même fichier est renvoyé)
  telechargerModeleImport: () => request("/espaces-verts/import/modele.csv", { fichier: true }),
  importerEspaces: (fichierCsv, mode = "apercu") => {
    const donnees = new FormData();
    donnees.append("fichier", fichierCsv);
    return request(`/espaces-verts/import${query({ mode })}`, { method: "POST", multipart: donnees });
  },
  // Historique des bilans hydriques et de leurs termes (FAO-56), par date croissante ; jours ≤ 365
  getBilansEspace: (id, jours = 30, signal) => request(`/espaces-verts/${id}/bilans${query({ jours })}`, { signal }),
  // Prévision J..J+7 : réserve projetée, dates de bascule, décision (409 sans bilan récent, 502 sans météo)
  getPrevisionEspace: (id, signal) => request(`/espaces-verts/${id}/prevision`, { signal }),

  // --- ZONES INTELLIGENTES ---
  getZones: (signal) => request("/zones/", { signal }),
  rebuildZones: () => request("/zones/clustering/rebuild", { method: "POST" }),
  getReglagesZones: (signal) => request("/organisations/moi/zones", { signal }),
  updateReglagesZones: (reglages) => request("/organisations/moi/zones", { method: "PUT", body: reglages }),

  // --- INTERVENTIONS ---
  getInterventionsUrgentes: (limit = 5, signal) => request(`/interventions/urgent${query({ limit })}`, { signal }),
  getInterventions: (espaceId, signal) => request(`/interventions/${query({ espace_id: espaceId })}`, { signal }),
  // Arrosage terminé avec volume_eau_l (créé avec statut « terminee » ou terminé par PUT) : compté aussitôt
  // dans le bilan (arrosage_compte_mm en retour) ; 422 si la surface de l'espace est inconnue ;
  // 409 si l'arrêté sécheresse l'interdit (detail : motif), sauf dérogation (secheresse_derogation en retour).
  createIntervention: (data) => request("/interventions/", { method: "POST", body: data }),
  updateIntervention: (id, data) => request(`/interventions/${id}`, { method: "PUT", body: data }),

  // --- MODE SÉCHERESSE (VigiEau) ---
  // Niveau du jour par espace (par priorité d'arrosage) et synthèse ; « inconnu » si VigiEau n'a pas répondu
  getEtatSecheresse: (signal) => request("/secheresse/etat", { signal }),
  actualiserSecheresse: () => request("/secheresse/actualiser", { method: "POST" }),
  // Registre CSV des arrosages (gestionnaire, administrateur, lecteur) : { blob, nom }
  telechargerRegistreSecheresse: ({ du, au } = {}) =>
    request(`/secheresse/registre${query({ du: du || undefined, au: au || undefined })}`, { fichier: true }),
  getReglesSecheresse: (signal) => request("/organisations/moi/secheresse", { signal }),
  updateReglesSecheresse: (regles) => request("/organisations/moi/secheresse", { method: "PUT", body: regles }),

  // --- NOTIFICATIONS (alertes actionnables) ---
  // Chaque notification porte espace_nom, zone (regroupement), action_possible (« planifier_arrosage », « voir »
  // ou null), arrosage_en_attente et reporte_jusqu_au. Les alertes reportées sont omises sauf `reportees: true`.
  getNotifications: (signal, { reportees = false } = {}) =>
    request(`/notifications/${query({ reportees: reportees || undefined })}`, { signal }),
  markNotificationAsRead: (id) => request(`/notifications/${id}/mark-as-read`, { method: "POST" }),
  toutMarquerLu: () => request("/notifications/tout-marquer-lu", { method: "POST" }),
  // Crée l'arrosage planifié avec la dose recommandée (technicien et plus) : { intervention, notification } ;
  // 409 (motif dans le message) si l'action n'est plus proposée ou si l'arrêté sécheresse l'interdit
  planifierDepuisNotification: (id) => request(`/notifications/${id}/planifier`, { method: "POST" }),
  // Masque l'alerte 24 h (et les autres alertes d'arrosage du même espace) : { notification, reportees }
  reporterNotification: (id) => request(`/notifications/${id}/reporter`, { method: "POST" }),

  // --- PRÉFÉRENCES PERSONNELLES ---
  updatePreferences: (preferences) => request("/users/me/preferences", { method: "PUT", body: preferences }),
  // Lien de désabonnement d'un e-mail (sans session) : le jeton signé tient lieu d'autorisation
  seDesabonner: (jeton) =>
    request("/notifications/desabonnement", { method: "POST", body: { jeton }, signalerExpiration: false }),

  // --- CATALOGUES ---
  getCataloguePlantes: (signal) => request("/catalogue/plantes", { signal }),
  getCatalogueAuxiliaires: (signal) => request("/catalogue/auxiliaires", { signal }),

  // --- MÉTÉO (source unique : backend Open-Meteo) ---
  getMeteoByCoords: (lat, lon, signal) => request(`/meteo/actuelle${query({ lat, lon })}`, { signal }),
  getMeteo: (ville, signal) => request(`/meteo/${encodeURIComponent(ville)}`, { signal }),
};
