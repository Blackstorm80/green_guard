import { useCallback, useState } from "react";
import {
  Activity, AlertTriangle, CheckCircle, ChevronDown, ChevronUp, Clock, Cpu, Droplets,
  CalendarClock, RefreshCw, ShieldAlert, Stethoscope, Sun, Target, Thermometer, Umbrella, Wind,
} from "lucide-react";
import { Link } from "react-router-dom";
import { api } from "../../services/api";
import { useAuth } from "../../context/AuthContext";
import { estAnnulation, useActualisationPeriodique, useHorloge, useRequete, useTitrePage } from "../../lib/hooks";
import { enDate, formaterDateHeureLongue, formaterDuree, formaterHeureLisible, formaterHeureSecondes, formaterIlYa } from "../../lib/temps";
import { avertissementSecheresse, DECISIONS_PREVISION, peut, TON_STATUT } from "../../lib/referentiels";
import { Alert, Badge } from "../../components/ui/Card";
import { Button } from "../../components/ui/Button";
import { Horodatage } from "../../components/ui/Horodatage";
import { ModaleArrosage } from "../../components/interventions/ModaleArrosage";
import { PastilleVigieau } from "../../components/secheresse/PastilleVigieau";

const INTERVALLE_RAFRAICHISSEMENT_MS = 30000;
// Au-delà, les données affichées sont signalées comme anciennes (l'actualisation automatique a dû échouer)
const DONNEES_ANCIENNES_MS = 2 * 60 * 1000;
// Le bilan est recalculé chaque heure par le worker : au-delà de deux cycles manqués, les mesures sont en retard
const MESURES_EN_RETARD_MS = 2 * 60 * 60 * 1000;
const STATUTS_EN_ALERTE = ["Critique", "A surveiller"];
const ACTIONS = [
  { type: "arrosage", label: "Arroser", icon: Droplets, classe: "bg-primary hover:bg-primary-hover text-on-accent" },
  { type: "ombrage", label: "Ombrager", icon: Umbrella, classe: "bg-warning-soft hover:bg-surface-raised text-warning border border-warning" },
  { type: "diagnostic", label: "Diagnostic", icon: Stethoscope, classe: "bg-surface-strong hover:bg-line-strong text-fg" },
];

const formatNombre = (v, decimales = 0) =>
  typeof v === "number" ? v.toLocaleString("fr-FR", { maximumFractionDigits: decimales }) : "--";

