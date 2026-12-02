import { useMessagePersistant } from "../../messages";
import { FormEvent, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useAuth } from "../../auth";
import { Reveal } from "../../anim";
import { envoyer, lire, useDonnees, useTitre } from "../../api";
import { apiDocuments, envoyerFichier, ErreurEnvoi } from "../../apiDocuments";
import { ChargementCartes, Erreur, Ligne } from "../../composants";
import { BarreEnvoi, controlerFichier, NiveauBadge, ZoneFichier } from "../../composantsInternes";
import { dateFr, tailleFichier } from "../../format";
import type { DocumentInterne, DossierOption, OptionsDepot, RegleConservationOption, VersionInterne } from "../../typesDocuments";
import CircuitValidation from "./CircuitValidation";
import RelationsJuridiques from "./RelationsJuridiques";
import EtatOcr from "./EtatOcr";

const ETATS: Record<string, string> = {
  ACTIF: "Actif",
  ARCHIVE: "Archivé",
  SUPPRIME_LOGIQUE: "Supprimé",
};

function statutVersion(statut: string): { libelle: string; ton: string } {
  if (statut === "VALIDEE") return { libelle: "Validée", ton: "ok" };
  const lisible = statut.charAt(0) + statut.slice(1).toLowerCase().replace(/_/g, " ");
  return { libelle: lisible, ton: "neutre" };
}

const MIMES_CONSULTABLES = new Set<string>([
  "application/pdf",
  "image/png",
  "image/jpeg",
  "image/gif",
  "image/webp",
  "image/bmp",
]);

function BoutonConsultation({ version }: { version: VersionInterne }) {
  if (!MIMES_CONSULTABLES.has(version.mime)) {
    return null;
  }

  return (
    <a
      className="bouton bouton-secondaire petit"
      href={version.consulter_url}
      target="_blank"
      rel="noopener noreferrer"
    >
      Consulter
    </a>
  );
}

function BoutonTelechargement({ version }: { version: VersionInterne }) {
  return (
    <a
      className="bouton bouton-secondaire petit"
      href={version.fichier_url}
    >
      Télécharger
    </a>
  );
}


function AjoutVersion({ id, o, onAjoutee }: { id: string; o: OptionsDepot; onAjoutee: () => void }) {
  const [fichier, setFichier] = useState<File | null>(null);
  const [motif, setMotif] = useState("");
  const [erreurFichier, setErreurFichier] = useState("");
  const [general, setGeneral] = useState("");
  const [message, setMessage] = useMessagePersistant(
    `jdoc:confirmation:version:${id}`,
  );
  const [envoi, setEnvoi] = useState(false);
  const [progres, setProgres] = useState(0);

  function choisir(f: File) {
    const probleme = controlerFichier(f, o.extensions, o.taille_max_octets);
    setFichier(probleme ? null : f);
    setErreurFichier(probleme ?? "");
    setMessage("");
  }

  async function soumettre(evenement: FormEvent<HTMLFormElement>) {
    evenement.preventDefault();
    if (!fichier) {
      setErreurFichier(erreurFichier || "Choisissez le fichier de la nouvelle version.");
      return;
    }
    const formulaire = new FormData();
    formulaire.append("fichier", fichier);
    if (motif.trim()) formulaire.append("motif", motif.trim());
    setEnvoi(true);
    setProgres(0);
    setGeneral("");
    setMessage("");
    try {
      const version = await envoyerFichier<VersionInterne>(
        `/api/documents/${id}/versions/`,
        formulaire,
        setProgres,
      );
      setMessage(`Version n° ${version.numero} ajoutée.`);
      setFichier(null);
      setMotif("");
      onAjoutee();
    } catch (e) {
      if (e instanceof ErreurEnvoi) {
        setGeneral(e.message);
        if (e.champs.fichier) setErreurFichier(e.champs.fichier);
      } else {
        setGeneral("L'ajout a échoué. Réessayez dans un instant.");
      }
    } finally {
      setEnvoi(false);
    }
  }

  return (
    <form onSubmit={soumettre} noValidate className="ajout-version">
      <h3>Ajouter une version</h3>
      <p className="aide-champ">
        L'original et les versions précédentes sont conservés. Si vous n'avez pas le droit de
        modifier ce document, le serveur refusera l'ajout.
      </p>
      {general && (
        <p className="erreur" role="alert">
          {general}
        </p>
      )}
      {message && (
        <p className="confirmation" role="status">
          {message}
        </p>
      )}
      <ZoneFichier
        id="fichier-version"
        etiquette="Déposez la nouvelle version ici"
        fichier={fichier}
        extensions={o.extensions}
        tailleMax={o.taille_max_octets}
        erreur={erreurFichier}
        onChoisir={choisir}
      />
      <div className="champ">
        <label htmlFor="motif">Motif de la modification</label>
        <input id="motif" name="motif" maxLength={1000} value={motif} onChange={(e) => setMotif(e.target.value)} />
      </div>
      {envoi && <BarreEnvoi part={progres} />}
      <button type="submit" disabled={envoi}>
        {envoi && <span className="chargeur" aria-hidden="true" />}
        {envoi ? "Envoi…" : "Ajouter la version"}
      </button>
    </form>
  );
}

