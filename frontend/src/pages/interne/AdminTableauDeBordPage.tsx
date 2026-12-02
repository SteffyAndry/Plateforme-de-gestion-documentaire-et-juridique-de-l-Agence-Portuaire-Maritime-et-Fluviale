import { useState } from "react";
import { Compteur, Reveal } from "../../anim";
import { api, useDonnees, useTitre } from "../../api";
import { ChargementCartes, Erreur, Vagues } from "../../composants";
import { tailleGrande } from "../../format";
import GrapheCourbe from "../../GrapheCourbe";
import type { FileTraitement, Juridique, Technique } from "../../typesInterne";

interface PartieDonut {
  code: string;
  libelle: string;
  nombre: number;
  couleur: string;
  detail?: string;
}

const formatNombre = (valeur: number) =>
  new Intl.NumberFormat("fr-FR").format(valeur);

/** Graphique circulaire SVG : les valeurs proviennent directement des statistiques du backend. */
function DonutCirculaire({
  titre,
  parties,
  centre,
  grand = false,
  sousCentre = "éléments",
}: {
  titre: string;
  parties: PartieDonut[];
  centre?: string;
  sousCentre?: string;
  grand?: boolean;
}) {
  const total = parties.reduce(
    (somme, partie) => somme + Math.max(0, partie.nombre),
    0,
  );

  let progression = 0;

  const segments = parties.map((partie) => {
    const proportion =
      total > 0 ? Math.max(0, partie.nombre) / total : 0;
    const segment = {
      ...partie,
      proportion,
      depart: progression,
    };
    progression += proportion;
    return segment;
  });

  const description = parties
    .map((partie) => `${partie.libelle} : ${formatNombre(partie.nombre)}`)
    .join(", ");

  return (
    <article className={grand ? "admin-donut-carte admin-donut-carte-grand" : "admin-donut-carte"}>
      <div className="admin-donut-schema">
        <svg
          viewBox="0 0 112 112"
          role="img"
          aria-label={`${titre}. ${description}`}
        >
          <circle
            className="admin-donut-piste"
            cx="56"
            cy="56"
            r="42"
          />
          {segments.map((segment, index) =>
            segment.proportion > 0 ? (
              <circle
                key={segment.code}
                className="admin-donut-segment"
                cx="56"
                cy="56"
                r="42"
                pathLength="100"
                stroke={segment.couleur}
                strokeDasharray={`${segment.proportion * 100} ${100 - segment.proportion * 100}`}
                strokeDashoffset={-segment.depart * 100}
                style={{
                  "--segment-dash": String(segment.proportion * 100),
                  "--segment-offset": String(-segment.depart * 100),
                  "--segment-delay": `${index * 140}ms`,
                } as React.CSSProperties}
                transform="rotate(-90 56 56)"
              />
            ) : null,
          )}
        </svg>

        <div className="admin-donut-centre" aria-hidden="true">
          <strong>{centre ?? formatNombre(total)}</strong>
          <span>{sousCentre}</span>
        </div>
      </div>

      <div className="admin-donut-legende">
        <h4>{titre}</h4>
        <ul>
          {segments.map((partie) => (
            <li key={partie.code}>
              <span
                className="admin-donut-puce"
                style={{ "--couleur": partie.couleur } as React.CSSProperties}
                aria-hidden="true"
              />
              <span>
                {partie.libelle}
                {partie.detail && (
                  <span className="admin-donut-detail">{partie.detail}</span>
                )}
              </span>
              <strong>{formatNombre(partie.nombre)}</strong>
            </li>
          ))}
        </ul>
        {total === 0 && (
          <p className="admin-donut-detail">Aucune donnée à répartir.</p>
        )}
      </div>
    </article>
  );
}

