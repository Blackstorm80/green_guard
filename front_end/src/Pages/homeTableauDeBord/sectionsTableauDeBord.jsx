import { useEffect, useRef } from "react";
import {
  ArrowRight, Ban, CalendarClock, CheckCircle, CloudRain, Droplets, Eye, Info, LoaderCircle, ShieldAlert, Stethoscope,
  Umbrella,
} from "lucide-react";
import { Link } from "react-router-dom";
import { Badge } from "../../components/ui/Card";
import { Button } from "../../components/ui/Button";
import { Horodatage } from "../../components/ui/Horodatage";
import { BadgeVigieau, PastilleVigieau } from "../../components/secheresse/PastilleVigieau";
import { accesRapides } from "../../lib/accueil";
import { formaterDose, formaterNombre } from "../../lib/carnet";
import { DECISIONS_PREVISION, TON_STATUT } from "../../lib/referentiels";
import { echeanceLisible, niveauxPresents, nombreEspaces, reserveMoyenne, trierParGravite } from "../../lib/tableauDeBord";
import { formaterJour, formaterPlageHoraire, jourDepuisIso } from "../../lib/temps";
import { cn } from "../../lib/utils";

// Actions terrain proposées sur un espace qui a besoin d'eau (technicien et plus)
const ACTIONS = [
  { type: "arrosage", label: "Arroser", icone: Droplets, variante: "primaire" },
  { type: "ombrage", label: "Ombrager", icone: Umbrella, variante: "secondaire" },
  { type: "diagnostic", label: "Diagnostic", icone: Stethoscope, variante: "secondaire" },
];

const titreSection = "flex items-center gap-2 text-sm font-black uppercase tracking-wide text-fg border-b border-line pb-2";

const LienEspace = ({ lecture }) => (
  <Link to={`/espaces/${lecture.espace_id}`} className="font-bold text-fg underline-offset-2 hover:underline">
    {lecture.nom}
  </Link>
);

const IconeEnCours = (props) => <LoaderCircle {...props} className="animate-spin" />;

/**
 * Boutons d'action d'un espace. Nom accessible : texte visible puis espace visé (« Arroser : Square Gare »,
 * WCAG 2.5.3) ; le texte visible ne change pas pendant l'envoi (l'état est porté par aria-busy et l'icône).
 * Jamais désactivés : désactiver le bouton qui a le focus le renverrait sur <body> ; un clic pendant un
 * envoi en cours est sans effet. Le résultat est annoncé par la région de retour du tableau de bord.
 */
function ActionsEspace({ lecture, types, onAction, actionEnCours }) {
  if (!onAction) return null;
  return (
    <div className="flex flex-wrap gap-2">
      {ACTIONS.filter((a) => types.includes(a.type)).map((action) => {
        const enCours = actionEnCours === `${lecture.espace_id}-${action.type}`;
        return (
          <Button key={action.type} taille="sm" variante={action.variante} icone={enCours ? IconeEnCours : action.icone}
                  aria-label={`${action.label} : ${lecture.nom}`} aria-busy={enCours || undefined}
                  onClick={() => {
                    if (!actionEnCours) onAction(lecture, action);
                  }}>
            {action.label}
          </Button>
        );
      })}
    </div>
  );
}

function GroupeAFaire({ id, titre, Icone, ton, elements, description, children }) {
  if (!elements.length) return null;
  return (
    <section aria-labelledby={id} className="space-y-3">
      <h3 id={id} className={`flex items-center gap-2 text-sm font-bold ${ton}`}>
        <Icone size={16} aria-hidden /> {titre} <span className="font-semibold text-fg-muted">({elements.length})</span>
      </h3>
      {description && <p className="text-xs text-fg-muted">{description}</p>}
      <ul className="grid grid-cols-1 gap-3 md:grid-cols-2">
        {elements.map((element) => (
          <li key={element.lecture.espace_id} className="flex flex-col gap-2 rounded-xl border border-line bg-canvas/50 p-4">
            {children(element)}
          </li>
        ))}
      </ul>
    </section>
  );
}

/**
 * Focus clavier gardé dans « À faire aujourd'hui » (WCAG 2.4.3) : quand l'élément qui avait le focus dans
 * la section disparaît (l'espace change de groupe après un arrosage ou une actualisation automatique, ou
 * la modale d'arrosage rend le focus à un bouton démonté entre-temps), le focus retombe sur <body>. Il est
 * alors placé sur le titre de la section, sans faire défiler la page. Vérifié après chaque rendu.
 */
