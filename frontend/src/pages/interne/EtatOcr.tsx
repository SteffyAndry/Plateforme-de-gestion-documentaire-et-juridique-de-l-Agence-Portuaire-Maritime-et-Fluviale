import { useEffect, useState } from "react";
import { Reveal } from "../../anim";
import { useDonnees } from "../../api";
import { apiDocuments } from "../../apiDocuments";
import type { EtatOcrVersion, StatutOcrDocument } from "../../typesDocuments";

const LIBELLES: Record<StatutOcrDocument, string> = {
  INDEXATION_EN_ATTENTE: "En attente d'analyse initiale",
  ANALYSE_EN_COURS: "Analyse initiale en cours",
  EN_ATTENTE: "En attente de reconnaissance",
  EN_COURS: "Reconnaissance en cours",
  OK: "Reconnaissance terminée",
  ECHEC: "Traitement en échec",
  NON_APPLICABLE: "OCR non nécessaire",
};

function ton(statut: StatutOcrDocument): string {
  if (statut === "OK") return "ok";
  if (statut === "NON_APPLICABLE") return "neutre";
  if (statut === "ECHEC" || statut === "EN_ATTENTE" || statut === "INDEXATION_EN_ATTENTE") return "attention";
  return "info";
}

function dateLisible(valeur: string | null): string {
  if (!valeur) return "—";
  const date = new Date(valeur);
  return Number.isNaN(date.getTime()) ? "—" : date.toLocaleString("fr-FR");
}

function FicheOcrVersion({ version }: { version: EtatOcrVersion }) {
  const traitementEnCours = ["INDEXATION_EN_ATTENTE", "ANALYSE_EN_COURS", "EN_ATTENTE", "EN_COURS"].includes(version.statut_ocr);

  return (
    <article className="encadre" aria-label={`Suivi OCR de la version ${version.numero}`}>
      <div className="page-interne-entete">
        <div>
          <h4>Version n° {version.numero}</h4>
          <p className="meta">{version.nom_original}</p>
        </div>
        <span className={`badge badge-${ton(version.statut_ocr)}`} role="status">
          {LIBELLES[version.statut_ocr]}
        </span>
      </div>

      {version.statut_ocr === "INDEXATION_EN_ATTENTE" && (
        <p>Le document est enregistré et attend son analyse automatique.</p>
      )}
      {version.statut_ocr === "ANALYSE_EN_COURS" && (
        <p>Le document est enregistré. JDoc APMF prépare son texte pour la recherche.</p>
      )}
      {version.statut_ocr === "EN_ATTENTE" && (
        <p>Le document est dans la file d'attente. Le résultat apparaîtra automatiquement après le traitement.</p>
      )}
      {version.statut_ocr === "EN_COURS" && (
        <p>Le moteur de reconnaissance analyse le document. Cette page se mettra à jour automatiquement.</p>
      )}
      {version.statut_ocr === "ECHEC" && (
        <p className="avertissement" role="alert">
          Le traitement du texte n'a pas abouti. Le fichier original est conservé. Si le problème persiste, contactez le support informatique.
        </p>
      )}

      {version.statut_ocr === "OK" && (
        <dl className="details">
          <div><dt>Méthode utilisée</dt><dd>Reconnaissance OCR</dd></div>
          <div><dt>Moteur</dt><dd>{version.moteur || "Non renseigné"}</dd></div>
          <div><dt>Qualité estimée</dt><dd>{version.qualite === null ? "Non disponible" : `${version.qualite.toFixed(2)} %`}</dd></div>
          <div><dt>Longueur du texte reconnu</dt><dd>{version.longueur_texte.toLocaleString("fr-FR")} caractères</dd></div>
          <div><dt>Traitement mis à jour</dt><dd>{dateLisible(version.indexe_le)}</dd></div>
        </dl>
      )}

      {version.statut_ocr === "NON_APPLICABLE" && (
        <>
          <p>Le système n'a pas eu besoin de l'OCR : un texte exploitable est déjà présent dans le document.</p>
          {version.source_texte === "NATIF" && (
            <p className="meta">Méthode utilisée : extraction du texte natif du fichier.</p>
          )}
          <dl className="details">
            <div><dt>Texte exploitable</dt><dd>{version.longueur_texte.toLocaleString("fr-FR")} caractères</dd></div>
            <div><dt>Traitement mis à jour</dt><dd>{dateLisible(version.indexe_le)}</dd></div>
          </dl>
        </>
      )}

      {version.texte_apercu && (version.statut_ocr === "OK" || version.source_texte === "NATIF") && (
        <details open={version.statut_ocr === "OK"}>
          <summary>{version.source_texte === "OCR" ? "Aperçu du texte reconnu par OCR" : "Aperçu du texte extrait"}</summary>
          <pre style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere", maxHeight: "24rem", overflow: "auto", padding: "1rem", borderRadius: "0.5rem", background: "var(--fond-discret, #f8fafc)" }}>
            {version.texte_apercu}
          </pre>
          {version.longueur_texte > version.texte_apercu.length && (
            <p className="meta">Aperçu limité aux {version.texte_apercu.length.toLocaleString("fr-FR")} premiers caractères.</p>
          )}
          <p className="aide-champ">Ce texte sert à la recherche. Il ne remplace ni ne modifie le fichier original.</p>
        </details>
      )}

      {traitementEnCours && <p className="meta">Suivi automatique activé pendant le traitement.</p>}
    </article>
  );
}

export default function EtatOcr({ id, revisionDocument }: { id: string; revisionDocument: number }) {
  const [actualisation, setActualisation] = useState(0);
  const suivi = useDonnees(
    (signal) => apiDocuments.ocr(id, signal),
    `${id}-ocr-${revisionDocument}-${actualisation}`,
  );
  const versions = suivi.donnees?.versions ?? [];
  const traitementEnCours = versions.some((version) =>
    ["INDEXATION_EN_ATTENTE", "ANALYSE_EN_COURS", "EN_ATTENTE", "EN_COURS"].includes(version.statut_ocr),
  );

  useEffect(() => {
    if (!traitementEnCours) return;
    const minuterie = window.setTimeout(() => setActualisation((n) => n + 1), 3000);
    return () => window.clearTimeout(minuterie);
  }, [traitementEnCours, actualisation]);

  return (
    <Reveal>
      <section className="encadre" aria-labelledby="titre-suivi-ocr">
        <h3 id="titre-suivi-ocr">Suivi de l'extraction du texte</h3>
        <p className="aide-champ">
          JDoc APMF conserve le fichier original. Le texte extrait est une couche de recherche distincte.
        </p>

        {suivi.chargement && !suivi.donnees && <p role="status">Chargement du suivi du traitement…</p>}
        {(suivi.erreur || (!suivi.chargement && !suivi.donnees)) && (
          <div>
            <p className="avertissement" role="alert">
              Le suivi du texte est momentanément indisponible. Réessayez sans quitter cette fiche.
            </p>
            <button type="button" className="bouton-secondaire petit" onClick={() => setActualisation((n) => n + 1)}>
              Réessayer
            </button>
          </div>
        )}
        {suivi.donnees && versions.length === 0 && (
          <p>Aucune version de document à analyser pour le moment.</p>
        )}
        {versions.map((version) => <FicheOcrVersion key={version.numero} version={version} />)}
      </section>
    </Reveal>
  );
}