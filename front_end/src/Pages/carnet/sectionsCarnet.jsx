import { useState } from "react";
import { Link } from "react-router-dom";
import { CalendarClock, CheckCircle2, Hourglass } from "lucide-react";
import { Alert, Badge, Card } from "../../components/ui/Card";
import { Button } from "../../components/ui/Button";
import { Graphique } from "../../components/ui/Graphique";
import { Horodatage } from "../../components/ui/Horodatage";
import { estRecent, formaterJour, formaterMoment } from "../../lib/temps";
import {
  bilansRecentsDabord, formaterDose, formaterMm, formaterNombre, interventionsRecentes, joursDepuisDernierBilan,
  pointsHistorique, pointsPrevision,
} from "../../lib/carnet";
import {
  DECISIONS_PREVISION, LIBELLES_INTERVENTION, LIBELLES_STATUT_INTERVENTION, NIVEAUX_VIGIEAU, SOURCES_EAU, TON_STATUT,
} from "../../lib/referentiels";

const TON_STATUT_INTERVENTION = { planifiee: "info", en_cours: "alerte", terminee: "succes" };
const LIGNES_TERMES_COURT = 7;
// Au-delà d'un jour sans bilan, le calcul horaire est interrompu (le bilan du jour existe dès le premier passage)
const JOURS_SANS_BILAN_SIGNALES = 2;

// Colonnes du tableau des termes : les abréviations FAO-56 sont développées (titre et texte pour lecteurs d'écran)
const COLONNES_TERMES = [
  { libelle: "Jour" },
  { libelle: "ET0", developpe: "évapotranspiration de référence" },
  { libelle: "KL", developpe: "coefficient paysager" },
  { libelle: "Ks", developpe: "coefficient de stress hydrique" },
  { libelle: "ETc", developpe: "évapotranspiration de l'espace" },
  { libelle: "Pluie" }, { libelle: "Pluie efficace" }, { libelle: "Arrosage" }, { libelle: "Drainage" },
  { libelle: "Épuisement début" }, { libelle: "Épuisement fin" }, { libelle: "Réserve fin" }, { libelle: "Statut" },
];

// Séries du graphique de réserve : la zone critique et le seuil RFU sont exprimés en réserve restante (mm).
// La valeur de la série « zone » est la LIMITE haute de la zone critique (libellé précisé dans l'info-bulle et le tableau).
const ZONE_CRITIQUE = {
  cle: "limiteCritique", libelle: "Zone critique", libelleValeur: "Limite de la zone critique", type: "zone", ton: "danger",
};
const SERIES_RESERVE = [
  ZONE_CRITIQUE,
  { cle: "pluie", libelle: "Pluie", type: "barres", ton: "info" },
  { cle: "arrosage", libelle: "Arrosage", type: "barres", ton: "succes", motif: "hachures" },
  { cle: "seuilRfu", libelle: "Seuil de réserve facilement utilisable", type: "seuil", ton: "alerte" },
  { cle: "reserve", libelle: "Réserve en eau", type: "courbe", ton: "fg" },
];
const SERIES_PREVISION = [
  ZONE_CRITIQUE,
  { cle: "pluie", libelle: "Pluie prévue", type: "barres", ton: "info" },
  { cle: "seuilRfu", libelle: "Seuil de réserve facilement utilisable", type: "seuil", ton: "alerte" },
  { cle: "reserve", libelle: "Réserve projetée", type: "courbe", ton: "fg" },
];

const unDecimal = (v) => formaterNombre(v, 1);
const pourcent = (v) => (typeof v === "number" ? `${formaterNombre(v, 0)} %` : "—");

/** Titre de section (h2) et sous-titre. */
function TitreSection({ id, children, aide }) {
  return (
    <div className="mb-4">
      <h2 id={id} className="text-lg font-bold text-fg">{children}</h2>
      {aide && <p className="mt-1 text-sm text-fg-muted">{aide}</p>}
    </div>
  );
}

