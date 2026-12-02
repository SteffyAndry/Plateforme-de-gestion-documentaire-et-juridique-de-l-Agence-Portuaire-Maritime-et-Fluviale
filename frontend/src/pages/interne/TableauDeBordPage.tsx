import { useEffect, useState } from "react";
import type { CSSProperties, ReactNode } from "react";
import { createPortal } from "react-dom";
import { Compteur, mouvementReduit, Reveal } from "../../anim";
import { api, useDonnees, useTitre } from "../../api";
import { ChargementCartes, Erreur, Vagues } from "../../composants";
import { tailleGrande } from "../../format";
import GrapheCamembert from "../../GrapheCamembert";
import type { FileTraitement, Ged, Juridique, Technique } from "../../typesInterne";

type Ton = "ok" | "alerte" | "attention" | "info";

interface InfoPage {
  id: string;
  court: string;
  libelle: string;
}

interface PosePage {
  numero: number;
  total: number;
  suivant?: InfoPage;
}

function allerA(id: string) {
  document.getElementById(id)?.scrollIntoView({
    behavior: mouvementReduit() ? "auto" : "smooth",
    block: "start",
  });
}

/** Petits points fixes à droite de l'écran : un point par page du tableau de bord. */
function NavPages({ pages }: { pages: InfoPage[] }) {
  const cle = pages.map((p) => p.id).join("|");
  const [actif, setActif] = useState(pages[0]?.id ?? "");

  useEffect(() => {
    if (!("IntersectionObserver" in window)) return;
    const observateur = new IntersectionObserver(
      (entrees) => {
        for (const e of entrees) {
          if (e.isIntersecting) setActif(e.target.id.replace("page-", ""));
        }
      },
      { rootMargin: "-45% 0px -45% 0px" },
    );
    for (const id of cle.split("|")) {
      const element = document.getElementById(`page-${id}`);
      if (element) observateur.observe(element);
    }
    return () => observateur.disconnect();
  }, [cle]);

  return createPortal(
    <nav className="points-pages" aria-label="Pages du tableau de bord">
      {pages.map((p) => (
        <button
          key={p.id}
          type="button"
          className={actif === p.id ? "actif" : ""}
          data-libelle={p.court}
          aria-label={p.libelle}
          aria-current={actif === p.id ? "true" : undefined}
          onClick={() => allerA(`page-${p.id}`)}
        />
      ))}
    </nav>,
    document.body,
  );
}

function Suite({ vers, libelle }: { vers: string; libelle: string }) {
  return (
    <div className="suite">
      <button type="button" className="suite-bouton" onClick={() => allerA(`page-${vers}`)}>
        <span>{libelle}</span>
        <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
          <path
            d="M12 5v14M5 12l7 7 7-7"
            fill="none"
            stroke="currentColor"
            strokeWidth="2.2"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      </button>
    </div>
  );
}

/** Une « page » plein écran du tableau de bord. */
function PageTableau({
  id,
  titre,
  pos,
  children,
}: {
  id: string;
  titre: string;
  pos: PosePage;
  children: ReactNode;
}) {
  return (
    <section id={`page-${id}`} aria-labelledby={`t-${id}`} className="page-tableau">
      <div className="page-tableau-tete">
        <h2 id={`t-${id}`}>{titre}</h2>
        {pos.total > 1 && (
          <span className="page-tableau-numero">
            Page {pos.numero} sur {pos.total}
          </span>
        )}
      </div>
      {children}
      {pos.suivant && <Suite vers={pos.suivant.id} libelle={pos.suivant.libelle} />}
    </section>
  );
}

function Indicateur({ valeur, libelle, ton = "info" }: { valeur: number | null; libelle: string; ton?: Ton }) {
  return (
    <div className={`indicateur ${ton}`}>
      <span className="indicateur-valeur">
        {valeur === null ? "–" : <Compteur valeur={valeur} />}
      </span>
      <span className="indicateur-libelle">{libelle}</span>
    </div>
  );
}

function Indicateurs({ children }: { children: ReactNode }) {
  return (
    <Reveal>
      <div className="indicateurs">{children}</div>
    </Reveal>
  );
}

