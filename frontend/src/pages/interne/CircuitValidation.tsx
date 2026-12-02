import { useMessagePersistant } from "../../messages";
import { Link } from "react-router-dom";
import { useState } from "react";
import { Reveal } from "../../anim";
import { useDonnees } from "../../api";
import { apiW } from "../../apiWorkflow";
import { ChargementCartes, Erreur } from "../../composants";
import { dateFr } from "../../format";
import type { ActionWorkflow, EtatWorkflow } from "../../typesWorkflow";
import FicheJuridique from "./FicheJuridique";

const CLASSE_BOUTON: Record<ActionWorkflow["ton"], string> = {
  primaire: "bouton",
  secondaire: "bouton bouton-secondaire",
  danger: "bouton bouton-danger",
};

function Coche() {
  return (
    <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
      <path d="M5 12.5l4.5 4.5L19 7.5" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export default function CircuitValidation({
  id,
  titre,
  onChangement,
}: {
  id: string;
  titre: string;
  onChangement?: () => void;
}) {
  // JDOC_SYNCHRO_CIRCUIT_V1
  const [revisionWorkflow, setRevisionWorkflow] = useState(0);
  const [revisionFiche, setRevisionFiche] = useState(0);

  const { donnees: wfCharge, erreur, chargement } = useDonnees(
    (s) => apiW.workflow(id, s),
    `${id}-wf-${revisionWorkflow}`,
  );
  const [wfLocal, setWfLocal] = useState<EtatWorkflow | null>(null);
  const wf = wfLocal ?? wfCharge;
  const [choix, setChoix] = useState<ActionWorkflow | null>(null);
  const [motif, setMotif] = useState("");
  const [message, setMessage] = useState("");
  const [confirmation, setConfirmation] = useMessagePersistant(
    `jdoc:confirmation:circuit:${id}`,
  );
  const [envoi, setEnvoi] = useState(false);
  const [publicationReussie, setPublicationReussie] = useState(false);

  // Après l'enregistrement de la fiche, actualiser le circuit,
  // la fiche complémentaire et les informations du document parent.
  function rafraichirCircuit() {
    setWfLocal(null);
    setRevisionWorkflow((n) => n + 1);
    setRevisionFiche((n) => n + 1);
    onChangement?.();
  }

  async function executer(action: ActionWorkflow, commentaire: string) {
    setEnvoi(true);
    setMessage("");
    setConfirmation("");
    setPublicationReussie(false);

    try {
      const resultat = await apiW.agir(id, action.code, commentaire);

      // La réponse de l'API met à jour immédiatement le circuit.
      setWfLocal(resultat);

      // La fiche et les informations du document sont actualisées séparément.
      setRevisionFiche((n) => n + 1);
      onChangement?.();

      const publicationOK = action.code === "publier" && resultat.etat === "PUBLIE";
      setPublicationReussie(publicationOK);
      if (publicationOK) {
        setConfirmation("");
      } else {
        setConfirmation(`L'action « ${action.libelle} » a été effectuée.`);
      }
      setChoix(null);
      setMotif("");
    } catch (e) {
      setMessage(e instanceof Error ? e.message : "L'action a échoué.");
    } finally {
      setEnvoi(false);
    }
  }

  function declencher(action: ActionWorkflow) {
    if (action.motif_obligatoire || action.confirmer) {
      setChoix(action);
      setMotif("");
      setMessage("");
    } else {
      void executer(action, "");
    }
  }

  if (!wf) {
    return chargement ? <ChargementCartes n={1} liste /> : <Erreur texte={erreur ?? "Circuit indisponible."} />;
  }

  const motifManquant = Boolean(choix?.motif_obligatoire) && !motif.trim();
  return (
    <>
      <Reveal>
        <section className="encadre" aria-labelledby="titre-circuit">
          <h2 id="titre-circuit">Circuit de validation</h2>
          <ol className="etapier" aria-label="Étapes du circuit">
            {wf.etapes.map((etape, i) => {
              const fait = i < wf.position;
              const actuelle = i === wf.position;
              return (
                <li
                  key={etape.code}
                  className={`etape-circuit ${fait ? "fait" : ""} ${actuelle ? "actuelle" : ""} ${actuelle && wf.alerte ? "alerte" : ""}`}
                  style={{ animationDelay: `${i * 120}ms` }}
                  aria-current={actuelle ? "step" : undefined}
                >
                  <span className="rond">{fait ? <Coche /> : i + 1}</span>
                  <span className="etape-libelle">{etape.libelle}</span>
                </li>
              );
            })}
          </ol>
          <p className="etat-circuit">
            Étape actuelle : <strong>{wf.etat_libelle}</strong>
            {wf.alerte && <span className="badge badge-alerte"> Attention</span>}
          </p>

          {publicationReussie && (
            <div className="succes" role="status">
              <svg className="coche" viewBox="0 0 52 52" aria-hidden="true">
                <circle cx="26" cy="26" r="24" />
                <path d="M15 27l8 8 15-17" />
              </svg>
              <h3>Document publié</h3>
              <p>« {titre} » est maintenant disponible sur le portail public.</p>
              <div className="actions-succes">
                <Link className="bouton" to={`/documents/${id}`}>
                  Voir le document
                </Link>
              </div>
            </div>
          )}
          {!publicationReussie && wf.publication && wf.publication.etat === "PUBLIE" && (
            <p className="succes-ligne">Publié sur le portail public depuis le {dateFr(wf.publication.date_publication)}.</p>
          )}
          {wf.publication && wf.publication.etat !== "PUBLIE" && (
            <p className="avertissement">
              Publication {wf.publication.etat === "SUSPENDU" ? "suspendue" : "retirée"}
              {wf.publication.date_retrait ? ` le ${dateFr(wf.publication.date_retrait)}` : ""} : {wf.publication.motif_retrait}
            </p>
          )}

          {confirmation && !publicationReussie && (
            <p className="succes-ligne" role="status">
              {confirmation}
            </p>
          )}

          {message && (
            <p className="erreur" role="alert">
              {message}
            </p>
          )}

          {wf.actions.length > 0 && !choix && !publicationReussie && (
            <div className="barre-actions">
              {wf.actions.map((a) => (
                <div key={a.code} className="action-bloc">
                  <button
                    type="button"
                    className={CLASSE_BOUTON[a.ton]}
                    disabled={a.bloquee || envoi}
                    aria-describedby={a.bloquee ? `raison-${a.code}` : undefined}
                    onClick={() => declencher(a)}
                  >
                    {a.libelle}
                  </button>
                  {a.bloquee && (
                    <p className="raison-blocage" id={`raison-${a.code}`}>
                      {a.raison}
                    </p>
                  )}
                </div>
              ))}
            </div>
          )}
          {wf.actions.length === 0 && !publicationReussie && (
            <p className="date-ligne">Aucune action n'est disponible pour vous à cette étape.</p>
          )}

          {choix && (
            <form
              className="panneau-action"
              onSubmit={(e) => {
                e.preventDefault();
                if (!motifManquant) void executer(choix, motif.trim());
              }}
            >
              <h3>{choix.libelle}</h3>
              {choix.invite && <p>{choix.invite}</p>}
              <div className="champ">
                <label htmlFor="motif-action">
                  {choix.motif_obligatoire ? "Motif" : "Commentaire (facultatif)"}
                  {choix.motif_obligatoire && <span className="requis" aria-hidden="true"> *</span>}
                </label>
                <textarea id="motif-action" maxLength={2000} value={motif} onChange={(e) => setMotif(e.target.value)} />
              </div>
              <div className="actions actions-gauche">
                <button type="submit" className={CLASSE_BOUTON[choix.ton]} disabled={envoi || motifManquant}>
                  {envoi && <span className="chargeur" aria-hidden="true" />}
                  {envoi ? "Traitement…" : "Confirmer"}
                </button>
                <button type="button" className="bouton bouton-secondaire" onClick={() => setChoix(null)} disabled={envoi}>
                  Annuler
                </button>
              </div>
            </form>
          )}
        </section>
      </Reveal>

      <Reveal>
        <section className="encadre" aria-labelledby="titre-fiche-juridique">
          <h2 id="titre-fiche-juridique">Informations complémentaires du document</h2>
          {!wf.fiche_complete && wf.etat !== "PUBLIE" && (
            <p className="avertissement" role="note">
              {wf.est_juridique
                ? `A completer avant la transmission : ${wf.lacunes.join(", ")}.`
                : "Enregistrez les informations complementaires du document avant de le transmettre au Responsable juridique."}
            </p>
          )}
          <FicheJuridique
            id={id}
            revision={revisionFiche}
            surChangement={rafraichirCircuit}
            etatWorkflow={wf.etat}
          />
        </section>
      </Reveal>

      <Reveal>
        <section aria-labelledby="titre-historique-circuit">
          <h2 id="titre-historique-circuit">Historique du circuit</h2>
          {wf.historique.length === 0 ? (
            <p className="vide-petit">
  {wf.publication
    ? "Une publication existe pour ce document, mais aucun historique de transition du circuit n'est enregistré."
    : "Le circuit n'a pas encore été ouvert."}
</p>
          ) : (
            <ol className="historique">
              {[...wf.historique].reverse().map((h, i) => (
                <li key={i}>
                  <strong>
                    {h.de ? `${h.de} → ` : ""}
                    {h.vers}
                  </strong>
                  <span className="date-ligne">
                    {" "}
                    · {h.acteur} · {dateFr(h.date)}
                  </span>
                  {h.commentaire && <p className="commentaire-historique">{h.commentaire}</p>}
                </li>
              ))}
            </ol>
          )}
        </section>
      </Reveal>
    </>
  );
}