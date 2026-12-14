import { useState } from "react";
import { Mail } from "lucide-react";
import { useAuth } from "../../context/AuthContext";
import { api } from "../../services/api";
import { Alert, Card } from "../../components/ui/Card";

/**
 * Préférence personnelle « Point du matin par e-mail » (tous les rôles) : enregistrée dès qu'elle change.
 * Interrupteur natif (case à cocher, role="switch") : libellé relié, état annoncé, utilisable au clavier ; jamais
 * désactivé pendant l'enregistrement (le focus serait perdu), un second changement est alors ignoré.
 * En cas d'échec, l'interrupteur revient à l'état enregistré et l'erreur est annoncée.
 */
export default function PointDuMatin() {
  const { user, rafraichirUtilisateur } = useAuth();
  const [actif, setActif] = useState(Boolean(user?.point_du_matin));
  const [enregistrement, setEnregistrement] = useState(false);
  const [message, setMessage] = useState(null);

  const basculer = async (valeur) => {
    setActif(valeur);
    setEnregistrement(true);
    setMessage(null);
    try {
      const profil = await api.updatePreferences({ point_du_matin: valeur });
      setActif(Boolean(profil.point_du_matin));
      setMessage({
        ton: "succes",
        texte: profil.point_du_matin
          ? `Point du matin activé : il sera envoyé chaque matin à ${user?.email ?? "votre adresse"}.`
          : "Point du matin désactivé : vous ne recevrez plus d'e-mail quotidien.",
      });
      rafraichirUtilisateur();
    } catch (err) {
      setActif(!valeur);
      setMessage({ ton: "danger", texte: `Préférence non enregistrée : ${err.message || "erreur inconnue"}.` });
    } finally {
      setEnregistrement(false);
    }
  };

  return (
    <Card id="point-du-matin" aria-labelledby="titre-point-du-matin">
      <h2 id="titre-point-du-matin" className="flex items-center gap-2 text-lg font-semibold text-fg">
        <Mail size={20} aria-hidden className="text-fg-muted" />
        Notifications par e-mail
      </h2>
      <div className="mt-4 flex items-start justify-between gap-4">
        <div>
          <label htmlFor="interrupteur-point-du-matin" className="block font-semibold text-fg">
            Point du matin par e-mail
          </label>
          <p id="aide-point-du-matin" className="mt-1 text-sm text-fg-muted">
            Chaque matin, avant les tournées : espaces à arroser aujourd'hui, espaces critiques et niveau sécheresse, avec un lien
            vers GreenGuard. Chaque e-mail contient un lien de désabonnement.
          </p>
        </div>
        <input
          id="interrupteur-point-du-matin"
          type="checkbox"
          role="switch"
          checked={actif}
          aria-busy={enregistrement || undefined}
          aria-describedby="aide-point-du-matin"
          onChange={(e) => {
            if (!enregistrement) basculer(e.target.checked);
          }}
          className="mt-1 h-5 w-5 shrink-0 cursor-pointer accent-primary"
        />
      </div>
      <div aria-live="polite" className="mt-3">
        {message && <Alert ton={message.ton} role={null}>{message.texte}</Alert>}
      </div>
    </Card>
  );
}
