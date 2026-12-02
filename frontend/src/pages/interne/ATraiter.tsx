import { Link } from "react-router-dom";
import { Reveal } from "../../anim";
import { useDonnees, useTitre } from "../../api";
import { apiW } from "../../apiWorkflow";
import { ChargementCartes, Erreur } from "../../composants";
import { dateFr } from "../../format";

export default function ATraiter() {
  useTitre("À traiter");
  const { donnees, erreur, chargement } = useDonnees((s) => apiW.aTraiter(s), "a-traiter");

  if (chargement) return <ChargementCartes n={3} />;
  if (erreur || !donnees) return <Erreur texte={erreur ?? "File indisponible."} />;
  if (donnees.groupes.length === 0) {
    return (
      <>
        <h2>À traiter</h2>
        <p className="vide">Aucun document n'attend actuellement une action de votre part.</p>
      </>
    );
  }

  return (
    <>
      <h2>À traiter</h2>
      <p className="compte-resultats">
        Les documents sont classés par étape du circuit de validation. Les groupes marqués « À votre attention » attendent une action de votre part.
      </p>
      <div className="groupes-traiter">
        {donnees.groupes.map((g, i) => (
          <Reveal key={g.code} delai={Math.min(i, 5) * 80}>
            <section className={`panneau groupe ${g.pour_moi && g.elements.length > 0 ? "attention" : ""}`}>
              <h3>
                {g.titre} <span className="tuile-nombre">{g.elements.length}</span>
                {g.pour_moi && g.elements.length > 0 && <span className="badge badge-attention"> à votre attention</span>}
              </h3>
              {g.elements.length === 0 ? (
                <p className="vide-petit">Rien à traiter ici.</p>
              ) : (
                <ul className="liste-simple">
                  {g.elements.map((e) => (
                    <li key={e.public_id}>
                      <span>
                        <Link className="titre-ligne" to={`/interne/documents/${e.public_id}`}>
                          {e.titre}
                        </Link>
                        <span className="date-ligne">
                          {e.numero ? ` · n° ${e.numero}` : ""}
                          {e.statut ? ` · ${e.statut}` : ""}
                        </span>
                      </span>
                      <span className="date-ligne">{dateFr(e.date)}</span>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </Reveal>
        ))}
      </div>
    </>
  );
}