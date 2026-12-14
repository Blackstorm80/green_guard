import { useCallback, useEffect, useMemo, useState } from "react";
import { Activity, AlertTriangle, CalendarClock, CheckCircle, Clock, Cpu, RefreshCw, Sun, Thermometer } from "lucide-react";
import { api } from "../../services/api";
import { useAuth } from "../../context/AuthContext";
import { estAnnulation, useActualisationPeriodique, useHorloge, useTitrePage } from "../../lib/hooks";
import { enDate, formaterDateHeureLongue, formaterDuree, formaterHeureLisible, formaterHeureSecondes, formaterIlYa } from "../../lib/temps";
import { avertissementSecheresse, peut } from "../../lib/referentiels";
import { formaterDose, formaterNombre } from "../../lib/carnet";
import { repartirAFaire } from "../../lib/tableauDeBord";
import { Alert } from "../../components/ui/Card";
import { Button } from "../../components/ui/Button";
import { Horodatage } from "../../components/ui/Horodatage";
import { ModaleArrosage } from "../../components/interventions/ModaleArrosage";
import {
  AccesRapides, AFaireAujourdhui, EtatEspaces, IndicateursCles, SyntheseSecheresse,
} from "./sectionsTableauDeBord";
import { PremiersPas } from "./PremiersPas";

const INTERVALLE_RAFRAICHISSEMENT_MS = 30000;
// Une actualisation plus courte n'affiche pas « Actualisation… » (pas de clignotement toutes les 30 s)
const DELAI_LIBELLE_ACTUALISATION_MS = 800;
// Au-delà, les données affichées sont signalées comme anciennes (l'actualisation automatique a dû échouer)
const DONNEES_ANCIENNES_MS = 2 * 60 * 1000;
// Le bilan est recalculé chaque heure par le worker : au-delà de deux cycles manqués, les mesures sont en retard
const MESURES_EN_RETARD_MS = 2 * 60 * 60 * 1000;

/** Aide du champ volume : dose recommandée (mm, litres, minutes) calculée par le bilan ou la prévision. */
function aideDose(dose) {
  if (!dose) return "Aucune dose calculée pour cet espace (bilan hydrique pas encore disponible).";
  if (dose.litres === null) {
    return `Dose recommandée : ${formaterNombre(dose.mm, 1)} mm. Renseignez la surface de l'espace pour l'obtenir en litres.`;
  }
  return `Dose recommandée pour remplir la réserve : ${formaterDose(dose)}. Modifiable.`;
}

/** Instant du dernier calcul des mesures (le plus récent des espaces), ou null s'il n'y en a aucun. */
function dernierCalcul(capteurs) {
  const instants = capteurs
    .map((c) => (c.timestamp ? enDate(c.timestamp).getTime() : NaN))
    .filter((t) => !Number.isNaN(t));
  return instants.length ? new Date(Math.max(...instants)) : null;
}

/**
 * Fraîcheur des données, en deux informations distinctes :
 * - l'affichage : « Données mises à jour il y a X », qui avance seul chaque seconde (horloge locale au
 *   composant, pour ne pas redessiner tout le tableau de bord), signalé par un pictogramme et un texte
 *   (pas seulement une couleur) quand il date de plus de 2 min ou que la dernière actualisation a échoué ;
 * - les mesures : « Mesures calculées à 14 h 00 », heure du dernier calcul horaire du bilan.
 * Aucune région live : le libellé change chaque seconde sans être annoncé (l'échec l'est, par l'alerte).
 * Le bouton Actualiser n'est jamais désactivé : désactiver l'élément qui a le focus le renverrait sur
 * <body> à chaque actualisation automatique. Son nom reste stable, l'état est porté par aria-busy et
 * par le texte visible « Actualisation… » ; un clic pendant une actualisation en cours est sans effet.
 */
