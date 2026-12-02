import { useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import { createPortal } from "react-dom";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../../auth";
import { Vagues } from "../../composants";
import { LIBELLES_ROLES } from "../../typesInterne";

const ROLES_GED = ["ROLE_AGENT_APMF", "ROLE_AGENT_JURIDIQUE", "ROLE_RESPONSABLE_JURIDIQUE"];
const ROLES_JURIDIQUES = ["ROLE_AGENT_JURIDIQUE", "ROLE_RESPONSABLE_JURIDIQUE"];
const ROLES_AUDIT = ["ROLE_ADMIN_SYSTEME", "ROLE_ADMIN_APPLICATIF"];
const ROLES_ASSISTANT_IA = ["ROLE_AGENT_APMF", "ROLE_AGENT_JURIDIQUE", "ROLE_RESPONSABLE_JURIDIQUE"];
const ROLES_UTILISATEURS = ["ROLE_ADMIN_APPLICATIF"];
const ROLES_REFERENTIELS = ["ROLE_ADMIN_APPLICATIF", "ROLE_AGENT_JURIDIQUE", "ROLE_RESPONSABLE_JURIDIQUE"];

/** Lien du menu vertical (à gauche) : icône seule, le texte apparaît au survol. */
function LienRail({
  to,
  end,
  icone,
  children,
}: {
  to: string;
  end?: boolean;
  icone: ReactNode;
  children: ReactNode;
}) {
  return (
    <NavLink to={to} end={end} className="rail-lien">
      <span className="rail-icone" aria-hidden="true">
        <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
          {icone}
        </svg>
      </span>
      <span className="rail-texte">{children}</span>
    </NavLink>
  );
}

/** Fenêtre de confirmation avant la déconnexion : choix « Non » ou « Oui ». */
function ConfirmationSortie({
  occupe,
  onOui,
  onNon,
}: {
  occupe: boolean;
  onOui: () => void;
  onNon: () => void;
}) {
  const fenetre = useRef<HTMLDivElement>(null);
  const non = useRef<HTMLButtonElement>(null);
  const surNon = useRef(onNon);
  surNon.current = onNon;

  useEffect(() => {
    const precedent = document.activeElement as HTMLElement | null;
    non.current?.focus();
    const clavier = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        surNon.current();
        return;
      }
      if (e.key !== "Tab" || !fenetre.current) return;
      const boutons = Array.from(fenetre.current.querySelectorAll<HTMLButtonElement>("button:not(:disabled)"));
      if (boutons.length === 0) return;
      const premier = boutons[0];
      const dernier = boutons[boutons.length - 1];
      if (e.shiftKey && document.activeElement === premier) {
        e.preventDefault();
        dernier.focus();
      } else if (!e.shiftKey && document.activeElement === dernier) {
        e.preventDefault();
        premier.focus();
      }
    };
    document.addEventListener("keydown", clavier);
    return () => {
      document.removeEventListener("keydown", clavier);
      precedent?.focus?.();
    };
  }, []);

  return createPortal(
    <div
      className="modale-fond"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget && !occupe) onNon();
      }}
    >
      <div
        className="modale"
        ref={fenetre}
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="modale-titre"
        aria-describedby="modale-texte"
      >
        <span className="modale-icone" aria-hidden="true">
          <svg viewBox="0 0 24 24" width="26" height="26">
            <path
              d="M9 4H6a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h3M16 8l4 4-4 4M20 12H9"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          </svg>
        </span>
        <h2 id="modale-titre">Se déconnecter ?</h2>
        <p id="modale-texte">
          Voulez-vous vraiment quitter votre session ? Vous devrez vous reconnecter pour accéder à l'espace interne.
        </p>
        <div className="modale-actions">
          <button ref={non} type="button" className="bouton bouton-secondaire" onClick={onNon} disabled={occupe}>
            Non
          </button>
          <button type="button" className="bouton bouton-danger" onClick={onOui} disabled={occupe}>
            {occupe && <span className="chargeur" aria-hidden="true" />}
            {occupe ? "Déconnexion…" : "Oui, me déconnecter"}
          </button>
        </div>
      </div>
    </div>,
    document.body,
  );
}



