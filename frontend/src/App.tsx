import { useEffect, useRef } from "react";
import type { ReactNode } from "react";
import { Link, NavLink, Route, Routes, useLocation } from "react-router-dom";
import { BarreProgression, RetourHaut, useDefilement } from "./anim";
import { useTitre } from "./api";
import { RouteProtegee, useAuth } from "./auth";
import BasculeTheme from "./BasculeTheme";
import Cloche from "./Cloche";
import Accueil from "./pages/Accueil";
import Connexion from "./pages/Connexion";
import FicheDocument from "./pages/FicheDocument";
import EspaceInterne from "./pages/interne/EspaceInterne";
import DepotPage from "./pages/interne/DepotPage";
import DocumentInternePage from "./pages/interne/DocumentInternePage";
import DocumentsPage from "./pages/interne/DocumentsPage";
import DossiersPage from "./pages/interne/DossiersPage";
import ATraiter from "./pages/interne/ATraiter";
import NotificationsPage from "./pages/interne/NotificationsPage";
import JournalAudit from "./pages/interne/JournalAudit";
import UtilisateursPage from "./pages/interne/UtilisateursPage";
import NouvelUtilisateur from "./pages/interne/NouvelUtilisateur";
import UtilisateurDetail from "./pages/interne/UtilisateurDetail";
import MonCompte from "./pages/interne/MonCompte";
import QualiteCorpus from "./pages/interne/QualiteCorpus";
import AdministrationReferentiels from "./pages/interne/AdministrationReferentiels";
import DefinirMotDePasse from "./pages/DefinirMotDePasse";
import TableauDeBordPage from "./pages/interne/TableauDeBordPage";
import AdminTableauDeBordPage from "./pages/interne/AdminTableauDeBordPage";
import Recherche from "./pages/Recherche";
import AssistantIA from "./pages/interne/AssistantIA";

function NonTrouve() {
  useTitre("Page introuvable");
  return (
    <div className="conteneur contenu">
      <h1>Page introuvable</h1>
      <p>
        Cette page n'existe pas. <Link to="/">Retour à l'accueil</Link>
      </p>
    </div>
  );
}

/** Icône du pied de page (tracé fin, hérite de la couleur du texte). */
function IconePied({ children }: { children: ReactNode }) {
  return (
    <span className="pied-icone" aria-hidden="true">
      <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
        {children}
      </svg>
    </span>
  );
}

function LienPied({ to, icone, children }: { to: string; icone: ReactNode; children: ReactNode }) {
  return (
    <li>
      <Link to={to}>
        <IconePied>{icone}</IconePied>
        <span>{children}</span>
        <svg className="pied-fleche" viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <path d="M5 12h14M13 6l6 6-6 6" />
        </svg>
      </Link>
    </li>
  );
}

function PrincipePied({ children }: { children: ReactNode }) {
  return (
    <li>
      <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <circle cx="12" cy="12" r="9" />
        <path d="M8.5 12.5l2.5 2.5 4.5-5" />
      </svg>
      <span>{children}</span>
    </li>
  );
}

