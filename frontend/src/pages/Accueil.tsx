import { FormEvent, useState } from "react";
import type { ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Compteur, Reveal, useExemples } from "../anim";
import { api, useDonnees, useTitre } from "../api";
import { Carte, ChargementCartes, Erreur, Vagues } from "../composants";
import type { Categorie } from "../types";

const EXEMPLES = [
  "Décret relatif au port",
  "Convention portuaire",
  "Arrêté n° 2026-041",
  "Règlement de sûreté",
  "Circulaire sur le pilotage",
];

function compterNoeuds(noeuds: Categorie[]): number {
  return noeuds.reduce((somme, c) => somme + 1 + compterNoeuds(c.enfants), 0);
}

function Icone({ children }: { children: ReactNode }) {
  return (
    <span className="icone">
      <svg viewBox="0 0 24 24" aria-hidden="true">
        {children}
      </svg>
    </span>
  );
}

const ATOUTS: { titre: string; texte: string; icone: ReactNode }[] = [
  {
    titre: "Source officielle",
    texte:
      "Chaque texte est rattaché à une source identifiable : référence de publication, autorité émettrice, journal officiel.",
    icone: (
      <>
        <path d="M7 3h7l5 5v13H7z" />
        <path d="M14 3v5h5" />
        <path d="M9.5 14.5l2 2 3.5-4" />
      </>
    ),
  },
  {
    titre: "Validation humaine",
    texte:
      "Le statut d'un texte est validé par le Service juridique. Le système ne décide jamais seul de sa validité.",
    icone: (
      <>
        <path d="M12 3l7 3v5c0 4.5-3 8.2-7 10-4-1.8-7-5.5-7-10V6l7-3z" />
        <path d="M9 12l2 2 4-4" />
      </>
    ),
  },
  {
    titre: "Traçabilité",
    texte:
      "Dates de validation, de dernière vérification et historique des statuts : vous savez toujours d'où vient l'information.",
    icone: (
      <>
        <circle cx="12" cy="12" r="9" />
        <path d="M12 7v5l3 2" />
      </>
    ),
  },
  {
    titre: "Intégrité des fichiers",
    texte:
      "L'original est conservé et son empreinte SHA-256 est contrôlée à chaque téléchargement.",
    icone: (
      <>
        <rect x="5" y="11" width="14" height="10" rx="2" />
        <path d="M8 11V8a4 4 0 0 1 8 0v3" />
      </>
    ),
  },
];

const ETAPES = [
  {
    titre: "Recherchez",
    texte:
      "Saisissez des mots, un numéro, une référence ou une période. La recherche porte aussi sur le texte intégral, y compris les documents numérisés.",
  },
  {
    titre: "Consultez la fiche",
    texte:
      "Statut juridique, dates, autorité, source et date de dernière vérification sont affichés avec le document.",
  },
  {
    titre: "Vérifiez et naviguez",
    texte:
      "Suivez les relations entre les textes (modifie, abroge, complète…) et vérifiez leur évolution.",
  },
  {
    titre: "Téléchargez en confiance",
    texte:
      "L'original est conservé et son empreinte SHA-256 est contrôlée à chaque téléchargement.",
  },
];

