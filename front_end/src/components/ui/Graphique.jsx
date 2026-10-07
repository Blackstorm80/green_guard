import { useEffect, useId, useRef, useState } from "react";
import { Table2 } from "lucide-react";
import { Button } from "./Button";
import { cn } from "../../lib/utils";
import { graduations } from "../../lib/carnet";

// Couleurs : uniquement des tokens (currentColor), qui suivent le thème clair ou sombre
const TONS = {
  fg: "text-fg",
  info: "text-info",
  succes: "text-success",
  alerte: "text-warning",
  danger: "text-danger",
  neutre: "text-fg-muted",
};
const HAUTEUR = 260;
const MARGES = { haut: 24, droite: 12, bas: 30, gauche: 48 };
// Écart minimal entre deux libellés de l'axe horizontal (px) : texte de 12 px jamais superposé.
// Calculé sur le libellé le plus long (« 28 déc. 2025 » quand la période chevauche deux années).
const ECART_LIBELLES_MIN_PX = 64;
const LARGEUR_CARACTERE_PX = 7.2;
const MARGE_LIBELLES_PX = 14;
const TOUCHES_PAS = { ArrowLeft: -1, ArrowRight: 1, PageUp: -7, PageDown: 7 };

/** Largeur réelle du conteneur : le SVG est dessiné au pixel près, pour que ses textes restent à 12 px. */
function useLargeur(ref) {
  const [largeur, setLargeur] = useState(0);
  useEffect(() => {
    const element = ref.current;
    if (!element || typeof ResizeObserver === "undefined") return undefined;
    const observateur = new ResizeObserver(([entree]) => setLargeur(Math.floor(entree.contentRect.width)));
    observateur.observe(element);
    return () => observateur.disconnect();
  }, [ref]);
  return largeur;
}

/** Tracé d'une série : segments coupés aux valeurs absentes (jour sans bilan). */
function trace(points, cle, x, y) {
  let d = "";
  let ouvert = false;
  points.forEach((point, i) => {
    const valeur = point[cle];
    if (typeof valeur !== "number") {
      ouvert = false;
      return;
    }
    d += `${ouvert ? "L" : "M"}${x(i).toFixed(1)},${y(valeur).toFixed(1)}`;
    ouvert = true;
  });
  return d;
}

/** Surface de 0 à la valeur de chaque point (zone critique), en marches d'escalier, coupée aux absences. */
function surface(points, cle, x, y, demiPas) {
  const morceaux = [];
  let courant = [];
  points.forEach((point, i) => {
    const valeur = point[cle];
    if (typeof valeur !== "number") {
      if (courant.length) morceaux.push(courant);
      courant = [];
      return;
    }
    courant.push([x(i) - demiPas, y(valeur)], [x(i) + demiPas, y(valeur)]);
  });
  if (courant.length) morceaux.push(courant);
  return morceaux.map((m) => {
    const bas = y(0).toFixed(1);
    const haut = m.map(([px, py]) => `L${px.toFixed(1)},${py.toFixed(1)}`).join("");
    return `M${m[0][0].toFixed(1)},${bas}${haut}L${m[m.length - 1][0].toFixed(1)},${bas}Z`;
  }).join("");
}

/** Bord supérieur d'une zone (marches d'escalier), tracé en trait plein : la zone reste visible (WCAG 1.4.11). */
function bordZone(points, cle, x, y, demiPas) {
  let d = "";
  let ouvert = false;
  points.forEach((point, i) => {
    const valeur = point[cle];
    if (typeof valeur !== "number") {
      ouvert = false;
      return;
    }
    const py = y(valeur).toFixed(1);
    d += `${ouvert ? "L" : "M"}${(x(i) - demiPas).toFixed(1)},${py}L${(x(i) + demiPas).toFixed(1)},${py}`;
    ouvert = true;
  });
  return d;
}

/** Motif de hachures (couleur de la série) : distingue deux séries de barres autrement que par la couleur. */
function MotifHachures({ id, ton }) {
  return (
    <pattern id={id} patternUnits="userSpaceOnUse" width="4" height="4" patternTransform="rotate(45)"
             className={TONS[ton] ?? TONS.neutre}>
      <line x1="0" y1="0" x2="0" y2="4" stroke="currentColor" strokeWidth="2.5" />
    </pattern>
  );
}