function IndicateurFraicheur({ derniereMaj, echec, actualisation, calcul, onActualiser }) {
  const maintenant = useHorloge(1000);
  const age = derniereMaj ? maintenant - derniereMaj : 0;
  const anciennes = Boolean(derniereMaj) && (echec || age > DONNEES_ANCIENNES_MS);
  const mesuresEnRetard = calcul && maintenant - calcul > MESURES_EN_RETARD_MS;
  const [lente, setLente] = useState(false);
  useEffect(() => {
    if (!actualisation) return undefined;
    const minuterie = setTimeout(() => setLente(true), DELAI_LIBELLE_ACTUALISATION_MS);
    return () => {
      clearTimeout(minuterie);
      setLente(false);
    };
  }, [actualisation]);
  return (
    <div className="flex flex-wrap items-center gap-2 normal-case tracking-normal font-medium">
      <span
        className={`flex items-center gap-2 px-3 py-1 rounded border ${anciennes ? "bg-warning-soft border-warning text-warning" : "bg-surface-raised border-line-strong text-fg"}`}
      >
        {anciennes ? <AlertTriangle size={12} aria-hidden /> : <Clock size={12} aria-hidden />}
        {derniereMaj ? (
          <>
            <span>
              {anciennes ? "Données non actualisées depuis " : "Données mises à jour "}
              <time dateTime={derniereMaj.toISOString()} title={`Dernière actualisation réussie à ${formaterHeureSecondes(derniereMaj)}`}>
                {anciennes ? formaterDuree(age) : formaterIlYa(derniereMaj, maintenant, { secondes: true })}
              </time>
              {echec && " : nouvelle tentative…"}
            </span>
            {/* L'infobulle n'est atteignable ni au clavier ni au toucher : heure exacte aussi en texte accessible */}
            <span className="sr-only">(dernière actualisation réussie le {formaterDateHeureLongue(derniereMaj)})</span>
          </>
        ) : (
          <span>{echec ? "Données indisponibles : nouvelle tentative…" : "Données pas encore chargées"}</span>
        )}
      </span>
      {calcul && (
        <span className={`flex items-center gap-2 px-3 py-1 rounded border ${mesuresEnRetard ? "bg-warning-soft border-warning text-warning" : "border-line text-fg-soft"}`}>
          {mesuresEnRetard ? <AlertTriangle size={12} aria-hidden /> : <CalendarClock size={12} aria-hidden />}
          <span>
            Mesures calculées{" "}
            <Horodatage valeur={calcul} maintenant={maintenant} format="moment" />
            {mesuresEnRetard && ` (en retard : calcul attendu chaque heure)`}
          </span>
        </span>
      )}
      {/* Place réservée (invisible hors chargement) : la barre ne saute pas toutes les 30 s */}
      <span className={lente ? "text-fg-muted" : "invisible"} aria-hidden={!lente}>Actualisation…</span>
      <button
        type="button"
        onClick={() => {
          if (!actualisation) onActualiser();
        }}
        aria-busy={actualisation}
        aria-label="Actualiser les données du tableau de bord"
        title="Actualiser"
        className="rounded p-1.5 text-fg-muted hover:bg-surface-raised hover:text-fg"
      >
        <RefreshCw size={14} aria-hidden className={actualisation ? "animate-spin" : ""} />
      </button>
    </div>
  );
}


/**
 * Tableau de bord orienté décision : « À faire aujourd'hui » (prévision à 7 jours corrigée par le mode
 * sécheresse), synthèse sécheresse (VigiEau), indicateurs clés, accès rapide et état de chaque espace.
 * Données réelles seulement : un bloc sans donnée n'est pas affiché, un échec est signalé comme tel.
 * Le bandeau canicule viendra avec la piste back qui détecte les épisodes de chaleur (B09).
 */
