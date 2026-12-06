import { useRef, useState } from "react";
import { ArrowLeft, ArrowRight, Check, Crosshair, Sparkles } from "lucide-react";
import { api } from "../../services/api";
import { Modal } from "../../components/ui/Modal";
import { Button } from "../../components/ui/Button";
import { Alert } from "../../components/ui/Card";
import { Champ, ChoixSensibilite, ChoixSourceEau, Choix } from "./champsEspace";
import { aujourdhuiSaisie, nombreOuVide, TYPES_ESPACE, TYPES_SOL } from "../../lib/referentiels";
import { completudeFiche, ETAPES_CREATION } from "../../lib/creationEspace";

const INITIAL = {
  nom: "", type_espace: "Parc", ville: "", latitude: "", longitude: "",
  surface_m2: "", type_sol: "", source_eau: "reseau", sensibilite: "aucune", date_plantation: "",
  ph_actuel: "", profondeur_racinaire: "", reserve_utile_max: "", coefficient_cultural: "",
};

/** Indicateur d'étapes : pastilles numérotées, l'étape courante annoncée (aria-current). */
function Etapes({ courante }) {
  return (
    <ol className="flex items-center gap-3" aria-label="Étapes de la création">
      {ETAPES_CREATION.map((etape, index) => {
        const faite = index < courante;
        const active = index === courante;
        return (
          <li key={etape} className="flex flex-1 items-center gap-3" aria-current={active ? "step" : undefined}>
            <span className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-sm font-bold ${
              faite ? "bg-primary text-on-accent" : active ? "border-2 border-primary text-primary" : "border border-line-strong text-fg-muted"}`}>
              {faite ? <Check size={16} aria-hidden /> : index + 1}
            </span>
            <span className={`text-sm font-semibold ${active ? "text-fg" : "text-fg-muted"}`}>
              {etape}
              {faite && <span className="sr-only"> (terminée)</span>}
            </span>
            {index < ETAPES_CREATION.length - 1 && <span aria-hidden className={`h-0.5 flex-1 rounded ${faite ? "bg-primary" : "bg-line"}`} />}
          </li>
        );
      })}
    </ol>
  );
}

/** Jauge de complétude : plus la fiche est remplie, plus les conseils d'arrosage sont précis. */
function JaugeCompletude({ valeurs }) {
  const { pourcentage, message } = completudeFiche(valeurs);
  return (
    <div className="rounded-xl border border-line bg-surface-raised p-3">
      <div className="flex items-center justify-between gap-3 text-sm">
        <span className="flex items-center gap-2 font-semibold text-fg">
          <Sparkles size={16} aria-hidden className="text-primary" /> Fiche complète à {pourcentage} %
        </span>
        <span className="text-fg-muted">{message}</span>
      </div>
      <div className="mt-2 h-2 overflow-hidden rounded-full bg-line" role="progressbar" aria-label="Complétude de la fiche"
           aria-valuemin={0} aria-valuemax={100} aria-valuenow={pourcentage}>
        <div className="h-full rounded-full bg-primary transition-all duration-500" style={{ width: `${pourcentage}%` }} />
      </div>
    </div>
  );
}

/**
 * Création d'un espace en deux étapes : l'essentiel (5 champs, dont la position), puis le terrain (facultatif,
 * 5 champs) et des réglages experts repliés. L'espace peut être créé dès la première étape : les valeurs omises
 * sont déduites par le serveur (réserve utile FAO-56, profondeur selon le type d'espace, réseau d'eau potable).
 */
export default function AddSpaceModal({ onClose, onSuccess }) {
  const [valeurs, setValeurs] = useState(INITIAL);
  const [etape, setEtape] = useState(0);
  const [erreur, setErreur] = useState("");
  const [envoi, setEnvoi] = useState(false);
  const [localisation, setLocalisation] = useState("");
  const formulaire = useRef(null);
  const onChange = (e) => setValeurs((v) => ({ ...v, [e.target.name]: e.target.value }));
  const lie = { valeurs, onChange };

  const essentielValide = () => formulaire.current?.reportValidity() ?? true;

  const utiliserMaPosition = () => {
    if (!navigator.geolocation) {
      setLocalisation("La géolocalisation n'est pas disponible sur cet appareil.");
      return;
    }
    setLocalisation("Recherche de votre position…");
    navigator.geolocation.getCurrentPosition(
      ({ coords }) => {
        setValeurs((v) => ({ ...v, latitude: coords.latitude.toFixed(5), longitude: coords.longitude.toFixed(5) }));
        setLocalisation("Position renseignée.");
      },
      () => setLocalisation("Position refusée ou introuvable : saisissez les coordonnées."),
      { enableHighAccuracy: true, timeout: 10000 },
    );
  };

  const creer = async () => {
    if (etape === 0 && !essentielValide()) return;
    setErreur("");
    setEnvoi(true);
    try {
      // Le propriétaire est déduit de la session côté serveur : aucun user_id envoyé
      await api.createEspace({
        nom: valeurs.nom.trim(),
        type_espace: valeurs.type_espace || undefined,
        ville: valeurs.ville.trim() || undefined,
        latitude: Number(valeurs.latitude),
        longitude: Number(valeurs.longitude),
        surface_m2: nombreOuVide(valeurs.surface_m2),
        type_sol: valeurs.type_sol || undefined,
        source_eau: valeurs.source_eau,
        sensibilite: valeurs.sensibilite,
        date_plantation: valeurs.date_plantation || undefined,
        ph_actuel: nombreOuVide(valeurs.ph_actuel),
        profondeur_racinaire: nombreOuVide(valeurs.profondeur_racinaire),
        reserve_utile_max: nombreOuVide(valeurs.reserve_utile_max),
        coefficient_cultural: nombreOuVide(valeurs.coefficient_cultural),
      });
      onSuccess();
      onClose();
    } catch (err) {
      setErreur(err.message);
    } finally {
      setEnvoi(false);
    }
  };

  const continuer = () => {
    if (essentielValide()) setEtape(1);
  };

  return (
    <Modal titre="Nouvel espace vert" onClose={onClose} largeur="max-w-2xl">
      <form ref={formulaire} noValidate={etape === 1} className="space-y-6"
            onSubmit={(e) => { e.preventDefault(); if (etape === 0) continuer(); else creer(); }}>
        <Etapes courante={etape} />
        <JaugeCompletude valeurs={valeurs} />

        {etape === 0 ? (
          <fieldset className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <legend className="sr-only">L'essentiel</legend>
            <Champ {...lie} nom="nom" label="Nom de l'espace" required placeholder="Ex. Square de la Mairie" className="sm:col-span-2" autoFocus />
            <Choix {...lie} nom="type_espace" label="Type d'espace" options={TYPES_ESPACE} />
            <Champ {...lie} nom="ville" label="Ville ou commune" placeholder="Ex. Saint-Priest" />
            <Champ {...lie} nom="latitude" label="Latitude" type="number" step="any" min="-90" max="90" required placeholder="45.764" />
            <Champ {...lie} nom="longitude" label="Longitude" type="number" step="any" min="-180" max="180" required placeholder="4.835" />
            <div className="flex flex-wrap items-center gap-3 sm:col-span-2">
              <Button variante="secondaire" taille="sm" icone={Crosshair} onClick={utiliserMaPosition}>Ma position</Button>
              <span role="status" className="text-sm text-fg-muted">{localisation}</span>
            </div>
          </fieldset>
        ) : (
          <>
            <fieldset className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <legend className="sr-only">Le terrain (facultatif)</legend>
              <Champ {...lie} nom="surface_m2" label="Surface (m²)" type="number" min="0" step="any" placeholder="Ex. 1200" autoFocus />
              <Choix {...lie} nom="type_sol" label="Type de sol" options={TYPES_SOL} />
              <ChoixSourceEau {...lie} />
              <ChoixSensibilite {...lie} />
              <Champ {...lie} nom="date_plantation" label="Date de plantation" type="date" max={aujourdhuiSaisie()} />
            </fieldset>
            <details className="rounded-xl border border-line p-4">
              <summary className="cursor-pointer text-sm font-semibold text-fg-soft">Réglages experts</summary>
              <div className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2">
                <Champ {...lie} nom="profondeur_racinaire" label="Profondeur racinaire (cm)" type="number" min="1" step="any" placeholder="Auto" />
                <Champ {...lie} nom="reserve_utile_max" label="Réserve utile (mm)" type="number" min="1" step="any" placeholder="Auto" />
                <Champ {...lie} nom="coefficient_cultural" label="Coefficient paysager" type="number" min="0.1" max="3" step="0.05" placeholder="0,8" />
                <Champ {...lie} nom="ph_actuel" label="pH du sol" type="number" min="0" max="14" step="0.1" placeholder="7" />
              </div>
            </details>
          </>
        )}

        {erreur && <Alert ton="danger">{erreur}</Alert>}

        <div className="flex flex-col-reverse gap-3 sm:flex-row sm:items-center sm:justify-between">
          {etape === 0
            ? <Button variante="fantome" onClick={onClose}>Annuler</Button>
            : <Button variante="fantome" icone={ArrowLeft} onClick={() => setEtape(0)}>Retour</Button>}
          <div className="flex flex-col-reverse gap-3 sm:flex-row">
            {etape === 0 && (
              <Button variante="secondaire" onClick={creer} chargement={envoi}>Créer maintenant</Button>
            )}
            {etape === 0
              ? <Button type="submit">Continuer <ArrowRight size={16} aria-hidden /></Button>
              : <Button type="submit" chargement={envoi}>{envoi ? "Création…" : "Créer l'espace"}</Button>}
          </div>
        </div>
      </form>
    </Modal>
  );
}
