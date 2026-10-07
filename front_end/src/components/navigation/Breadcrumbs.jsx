import { useEffect, useState } from 'react';
import { useLocation, Link } from 'react-router-dom';
import { api } from '../../services/api';
import { ESPACE_MODIFIE } from '../../lib/referentiels';

// Nom réel d'une ressource dynamique (ex. espace vert), relu après sa modification (ESPACE_MODIFIE)
const useDynamicName = (pathSegment, id) => {
    const [etat, setEtat] = useState({ id: null, nom: null });
    const [version, setVersion] = useState(0);

    useEffect(() => {
        if (pathSegment !== 'espaces') return undefined;
        const relire = () => setVersion((v) => v + 1);
        window.addEventListener(ESPACE_MODIFIE, relire);
        return () => window.removeEventListener(ESPACE_MODIFIE, relire);
    }, [pathSegment]);

    useEffect(() => {
        if (!id || pathSegment !== 'espaces') return undefined;
        const controleur = new AbortController();
        api.getEspaceVertById(id, controleur.signal).then(
            (espace) => setEtat({ id, nom: espace?.nom || `Espace n°${id}` }),
            (erreur) => {
                if (erreur?.name === 'AbortError') return;
                setEtat({ id, nom: erreur?.status === 404 ? 'Espace introuvable' : `Espace n°${id}` });
            },
        );
        return () => controleur.abort();
    }, [pathSegment, id, version]);

    if (pathSegment !== 'espaces') return `Élément n°${id}`;
    return etat.id === id ? etat.nom : 'Chargement…';
};

// Composant interne pour gérer le nom dynamique
const DynamicBreadcrumbName = ({ pathSegment, id }) => {
    const name = useDynamicName(pathSegment, id);
    return <>{name}</>;
};

const Breadcrumbs = () => {
    const location = useLocation();
    const pathnames = location.pathname.split('/').filter(x => x);

    // Mappage des noms statiques
    const breadcrumbNameMap = {
        'dashboard': 'Tableau de bord',
        'alertes': "Centre d'alertes",
        'espaces': 'Espaces et zones',
        'catalogues': 'Catalogue',
        'rapports': 'Rapports',
        'parametres': 'Paramètres'
    };

    const renderItems = (isMobile) => {
        let items = [
            <li key="home">
                <Link to="/" className="text-fg-muted hover:text-fg">Accueil</Link>
            </li>
        ];

        let processedPathnames = pathnames.map((value, index) => {
            const to = `/${pathnames.slice(0, index + 1).join('/')}`;
            const isLast = index === pathnames.length - 1;
            const isDynamicId = /^\d+$/.test(value);
            
            let name;
            if (isDynamicId) {
                const parentSegment = pathnames[index - 1];
                name = <DynamicBreadcrumbName pathSegment={parentSegment} id={value} />;
            } else {
                name = breadcrumbNameMap[value] || 'Page introuvable';
            }

            return { to, name, isLast };
        });

        if (isMobile && processedPathnames.length > 1) {
            // Sur mobile, n'afficher que le parent direct
            processedPathnames = [processedPathnames[processedPathnames.length - 2]];
        }

        processedPathnames.forEach((item) => {
            items.push(
                <li key={item.to}>
                    <div className="flex items-center">
                        <span className="mx-2 text-fg-subtle" aria-hidden>/</span>
                        {item.isLast ? (
                            <span className="font-medium text-fg" aria-current="page">{item.name}</span>
                        ) : (
                            <Link to={item.to} className="text-fg-muted hover:text-fg">{item.name}</Link>
                        )}
                    </div>
                </li>
            );
        });
        return items;
    };

    return (
        <nav aria-label="Fil d'Ariane" className="text-sm">
            <ol className="hidden sm:flex items-center space-x-1">{renderItems(false)}</ol>
            <ol className="flex sm:hidden items-center space-x-1">{renderItems(true)}</ol>
        </nav>
    );
};

export default Breadcrumbs;