export default function EspaceInterne() {
  const { utilisateur, deconnecter } = useAuth();
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const [menuOuvert, setMenuOuvert] = useState(false);
  const [confirmerSortie, setConfirmerSortie] = useState(false);
  const [sortieEnCours, setSortieEnCours] = useState(false);
  const [photoEnErreur, setPhotoEnErreur] = useState(false);
  // Réinitialiser le secours lorsque le compte ou la photo change.
  useEffect(() => {
    setPhotoEnErreur(false);
  }, [utilisateur?.username, utilisateur?.photo_url]);
  const dock = useRef<HTMLDivElement>(null);
  const bouton = useRef<HTMLButtonElement>(null);

  // Le menu se referme à chaque changement de page.
  useEffect(() => {
    setMenuOuvert(false);
  }, [pathname]);

  // Fermeture : clic à l'extérieur ou touche Échap.
  useEffect(() => {
    if (!menuOuvert) return;
    const dehors = (e: MouseEvent) => {
      if (dock.current && !dock.current.contains(e.target as Node)) setMenuOuvert(false);
    };
    const echap = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setMenuOuvert(false);
        bouton.current?.focus();
      }
    };
    document.addEventListener("mousedown", dehors);
    document.addEventListener("keydown", echap);
    return () => {
      document.removeEventListener("mousedown", dehors);
      document.removeEventListener("keydown", echap);
    };
  }, [menuOuvert]);

  if (!utilisateur) return null;

  const nom = utilisateur.nom.trim() || utilisateur.username;
  const initiales = nom
    .split(/\s+/)
    .slice(0, 2)
    .map((mot) => mot.charAt(0).toUpperCase())
    .join("");
  const accesGed = utilisateur.roles.some((r) => ROLES_GED.includes(r));
  const accesJuridique = utilisateur.roles.some((r) => ROLES_JURIDIQUES.includes(r));
  const accesAudit = utilisateur.roles.some((r) => ROLES_AUDIT.includes(r));
  const accesUtilisateurs = utilisateur.roles.some((r) => ROLES_UTILISATEURS.includes(r));
  const accesReferentiels = utilisateur.roles.some((r) => ROLES_REFERENTIELS.includes(r));
  const accesAssistantIA = utilisateur.roles.some((r) => ROLES_ASSISTANT_IA.includes(r));
  const documentsActif =
    pathname.startsWith("/interne/documents") && pathname !== "/interne/documents/nouveau";

  async function sortir() {
    setSortieEnCours(true);
    await deconnecter();
    navigate("/connexion", { replace: true });
  }

  return (
    <div className="espace-interne">
      <section className="espace-entete" aria-label="Profil de l'utilisateur">
        <div className="hero-orbes" aria-hidden="true">
          <span />
          <span />
          <span />
        </div>
        <div className="conteneur profil">
          <div className="avatar monte" aria-hidden="true">
            {utilisateur.photo_url && !photoEnErreur ? (
              <img
                src={utilisateur.photo_url}
                alt=""
                onError={() => setPhotoEnErreur(true)}
              />
            ) : (
              initiales
            )}
          </div>
          <div className="monte" style={{ animationDelay: "100ms" }}>
            <p className="hero-sur">Espace interne</p>
            <h1 className="profil-nom">Bonjour, {nom}</h1>
            <p className="profil-meta">
              {utilisateur.service ?? "Aucun service rattaché"} · {utilisateur.username}
            </p>
            <ul className="roles" aria-label="Rôles">
              {utilisateur.roles.length === 0 && <li className="role">Aucun rôle attribué</li>}
              {utilisateur.roles.map((r) => (
                <li className="role" key={r}>
                  {LIBELLES_ROLES[r] ?? r}
                </li>
              ))}
            </ul>
          </div>
        </div>
        <Vagues basses />
      </section>

      <div className="conteneur contenu">
        <Outlet />
      </div>

      {createPortal(
        <nav className="rail" aria-label="Menu de l'espace interne">
          <div className="rail-liste">
            <LienRail
              to="/interne"
              end
              icone={
                <>
                  <rect x="3" y="3" width="7" height="9" rx="1.5" />
                  <rect x="14" y="3" width="7" height="5" rx="1.5" />
                  <rect x="14" y="12" width="7" height="9" rx="1.5" />
                  <rect x="3" y="16" width="7" height="5" rx="1.5" />
                </>
              }
            >
              Tableau de bord
            </LienRail>
            {accesJuridique && (
              <LienRail
                to="/interne/a-traiter"
                icone={
                  <>
                    <path d="M9 11l3 3L22 4" />
                    <path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11" />
                  </>
                }
              >
                À traiter
              </LienRail>
            )}
            {accesJuridique && (
              <LienRail
                to="/interne/qualite"
                icone={
                  <>
                    <path d="M12 3l7 3v5c0 4.5-3 8.2-7 10-4-1.8-7-5.5-7-10V6l7-3z" />
                    <path d="M9 12l2 2 4-4" />
                  </>
                }
              >
                Qualité du corpus
              </LienRail>
            )}
            {accesAudit && (
              <LienRail to="/interne/audit" icone={<path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01" />}>
                Journal d'audit
              </LienRail>
            )}
            {accesUtilisateurs && (
              <LienRail
                to="/interne/utilisateurs"
                icone={
                  <>
                    <circle cx="9" cy="7" r="4" />
                    <path d="M2 21v-2a4 4 0 0 1 4-4h6a4 4 0 0 1 4 4v2M16 3.1a4 4 0 0 1 0 7.8M22 21v-2a4 4 0 0 0-3-3.9" />
                  </>
                }
              >
                Utilisateurs
              </LienRail>
            )}
            <LienRail
              to="/interne/mon-compte"
              icone={
                <>
                  <circle cx="12" cy="8" r="4" />
                  <path d="M4 21a8 8 0 0 1 16 0" />
                </>
              }
            >
              Mon compte
            </LienRail>
          </div>
          <button type="button" className="rail-sortie" onClick={() => setConfirmerSortie(true)}>
            <span className="rail-icone" aria-hidden="true">
              <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
                <path d="M9 4H6a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h3M16 8l4 4-4 4M20 12H9" />
              </svg>
            </span>
            <span className="rail-texte">Se déconnecter</span>
          </button>
        </nav>,
        document.body,
      )}

      {createPortal(
        <div className={`dock ${menuOuvert ? "ouvert" : ""}`} ref={dock}>
          <button
            ref={bouton}
            type="button"
            className="dock-bouton"
            aria-expanded={menuOuvert}
            aria-controls="menu-interne"
            aria-label={menuOuvert ? "Fermer le menu de l'espace interne" : "Ouvrir le menu de l'espace interne"}
            onClick={() => setMenuOuvert((o) => !o)}
          >
            <svg viewBox="0 0 24 24" width="24" height="24" aria-hidden="true" className="dock-icone">
              <path className="barre-haut" d="M4 7h16" />
              <path className="barre-milieu" d="M4 12h16" />
              <path className="barre-bas" d="M4 17h16" />
            </svg>
          </button>
          <nav
            id="menu-interne"
            className="dock-liens"
            aria-label="Accès rapides"
            onClick={(e) => {
              if ((e.target as HTMLElement).closest("a")) setMenuOuvert(false);
            }}
          >
            {accesGed && (
              <>
                <Link
                  to="/interne/documents"
                  className={documentsActif ? "active" : ""}
                  aria-current={documentsActif ? "page" : undefined}
                >
                  Documents
                </Link>


              </>
            )}
            {accesAssistantIA && <NavLink to="/interne/ia">Assistant IA</NavLink>}
            {accesReferentiels && <NavLink to="/interne/referentiels">Référentiels</NavLink>}
          </nav>
        </div>,
        document.body,
      )}

      {confirmerSortie && (
        <ConfirmationSortie
          occupe={sortieEnCours}
          onOui={() => void sortir()}
          onNon={() => setConfirmerSortie(false)}
        />
      )}
    </div>
  );
}
