import { FormEvent, Fragment, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Reveal } from "../../anim";
import { useDonnees, useTitre } from "../../api";
import { apiAudit } from "../../apiAudit";
import { ChargementCartes, Erreur } from "../../composants";
import PaginationNumerotee from "../../PaginationNumerotee";
import type { DetailAudit, EvenementAudit, VerificationChaine } from "../../typesAudit";

const TAILLE_PAGE = 25;
const CRITERES = ["q", "utilisateur", "action", "resultat", "objet_type", "objet_id", "ip", "date_debut", "date_fin"] as const;
const TON_RESULTAT: Record<string, string> = { SUCCES: "ok", ECHEC: "alerte", REFUS: "attention" };

function horodatage(iso: string): string {
  return new Intl.DateTimeFormat("fr-FR", { dateStyle: "short", timeStyle: "medium" }).format(new Date(iso));
}

type EtatVerification =
  | { type: "repos" }
  | { type: "en_cours" }
  | { type: "fin"; resultat: VerificationChaine }
  | { type: "erreur"; message: string };

function Integrite() {
  const [etat, setEtat] = useState<EtatVerification>({ type: "repos" });

  async function lancer() {
    setEtat({ type: "en_cours" });
    try {
      const resultat = await apiAudit.verifier();
      setEtat({ type: "fin", resultat });
    } catch (e) {
      setEtat({ type: "erreur", message: e instanceof Error ? e.message : "Vérification impossible." });
    }
  }

  const classe =
    etat.type === "fin" ? (etat.resultat.intact ? "ok" : "rompu") : etat.type === "erreur" ? "rompu" : etat.type;
  return (
    <Reveal>
      <section className={`integrite ${classe}`} aria-labelledby="titre-integrite" aria-live="polite">
        <svg className="bouclier" viewBox="0 0 64 64" aria-hidden="true">
          <path className="bouclier-forme" d="M32 6l20 8v16c0 14-9 24-20 28C21 54 12 44 12 30V14z" />
          {etat.type === "fin" && etat.resultat.intact && <path className="bouclier-signe" d="M22 32l8 8 14-16" />}
          {((etat.type === "fin" && !etat.resultat.intact) || etat.type === "erreur") && (
            <path className="bouclier-signe" d="M23 23l18 18M41 23L23 41" />
          )}
        </svg>
        <div className="integrite-texte">
          <h3 id="titre-integrite">Intégrité du journal</h3>
          {etat.type === "repos" && (
            <p>
              Chaque événement est chaîné au précédent par une empreinte SHA-256. Le contrôle recalcule toute la
              chaîne et signale toute modification, suppression ou rupture.
            </p>
          )}
          {etat.type === "en_cours" && <p>Contrôle de la chaîne d'empreintes en cours…</p>}
          {etat.type === "fin" && etat.resultat.intact && (
            <p>
              <strong>Journal intact.</strong> {etat.resultat.controles.toLocaleString("fr-FR")} événements contrôlés
              en {etat.resultat.duree_ms} ms : aucune modification, suppression ni rupture de chaîne.
            </p>
          )}
          {etat.type === "fin" && !etat.resultat.intact && (
            <>
              <p>
                <strong>
                  {etat.resultat.anomalies_total} anomalie{etat.resultat.anomalies_total > 1 ? "s" : ""} détectée
                  {etat.resultat.anomalies_total > 1 ? "s" : ""}.
                </strong>{" "}
                Prévenez l'administrateur système : le journal a pu être altéré.
              </p>
              <ul className="anomalies">
                {etat.resultat.anomalies.map((a, i) => (
                  <li key={`${a.rang}-${i}`}>
                    Événement n° {a.rang} : {a.probleme}
                  </li>
                ))}
              </ul>
            </>
          )}
          {etat.type === "erreur" && <p role="alert">{etat.message}</p>}
          <button type="button" onClick={() => void lancer()} disabled={etat.type === "en_cours"}>
            {etat.type === "en_cours" && <span className="chargeur" aria-hidden="true" />}
            {etat.type === "en_cours" ? "Contrôle en cours…" : etat.type === "repos" ? "Vérifier l'intégrité" : "Relancer la vérification"}
          </button>
        </div>
      </section>
    </Reveal>
  );
}

interface Ouvert {
  chargement: boolean;
  donnees?: DetailAudit;
  erreur?: string;
}

function Json({ valeur }: { valeur: unknown }) {
  if (valeur === null || valeur === undefined) return <p className="vide-petit">Aucune valeur.</p>;
  return <pre className="json">{JSON.stringify(valeur, null, 2)}</pre>;
}

export default function JournalAudit() {
  useTitre("Journal d'audit");
  const [params, setParams] = useSearchParams();
  const page = Math.max(1, Number(params.get("page")) || 1);
  const requete: Record<string, string> = {};
  for (const cle of CRITERES) {
    const valeur = params.get(cle);
    if (valeur) requete[cle] = valeur;
  }
  const requetePage = page > 1 ? { ...requete, page: String(page) } : requete;

  const options = useDonnees((s) => apiAudit.options(s), "audit-options");
  const liste = useDonnees((s) => apiAudit.liste(requetePage, s), `audit-${params.toString()}`);
  const [ouverts, setOuverts] = useState<Record<number, Ouvert>>({});
  const [export_, setExport] = useState<{ envoi: boolean; message: string }>({ envoi: false, message: "" });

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

  async function basculer(e: EvenementAudit) {
    if (ouverts[e.rang]) {
      setOuverts((o) => {
        const suite = { ...o };
        delete suite[e.rang];
        return suite;
      });
      return;
    }
    setOuverts((o) => ({ ...o, [e.rang]: { chargement: true } }));
    try {
      const donnees = await apiAudit.detail(e.rang);
      setOuverts((o) => ({ ...o, [e.rang]: { chargement: false, donnees } }));
    } catch (erreur) {
      setOuverts((o) => ({
        ...o,
        [e.rang]: { chargement: false, erreur: erreur instanceof Error ? erreur.message : "Détail indisponible." },
      }));
    }
  }

  async function exporter() {
    setExport({ envoi: true, message: "" });
    try {
      await apiAudit.exporter(requete);
      setExport({ envoi: false, message: "Le fichier CSV a été téléchargé." });
    } catch (e) {
      setExport({ envoi: false, message: e instanceof Error ? e.message : "Export impossible." });
    }
  }

  const total = liste.donnees?.count ?? 0;
  const pages = Math.max(1, Math.ceil(total / TAILLE_PAGE));
  const o = options.donnees;
  const libelleType = (code: string) => o?.types_objet.find((t) => t.code === code)?.libelle ?? code;

  if (options.erreur) {
    return (
      <>
        <h2>Journal d'audit</h2>
        <Erreur texte={options.erreur} />
      </>
    );
  }

  return (
    <>
      <div className="entete-page">
        <h2>Journal d'audit</h2>
        <button type="button" className="bouton bouton-secondaire" onClick={() => void exporter()} disabled={export_.envoi}>
          {export_.envoi && <span className="chargeur sombre" aria-hidden="true" />}
          {export_.envoi ? "Export…" : "Exporter en CSV"}
        </button>
      </div>
      <p className="compte-resultats">
        {o?.portee === "juridique"
          ? "Vous consultez l'historique des textes juridiques (accès limité à votre rôle)."
          : "Toutes les actions enregistrées, en lecture seule : le journal ne peut être ni modifié ni supprimé."}{" "}
        L'ouverture de cette page est elle-même enregistrée.
      </p>
      {export_.message && (
        <p className="succes-ligne" role="status">
          {export_.message}
        </p>
      )}

      {o?.peut_verifier && <Integrite />}

      <form role="search" onSubmit={soumettre} key={params.toString()} className="formulaire formulaire-liste">
        <div className="grille-champs">
          <div className="champ">
            <label htmlFor="date_debut">Du</label>
            <input id="date_debut" name="date_debut" type="date" defaultValue={params.get("date_debut") ?? ""} />
          </div>
          <div className="champ">
            <label htmlFor="date_fin">Au</label>
            <input id="date_fin" name="date_fin" type="date" defaultValue={params.get("date_fin") ?? ""} />
          </div>
          <div className="champ">
            <label htmlFor="utilisateur">Utilisateur</label>
            <input id="utilisateur" name="utilisateur" maxLength={150} defaultValue={params.get("utilisateur") ?? ""} />
          </div>
          <div className="champ">
            <label htmlFor="action">Action</label>
            <select id="action" name="action" defaultValue={params.get("action") ?? ""}>
              <option value="">Toutes</option>
              {o?.actions.map((a) => (
                <option key={a.code} value={a.code}>
                  {a.libelle}
                </option>
              ))}
            </select>
          </div>
          <div className="champ">
            <label htmlFor="resultat">Résultat</label>
            <select id="resultat" name="resultat" defaultValue={params.get("resultat") ?? ""}>
              <option value="">Tous</option>
              {o?.resultats.map((r) => (
                <option key={r.code} value={r.code}>
                  {r.libelle}
                </option>
              ))}
            </select>
          </div>
          <div className="champ">
            <label htmlFor="objet_type">Type d'objet</label>
            <select id="objet_type" name="objet_type" defaultValue={params.get("objet_type") ?? ""}>
              <option value="">Tous</option>
              {o?.types_objet.map((t) => (
                <option key={t.code} value={t.code}>
                  {t.libelle}
                </option>
              ))}
            </select>
          </div>
          <div className="champ">
            <label htmlFor="objet_id">Identifiant de l'objet</label>
            <input id="objet_id" name="objet_id" maxLength={64} defaultValue={params.get("objet_id") ?? ""} />
          </div>
          <div className="champ">
            <label htmlFor="ip">Adresse IP</label>
            <input id="ip" name="ip" maxLength={45} defaultValue={params.get("ip") ?? ""} />
          </div>
        </div>
        <div className="champ">
          <label htmlFor="q">Recherche libre (utilisateur ou identifiant)</label>
          <input id="q" name="q" type="search" maxLength={150} defaultValue={params.get("q") ?? ""} />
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

      <section aria-labelledby="titre-evenements" className="liste-documents">
        <h3 id="titre-evenements" className="sr-seul">
          Événements
        </h3>
        <div aria-live="polite">
          {liste.donnees && (
            <p className="compte-resultats">
              {total === 0
                ? "Aucun événement ne correspond à ces critères."
                : `${total.toLocaleString("fr-FR")} événement${total > 1 ? "s" : ""} · page ${page} sur ${pages}`}
            </p>
          )}
        </div>
        {liste.chargement && <ChargementCartes n={4} liste />}
        {liste.erreur && <Erreur texte={liste.erreur} />}
        {liste.donnees && total > 0 && (
          <div className="defilante">
            <table className="table-audit">
              <caption className="sr-seul">Événements du journal d'audit, du plus récent au plus ancien</caption>
              <thead>
                <tr>
                  <th scope="col">N°</th>
                  <th scope="col">Date et heure</th>
                  <th scope="col">Utilisateur</th>
                  <th scope="col">Action</th>
                  <th scope="col">Objet</th>
                  <th scope="col">Adresse IP</th>
                  <th scope="col">Résultat</th>
                  <th scope="col">
                    <span className="sr-seul">Détails</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {liste.donnees.results.map((e) => {
                  const ouvert = ouverts[e.rang];
                  return (
                    <Fragment key={e.rang}>
                      <tr>
                        <th scope="row">{e.rang}</th>
                        <td>{horodatage(e.horodatage)}</td>
                        <td>{e.utilisateur || <span className="date-ligne">Système ou anonyme</span>}</td>
                        <td>{e.action_libelle}</td>
                        <td>
                          {e.objet_type ? libelleType(e.objet_type) : "–"}
                          {e.objet_id && (
                            <span className="date-ligne" title={e.objet_id}>
                              {" "}
                              {e.objet_id.length > 10 ? `${e.objet_id.slice(0, 8)}…` : e.objet_id}
                            </span>
                          )}
                        </td>
                        <td>{e.ip ?? "–"}</td>
                        <td>
                          <span className={`badge badge-${TON_RESULTAT[e.resultat] ?? "neutre"}`}>
                            {e.resultat_libelle}
                          </span>
                        </td>
                        <td>
                          <button
                            type="button"
                            className="bouton bouton-secondaire petit"
                            aria-expanded={Boolean(ouvert)}
                            onClick={() => void basculer(e)}
                          >
                            {ouvert ? "Masquer" : "Détails"}
                          </button>
                        </td>
                      </tr>
                      {ouvert && (
                        <tr className="audit-detail">
                          <td colSpan={8}>
                            {ouvert.chargement && <p className="date-ligne">Chargement…</p>}
                            {ouvert.erreur && <Erreur texte={ouvert.erreur} />}
                            {ouvert.donnees && (
                              <div className="detail-audit">
                                <dl className="details">
                                  <dt>Navigateur</dt>
                                  <dd>{ouvert.donnees.user_agent || "–"}</dd>
                                  <dt>Empreinte précédente</dt>
                                  <dd className="empreinte">{ouvert.donnees.hash_precedent || "(premier événement)"}</dd>
                                  <dt>Empreinte de l'événement</dt>
                                  <dd className="empreinte">{ouvert.donnees.hash_courant}</dd>
                                </dl>
                                <div className="valeurs-audit">
                                  <div>
                                    <h4>Ancienne valeur</h4>
                                    <Json valeur={ouvert.donnees.ancienne_valeur} />
                                  </div>
                                  <div>
                                    <h4>Nouvelle valeur</h4>
                                    <Json valeur={ouvert.donnees.nouvelle_valeur} />
                                  </div>
                                </div>
                              </div>
                            )}
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
        {liste.donnees && <PaginationNumerotee page={page} pages={pages} onAller={allerA} />}
      </section>
    </>
  );
}