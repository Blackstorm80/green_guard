import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ArrowLeft, Droplets, MapPin, Pencil, RefreshCw } from "lucide-react";
import { api } from "../../services/api";
import { useAuth } from "../../context/AuthContext";
import { useActualisationPeriodique, useHorloge, useTitrePage } from "../../lib/hooks";
import { formaterDose, formaterNombre } from "../../lib/carnet";
import { formaterJour } from "../../lib/temps";
import { avertissementSecheresse, ESPACE_MODIFIE, peut, TON_STATUT } from "../../lib/referentiels";
import { Alert, Badge } from "../../components/ui/Card";
import { Button } from "../../components/ui/Button";
import { Horodatage } from "../../components/ui/Horodatage";
import { ModaleArrosage } from "../../components/interventions/ModaleArrosage";
import { MotifVigieau, PastilleVigieau } from "../../components/secheresse/PastilleVigieau";
import EditSpaceModal from "../espacesEtSites/EditSpaceModal";
import {
  DecisionDuJour, HistoriqueReserve, InformationsAgronomiques, InterventionsRecentes, PourquoiCeStatut,
  PrevisionSeptJours, SectionsEnAttente, TermesDuBilan,
} from "./sectionsCarnet";

const JOURS_HISTORIQUE = 90;
// Actualisation automatique : la décision du jour (« arroser aujourd'hui », « critique prévu demain ») reste
// juste si la page reste ouverte longtemps, y compris après minuit ; aussi au retour sur l'onglet.
const INTERVALLE_ACTUALISATION_MS = 5 * 60 * 1000;

/**
 * Une section du carnet chargée indépendamment des autres : une panne (météo prévue, diagnostic) ne prive
 * pas la page du reste. `version` relance le chargement (bouton Actualiser, après une écriture) en gardant
 * les données affichées pendant ce temps ; l'erreur garde son statut HTTP (409 : prévision pas encore possible).
 */
function useSection(charger, version) {
  const [etat, setEtat] = useState({ version: -1, donnees: null, erreur: null });
  useEffect(() => {
    const controleur = new AbortController();
    charger(controleur.signal).then(
      (donnees) => setEtat({ version, donnees, erreur: null }),
      (erreur) => {
        if (erreur?.name !== "AbortError") setEtat((e) => ({ version, donnees: e.donnees, erreur }));
      },
    );
    return () => controleur.abort();
  }, [charger, version]);
  return { ...etat, chargement: etat.version !== version, premierChargement: etat.version === -1 };
}

/** Page « carnet de santé » : /espaces/:id. Un changement d'identifiant remonte la page (aucune donnée mélangée). */
export default function CarnetEspace() {
  const { id } = useParams();
  const identifiant = /^\d+$/.test(id ?? "") ? Number(id) : null;
  if (identifiant === null) return <EspaceIntrouvable />;
  return <Carnet key={identifiant} id={identifiant} />;
}

function EspaceIntrouvable({ message = "Cet espace n'existe pas ou n'appartient pas à votre organisation." }) {
  useTitrePage("Espace introuvable");
  return (
    <section className="space-y-4 py-12 text-center">
      <h1 className="text-2xl font-bold text-fg">Espace introuvable</h1>
      <p className="text-fg-muted">{message}</p>
      <Link to="/espaces" className="inline-flex items-center gap-2 font-semibold text-fg underline hover:text-success">
        <ArrowLeft size={16} aria-hidden /> Retour aux espaces
      </Link>
    </section>
  );
}