function CarteAdmin({
  valeur,
  libelle,
  ton = "",
}: {
  valeur: number | null;
  libelle: string;
  ton?: "vert" | "ambre" | "rouge" | "";
}) {
  return (
    <div className={`admin-indicateur ${ton}`}>
      <strong>
        {valeur === null ? "–" : <Compteur valeur={valeur} />}
      </strong>
      <span>{libelle}</span>
    </div>
  );
}

function SectionJuridiqueAdmin({ d }: { d: Juridique }) {
  const totalStatuts = d.par_statut.reduce(
    (somme, ligne) => somme + ligne.nombre,
    0,
  );

  return (
    <Reveal>
      <section
        className="admin-tableau-section"
        aria-labelledby="admin-juridique-titre"
      >
        <header>
          <p className="admin-tableau-surtitre">Administration applicative</p>
          <h3 id="admin-juridique-titre">Suivi du corpus juridique</h3>
          <p className="admin-tableau-description">
            Répartition des textes selon leur statut dans le référentiel.
          </p>
        </header>

        <div className="admin-indicateurs">
          <CarteAdmin valeur={d.total} libelle="Textes juridiques" />
          <CarteAdmin valeur={d.en_vigueur} libelle="En vigueur" ton="vert" />
          <CarteAdmin valeur={d.abroges} libelle="Abrogés" ton="rouge" />
          <CarteAdmin valeur={d.a_verifier} libelle="À vérifier" ton="ambre" />
          <CarteAdmin
            valeur={d.en_attente_validation}
            libelle="En attente de validation"
          />
        </div>

        <div className="affiches affiches-j">
          <Reveal className="affiche-cellule">
            <article className="affiche affiche-v1 affiche-graphe">
              <header className="affiche-tete">
                <div className="hero-orbes" aria-hidden="true">
                  <span />
                  <span />
                </div>
                <p className="affiche-sur">Corpus juridique</p>
                <h3 className="affiche-titre">Répartition par statut</h3>
                <span className="affiche-nombre" aria-hidden="true">
                  {totalStatuts}
                </span>
                <Vagues basses />
              </header>
              <div className="affiche-corps graphe-corps">
                <GrapheCourbe
                  donnees={d.par_statut}
                  unite="texte"
                  titre="Répartition des textes juridiques par statut"
                />
              </div>
            </article>
          </Reveal>
        </div>
      </section>
    </Reveal>
  );
}

function partiesTraitement(fichier: FileTraitement): PartieDonut[] {
  return [
    {
      code: "attente",
      libelle: "En attente",
      nombre: fichier.en_attente,
      couleur: "#1d6fb8",
    },
    {
      code: "cours",
      libelle: "En cours",
      nombre: fichier.en_cours,
      couleur: "#d97706",
    },
    {
      code: "echec",
      libelle: "En échec",
      nombre: fichier.echec,
      couleur: "#dc2626",
    },
  ];
}

