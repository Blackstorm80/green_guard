import { useEffect, useRef, useState } from "react";
import { useLocation } from "react-router-dom";
import { Layers } from "lucide-react";
import { useAuth } from "../../context/AuthContext";
import { api } from "../../services/api";
import { peut } from "../../lib/referentiels";
import { CRITERES_ZONES, resumeReglagesZones } from "../../lib/zones";
import { Button } from "../../components/ui/Button";
import { Alert, Card } from "../../components/ui/Card";
import { cn } from "../../lib/utils";

/**
 * Réglages des zones intelligentes (GET/PUT /organisations/moi/zones). Les zones sont recalculées automatiquement
 * à chaque changement du patrimoine ; enregistrer les réglages les recalcule tout de suite. Lecture seule pour les
 * rôles sans gestion. Ancre #zones (lien depuis la page Espaces).
 */
export default function ZonesIntelligentes() {
  const { user } = useAuth();
  const modifiable = peut(user, "gestion");
  const [reglages, setReglages] = useState(null);
  const [zones, setZones] = useState([]);
  const [enCours, setEnCours] = useState(false);
  const [message, setMessage] = useState(null);
  const { hash } = useLocation();
  const carte = useRef(null);

  useEffect(() => {
    const controle = new AbortController();
    api.getReglagesZones(controle.signal)
      .then((lus) => {
        setReglages(lus);
        setZones(lus.zones);
      })
      .catch((err) => {
        if (err.name !== "AbortError") setMessage({ ton: "danger", texte: `Réglages indisponibles : ${err.message}.` });
      });
    return () => controle.abort();
  }, []);

  // Lien « Régler les zones » de la page Espaces : la section s'affiche une fois chargée
  const charge = reglages !== null;
  useEffect(() => {
    if (charge && hash === "#zones") carte.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [charge, hash]);

  if (!reglages) {
    return (
      <Card id="zones" aria-labelledby="titre-zones">
        <h2 id="titre-zones" className="text-lg font-semibold text-fg">Zones intelligentes</h2>
        {message ? <Alert ton={message.ton} className="mt-3">{message.texte}</Alert>
          : <p role="status" className="mt-3 text-sm text-fg-muted">Chargement…</p>}
      </Card>
    );
  }

  const changer = (champ, valeur) => setReglages((r) => ({ ...r, [champ]: valeur }));
  const basculerCritere = (cle) =>
    changer("criteres", reglages.criteres.includes(cle)
      ? reglages.criteres.filter((c) => c !== cle) : [...reglages.criteres, cle]);

  const enregistrer = async (e) => {
    e.preventDefault();
    setEnCours(true);
    setMessage(null);
    try {
      const { mode, rayon_max_km, nombre_zones, criteres, recalcul_auto, notifier } = reglages;
      const lus = await api.updateReglagesZones({ mode, rayon_max_km: Number(rayon_max_km),
        nombre_zones: Number(nombre_zones), criteres, recalcul_auto, notifier });
      setReglages(lus);
      setZones(lus.zones);
      setMessage({ ton: "succes", texte: `Réglages enregistrés : ${lus.zones.length} zone(s) recalculée(s).` });
    } catch (err) {
      setMessage({ ton: "danger", texte: `Réglages non enregistrés : ${err.message}.` });
    } finally {
      setEnCours(false);
    }
  };

  const recalculer = async () => {
    setEnCours(true);
    setMessage(null);
    try {
      const res = await api.rebuildZones();
      setZones(await api.getZones());
      setMessage({ ton: "succes", texte: res.message });
    } catch (err) {
      setMessage({ ton: "danger", texte: err.message });
    } finally {
      setEnCours(false);
    }
  };

  const champ = "w-full rounded-[var(--radius-control)] border border-line bg-canvas px-3 py-2 text-fg";

  return (
    <Card id="zones" ref={carte} aria-labelledby="titre-zones" className="scroll-mt-6">
      <h2 id="titre-zones" className="flex items-center gap-2 text-lg font-semibold text-fg">
        <Layers size={20} aria-hidden className="text-fg-muted" />
        Zones intelligentes
      </h2>
      <p className="mt-1 text-sm text-fg-muted">{resumeReglagesZones(reglages)}</p>

      <form onSubmit={enregistrer} className="mt-4 space-y-5">
        <fieldset disabled={!modifiable} className="space-y-5">
          <legend className="sr-only">Réglages du regroupement</legend>

          <div role="radiogroup" aria-label="Mode de regroupement" className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            {[
              { valeur: "auto", libelle: "Automatique", detail: "Selon la distance entre espaces" },
              { valeur: "fixe", libelle: "Nombre fixe", detail: "Toujours le même nombre de zones" },
            ].map(({ valeur, libelle, detail }) => (
              <label key={valeur} className={cn(
                "flex cursor-pointer items-start gap-3 rounded-[var(--radius-control)] border p-3",
                "has-[:focus-visible]:outline has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-focus",
                reglages.mode === valeur ? "border-primary bg-success-soft" : "border-line hover:bg-surface-raised")}>
                <input type="radio" name="mode-zones" value={valeur} checked={reglages.mode === valeur}
                       onChange={() => changer("mode", valeur)} className="sr-only" />
                <span>
                  <span className="block font-semibold text-fg">{libelle}</span>
                  <span className="block text-sm text-fg-muted">{detail}</span>
                </span>
              </label>
            ))}
          </div>

          {reglages.mode === "auto" ? (
            <div>
              <label htmlFor="rayon-zones" className="flex justify-between text-sm font-semibold text-fg">
                <span>Rayon maximal d'une zone</span>
                <span>{Number(reglages.rayon_max_km).toLocaleString("fr-FR")} km</span>
              </label>
              <input id="rayon-zones" type="range" min="0.2" max="10" step="0.1" value={reglages.rayon_max_km}
                     onChange={(e) => changer("rayon_max_km", e.target.value)} className="mt-2 w-full accent-primary" />
            </div>
          ) : (
            <div className="max-w-xs">
              <label htmlFor="nombre-zones" className="block text-sm font-semibold text-fg">Nombre de zones</label>
              <input id="nombre-zones" type="number" min="1" max="30" required value={reglages.nombre_zones}
                     onChange={(e) => changer("nombre_zones", e.target.value)} className={cn(champ, "mt-1")} />
            </div>
          )}

          <fieldset>
            <legend className="text-sm font-semibold text-fg">Ne jamais réunir deux espaces dont diffère…</legend>
            <div className="mt-2 flex flex-wrap gap-2">
              {CRITERES_ZONES.map(({ cle, libelle }) => (
                <label key={cle} className={cn(
                  "flex cursor-pointer items-center gap-2 rounded-full border px-3 py-1.5 text-sm",
                  "has-[:focus-visible]:outline has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-focus",
                  reglages.criteres.includes(cle) ? "border-primary bg-success-soft text-fg" : "border-line text-fg-muted")}>
                  <input type="checkbox" checked={reglages.criteres.includes(cle)} onChange={() => basculerCritere(cle)}
                         className="accent-primary" />
                  {libelle}
                </label>
              ))}
            </div>
          </fieldset>

          {[
            { champ: "recalcul_auto", libelle: "Recalcul automatique à chaque changement d'espace" },
            { champ: "notifier", libelle: "Me prévenir quand les zones changent" },
          ].map(({ champ: cle, libelle }) => (
            <div key={cle} className="flex items-center justify-between gap-4">
              <label htmlFor={`zones-${cle}`} className="font-semibold text-fg">{libelle}</label>
              <input id={`zones-${cle}`} type="checkbox" role="switch" checked={reglages[cle]}
                     onChange={(e) => changer(cle, e.target.checked)}
                     className="h-5 w-5 shrink-0 cursor-pointer accent-primary" />
            </div>
          ))}
        </fieldset>

        {modifiable && (
          <div className="flex flex-wrap gap-3">
            <Button type="submit" chargement={enCours}>Enregistrer et recalculer</Button>
            <Button type="button" variante="secondaire" onClick={recalculer} disabled={enCours || zones.length === 0}>
              Recalculer maintenant
            </Button>
          </div>
        )}
      </form>

      <div aria-live="polite" className="mt-3">
        {message && <Alert ton={message.ton} role={null}>{message.texte}</Alert>}
      </div>

      {zones.length > 0 && (
        <ul aria-label="Zones actuelles" className="mt-4 flex flex-wrap gap-2">
          {zones.map((z) => (
            <li key={z.id} className="rounded-full bg-surface-raised px-3 py-1 text-sm text-fg">
              {z.nom} <span className="text-fg-muted">· {z.nb_espaces}</span>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