function useFocusDeSecours() {
  const refTitre = useRef(null);
  const refDernier = useRef(null);
  useEffect(() => {
    const dernier = refDernier.current;
    const actif = document.activeElement;
    if (dernier && !dernier.isConnected && (!actif || actif === document.body)) {
      refDernier.current = null;
      refTitre.current?.focus({ preventScroll: true });
    }
  });
  const surFocus = (e) => {
    refDernier.current = e.target;
  };
  return { refTitre, surFocus };
}

/**
 * « À faire aujourd'hui » : espaces à arroser (date limite, dose), arrosages interdits par l'arrêté,
 * reports dus à la pluie et espaces à surveiller. Les espaces sans prévision ou sans bilan sont signalés,
 * jamais comptés comme « rien à faire ».
 */
export function AFaireAujourdhui({ groupes, dateCalcul, nombreSuivis, onAction, actionEnCours }) {
  const { aArroser, interdits, reportes, aSurveiller, sansPrevision, sansDonnee } = groupes;
  const actions = aArroser.length + interdits.length + reportes.length + aSurveiller.length;
  const prevision = sansPrevision.length;
  const { refTitre, surFocus } = useFocusDeSecours();
  return (
    <section aria-labelledby="titre-a-faire" className="space-y-4" onFocus={surFocus}>
      <h2 id="titre-a-faire" ref={refTitre} tabIndex={-1} className={titreSection}>
        <CalendarClock size={16} className="text-success" aria-hidden /> À faire aujourd'hui
      </h2>
      {nombreSuivis === 0 ? (
        <p className="text-sm text-fg-muted">
          Aucun espace suivi : <Link to="/espaces" className="font-semibold text-success underline underline-offset-2">ajoutez un espace vert</Link> pour
          recevoir chaque jour la décision d'arrosage.
        </p>
      ) : (
        <>
          {actions > 0 ? (
            <p className="text-sm text-fg-soft">
              {[
                aArroser.length && `${aArroser.length} à arroser`,
                interdits.length && `${interdits.length} interdit${interdits.length > 1 ? "s" : ""} d'arrosage`,
                reportes.length && `${reportes.length} reporté${reportes.length > 1 ? "s" : ""} (pluie)`,
                aSurveiller.length && `${aSurveiller.length} à surveiller`,
              ].filter(Boolean).join(" · ")}
            </p>
          ) : prevision || sansDonnee.length ? (
            // Rien n'est connu (prévision ou bilan manquant) : ton neutre, jamais le vert du « tout va bien »
            <p className="flex items-center gap-2 text-sm font-semibold text-fg-soft">
              <Info size={16} aria-hidden /> Aucune action connue pour aujourd'hui (voir ci-dessous).
            </p>
          ) : (
            <p className="flex items-center gap-2 text-sm font-semibold text-success">
              <CheckCircle size={16} aria-hidden />
              Rien à faire aujourd'hui : aucun arrosage n'est prévu sur les 7 prochains jours.
            </p>
          )}

          <GroupeAFaire id="titre-a-arroser" titre="À arroser" Icone={Droplets} ton="text-danger" elements={aArroser}>
            {({ lecture, echeance, dose, plage, sansPrevision: sansPrev }) => (
              <>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <LienEspace lecture={lecture} />
                  <Badge ton={TON_STATUT[lecture.statut] ?? "neutre"}>{lecture.statut}</Badge>
                </div>
                <p className="text-sm text-fg">
                  Au plus tard <strong>{echeanceLisible(echeance, dateCalcul) || "aujourd'hui"}</strong>
                  {sansPrev && <span className="text-fg-muted"> (déjà critique ; prévision indisponible)</span>}
                </p>
                <p className="text-sm text-fg-soft">
                  {dose?.mm > 0 ? <>Dose : {formaterDose(dose)}</> : "Dose non calculée (bilan sans termes FAO-56)."}
                  {dose?.mm > 0 && dose.litres === null && " (surface inconnue : pas de volume en litres)"}
                </p>
                {plage && <p className="text-xs font-semibold text-warning">Arroser hors {formaterPlageHoraire(plage)} (arrêté sécheresse).</p>}
                {/* Sans plage à rappeler, le motif du niveau (« à limiter », « niveau inconnu ») est écrit en clair */}
                {lecture.secheresse && <PastilleVigieau secheresse={lecture.secheresse} detail={!plage} />}
                <ActionsEspace lecture={lecture} types={["arrosage", "ombrage", "diagnostic"]}
                               onAction={onAction} actionEnCours={actionEnCours} />
              </>
            )}
          </GroupeAFaire>

          <GroupeAFaire id="titre-interdits" titre="Besoin d'eau, arrosage interdit" Icone={Ban} ton="text-danger" elements={interdits}>
            {({ lecture, motif }) => (
              <>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <LienEspace lecture={lecture} />
                  <Badge ton={TON_STATUT[lecture.statut] ?? "neutre"}>{lecture.statut}</Badge>
                </div>
                <p className="text-sm text-fg-soft">{motif}</p>
                {lecture.secheresse && <PastilleVigieau secheresse={lecture.secheresse} />}
                <ActionsEspace lecture={lecture} types={["ombrage", "diagnostic"]} onAction={onAction} actionEnCours={actionEnCours} />
              </>
            )}
          </GroupeAFaire>

          <GroupeAFaire id="titre-reportes" titre="Reportés : pluie attendue" Icone={CloudRain} ton="text-info" elements={reportes}>
            {({ lecture }) => (
              <>
                <LienEspace lecture={lecture} />
                <p className="text-sm text-fg-soft">{lecture.decision.texte}</p>
              </>
            )}
          </GroupeAFaire>

          <GroupeAFaire id="titre-a-surveiller" titre="À surveiller" Icone={Eye} ton="text-warning" elements={aSurveiller}
                        description="Passage en Critique prévu dans les 7 jours, ou réserve en eau déjà entamée (statut « A surveiller »).">
            {({ lecture, echeance, sansBascule, sansPrevision: sansPrev }) => (
              <>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <LienEspace lecture={lecture} />
                  <Badge ton={TON_STATUT[lecture.statut] ?? "neutre"}>{lecture.statut}</Badge>
                </div>
                {echeance && <p className="text-sm text-fg">Critique prévu <strong>{echeanceLisible(echeance, dateCalcul)}</strong></p>}
                <p className="text-sm text-fg-soft">
                  {sansPrev
                    ? "Réserve entamée ; prévision indisponible pour dater un éventuel passage en Critique."
                    : sansBascule
                      ? "Réserve entamée, mais aucun passage en Critique n'est prévu sur les 7 prochains jours : pas d'arrosage à prévoir."
                      : lecture.decision?.texte}
                </p>
                <ActionsEspace lecture={lecture} types={["ombrage", "diagnostic"]} onAction={onAction} actionEnCours={actionEnCours} />
              </>
            )}
          </GroupeAFaire>

          {(prevision > 0 || sansDonnee.length > 0) && (
            <ul className="space-y-1 text-xs text-fg-muted">
              {prevision > 0 && (
                <li className="flex gap-2">
                  <Info size={14} className="mt-0.5 shrink-0" aria-hidden />
                  Prévision indisponible pour {nombreEspaces(prevision)} (météo prévue injoignable ou bilan trop ancien) :
                  seuls les espaces déjà critiques ou à surveiller sont signalés ci-dessus.
                </li>
              )}
              {sansDonnee.length > 0 && (
                <li className="flex gap-2">
                  <Info size={14} className="mt-0.5 shrink-0" aria-hidden />
                  {nombreEspaces(sansDonnee.length)} sans bilan pour l'instant : premier calcul au prochain passage horaire.
                </li>
              )}
            </ul>
          )}
        </>
      )}
    </section>
  );
}