function SectionTechniqueAdmin({ d }: { d: Technique }) {
  const enAttente = d.indexation.en_attente + d.ocr.en_attente;
  const enCours = d.indexation.en_cours + d.ocr.en_cours;
  const echecs = d.indexation.echec + d.ocr.echec;

  const disqueTotal = d.disque?.total ?? 0;
  const disqueLibre =
    d.disque && disqueTotal > 0
      ? Math.min(disqueTotal, Math.max(0, d.disque.libre))
      : 0;
  const disqueUtilise = Math.max(0, disqueTotal - disqueLibre);
  const pourcentageUtilise =
    disqueTotal > 0
      ? Math.round((disqueUtilise / disqueTotal) * 100)
      : null;

  const baseOk = d.base_de_donnees === "ok";

  const stockage: PartieDonut[] = [
    {
      code: "utilise",
      libelle: "Espace utilisé",
      nombre: disqueUtilise,
      couleur: "#1d6fb8",
      detail: tailleGrande(disqueUtilise),
    },
    {
      code: "libre",
      libelle: "Espace libre",
      nombre: disqueLibre,
      couleur: "#16a34a",
      detail: tailleGrande(disqueLibre),
    },
  ];

  return (
    <Reveal>
      <section
        className="admin-tableau-section"
        aria-labelledby="admin-technique-titre"
      >
        <header>
          <p className="admin-tableau-surtitre">Administration système</p>
          <h3 id="admin-technique-titre">Suivi technique de la plateforme</h3>
          <p className="admin-tableau-description">
            État des files d'indexation, de reconnaissance OCR et du stockage documentaire.
          </p>
        </header>

        <div className="admin-indicateurs">
          <CarteAdmin valeur={enAttente} libelle="Traitements en attente" />
          <CarteAdmin valeur={enCours} libelle="Traitements en cours" />
          <CarteAdmin
            valeur={echecs}
            libelle="Traitements en échec"
            ton={echecs > 0 ? "rouge" : "vert"}
          />
        </div>

        <div className="admin-graphiques">
          <DonutCirculaire
            titre="File d'indexation"
            parties={partiesTraitement(d.indexation)}
            sousCentre="tâches"
          />
          <DonutCirculaire
            titre="File OCR"
            parties={partiesTraitement(d.ocr)}
            sousCentre="tâches"
          />

          {pourcentageUtilise !== null ? (
            <DonutCirculaire
              titre="Espace documentaire"
              parties={stockage}
              centre={`${pourcentageUtilise} %`}
              sousCentre="utilisé"
            />
          ) : (
            <article className="admin-donut-carte">
              <p className="admin-tableau-vide">
                Informations sur l'espace disque indisponibles.
              </p>
            </article>
          )}
        </div>

        <p className={`admin-etat-base ${baseOk ? "ok" : ""}`} role="status">
          Base de données : {baseOk ? "opérationnelle" : "indisponible"}
        </p>
      </section>
    </Reveal>
  );
}

export default function AdminTableauDeBordPage() {
  useTitre("Tableau de bord administrateur");

  const [revision, setRevision] = useState(0);

  const tableau = useDonnees(
    (signal) => api.tableau(signal),
    `tableau-admin-${revision}`,
  );

  function actualiser() {
    setRevision((valeur) => valeur + 1);
  }

  if (tableau.chargement && !tableau.donnees) {
    return <ChargementCartes n={4} />;
  }

  if (tableau.erreur || !tableau.donnees) {
    return (
      <>
        <div className="admin-tableau-entete">
          <div>
            <p className="admin-tableau-surtitre">Espace administration</p>
            <h2>Tableau de bord administrateur</h2>
          </div>
          <button
            type="button"
            className="bouton bouton-secondaire"
            onClick={actualiser}
            disabled={tableau.chargement}
          >
            Actualiser
          </button>
        </div>
        <Erreur texte={tableau.erreur ?? "Tableau de bord indisponible."} />
      </>
    );
  }

  const { juridique, technique } = tableau.donnees.sections;

  return (
    <div className="admin-tableau">
      <header className="admin-tableau-entete">
        <div>
          <p className="admin-tableau-surtitre">Espace administration</p>
          <h2>Tableau de bord administrateur</h2>
          <p className="admin-tableau-intro">
            Vue de suivi des activités et des ressources selon vos habilitations.
          </p>
        </div>

        <button
          type="button"
          className="bouton bouton-secondaire"
          onClick={actualiser}
          disabled={tableau.chargement}
        >
          {tableau.chargement ? "Actualisation…" : "Actualiser"}
        </button>
      </header>

      {tableau.chargement && (
        <p role="status" aria-live="polite" className="date-ligne">
          Mise à jour des indicateurs…
        </p>
      )}

      {juridique && <SectionJuridiqueAdmin d={juridique} />}
      {technique && <SectionTechniqueAdmin d={technique} />}

      {!juridique && !technique && (
        <p className="admin-tableau-vide">
          Aucun indicateur administrateur n'est disponible pour vos habilitations.
        </p>
      )}
    </div>
  );
}
