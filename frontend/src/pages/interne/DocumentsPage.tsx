import { FormEvent, useEffect, useState } from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { Reveal } from "../../anim";
import { useDonnees, useTitre } from "../../api";
import { apiDocuments } from "../../apiDocuments";
import { ChargementCartes, Erreur } from "../../composants";
import { CarteInterne } from "../../composantsInternes";
import PaginationNumerotee from "../../PaginationNumerotee";
import { useAuth } from "../../auth";

const TAILLE_PAGE = 20;
const CRITERES = ["q", "type_document", "niveau", "service", "tri"] as const;

export default function DocumentsPage() {
  useTitre("Documents");
  const { utilisateur } = useAuth();
  const peutGererDossiers =
    utilisateur?.roles.some((role) =>
      ["ROLE_AGENT_APMF", "ROLE_AGENT_JURIDIQUE", "ROLE_RESPONSABLE_JURIDIQUE"].includes(role),
    ) ?? false;
  const [params, setParams] = useSearchParams();
  const location = useLocation();
  const navigate = useNavigate();
  const [messageSucces, setMessageSucces] = useState("");

  useEffect(() => {
    const etat = location.state as { message?: unknown } | null;

    if (typeof etat?.message === "string") {
      setMessageSucces(etat.message);

      navigate(`${location.pathname}${location.search}`, {
        replace: true,
        state: null,
      });
    }
  }, [location.key, location.pathname, location.search, location.state, navigate]);
  const page = Math.max(1, Number(params.get("page")) || 1);
  const q = params.get("q") ?? "";
  const options = useDonnees((s) => apiDocuments.options(s), "options-liste");
  const o = options.donnees;

  const requete: Record<string, string> = {};
  for (const cle of CRITERES) {
    const valeur = params.get(cle);
    if (valeur) requete[cle] = valeur;
  }
  if (page > 1) requete.page = String(page);
  const resultats = useDonnees((s) => apiDocuments.recherche(requete, s), params.toString());

  function soumettre(evenement: FormEvent<HTMLFormElement>) {
    evenement.preventDefault();
    const suivant = new URLSearchParams();
    for (const [cle, valeur] of new FormData(evenement.currentTarget).entries()) {
      if (typeof valeur === "string" && valeur.trim()) suivant.set(cle, valeur.trim());
    }
    setParams(suivant);
  }

  function allerA(numero: number) {
    const suivant = new URLSearchParams(params);
    if (numero > 1) suivant.set("page", String(numero));
    else suivant.delete("page");
    setParams(suivant);
    window.scrollTo({ top: 0 });
  }

  const total = resultats.donnees?.count ?? 0;
  const pages = Math.max(1, Math.ceil(total / TAILLE_PAGE));

  return (
    <>
      <div className="page-interne-entete">
        <h2>Documents</h2>
        <div className="actions-documents">
          {o?.peut_deposer && (
            <Link className="bouton" to="/interne/documents/deposer">
              Déposer un document
            </Link>
          )}
          {peutGererDossiers && (
            <Link className="bouton bouton-secondaire" to="/interne/dossiers">
              Gestion des dossiers
            </Link>
          )}
        </div>
      </div>

      {messageSucces && (
        <p className="succes-ligne" role="status">{messageSucces}</p>
      )}

      <form role="search" onSubmit={soumettre} key={params.toString()} className="filtres">
        <div className="champ">
          <label htmlFor="q">Rechercher</label>
          <input id="q" name="q" type="search" maxLength={200} defaultValue={q} autoComplete="off" />
        </div>
        <div className="champ">
          <label htmlFor="type_document">Type</label>
          <select id="type_document" name="type_document" defaultValue={params.get("type_document") ?? ""}>
            <option value="">Tous les types</option>
            {o?.types_document.map((t) => (
              <option key={t.code} value={t.code}>
                {t.libelle}
              </option>
            ))}
          </select>
        </div>
        <div className="champ">
          <label htmlFor="niveau">Confidentialité</label>
          <select id="niveau" name="niveau" defaultValue={params.get("niveau") ?? ""}>
            <option value="">Tous les niveaux</option>
            {o?.niveaux.map((n) => (
              <option key={n.code} value={n.code}>
                {n.libelle}
              </option>
            ))}
          </select>
        </div>
        {o && o.services.length > 1 && (
          <div className="champ">
            <label htmlFor="service">Service</label>
            <select id="service" name="service" defaultValue={params.get("service") ?? ""}>
              <option value="">Tous les services</option>
              {o.services.map((s) => (
                <option key={s.code} value={s.code}>
                  {s.libelle}
                </option>
              ))}
            </select>
          </div>
        )}
        <div className="champ">
          <label htmlFor="tri">Trier par</label>
          <select id="tri" name="tri" defaultValue={params.get("tri") ?? ""}>
            <option value="">Pertinence ou date</option>
            <option value="date">Date (récent d'abord)</option>
            <option value="titre">Titre (A à Z)</option>
          </select>
        </div>
        <button type="submit">Filtrer</button>
      </form>

      <section aria-labelledby="titre-liste">
        <h3 id="titre-liste" className="sr-seul">
          Liste des documents
        </h3>
        <div aria-live="polite">
          {resultats.donnees && (
            <p className="compte-resultats">
              {total === 0
                ? "Aucun document ne correspond à ces critères dans votre périmètre."
                : `${total} document${total > 1 ? "s" : ""} · page ${page} sur ${pages}`}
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
                  <CarteInterne r={r} q={q} />
                </Reveal>
              </li>
            ))}
          </ol>
        )}
        {resultats.donnees && <PaginationNumerotee page={page} pages={pages} onAller={allerA} />}
      </section>
    </>
  );
}