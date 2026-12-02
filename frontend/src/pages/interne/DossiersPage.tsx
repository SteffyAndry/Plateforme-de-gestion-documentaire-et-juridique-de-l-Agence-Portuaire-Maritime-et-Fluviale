import { useAuth } from "../../auth";
import { useMessagePersistant } from "../../messages";
import { FormEvent, useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { envoyer, lire, useTitre } from "../../api";
import { apiDocuments } from "../../apiDocuments";
import type {
  ApercuSuppressionDossier,
  ContenuDossierGED,
  DossierOption,
  OptionsDepot,
} from "../../typesDocuments";
import "./DossiersPage.css";

function messageErreur(erreur: unknown): string {
  return erreur instanceof Error
    ? erreur.message
    : "Une erreur est survenue. Vérifiez votre session puis réessayez.";
}

export default function DossiersPage() {
  useTitre("Gestion des dossiers");
  const { utilisateur } = useAuth();

  const [options, setOptions] = useState<OptionsDepot | null>(null);
  const [dossiers, setDossiers] = useState<DossierOption[]>([]);
  const [service, setService] = useState("");
  const [niveau, setNiveau] = useState("");
  const [parent, setParent] = useState("");
  const [nom, setNom] = useState("");
  const [chargement, setChargement] = useState(true);
  const [envoi, setEnvoi] = useState(false);
  const [erreur, setErreur] = useState("");
  const [succes, setSucces] = useMessagePersistant(
    "jdoc:confirmation:creation-dossier",
  );
  const [rechargement, setRechargement] = useState(0);
  const [params, setParams] = useSearchParams();
  const dossierActuel = params.get("dossier") ?? "";
  const peutSupprimerDossier =
    utilisateur?.roles.includes("ROLE_RESPONSABLE_JURIDIQUE") ?? false;

  const [contenu, setContenu] = useState<ContenuDossierGED | null>(null);
  const [apercuSuppression, setApercuSuppression] =
    useState<ApercuSuppressionDossier | null>(null);
  const [chargementApercuSuppression, setChargementApercuSuppression] =
    useState<string | null>(null);
  const [suppressionEnCours, setSuppressionEnCours] = useState(false);

  useEffect(() => {
    const controle = new AbortController();

    async function charger() {
      setChargement(true);
      setContenu(null);
      setErreur("");
      try {
        const [o, liste, vue] = await Promise.all([
          apiDocuments.options(controle.signal),
          lire<DossierOption[]>("/api/documents/dossiers/", {}, controle.signal, true),
          apiDocuments.explorateur(dossierActuel || null, controle.signal),
        ]);

        if (controle.signal.aborted) return;

        setOptions(o);
        setDossiers(liste);
        setContenu(vue);
        setService((actuel) =>
          o.services.some((s) => s.code === actuel)
            ? actuel
            : o.service_defaut ?? o.services[0]?.code ?? ""
        );
        setNiveau((actuel) =>
          o.niveaux.some((n) => n.code === actuel)
            ? actuel
            : o.niveaux.find((n) => n.code === "interne")?.code ??
              o.niveaux[0]?.code ??
              ""
        );
      } catch (e) {
        if (!controle.signal.aborted) setErreur(messageErreur(e));
      } finally {
        if (!controle.signal.aborted) setChargement(false);
      }
    }

    void charger();
    return () => controle.abort();
  }, [rechargement, dossierActuel]);

  function naviguerVers(publicId: string | null) {
    const suivant = new URLSearchParams();
    if (publicId) suivant.set("dossier", publicId);
    setParams(suivant);
  }

  const parentsPossibles = dossiers.filter(
    (d) => d.service_code === service && d.etat === "ACTIF"
  );

  async function creerDossier(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setErreur("");
    setSucces("");

    if (!nom.trim()) {
      setErreur("Le nom du dossier est obligatoire.");
      return;
    }
    if (!service || !niveau) {
      setErreur("Choisissez un service et un niveau de confidentialité.");
      return;
    }

    setEnvoi(true);
    try {
      await envoyer<DossierOption>("/api/documents/dossiers/", {
        nom: nom.trim(),
        service,
        niveau_confidentialite: niveau,
        parent: parent || null,
      });

      setNom("");
      setParent("");
      setSucces("Le dossier a été créé.");
      setRechargement((v) => v + 1);
    } catch (e) {
      setErreur(messageErreur(e));
    } finally {
      setEnvoi(false);
    }
  }


  async function ouvrirApercuSuppression(publicId: string) {
    setErreur("");
    setSucces("");
    setApercuSuppression(null);
    setChargementApercuSuppression(publicId);

    try {
      const apercu = await apiDocuments.apercuSuppressionDossier(publicId);
      setApercuSuppression(apercu);
    } catch (e) {
      setErreur(messageErreur(e));
    } finally {
      setChargementApercuSuppression(null);
    }
  }

  async function confirmerSuppressionDossier() {
    if (!apercuSuppression || suppressionEnCours) return;

    setErreur("");
    setSuppressionEnCours(true);

    try {
      const resultat = await apiDocuments.supprimerDossier(
        apercuSuppression.public_id,
        apercuSuppression.empreinte,
      );

      setApercuSuppression(null);
      setSucces(resultat.detail);
      setRechargement((v) => v + 1);
    } catch (e) {
      setErreur(messageErreur(e));

      const statut =
        e !== null &&
        typeof e === "object" &&
        "statut" in e
          ? (e as { statut?: unknown }).statut
          : null;

      if (statut === 409) {
        setApercuSuppression(null);
        setRechargement((v) => v + 1);
      }
    } finally {
      setSuppressionEnCours(false);
    }
  }

  if (chargement && !options) {
    return <section className="page-gestion-dossiers"><p>Chargement des dossiers…</p></section>;
  }

  return (
    <section className="page-gestion-dossiers">
      <header className="dossiers-entete">
        <p className="dossiers-surtitre">GESTION DOCUMENTAIRE</p>
        <h2>Gestion des dossiers</h2>
        <p>
          Organisez les documents par service et par dossier. Les droits d’accès
          sont vérifiés par le serveur.
        </p>

        {/* JDOC_RETOUR_DEPOT_V1 */}
        <div className="actions actions-gauche dossiers-retour">
          <Link
            className="bouton bouton-secondaire"
            to="/interne/documents/deposer"
          >
            ← Retour au dépôt d'un document
          </Link>
        </div>
      </header>

      {erreur && <div className="dossiers-message dossiers-erreur" role="alert">{erreur}</div>}
      {succes && <div className="dossiers-message dossiers-succes" role="status">{succes}</div>}

      {apercuSuppression && (
        <div className="ged-suppression-arriere-plan">
          <section
            className="ged-suppression-dialogue"
            role="dialog"
            aria-modal="true"
            aria-labelledby="ged-suppression-titre"
            aria-describedby="ged-suppression-description"
          >
            <p className="ged-suppression-surtitre">CONFIRMATION REQUISE</p>
            <h3 id="ged-suppression-titre">
              Supprimer le dossier « {apercuSuppression.nom} » ?
            </h3>

            <p id="ged-suppression-description">
              Le dossier et tous ses sous-dossiers seront marqués comme
              supprimés. Ils ne seront plus affichés dans l'explorateur GED.
            </p>

            <div className="ged-suppression-comptages">
              <div>
                <strong>{apercuSuppression.nombre_sous_dossiers}</strong>
                <span>
                  sous-dossier
                  {apercuSuppression.nombre_sous_dossiers > 1 ? "s" : ""}
                  {" "}concerné
                  {apercuSuppression.nombre_sous_dossiers > 1 ? "s" : ""}
                </span>
              </div>
              <div>
                <strong>{apercuSuppression.nombre_documents}</strong>
                <span>
                  document
                  {apercuSuppression.nombre_documents > 1 ? "s" : ""}
                  {" "}conservé
                  {apercuSuppression.nombre_documents > 1 ? "s" : ""}
                </span>
              </div>
            </div>

            <div className="ged-suppression-avertissement">
              <strong>Attention : les documents ne seront pas supprimés.</strong>
              <p>
                Tous les documents présents dans ce dossier et ses sous-dossiers
                seront conservés dans la GED et détachés de ces dossiers.
                Leurs fichiers, versions, métadonnées et autorisations d'accès
                seront préservés.
              </p>
            </div>

            <div className="ged-suppression-actions">
              <button
                type="button"
                className="ged-suppression-annuler"
                disabled={suppressionEnCours}
                onClick={() => setApercuSuppression(null)}
              >
                Annuler
              </button>
              <button
                type="button"
                className="ged-suppression-confirmer"
                disabled={suppressionEnCours}
                onClick={() => void confirmerSuppressionDossier()}
              >
                {suppressionEnCours
                  ? "Suppression en cours…"
                  : "Confirmer la suppression"}
              </button>
            </div>
          </section>
        </div>
      )}

      <div className="dossiers-grille">
        <section className="dossiers-panneau">
          <h3>Créer un dossier</h3>
          <p className="dossiers-aide">
            Choisissez le service et le niveau de confidentialité appropriés.
          </p>

          <form onSubmit={creerDossier} className="dossiers-formulaire">
            <div className="champ">
              <label htmlFor="dossier-nom">Nom du dossier</label>
              <input
                id="dossier-nom"
                value={nom}
                onChange={(e) => setNom(e.target.value)}
                maxLength={255}
                required
                placeholder="Ex. : Courriers administratifs"
              />
            </div>

            <div className="champ">
              <label htmlFor="dossier-service">Service</label>
              <select
                id="dossier-service"
                value={service}
                onChange={(e) => {
                  setService(e.target.value);
                  setParent("");
                }}
                required
              >
                <option value="">Choisir un service</option>
                {options?.services.map((s) => (
                  <option key={s.code} value={s.code}>{s.libelle}</option>
                ))}
              </select>
            </div>

            <div className="champ">
              <label htmlFor="dossier-niveau">Confidentialité</label>
              <select
                id="dossier-niveau"
                value={niveau}
                onChange={(e) => setNiveau(e.target.value)}
                required
              >
                <option value="">Choisir un niveau</option>
                {options?.niveaux.map((n) => (
                  <option key={n.code} value={n.code}>{n.libelle}</option>
                ))}
              </select>
            </div>

            <div className="champ">
              <label htmlFor="dossier-parent">Dossier parent (facultatif)</label>
              <select
                id="dossier-parent"
                value={parent}
                onChange={(e) => setParent(e.target.value)}
              >
                <option value="">Aucun — dossier racine</option>
                {parentsPossibles.map((d) => (
                  <option key={d.public_id} value={d.public_id}>
                    {d.nom}
                  </option>
                ))}
              </select>
              <p className="aide-champ">
                Seuls les dossiers actifs du service choisi sont proposés.
              </p>
            </div>

            <button className="bouton" type="submit" disabled={envoi}>
              {envoi ? "Création en cours…" : "Créer le dossier"}
            </button>
          </form>
        </section>

        <section className="dossiers-panneau ged-explorateur-panneau">
          <div className="dossiers-liste-entete">
            <div>
              <h3>Explorateur de la GED</h3>
              <p className="dossiers-aide">
                Ouvrez un dossier ou un sous-dossier pour afficher son contenu.
              </p>
            </div>
            <span className="dossiers-compteur">
              {contenu?.dossiers.length ?? 0}
            </span>
          </div>

          <nav className="ged-explorateur-fil-ariane" aria-label="Emplacement actuel">
            <button
              type="button"
              onClick={() => naviguerVers(null)}
              disabled={!dossierActuel}
            >
              Racine GED
            </button>
            {contenu?.fil_ariane.map((element, index, elements) => (
              <span key={element.public_id}>
                <span className="ged-explorateur-separateur" aria-hidden="true">/</span>
                {index === elements.length - 1 ? (
                  <strong aria-current="location">{element.nom}</strong>
                ) : (
                  <button
                    type="button"
                    onClick={() => naviguerVers(element.public_id)}
                  >
                    {element.nom}
                  </button>
                )}
              </span>
            ))}
          </nav>

          {contenu?.dossier_courant && (
            <div className="ged-explorateur-emplacement">
              <div>
                <strong>{contenu.dossier_courant.nom}</strong>
                <span>
                  {contenu.dossier_courant.nombre_documents} document
                  {contenu.dossier_courant.nombre_documents > 1 ? "s" : ""} au total
                </span>
              </div>
              <span>
                {contenu.dossier_courant.nombre_documents_directs} directement ici
                {" · "}
                {contenu.dossier_courant.nombre_sous_dossiers} sous-dossier
                {contenu.dossier_courant.nombre_sous_dossiers > 1 ? "s" : ""}
              </span>
            </div>
          )}

          {chargement ? (
            <p className="dossiers-vide">Chargement du contenu…</p>
          ) : contenu ? (
            <>
              <section className="ged-explorateur-bloc">
                <div className="ged-explorateur-titre">
                  <h4>Dossiers et sous-dossiers</h4>
                  <span>{contenu.dossiers.length}</span>
                </div>

                {contenu.dossiers.length === 0 ? (
                  <p className="dossiers-vide">Aucun sous-dossier à cet emplacement.</p>
                ) : (
                  <ul className="ged-explorateur-liste">
                    {contenu.dossiers.map((d) => (
                      <li key={d.public_id}>
                        <div className="ged-explorateur-ligne-dossier">
                          <button
                            type="button"
                            className="ged-explorateur-action"
                            onClick={() => naviguerVers(d.public_id)}
                          >
                            <span className="ged-explorateur-icone dossier" aria-hidden="true">
                              <svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" strokeWidth="1.7">
                                <path d="M3 6.5A1.5 1.5 0 0 1 4.5 5H10l2 2h7.5A1.5 1.5 0 0 1 21 8.5v9a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 17.5z" />
                              </svg>
                            </span>
                            <span className="ged-explorateur-details">
                              <strong>{d.nom}</strong>
                              <span>
                                {d.nombre_documents} document
                                {d.nombre_documents > 1 ? "s" : ""}
                                {" · "}
                                {d.nombre_documents_directs} directement ici
                              </span>
                              <span>
                                {d.nombre_sous_dossiers} sous-dossier
                                {d.nombre_sous_dossiers > 1 ? "s" : ""}
                                {" · "}
                                {d.service}
                                {" · "}
                                {d.niveau_confidentialite}
                              </span>
                            </span>
                            <span className={`dossiers-etat ${d.etat === "ACTIF" ? "actif" : ""}`}>
                              {d.etat === "ACTIF" ? "Actif" : d.etat === "ARCHIVE" ? "Archivé" : d.etat}
                            </span>
                            <span className="ged-explorateur-chevron" aria-hidden="true">›</span>
                          </button>

                          {peutSupprimerDossier && (
                            <button
                              type="button"
                              className="ged-explorateur-supprimer"
                              disabled={
                                Boolean(chargementApercuSuppression)
                                || suppressionEnCours
                              }
                              onClick={() => void ouvrirApercuSuppression(d.public_id)}
                              aria-label={`Supprimer le dossier ${d.nom}`}
                            >
                              {chargementApercuSuppression === d.public_id
                                ? "Chargement…"
                                : "Supprimer"}
                            </button>
                          )}
                        </div>
                      </li>
                    ))}
                  </ul>
                )}
              </section>

              <section className="ged-explorateur-bloc">
                <div className="ged-explorateur-titre">
                  <h4>
                    {contenu.dossier_courant
                      ? "Documents de ce dossier"
                      : "Documents indépendants"}
                  </h4>
                  <span>{contenu.documents.length}</span>
                </div>

                {contenu.documents.length === 0 ? (
                  <p className="dossiers-vide">
                    Aucun document directement présent à cet emplacement.
                  </p>
                ) : (
                  <ul className="ged-explorateur-liste">
                    {contenu.documents.map((document) => (
                      <li key={document.public_id}>
                        <Link
                          className="ged-explorateur-document"
                          to={`/interne/documents/${document.public_id}`}
                        >
                          <span className="ged-explorateur-icone fichier" aria-hidden="true">
                            <svg viewBox="0 0 24 24" width="23" height="23" fill="none" stroke="currentColor" strokeWidth="1.7">
                              <path d="M6 3.5h8l4 4v13H6z" />
                              <path d="M14 3.5v4h4M9 12h6M9 16h6" />
                            </svg>
                          </span>
                          <span className="ged-explorateur-details">
                            <strong>{document.titre}</strong>
                            <span>
                              {document.code ? `Code : ${document.code}` : "Code non renseigné"}
                              {" · "}
                              {document.type_document ?? "Type non renseigné"}
                            </span>
                            <span>
                              {document.service ?? "Service non renseigné"}
                              {document.date_document ? ` · ${document.date_document}` : ""}
                            </span>
                          </span>
                          <span className="ged-explorateur-ouvrir">Ouvrir</span>
                        </Link>
                      </li>
                    ))}
                  </ul>
                )}
              </section>

              {contenu.dossiers.length === 0 && contenu.documents.length === 0 && (
                <p className="dossiers-vide">
                  Cet emplacement ne contient aucun dossier ni document accessible.
                </p>
              )}
            </>
          ) : (
            <p className="dossiers-vide">
              Le contenu de cet emplacement n'a pas pu être chargé.
            </p>
          )}
        </section>
      </div>
    </section>
  );
}