export default function App() {
  const principal = useRef<HTMLElement>(null);
  const { pathname } = useLocation();
  const defile = useDefilement(12);
  const { utilisateur } = useAuth();
  const accesAudit =
    utilisateur?.roles.some((role) =>
      ["ROLE_ADMIN_SYSTEME", "ROLE_ADMIN_APPLICATIF"].includes(role),
    ) ?? false;
  const accesAdministration = accesAudit;
  const accesAssistantIA =
    utilisateur?.roles.some((role) =>
      ["ROLE_AGENT_APMF", "ROLE_AGENT_JURIDIQUE", "ROLE_RESPONSABLE_JURIDIQUE"].includes(role),
    ) ?? false;

  // À chaque changement de page, le focus revient au contenu (lecteurs d'écran, clavier).
  useEffect(() => {
    window.scrollTo(0, 0);
    principal.current?.focus();
  }, [pathname]);

  return (
    <>
      <a className="evitement" href="#contenu">
        Aller au contenu
      </a>
      <BarreProgression />
      <header className={`entete ${defile ? "reduit" : ""}`}>
        <div className="conteneur entete-interne">
          <Link to="/" className="marque">
            <img src="/logo-apmf.png" alt="" width="44" height="44" className="marque-logo" />
            <span>
              JDoc <span className="marque-fin">APMF</span>
            </span>
          </Link>
          <nav aria-label="Navigation principale">
            <NavLink to="/" end>
              Accueil
            </NavLink>
            <NavLink to="/recherche">Recherche</NavLink>
            {utilisateur ? (
              <NavLink to="/interne" className="nav-connexion">
                Espace interne
              </NavLink>
            ) : (
              <NavLink to="/connexion" className="nav-connexion">
                Connexion
              </NavLink>
            )}
            <Cloche />
            <BasculeTheme />
          </nav>
        </div>
      </header>
      <main id="contenu" ref={principal} tabIndex={-1}>
        <div key={pathname} className="page">
          <Routes>
            <Route path="/" element={<Accueil />} />
            <Route path="/recherche" element={<Recherche />} />
            <Route path="/documents/:id" element={<FicheDocument />} />
            <Route path="/connexion" element={<Connexion />} />
            <Route path="/mot-de-passe/:uid/:token" element={<DefinirMotDePasse />} />
            <Route
              path="/interne"
              element={
                <RouteProtegee>
                  <EspaceInterne />
                </RouteProtegee>
              }
            >
              <Route
                index
                element={
                  accesAdministration
                    ? <AdminTableauDeBordPage />
                    : <TableauDeBordPage />
                }
              />
              <Route path="documents" element={<DocumentsPage />} />
              <Route path="documents/deposer" element={<DepotPage />} />
              <Route path="dossiers" element={<DossiersPage />} />
              <Route path="documents/:id" element={<DocumentInternePage />} />
              <Route path="a-traiter" element={<ATraiter />} />
              <Route path="notifications" element={<NotificationsPage />} />
              <Route path="audit" element={accesAudit ? <JournalAudit /> : <NonTrouve />} />
              <Route path="utilisateurs" element={<UtilisateursPage />} />
              <Route path="utilisateurs/nouveau" element={<NouvelUtilisateur />} />
              <Route path="utilisateurs/:id" element={<UtilisateurDetail />} />
              <Route path="mon-compte" element={<MonCompte />} />
              <Route path="ia" element={accesAssistantIA ? <AssistantIA /> : <NonTrouve />} />
              <Route path="qualite" element={<QualiteCorpus />} />
              <Route path="referentiels" element={<AdministrationReferentiels />} />
            </Route>
            <Route path="*" element={<NonTrouve />} />
          </Routes>
        </div>
      </main>
      <footer className="pied">
        <div className="conteneur pied-grille">
          <div>
            <p className="pied-titre">JDoc APMF</p>
            <p>
              Référentiel documentaire et juridique de l'Agence Portuaire Maritime et Fluviale de
              Madagascar.
            </p>
          </div>
          <div>
            <p className="pied-titre">Navigation</p>
            <ul className="pied-liens">
              <LienPied to="/" icone={<path d="M3 11l9-8 9 8M5 10v10h14V10M10 20v-6h4v6" />}>
                Accueil
              </LienPied>
              <LienPied
                to="/recherche"
                icone={
                  <>
                    <circle cx="11" cy="11" r="6.5" />
                    <path d="M20 20l-4.2-4.2" />
                  </>
                }
              >
                Recherche avancée
              </LienPied>
              <LienPied
                to={utilisateur ? "/interne" : "/connexion"}
                icone={
                  <>
                    <rect x="5" y="11" width="14" height="10" rx="2" />
                    <path d="M8 11V8a4 4 0 0 1 8 0v3" />
                  </>
                }
              >
                {utilisateur ? "Espace interne" : "Connexion des agents"}
              </LienPied>
            </ul>
          </div>
          <div>
            <p className="pied-titre">Nos principes</p>
            <ul className="pied-principes">
              <PrincipePied>Source officielle identifiée</PrincipePied>
              <PrincipePied>Validation humaine du Service juridique</PrincipePied>
              <PrincipePied>Traçabilité et intégrité des fichiers</PrincipePied>
            </ul>
          </div>
        </div>
        <div className="conteneur pied-bas">
          <p>Les informations présentées sont celles du référentiel de l'APMF.</p>
        </div>
      </footer>
      <RetourHaut />
    </>
  );
}
