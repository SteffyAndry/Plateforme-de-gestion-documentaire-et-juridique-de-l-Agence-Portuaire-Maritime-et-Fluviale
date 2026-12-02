import { useMessagePersistant } from "../../messages";
import { FormEvent, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Reveal } from "../../anim";
import { useDonnees } from "../../api";
import { apiW } from "../../apiWorkflow";
import { ChargementCartes, Erreur } from "../../composants";
import { dateFr } from "../../format";
import type { AutreTexte, RelationLigne } from "../../typesRelations";

function groupes(relations: RelationLigne[]): [string, RelationLigne[]][] {
  const carte = new Map<string, RelationLigne[]>();
  for (const r of relations) {
    carte.set(r.relation, [...(carte.get(r.relation) ?? []), r]);
  }
  return [...carte.entries()];
}

export default function RelationsJuridiques({ id }: { id: string }) {
  const [revision, setRevision] = useState(0);
  const { donnees, erreur, chargement } = useDonnees((s) => apiW.relations(id, s), `${id}-rel-${revision}`);

  const [ouvert, setOuvert] = useState(false);
  const [type, setType] = useState("");
  const [recherche, setRecherche] = useState("");
  const [propositions, setPropositions] = useState<AutreTexte[]>([]);
  const [cible, setCible] = useState<AutreTexte | null>(null);
  const [dateEffet, setDateEffet] = useState("");
  const [precision, setPrecision] = useState("");
  const [erreurForm, setErreurForm] = useState("");
  const [message, setMessage] = useState("");
  const [confirmation, setConfirmation] = useMessagePersistant(
    `jdoc:confirmation:relations:${id}`,
  );
  const [envoi, setEnvoi] = useState(false);
  const [aSupprimer, setASupprimer] = useState<number | null>(null);

  // Propositions de textes à relier (après 300 ms sans frappe).
  useEffect(() => {
    if (!ouvert || cible || recherche.trim().length < 2) {
      setPropositions([]);
      return;
    }
    const controle = new AbortController();
    const minuteur = window.setTimeout(() => {
      apiW
        .textes(recherche.trim(), id, controle.signal)
        .then((r) => setPropositions(r.textes))
        .catch(() => {
          if (!controle.signal.aborted) setPropositions([]);
        });
    }, 300);
    return () => {
      window.clearTimeout(minuteur);
      controle.abort();
    };
  }, [recherche, cible, ouvert, id]);

  function rafraichir() {
    setRevision((n) => n + 1);
  }

  function fermer() {
    setOuvert(false);
    setType("");
    setRecherche("");
    setCible(null);
    setDateEffet("");
    setPrecision("");
    setErreurForm("");
  }

  async function ajouter(evenement: FormEvent<HTMLFormElement>) {
    evenement.preventDefault();
    if (!type) {
      setErreurForm("Choisissez le type de relation.");
      return;
    }
    if (!cible) {
      setErreurForm("Choisissez le texte à relier.");
      return;
    }
    setEnvoi(true);
    setErreurForm("");
    setConfirmation("");
    try {
      await apiW.creerRelation(id, {
        type_relation: type,
        cible: cible.public_id,
        date_effet: dateEffet || null,
        precision: precision.trim(),
      });
      setConfirmation("La relation est enregistrée.");
      fermer();
      rafraichir();
    } catch (e) {
      setErreurForm(e instanceof Error ? e.message : "L'enregistrement a échoué.");
    } finally {
      setEnvoi(false);
    }
  }

  async function valider(relation: number) {
    setMessage("");
    setConfirmation("");
    try {
      await apiW.validerRelation(id, relation);
      setConfirmation("La relation est validée.");
      rafraichir();
    } catch (e) {
      setMessage(e instanceof Error ? e.message : "La validation a échoué.");
    }
  }

  async function supprimer(relation: number) {
    setMessage("");
    setConfirmation("");
    try {
      await apiW.supprimerRelation(id, relation);
      setASupprimer(null);
      setConfirmation("La relation est supprimée.");
      rafraichir();
    } catch (e) {
      setASupprimer(null);
      setMessage(e instanceof Error ? e.message : "La suppression a échoué.");
    }
  }

  if (!donnees) {
    return chargement ? <ChargementCartes n={1} liste /> : <Erreur texte={erreur ?? "Relations indisponibles."} />;
  }
  if (!donnees.existe) {
    return (
      <Reveal>
        <section className="encadre" aria-labelledby="titre-relations-int">
          <h2 id="titre-relations-int">Relations juridiques</h2>
          <p className="vide-petit">Renseignez d'abord la fiche juridique pour pouvoir créer des relations.</p>
        </section>
      </Reveal>
    );
  }

  return (
    <Reveal>
      <section className="encadre" aria-labelledby="titre-relations-int">
        <div className="entete-page">
          <h2 id="titre-relations-int">Relations juridiques</h2>
          {donnees.peut_ajouter && (
            <button type="button" onClick={() => (ouvert ? fermer() : setOuvert(true))} aria-expanded={ouvert}>
              {ouvert ? "Fermer" : "+ Ajouter une relation"}
            </button>
          )}
        </div>

        {confirmation && (
          <p className="succes-ligne" role="status">
            {confirmation}
          </p>
        )}
        {message && (
          <p className="erreur" role="alert">
            {message}
          </p>
        )}

        {ouvert && (
          <form onSubmit={ajouter} className="panneau-action" noValidate>
            <h3>Nouvelle relation</h3>
            {erreurForm && (
              <p className="erreur" role="alert">
                {erreurForm}
              </p>
            )}
            <div className="champ">
              <label htmlFor="type-relation">Ce texte…</label>
              <select id="type-relation" value={type} onChange={(e) => setType(e.target.value)}>
                <option value="">Choisir le type de relation…</option>
                {donnees.types.map((t) => (
                  <option key={t.code} value={t.code}>
                    {t.libelle}
                  </option>
                ))}
              </select>
            </div>

            <div className="champ">
              <label htmlFor="cible-recherche">… le texte suivant</label>
              {cible ? (
                <p className="cible-choisie">
                  <span>
                    <strong>{cible.titre}</strong>
                    <span className="date-ligne">
                      {" "}
                      · {cible.type} n° {cible.numero}
                      {cible.annee ? ` (${cible.annee})` : ""}
                    </span>
                  </span>
                  <button type="button" className="lien" onClick={() => setCible(null)}>
                    Changer
                  </button>
                </p>
              ) : (
                <>
                  <input
                    id="cible-recherche"
                    type="search"
                    autoComplete="off"
                    placeholder="Numéro ou titre du texte (2 caractères minimum)"
                    value={recherche}
                    onChange={(e) => setRecherche(e.target.value)}
                  />
                  {propositions.length > 0 && (
                    <ul className="propositions" aria-label="Textes proposés">
                      {propositions.map((p) => (
                        <li key={p.public_id}>
                          <button
                            type="button"
                            onClick={() => {
                              setCible(p);
                              setRecherche("");
                            }}
                          >
                            <strong>{p.titre}</strong>
                            <span className="date-ligne">
                              {p.type} n° {p.numero}
                              {p.annee ? ` (${p.annee})` : ""}
                            </span>
                          </button>
                        </li>
                      ))}
                    </ul>
                  )}
                  {recherche.trim().length >= 2 && propositions.length === 0 && (
                    <p className="champ-aide">Aucun texte trouvé. Il doit avoir une fiche juridique.</p>
                  )}
                </>
              )}
            </div>

            <div className="grille-depot">
              <div className="champ">
                <label htmlFor="date-effet">Date d'effet</label>
                <input id="date-effet" type="date" value={dateEffet} onChange={(e) => setDateEffet(e.target.value)} />
              </div>
              <div className="champ">
                <label htmlFor="precision">Précision</label>
                <input
                  id="precision"
                  maxLength={2000}
                  value={precision}
                  onChange={(e) => setPrecision(e.target.value)}
                  placeholder="Articles concernés, portée…"
                />
              </div>
            </div>
            <p className="champ-aide">
              Une relation n'est visible du public qu'après validation par le responsable du Service juridique. Elle ne
              modifie pas le statut des textes.
            </p>
            <div className="actions actions-gauche">
              <button type="submit" disabled={envoi}>
                {envoi && <span className="chargeur" aria-hidden="true" />}
                {envoi ? "Enregistrement…" : "Enregistrer la relation"}
              </button>
              <button type="button" className="bouton bouton-secondaire" onClick={fermer} disabled={envoi}>
                Annuler
              </button>
            </div>
          </form>
        )}

        {donnees.relations.length === 0 ? (
          <p className="vide-petit">Aucune relation pour ce texte.</p>
        ) : (
          groupes(donnees.relations).map(([libelle, lignes]) => (
            <div key={libelle} className="groupe-relations">
              <h3 className="relation">{libelle}</h3>
              <ul className="relations-liste">
                {lignes.map((r) => (
                  <li key={r.id} className="relation-ligne">
                    <div>
                      <Link to={`/interne/documents/${r.autre.public_id}`} className="titre-ligne">
                        {r.autre.titre}
                      </Link>
                      <span className="date-ligne">
                        {" "}
                        · {r.autre.type} n° {r.autre.numero}
                        {r.autre.annee ? ` (${r.autre.annee})` : ""}
                      </span>
                      <p className="meta">
                        <span className={`badge badge-${r.validee ? "ok" : "attention"}`}>
                          <span className="point" aria-hidden="true" />
                          {r.validee ? "Validée" : "En attente de validation"}
                        </span>
                        {r.date_effet && <span>effet le {dateFr(r.date_effet)}</span>}
                        {r.cree_par && <span>créée par {r.cree_par}</span>}
                        {r.validee && r.valide_par && <span>validée par {r.valide_par}</span>}
                      </p>
                      {r.precision && <p className="commentaire-historique">{r.precision}</p>}
                      {r.effet_sur_statut && (
                        <p className="champ-aide">
                          Ce type de relation peut avoir une incidence sur le statut du texte concerné : à examiner par le
                          Service juridique.
                        </p>
                      )}
                    </div>
                    <div className="relation-actions">
                      {r.peut_valider && (
                        <button type="button" onClick={() => void valider(r.id)}>
                          Valider
                        </button>
                      )}
                      {r.peut_supprimer &&
                        (aSupprimer === r.id ? (
                          <>
                            <button type="button" className="bouton-danger" onClick={() => void supprimer(r.id)}>
                              Confirmer la suppression
                            </button>
                            <button type="button" className="bouton bouton-secondaire" onClick={() => setASupprimer(null)}>
                              Annuler
                            </button>
                          </>
                        ) : (
                          <button type="button" className="bouton bouton-secondaire" onClick={() => setASupprimer(r.id)}>
                            Supprimer
                          </button>
                        ))}
                    </div>
                  </li>
                ))}
              </ul>
            </div>
          ))
        )}
      </section>
    </Reveal>
  );
}