/** Losange centré en (cx, cy) : marque le sommet des barres hachurées. */
const losange = (cx, cy, r) => `M${cx.toFixed(1)},${(cy - r).toFixed(1)}L${(cx + r).toFixed(1)},${cy.toFixed(1)}`
  + `L${cx.toFixed(1)},${(cy + r).toFixed(1)}L${(cx - r).toFixed(1)},${cy.toFixed(1)}Z`;

/** Remplissage d'une barre : plein, ou hachuré et cerné (`motif: "hachures"`, avec un losange au sommet). */
const remplissageBarre = (serie, idMotif) => (serie.motif === "hachures"
  ? { fill: `url(#${idMotif})`, stroke: "currentColor", strokeWidth: 1 }
  : { fill: "currentColor" });

/** Pastille de légende : la forme distingue la série autant que la couleur (WCAG 1.4.1). */
function Echantillon({ serie }) {
  const classe = TONS[serie.ton] ?? TONS.neutre;
  const idMotif = useId();
  return (
    <svg width="22" height="12" aria-hidden focusable="false" className={classe}>
      {serie.motif === "hachures" && <defs><MotifHachures id={idMotif} ton={serie.ton} /></defs>}
      {serie.type === "courbe" && <line x1="1" y1="6" x2="21" y2="6" stroke="currentColor" strokeWidth="2.5" />}
      {serie.type === "seuil" && <line x1="1" y1="6" x2="21" y2="6" stroke="currentColor" strokeWidth="2" strokeDasharray="5 3" />}
      {serie.type === "barres" && serie.motif !== "hachures" && <rect x="6.5" y="1.5" width="9" height="9" fill="currentColor" />}
      {serie.type === "barres" && serie.motif === "hachures" && (
        <>
          <path d={losange(11, 2.5, 2.5)} fill="currentColor" />
          <rect x="7.5" y="5.5" width="7" height="6" {...remplissageBarre(serie, idMotif)} />
        </>
      )}
      {serie.type === "zone" && (
        <>
          <rect x="1" y="3" width="20" height="8" fill="currentColor" fillOpacity="0.18" />
          <line x1="1" y1="3" x2="21" y2="3" stroke="currentColor" strokeWidth="1.5" />
        </>
      )}
    </svg>
  );
}

/** Libellé d'une série dans l'info-bulle et le tableau (peut préciser celui de la légende). */
const libelleValeur = (serie) => serie.libelleValeur ?? serie.libelle;

/**
 * Graphique SVG léger (courbes, barres, seuils, zones), sans dépendance, réutilisable.
 *
 * - `points` : un objet par abscisse (jour) ; `formaterX(point, { court })` donne son libellé.
 * - `series` : [{ cle, libelle, libelleValeur?, type: "courbe" | "barres" | "seuil" | "zone", ton, motif? }] ;
 *   une valeur absente (null) coupe la courbe. `zone` : surface de 0 à la valeur du point (zone critique),
 *   bord supérieur en trait plein. `libelleValeur` : libellé de l'info-bulle et du tableau quand il diffère
 *   de la légende (« Limite de la zone critique »). `motif: "hachures"` : barres hachurées, cernées et
 *   surmontées d'un losange, pour distinguer deux séries de barres autrement que par la couleur.
 * - `unite` et `formaterValeur(v)` : valeurs de l'axe, de l'info-bulle et du tableau.
 * - `colonnesSupplementaires` : [{ libelle, valeur: (point) => texte }], dans l'info-bulle et le tableau.
 *
 * Accessibilité : le dessin est décoratif pour les technologies d'assistance ; l'alternative est le
 * TABLEAU DE DONNÉES équivalent (bouton afficher/masquer). La zone du graphique est atteignable au
 * clavier (une seule tabulation) : flèches gauche/droite (un jour), Page précédente/suivante (7 jours),
 * Début/Fin, Échap pour fermer l'info-bulle (consignes affichées sous le graphique). L'info-bulle s'affiche
 * au survol, au toucher ET au focus ; Échap la ferme aussi quand elle est ouverte au simple survol (WCAG
 * 1.4.13). Au clavier, son contenu est aussi annoncé poliment (région live), pas au survol de la souris.
 */
