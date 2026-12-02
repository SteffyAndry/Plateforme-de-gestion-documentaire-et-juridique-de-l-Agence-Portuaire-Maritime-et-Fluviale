import { FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Reveal } from "../../anim";
import { useDonnees, useTitre } from "../../api";
import { apiU } from "../../apiUtilisateurs";
import { ChargementCartes, Erreur } from "../../composants";
import PaginationNumerotee from "../../PaginationNumerotee";
import { BadgesCompte, ChipsRoles, derniereConnexion } from "../../composantsUtilisateurs";

const TAILLE_PAGE = 20;
const CRITERES = ["q", "role", "actif", "service"] as const;

export default function UtilisateursPage() {
  useTitre("Utilisateurs");
  const [params, setParams] = useSearchParams();
  const page = Math.max(1, Number(params.get("page")) || 1);
  const requete: Record<string, string> = {};
  for (const cle of CRITERES) {
    const valeur = params.get(cle);
    if (valeur) requete[cle] = valeur;
  }
  const requetePage = page > 1 ? { ...requete, page: String(page) } : requete;

  const options = useDonnees((s) => apiU.options(s), "u-options");
  const liste = useDonnees((s) => apiU.liste(requetePage, s), `u-${params.toString()}`);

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

  const total = liste.donnees?.count ?? 0;
  const pages = Math.max(1, Math.ceil(total / TAILLE_PAGE));
  if (options.erreur) {
    return (
      <>
        <h2>Utilisateurs</h2>
        <Erreur texte={options.erreur} />
      </>
    );
  }

  return (
    <>
      <div className="entete-page">
        <h2>Utilisateurs</h2>
        <Link className="bouton" to="/interne/utilisateurs/nouveau">
          + Nouvel utilisateur
        </Link>
      </div>
      <p className="compte-resultats">
        Création, rôles, désactivation et expiration des comptes. Chaque changement est enregistré dans le journal
        d'audit.
      </p>

      <form role="search" onSubmit={soumettre} key={params.toString()} className="formulaire formulaire-liste">
        <div className="grille-champs">
          <div className="champ">
            <label htmlFor="q">Nom, identifiant, e-mail ou matricule</label>
            <input id="q" name="q" type="search" maxLength={150} defaultValue={params.get("q") ?? ""} />
          </div>
          <div className="champ">
            <label htmlFor="role">Rôle</label>
            <select id="role" name="role" defaultValue={params.get("role") ?? ""}>
              <option value="">Tous</option>
              {options.donnees?.roles.map((r) => (
                <option key={r.code} value={r.code}>
                  {r.libelle}
                </option>
              ))}
            </select>
          </div>
          <div className="champ">
            <label htmlFor="actif">État</label>
            <select id="actif" name="actif" defaultValue={params.get("actif") ?? ""}>
              <option value="">Tous</option>
              <option value="true">Actifs</option>
              <option value="false">Désactivés</option>
            </select>
          </div>
          <div className="champ">
            <label htmlFor="service">Service</label>
            <select id="service" name="service" defaultValue={params.get("service") ?? ""}>
              <option value="">Tous</option>
              {options.donnees?.services.map((s) => (
                <option key={s.code} value={s.code}>
                  {s.libelle}
                </option>
              ))}
            </select>
          </div>
        </div>
        <div className="actions actions-gauche">
          <button type="submit">Filtrer</button>
          {params.toString() && (
            <button type="button" className="bouton bouton-secondaire" onClick={() => setParams(new URLSearchParams())}>
              Réinitialiser
            </button>
          )}
        </div>
      </form>

      <section aria-labelledby="titre-comptes" className="liste-documents">
        <h3 id="titre-comptes" className="sr-seul">
          Comptes
        </h3>
        <div aria-live="polite">
          {liste.donnees && (
            <p className="compte-resultats">
              {total === 0 ? "Aucun compte ne correspond." : `${total} compte${total > 1 ? "s" : ""} · page ${page} sur ${pages}`}
            </p>
          )}
        </div>
        {liste.chargement && <ChargementCartes n={4} liste />}
        {liste.erreur && <Erreur texte={liste.erreur} />}
        {liste.donnees && total > 0 && (
          <Reveal>
            <div className="defilante">
              <table className="table-utilisateurs">
                <caption className="sr-seul">Comptes utilisateurs</caption>
                <thead>
                  <tr>
                    <th scope="col">Utilisateur</th>
                    <th scope="col">Service</th>
                    <th scope="col">Rôles</th>
                    <th scope="col">État</th>
                    <th scope="col">Dernière connexion</th>
                  </tr>
                </thead>
                <tbody>
                  {liste.donnees.results.map((u) => (
                    <tr key={u.id}>
                      <th scope="row">
                        <div className="identite-utilisateur">
                          <span className="avatar-utilisateur" aria-hidden="true">
                            {u.photo_url ? (
                              <img src={u.photo_url} alt="" />
                            ) : (
                              (u.nom || u.username)
                                .split(/\s+/)
                                .slice(0, 2)
                                .map((mot) => mot.charAt(0).toUpperCase())
                                .join("")
                            )}
                          </span>
                          <span>
                            <Link to={`/interne/utilisateurs/${u.id}`}>{u.nom || u.username}</Link>
                            <span className="date-ligne">
                              {u.nom ? ` · ${u.username}` : ""}
                              <br />
                              {u.email}
                            </span>
                          </span>
                        </div>
                      </th>
                      <td>{u.service?.libelle ?? "–"}</td>
                      <td>
                        <ChipsRoles roles={u.roles} />
                      </td>
                      <td>
                        <BadgesCompte u={u} />
                      </td>
                      <td>{derniereConnexion(u)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Reveal>
        )}
        {liste.donnees && <PaginationNumerotee page={page} pages={pages} onAller={allerA} />}
      </section>
    </>
  );
}