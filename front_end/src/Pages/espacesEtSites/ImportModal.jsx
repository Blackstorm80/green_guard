import { useEffect, useId, useRef, useState } from "react";
import { ArrowLeft, Download, FileUp, MapPin } from "lucide-react";
import { Link } from "react-router-dom";
import { api } from "../../services/api";
import { Modal } from "../../components/ui/Modal";
import { Button } from "../../components/ui/Button";
import { Alert, Badge } from "../../components/ui/Card";
import { Etapes } from "../../components/ui/Etapes";
import { enregistrerFichier } from "../../lib/fichiers";
import {
  bilanImport, compterParFiltre, descriptionFichier, ETAPES_IMPORT, FILTRES_LIGNES, filtrerLignes,
  LIGNES_AFFICHEES_MAX, libellePosition, libelleValidation, resumeApercu, resumeGeocodage, verifierFichier,
} from "../../lib/importEspaces";

const CREES_AFFICHES_MAX = 8;

/** Statut d'une ligne : erreur (non importée), à vérifier (avertissements) ou prête. */
function StatutLigne({ ligne }) {
  if (ligne.statut === "erreur") return <Badge ton="danger">Erreur</Badge>;
  if (ligne.avertissements.length) return <Badge ton="alerte">À vérifier</Badge>;
  return <Badge ton="succes">Prête</Badge>;
}