function Carnet({ id }) {
  const { user } = useAuth();
  const navigate = useNavigate();
  // Lecteur : consultation seule ; technicien : planifier et terminer un arrosage ; gestionnaire : modifier l'espace
  const peutIntervenir = peut(user, "interventions");
  const peutGerer = peut(user, "gestion");
  // Horloge à la minute : heure de calcul des mesures et « il y a … » des interventions avancent seules
  const maintenant = useHorloge(60000);
  const [version, setVersion] = useState(0);
  const recharger = useCallback(() => setVersion((v) => v + 1), []);
  const [arrosage, setArrosage] = useState(false);
  const [aTerminer, setATerminer] = useState(null);
  const [edition, setEdition] = useState(false);
  // Retour d'une action : { ton: "succes" | "danger", texte }, annoncé par une région live toujours montée
  const [retour, setRetour] = useState(null);
  const succes = (texte) => setRetour({ ton: "succes", texte });
  const echec = (texte) => setRetour({ ton: "danger", texte });

  // Pas d'actualisation automatique pendant une saisie (modale ouverte) ; la première est le chargement initial
  const modaleOuverte = useRef(false);
  useEffect(() => {
    modaleOuverte.current = arrosage || Boolean(aTerminer) || edition;
  }, [arrosage, aTerminer, edition]);
  const premiereActualisation = useRef(true);
  const actualiserSeul = useCallback(() => {
    if (premiereActualisation.current) {
      premiereActualisation.current = false;
      return;
    }
    if (!modaleOuverte.current) recharger();
  }, [recharger]);
  useActualisationPeriodique(actualiserSeul, INTERVALLE_ACTUALISATION_MS);

  const chargeurs = useMemo(() => ({
    espace: (signal) => api.getEspaceVertById(id, signal),
    // Lecture du tableau de bord limitée à l'espace : statut, niveau VigiEau, décision, bascule et dose du jour
    etat: (signal) => api.getDashboardStats([id], signal).then((d) => ({
      lecture: d.capteurs.find((c) => c.espace_id === id) ?? null,
      dateCalcul: d.date_calcul,
    })),
    diagnostic: (signal) => api.diagnostiquerEspace(id, signal),
    bilans: (signal) => api.getBilansEspace(id, JOURS_HISTORIQUE, signal),
    prevision: (signal) => api.getPrevisionEspace(id, signal),
    interventions: (signal) => api.getInterventions(id, signal),
  }), [id]);

  const espace = useSection(chargeurs.espace, version);
  const etat = useSection(chargeurs.etat, version);
  const diagnostic = useSection(chargeurs.diagnostic, version);
  const bilans = useSection(chargeurs.bilans, version);
  const prevision = useSection(chargeurs.prevision, version);
  const interventions = useSection(chargeurs.interventions, version);

  const e = espace.donnees;
  useTitrePage(e ? `${e.nom} : carnet de santé` : "Carnet de santé");

  const lecture = etat.donnees?.lecture;
  const actualisation = [espace, etat, diagnostic, bilans, prevision, interventions].some((s) => s.chargement);
  const dernierBilanFao = useMemo(
    () => [...(bilans.donnees ?? [])].reverse().find((b) => typeof b.taw_mm === "number") ?? null,
    [bilans.donnees],
  );

  if (espace.premierChargement) {
    return <p role="status" className="py-12 text-center text-sm text-fg-muted">Chargement du carnet de santé…</p>;
  }
  if (espace.erreur?.status === 404) return <EspaceIntrouvable />;
  if (!e) {
    return (
      <div className="space-y-4">
        <h1 className="text-2xl font-bold text-fg">Carnet de santé</h1>
        <Alert ton="danger">Impossible de charger l'espace : {espace.erreur?.message}</Alert>
        <Button variante="secondaire" icone={RefreshCw} aria-busy={actualisation}
                onClick={() => !actualisation && recharger()}>
          Réessayer
        </Button>
      </div>
    );
  }

  const creerArrosage = async ({ volume_eau_l, terminee, realisee_le }) => {
    const decision = lecture?.decision;
    const creee = await api.createIntervention({
      espace_id: id,
      type: "arrosage",
      description: decision?.code === "arroser" && decision.date_limite
        ? `Planifiée depuis le carnet de santé (arroser au plus tard le ${formaterJour(decision.date_limite)})`
        : "Planifiée depuis le carnet de santé",
      volume_eau_l,
      statut: terminee ? "terminee" : "planifiee",
      ...(terminee && realisee_le ? { realisee_le } : {}),
    });
    setArrosage(false);
    const registre = [
      creee.secheresse_derogation && `Dérogation sécheresse : ${creee.secheresse_derogation.toLowerCase()}.`,
      creee.avertissement_secheresse,
    ].filter(Boolean).join(" ");
    succes(typeof creee.arrosage_compte_mm === "number"
      ? `Arrosage enregistré : ${formaterNombre(creee.arrosage_compte_mm, 1)} mm comptés dans le bilan. ${registre}`.trim()
      : terminee ? "Arrosage enregistré sans volume : rien n'est compté dans le bilan." : "Arrosage planifié.");
    recharger();
  };

  const terminer = async (intervention) => {
    setRetour(null);
    if (intervention.type === "arrosage") {
      setATerminer(intervention);
      return;
    }
    try {
      await api.updateIntervention(intervention.id, { statut: "terminee" });
      succes("Intervention terminée.");
      recharger();
    } catch (err) {
      echec(`Impossible de terminer l'intervention : ${err.message}`);
    }
  };

  const terminerArrosage = async ({ volume_eau_l, realisee_le }) => {
    const maj = await api.updateIntervention(aTerminer.id, { statut: "terminee", volume_eau_l, realisee_le });
    setATerminer(null);
    succes(typeof maj.arrosage_compte_mm === "number"
      ? `Arrosage terminé : ${formaterNombre(maj.arrosage_compte_mm, 1)} mm comptés dans le bilan.`
      : "Arrosage terminé sans volume : rien n'est compté dans le bilan.");
    recharger();
  };

  const dose = lecture?.dose_recommandee;
  const statut = lecture?.statut;

  return (
    <div className="space-y-6">
      <header className="space-y-4 rounded-[var(--radius-card)] border border-line bg-surface p-5 sm:p-6">
        <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
          <div className="min-w-0 space-y-2">
            <p className="text-sm font-semibold text-fg-muted">Carnet de santé</p>
            <h1 className="break-words text-3xl font-bold tracking-tight text-fg">{e.nom}</h1>
            <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-fg-muted">
              {e.ville && <span className="inline-flex items-center gap-1"><MapPin size={14} aria-hidden /> {e.ville}</span>}
              {e.type_espace && <span>{e.type_espace}</span>}
              {typeof e.surface_m2 === "number" && <span>{formaterNombre(e.surface_m2, 0)} m²</span>}
            </p>
            <div className="flex flex-wrap items-center gap-2">
              {statut ? <Badge ton={TON_STATUT[statut] ?? "neutre"}>Statut : {statut}</Badge>
                : etat.premierChargement ? null : <Badge>Statut : inconnu</Badge>}
              {lecture?.secheresse && <PastilleVigieau secheresse={lecture.secheresse} />}
            </div>
            {lecture?.timestamp && (
              <p className="text-xs text-fg-muted">
                Mesures calculées <Horodatage valeur={lecture.timestamp} maintenant={maintenant} format="moment" />
                {" ("}<Horodatage valeur={lecture.timestamp} maintenant={maintenant} />{")"}
              </p>
            )}
          </div>
          <div className="flex flex-wrap gap-2 lg:justify-end">
            {peutIntervenir && (
              <Button icone={Droplets} onClick={() => {
                setRetour(null);
                setArrosage(true);
              }}>
                Planifier l'arrosage
              </Button>
            )}
            {peutGerer && (
              <Button variante="secondaire" icone={Pencil} onClick={() => setEdition(true)}>Modifier l'espace</Button>
            )}
            {/* Jamais désactivé (le focus serait perdu) ; nom stable, état porté par aria-busy et un texte visible */}
            <span className={actualisation ? "self-center text-sm text-fg-muted" : "hidden"} aria-hidden>Actualisation…</span>
            <Button variante="secondaire" aria-busy={actualisation} onClick={() => !actualisation && recharger()}>
              <RefreshCw size={18} aria-hidden className={actualisation ? "animate-spin" : undefined} />
              Actualiser
            </Button>
          </div>
        </div>
        <MotifVigieau secheresse={lecture?.secheresse} avecIntitule className="text-sm text-fg-soft" />
        <DecisionDuJour etat={etat} maintenant={maintenant} />
      </header>

      {/* Régions live montées en permanence : un message inséré est annoncé (poliment si succès, aussitôt si échec) */}
      <div className={retour ? undefined : "sr-only"}>
        <div role="status" aria-atomic="true">
          {retour?.ton === "succes" && <Alert ton="succes" role={null}>{retour.texte}</Alert>}
        </div>
        <div role="alert" aria-atomic="true">
          {retour?.ton === "danger" && <Alert ton="danger" role={null}>{retour.texte}</Alert>}
        </div>
      </div>

      <div className="grid grid-cols-1 gap-6 xl:grid-cols-3">
        <div className="min-w-0 space-y-6 xl:col-span-2">
          <PourquoiCeStatut diagnostic={diagnostic} />
          <HistoriqueReserve bilans={bilans} reserveMax={e.reserve_utile_effective_mm} maintenant={maintenant} />
          <PrevisionSeptJours prevision={prevision} dernierBilan={dernierBilanFao} maintenant={maintenant} />
          <TermesDuBilan bilans={bilans} maintenant={maintenant} />
        </div>
        <div className="min-w-0 space-y-6">
          <InterventionsRecentes interventions={interventions} maintenant={maintenant}
                                 onTerminer={peutIntervenir ? terminer : null} />
          <InformationsAgronomiques espace={e} secheresse={lecture?.secheresse} maintenant={maintenant} />
          <SectionsEnAttente />
        </div>
      </div>

      {arrosage && (
        <ModaleArrosage
          titre={`Arroser « ${e.nom} »`}
          description="Volume pré-rempli avec la dose recommandée par le bilan hydrique (modifiable)."
          volumeInitial={dose?.litres ?? undefined}
          aide={dose && dose.mm > 0
            ? `Dose recommandée pour remplir la réserve : ${formaterDose(dose)}.${dose.litres === null ? " Renseignez la surface de l'espace pour l'obtenir en litres." : ""}`
            : "Aucune dose calculée pour cet espace (réserve pleine ou bilan hydrique pas encore disponible)."}
          libelleValider="Enregistrer l'arrosage"
          avertissement={avertissementSecheresse(lecture?.secheresse)}
          proposerTerminee
          onValider={creerArrosage}
          onClose={() => setArrosage(false)}
        />
      )}
      {aTerminer && (
        <ModaleArrosage
          titre={`Terminer l'arrosage : ${e.nom}`}
          description="Saisissez le volume réellement apporté et l'heure de l'arrosage."
          volumeInitial={aTerminer.volume_eau_l ?? undefined}
          aide="Compté aussitôt dans le bilan hydrique (volume / surface de l'espace). Vide : rien n'est compté."
          libelleValider="Terminer l'arrosage"
          onValider={terminerArrosage}
          onClose={() => setATerminer(null)}
        />
      )}
      {edition && (
        <EditSpaceModal
          espace={e}
          onClose={() => setEdition(false)}
          onSuccess={(resultat) => {
            setEdition(false);
            if (resultat?.supprime) {
              navigate("/espaces", { replace: true });
              return;
            }
            window.dispatchEvent(new CustomEvent(ESPACE_MODIFIE, { detail: { id } }));
            recharger();
          }}
        />
      )}
    </div>
  );
}