interface GestionDossierDocumentProps {
  id: string;
  dossierPublicId: string | null;
  dossierNom: string | null;
  serviceCode: string | null;
}

function GestionDossierDocument({
  id,
  dossierPublicId,
  dossierNom,
  serviceCode,
}: GestionDossierDocumentProps) {
  const dossiers = useDonnees(
    (signal) => lire<DossierOption[]>("/api/documents/dossiers/", {}, signal, true),
    `dossiers-fiche-${id}`,
  );

  const [selection, setSelection] = useState(dossierPublicId ?? "");
  const [dossierAffiche, setDossierAffiche] = useState<string | null>(dossierNom);
  const [envoi, setEnvoi] = useState(false);
  const [erreur, setErreur] = useState("");
  const [message, setMessage] = useMessagePersistant(
    `jdoc:confirmation:dossier-document:${id}`,
  );

  useEffect(() => {
    setSelection(dossierPublicId ?? "");
    setDossierAffiche(dossierNom);
  }, [dossierPublicId, dossierNom]);

  const disponibles = (dossiers.donnees ?? []).filter(
    (d) => d.etat === "ACTIF" && d.service_code === serviceCode,
  );

  async function sauvegarder(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setErreur("");
    setMessage("");
    setEnvoi(true);

    try {
      const resultat = await envoyer<DocumentInterne>(
        `/api/documents/${id}/`,
        { dossier: selection || null },
        "PATCH",
      );

      if (resultat) {
        setSelection(resultat.dossier_public_id ?? "");
        setDossierAffiche(resultat.dossier ?? null);
      } else {
        setDossierAffiche(
          selection
            ? disponibles.find((d) => d.public_id === selection)?.nom ?? "Dossier sélectionné"
            : null,
        );
      }

      setMessage("Le rattachement du document a été enregistré.");
    } catch (e) {
      setErreur(
        e instanceof Error
          ? e.message
          : "Impossible d'enregistrer le rattachement.",
      );
    } finally {
      setEnvoi(false);
    }
  }

  return (
    <Reveal>
      <section className="encadre" aria-label="Dossier associé au document">
        <h2>Dossier associé</h2>
        <p>
          Dossier actuel : <strong>{dossierAffiche ?? "Aucun dossier associé"}</strong>
        </p>
        <p className="aide-champ">
          Choisissez un dossier actif du même service, ou sélectionnez « Aucun dossier »
          pour retirer le rattachement.
        </p>

        {dossiers.erreur && (
          <Erreur texte={dossiers.erreur} />
        )}

        {erreur && (
          <p className="erreur" role="alert">{erreur}</p>
        )}

        {message && (
          <p className="confirmation" role="status">{message}</p>
        )}

        <form onSubmit={sauvegarder}>
          <div className="champ">
            <label htmlFor="dossier-document">Choisir un dossier</label>
            <select
              id="dossier-document"
              value={selection}
              onChange={(e) => {
                setSelection(e.target.value);
                setMessage("");
              }}
              disabled={dossiers.chargement || envoi || Boolean(dossiers.erreur)}
            >
              <option value="">Aucun dossier</option>

              {selection &&
                !disponibles.some((d) => d.public_id === selection) && (
                  <option value={selection} disabled>
                    {dossierAffiche ?? "Dossier actuel"} (non disponible pour sélection)
                  </option>
                )}

              {disponibles.map((d) => (
                <option key={d.public_id} value={d.public_id}>
                  {d.parent_nom ? `${d.parent_nom} / ` : ""}{d.nom}
                </option>
              ))}
            </select>
          </div>

          <button
            type="submit"
            className="bouton-secondaire"
            disabled={envoi || dossiers.chargement || Boolean(dossiers.erreur) || selection === (dossierPublicId ?? "")}
          >
            {envoi ? "Enregistrement…" : "Enregistrer le rattachement"}
          </button>
        </form>
      </section>
    </Reveal>
  );
}
interface GestionConservationDocumentProps {
  id: string;
  regleCode: string | null;
  regleNom: string | null;
  dateConservation: string | null;
  onEnregistre: () => void;
}

