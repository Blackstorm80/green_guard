import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { BellOff, CalendarPlus, CheckCheck, Clock, Eye, RefreshCw } from "lucide-react";
import { api } from "../../services/api";
import { useAuth } from "../../context/AuthContext";
import { estAnnulation, useActualisationPeriodique, useHorloge, useTitrePage } from "../../lib/hooks";
import { formaterMoment } from "../../lib/temps";
import { formaterNombre } from "../../lib/carnet";
import { peut } from "../../lib/referentiels";
import {
  estReportee, libelleReport, NOTIFICATIONS_MODIFIEES, PLANIFIER_ARROSAGE, regrouperParZone, resumeAlertes, typeAlerte,
} from "../../lib/alertes";
import { Alert, Badge, Card } from "../../components/ui/Card";
import { Button } from "../../components/ui/Button";
import { Horodatage } from "../../components/ui/Horodatage";
import { cn } from "../../lib/utils";

const INTERVALLE_ACTUALISATION_MS = 60000;

const signalerModification = () => window.dispatchEvent(new Event(NOTIFICATIONS_MODIFIEES));

/** Message de réussite d'une planification : espace, volume et début prévu (« le 14 juil. à 6 h 00 »). */
function messagePlanification(nom, intervention, maintenant) {
  let texte = `Arrosage planifié pour « ${nom} »`;
  if (typeof intervention.volume_eau_l === "number") texte += ` : ${formaterNombre(intervention.volume_eau_l, 0)} L`;
  texte += intervention.planifiee_le
    ? `, ${formaterMoment(intervention.planifiee_le, maintenant)}.`
    : ", dans la journée.";
  return texte;
}

/**
 * Une alerte : message (en gras tant qu'elle n'est pas lue), type, espace, ancienneté qui avance seule, et
 * ses actions. Les noms accessibles des boutons portent l'espace (« Planifier l'arrosage : Square Voltaire »).
 */
function LigneAlerte({ notification, maintenant, peutIntervenir, actionEnCours, onPlanifier, onReporter, onLire }) {
  const type = typeAlerte(notification.type);
  const cible = notification.espace_nom ?? "alerte";
  const reportee = estReportee(notification, maintenant);
  // Jamais désactivés pendant un envoi (le focus serait perdu) : état porté par aria-busy, clic ignoré
  const occupe = actionEnCours !== null;
  const enCours = (action) => actionEnCours === `${action}:${notification.id}`;
  const siLibre = (action) => () => {
    if (!occupe) action(notification);
  };
  return (
    <li className="flex flex-col gap-3 border-b border-line py-4 last:border-b-0 sm:flex-row sm:items-start sm:justify-between">
      <div className="min-w-0 space-y-1.5">
        <div className="flex flex-wrap items-center gap-2">
          <Badge ton={type.ton}>{type.libelle}</Badge>
          {!notification.is_read && <Badge ton="info">Non lue</Badge>}
          {notification.arrosage_en_attente && <Badge ton="succes">Arrosage déjà planifié</Badge>}
          {reportee && (
            <Badge ton="neutre">
              <Clock size={12} aria-hidden />
              {libelleReport(notification.reporte_jusqu_au, maintenant)}
            </Badge>
          )}
        </div>
        <p className={cn("text-sm", notification.is_read ? "text-fg-muted" : "font-semibold text-fg")}>{notification.message}</p>
        <p className="text-xs text-fg-muted">
          {notification.espace_id != null && notification.espace_nom && (
            <>
              <Link to={`/espaces/${notification.espace_id}`} className="font-semibold text-fg-soft underline underline-offset-2 hover:text-fg">
                {notification.espace_nom}
              </Link>
              {" · "}
            </>
          )}
          <Horodatage valeur={notification.created_at} maintenant={maintenant} />
        </p>
      </div>
      <div className="flex flex-wrap gap-2 sm:shrink-0 sm:justify-end">
        {notification.action_possible === PLANIFIER_ARROSAGE && peutIntervenir && (
          <Button taille="sm" icone={CalendarPlus} aria-busy={enCours("planifier")}
                  aria-label={`Planifier l'arrosage : ${cible}`} onClick={siLibre(onPlanifier)}>
            Planifier
          </Button>
        )}
        {notification.espace_id != null && !reportee && (
          <Button taille="sm" variante="secondaire" icone={BellOff} aria-busy={enCours("reporter")}
                  aria-label={`Reporter 24 h : ${cible}`} onClick={siLibre(onReporter)}>
            Reporter 24 h
          </Button>
        )}
        {notification.action_possible === "voir" && notification.espace_id != null && (
          <Link to={`/espaces/${notification.espace_id}`} aria-label={`Voir l'espace : ${cible}`}
                className="inline-flex items-center gap-1.5 rounded-[var(--radius-control)] px-3 py-1.5 text-sm font-semibold text-fg-muted hover:bg-surface-raised hover:text-fg">
            <Eye size={14} aria-hidden />
            Voir
          </Link>
        )}
        {!notification.is_read && (
          <Button taille="sm" variante="fantome" icone={CheckCheck} aria-busy={enCours("lire")}
                  aria-label={`Marquer lue : ${cible}`} onClick={siLibre(onLire)}>
            Marquer lue
          </Button>
        )}
      </div>
    </li>
  );
}