/** Une grande « affiche » : bandeau en couleur avec vagues, puis le contenu. */
function Panneau({
  titre,
  sur,
  nombre,
  variante = 1,
  delai = 0,
  graphe = false,
  children,
}: {
  titre: string;
  sur: string;
  nombre?: number;
  variante?: 1 | 2 | 3;
  delai?: number;
  graphe?: boolean;
  children: ReactNode;
}) {
  return (
    <Reveal delai={delai} className="affiche-cellule">
      <article className={`affiche affiche-v${variante} ${graphe ? "affiche-graphe" : ""}`}>
        <header className="affiche-tete">
          <div className="hero-orbes" aria-hidden="true">
            <span />
            <span />
          </div>
          <p className="affiche-sur">{sur}</p>
          <h3 className="affiche-titre">{titre}</h3>
          {nombre !== undefined && (
            <span className="affiche-nombre" aria-hidden="true">
              {nombre}
            </span>
          )}
          <Vagues basses />
        </header>
        <div className={`affiche-corps ${graphe ? "graphe-corps" : ""}`}>{children}</div>
      </article>
    </Reveal>
  );
}

function Panneaux({ children, classe = "" }: { children: ReactNode; classe?: string }) {
  return <div className={`affiches ${classe}`}>{children}</div>;
}

function BarreSimple({ part, ton }: { part: number; ton?: "alerte" }) {
  const style = { "--pct": String(Math.max(0, Math.min(1, part))) } as CSSProperties;
  return (
    <span className="barre" aria-hidden="true">
      <span className={`barre-remplissage ${ton ?? ""}`} style={style} />
    </span>
  );
}

function SectionJuridique({ d, pos }: { d: Juridique; pos: PosePage }) {
  const totalStatuts = d.par_statut.reduce((somme, l) => somme + l.nombre, 0);
  return (
    <PageTableau id="juridique" titre="Tableau de bord juridique" pos={pos}>
      <Indicateurs>
        <Indicateur valeur={d.total} libelle="Textes juridiques" ton="info" />
        <Indicateur valeur={d.en_vigueur} libelle="En vigueur" ton="ok" />
        <Indicateur valeur={d.abroges} libelle="Abrogés" ton="alerte" />
        <Indicateur valeur={d.a_verifier} libelle="À vérifier" ton="attention" />
        <Indicateur valeur={d.en_attente_validation} libelle="En attente de validation" ton="info" />
      </Indicateurs>
      <Panneaux classe="affiches-j">
        <Panneau titre="Répartition par statut" sur="Corpus juridique" nombre={totalStatuts} variante={1} graphe>
          <GrapheCamembert donnees={d.par_statut} unite="texte" titre="Répartition des textes juridiques par statut" />
        </Panneau>
      </Panneaux>
    </PageTableau>
  );
}

function SectionGed({ d, pos }: { d: Ged; pos: PosePage }) {
  return (
    <PageTableau id="ged" titre="Tableau de bord GED" pos={pos}>
      <Indicateurs>
        <Indicateur valeur={d.documents} libelle="Documents accessibles" ton="info" />
        <Indicateur valeur={d.dossiers} libelle="Dossiers actifs" ton="info" />
        <Indicateur
          valeur={d.echeances}
          libelle="Échéances sous 90 jours"
          ton={d.echeances > 0 ? "attention" : "ok"}
        />
      </Indicateurs>
      <Panneaux classe="affiches-g">
        <Panneau titre="Vue d'ensemble" sur="Gestion documentaire" nombre={d.documents} variante={1} graphe>
          <GrapheCamembert
            donnees={[
              { libelle: "Documents accessibles", nombre: d.documents, unite: "document" },
              { libelle: "Dossiers actifs", nombre: d.dossiers, unite: "dossier" },
              { libelle: "Échéances sous 90 jours", nombre: d.echeances, unite: "échéance" },
            ]}
            unite="élément"
            titre="Vue d'ensemble de la GED : documents, dossiers et échéances"
            afficherPart={false}
          />
        </Panneau>
      </Panneaux>
    </PageTableau>
  );
}

