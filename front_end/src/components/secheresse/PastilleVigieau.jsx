import { AlertTriangle, Ban, CheckCircle2, CircleHelp, Clock, Info } from "lucide-react";
import { Badge } from "../ui/Card";
import { NIVEAUX_VIGIEAU } from "../../lib/referentiels";

// Une forme par niveau, en plus de la couleur (WCAG 1.4.1)
const ICONES = {
  aucune: CheckCircle2, vigilance: Info, alerte: Clock, alerte_renforcee: AlertTriangle, crise: Ban, inconnu: CircleHelp,
};

/**
 * Ce que le niveau VigiEau permet (motif), dérogation, zone d'alerte et lien vers l'arrêté (nouvel onglet,
 * annoncé). `arrete_url` est filtré côté serveur (https seulement, longueur bornée).
 */
export function MotifVigieau({ secheresse, avecIntitule = false, className }) {
  if (!secheresse) return null;
  return (
    <p className={className ?? "text-xs text-fg-muted"}>
      {avecIntitule && <span className="font-semibold text-fg">Sécheresse : </span>}
      {secheresse.motif}
      {secheresse.derogation && <> Dérogation : {secheresse.derogation.toLowerCase()}.</>}
      {secheresse.zone_nom && <> Zone d'alerte : {secheresse.zone_nom}.</>}
      {secheresse.arrete_url && (
        <> <a href={secheresse.arrete_url} target="_blank" rel="noopener noreferrer" className="underline hover:text-fg">
          Voir l'arrêté<span className="sr-only"> (nouvel onglet)</span>
        </a></>
      )}
    </p>
  );
}

/** Badge d'un niveau VigiEau : icône propre au niveau (en plus de la couleur) et libellé, après `prefixe`. */
export function BadgeVigieau({ niveau, prefixe = "VigiEau : " }) {
  const { libelle, ton } = NIVEAUX_VIGIEAU[niveau] ?? NIVEAUX_VIGIEAU.inconnu;
  const Icone = ICONES[niveau] ?? CircleHelp;
  return (
    <Badge ton={ton}>
      <Icone size={12} aria-hidden /> <span>{prefixe}{libelle}</span>
    </Badge>
  );
}

/**
 * Niveau VigiEau du jour d'un espace (objet `secheresse` de l'API). `detail` : affiche aussi le motif
 * (ce que le niveau permet) et la dérogation éventuelle.
 */
export function PastilleVigieau({ secheresse, detail = false }) {
  if (!secheresse) return null;
  const pastille = <BadgeVigieau niveau={secheresse.niveau} />;
  if (!detail) return <span title={secheresse.motif}>{pastille}</span>;
  return (
    <div className="flex flex-col gap-1">
      <div>{pastille}</div>
      <MotifVigieau secheresse={secheresse} />
    </div>
  );
}