/**
 * Synthèse sécheresse (GET /secheresse/etat) : niveaux VigiEau du jour, contraintes d'arrosage, heure du
 * relevé. Rien n'est affiché sans espace ; en cas d'échec, un message honnête au lieu de niveaux supposés.
 */
export function SyntheseSecheresse({ etat, echec, maintenant, nombreSuivis }) {
  // Aucun espace suivi : bloc sans objet, même si la synthèse n'a pas pu être lue
  if (!nombreSuivis) return null;
  if (!etat && !echec) return null;
  if (etat && etat.espaces.length === 0) return null;
  const synthese = etat?.synthese;
  return (
    <section aria-labelledby="titre-secheresse" className="space-y-4 rounded-2xl border border-line bg-surface p-5">
      <h2 id="titre-secheresse" className="flex items-center gap-2 text-sm font-black uppercase tracking-wide text-fg">
        <ShieldAlert size={16} className="text-warning" aria-hidden /> Sécheresse (VigiEau)
      </h2>
      {!etat ? (
        <p className="text-sm text-warning">Niveaux sécheresse indisponibles pour le moment : nouvelle tentative automatique.</p>
      ) : (
        <>
          <div className="flex flex-wrap items-center gap-2 text-sm text-fg-soft">
            Niveau le plus élevé : <BadgeVigieau niveau={synthese.niveau_max} prefixe="" />
          </div>
          <ul className="flex flex-wrap gap-x-4 gap-y-2 text-sm text-fg-soft" aria-label="Espaces par niveau VigiEau">
            {niveauxPresents(synthese.par_niveau).map(({ niveau, nombre }) => (
              <li key={niveau} className="flex items-center gap-2">
                <BadgeVigieau niveau={niveau} prefixe="" /> {nombreEspaces(nombre)}
              </li>
            ))}
          </ul>
          {(synthese.espaces_interdits > 0 || synthese.espaces_avec_plage > 0 || synthese.espaces_niveau_inconnu > 0) && (
            <ul className="space-y-1 text-sm text-fg-soft">
              {synthese.espaces_interdits > 0 && <li>{nombreEspaces(synthese.espaces_interdits)} interdit{synthese.espaces_interdits > 1 ? "s" : ""} d'arrosage toute la journée.</li>}
              {synthese.espaces_avec_plage > 0 && <li>{nombreEspaces(synthese.espaces_avec_plage)} arrosable{synthese.espaces_avec_plage > 1 ? "s" : ""} seulement hors d'une plage horaire.</li>}
              {synthese.espaces_niveau_inconnu > 0 && <li>{nombreEspaces(synthese.espaces_niveau_inconnu)} au niveau inconnu (VigiEau n'a pas répondu) : rien n'est bloqué, vérifiez l'arrêté.</li>}
            </ul>
          )}
          {etat.avertissement && <p className="text-xs font-semibold text-warning">{etat.avertissement}</p>}
          <p className="text-xs text-fg-muted">
            {synthese.derniere_actualisation
              ? <>Niveaux relevés <Horodatage valeur={synthese.derniere_actualisation} maintenant={maintenant} /></>
              : "Aucun relevé VigiEau pour l'instant."}
            {echec && " — actualisation impossible, nouvelle tentative automatique."}
            {" "}
            <Link to="/espaces" className="font-semibold text-success underline underline-offset-2">Voir le niveau de chaque espace</Link>
          </p>
        </>
      )}
    </section>
  );
}

/** Accès rapide aux écrans de décision livrés (carte, tournée, bulletin) et aux pages toujours présentes. */
export function AccesRapides({ user }) {
  const pages = accesRapides(user);
  if (!pages.length) return null;
  return (
    <nav aria-labelledby="titre-acces-rapide" className="space-y-3">
      <h2 id="titre-acces-rapide" className={titreSection}>Accès rapide</h2>
      <ul className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        {pages.map((page) => (
          <li key={page.cle}>
            <Link to={page.chemin}
                  className="flex items-center justify-between gap-3 rounded-xl border border-line bg-surface p-4 hover:bg-surface-raised">
              <span>
                <span className="block text-sm font-bold text-fg">{page.libelle}</span>
                {page.description && <span className="block text-xs text-fg-muted">{page.description}</span>}
              </span>
              <ArrowRight size={16} className="shrink-0 text-fg-muted" aria-hidden />
            </Link>
          </li>
        ))}
      </ul>
    </nav>
  );
}

/** Une paire intitulé / valeur (liste de définitions) : l'intitulé est lu avant la valeur. */
function Indicateur({ titre, valeur, detail, ton }) {
  return (
    <div className={cn("rounded-2xl border border-line bg-surface p-5", ton)}>
      <dt className="text-xs font-bold uppercase tracking-wide text-fg-muted">{titre}</dt>
      <dd className="mt-1 text-3xl font-black text-fg">{valeur}</dd>
      {detail && <dd className="mt-1 text-xs text-fg-muted">{detail}</dd>}
    </div>
  );
}

/** Indicateurs clés : uniquement des valeurs calculées par le bilan (aucune mesure simulée). */
export function IndicateursCles({ metrics, capteurs }) {
  if (!metrics?.espaces_suivis) return null;
  const reserve = reserveMoyenne(capteurs);
  const aSurveiller = Math.max(0, metrics.espaces_stress - metrics.espaces_critiques);
  const sansBilan = metrics.espaces_suivis - metrics.espaces_avec_donnees;
  return (
    <section aria-labelledby="titre-indicateurs" className="space-y-3">
      <h2 id="titre-indicateurs" className={titreSection}>Indicateurs clés</h2>
      <dl className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Indicateur titre="Espaces critiques" valeur={metrics.espaces_critiques} detail="Statut du dernier bilan"
                    ton={metrics.espaces_critiques ? "border-danger-line bg-danger-soft" : null} />
        <Indicateur titre="Espaces à surveiller" valeur={aSurveiller} detail="Statut du dernier bilan (réserve entamée)"
                    ton={aSurveiller ? "border-warning/40 bg-warning-soft" : null} />
        <Indicateur titre="Réserve en eau moyenne" valeur={reserve === null ? "—" : `${formaterNombre(reserve, 0)} %`}
                    detail={reserve === null ? "Aucun bilan FAO-56 pour l'instant" : "Moyenne des espaces ayant un bilan"} />
        <Indicateur titre="Espaces sans bilan" valeur={sansBilan}
                    detail={sansBilan ? "Premier calcul au prochain passage horaire" : null} />
      </dl>
    </section>
  );
}

/** Décision de la prévision à 7 jours en badge, avec la date de bascule en Critique si elle est à venir. */
function DecisionPrevision({ decision, dateBascule, dateCalcul }) {
  if (!decision) return null;
  const { libelle, ton } = DECISIONS_PREVISION[decision.code] ?? { libelle: decision.code, ton: "neutre" };
  // Comparaison au jour métier du serveur (dates ISO), pas à l'horloge ni au fuseau du navigateur
  const basculeAVenir = Boolean(dateBascule && dateCalcul && dateBascule > dateCalcul);
  return (
    <div className="flex flex-wrap items-center gap-2">
      <Badge ton={ton}><CalendarClock size={12} aria-hidden /> Prévision : {libelle}</Badge>
      {basculeAVenir && (
        <span className="text-xs text-fg-muted">Critique prévu le {formaterJour(dateBascule, { reference: jourDepuisIso(dateCalcul) })}</span>
      )}
    </div>
  );
}

/** État de chaque espace, du plus grave au moins grave ; le détail est dans le carnet de santé. */
export function EtatEspaces({ capteurs, dateCalcul, maintenant }) {
  if (!capteurs.length) return null;
  return (
    <section aria-labelledby="titre-etat-espaces" className="space-y-4">
      <h2 id="titre-etat-espaces" className={titreSection}>État des espaces</h2>
      <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
        {trierParGravite(capteurs).map((capteur) => (
          <article key={capteur.espace_id} className="flex flex-col gap-2 rounded-xl border border-line bg-surface p-4">
            <header className="flex flex-wrap items-start justify-between gap-2">
              <h3 className="text-sm font-black text-fg">
                <Link to={`/espaces/${capteur.espace_id}`} className="underline-offset-2 hover:underline"
                      title="Ouvrir le carnet de santé">{capteur.nom}</Link>
              </h3>
              <Badge ton={TON_STATUT[capteur.statut] ?? "neutre"}>{capteur.statut}</Badge>
            </header>
            {capteur.timestamp && (
              <p className="text-xs text-fg-muted">
                Mesure calculée <Horodatage valeur={capteur.timestamp} maintenant={maintenant} format="moment" />
                {" ("}<Horodatage valeur={capteur.timestamp} maintenant={maintenant} />{")"}
              </p>
            )}
            {typeof capteur.reserve_percent === "number" && (
              <p className="text-sm text-fg-soft">
                Réserve en eau : <strong className="text-fg">{formaterNombre(capteur.reserve_percent, 0)} %</strong>
                {typeof capteur.reserve_eau_mm === "number" && typeof capteur.reserve_max_mm === "number"
                  && ` (${formaterNombre(capteur.reserve_eau_mm, 1)} mm sur ${formaterNombre(capteur.reserve_max_mm, 1)} mm)`}
              </p>
            )}
            <DecisionPrevision decision={capteur.decision} dateBascule={capteur.date_bascule} dateCalcul={dateCalcul} />
            {/* Motif écrit en clair : une infobulle n'est atteignable ni au clavier ni au toucher */}
            {capteur.secheresse && <PastilleVigieau secheresse={capteur.secheresse} detail />}
          </article>
        ))}
      </div>
    </section>
  );
}