function GestionConservationDocument({
  id,
  regleCode,
  regleNom,
  dateConservation,
  onEnregistre,
}: GestionConservationDocumentProps) {
  const regles = useDonnees(
    (signal) =>
      lire<RegleConservationOption[]>(
        "/api/documents/regles-conservation/",
        {},
        signal,
        true,
      ),
    `regles-conservation-${id}`,
  );

  const [regle, setRegle] = useState(regleCode ?? "");
  const [date, setDate] = useState(dateConservation ?? "");
  const [regleAffichee, setRegleAffichee] = useState<string | null>(regleNom);
  const [envoi, setEnvoi] = useState(false);
  const [erreur, setErreur] = useState("");
  const [message, setMessage] = useMessagePersistant(
    `jdoc:confirmation:conservation:${id}`,
  );

  useEffect(() => {
    setRegle(regleCode ?? "");
    setDate(dateConservation ?? "");
    setRegleAffichee(regleNom);
  }, [regleCode, regleNom, dateConservation]);

  const liste = regles.donnees ?? [];
  const regleActuelleDisponible = liste.some((r) => r.code === regle);
  const modifie =
    regle !== (regleCode ?? "") || date !== (dateConservation ?? "");

  async function sauvegarder(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setErreur("");
    setMessage("");
    setEnvoi(true);

    try {
      const donnees: Record<string, string | null> = {
        conservation_jusqua: date || null,
      };

      // Ne pas renvoyer une ancienne règle devenue inactive si elle n'a pas changé.
      if (regle !== (regleCode ?? "")) {
        donnees.regle_conservation = regle || null;
      }

      const resultat = await envoyer<DocumentInterne>(
        `/api/documents/${id}/`,
        donnees,
        "PATCH",
      );

      if (resultat) {
        setRegle(resultat.regle_conservation_code ?? "");
        setDate(resultat.conservation_jusqua ?? "");
        setRegleAffichee(resultat.regle_conservation ?? null);
      } else {
        setRegleAffichee(
          regle
            ? liste.find((r) => r.code === regle)?.libelle ?? regleAffichee
            : null,
        );
      }

      setMessage("Les informations de conservation ont été enregistrées.");
      onEnregistre();
    } catch (e) {
      setErreur(
        e instanceof Error
          ? e.message
          : "Impossible d'enregistrer les informations de conservation.",
      );
    } finally {
      setEnvoi(false);
    }
  }

  return (
    <Reveal>
      <section className="encadre" aria-label="Conservation du document">
        <h2>Conservation du document</h2>

        <p>
          Règle actuelle :{" "}
          <strong>{regleAffichee ?? "Aucune règle sélectionnée"}</strong>
        </p>
        <p>
          Conservation jusqu'au :{" "}
          <strong>{date || "Date non définie"}</strong>
        </p>

        <p className="aide-champ">
          Sélectionnez une règle uniquement si elle correspond au document.
          La date reste facultative et doit être déterminée selon les règles
          applicables par votre organisation.
        </p>

        {regles.erreur && (
          <Erreur texte={`Impossible de charger les règles de conservation : ${regles.erreur}`} />
        )}
        {erreur && <p className="erreur" role="alert">{erreur}</p>}
        {message && <p className="confirmation" role="status">{message}</p>}

        <form onSubmit={sauvegarder}>
          <div className="champ">
            <label htmlFor="regle-conservation">Règle de conservation</label>
            <select
              id="regle-conservation"
              value={regle}
              onChange={(e) => {
                setRegle(e.target.value);
                setMessage("");
              }}
              disabled={regles.chargement || Boolean(regles.erreur) || envoi}
            >
              <option value="">Aucune règle sélectionnée</option>

              {regle && !regleActuelleDisponible && (
                <option value={regle} disabled>
                  {regleAffichee ?? "Règle actuelle"} — inactive ou indisponible
                </option>
              )}

              {liste.map((r) => {
                const duree =
                  r.duree_mois == null
                    ? "durée illimitée"
                    : `${r.duree_mois} mois`;

                const sortFinal =
                  r.sort_final === "ARCHIVAGE"
                    ? "archivage définitif"
                    : r.sort_final === "DESTRUCTION"
                      ? "destruction"
                      : "examen avant décision";

                return (
                  <option key={r.code} value={r.code}>
                    {r.libelle} — {duree} — {sortFinal}
                  </option>
                );
              })}
            </select>
          </div>

          <div className="champ">
            <label htmlFor="conservation-jusqua">Conservation jusqu'au</label>
            <input
              id="conservation-jusqua"
              type="date"
              value={date}
              onChange={(e) => {
                setDate(e.target.value);
                setMessage("");
              }}
              disabled={envoi}
            />
            <p className="aide-champ">
              Laissez vide si la date n'a pas encore été déterminée.
            </p>
          </div>

          <button
            type="submit"
            className="bouton-secondaire"
            disabled={envoi || !modifie}
          >
            {envoi ? "Enregistrement…" : "Enregistrer la conservation"}
          </button>
        </form>
      </section>
    </Reveal>
  );
}
export default function DocumentInternePage() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const { utilisateur } = useAuth();
  const peutSupprimerDefinitivement =
    utilisateur?.roles.includes("ROLE_RESPONSABLE_JURIDIQUE") === true;

  const [modaleSuppressionOuverte, setModaleSuppressionOuverte] = useState(false);
  const [motifSuppression, setMotifSuppression] = useState("");
  const [suppressionEnCours, setSuppressionEnCours] = useState(false);
  const [erreurSuppression, setErreurSuppression] = useState("");
  const [rechargement, setRechargement] = useState(0);
  const doc = useDonnees((s) => apiDocuments.document(id, s), `${id}-${rechargement}`);
  const versions = useDonnees((s) => apiDocuments.versions(id, s), `${id}-${rechargement}`);
  const options = useDonnees((s) => apiDocuments.options(s), "options-fiche");
  const diagnosticSuppression = useDonnees(
    (signal) =>
      peutSupprimerDefinitivement && doc.donnees
        ? apiDocuments.diagnosticSuppressionDefinitive(id, signal)
        : Promise.resolve(null),
    `${id}-${rechargement}-${peutSupprimerDefinitivement}-${Boolean(doc.donnees)}`,
  );
  useTitre(doc.donnees?.titre ?? "Document");

