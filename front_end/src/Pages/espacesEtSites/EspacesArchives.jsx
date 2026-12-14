import { useEffect, useState } from "react";
import { ArchiveRestore, Trash2 } from "lucide-react";
import { api } from "../../services/api";
import { Button } from "../../components/ui/Button";
import { Alert } from "../../components/ui/Card";

const formatDate = (iso) => (iso ? new Date(iso).toLocaleDateString("fr-FR") : "");

/** Espaces archivés (administrateur) : restauration, ou suppression définitive confirmée par le nom exact. */
export default function EspacesArchives({ onRestaure }) {
  const [archives, setArchives] = useState(null);
  const [erreur, setErreur] = useState("");
  const [enCours, setEnCours] = useState(null);
  const [aSupprimer, setASupprimer] = useState(null);   // espace dont la suppression définitive est demandée
  const [confirmation, setConfirmation] = useState("");

  const charger = async (signal) => {
    try {
      setArchives(await api.getEspacesArchives(signal));
    } catch (err) {
      if (err.name !== "AbortError") setErreur(err.message);
    }
  };

  useEffect(() => {
    const controleur = new AbortController();
    charger(controleur.signal);
    return () => controleur.abort();
  }, []);

  const restaurer = async (espace) => {
    setErreur("");
    setEnCours(espace.id);
    try {
      await api.restaurerEspace(espace.id);
      await charger();
      onRestaure?.();
    } catch (err) {
      setErreur(err.message);
    } finally {
      setEnCours(null);
    }
  };

  const supprimer = async (e) => {
    e.preventDefault();
    setErreur("");
    setEnCours(aSupprimer.id);
    try {
      await api.supprimerEspaceDefinitivement(aSupprimer.id, confirmation);
      setASupprimer(null);
      setConfirmation("");
      await charger();
    } catch (err) {
      setErreur(err.message);
    } finally {
      setEnCours(null);
    }
  };

  return (
    <section aria-labelledby="titre-archives" className="space-y-4 rounded-2xl border border-line bg-surface p-5">
      <div>
        <h2 id="titre-archives" className="text-lg font-bold text-fg">Espaces archivés</h2>
        <p className="text-sm text-fg-muted">
          Hors des listes et des calculs, leur historique et le registre sécheresse restent conservés.
        </p>
      </div>
      {erreur && <Alert ton="danger">{erreur}</Alert>}
      {archives === null && !erreur && <p role="status" className="text-sm text-fg-muted">Chargement…</p>}
      {archives?.length === 0 && <p className="text-sm text-fg-muted">Aucun espace archivé.</p>}
      <ul className="divide-y divide-line">
        {archives?.map((espace) => (
          <li key={espace.id} className="flex flex-col gap-3 py-3">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <p className="font-semibold text-fg">{espace.nom}</p>
                <p className="text-xs text-fg-muted">
                  {[espace.ville, espace.archive_le && `archivé le ${formatDate(espace.archive_le)}`].filter(Boolean).join(" · ")}
                </p>
              </div>
              <div className="flex gap-2">
                <Button variante="secondaire" taille="sm" icone={ArchiveRestore} chargement={enCours === espace.id}
                        onClick={() => restaurer(espace)} aria-label={`Restaurer ${espace.nom}`}>
                  Restaurer
                </Button>
                <Button variante="fantome" taille="sm" icone={Trash2} className="text-danger hover:text-danger"
                        onClick={() => { setASupprimer(espace); setConfirmation(""); }}
                        aria-label={`Supprimer définitivement ${espace.nom}`}>
                  Supprimer définitivement
                </Button>
              </div>
            </div>
            {aSupprimer?.id === espace.id && (
              <form onSubmit={supprimer} className="flex flex-col gap-2 rounded-xl border border-danger/40 p-3">
                <label htmlFor={`confirmation-${espace.id}`} className="text-sm text-fg">
                  Efface aussi son historique, ses arrosages et le registre sécheresse associé. Recopiez
                  « <strong>{espace.nom}</strong> » pour confirmer.
                </label>
                <input id={`confirmation-${espace.id}`} value={confirmation} autoComplete="off"
                       onChange={(e) => setConfirmation(e.target.value)}
                       className="rounded-lg border border-line bg-canvas px-3 py-2 text-fg outline-none focus:ring-1 focus:ring-focus" />
                <div className="flex gap-2">
                  <Button type="submit" variante="danger" taille="sm" chargement={enCours === espace.id}
                          disabled={confirmation.trim() !== espace.nom.trim()}>
                    Supprimer définitivement
                  </Button>
                  <Button variante="fantome" taille="sm" onClick={() => setASupprimer(null)}>Annuler</Button>
                </div>
              </form>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}