/** Chargement ou erreur d'une section : texte honnête, jamais de valeur inventée. */
function EtatSection({ section, libelle }) {
  if (section.premierChargement) return <p role="status" className="text-sm text-fg-muted">Chargement {libelle}…</p>;
  if (section.erreur) return <Alert ton="danger">Impossible de charger {libelle} : {section.erreur.message}</Alert>;
  return null;
}

/** Décision du jour (prévision à 7 jours, corrigée par le mode sécheresse), date de bascule et dose. */
export function DecisionDuJour({ etat, maintenant }) {
  if (etat.premierChargement) return <p role="status" className="text-sm text-fg-muted">Calcul de la décision du jour…</p>;
  if (etat.erreur) return <Alert ton="danger">Décision du jour indisponible : {etat.erreur.message}</Alert>;
  const lecture = etat.donnees?.lecture;
  const decision = lecture?.decision;
  const dose = lecture?.dose_recommandee?.mm > 0 ? formaterDose(lecture.dose_recommandee) : null;
  if (!decision) {
    return (
      <p className="text-sm text-fg-muted">
        Décision du jour indisponible : pas encore de bilan hydrique récent pour cet espace, ou météo prévue
        indisponible.
      </p>
    );
  }
  const { libelle, ton } = DECISIONS_PREVISION[decision.code] ?? { libelle: decision.code, ton: "neutre" };
  const bascule = lecture.date_bascule;
  const jourCalcul = etat.donnees.dateCalcul;
  return (
    <div className="flex flex-col gap-2 rounded-[var(--radius-control)] border border-line bg-canvas p-4">
      <div className="flex flex-wrap items-center gap-2">
        <Badge ton={ton}><CalendarClock size={12} aria-hidden /> Décision du jour : {libelle}</Badge>
        {bascule && jourCalcul && (
          <span className="text-sm text-fg-soft">
            {bascule > jourCalcul
              ? `Critique prévu le ${formaterJour(bascule, { reference: maintenant })}`
              : "Déjà en état critique"}
          </span>
        )}
      </div>
      <p className="text-sm text-fg-soft">{decision.texte}</p>
      {dose && <p className="text-sm text-fg-soft"><span className="font-semibold text-fg">Dose recommandée :</span> {dose}</p>}
    </div>
  );
}