export function Graphique({
  titre, description, points, series, unite = "", formaterX, formaterValeur, colonnesSupplementaires = [],
  niveauTitre = 3, tableauVisibleParDefaut = false, valeurMax, className,
}) {
  const Titre = `h${niveauTitre}`;
  const idTitre = useId();
  const idDescription = useId();
  const idTableau = useId();
  const idAide = useId();
  const idMotifs = useId();
  const conteneur = useRef(null);
  const largeur = useLargeur(conteneur);
  const [actif, setActif] = useState(null);
  const [auClavier, setAuClavier] = useState(false);
  const [tableau, setTableau] = useState(tableauVisibleParDefaut);

  const n = points.length;
  const valeur = (v) => (typeof v === "number" ? `${formaterValeur ? formaterValeur(v) : v}${unite ? ` ${unite}` : ""}` : "—");
  const maxDonnees = Math.max(0, ...points.flatMap((p) => series.map((s) => (typeof p[s.cle] === "number" ? p[s.cle] : 0))));
  const echelle = graduations(Math.max(valeurMax ?? 0, maxDonnees * 1.05) || 1);

  const largeurTrace = Math.max(0, largeur - MARGES.gauche - MARGES.droite);
  const hauteurTrace = HAUTEUR - MARGES.haut - MARGES.bas;
  const pas = n ? largeurTrace / n : 0;
  const x = (i) => MARGES.gauche + pas * (i + 0.5);
  const y = (v) => MARGES.haut + hauteurTrace * (1 - Math.min(v, echelle.max) / echelle.max);
  const libelleLePlusLong = Math.max(0, ...points.map((p) => String(formaterX(p, { court: true }) ?? "").length));
  const ecartLibelles = Math.max(ECART_LIBELLES_MIN_PX, libelleLePlusLong * LARGEUR_CARACTERE_PX + MARGE_LIBELLES_PX);
  const tousLes = Math.max(1, Math.ceil(ecartLibelles / (pas || 1)));
  const idMotif = (serie) => `${idMotifs}-${serie.cle}`;
  const barres = series.filter((s) => s.type === "barres");
  const largeurBarre = Math.max(1, Math.min(14, (pas * 0.8) / Math.max(1, barres.length)));

  const indiceDepuisPointeur = (evenement) => {
    const rect = conteneur.current.getBoundingClientRect();
    const i = Math.floor((evenement.clientX - rect.left - MARGES.gauche) / (pas || 1));
    return Math.min(n - 1, Math.max(0, i));
  };

  const surTouche = (e) => {
    if (!n) return;
    let suivant = null;
    if (e.key in TOUCHES_PAS) suivant = (actif ?? n - 1) + TOUCHES_PAS[e.key];
    else if (e.key === "Home") suivant = 0;
    else if (e.key === "End") suivant = n - 1;
    else if (e.key === "Escape" && actif !== null) {
      e.preventDefault();
      setActif(null);
      return;
    }
    if (suivant === null) return;
    e.preventDefault();
    setAuClavier(true);
    setActif(Math.min(n - 1, Math.max(0, suivant)));
  };

  // Info-bulle ouverte au survol (sans focus) : Échap la ferme aussi, où que soit le focus (WCAG 1.4.13)
  useEffect(() => {
    if (actif === null) return undefined;
    const surEchap = (e) => {
      if (e.key === "Escape" && document.activeElement !== conteneur.current) setActif(null);
    };
    document.addEventListener("keydown", surEchap);
    return () => document.removeEventListener("keydown", surEchap);
  }, [actif]);

  const pointActif = actif !== null && actif < n ? points[actif] : null;
  const lignesInfo = pointActif
    ? [
        ...series.map((s) => [libelleValeur(s), valeur(pointActif[s.cle])]),
        ...colonnesSupplementaires.map((c) => [c.libelle, c.valeur(pointActif)]),
      ]
    : [];
  const texteInfo = pointActif ? `${formaterX(pointActif, { court: false })} : ${lignesInfo.map(([l, v]) => `${l} ${v}`).join(", ")}` : "";
  const gaucheInfo = pointActif ? Math.min(Math.max(x(actif), 110), Math.max(110, largeur - 110)) : 0;

  return (
    <figure className={cn("space-y-3", className)} aria-labelledby={idTitre}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <Titre id={idTitre} className="text-lg font-bold text-fg">{titre}</Titre>
          {description && <p id={idDescription} className="mt-1 text-sm text-fg-muted">{description}</p>}
        </div>
        <Button variante="secondaire" taille="sm" icone={Table2} aria-expanded={tableau} aria-controls={idTableau}
                onClick={() => setTableau((t) => !t)}>
          {tableau ? "Masquer le tableau de données" : "Afficher le tableau de données"}
        </Button>
      </div>

      <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-fg-muted" aria-label={`Légende : ${titre}`}>
        {series.map((s) => (
          <li key={s.cle} className="flex items-center gap-1.5"><Echantillon serie={s} /> {s.libelle}</li>
        ))}
      </ul>

      <div
        ref={conteneur}
        tabIndex={0}
        role="group"
        aria-label={`${titre}. Toutes les valeurs sont dans le tableau de données.`}
        aria-describedby={[description ? idDescription : null, idAide].filter(Boolean).join(" ")}
        onKeyDown={surTouche}
        // Toucher ou clic : le jour désigné est sélectionné avant la prise de focus (sinon le dernier jour)
        onPointerDown={(e) => {
          if (!n) return;
          setAuClavier(false);
          setActif(indiceDepuisPointeur(e));
        }}
        onFocus={() => setActif((a) => a ?? (n ? n - 1 : null))}
        onBlur={() => {
          setActif(null);
          setAuClavier(false);
        }}
        onPointerMove={(e) => {
          if (!n) return;
          setAuClavier(false);
          setActif(indiceDepuisPointeur(e));
        }}
        onPointerLeave={() => {
          if (document.activeElement !== conteneur.current) setActif(null);
        }}
        className="relative w-full touch-pan-y rounded-[var(--radius-control)] focus-visible:outline-2 focus-visible:outline-offset-2"
        style={{ height: HAUTEUR }}
      >
        {largeur > 0 && (
          <svg width={largeur} height={HAUTEUR} aria-hidden focusable="false" className="block select-none">
            {/* Grille et axe vertical */}
            {echelle.valeurs.map((v) => (
              <g key={v}>
                <line x1={MARGES.gauche} x2={largeur - MARGES.droite} y1={y(v)} y2={y(v)}
                      className="stroke-line" strokeWidth="1" />
                <text x={MARGES.gauche - 6} y={y(v)} dy="0.32em" textAnchor="end" className="fill-fg-muted text-xs">
                  {formaterValeur ? formaterValeur(v) : v}
                </text>
              </g>
            ))}
            {unite && (
              <text x={MARGES.gauche - 6} y={2} dy="0.8em" textAnchor="end" className="fill-fg-muted text-xs">{unite}</text>
            )}
            {/* Zones (sous les courbes) */}
            {barres.some((s) => s.motif === "hachures") && (
              <defs>
                {barres.filter((s) => s.motif === "hachures").map((s) => <MotifHachures key={s.cle} id={idMotif(s)} ton={s.ton} />)}
              </defs>
            )}
            {series.filter((s) => s.type === "zone").map((s) => (
              <g key={s.cle} className={TONS[s.ton]}>
                <path d={surface(points, s.cle, x, y, pas / 2)} fill="currentColor" fillOpacity="0.14" />
                <path d={bordZone(points, s.cle, x, y, pas / 2)} fill="none" stroke="currentColor" strokeWidth="1.5" />
              </g>
            ))}
            {/* Barres groupées par jour */}
            {barres.map((s, k) => points.map((p, i) => {
              if (typeof p[s.cle] !== "number" || p[s.cle] <= 0) return null;
              const gauche = x(i) - (largeurBarre * barres.length) / 2 + k * largeurBarre;
              return (
                <g key={`${s.cle}-${i}`} className={TONS[s.ton]}>
                  <rect {...remplissageBarre(s, idMotif(s))} x={gauche} width={largeurBarre}
                        y={y(p[s.cle])} height={Math.max(1, y(0) - y(p[s.cle]))} />
                  {/* Barres étroites (90 jours) : le losange au sommet reste distinct, quelle que soit la largeur */}
                  {s.motif === "hachures" && (
                    <path d={losange(gauche + largeurBarre / 2, y(p[s.cle]) - 5, 3.5)} fill="currentColor" />
                  )}
                </g>
              );
            }))}
            {/* Seuils (pointillés) puis courbes */}
            {series.filter((s) => s.type === "seuil").map((s) => (
              <path key={s.cle} d={trace(points, s.cle, x, y)} className={TONS[s.ton]} fill="none"
                    stroke="currentColor" strokeWidth="2" strokeDasharray="6 4" />
            ))}
            {series.filter((s) => s.type === "courbe").map((s) => (
              <g key={s.cle} className={TONS[s.ton]}>
                <path d={trace(points, s.cle, x, y)} fill="none" stroke="currentColor" strokeWidth="2.5"
                      strokeLinejoin="round" strokeLinecap="round" />
                {/* Peu de points : chacun est marqué ; un point isolé (sans voisin) reste visible */}
                {points.map((p, i) => (typeof p[s.cle] === "number"
                  && (n <= 16 || typeof points[i - 1]?.[s.cle] !== "number" && typeof points[i + 1]?.[s.cle] !== "number") ? (
                    <circle key={i} cx={x(i)} cy={y(p[s.cle])} r="3" fill="currentColor" />
                  ) : null))}
              </g>
            ))}
            {/* Axe horizontal */}
            <line x1={MARGES.gauche} x2={largeur - MARGES.droite} y1={y(0)} y2={y(0)} className="stroke-line-strong" />
            {points.map((p, i) => ((n - 1 - i) % tousLes === 0 ? (
              <text key={i} x={x(i)} y={HAUTEUR - MARGES.bas + 18} textAnchor="middle" className="fill-fg-muted text-xs">
                {formaterX(p, { court: true })}
              </text>
            ) : null))}
            {/* Repère du point actif */}
            {pointActif && (
              <g>
                <line x1={x(actif)} x2={x(actif)} y1={MARGES.haut} y2={y(0)} className="stroke-fg-muted" strokeDasharray="3 3" />
                {series.filter((s) => s.type === "courbe" && typeof pointActif[s.cle] === "number").map((s) => (
                  <circle key={s.cle} cx={x(actif)} cy={y(pointActif[s.cle])} r="5" className={cn(TONS[s.ton], "stroke-surface")}
                          fill="currentColor" strokeWidth="2" />
                ))}
              </g>
            )}
          </svg>
        )}
        {pointActif && (
          <div aria-hidden className="pointer-events-none absolute top-2 z-10 w-max max-w-[220px] -translate-x-1/2 rounded-[var(--radius-control)] border border-line-strong bg-surface p-2.5 text-xs text-fg shadow-lg"
               style={{ left: gaucheInfo }}>
            <p className="mb-1 font-bold first-letter:uppercase">{formaterX(pointActif, { court: false })}</p>
            <dl className="grid grid-cols-[auto_auto] gap-x-3 gap-y-0.5">
              {lignesInfo.map(([libelle, texte]) => (
                <div key={libelle} className="contents">
                  <dt className="text-fg-muted">{libelle}</dt>
                  <dd className="text-right font-semibold tabular-nums">{texte}</dd>
                </div>
              ))}
            </dl>
          </div>
        )}
      </div>
      <p id={idAide} className="text-xs text-fg-muted">
        Au clavier : flèches gauche et droite pour changer de jour, Page précédente et Page suivante pour 7 jours,
        Début et Fin pour le premier et le dernier jour, Échap pour fermer l'info-bulle.
      </p>
      {/* Lecture au clavier : le point atteint est annoncé (jamais au simple survol de la souris) */}
      <p className="sr-only" aria-live="polite">{auClavier ? texteInfo : ""}</p>

      <div id={idTableau} hidden={!tableau} role="region" aria-label={`Tableau de données : ${titre}`} tabIndex={tableau ? 0 : -1}
           className="max-h-96 overflow-auto rounded-[var(--radius-control)] border border-line">
        <table className="w-full text-left text-sm">
          <caption className="sr-only">{titre} : valeurs par jour</caption>
          <thead className="sticky top-0 bg-surface-raised text-fg-muted">
            <tr>
              <th scope="col" className="px-3 py-2 font-semibold">Jour</th>
              {series.map((s) => <th key={s.cle} scope="col" className="px-3 py-2 font-semibold">{libelleValeur(s)}{unite ? ` (${unite})` : ""}</th>)}
              {colonnesSupplementaires.map((c) => <th key={c.libelle} scope="col" className="px-3 py-2 font-semibold">{c.libelle}</th>)}
            </tr>
          </thead>
          <tbody className="divide-y divide-line text-fg-soft">
            {points.map((p, i) => (
              <tr key={i}>
                <th scope="row" className="whitespace-nowrap px-3 py-1.5 font-medium text-fg first-letter:uppercase">{formaterX(p, { court: false })}</th>
                {series.map((s) => (
                  <td key={s.cle} className="px-3 py-1.5 tabular-nums">
                    {typeof p[s.cle] === "number" ? (formaterValeur ? formaterValeur(p[s.cle]) : p[s.cle]) : "—"}
                  </td>
                ))}
                {colonnesSupplementaires.map((c) => <td key={c.libelle} className="px-3 py-1.5">{c.valeur(p)}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </figure>
  );
}
