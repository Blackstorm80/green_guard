import { Navigate } from "react-router-dom";
import { useAuth } from "../../context/AuthContext";
import { pageAccueil } from "../../lib/accueil";

/**
 * Accueil (« / ») selon le rôle : lecteur → bulletin, technicien → ma tournée, gestionnaire et admin →
 * tableau de bord ; tableau de bord tant que la page du rôle n'est pas livrée (src/lib/accueil.js).
 * Monté sous ProtectedRoute : l'utilisateur est déjà chargé.
 */
export default function AccueilSelonRole() {
  const { user } = useAuth();
  return <Navigate to={pageAccueil(user)} replace />;
}