function TableauLignes({ lignes, legende }) {
  const affichees = lignes.slice(0, LIGNES_AFFICHEES_MAX);
  return (
    <>
      <div className="max-h-[45vh] overflow-auto rounded-xl border border-line">
        <table className="w-full text-left text-sm">
          <caption className="sr-only">{legende}</caption>
          <thead className="sticky top-0 bg-surface-raised text-xs font-bold uppercase text-fg-muted">
            <tr>
              <th scope="col" className="px-3 py-2">Ligne</th>
              <th scope="col" className="px-3 py-2">Nom</th>
              <th scope="col" className="px-3 py-2">Commune</th>
              <th scope="col" className="px-3 py-2">Position</th>
              <th scope="col" className="px-3 py-2">Contrôle</th>
            </tr>
          </thead>
          <tbody>
            {affichees.map((ligne) => (
              <tr key={ligne.numero} className="border-t border-line align-top">
                <td className="px-3 py-2 tabular-nums text-fg-muted">{ligne.numero}</td>
                <th scope="row" className="px-3 py-2 font-semibold text-fg">{ligne.nom || "—"}</th>
                <td className="px-3 py-2 text-fg-soft">{ligne.commune || "—"}</td>
                <td className="px-3 py-2 text-fg-soft">{libellePosition(ligne)}</td>
                <td className="px-3 py-2">
                  <StatutLigne ligne={ligne} />
                  {(ligne.erreurs.length > 0 || ligne.avertissements.length > 0) && (
                    <ul className="mt-1 space-y-0.5 text-xs">
                      {ligne.erreurs.map((m) => <li key={m} className="text-danger">{m}</li>)}
                      {ligne.avertissements.map((m) => <li key={m} className="text-warning">{m}</li>)}
                    </ul>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {lignes.length > affichees.length && (
        <p className="text-xs text-fg-muted">
          {affichees.length} premières lignes affichées sur {lignes.length} : filtrez pour voir les autres.
        </p>
      )}
    </>
  );
}

/**
 * Import du patrimoine en trois étapes : le fichier (avec son modèle), l'aperçu (rien n'est écrit : chaque ligne
 * contrôlée, position lue ou géocodée), puis le bilan après validation. Le même fichier est renvoyé pour la
 * validation : le serveur ne garde rien entre les deux.
 */
export default function ImportModal({ onClose, onSuccess }) {
  const [etape, setEtape] = useState(0);
  const [fichier, setFichier] = useState(null);
  const [rapport, setRapport] = useState(null);
  const [filtre, setFiltre] = useState("toutes");
  const [erreur, setErreur] = useState("");
  const [envoi, setEnvoi] = useState(false);
  const [modele, setModele] = useState(false);
  const idFichier = useId();
  // Titre de l'étape : reçoit le focus à chaque changement d'étape, pour que la suite soit annoncée
  const titreEtape = useRef(null);
  const premierRendu = useRef(true);

  useEffect(() => {
    if (premierRendu.current) {
      premierRendu.current = false;
      return;
    }
    titreEtape.current?.focus();
  }, [etape]);

  const telechargerModele = async () => {
    setErreur("");
    setModele(true);
    try {
      enregistrerFichier(await api.telechargerModeleImport(), "modele_import_espaces.csv");
    } catch (err) {
      setErreur(err.message);
    } finally {
      setModele(false);
    }
  };

  const analyser = async (e) => {
    e.preventDefault();
    const probleme = verifierFichier(fichier);
    if (probleme) {
      setErreur(probleme);
      return;
    }
    setErreur("");
    setEnvoi(true);
    try {
      setRapport(await api.importerEspaces(fichier, "apercu"));
      setFiltre("toutes");
      setEtape(1);
    } catch (err) {
      setErreur(err.message);
    } finally {
      setEnvoi(false);
    }
  };

  const importer = async () => {
    setErreur("");
    setEnvoi(true);
    try {
      setRapport(await api.importerEspaces(fichier, "validation"));
      setEtape(2);
      onSuccess();
    } catch (err) {
      setErreur(err.message);
    } finally {
      setEnvoi(false);
    }
  };

  const recommencer = () => {
    setRapport(null);
    setErreur("");
    setEtape(0);
  };

  const comptes = rapport ? compterParFiltre(rapport.lignes) : {};
  const geocodage = rapport ? resumeGeocodage(rapport.geocodage) : null;
  const bilan = etape === 2 ? bilanImport(rapport.resume) : null;
  const crees = etape === 2 ? rapport.lignes.filter((l) => l.espace_id) : [];
  const nonImportees = etape === 2 ? rapport.lignes.filter((l) => !l.espace_id) : [];

  return (
    <Modal titre="Importer des espaces" description="Créez d'un coup les espaces d'un tableur (CSV)."
           onClose={onClose} largeur="max-w-4xl">
      <div className="space-y-6">
        <Etapes etapes={ETAPES_IMPORT} courante={etape} label="Étapes de l'import" />

        {etape === 0 && (
          <form onSubmit={analyser} className="space-y-5" noValidate>
            <h3 ref={titreEtape} tabIndex={-1} className="focus:outline-none sr-only">Le fichier</h3>
            <ul className="list-disc space-y-1 pl-5 text-sm text-fg-soft">
              <li>Une ligne par espace ; seule la colonne <strong>nom</strong> est obligatoire.</li>
              <li>
                Position : <strong>latitude et longitude</strong>, ou une <strong>adresse et sa commune</strong>,
                retrouvées par le géocodage de l'IGN.
              </li>
              <li>Depuis Excel : Fichier › Enregistrer sous › CSV UTF-8. Rien n'est créé avant votre validation.</li>
            </ul>
            <Button variante="secondaire" taille="sm" icone={Download} onClick={telechargerModele} chargement={modele}>
              Télécharger le modèle
            </Button>
            <div>
              <label htmlFor={idFichier} className="block text-sm font-semibold text-fg">Fichier CSV</label>
              <input
                id={idFichier}
                type="file"
                accept=".csv,.tsv,.txt,text/csv"
                onChange={(e) => {
                  setFichier(e.target.files?.[0] ?? null);
                  setErreur("");
                }}
                className="mt-2 block w-full rounded-[var(--radius-control)] border border-line bg-canvas p-2 text-sm text-fg-soft file:mr-4 file:rounded-[var(--radius-control)] file:border-0 file:bg-surface-raised file:px-4 file:py-2 file:font-semibold file:text-fg hover:file:bg-surface-strong"
              />
            </div>
            {erreur && <Alert ton="danger">{erreur}</Alert>}
            <div className="flex flex-col-reverse gap-3 sm:flex-row sm:justify-between">
              <Button variante="fantome" onClick={onClose}>Annuler</Button>
              <Button type="submit" icone={FileUp} chargement={envoi}>{envoi ? "Analyse…" : "Analyser le fichier"}</Button>
            </div>
          </form>
        )}

        {etape === 1 && rapport && (
          <div className="space-y-4">
            <h3 ref={titreEtape} tabIndex={-1} className="focus:outline-none text-base font-bold text-fg">{resumeApercu(rapport.resume)}</h3>
            <p className="text-sm text-fg-muted">
              {descriptionFichier(rapport)}
              {rapport.colonnes_ignorees.length > 0 && ` Colonnes ignorées : ${rapport.colonnes_ignorees.join(", ")}.`}
            </p>
            {geocodage && (
              <Alert ton={rapport.geocodage.indisponible ? "alerte" : "info"}>
                <span className="flex items-start gap-2">
                  <MapPin size={16} aria-hidden className="mt-0.5 shrink-0" />
                  <span>{geocodage} Source : {rapport.geocodage.source}.</span>
                </span>
              </Alert>
            )}
            <div role="group" aria-label="Filtrer les lignes" className="flex flex-wrap gap-2">
              {FILTRES_LIGNES.map(({ cle, libelle }) => (
                <Button key={cle} taille="sm" variante={filtre === cle ? "primaire" : "secondaire"}
                        aria-pressed={filtre === cle} onClick={() => setFiltre(cle)}>
                  {libelle} ({comptes[cle]})
                </Button>
              ))}
            </div>
            <TableauLignes lignes={filtrerLignes(rapport.lignes, filtre)} legende="Lignes du fichier et leur contrôle" />
            {erreur && <Alert ton="danger">{erreur}</Alert>}
            <div className="flex flex-col-reverse gap-3 sm:flex-row sm:justify-between">
              <Button variante="fantome" icone={ArrowLeft} onClick={recommencer}>Autre fichier</Button>
              <Button onClick={importer} chargement={envoi} disabled={!rapport.resume.valides}>
                {envoi ? "Import…" : libelleValidation(rapport.resume.valides)}
              </Button>
            </div>
          </div>
        )}

        {etape === 2 && bilan && (
          <div className="space-y-4">
            <h3 ref={titreEtape} tabIndex={-1} className="focus:outline-none sr-only">Le bilan</h3>
            <Alert ton={crees.length ? "succes" : "alerte"}>{bilan.titre}</Alert>
            {crees.length > 0 && (
              <ul className="grid gap-1 text-sm sm:grid-cols-2">
                {crees.slice(0, CREES_AFFICHES_MAX).map((l) => (
                  <li key={l.numero}>
                    <Link to={`/espaces/${l.espace_id}`} className="font-semibold text-fg underline hover:text-success">{l.nom}</Link>
                  </li>
                ))}
                {crees.length > CREES_AFFICHES_MAX && (
                  <li className="text-fg-muted">et {crees.length - CREES_AFFICHES_MAX} autres, dans la liste des espaces</li>
                )}
              </ul>
            )}
            {bilan.detail && (
              <>
                <p className="text-sm text-fg-soft">{bilan.detail}</p>
                <TableauLignes lignes={nonImportees} legende="Lignes non importées et leur contrôle" />
              </>
            )}
            <div className="flex justify-end">
              <Button onClick={onClose}>Terminer</Button>
            </div>
          </div>
        )}
      </div>
    </Modal>
  );
}