function Tuile({ c }: { c: Categorie }) {
  const lien = (cat: Categorie) => `/recherche?categorie=${encodeURIComponent(cat.code)}`;
  return (
    <div className="tuile">
      <Link className="tuile-titre" to={lien(c)}>
        <span>{c.libelle}</span>
        <span className="tuile-nombre">
          {c.nombre}
          <span className="sr-seul"> documents</span>
        </span>
      </Link>
      {c.enfants.length > 0 && (
        <ul>
          {c.enfants.map((e) => (
            <li key={e.code}>
              <Link className="chip" to={lien(e)}><span>{e.libelle}</span><span className="chip-nombre">{e.nombre}<span className="sr-seul"> documents</span></span></Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

// JDOC_ACTUALISATION_ACCUEIL_V1
export default function Accueil() {
  useTitre("Accueil");
  const navigate = useNavigate();
  const exemple = useExemples(EXEMPLES);
  const [valeur, setValeur] = useState("");
  const [revisionAccueil, setRevisionAccueil] = useState(0);
  const [dossierCourant, setDossierCourant] = useState<string | undefined>();
  const [rechercheDossier, setRechercheDossier] = useState("");

  const recents = useDonnees(
    (s) => api.recents(6, s),
    `recents-${revisionAccueil}`,
  );
  const categories = useDonnees(
    (s) => api.categories(s),
    `categories-${revisionAccueil}`,
  );
  const total = useDonnees(
    (s) => api.recherche({ taille: 1 }, s),
    `stat-total-${revisionAccueil}`,
  );
  const vigueur = useDonnees(
    (s) => api.recherche({ statut: "en_vigueur", taille: 1 }, s),
    `stat-vigueur-${revisionAccueil}`,
  );
  const explorateur = useDonnees(
    (s) => api.dossiers(dossierCourant, s),
    `dossiers-${dossierCourant ?? "racine"}-${revisionAccueil}`,
  );

  const chargementAccueil =
    recents.chargement ||
    categories.chargement ||
    total.chargement ||
    vigueur.chargement ||
    explorateur.chargement;

  function actualiserAccueil() {
    setRevisionAccueil((revision) => revision + 1);
  }

  function rechercher(evenement: FormEvent<HTMLFormElement>) {
    evenement.preventDefault();
    const q = valeur.trim();
    navigate(q ? `/recherche?q=${encodeURIComponent(q)}` : "/recherche");
  }

  function rechercherDansDossier(evenement: FormEvent<HTMLFormElement>) {
    evenement.preventDefault();
    const params = new URLSearchParams();
    const q = rechercheDossier.trim();

    if (q) params.set("q", q);
    if (dossierCourant) params.set("dossier", dossierCourant);

    const suffixe = params.toString();
    navigate(suffixe ? `/recherche?${suffixe}` : "/recherche");
  }

  const statistiques = [
    { libelle: "Documents publiés", valeur: total.donnees?.count },
    { libelle: "Textes en vigueur", valeur: vigueur.donnees?.count },
    { libelle: "Catégories", valeur: categories.donnees ? compterNoeuds(categories.donnees) : undefined },
  ];

  return (
    <>
      <section className="hero" aria-labelledby="titre-accueil">
        <div className="hero-orbes" aria-hidden="true">
          <span />
          <span />
          <span />
        </div>
        <div className="conteneur hero-interne">
          <p className="hero-sur monte">Agence Portuaire Maritime et Fluviale · Madagascar</p>
          <h1 id="titre-accueil" className="monte" style={{ animationDelay: "80ms" }}>
            Le référentiel <span className="mot-degrade">fiable</span> des textes juridiques et
            documents de l'APMF
          </h1>
          <p className="hero-texte monte" style={{ animationDelay: "180ms" }}>
            Retrouvez un texte, son statut, sa source et ses relations avec les autres textes, en
            quelques secondes.
          </p>
          <form
            role="search"
            onSubmit={rechercher}
            className="monte"
            style={{ animationDelay: "300ms" }}
          >
            <label htmlFor="q" className="hero-label">
              Rechercher un texte, un numéro, une référence ou un mot
            </label>
            <div className="champ-hero">
              <input
                id="q"
                name="q"
                type="search"
                maxLength={200}
                autoComplete="off"
                value={valeur}
                onChange={(e) => setValeur(e.target.value)}
              />
              {!valeur && (
                <span className="exemple" key={exemple} aria-hidden="true">
                  {exemple}
                </span>
              )}
              <button type="submit" className="bouton-hero">
                Rechercher
                <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
                  <path
                    d="M5 12h14M13 6l6 6-6 6"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="2.2"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                  />
                </svg>
              </button>
            </div>
          </form>
          <p className="hero-liens monte" style={{ animationDelay: "420ms" }}>
            <span>Accès rapide :</span>
            <Link className="puce" to="/recherche?q=d%C3%A9cret">
              Décrets
            </Link>
            <Link className="puce" to="/recherche?q=arr%C3%AAt%C3%A9">
              Arrêtés
            </Link>
            <Link className="puce" to="/recherche?q=convention">
              Conventions
            </Link>
            <Link className="puce" to="/recherche">
              Recherche avancée
            </Link>
          </p>

        </div>
        <Vagues />
      </section>

      <div className="conteneur contenu-accueil">
        <div className="stats">
          {statistiques.map((s, i) => (
            <Reveal key={s.libelle} delai={i * 120}>
              <div className="stat">
                <span className="stat-valeur">
                  {s.valeur === undefined ? "–" : <Compteur valeur={s.valeur} />}
                </span>
                <span className="stat-libelle">{s.libelle}</span>
              </div>
            </Reveal>
          ))}
        </div>

        <div className="accueil-commandes" aria-busy={chargementAccueil}>
          <button
            type="button"
            className="bouton bouton-secondaire"
            onClick={actualiserAccueil}
            disabled={chargementAccueil}
            aria-label="Actualiser les statistiques et les publications de l'accueil"
          >
            {chargementAccueil ? "Actualisation…" : "Actualiser"}
          </button>
          {chargementAccueil && (
            <span role="status" aria-live="polite">
              Mise à jour de l'accueil…
            </span>
          )}
        </div>

        <section className="section section-publications" aria-labelledby="titre-recents">
          <Reveal>
            <h2 id="titre-recents">Récemment publiés</h2>
          </Reveal>
          {recents.chargement && <ChargementCartes n={3} />}
          {recents.erreur && <Erreur texte={recents.erreur} />}
          {recents.donnees && recents.donnees.length === 0 && (
            <p className="vide">Aucun document publié pour le moment.</p>
          )}
          {recents.donnees && recents.donnees.length > 0 && (
            <div className="grille">
              {recents.donnees.map((r, i) => (
                <Reveal key={r.public_id} delai={Math.min(i, 5) * 90}>
                  <Carte r={r} q="" />
                </Reveal>
              ))}
            </div>
          )}
        </section>

        <div className="navigation-accueil-grille">
          <section className="section" aria-labelledby="titre-categories">
            <Reveal>
              <h2 id="titre-categories">Parcourir par catégorie</h2>
            </Reveal>
            {categories.chargement && <ChargementCartes n={3} />}
            {categories.erreur && <Erreur texte={categories.erreur} />}
            {categories.donnees && categories.donnees.length === 0 && (
              <p className="vide">Aucune catégorie à afficher pour le moment.</p>
            )}
            {categories.donnees && categories.donnees.length > 0 && (
              <div className="tuiles">
                {categories.donnees.map((c, i) => (
                  <Reveal key={c.code} delai={Math.min(i, 5) * 90}>
                    <Tuile c={c} />
                  </Reveal>
                ))}
              </div>
            )}
          </section>

          <section className="section navigation-dossiers-publics" aria-labelledby="titre-dossiers">
            <Reveal>
              <h2 id="titre-dossiers">Parcourir par dossier</h2>
            </Reveal>

            {explorateur.donnees && (
              <nav className="dossiers-fil-ariane" aria-label="Chemin des dossiers">
                <button
                  type="button"
                  onClick={() => setDossierCourant(undefined)}
                  disabled={!dossierCourant}
                >
                  Tous les dossiers
                </button>
                {explorateur.donnees.breadcrumbs.map((d) => (
                  <span key={d.public_id}>
                    <span aria-hidden="true">›</span>
                    <button
                      type="button"
                      onClick={() => setDossierCourant(d.public_id)}
                      aria-current={
                        explorateur.donnees?.dossier_courant?.public_id === d.public_id
                          ? "page"
                          : undefined
                      }
                    >
                      {d.nom}
                    </button>
                  </span>
                ))}
              </nav>
            )}

            <form className="dossiers-publics-recherche" onSubmit={rechercherDansDossier}>
              <label htmlFor="recherche-dossier">
                {dossierCourant
                  ? "Rechercher dans ce dossier et ses sous-dossiers"
                  : "Rechercher dans les publications"}
              </label>
              <div>
                <input
                  id="recherche-dossier"
                  type="search"
                  maxLength={200}
                  value={rechercheDossier}
                  onChange={(e) => setRechercheDossier(e.target.value)}
                  placeholder="Titre, numéro, référence ou mot-clé"
                />
                <button type="submit" className="bouton bouton-secondaire">
                  Rechercher
                </button>
              </div>
            </form>

            {explorateur.chargement && <ChargementCartes n={2} />}
            {explorateur.erreur && <Erreur texte={explorateur.erreur} />}

            {explorateur.donnees && explorateur.donnees.dossiers.length > 0 && (
              <div className="dossiers-publics-grille">
                {explorateur.donnees.dossiers.map((d) => (
                  <button
                    type="button"
                    className="dossier-public-tuile"
                    key={d.public_id}
                    onClick={() => setDossierCourant(d.public_id)}
                    aria-label={`Ouvrir ${d.nom}, ${d.nombre} documents publiés`}
                  >
                    <span className="dossier-public-icone" aria-hidden="true">📁</span>
                    <span className="dossier-public-nom">{d.nom}</span>
                    <span className="dossier-public-nombre">
                      {d.nombre} document{d.nombre > 1 ? "s" : ""}
                    </span>
                  </button>
                ))}
              </div>
            )}

            {explorateur.donnees && explorateur.donnees.documents.length > 0 && (
              <div className="dossiers-publics-documents">
                <h3>
                  {explorateur.donnees.dossier_courant
                    ? "Documents de ce dossier"
                    : "Documents sans dossier"}
                </h3>
                <ul>
                  {explorateur.donnees.documents.map((d) => (
                    <li key={d.public_id}>
                      <Link to={`/documents/${d.public_id}`}>
                        <strong>{d.titre}</strong>
                      </Link>
                      <span>
                        {[d.reference, d.type?.libelle, d.date].filter(Boolean).join(" · ")}
                      </span>
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {!explorateur.chargement &&
              !explorateur.erreur &&
              explorateur.donnees &&
              explorateur.donnees.dossiers.length === 0 &&
              explorateur.donnees.documents.length === 0 && (
                <p className="vide">
                  Aucun document publié dans ce dossier pour le moment.
                </p>
              )}
          </section>
        </div>

        <section className="section" aria-labelledby="titre-atouts">
          <Reveal>
            <h2 id="titre-atouts">Une information juridique en laquelle avoir confiance</h2>
          </Reveal>
          <div className="atouts">
            {ATOUTS.map((a, i) => (
              <Reveal key={a.titre} delai={i * 100}>
                <div className="atout">
                  <Icone>{a.icone}</Icone>
                  <h3>{a.titre}</h3>
                  <p>{a.texte}</p>
                </div>
              </Reveal>
            ))}
          </div>
        </section>

        <section className="section" aria-labelledby="titre-etapes">
          <Reveal>
            <h2 id="titre-etapes">Comment ça marche</h2>
          </Reveal>
          <Reveal>
            <ol className="etapes">
              {ETAPES.map((e) => (
                <li className="etape" key={e.titre}>
                  <h3>{e.titre}</h3>
                  <p>{e.texte}</p>
                </li>
              ))}
            </ol>
          </Reveal>
        </section>
      </div>
    </>
  );
}