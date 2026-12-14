import { useState } from "react";
import { Link } from "react-router-dom";
import { Check, Droplets, Mail, MapPin, Plus } from "lucide-react";
import { Button } from "../../components/ui/Button";
import { cn } from "../../lib/utils";
import AddSpaceModal from "../espacesEtSites/AddSpaceModal";

/**
 * Tableau de bord d'une organisation sans espace : trois premiers pas au lieu de cartes vides (statut, santé,
 * indicateurs n'ont aucun sens à zéro espace). Le premier espace se crée sur place ; le tableau de bord se recharge
 * ensuite et quitte cet écran. Les rôles sans gestion voient seulement qu'aucun espace n'est encore suivi.
 */
export function PremiersPas({ user, peutGerer, onEspaceCree }) {
  const [creation, setCreation] = useState(false);
  const pointDuMatin = Boolean(user?.point_du_matin);

  if (!peutGerer) {
    return (
      <div className="rounded-2xl border border-dashed border-line bg-surface/40 p-8 text-center">
        <MapPin size={40} aria-hidden className="mx-auto text-fg-subtle" />
        <p className="mt-3 text-lg font-bold text-fg">Aucun espace vert suivi pour le moment</p>
        <p className="mt-1 text-sm text-fg-muted">Le tableau de bord se remplira dès qu'un gestionnaire aura ajouté un espace.</p>
      </div>
    );
  }

  const etapes = [
    { cle: "espace", icone: MapPin, titre: "Ajoutez votre premier espace", detail: "Un nom et une position suffisent.",
      fait: false, action: <Button icone={Plus} onClick={() => setCreation(true)}>Ajouter un espace</Button> },
    { cle: "bilan", icone: Droplets, titre: "Recevez vos premières doses", detail: "Bilan hydrique calculé dans l'heure.",
      fait: false },
    { cle: "matin", icone: Mail, titre: "Activez le point du matin", detail: "Un e-mail avant les tournées.",
      fait: pointDuMatin,
      action: !pointDuMatin && (
        <Link to="/parametres#point-du-matin" className="text-sm font-semibold text-fg underline hover:text-success">
          Activer
        </Link>
      ) },
  ];
  const faites = etapes.filter((e) => e.fait).length;

  return (
    <section aria-labelledby="titre-premiers-pas" className="rounded-2xl border border-line bg-surface p-6 sm:p-8">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 id="titre-premiers-pas" className="text-2xl font-black tracking-tight text-fg">Bienvenue sur GreenGuard 🌱</h2>
          <p className="mt-1 text-fg-muted">Trois pas pour arroser au bon moment, avec la bonne dose.</p>
        </div>
        <p className="text-sm font-bold text-fg-muted">{faites} / {etapes.length}</p>
      </div>
      <div className="mt-4 h-2 overflow-hidden rounded-full bg-surface-raised" role="progressbar" aria-label="Premiers pas"
           aria-valuemin={0} aria-valuemax={etapes.length} aria-valuenow={faites}>
        <div className="h-full bg-primary transition-all" style={{ width: `${Math.max(4, (faites / etapes.length) * 100)}%` }} />
      </div>

      <ol className="mt-6 grid grid-cols-1 gap-4 md:grid-cols-3">
        {etapes.map(({ cle, icone: Icone, titre, detail, fait, action }, index) => (
          <li key={cle} className={cn("flex flex-col gap-3 rounded-xl border p-5",
            fait ? "border-success/40 bg-success-soft" : index === 0 ? "border-primary" : "border-line")}>
            <div className="flex items-center gap-3">
              <span className={cn("flex h-9 w-9 items-center justify-center rounded-full text-sm font-black",
                fait ? "bg-primary text-on-accent" : "bg-surface-raised text-fg")} aria-hidden>
                {fait ? <Check size={18} /> : index + 1}
              </span>
              <Icone size={20} aria-hidden className="text-fg-muted" />
            </div>
            <div>
              <p className="font-bold text-fg">{titre}{fait && <span className="sr-only"> (fait)</span>}</p>
              <p className="text-sm text-fg-muted">{detail}</p>
            </div>
            {action && <div className="mt-auto">{action}</div>}
          </li>
        ))}
      </ol>

      {creation && (
        <AddSpaceModal onClose={() => setCreation(false)} onSuccess={() => { setCreation(false); onEspaceCree(); }} />
      )}
    </section>
  );
}
