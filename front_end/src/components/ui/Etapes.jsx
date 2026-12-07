import { Check } from "lucide-react";

/**
 * Indicateur d'étapes d'un assistant : pastilles numérotées, étapes passées cochées, étape courante annoncée
 * (aria-current). Sur petit écran, seul le libellé de l'étape courante est affiché (les autres restent lus par
 * les lecteurs d'écran).
 */
export function Etapes({ etapes, courante, label = "Étapes" }) {
  return (
    <ol className="flex items-center gap-3" aria-label={label}>
      {etapes.map((etape, index) => {
        const faite = index < courante;
        const active = index === courante;
        return (
          <li key={etape} className="flex flex-1 items-center gap-3" aria-current={active ? "step" : undefined}>
            <span className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-sm font-bold ${
              faite ? "bg-primary text-on-accent" : active ? "border-2 border-primary text-primary" : "border border-line-strong text-fg-muted"}`}>
              {faite ? <Check size={16} aria-hidden /> : index + 1}
            </span>
            <span className={`text-sm font-semibold ${active ? "text-fg" : "sr-only text-fg-muted sm:not-sr-only"}`}>
              {etape}
              {faite && <span className="sr-only"> (terminée)</span>}
            </span>
            {index < etapes.length - 1 && <span aria-hidden className={`h-0.5 flex-1 rounded ${faite ? "bg-primary" : "bg-line"}`} />}
          </li>
        );
      })}
    </ol>
  );
}