/** Aide du champ volume : dose recommandée (mm, litres, minutes) calculée par le bilan. */
function aideDose(dose) {
  if (!dose) return "Aucune dose calculée pour cet espace (bilan hydrique pas encore disponible).";
  if (dose.litres === null) {
    return `Dose recommandée : ${formatNombre(dose.mm, 1)} mm. Renseignez la surface de l'espace pour l'obtenir en litres.`;
  }
  const minutes = dose.minutes !== null ? `, soit ${formatNombre(dose.minutes)} min au débit de l'arrosage` : "";
  return `Dose recommandée pour remplir la réserve : ${formatNombre(dose.mm, 1)} mm, ${formatNombre(dose.litres)} L${minutes}. Modifiable.`;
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
      <span className={actualisation ? "text-fg-muted" : "invisible"} aria-hidden={!actualisation}>Actualisation…</span>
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

export default function HomeTableauDeBord() {
  useTitrePage("Tableau de bord");
  const { user } = useAuth();
  const peutIntervenir = peut(user, "interventions");
  const [dashboard, setDashboard] = useState(null);
  // Instant de la dernière actualisation RÉUSSIE (et non une heure figée en texte), conservé en cas d'échec
  const [derniereMaj, setDerniereMaj] = useState(null);
  const [echec, setEchec] = useState(false);
  const [actualisation, setActualisation] = useState(false);
  const [loading, setLoading] = useState(true);
  // Horloge à la minute : heures des mesures par espace (« il y a 12 min »)
  const maintenant = useHorloge(60000);
  const [feedback, setFeedback] = useState(null);
  const [ouverts, setOuverts] = useState({});
  const [actionEnCours, setActionEnCours] = useState(null);
  const [arrosage, setArrosage] = useState(null);

  const charger = useCallback(async (signal) => {
    setActualisation(true);
    try {
      const data = await api.getDashboardStats([], signal);
      setDashboard(data);
      setDerniereMaj(new Date());
      setEchec(false);
    } catch (err) {
      // Composant démonté : rien à mettre à jour. Une requête sans réponse (délai dépassé) est un échec.
      if (estAnnulation(err, signal)) return;
      setEchec(true);
    }
    setLoading(false);
    setActualisation(false);
  }, []);

  // Toutes les 30 s onglet visible, et immédiatement au retour sur l'onglet ou dans la fenêtre
  const actualiser = useActualisationPeriodique(charger, INTERVALLE_RAFRAICHISSEMENT_MS);

  const declencherIntervention = async (site, action) => {
    if (action.type === "arrosage") {
      setFeedback(null);
      setArrosage(site);
      return;
    }
    setActionEnCours(`${site.espace_id}-${action.type}`);
    setFeedback(null);
    try {
      await api.createIntervention({
        espace_id: site.espace_id,
        type: action.type,
        description: `Déclenchée depuis le tableau de bord (statut : ${site.statut})`,
      });
      setFeedback({ ok: true, message: `Intervention « ${action.label} » planifiée pour ${site.nom}.` });
    } catch (err) {
      setFeedback({ ok: false, message: err.message });
    } finally {
      setActionEnCours(null);
    }
  };

  const creerArrosage = async ({ volume_eau_l, terminee, realisee_le }) => {
    const site = arrosage;
    const creee = await api.createIntervention({
      espace_id: site.espace_id,
      type: "arrosage",
      description: `Déclenchée depuis le tableau de bord (statut : ${site.statut})`,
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
      setFeedback({ ok: true, message: `Arrosage de ${site.nom} enregistré : ${formatNombre(creee.arrosage_compte_mm, 1)} mm comptés dans le bilan. ${registre}`.trim() });
      actualiser();
    } else {
      setFeedback({ ok: true, message: terminee
        ? `Arrosage de ${site.nom} enregistré sans volume : rien n'est compté dans le bilan.`
        : `Arrosage planifié pour ${site.nom}.` });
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

  const capteurs = dashboard?.capteurs ?? [];
  const calcul = dernierCalcul(capteurs);
  const metrics = dashboard?.metrics;
  const sitesEnAlerte = capteurs.filter((c) => STATUTS_EN_ALERTE.includes(c.statut));
  const isSain = dashboard?.statut === "Sain";
  const sante = metrics?.sante_globale_percent;
  const humiditeMoyenne = (() => {
    const valeurs = capteurs.map((c) => c.humidite_percent).filter((v) => typeof v === "number");
    return valeurs.length ? valeurs.reduce((a, b) => a + b, 0) / valeurs.length : null;
  })();
  const stressThermique = capteurs.filter(
    (c) => typeof c.temperature_c === "number" && (c.temperature_c < 15 || c.temperature_c > 30)
  ).length;
  const vulnerabilite = metrics?.espaces_avec_donnees
    ? (metrics.espaces_stress / metrics.espaces_avec_donnees) * 100
    : null;

  return (
    <div className="space-y-6 text-fg-soft">
      <h1 className="text-3xl font-bold tracking-tight text-fg">Tableau de bord</h1>

      {/* BARRE DE STATUT */}
      <div className="flex flex-wrap gap-3 justify-between items-center bg-surface/50 border border-line p-3 rounded-lg text-xs font-bold uppercase tracking-wide">
        <div className="flex flex-wrap gap-x-6 gap-y-2">
          <span className="flex items-center gap-2"><Cpu size={14} className="text-success" /> Espaces suivis : {metrics?.espaces_suivis ?? 0}</span>
          {dashboard?.meteo_exterieure && (
            <span className="flex items-center gap-2 text-info">
              <Sun size={14} /> Extérieur : {formatNombre(dashboard.meteo_exterieure.temperature_c, 1)} °C, {dashboard.meteo_exterieure.condition}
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
      {feedback && (
        <div role="status" className={`p-3 rounded-lg text-sm font-bold border ${feedback.ok ? "bg-success-soft border-success/20 text-success" : "bg-danger-soft border-danger-line text-danger"}`}>
          {feedback.message}
        </div>
      )}

      {/* SYNTHÈSE */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div className="lg:col-span-2 p-6 rounded-2xl border-2 bg-surface border-line relative overflow-hidden">
          <div className="flex items-center gap-6 relative z-10">
            <div className={`p-4 rounded-xl ${isSain ? "bg-primary text-on-accent" : "bg-warning-soft text-warning border border-warning"}`}>
              {isSain ? <CheckCircle size={32} aria-hidden /> : <AlertTriangle size={32} aria-hidden />}
            </div>
            <div>
              <h2 className="text-3xl font-black text-fg tracking-tight">{dashboard?.statut ?? "Inconnu"}</h2>
              <p className="text-fg-muted text-sm mt-1">{dashboard?.message}</p>
            </div>
          </div>
          <Activity size={100} className="absolute -right-4 -bottom-4 text-fg-subtle/20" aria-hidden />
        </div>

        <div className="bg-surface border border-line p-6 rounded-2xl flex flex-col justify-center text-center">
          <span className="text-xs text-fg-muted font-bold uppercase mb-2">Santé globale</span>
          <span className="text-5xl font-black text-fg">{formatNombre(sante)}{typeof sante === "number" ? " %" : ""}</span>
          <div className="w-full bg-surface-raised h-1.5 mt-4 rounded-full overflow-hidden" role="progressbar"
               aria-valuenow={sante ?? 0} aria-valuemin={0} aria-valuemax={100} aria-label="Santé globale">
            <div className="bg-primary h-full transition-all duration-1000" style={{ width: `${sante ?? 0}%` }} />
          </div>
        </div>
      </div>

      {/* INTERVENTIONS REQUISES */}
      {sitesEnAlerte.length > 0 && (
        <section className="space-y-4" aria-labelledby="titre-interventions">
          <h2 id="titre-interventions" className="flex items-center gap-2 text-danger text-sm font-black uppercase tracking-wide">
            <ShieldAlert size={16} aria-hidden /> Interventions requises
          </h2>
          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
            {sitesEnAlerte.map((site) => (
              <ActionCard key={site.espace_id} site={site} actionEnCours={actionEnCours}
                          onAction={peutIntervenir ? declencherIntervention : null} />
            ))}
          </div>
        </section>
      )}

      {arrosage && (
        <ModaleArrosage
          titre={`Arroser « ${arrosage.nom} »`}
          description="Volume pré-rempli avec la dose recommandée par le bilan hydrique."
          volumeInitial={arrosage.dose_recommandee?.litres ?? undefined}
          aide={aideDose(arrosage.dose_recommandee)}
          libelleValider="Enregistrer l'arrosage"
          avertissement={avertissementSecheresse(arrosage.secheresse)}
          proposerTerminee
          onValider={creerArrosage}
          onClose={() => setArrosage(null)}
        />
      )}

      <div className="grid grid-cols-1 xl:grid-cols-2 gap-8 items-start pt-4">
        {/* TÉLÉMÉTRIE PAR ESPACE */}
        <section className="space-y-6" aria-labelledby="titre-telemetrie">
          <h2 id="titre-telemetrie" className="text-sm font-black text-fg uppercase tracking-wide flex items-center gap-2 border-b border-line pb-2">
            <Activity size={16} className="text-success" aria-hidden /> Télémétrie par espace
          </h2>
          {capteurs.length === 0 && (
            <p className="text-fg-muted text-sm">Ajoutez un espace vert pour commencer le suivi.</p>
          )}
          {capteurs.map((capteur) => {
            const ouvert = Boolean(ouverts[capteur.espace_id]);
            return (
              <article key={capteur.espace_id} className="bg-surface/30 p-6 rounded-2xl border border-line/50">
                <header className="flex flex-wrap justify-between items-center gap-2 mb-4">
                  <div>
                    <h3 className="text-sm font-black text-fg">
                      <Link to={`/espaces/${capteur.espace_id}`} className="underline-offset-2 hover:underline"
                            title="Ouvrir le carnet de santé">{capteur.nom}</Link>
                    </h3>
                    {capteur.timestamp && (
                      <p className="text-xs text-fg-muted">
                        Mesure calculée <Horodatage valeur={capteur.timestamp} maintenant={maintenant} format="moment" />
                        {" ("}<Horodatage valeur={capteur.timestamp} maintenant={maintenant} />{")"}
                      </p>
                    )}
                  </div>
                  <Badge ton={TON_STATUT[capteur.statut] ?? "neutre"}>{capteur.statut}</Badge>
                </header>
                {capteur.secheresse && (
                  <div className="mb-4"><PastilleVigieau secheresse={capteur.secheresse} detail /></div>
                )}
                <DecisionPrevision decision={capteur.decision} dateBascule={capteur.date_bascule} dateCalcul={dashboard?.date_calcul} />
                <div className="flex flex-col gap-3">
                  <MetricCard icon={<Thermometer className="text-orange-400" />} label="Température" value={formatNombre(capteur.temperature_c, 1)} unit="°C" />
                  <MetricCard icon={<Droplets className="text-teal-400" />} label="Humidité du sol" value={formatNombre(capteur.humidite_percent, 1)} unit="%" />
                  <MetricCard icon={<Wind className="text-info" />} label="Humidité de l'air" value={formatNombre(capteur.humidite_air_percent)} unit="%" />
                </div>
                <div className="flex flex-col items-center mt-6 border-t border-line/50 pt-6">
                  <button
                    type="button"
                    aria-expanded={ouvert}
                    onClick={() => setOuverts((o) => ({ ...o, [capteur.espace_id]: !ouvert }))}
                    className="flex items-center gap-2 px-6 py-2 bg-surface hover:bg-surface-raised text-xs font-bold uppercase tracking-wide rounded-full border border-line-strong focus:outline-none focus-visible:ring-2 focus-visible:ring-focus"
                  >
                    {ouvert ? <ChevronUp size={14} aria-hidden /> : <ChevronDown size={14} aria-hidden />}
                    {ouvert ? "Masquer le détail" : "Voir le détail"}
                  </button>
                  {ouvert && (
                    <div className="flex flex-col gap-3 w-full mt-6">
                      <MetricCard icon={<Droplets className="text-indigo-400" />} label="Réserve en eau" value={formatNombre(capteur.reserve_eau_mm, 1)}
                                  unit={typeof capteur.reserve_max_mm === "number" ? `mm sur ${formatNombre(capteur.reserve_max_mm, 1)} mm` : "mm"} />
                      <MetricCard icon={<Sun className="text-amber-400" />} label="Consommation du jour" value={formatNombre(capteur.etc_mm, 1)} unit="mm" />
                      {capteur.dose_recommandee?.mm > 0 && (
                        <MetricCard icon={<Droplets className="text-blue-400" />} label="Dose pour remplir la réserve"
                                    value={formatNombre(capteur.dose_recommandee.litres ?? capteur.dose_recommandee.mm, 1)}
                                    unit={capteur.dose_recommandee.litres !== null
                                      ? `L (${formatNombre(capteur.dose_recommandee.mm, 1)} mm${capteur.dose_recommandee.minutes !== null ? `, ${formatNombre(capteur.dose_recommandee.minutes)} min` : ""})`
                                      : "mm"} />
                      )}
                      <ExplicationReserve espaceId={capteur.espace_id} />
                      <MetricCard icon={<Activity className="text-purple-400" />} label="CO₂" value={formatNombre(capteur.co2_ppm)} unit="ppm" />
                    </div>
                  )}
                </div>
              </article>
            );
          })}
        </section>

        {/* ANALYSE DU PARC */}
        <section className="space-y-6 xl:sticky xl:top-6" aria-labelledby="titre-analyse">
          <h2 id="titre-analyse" className="text-sm font-black text-fg uppercase tracking-wide flex items-center gap-2 border-b border-line pb-2">
            <Target size={16} className="text-info" aria-hidden /> Analyse du parc
          </h2>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <GlobalKpiCard title="Humidité moyenne du sol" value={formatNombre(humiditeMoyenne)} unit="%"
              icon={<Droplets size={24} className="text-teal-400" />}
              status={humiditeMoyenne !== null && humiditeMoyenne < 40 ? "warning" : "ok"} />
            <GlobalKpiCard title={`Qualité de l'air (${metrics?.qualite_air ?? "Inconnue"})`} value={formatNombre(metrics?.co2_moyen_ppm)} unit="ppm"
              icon={<Wind size={24} className="text-purple-400" />} status="ok" />
            <GlobalKpiCard title="Stress thermique" value={stressThermique} unit="espace(s)"
              icon={<Thermometer size={24} className={stressThermique > 0 ? "text-danger" : "text-fg-muted"} />}
              status={stressThermique > 0 ? "critical" : "ok"} />
            <GlobalKpiCard title="Espaces en alerte" value={formatNombre(vulnerabilite)} unit="%"
              icon={<ShieldAlert size={24} className="text-danger" />}
              status={sitesEnAlerte.length > 0 ? "warning" : "ok"} />
          </div>
        </section>
      </div>
    </div>
  );
}

function ActionCard({ site, onAction, actionEnCours }) {
  return (
    <div className="bg-surface/80 border-l-4 border-l-danger border border-line p-4 rounded-lg">
      <div className="flex justify-between items-center mb-3">
        <Link to={`/espaces/${site.espace_id}`} className="text-sm font-bold text-fg truncate w-2/3 underline-offset-2 hover:underline"
              title="Ouvrir le carnet de santé">{site.nom}</Link>
        <span className="text-xs font-bold text-danger">{formatNombre(site.sante_percent)} % santé</span>
      </div>
      {site.secheresse && <div className="mb-3"><PastilleVigieau secheresse={site.secheresse} /></div>}
      {/* Rôle lecteur : l'alerte est visible, les actions terrain ne sont pas proposées */}
      {onAction && <div className="grid grid-cols-3 gap-2">
        {ACTIONS.map((action) => {
          const Icone = action.icon;
          const enCours = actionEnCours === `${site.espace_id}-${action.type}`;
          return (
            <button
              key={action.type}
              type="button"
              onClick={() => onAction(site, action)}
              disabled={Boolean(actionEnCours)}
              className={`${action.classe} text-xs font-bold py-2 rounded flex items-center justify-center gap-1 disabled:opacity-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-focus focus-visible:ring-offset-2 focus-visible:ring-offset-surface`}
            >
              <Icone size={12} aria-hidden /> {enCours ? "…" : action.label}
            </button>
          );
        })}
      </div>}
    </div>
  );
}

const formatJour = (iso) =>
  new Date(`${iso}T12:00:00`).toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long" });

/** Décision de la prévision à 7 jours : badge et phrase calculée ; rien si la météo prévue est indisponible. */
function DecisionPrevision({ decision, dateBascule, dateCalcul }) {
  if (!decision) return null;
  const { libelle, ton } = DECISIONS_PREVISION[decision.code] ?? { libelle: decision.code, ton: "neutre" };
  // Déjà critique aujourd'hui : le badge de statut le dit, la phrase dit quoi faire.
  // Comparaison au jour métier du serveur (dates ISO), pas à l'horloge ni au fuseau du navigateur
  const basculeAVenir = Boolean(dateBascule && dateCalcul && dateBascule > dateCalcul);
  return (
    <div className="mb-4 flex flex-col gap-2 rounded-xl border border-line bg-canvas/50 p-3">
      <div className="flex flex-wrap items-center gap-2">
        <Badge ton={ton}><CalendarClock size={12} aria-hidden /> Prévision : {libelle}</Badge>
        {basculeAVenir && <span className="text-xs text-fg-muted">Critique prévu le {formatJour(dateBascule)}</span>}
      </div>
      <p className="text-sm text-fg-soft">{decision.texte}</p>
    </div>
  );
}

/** Phrase « pourquoi » calculée par le diagnostic (lecture seule), chargée à l'ouverture du détail. */
function ExplicationReserve({ espaceId }) {
  const charger = useCallback(() => api.diagnostiquerEspace(espaceId), [espaceId]);
  const { donnees, chargement } = useRequete(charger);
  if (chargement) return <p role="status" className="text-xs text-fg-muted">Calcul de l'explication…</p>;
  if (!donnees?.explication) return null;
  return <p className="text-sm text-fg-soft bg-canvas/50 p-4 rounded-xl border border-line">{donnees.explication}</p>;
}

function MetricCard({ icon, label, value, unit }) {
  return (
    <div className="bg-canvas/50 p-4 rounded-xl border border-line flex items-center gap-4">
      <div className="p-3 bg-surface rounded-lg" aria-hidden>{icon}</div>
      <div>
        <p className="text-xs text-fg-muted font-bold uppercase tracking-wide">{label}</p>
        <p className="flex items-baseline gap-1">
          <span className="text-xl font-black text-fg">{value}</span>
          <span className="text-xs text-fg-muted font-bold">{value !== "--" ? unit : ""}</span>
        </p>
      </div>
    </div>
  );
}

function GlobalKpiCard({ title, value, unit, icon, status }) {
  const statusColors = {
    ok: "border-line",
    warning: "border-warning/40 bg-warning-soft",
    critical: "border-danger-line bg-danger-soft",
  };
  return (
    <div className={`p-6 rounded-2xl border bg-surface ${statusColors[status] || statusColors.ok}`}>
      <div className="p-2 bg-canvas rounded-lg border border-line w-fit mb-4" aria-hidden>{icon}</div>
      <p className="flex items-baseline gap-1">
        <span className="text-3xl font-black text-fg">{value}</span>
        <span className="text-xs text-fg-muted font-bold">{value !== "--" ? unit : ""}</span>
      </p>
      <p className="text-xs text-fg-muted font-bold uppercase tracking-wide mt-1">{title}</p>
    </div>
  );
}
