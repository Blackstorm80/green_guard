import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { MailX } from "lucide-react";
import { api } from "../../services/api";
import { useTitrePage } from "../../lib/hooks";
import { Button } from "../../components/ui/Button";
import { Alert } from "../../components/ui/Card";
import AuthLayout from "../login/AuthLayout";

/** Jeton du lien (« ?jeton=… ») ; il est ensuite retiré de la barre d'adresse et de l'historique. */
const lireJetonDuLien = () => new URLSearchParams(window.location.search).get("jeton");

/**
 * Désabonnement du point du matin depuis le lien d'un e-mail, sans connexion. Le désabonnement n'a lieu qu'au
 * clic sur le bouton : un logiciel qui ouvre les liens des e-mails pour les analyser ne désabonne personne.
 */
export default function Desabonnement() {
  useTitrePage("Désabonnement");
  const [jeton] = useState(lireJetonDuLien);
  const [etat, setEtat] = useState("attente");     // attente | envoi | fait | erreur
  const [erreur, setErreur] = useState("");
  const refResultat = useRef(null);

  useEffect(() => {
    if (jeton) window.history.replaceState(window.history.state, "", window.location.pathname);
  }, [jeton]);

  useEffect(() => {
    if (etat === "fait" || etat === "erreur") refResultat.current?.focus();
  }, [etat]);

  const desabonner = async () => {
    setEtat("envoi");
    try {
      await api.seDesabonner(jeton);
      setEtat("fait");
    } catch (err) {
      setErreur(err.message || "Désabonnement impossible.");
      setEtat("erreur");
    }
  };

  return (
    <AuthLayout titre="Point du matin par e-mail" sousTitre="Récapitulatif quotidien des arrosages envoyé par GreenGuard.">
      <div className="space-y-5">
        {!jeton && (
          <Alert ton="alerte">
            Ce lien de désabonnement est incomplet. Ouvrez à nouveau le lien de l'e-mail, ou désactivez le point du
            matin dans Paramètres après vous être connecté.
          </Alert>
        )}

        {jeton && etat !== "fait" && (
          <>
            <p className="text-sm text-fg-soft">
              Vous ne recevrez plus le point du matin. Vos alertes restent visibles dans l'application.
            </p>
            <Button icone={MailX} onClick={desabonner} chargement={etat === "envoi"} className="w-full">
              Me désabonner du point du matin
            </Button>
          </>
        )}

        <div ref={refResultat} tabIndex={-1} className="focus:outline-none">
          {etat === "fait" && (
            <Alert ton="succes">
              C'est fait : vous ne recevrez plus le point du matin. Vous pourrez le réactiver à tout moment dans
              Paramètres.
            </Alert>
          )}
          {etat === "erreur" && <Alert ton="danger">{erreur}</Alert>}
        </div>

        <p className="text-sm text-fg-muted">
          <Link to="/login" className="font-semibold text-fg-soft underline underline-offset-2 hover:text-fg">
            Se connecter à GreenGuard
          </Link>
        </p>
      </div>
    </AuthLayout>
  );
}
