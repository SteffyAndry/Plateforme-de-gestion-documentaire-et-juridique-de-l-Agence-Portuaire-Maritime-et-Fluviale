import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Reveal } from "../anim";
import { api, useDonnees, useTitre } from "../api";
import { Bandeau, ChargementCartes, Erreur, Ligne, Statut } from "../composants";
import { dateFr, tailleFichier } from "../format";
import type { Lien } from "../types";

const MIMES_CONSULTABLES = new Set<string>([
  "application/pdf",
  "image/png",
  "image/jpeg",
  "image/gif",
  "image/webp",
  "image/bmp",
]);

function groupes(relations: Lien[]): [string, Lien[]][] {
  const carte = new Map<string, Lien[]>();
  for (const lien of relations) {
    carte.set(lien.relation, [...(carte.get(lien.relation) ?? []), lien]);
  }
  return [...carte.entries()];
}

export default function FicheDocument() {
  const { id = "" } = useParams();
  const { donnees: fiche, erreur, chargement } = useDonnees((s) => api.fiche(id, s), id);
  useTitre(fiche?.titre ?? "Document");

  const [telechargementEnCours, setTelechargementEnCours] = useState(false);
  const [erreurTelechargement, setErreurTelechargement] = useState("");

  async function telechargerFichierPublic() {
    if (!fiche || telechargementEnCours) return;

    setTelechargementEnCours(true);
    setErreurTelechargement("");

    try {
      const reponse = await fetch(fiche.fichier_url, {
        method: "GET",
        credentials: "same-origin",
        headers: {
          Accept: "application/octet-stream, application/pdf, */*",
        },
      });

      if (!reponse.ok) {
        let detail = "";

        try {
          const corps = (await reponse.json()) as { detail?: unknown };
          if (typeof corps.detail === "string") detail = corps.detail;
        } catch {
          // La réponse peut ne pas être au format JSON.
        }

        if (reponse.status === 404) {
          throw new Error(detail || "Le fichier est introuvable ou sa publication a été retirée.");
        }

        if (reponse.status === 403) {
          throw new Error(detail || "Le téléchargement public de ce document est refusé.");
        }

        throw new Error(detail || "Le téléchargement est impossible pour le moment.");
      }

      const contenu = await reponse.blob();

      if (contenu.size === 0) {
        throw new Error("Le serveur a retourné un fichier vide.");
      }

      const typeReponse = (reponse.headers.get("Content-Type") ?? "").toLowerCase();

      if (typeReponse.includes("text/html")) {
        throw new Error("Le serveur a retourné une page HTML au lieu du document.");
      }

      // Utiliser le nom original enregistré dans la version publiée.
      const adresse = URL.createObjectURL(contenu);
      const lien = document.createElement("a");

      lien.href = adresse;
      lien.download = fiche.version.nom_fichier || "document";
      lien.style.display = "none";

      document.body.appendChild(lien);
      lien.click();
      lien.remove();

      // Laisser le navigateur terminer le téléchargement avant de libérer le Blob.
      window.setTimeout(() => URL.revokeObjectURL(adresse), 10000);

    } catch (erreur) {
      setErreurTelechargement(
        erreur instanceof Error
          ? erreur.message
          : "Une erreur est survenue pendant le téléchargement.",
      );
    } finally {
      setTelechargementEnCours(false);
    }
  }

  if (chargement) {
    return (
      <>
        <Bandeau titre="Chargement du document…" />
        <div className="conteneur contenu">
          <ChargementCartes n={2} liste />
        </div>
      </>
    );
  }
  if (erreur || !fiche) {
    return (
      <>
        <Bandeau titre="Document indisponible" />
        <div className="conteneur contenu">
          <Erreur texte={erreur ?? "Document introuvable."} />
          <p>
            <Link to="/recherche">Retour à la recherche</Link>
          </p>
        </div>
      </>
    );
  }

  const t = fiche.texte_juridique;
  return (
    <>
      <Bandeau titre={fiche.titre}>
        <p className="meta monte" style={{ animationDelay: "160ms" }}>
          {(t?.type ?? fiche.type) && <span>{(t?.type ?? fiche.type)?.libelle}</span>}
          {t?.numero && <span>n° {t.numero}</span>}
          {t && <Statut statut={t.statut} />}
        </p>
        <p className="monte" style={{ animationDelay: "220ms" }}>
          <Link to="/recherche">← Retour à la recherche</Link>
        </p>
      </Bandeau>

      <article className="conteneur contenu">
        {t && !t.statut.est_applicable && (
          <p className="avertissement" role="note">
            Le statut de ce texte indique qu'il n'est pas applicable.
          </p>
        )}
        {t?.objet && <p className="objet">{t.objet}</p>}
        {!t && fiche.description && <p className="objet">{fiche.description}</p>}

        <Reveal>
          <section aria-labelledby="titre-fichier" className="encadre">
            <h2 id="titre-fichier">Document</h2>
            <p>
              <button
                type="button"
                className="bouton"
                onClick={() => void telechargerFichierPublic()}
                disabled={telechargementEnCours}
                aria-busy={telechargementEnCours}
              >
                <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" className="icone-telechargement">
                  <path
                    d="M12 4v11M7 11l5 5 5-5M5 20h14"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="2.2"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                  />
                </svg>
                {telechargementEnCours
                  ? "Téléchargement en cours…"
                  : `Télécharger (${fiche.version.nom_fichier}, ${tailleFichier(fiche.version.taille_octets)})`}
              </button>
              {MIMES_CONSULTABLES.has(fiche.version.mime) && (
                <a
                  className="bouton bouton-secondaire"
                  href={fiche.consulter_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  style={{ marginLeft: "0.75rem" }}
                >
                  Consulter
                </a>
              )}
            </p>
            {erreurTelechargement && <Erreur texte={erreurTelechargement} />}
            <dl className="details">
              <Ligne titre="Version publiée" valeur={`n° ${fiche.version.numero}`} />
              <Ligne titre="Validée le" valeur={dateFr(fiche.version.date_validation)} />
            </dl>
            <details>
              <summary>Vérifier l'intégrité du fichier</summary>
              <p>Empreinte SHA-256 du fichier publié :</p>
              <p className="empreinte">{fiche.version.sha256}</p>
            </details>
          </section>
        </Reveal>

        <Reveal>
          <section aria-labelledby="titre-infos">
            <h2 id="titre-infos">Informations</h2>
            <dl className="details">
              <Ligne titre="Type" valeur={t?.type?.libelle ?? fiche.type?.libelle} />
              <Ligne titre="Code" valeur={fiche.code} />
              <Ligne titre="Numéro" valeur={t?.numero} />
              <Ligne titre="Année" valeur={t?.annee} />
              <Ligne titre="Référence" valeur={fiche.reference} />
              <Ligne titre="Date du texte" valeur={dateFr(t?.date_texte ?? fiche.date)} />
              <Ligne titre="Date de publication" valeur={dateFr(t?.date_publication)} />
              <Ligne titre="Entrée en vigueur" valeur={dateFr(t?.date_entree_vigueur)} />
              <Ligne titre="Autorité émettrice" valeur={t?.autorite?.libelle} />
              <Ligne titre="Domaine" valeur={t?.domaine?.libelle} />
              <Ligne titre="Langue" valeur={fiche.langue?.libelle} />
              <Ligne titre="Source" valeur={fiche.source} />
              <Ligne titre="Référence de publication" valeur={t?.reference_publication} />
              <Ligne titre="Dernière vérification" valeur={dateFr(t?.date_derniere_verification)} />
              <Ligne titre="Mots-clés" valeur={fiche.mots_cles.join(", ")} />
            </dl>
          </section>
        </Reveal>

        {t && (
          <Reveal>
            <section aria-labelledby="titre-relations">
              <h2 id="titre-relations">Relations avec d'autres textes</h2>
              {t.relations.length === 0 ? (
                <p>Aucune relation publiée pour ce texte.</p>
              ) : (
                groupes(t.relations).map(([relation, liens]) => (
                  <div key={relation}>
                    <h3 className="relation">{relation}</h3>
                    <ul className="liste-relations">
                      {liens.map((lien) => (
                        <li key={`${relation}-${lien.texte.public_id}`}>
                          <Link to={`/documents/${lien.texte.public_id}`}>{lien.texte.titre}</Link>
                          {lien.date_effet && <span> · effet le {dateFr(lien.date_effet)}</span>}
                          {lien.precision && <span> · {lien.precision}</span>}
                        </li>
                      ))}
                    </ul>
                  </div>
                ))
              )}
            </section>
          </Reveal>
        )}

        {t && t.historique_statuts.length > 0 && (
          <Reveal>
            <section aria-labelledby="titre-historique">
              <h2 id="titre-historique">Historique des statuts</h2>
              <table>
                <caption className="sr-seul">Historique des statuts juridiques du texte</caption>
                <thead>
                  <tr>
                    <th scope="col">Statut</th>
                    <th scope="col">Du</th>
                    <th scope="col">Au</th>
                  </tr>
                </thead>
                <tbody>
                  {t.historique_statuts.map((h, i) => (
                    <tr key={i}>
                      <td>{h.statut.libelle}</td>
                      <td>{dateFr(h.du)}</td>
                      <td>{h.au ? dateFr(h.au) : "en cours"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </section>
          </Reveal>
        )}
      </article>
    </>
  );
}