/**
 * Centre d'alertes : notifications regroupées par zone, avec « Planifier » (crée l'arrosage planifié avec la dose
 * recommandée, technicien et plus), « Reporter 24 h », « Tout marquer comme lu ». Relu chaque minute et au retour
 * sur l'onglet ; ancienneté (« il y a 3 min ») et fin de report mises à jour sans recharger.
 * Après une action, le focus va au message de résultat (l'alerte traitée peut quitter la liste).
 */
export default function CentreAlertes() {
  useTitrePage("Centre d'alertes");
  const { user } = useAuth();
  const peutIntervenir = peut(user, "interventions");
  const maintenant = useHorloge(60000);
  const [notifications, setNotifications] = useState([]);
  const [chargement, setChargement] = useState(true);
  const [erreur, setErreur] = useState(null);
  const [avecReportees, setAvecReportees] = useState(false);
  const [actionEnCours, setActionEnCours] = useState(null);
  const [resultat, setResultat] = useState(null);
  const refResultat = useRef(null);

  const charger = useCallback(async (signal) => {
    try {
      setNotifications(await api.getNotifications(signal, { reportees: avecReportees }));
      setErreur(null);
    } catch (err) {
      if (!estAnnulation(err, signal)) setErreur(err.message || "Alertes indisponibles.");
    } finally {
      if (!signal.aborted || signal.reason?.name === "TimeoutError") setChargement(false);
    }
  }, [avecReportees]);
  const actualiser = useActualisationPeriodique(charger, INTERVALLE_ACTUALISATION_MS);
  // « Afficher les alertes reportées » : relecture immédiate (le premier chargement est fait par le hook)
  const premierRendu = useRef(true);
  useEffect(() => {
    if (premierRendu.current) {
      premierRendu.current = false;
      return;
    }
    actualiser();
  }, [avecReportees, actualiser]);

  // Le résultat d'une action reçoit le focus : il est lu, et le focus ne se perd pas si la ligne disparaît
  useEffect(() => {
    if (resultat) refResultat.current?.focus();
  }, [resultat]);

  const groupes = useMemo(() => regrouperParZone(notifications), [notifications]);
  const nonLues = notifications.filter((n) => !n.is_read).length;

  const executer = async (cle, action, message) => {
    setActionEnCours(cle);
    try {
      const reponse = await action();
      setResultat({ ton: "succes", texte: message(reponse) });
    } catch (err) {
      setResultat({ ton: "danger", texte: err.message || "Action impossible." });
    } finally {
      setActionEnCours(null);
      signalerModification();
      await actualiser();
    }
  };

  const planifier = (n) => executer(`planifier:${n.id}`, () => api.planifierDepuisNotification(n.id),
    (r) => messagePlanification(n.espace_nom ?? "l'espace", r.intervention, new Date()));
  const reporter = (n) => executer(`reporter:${n.id}`, () => api.reporterNotification(n.id),
    (r) => `Alerte${r.reportees > 1 ? "s" : ""} de « ${n.espace_nom ?? "l'espace"} » reportée${r.reportees > 1 ? "s" : ""} de 24 h.`);
  const lire = (n) => executer(`lire:${n.id}`, () => api.markNotificationAsRead(n.id), () => "Alerte marquée comme lue.");
  const toutLire = () => executer("tout", () => api.toutMarquerLu(),
    (r) => (r.marquees ? `${r.marquees} alerte${r.marquees > 1 ? "s" : ""} marquée${r.marquees > 1 ? "s" : ""} comme lue${r.marquees > 1 ? "s" : ""}.` : "Toutes les alertes étaient déjà lues."));

  return (
    <div className="max-w-4xl space-y-6">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="text-3xl font-bold tracking-tight text-fg">Centre d'alertes</h1>
          <p className="mt-1 text-fg-muted">
            Alertes d'arrosage regroupées par zone : planifiez l'arrosage proposé ou reportez l'alerte de 24 h.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2 sm:shrink-0 sm:flex-nowrap">
          <Button variante="secondaire" icone={CheckCheck} aria-busy={actionEnCours === "tout"} disabled={nonLues === 0}
                  onClick={() => {
                    if (actionEnCours === null) toutLire();
                  }}>
            Tout marquer comme lu
          </Button>
          <Button variante="fantome" icone={RefreshCw} aria-label="Actualiser les alertes" onClick={() => actualiser()}>
            <span className="sr-only sm:not-sr-only">Actualiser</span>
          </Button>
        </div>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm font-medium text-fg-soft" aria-live="polite">
          {chargement ? "Chargement des alertes…" : erreur && notifications.length === 0 ? "" : resumeAlertes(notifications)}
        </p>
        <label className="flex cursor-pointer items-center gap-2 text-sm text-fg-soft">
          <input type="checkbox" checked={avecReportees} onChange={(e) => setAvecReportees(e.target.checked)}
                 className="h-4 w-4 accent-primary" />
          Afficher les alertes reportées
        </label>
      </div>

      {resultat && (
        <div ref={refResultat} tabIndex={-1} className="focus:outline-none">
          <Alert ton={resultat.ton} role={resultat.ton === "danger" ? "alert" : "status"}>{resultat.texte}</Alert>
        </div>
      )}

      {erreur && (
        <Alert ton="danger">
          Alertes indisponibles : {erreur}{" "}
          {notifications.length > 0 ? "Dernière liste chargée affichée ; nouvelle tentative chaque minute." : "Nouvelle tentative chaque minute."}
        </Alert>
      )}

      {chargement && (
        <p role="status" className="py-8 text-center text-sm text-fg-muted">Chargement des alertes…</p>
      )}

      {!chargement && !erreur && notifications.length === 0 && (
        <Card className="text-center">
          <p className="font-semibold text-fg">Aucune alerte {avecReportees ? "" : "à traiter "}pour le moment.</p>
          <p className="mt-1 text-sm text-fg-muted">
            Les alertes d'arrosage sont calculées chaque heure à partir du bilan hydrique et de la prévision à 7 jours.
          </p>
        </Card>
      )}

      {groupes.map((groupe) => {
        const idTitre = `zone-${groupe.cle.replace(/[^a-z0-9]+/gi, "-").toLowerCase()}`;
        return (
          <Card key={groupe.cle} aria-labelledby={idTitre} className="py-2 sm:py-3">
            <h2 id={idTitre} className="flex flex-wrap items-center gap-2 pt-3 text-lg font-semibold text-fg">
              {groupe.titre}
              <span className="text-sm font-normal text-fg-muted">
                ({groupe.notifications.length} alerte{groupe.notifications.length > 1 ? "s" : ""}
                {groupe.nonLues ? `, ${groupe.nonLues} non lue${groupe.nonLues > 1 ? "s" : ""}` : ""})
              </span>
            </h2>
            <ul>
              {groupe.notifications.map((n) => (
                <LigneAlerte key={n.id} notification={n} maintenant={maintenant} peutIntervenir={peutIntervenir}
                             actionEnCours={actionEnCours} onPlanifier={planifier} onReporter={reporter} onLire={lire} />
              ))}
            </ul>
          </Card>
        );
      })}

      <p className="text-xs text-fg-muted">
        Recevez chaque matin le résumé par e-mail : <Link to="/parametres#point-du-matin" className="underline underline-offset-2 hover:text-fg">Point du matin dans Paramètres</Link>.
      </p>
    </div>
  );
}