function SectionTechnique({ d, pos }: { d: Technique; pos: PosePage }) {
  const echecs = d.indexation.echec + d.ocr.echec;
  const files: [string, FileTraitement][] = [
    ["Indexation", d.indexation],
    ["OCR", d.ocr],
  ];
  const utilise = d.disque && d.disque.total > 0 ? (d.disque.total - d.disque.libre) / d.disque.total : null;
  const baseOk = d.base_de_donnees === "ok";
  return (
    <PageTableau id="technique" titre="Tableau de bord technique" pos={pos}>
      <Indicateurs>
        <Indicateur valeur={d.indexation.en_attente} libelle="Indexations en attente" ton="info" />
        <Indicateur valeur={d.ocr.en_attente} libelle="OCR en attente" ton="info" />
        <Indicateur valeur={echecs} libelle="Traitements en échec" ton={echecs > 0 ? "alerte" : "ok"} />
      </Indicateurs>
      <Panneaux>
        <Panneau titre="Files de traitement" sur="Traitements" variante={1}>
          <table>
            <caption className="sr-seul">État des files de traitement</caption>
            <thead>
              <tr>
                <th scope="col">Traitement</th>
                <th scope="col">En attente</th>
                <th scope="col">En cours</th>
                <th scope="col">En échec</th>
              </tr>
            </thead>
            <tbody>
              {files.map(([nom, f]) => (
                <tr key={nom}>
                  <th scope="row">{nom}</th>
                  <td>{f.en_attente}</td>
                  <td>{f.en_cours}</td>
                  <td>{f.echec}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Panneau>
        <Panneau titre="Services et stockage" sur="Système" variante={2} delai={140}>
          <p>
            <span className={`badge badge-${baseOk ? "ok" : "alerte"}`}>
              <span className="point" aria-hidden="true" />
              Base de données : {baseOk ? "opérationnelle" : "indisponible"}
            </span>
          </p>
          {d.disque && utilise !== null ? (
            <>
              <p className="barre-texte">
                <span>Espace documentaire utilisé</span>
                <strong>{Math.round(utilise * 100)} %</strong>
              </p>
              <BarreSimple part={utilise} ton={utilise > 0.85 ? "alerte" : undefined} />
              <p className="date-ligne">
                {tailleGrande(d.disque.libre)} libres sur {tailleGrande(d.disque.total)}
              </p>
            </>
          ) : (
            <p className="vide-petit">Espace disque non disponible.</p>
          )}
        </Panneau>
      </Panneaux>
    </PageTableau>
  );
}

export default function TableauDeBordPage() {
  useTitre("Tableau de bord");
  // JDOC_ACTUALISATION_TABLEAU_V1
  const [revisionTableau, setRevisionTableau] = useState(0);

  const actualiserTableau = () => {
    setRevisionTableau((n) => n + 1);
  };

  const { donnees, erreur, chargement } = useDonnees(
    (s) => api.tableau(s),
    `tableau-${revisionTableau}`,
  );

  // Active l'accrochage au défilement (une page à la fois) uniquement sur cette page.
  useEffect(() => {
    document.documentElement.classList.add("pages-tableau");
    return () => document.documentElement.classList.remove("pages-tableau");
  }, []);

  // Garder les indicateurs existants affichés pendant une actualisation.
  if (chargement && !donnees) return <ChargementCartes n={3} />;

  if (erreur || !donnees) {
    return (
      <>
        <div className="tableau-commandes">
          <button
            type="button"
            className="bouton bouton-secondaire"
            onClick={actualiserTableau}
            disabled={chargement}
          >
            Actualiser
          </button>
        </div>
        <Erreur texte={erreur ?? "Tableau de bord indisponible."} />
      </>
    );
  }

  const { juridique, ged, technique } = donnees.sections;

  const pages: InfoPage[] = [];
  if (juridique) pages.push({ id: "juridique", court: "Juridique", libelle: "Tableau de bord juridique" });
  if (ged) pages.push({ id: "ged", court: "GED", libelle: "Tableau de bord GED" });
  if (technique) pages.push({ id: "technique", court: "Technique", libelle: "Tableau de bord technique" });

  const pose = (id: string): PosePage => {
    const indice = pages.findIndex((p) => p.id === id);
    return { numero: indice + 1, total: pages.length, suivant: pages[indice + 1] };
  };

  return (
    <>
      <div className="tableau-commandes" aria-busy={chargement}>
        <button
          type="button"
          className="bouton bouton-secondaire"
          onClick={actualiserTableau}
          disabled={chargement}
          aria-label="Actualiser les indicateurs du tableau de bord"
        >
          {chargement ? "Actualisation…" : "Actualiser"}
        </button>

        {chargement && (
          <span role="status" aria-live="polite">
            Mise à jour des indicateurs…
          </span>
        )}
      </div>

      {pages.length === 0 && <p className="vide">Aucun indicateur n'est disponible pour votre profil.</p>}
      {juridique && <SectionJuridique d={juridique} pos={pose("juridique")} />}
      {ged && <SectionGed d={ged} pos={pose("ged")} />}
      {technique && <SectionTechnique d={technique} pos={pose("technique")} />}
      {pages.length > 1 && <NavPages pages={pages} />}
    </>
  );
}