/** « Pourquoi ce statut ? » : phrase calculée par le back sur les derniers bilans. */
export function PourquoiCeStatut({ diagnostic }) {
  const d = diagnostic.donnees;
  return (
    <Card aria-labelledby="titre-pourquoi">
      <TitreSection id="titre-pourquoi">Pourquoi ce statut ?</TitreSection>
      <EtatSection section={diagnostic} libelle="de l'explication" />
      {d && (
        <div className="space-y-2 text-sm text-fg-soft">
          {d.message && <p className="font-semibold text-fg">{d.message}</p>}
          {d.explication
            ? <p>{d.explication}</p>
            : <p className="text-fg-muted">Explication indisponible : aucun bilan hydrique FAO-56 n'a encore été calculé pour cet espace (calcul à chaque heure).</p>}
          {d.conseil_arrosage && <p>{d.conseil_arrosage}</p>}
        </div>
      )}
    </Card>
  );
}

/** Courbe de la réserve en eau sur 90 jours, seuils, pluie et arrosages. */
export function HistoriqueReserve({ bilans, reserveMax, maintenant }) {
  const liste = bilans.donnees ?? [];
  // Jusqu'à aujourd'hui : un calcul interrompu se voit comme des jours vides en fin de courbe
  const points = pointsHistorique(liste, { aujourdhui: maintenant });
  const historiques = liste.filter((b) => typeof b.taw_mm !== "number").length;
  const joursSansBilan = joursDepuisDernierBilan(liste, maintenant);
  const dernierJour = bilansRecentsDabord(liste)[0]?.date;
  return (
    <Card>
      {bilans.premierChargement || (bilans.erreur && !bilans.donnees) ? (
        <>
          <TitreSection>Réserve en eau sur 90 jours</TitreSection>
          <EtatSection section={bilans} libelle="de l'historique des bilans" />
        </>
      ) : points.length === 0 ? (
        <>
          <TitreSection>Réserve en eau sur 90 jours</TitreSection>
          <p className="text-sm text-fg-muted">
            Aucun bilan hydrique pour l'instant : le premier est calculé au passage horaire qui suit la création de
            l'espace.
          </p>
        </>
      ) : (
        <>
          <Graphique
            titre="Réserve en eau sur 90 jours"
            niveauTitre={2}
            description="Réserve restante en fin de journée. Sous le seuil de réserve facilement utilisable, la végétation commence à souffrir ; dans la zone critique, l'arrosage s'impose. Pluie et arrosages du jour en barres."
            points={points}
            series={SERIES_RESERVE}
            unite="mm"
            valeurMax={reserveMax}
            formaterValeur={unDecimal}
            formaterX={(p, { court }) => formaterJour(p.jour, { court, reference: maintenant })}
            colonnesSupplementaires={[{ libelle: "Statut", valeur: (p) => (p.aBilan ? p.statut : "pas de bilan ce jour") }]}
          />
          {joursSansBilan >= JOURS_SANS_BILAN_SIGNALES && (
            <Alert ton="alerte" className="mt-3">
              Aucun bilan calculé depuis le {formaterJour(dernierJour, { reference: maintenant })} ({joursSansBilan} jours) :
              le calcul horaire semble interrompu. Les jours sans bilan restent vides sur la courbe.
            </Alert>
          )}
          {historiques > 0 && (
            <p className="mt-3 text-xs text-fg-muted">
              {historiques} bilan(s) antérieur(s) au moteur FAO-56 : ni seuils ni pluie détaillée pour ces jours-là.
            </p>
          )}
          {bilans.erreur && <Alert ton="danger" className="mt-3">Actualisation impossible : {bilans.erreur.message}</Alert>}
        </>
      )}
    </Card>
  );
}

/** Prévision J..J+7 : réserve projetée, pluie prévue et sa probabilité, dates de bascule. */
export function PrevisionSeptJours({ prevision, dernierBilan, maintenant }) {
  const p = prevision.donnees;
  const erreur = prevision.erreur;
  let contenu;
  if (prevision.premierChargement) {
    contenu = <p role="status" className="text-sm text-fg-muted">Chargement de la prévision…</p>;
  } else if (erreur && !p) {
    // 409 : pas encore de bilan récent (cas normal d'un espace neuf) ; 502 : météo prévue indisponible
    contenu = erreur.status === 409
      ? <Alert ton="info">{erreur.message}</Alert>
      : <Alert ton={erreur.status === 502 ? "alerte" : "danger"}>Prévision indisponible : {erreur.message}</Alert>;
  } else if (p) {
    const points = pointsPrevision(p, dernierBilan);
    const jour = (iso) => formaterJour(iso, { reference: maintenant });
    contenu = (
      <div className="space-y-4">
        <ul className="space-y-1 text-sm text-fg-soft">
          <li>
            Passage « à surveiller » : {p.date_bascule_a_surveiller ? jour(p.date_bascule_a_surveiller) : "pas prévu sur 7 jours"}
          </li>
          <li>Passage « critique » : {p.date_bascule_critique ? jour(p.date_bascule_critique) : "pas prévu sur 7 jours"}</li>
        </ul>
        <Graphique
          titre="Réserve projetée de J à J+7"
          niveauTitre={3}
          description="Projection sans arrosage futur. Pluie prévue en barres ; seule la pluie acquise (probabilité d'au moins 70 % et 5 mm) est comptée à J+1 et J+2."
          points={points}
          series={SERIES_PREVISION}
          unite="mm"
          valeurMax={p.reserve_max_mm}
          formaterValeur={unDecimal}
          formaterX={(pt, { court }) => formaterJour(pt.jour, { court, reference: maintenant })}
          tableauVisibleParDefaut
          colonnesSupplementaires={[
            { libelle: "Probabilité de pluie", valeur: (pt) => pourcent(pt.probabilite) },
            { libelle: "Pluie comptée", valeur: (pt) => formaterMm(pt.pluieComptee) },
            { libelle: "Statut prévu", valeur: (pt) => pt.statut },
            { libelle: "Prévision", valeur: (pt) => (pt.indicatif ? "indicative" : "retenue pour la décision") },
          ]}
        />
        <p className="text-xs text-fg-muted">
          {p.avertissement}{p.source_meteo ? ` Source : ${p.source_meteo}.` : ""}
        </p>
        {erreur && <Alert ton="danger">Actualisation impossible : {erreur.message}</Alert>}
      </div>
    );
  }
  return (
    <Card aria-labelledby="titre-prevision">
      <TitreSection id="titre-prevision">Prévision à 7 jours</TitreSection>
      {contenu}
    </Card>
  );
}

/** Tableau des termes du bilan FAO-56, du plus récent au plus ancien. */
export function TermesDuBilan({ bilans, maintenant }) {
  const [tout, setTout] = useState(false);
  const liste = bilansRecentsDabord(bilans.donnees);
  const lignes = tout ? liste : liste.slice(0, LIGNES_TERMES_COURT);
  return (
    <Card aria-labelledby="titre-termes">
      <TitreSection id="titre-termes"
                    aide="Épuisement fin = épuisement début − pluie efficace − arrosage + ETc + drainage (mm). ETc = ET0 × KL × Ks. ET0 : évapotranspiration de référence ; KL : coefficient paysager ; Ks : coefficient de stress hydrique (1 sans stress) ; ETc : évapotranspiration de l'espace.">
        Termes du bilan
      </TitreSection>
      <EtatSection section={bilans} libelle="des termes du bilan" />
      {!bilans.premierChargement && !bilans.erreur && liste.length === 0 && (
        <p className="text-sm text-fg-muted">Aucun bilan hydrique pour l'instant.</p>
      )}
      {liste.length > 0 && (
        <>
          <div role="region" aria-label="Termes du bilan (défilement horizontal)" tabIndex={0}
               className="relative overflow-x-auto rounded-[var(--radius-control)] border border-line">
            <table className="w-full min-w-[960px] text-left text-sm">
              <caption className="sr-only">
                Termes du bilan hydrique, {tout ? "tous les jours chargés" : `${lignes.length} derniers jours`}, en mm sauf KL et Ks
              </caption>
              <thead className="bg-surface-raised text-fg-muted">
                <tr>
                  {COLONNES_TERMES.map((c) => (
                    <th key={c.libelle} scope="col" className="px-3 py-2 font-semibold">
                      {c.developpe ? (
                        <>
                          <abbr title={c.developpe} className="no-underline">{c.libelle}</abbr>
                          <span className="sr-only"> ({c.developpe})</span>
                        </>
                      ) : c.libelle}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y divide-line text-fg-soft tabular-nums">
                {lignes.map((b) => (
                  <tr key={b.date}>
                    <th scope="row" className="whitespace-nowrap px-3 py-1.5 font-medium text-fg">
                      {formaterJour(b.date, { court: true, reference: maintenant })}
                    </th>
                    <td className="px-3 py-1.5">{unDecimal(b.et0_mm)}</td>
                    <td className="px-3 py-1.5">{formaterNombre(b.kl, 2)}</td>
                    <td className="px-3 py-1.5">{formaterNombre(b.ks, 2)}</td>
                    <td className="px-3 py-1.5">{unDecimal(b.etc_mm)}</td>
                    <td className="px-3 py-1.5">{unDecimal(b.pluie_mm)}</td>
                    <td className="px-3 py-1.5">{unDecimal(b.pluie_efficace_mm)}</td>
                    <td className="px-3 py-1.5">{unDecimal(b.arrosage_mm)}</td>
                    <td className="px-3 py-1.5">{unDecimal(b.drainage_mm)}</td>
                    <td className="px-3 py-1.5">{unDecimal(b.epuisement_debut_mm)}</td>
                    <td className="px-3 py-1.5">{unDecimal(b.epuisement_fin_mm)}</td>
                    <td className="px-3 py-1.5">{unDecimal(b.reserve_utile_fin_journee)}</td>
                    <td className="px-3 py-1.5"><Badge ton={TON_STATUT[b.statut_hydrique] ?? "neutre"}>{b.statut_hydrique}</Badge></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {liste.length > LIGNES_TERMES_COURT && (
            <Button variante="fantome" taille="sm" className="mt-3" onClick={() => setTout((t) => !t)}>
              {tout ? `Afficher seulement les ${LIGNES_TERMES_COURT} derniers jours` : `Afficher les ${liste.length} jours`}
            </Button>
          )}
        </>
      )}
    </Card>
  );
}

/** Interventions récentes de l'espace ; « Terminer » pour les rôles de terrain. */
export function InterventionsRecentes({ interventions, maintenant, onTerminer }) {
  const liste = interventionsRecentes(interventions.donnees);
  return (
    <Card aria-labelledby="titre-interventions">
      <TitreSection id="titre-interventions">Interventions récentes</TitreSection>
      <EtatSection section={interventions} libelle="des interventions" />
      {!interventions.premierChargement && !interventions.erreur && liste.length === 0 && (
        <p className="text-sm text-fg-muted">Aucune intervention enregistrée sur cet espace.</p>
      )}
      {liste.length > 0 && (
        <ul className="divide-y divide-line">
          {liste.map((i) => {
            const libelle = LIBELLES_INTERVENTION[i.type] ?? i.type;
            return (
              <li key={i.id} className="flex flex-wrap items-start justify-between gap-2 py-3">
                <div className="min-w-0 space-y-0.5">
                  <p className="flex flex-wrap items-center gap-2 text-sm font-semibold text-fg">
                    {libelle}
                    <Badge ton={TON_STATUT_INTERVENTION[i.statut] ?? "neutre"}>{LIBELLES_STATUT_INTERVENTION[i.statut] ?? i.statut}</Badge>
                  </p>
                  <p className="text-xs text-fg-muted">
                    {i.realisee_le ? "Réalisée " : "Créée "}
                    <Horodatage valeur={i.realisee_le ?? i.cree_le} maintenant={maintenant}
                                format={estRecent(i.realisee_le ?? i.cree_le, maintenant) ? "relatif" : "moment"} />
                    {typeof i.volume_eau_l === "number" && ` · ${formaterNombre(i.volume_eau_l, 0)} L`}
                    {typeof i.arrosage_compte_mm === "number" && ` (${formaterMm(i.arrosage_compte_mm)} comptés)`}
                    {i.secheresse_niveau && ` · VigiEau : ${NIVEAUX_VIGIEAU[i.secheresse_niveau]?.libelle ?? i.secheresse_niveau}`}
                  </p>
                  {i.description && <p className="text-xs text-fg-soft">{i.description}</p>}
                </div>
                {onTerminer && i.statut !== "terminee" && (
                  // Nom accessible = texte visible « Terminer » complété (WCAG 2.5.3), distinct pour chaque intervention
                  <Button variante="fantome" taille="sm" icone={CheckCircle2} onClick={() => onTerminer(i)}>
                    Terminer
                    <span className="sr-only">
                      {` : ${libelle} ${formaterMoment(i.cree_le, maintenant)}`}
                      {typeof i.volume_eau_l === "number" ? `, ${formaterNombre(i.volume_eau_l, 0)} L` : ""}
                    </span>
                  </Button>
                )}
              </li>
            );
          })}
        </ul>
      )}
      <p className="mt-3 text-sm">
        <Link to="/rapports" className="font-semibold text-fg underline hover:text-success">Toutes les interventions</Link>
      </p>
    </Card>
  );
}

/**
 * Ligne d'une liste de définitions ; « non renseigné » plutôt qu'une valeur supposée (« — » de formaterNombre
 * compris), « en attente » pour une donnée dont le module n'est pas encore livré.
 */
function Info({ terme, children, enAttente = false }) {
  const vide = children === null || children === undefined || children === "" || children === "—";
  const discret = vide || enAttente;
  return (
    <div className="flex justify-between gap-4 py-2">
      <dt className="text-sm text-fg-muted">{terme}</dt>
      <dd className={discret ? "text-right text-sm text-fg-muted" : "text-right text-sm font-semibold text-fg"}>
        {enAttente ? "en attente" : vide ? "non renseigné" : children}
      </dd>
    </div>
  );
}

/** Informations agronomiques de l'espace (celles qu'utilise le moteur de l'eau). */
export function InformationsAgronomiques({ espace, secheresse, maintenant }) {
  const nombre = (v, unite, decimales = 1) => (typeof v === "number" ? `${formaterNombre(v, decimales)} ${unite}` : null);
  return (
    <Card aria-labelledby="titre-agronomie">
      <TitreSection id="titre-agronomie">Informations agronomiques</TitreSection>
      <dl className="divide-y divide-line">
        <Info terme="Type d'espace">{espace.type_espace}</Info>
        <Info terme="Surface">{nombre(espace.surface_m2, "m²", 0)}</Info>
        <Info terme="Type de sol">{espace.type_sol}</Info>
        <Info terme="Profondeur racinaire">
          {typeof espace.profondeur_racinaire === "number"
            ? `${formaterNombre(espace.profondeur_racinaire, 0)} cm`
            : "valeur du type d'espace"}
        </Info>
        <Info terme="Réserve utile">
          {typeof espace.reserve_utile_effective_mm === "number"
            ? `${formaterMm(espace.reserve_utile_effective_mm)} (${espace.reserve_utile_max == null ? "calculée" : "saisie"})`
            : null}
        </Info>
        <Info terme="Coefficient paysager">
          {typeof espace.coefficient_cultural === "number" ? formaterNombre(espace.coefficient_cultural, 2) : null}
        </Info>
        <Info terme="Irrigation">{espace.type_irrigation}</Info>
        <Info terme="Débit d'arrosage">{nombre(espace.debit_arrosage_l_min, "L/min")}</Info>
        <Info terme="Exposition">{espace.exposition}</Info>
        <Info terme="Drainage">{espace.drainage}</Info>
        <Info terme="Source d'eau">{SOURCES_EAU[espace.source_eau] ?? espace.source_eau}</Info>
        <Info terme="Date de plantation">{espace.date_plantation ? formaterJour(espace.date_plantation, { reference: maintenant }) : null}</Info>
        <Info terme="Priorité d'eau en sécheresse">{secheresse?.priorite_libelle}</Info>
        <Info terme="Position">
          {typeof espace.latitude === "number" && typeof espace.longitude === "number"
            ? `${formaterNombre(espace.latitude, 5)}, ${formaterNombre(espace.longitude, 5)}`
            : null}
        </Info>
        <Info terme="Contour de l'espace" enAttente />
      </dl>
    </Card>
  );
}

// Sections prévues au carnet dont le module serveur n'est pas encore livré : annoncées, jamais simulées
const SECTIONS_EN_ATTENTE = [
  { titre: "Plantations", detail: "Liste des plantations, statut et garantie ; ajout et modification selon le rôle." },
  { titre: "Simulateur de conversion", detail: "Couvert cible, mètres cubes et euros économisés par an, avec la méthode de calcul." },
  { titre: "Contour de l'espace", detail: "Tracé sur la carte et surface mesurée." },
];

/** Sections à venir : l'utilisateur sait qu'elles arrivent, sans donnée inventée. */
export function SectionsEnAttente() {
  return (
    <Card aria-labelledby="titre-a-venir">
      <TitreSection id="titre-a-venir" aide="Ces sections s'afficheront ici dès que leur module sera disponible.">
        Bientôt dans le carnet
      </TitreSection>
      <ul className="divide-y divide-line">
        {SECTIONS_EN_ATTENTE.map((section) => (
          <li key={section.titre} className="space-y-1 py-3">
            <p className="flex flex-wrap items-center gap-2 text-sm font-semibold text-fg">
              {section.titre}
              <Badge><Hourglass size={12} aria-hidden /> En attente</Badge>
            </p>
            <p className="text-xs text-fg-muted">{section.detail}</p>
          </li>
        ))}
      </ul>
    </Card>
  );
}