async function confirmerSuppression(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    const motif = motifSuppression.trim();

    if (!motif) {
      setErreurSuppression("Le motif de suppression est obligatoire.");
      return;
    }

    if (
      diagnosticSuppression.chargement ||
      diagnosticSuppression.erreur ||
      !diagnosticSuppression.donnees?.eligible
    ) {
      setErreurSuppression("Le diagnostic ne confirme pas l’éligibilité. Actualisez les contrôles avant de réessayer.");
      return;
    }

    setSuppressionEnCours(true);
    setErreurSuppression("");

    try {
      const reponse = await apiDocuments.supprimerDefinitivement(id, motif);
      navigate("/interne/documents", {
        replace: true,
        state: {
          message: reponse.detail || "Document supprimé définitivement. Les fichiers restent en attente du nettoyage sécurisé.",
        },
      });
    } catch (erreur) {
      setErreurSuppression(
        erreur instanceof Error
          ? erreur.message
          : "Une erreur est survenue pendant la suppression définitive.",
      );
    } finally {
      setSuppressionEnCours(false);
    }
  }

  // JDOC_REFRESH_DOCUMENT_SANS_DEMONTAGE_V1
  // Le chargement initial affiche un écran d'attente.
  // Lors d'une actualisation, les données existantes restent affichées.
  if (doc.chargement && !doc.donnees) {
    return <ChargementCartes n={2} liste />;
  }
  if (doc.erreur || !doc.donnees) {
    return (
      <>
        <Erreur texte={doc.erreur ?? "Document introuvable ou inaccessible."} />
        <p>
          <Link to="/interne/documents">← Retour aux documents</Link>
        </p>
      </>
    );
  }

  const d = doc.donnees;
  return (
    <>
      <div className="page-interne-entete">
        <div>
          <h2>{d.titre}</h2>
          <p className="meta">
            <NiveauBadge libelle={d.niveau_confidentialite} />
            <span className="badge badge-neutre">{ETATS[d.etat_cycle] ?? d.etat_cycle}</span>
            {d.est_juridique && <span className="badge badge-info">Texte juridique</span>}
          </p>
        </div>
        <Link className="bouton-secondaire bouton" to="/interne/documents">
          ← Retour aux documents
        </Link>
      </div>

      <Reveal>
        <section aria-labelledby="titre-infos-doc" className="encadre">
          <h3 id="titre-infos-doc">Informations</h3>
          {d.description && <p>{d.description}</p>}
          <dl className="details">
            <Ligne titre="Code" valeur={d.code} />
            <Ligne titre="Type de document" valeur={d.categorie} />
            <Ligne titre="Service" valeur={d.service} />
            <Ligne titre="Auteur" valeur={d.auteur} />
            <Ligne titre="Référence" valeur={d.reference} />
            <Ligne titre="Source" valeur={d.source} />
            <Ligne titre="Date du document" valeur={dateFr(d.date_document)} />
            <Ligne titre="Enregistré le" valeur={dateFr(d.created_at)} />
            <Ligne titre="Dernière modification" valeur={dateFr(d.updated_at)} />
          </dl>
        </section>
      </Reveal>

      <EtatOcr id={id} revisionDocument={rechargement} />
      <CircuitValidation
        id={id}
        titre={d.titre}
        onChangement={() => setRechargement((n) => n + 1)}
      />
      {d.est_juridique && <RelationsJuridiques id={id} />}
      <Reveal>
        <section aria-labelledby="titre-versions">
          <h3 id="titre-versions">Versions</h3>
          {versions.chargement && <ChargementCartes n={1} liste />}
          {versions.erreur && <Erreur texte={versions.erreur} />}
          {versions.donnees && (
            <div className="defilante">
              <table>
                <caption className="sr-seul">Historique des versions du document</caption>
                <thead>
                  <tr>
                    <th scope="col">N°</th>
                    <th scope="col">Fichier</th>
                    <th scope="col">Taille</th>
                    <th scope="col">Ajoutée par</th>
                    <th scope="col">Date</th>
                    <th scope="col">Motif</th>
                    <th scope="col">Statut</th>
                    <th scope="col">Action</th>
                  </tr>
                </thead>
                <tbody>
                  {[...versions.donnees].reverse().map((v) => {
                    const statut = statutVersion(v.statut);
                    return (
                      <tr key={v.numero}>
                        <th scope="row">
                          {v.numero}
                          {v.est_original && <span className="badge badge-neutre marge-gauche">Original</span>}
                        </th>
                        <td>{v.nom_original}</td>
                        <td>{tailleFichier(v.taille_octets)}</td>
                        <td>{v.auteur}</td>
                        <td>{dateFr(v.created_at)}</td>
                        <td>{v.motif || "–"}</td>
                        <td>
                <span className={`badge badge-${statut.ton}`}>{statut.libelle}</span>
                        </td>
                        <td>
                          <div
                            style={{
                              display: "flex",
                              alignItems: "center",
                              flexWrap: "wrap",
                              gap: "0.5rem",
                            }}
                          >
                            <BoutonConsultation version={v} />
                            <BoutonTelechargement version={v} />
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </Reveal>

      {peutSupprimerDefinitivement && doc.donnees && (
        <Reveal>
          <section className="encadre" aria-labelledby="titre-suppression-definitive">
            <h2 id="titre-suppression-definitive">Éligibilité à la suppression définitive</h2>

            <p>
              Les contrôles ci-dessous sont exécutés par le serveur.
              Toute condition bloquante doit être résolue avant de pouvoir demander la suppression.
            </p>

            {diagnosticSuppression.chargement && (
              <p role="status">Vérification des conditions de suppression en cours...</p>
            )}

            {diagnosticSuppression.erreur && (
              <Erreur texte={`Impossible de vérifier l'éligibilité : ${diagnosticSuppression.erreur}`} />
            )}

            {diagnosticSuppression.donnees && (
              <>
                <p
                  className={
                    diagnosticSuppression.donnees.eligible
                      ? "succes-ligne"
                      : "erreur"
                  }
                  role="status"
                >
                  {diagnosticSuppression.donnees.detail}
                </p>

                <p>
                  Versions vérifiées : <strong>{diagnosticSuppression.donnees.nombre_versions}</strong>
                  {" · "}
                  Fichiers identifiés : <strong>{diagnosticSuppression.donnees.nombre_fichiers}</strong>
                </p>

                <ul aria-label="Liste des contrôles de suppression">
                  {diagnosticSuppression.donnees.checks.map((controle) => (
                    <li key={controle.code} style={{ marginBottom: "0.8rem" }}>
                      <strong>
                        <span aria-hidden="true">{controle.ok ? "✓ " : "✕ "}</span>
                        {controle.libelle}
                      </strong>
                      <p>{controle.detail}</p>

                      {!controle.ok && (
                        <div style={{ marginLeft: "1.25rem", marginTop: "0.35rem" }}>
                          <p>
                            <strong>Action à entreprendre : </strong>
                            {controle.action_recommandee}
                          </p>
                          <p>
                            <strong>Intervention requise : </strong>
                            {controle.intervention_requise}
                          </p>
                        </div>
                      )}
                    </li>
                  ))}
                </ul>
              </>
            )}

            <button
              type="button"
              className="bouton bouton-danger"
              disabled={
                diagnosticSuppression.chargement ||
                Boolean(diagnosticSuppression.erreur) ||
                !diagnosticSuppression.donnees?.eligible ||
                suppressionEnCours
              }
              onClick={() => {
                if (!diagnosticSuppression.donnees?.eligible) return;
                setMotifSuppression("");
                setErreurSuppression("");
                setModaleSuppressionOuverte(true);
              }}
            >
              {diagnosticSuppression.chargement
                ? "Vérification en cours..."
                : diagnosticSuppression.donnees?.eligible
                  ? "Supprimer définitivement"
                  : "Suppression indisponible"}
            </button>
          </section>
        </Reveal>
      )}

      {modaleSuppressionOuverte && (
        <div className="modale-fond">
          <section
            className="modale"
            style={{ maxWidth: "38rem", textAlign: "left" }}
            role="dialog"
            aria-modal="true"
            aria-labelledby="titre-modale-suppression"
            aria-describedby="description-modale-suppression"
          >
            <div className="modale-icone" aria-hidden="true">!</div>
            <h2 id="titre-modale-suppression">Confirmer la suppression définitive</h2>
            <p id="description-modale-suppression">
              Cette opération est irréversible. Le serveur vérifiera à nouveau
              les conditions de purge avant toute suppression. Les fichiers
              physiques seront traités par le mécanisme sécurisé de purge.
            </p>

            <form onSubmit={confirmerSuppression}>
              <div style={{ marginBottom: "1rem" }}>
                <label
                  htmlFor="motif-suppression-definitive"
                  style={{ display: "block", fontWeight: 600, marginBottom: "0.45rem" }}
                >
                  Motif de la suppression <span className="requis">*</span>
                </label>
                <textarea
                  id="motif-suppression-definitive"
                  value={motifSuppression}
                  onChange={(event) => setMotifSuppression(event.target.value)}
                  rows={5}
                  maxLength={2000}
                  required
                  autoFocus
                  disabled={suppressionEnCours}
                  aria-describedby="aide-motif-suppression"
                  style={{ display: "block", width: "100%", minHeight: "8rem", resize: "vertical" }}
                  placeholder="Saisissez le motif légal et administratif de cette suppression..."
                />
                <small id="aide-motif-suppression" className="aide-champ">
                  Motif obligatoire, 2 000 caractères maximum. {motifSuppression.length}/2000
                </small>
              </div>

              {erreurSuppression && (
                <p className="erreur-champ" role="alert">{erreurSuppression}</p>
              )}

              <div className="modale-actions">
                <button
                  type="button"
                  className="bouton bouton-secondaire"
                  disabled={suppressionEnCours}
                  onClick={() => {
                    setModaleSuppressionOuverte(false);
                    setMotifSuppression("");
                    setErreurSuppression("");
                  }}
                >
                  Annuler
                </button>
                <button
                  type="submit"
                  className="bouton bouton-danger"
                  disabled={
                    suppressionEnCours ||
                    !motifSuppression.trim() ||
                    !diagnosticSuppression.donnees?.eligible
                  }
                >
                  {suppressionEnCours ? "Suppression en cours..." : "Confirmer la suppression"}
                </button>
              </div>
            </form>
          </section>
        </div>
      )}

      {doc.donnees && (
        <GestionDossierDocument
          id={id}
          dossierPublicId={doc.donnees.dossier_public_id}
          dossierNom={doc.donnees.dossier}
          serviceCode={doc.donnees.service_code}
        />
      )}

      {doc.donnees && (
        <GestionConservationDocument
          id={id}
          regleCode={doc.donnees.regle_conservation_code}
          regleNom={doc.donnees.regle_conservation}
          dateConservation={doc.donnees.conservation_jusqua}
          onEnregistre={() => setRechargement((n) => n + 1)}
        />
      )}

      {options.donnees && (
        <Reveal>
          <section className="encadre" aria-label="Ajout d'une version">
            <AjoutVersion id={id} o={options.donnees} onAjoutee={() => setRechargement((n) => n + 1)} />
          </section>
        </Reveal>
      )}
    </>
  );
}