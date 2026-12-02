import { FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Reveal } from "../anim";
import { api, useDonnees, useTitre } from "../api";
import { Bandeau, Carte, ChargementCartes, Erreur } from "../composants";
import PaginationNumerotee from "../PaginationNumerotee";

const TAILLE_PAGE = 20;
const CRITERES = ["q", "numero", "annee", "date_debut", "date_fin", "tri", "categorie", "dossier"] as const;

export default function Recherche() {
  useTitre("Recherche");
  const [params, setParams] = useSearchParams();
  const page = Math.max(1, Number(params.get("page")) || 1);
  const q = params.get("q") ?? "";
  const categorie = params.get("categorie") ?? "";
  const dossier = params.get("dossier") ?? "";

  const requete: Record<string, string> = {};
  for (const cle of CRITERES) {
    const valeur = params.get(cle);
    if (valeur) requete[cle] = valeur;
  }
  if (page > 1) requete.page = String(page);

  const resultats = useDonnees((s) => api.recherche(requete, s), params.toString());

  function soumettre(evenement: FormEvent<HTMLFormElement>) {
    evenement.preventDefault();
    const suivant = new URLSearchParams();
    for (const [cle, valeur] of new FormData(evenement.currentTarget).entries()) {
      if (typeof valeur === "string" && valeur.trim()) suivant.set(cle, valeur.trim());
    }
    if (categorie) suivant.set("categorie", categorie);
    if (dossier) suivant.set("dossier", dossier);
    setParams(suivant);
  }

  function allerA(numero: number) {
    const suivant = new URLSearchParams(params);
    if (numero > 1) suivant.set("page", String(numero));
    else suivant.delete("page");
    setParams(suivant);
    window.scrollTo({ top: 0 });
  }

  function retirerCategorie() {
    const suivant = new URLSearchParams(params);
    suivant.delete("categorie");
    suivant.delete("page");
    setParams(suivant);
  }

  function retirerDossier() {
    const suivant = new URLSearchParams(params);
    suivant.delete("dossier");
    suivant.delete("page");
    setParams(suivant);
  }

  const total = resultats.donnees?.count ?? 0;
  const pages = Math.max(1, Math.ceil(total / TAILLE_PAGE));
  const avance = Boolean(
    params.get("numero") || params.get("annee") || params.get("date_debut") || params.get("date_fin"),
  );

  return (
    <>
      <Bandeau
        titre="Recherche"
        sousTitre="Dans les titres, les références, les métadonnées et le texte intégral des documents publiés."
      />
      <div className="conteneur contenu">
        <form role="search" onSubmit={soumettre} key={params.toString()} className="formulaire">
          <div className="champ">
            <label htmlFor="q">Mots, expression, référence ou numéro</label>
            <input id="q" name="q" type="search" maxLength={200} defaultValue={q} autoComplete="off" />
          </div>
          <details open={avance}>
            <summary>Critères avancés</summary>
            <div className="grille-champs">
              <div className="champ">
                <label htmlFor="numero">Numéro du texte</label>
                <input id="numero" name="numero" maxLength={100} defaultValue={params.get("numero") ?? ""} />
              </div>
              <div className="champ">
                <label htmlFor="annee">Année</label>
                <input
                  id="annee"
                  name="annee"
                  type="number"
                  min={1800}
                  max={2200}
                  defaultValue={params.get("annee") ?? ""}
                />
              </div>
              <div className="champ">
                <label htmlFor="date_debut">Du</label>
                <input id="date_debut" name="date_debut" type="date" defaultValue={params.get("date_debut") ?? ""} />
              </div>
              <div className="champ">
                <label htmlFor="date_fin">Au</label>
                <input id="date_fin" name="date_fin" type="date" defaultValue={params.get("date_fin") ?? ""} />
              </div>
            </div>
          </details>
          <div className="ligne-formulaire">
            <div className="champ champ-court">
              <label htmlFor="tri">Trier par</label>
              <select id="tri" name="tri" defaultValue={params.get("tri") ?? ""}>
                <option value="">Pertinence ou date</option>
                <option value="date">Date (récent d'abord)</option>
                <option value="titre">Titre (A à Z)</option>
              </select>
            </div>
            <button type="submit">Rechercher</button>
          </div>
        </form>

        {categorie && (
          <p className="filtre-actif">
            Catégorie : <strong>{categorie}</strong>{" "}
            <button type="button" className="lien" onClick={retirerCategorie}>
              Retirer ce filtre
            </button>
          </p>
        )}

        {dossier && (
          <p className="filtre-actif">
            Recherche limitée à ce dossier et à ses sous-dossiers.{" "}
            <button type="button" className="lien" onClick={retirerDossier}>
              Retirer le filtre du dossier
            </button>
          </p>
        )}

        <section aria-labelledby="titre-resultats">
          <h2 id="titre-resultats">Résultats</h2>
          <div aria-live="polite">
            {resultats.donnees && (
              <p className="compte-resultats">
                {total === 0
                  ? "Aucun résultat. Essayez d'autres mots ou retirez des critères."
                  : `${total} résultat${total > 1 ? "s" : ""} · page ${page} sur ${pages}`}
              </p>
            )}
          </div>
          {resultats.chargement && <ChargementCartes n={4} liste />}
          {resultats.erreur && <Erreur texte={resultats.erreur} />}
          {resultats.donnees && total > 0 && (
            <ol className="resultats">
              {resultats.donnees.results.map((r, i) => (
                <li key={r.public_id}>
                  <Reveal delai={Math.min(i, 6) * 60}>
                    <Carte r={r} q={q} />
                  </Reveal>
                </li>
              ))}
            </ol>
          )}
          {resultats.donnees && <PaginationNumerotee page={page} pages={pages} onAller={allerA} />}
        </section>
        <p>
          <Link to="/">Retour à l'accueil</Link>
        </p>
      </div>
    </>
  );
}