export default function HomeTableauDeBord() {
  useTitrePage("Tableau de bord");
  const { user } = useAuth();
  const peutIntervenir = peut(user, "interventions");
  const [dashboard, setDashboard] = useState(null);
  const [secheresse, setSecheresse] = useState(null);
  const [echecSecheresse, setEchecSecheresse] = useState(false);
  // Instant de la dernière actualisation RÉUSSIE (et non une heure figée en texte), conservé en cas d'échec
  const [derniereMaj, setDerniereMaj] = useState(null);
  const [echec, setEchec] = useState(false);
  const [actualisation, setActualisation] = useState(false);
  const [loading, setLoading] = useState(true);
  // Horloge à la minute : heures des mesures par espace (« il y a 12 min »), heure du relevé VigiEau
  const maintenant = useHorloge(60000);
  const [feedback, setFeedback] = useState(null);
  const [actionEnCours, setActionEnCours] = useState(null);
  const [arrosage, setArrosage] = useState(null);

  const charger = useCallback(async (signal) => {
    setActualisation(true);
    // Synthèse sécheresse en parallèle : son échec ne prive pas le tableau de bord, et inversement
    const [tableau, etat] = await Promise.allSettled([api.getDashboardStats([], signal), api.getEtatSecheresse(signal)]);
    // Composant démonté : rien à mettre à jour. Une requête sans réponse (délai dépassé) est un échec.
    if (signal.aborted && estAnnulation(signal.reason, signal)) return;
    if (etat.status === "fulfilled") {
      setSecheresse(etat.value);
      setEchecSecheresse(false);
    } else {
      setEchecSecheresse(true);
    }
    if (tableau.status === "fulfilled") {
      setDashboard(tableau.value);
      setDerniereMaj(new Date());
      setEchec(false);
    } else {
      setEchec(true);
    }
    setLoading(false);
    setActualisation(false);
  }, []);

  // Toutes les 30 s onglet visible, et immédiatement au retour sur l'onglet ou dans la fenêtre
  const actualiser = useActualisationPeriodique(charger, INTERVALLE_RAFRAICHISSEMENT_MS);

  const capteurs = useMemo(() => dashboard?.capteurs ?? [], [dashboard]);
  const dateCalcul = dashboard?.date_calcul;
  const groupes = useMemo(() => repartirAFaire(capteurs, dateCalcul), [capteurs, dateCalcul]);

  const declencherIntervention = async (lecture, action) => {
    setFeedback(null);
    if (action.type === "arrosage") {
      // Dose projetée à la date limite (décision « arroser »), sinon celle du dernier bilan
      const element = groupes.aArroser.find((e) => e.lecture.espace_id === lecture.espace_id);
      setArrosage({ lecture, dose: element?.dose ?? lecture.dose_recommandee ?? null });
      return;
    }
    setActionEnCours(`${lecture.espace_id}-${action.type}`);
    try {
      await api.createIntervention({
        espace_id: lecture.espace_id,
        type: action.type,
        description: `Déclenchée depuis le tableau de bord (statut : ${lecture.statut})`,
      });
      setFeedback({ ok: true, message: `Intervention « ${action.label} » planifiée pour ${lecture.nom}.` });
    } catch (err) {
      setFeedback({ ok: false, message: err.message });
    } finally {
      setActionEnCours(null);
    }
  };

  const creerArrosage = async ({ volume_eau_l, terminee, realisee_le }) => {
    const { lecture } = arrosage;
    const creee = await api.createIntervention({
      espace_id: lecture.espace_id,
      type: "arrosage",
      description: `Déclenchée depuis le tableau de bord (statut : ${lecture.statut})`,
      volume_eau_l,
      statut: terminee ? "terminee" : "planifiee",
      ...(terminee && realisee_le ? { realisee_le } : {}),
    });
    setArrosage(null);
    const registre = [
      creee.secheresse_derogation && `Dérogation sécheresse : ${creee.secheresse_derogation.toLowerCase()}.`,
      creee.avertissement_secheresse,
    ].filter(Boolean).join(" ");
    if (creee.arrosage_compte_mm !== null) {
      setFeedback({ ok: true, message: `Arrosage de ${lecture.nom} enregistré : ${formaterNombre(creee.arrosage_compte_mm, 1)} mm comptés dans le bilan. ${registre}`.trim() });
      actualiser();
    } else {
      setFeedback({ ok: true, message: terminee
        ? `Arrosage de ${lecture.nom} enregistré sans volume : rien n'est compté dans le bilan.`
        : `Arrosage planifié pour ${lecture.nom}.` });
    }
  };

  if (loading && !dashboard) {
    return (
      <div role="status" className="flex flex-col items-center justify-center h-64 space-y-4">
        <div className="w-10 h-10 border-2 border-success/20 border-t-success rounded-full animate-spin" aria-hidden />
        <p className="text-sm text-success">Chargement du tableau de bord…</p>
      </div>
    );
  }

  // Premier chargement en échec : aucune donnée, donc ni statut « Inconnu » ni « 0 espace » trompeurs
  if (!dashboard) {
    return (
      <div className="space-y-6 text-fg-soft">
        <h1 className="text-3xl font-bold tracking-tight text-fg">Tableau de bord</h1>
        <Alert ton="danger" className="flex items-center gap-2 font-bold">
          <AlertTriangle size={16} aria-hidden />
          Impossible de récupérer les données du tableau de bord. Nouvelle tentative automatique toutes les 30 s.
        </Alert>
        {/* Jamais désactivé (le focus serait perdu) : un clic pendant une tentative en cours est sans effet */}
        <Button variante="secondaire" aria-busy={actualisation}
                onClick={() => {
                  if (!actualisation) actualiser();
                }}>
          <RefreshCw size={16} aria-hidden className={actualisation ? "animate-spin" : ""} />
          Réessayer maintenant
        </Button>
        {actualisation && <p className="text-sm text-fg-muted">Nouvelle tentative…</p>}
      </div>
    );
  }

  const calcul = dernierCalcul(capteurs);
  const metrics = dashboard.metrics;

  // Aucun espace : premiers pas au lieu de cartes vides
  if (!(metrics?.espaces_suivis > 0) && capteurs.length === 0) {
    return (
      <div className="space-y-8 text-fg-soft">
        <h1 className="text-3xl font-bold tracking-tight text-fg">Tableau de bord</h1>
        <PremiersPas user={user} peutGerer={peut(user, "gestion")} onEspaceCree={actualiser} />
        <AccesRapides user={user} />
      </div>
    );
  }
  const isSain = dashboard.statut === "Sain";
  const sante = metrics?.sante_globale_percent;

  return (
    <div className="space-y-8 text-fg-soft">
      <h1 className="text-3xl font-bold tracking-tight text-fg">Tableau de bord</h1>

      {/* BARRE DE STATUT */}
      <div className="flex flex-wrap gap-3 justify-between items-center bg-surface/50 border border-line p-3 rounded-lg text-xs font-bold uppercase tracking-wide">
        <div className="flex flex-wrap gap-x-6 gap-y-2">
          <span className="flex items-center gap-2"><Cpu size={14} className="text-success" aria-hidden /> Espaces suivis : {metrics?.espaces_suivis ?? 0}</span>
          {dashboard.meteo_exterieure && (
            <span className="flex items-center gap-2 text-info">
              <Sun size={14} aria-hidden /> Extérieur : {formaterNombre(dashboard.meteo_exterieure.temperature_c, 1)} °C, {dashboard.meteo_exterieure.condition}
            </span>
          )}
        </div>
        <IndicateurFraicheur derniereMaj={derniereMaj} echec={echec} actualisation={actualisation}
                             calcul={calcul} onActualiser={actualiser} />
      </div>

      {/* Texte fixe (heure exacte, pas de durée qui avance) : l'alerte n'est annoncée qu'une fois */}
      {echec && (
        <Alert ton="danger" className="flex items-center gap-2 font-bold">
          <AlertTriangle size={16} aria-hidden />
          {derniereMaj
            ? `Actualisation impossible : les données affichées datent de ${formaterHeureLisible(derniereMaj)}. Nouvelle tentative automatique toutes les 30 s.`
            : "Impossible de récupérer les données du tableau de bord. Nouvelle tentative automatique toutes les 30 s."}
        </Alert>
      )}
      {/* Région live toujours montée : le retour d'une action y est annoncé dès qu'il s'affiche */}
      <div role="status">
        {feedback && (
          <p className={`p-3 rounded-lg text-sm font-bold border ${feedback.ok ? "bg-success-soft border-success/20 text-success" : "bg-danger-soft border-danger-line text-danger"}`}>
            {feedback.message}
          </p>
        )}
      </div>

      {/* ÉPISODE DE CHALEUR PRÉVU (J à J+2) : espaces fréquentés par un public sensible à arroser en priorité */}
      {dashboard?.canicule && (
        <Alert ton="alerte" className="flex items-start gap-3">
          <Thermometer size={18} className="mt-0.5 shrink-0" aria-hidden />
          <div>
            <p className="font-bold">Épisode de chaleur prévu</p>
            <p className="mt-1 font-normal">{dashboard.canicule.texte}</p>
          </div>
        </Alert>
      )}

      {/* SYNTHÈSE */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div className="lg:col-span-2 p-6 rounded-2xl border-2 bg-surface border-line relative overflow-hidden">
          <div className="flex items-center gap-6 relative z-10">
            <div className={`p-4 rounded-xl ${isSain ? "bg-primary text-on-accent" : "bg-warning-soft text-warning border border-warning"}`}>
              {isSain ? <CheckCircle size={32} aria-hidden /> : <AlertTriangle size={32} aria-hidden />}
            </div>
            <div>
              <h2 className="text-3xl font-black text-fg tracking-tight">{dashboard.statut}</h2>
              <p className="text-fg-muted text-sm mt-1">{dashboard.message}</p>
            </div>
          </div>
          <Activity size={100} className="absolute -right-4 -bottom-4 text-fg-subtle/20" aria-hidden />
        </div>

        <div className="bg-surface border border-line p-6 rounded-2xl flex flex-col justify-center text-center">
          <span className="text-xs text-fg-muted font-bold uppercase mb-2">Santé globale</span>
          {typeof sante === "number" ? (
            <>
              <span className="text-5xl font-black text-fg">{formaterNombre(sante, 0)} %</span>
              <div className="w-full bg-surface-raised h-1.5 mt-4 rounded-full overflow-hidden" role="progressbar"
                   aria-valuenow={sante} aria-valuemin={0} aria-valuemax={100} aria-label="Santé globale">
                <div className="bg-primary h-full transition-all duration-1000" style={{ width: `${sante}%` }} />
              </div>
            </>
          ) : (
            <span className="text-sm text-fg-muted">Pas encore de bilan hydrique</span>
          )}
        </div>
      </div>

      <AFaireAujourdhui groupes={groupes} dateCalcul={dateCalcul} nombreSuivis={metrics?.espaces_suivis ?? 0}
                        onAction={peutIntervenir ? declencherIntervention : null} actionEnCours={actionEnCours} />

      {arrosage && (
        <ModaleArrosage
          titre={`Arroser « ${arrosage.lecture.nom} »`}
          description="Volume pré-rempli avec la dose recommandée par le bilan hydrique."
          volumeInitial={arrosage.dose?.litres ?? undefined}
          aide={aideDose(arrosage.dose)}
          libelleValider="Enregistrer l'arrosage"
          avertissement={avertissementSecheresse(arrosage.lecture.secheresse)}
          proposerTerminee
          onValider={creerArrosage}
          onClose={() => setArrosage(null)}
        />
      )}

      <div className="grid grid-cols-1 gap-8 xl:grid-cols-2 items-start">
        <SyntheseSecheresse etat={secheresse} echec={echecSecheresse} maintenant={maintenant}
                            nombreSuivis={metrics?.espaces_suivis ?? 0} />
        <AccesRapides user={user} />
      </div>

      <IndicateursCles metrics={metrics} capteurs={capteurs} />

      <EtatEspaces capteurs={capteurs} dateCalcul={dateCalcul} maintenant={maintenant} />
    </div>
  );
}
