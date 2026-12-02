import { useEffect, useState } from "react";
import type { FormEvent } from "react";

import { useDonnees, useTitre } from "../../api";
import { Reveal } from "../../anim";
import { ChargementCartes, Erreur } from "../../composants";
import { apiReferentiels } from "../../apiReferentiels";
import type {
  ChampReferentiel,
  DetailRubrique,
  ElementReferentiel,
  IndexReferentiels,
} from "../../typesReferentiels";

type ModeFormulaire = "creation" | "modification" | null;
type ValeurFormulaire = string | boolean;

function contientValeur(valeur: unknown): boolean {
  return valeur !== null && valeur !== undefined && valeur !== "";
}

function convertirPourFormulaire(
  valeur: unknown,
): ValeurFormulaire {
  if (typeof valeur === "boolean") return valeur;

  if (
    valeur !== null &&
    typeof valeur === "object" &&
    "code" in valeur
  ) {
    return String((valeur as { code: unknown }).code ?? "");
  }

  if (valeur === null || valeur === undefined) return "";

  return String(valeur);
}

function afficherValeur(valeur: unknown): string {
  if (valeur === null || valeur === undefined || valeur === "") {
    return "—";
  }

  if (typeof valeur === "boolean") {
    return valeur ? "Oui" : "Non";
  }

  if (typeof valeur === "object") {
    if ("libelle" in valeur) {
      return String((valeur as { libelle: unknown }).libelle);
    }

    if ("code" in valeur) {
      return String((valeur as { code: unknown }).code);
    }

    return JSON.stringify(valeur);
  }

  return String(valeur);
}

function initialiserValeurs(
  detail: DetailRubrique,
  element?: ElementReferentiel,
): Record<string, ValeurFormulaire> {
  const valeurs: Record<string, ValeurFormulaire> = {};

  for (const champ of detail.rubrique.champs) {
    if (element) {
      valeurs[champ.nom] = convertirPourFormulaire(element[champ.nom]);
    } else if (champ.type === "booleen") {
      valeurs[champ.nom] = champ.nom === "est_principal";
    } else if (champ.type === "choix") {
      valeurs[champ.nom] = champ.choix[0]?.valeur ?? "";
    } else {
      valeurs[champ.nom] = "";
    }
  }

  return valeurs;
}

export default function AdministrationReferentiels() {
  useTitre("Administration des référentiels");

  const [revision, setRevision] = useState(0);
  const [selection, setSelection] = useState("");
  const [mode, setMode] = useState<ModeFormulaire>(null);
  const [identifiant, setIdentifiant] = useState<number | null>(null);
  const [code, setCode] = useState("");
  const [valeurs, setValeurs] =
    useState<Record<string, ValeurFormulaire>>({});
  const [envoi, setEnvoi] = useState(false);
  const [confirmationActivation, setConfirmationActivation] = useState<ElementReferentiel | null>(null);
  const [message, setMessage] = useState<{
    type: "succes" | "erreur";
    texte: string;
  } | null>(null);

  const index = useDonnees(
    (signal) => apiReferentiels.index(signal),
    `referentiels-index-${revision}`,
  );

  const detail = useDonnees(
    (signal) =>
      selection
        ? apiReferentiels.rubrique(selection, signal)
        : Promise.resolve(null),
    `referentiels-${selection || "aucun"}-${revision}`,
  );

  useEffect(() => {
    const rubriques = index.donnees?.rubriques ?? [];

    if (!selection && rubriques.length > 0) {
      setSelection(rubriques[0].slug);
    }
  }, [index.donnees, selection]);

  useEffect(() => {
    setMode(null);
    setIdentifiant(null);
    setValeurs({});
    setCode("");
    setMessage(null);
  }, [selection]);

  const definition = detail.donnees?.rubrique;
  const elementActuel =
    mode === "modification" && identifiant !== null
      ? detail.donnees?.elements.find((e) => e.id === identifiant)
      : undefined;

  const champsFormulaire: ChampReferentiel[] =
    definition?.champs.filter((champ) => {
      if (mode === "creation") return true;

      if (!mode) return false;

      if (definition.lecture_seule.includes(champ.nom)) return false;
      if (champ.creation_seule) return false;

      if (
        champ.une_fois &&
        elementActuel &&
        contientValeur(elementActuel[champ.nom])
      ) {
        return false;
      }

      return true;
    }) ?? [];

  function ouvrirCreation() {
    if (!detail.donnees || !definition?.peut_modifier) return;

    setMode("creation");
    setIdentifiant(null);
    setCode("");
    setValeurs(initialiserValeurs(detail.donnees));
    setMessage(null);
  }

  function ouvrirModification(element: ElementReferentiel) {
    if (!detail.donnees || !definition?.peut_modifier) return;

    setMode("modification");
    setIdentifiant(element.id);
    setCode("");
    setValeurs(initialiserValeurs(detail.donnees, element));
    setMessage(null);
  }

  function fermerFormulaire() {
    setMode(null);
    setIdentifiant(null);
    setValeurs({});
    setCode("");
  }

  async function enregistrer(evenement: FormEvent<HTMLFormElement>) {
    evenement.preventDefault();

    if (!definition || !selection || !mode) return;

    const charge: Record<string, unknown> = {};

    if (mode === "creation") {
      charge.code = code.trim();
    }

    for (const champ of champsFormulaire) {
      const valeur = valeurs[champ.nom];

      if (champ.type === "booleen") {
        charge[champ.nom] = Boolean(valeur);
      } else if (champ.type === "entier") {
        charge[champ.nom] =
          valeur === "" || valeur === undefined
            ? null
            : Number(valeur);
      } else if (champ.type === "reference") {
        charge[champ.nom] =
          typeof valeur === "string" && valeur !== ""
            ? valeur
            : null;
      } else {
        charge[champ.nom] =
          typeof valeur === "string" ? valeur : "";
      }
    }

    setEnvoi(true);
    setMessage(null);

    try {
      if (mode === "creation") {
        await apiReferentiels.creer(selection, charge);
        setMessage({
          type: "succes",
          texte: "Élément créé avec succès.",
        });
      } else if (identifiant !== null) {
        await apiReferentiels.modifier(
          selection,
          identifiant,
          charge,
        );
        setMessage({
          type: "succes",
          texte: "Modifications enregistrées.",
        });
      }

      fermerFormulaire();
      setRevision((n) => n + 1);
    } catch (erreur) {
      setMessage({
        type: "erreur",
        texte:
          erreur instanceof Error
            ? erreur.message
            : "Enregistrement impossible.",
      });
    } finally {
      setEnvoi(false);
    }
  }

  function basculerActivation(element: ElementReferentiel) {
    if (!definition?.peut_modifier || envoi) return;
    setMessage(null);
    setConfirmationActivation(element);
  }

  async function confirmerActivation() {
    const element = confirmationActivation;

    if (!element || !definition?.peut_modifier || envoi) return;

    const nouvelEtatActif = !element.actif;
    setEnvoi(true);

    try {
      await apiReferentiels.changerActivation(
        selection,
        element,
        nouvelEtatActif,
      );

      setMessage({
        type: "succes",
        texte: nouvelEtatActif
          ? "Élément réactivé avec succès."
          : "Élément désactivé avec succès.",
      });

      setConfirmationActivation(null);
      setRevision((n) => n + 1);
    } catch (erreur) {
      setMessage({
        type: "erreur",
        texte:
          erreur instanceof Error
            ? erreur.message
            : "Action impossible.",
      });

      setConfirmationActivation(null);
    } finally {
      setEnvoi(false);
    }
  }
  if (index.chargement && !index.donnees) {
    return <ChargementCartes n={3} liste />;
  }

  if (index.erreur && !index.donnees) {
    return (
      <>
        <h2>Administration des référentiels</h2>
        <Erreur texte={index.erreur} />
      </>
    );
  }

  const rubriques: IndexReferentiels["rubriques"] =
    index.donnees?.rubriques ?? [];

  return (
    <>
      <div className="entete-page">
        <div>
          <p className="hero-sur">Configuration institutionnelle</p>
          <h2>Administration des référentiels</h2>
        </div>
      </div>

      <p className="compte-resultats">
        Gérez les valeurs de référence utilisées par la GED et le
        référentiel juridique. Les modifications sont soumises aux
        permissions du serveur et enregistrées dans le journal d’audit.
      </p>

      {message && (
        <p
          className={
            message.type === "erreur" ? "erreur" : "succes-ligne"
          }
          role={message.type === "erreur" ? "alert" : "status"}
        >
          {message.texte}
        </p>
      )}

      <Reveal>
        <section className="encadre" aria-labelledby="titre-rubrique">
          <div className="champ">
            <label htmlFor="selection-rubrique">
              Référentiel à administrer
            </label>

            <select
              id="selection-rubrique"
              value={selection}
              onChange={(e) => setSelection(e.target.value)}
            >
              {rubriques.map((rubrique) => (
                <option key={rubrique.slug} value={rubrique.slug}>
                  {rubrique.libelle} ({rubrique.nombre})
                </option>
              ))}
            </select>
          </div>
        </section>
      </Reveal>

      {detail.chargement && <ChargementCartes n={3} liste />}

      {detail.erreur && <Erreur texte={detail.erreur} />}

      {definition && detail.donnees && (
        <Reveal>
          <section className="encadre" aria-labelledby="titre-rubrique">
            <div className="entete-page">
              <div>
                <h3 id="titre-rubrique">{definition.libelle}</h3>
                <p>{definition.description}</p>
                <p className="date-ligne">
                  {(detail.donnees?.elements ?? []).length} élément(s)
                  {definition.peut_modifier
                    ? " · Modification autorisée"
                    : " · Lecture seule"}
                </p>
              </div>

              {definition.peut_modifier && definition.creation && (
                <button type="button" onClick={ouvrirCreation}>
                  Nouvel élément
                </button>
              )}
            </div>

            {selection === "statuts" && (
              <p className="avertissement">
                Attention : le réglage « Autorise la publication » a
                un effet sur le portail public. Toute modification doit
                relever de la responsabilité juridique habilitée.
              </p>
            )}

            {mode && (
              <form
                className="formulaire"
                onSubmit={(e) => void enregistrer(e)}
              >
                <h4>
                  {mode === "creation"
                    ? "Créer un élément"
                    : `Modifier l’élément ${elementActuel?.code ?? ""}`}
                </h4>

                {mode === "creation" && (
                  <div className="champ">
                    <label htmlFor="referentiel-code">Code</label>
                    <input
                      id="referentiel-code"
                      value={code}
                      onChange={(e) => setCode(e.target.value)}
                      required
                      maxLength={50}
                      pattern="[A-Za-z0-9._-]+"
                      title="Lettres, chiffres, points, tirets et soulignés uniquement."
                    />
                    <p className="date-ligne">
                      Le code est permanent et ne pourra pas être
                      modifié ultérieurement.
                    </p>
                  </div>
                )}

                {champsFormulaire.length === 0 && (
                  <p>
                    Aucun champ modifiable n’est disponible pour cet
                    élément.
                  </p>
                )}

                <div className="grille-champs">
                  {champsFormulaire.map((champ) => {
                    const idChamp =
                      `champ-${definition.slug}-${champ.nom}`;
                    const valeur = valeurs[champ.nom] ?? "";
                    const sensible = champ.sensible;

                    return (
                      <div className="champ" key={champ.nom}>
                        <label htmlFor={idChamp}>
                          {champ.libelle}
                          {champ.obligatoire && (
                            <span className="requis"> *</span>
                          )}
                        </label>

                        {champ.type === "booleen" ? (
                          <label className="option-case" htmlFor={idChamp}>
                            <input
                              id={idChamp}
                              type="checkbox"
                              checked={Boolean(valeur)}
                              onChange={(e) =>
                                setValeurs((v) => ({
                                  ...v,
                                  [champ.nom]: e.target.checked,
                                }))
                              }
                            />
                            {champ.libelle}
                          </label>
                        ) : champ.type === "long" ? (
                          <textarea
                            id={idChamp}
                            value={String(valeur)}
                            maxLength={champ.longueur}
                            onChange={(e) =>
                              setValeurs((v) => ({
                                ...v,
                                [champ.nom]: e.target.value,
                              }))
                            }
                          />
                        ) : champ.type === "choix" ? (
                          <select
                            id={idChamp}
                            value={String(valeur)}
                            required={champ.obligatoire}
                            onChange={(e) =>
                              setValeurs((v) => ({
                                ...v,
                                [champ.nom]: e.target.value,
                              }))
                            }
                          >
                            {!champ.obligatoire && (
                              <option value="">— Aucun —</option>
                            )}
                            {champ.choix.map((choix) => (
                              <option
                                key={choix.valeur}
                                value={choix.valeur}
                              >
                                {choix.libelle}
                              </option>
                            ))}
                          </select>
                        ) : champ.type === "reference" ? (
                          <select
                            id={idChamp}
                            value={String(valeur)}
                            onChange={(e) =>
                              setValeurs((v) => ({
                                ...v,
                                [champ.nom]: e.target.value,
                              }))
                            }
                          >
                            <option value="">— Aucun —</option>
                            {(detail.donnees?.elements ?? [])
                              .filter(
                                (element) =>
                                  element.actif ||
                                  element.code === String(valeur),
                              )
                              .map((element) => (
                                <option
                                  key={element.id}
                                  value={element.code}
                                >
                                  {element.libelle
                                    ? String(element.libelle)
                                    : element.code}
                                </option>
                              ))}
                          </select>
                        ) : (
                          <input
                            id={idChamp}
                            type={
                              champ.type === "entier" ? "number" : "text"
                            }
                            value={String(valeur)}
                            required={champ.obligatoire}
                            min={
                              champ.type === "entier"
                                ? champ.minimum ?? undefined
                                : undefined
                            }
                            max={
                              champ.type === "entier"
                                ? champ.maximum ?? undefined
                                : undefined
                            }
                            onChange={(e) =>
                              setValeurs((v) => ({
                                ...v,
                                [champ.nom]: e.target.value,
                              }))
                            }
                          />
                        )}

                        {champ.aide && (
                          <p className="date-ligne">{champ.aide}</p>
                        )}

                        {sensible && (
                          <p className="date-ligne">
                            Champ sensible : sa modification est journalisée.
                          </p>
                        )}
                      </div>
                    );
                  })}
                </div>

                {mode === "modification" &&
                  champsFormulaire.length === 0 && (
                    <p className="date-ligne">
                      L’API n’acceptera que les champs autorisés pour
                      ce référentiel.
                    </p>
                  )}

                <div className="actions actions-gauche">
                  <button type="submit" disabled={envoi}>
                    {envoi ? "Enregistrement…" : "Enregistrer"}
                  </button>

                  <button
                    type="button"
                    className="bouton bouton-secondaire"
                    onClick={fermerFormulaire}
                    disabled={envoi}
                  >
                    Annuler
                  </button>
                </div>
              </form>
            )}

            {(detail.donnees?.elements ?? []).length === 0 ? (
              <p className="vide-petit">
                Aucun élément dans ce référentiel.
              </p>
            ) : (
              <div className="defilante">
                <table className="table-audit table-referentiels">
                  <caption className="sr-seul">
                    Liste des éléments du référentiel
                  </caption>

                  <thead>
                    <tr>
                      <th scope="col">Code</th>
                      {definition.champs
                        .filter(
                          (champ) =>
                            champ.nom !== "code" &&
                            champ.nom !== "actif",
                        )
                        .map((champ) => (
                          <th scope="col" key={champ.nom}>
                            {champ.libelle}
                          </th>
                        ))}
                      <th scope="col">État</th>
                      {definition.peut_modifier && (
                        <th scope="col">Actions</th>
                      )}
                    </tr>
                  </thead>

                  <tbody>
                    {(detail.donnees?.elements ?? []).map((element) => (
                      <tr key={element.id}>
                        <th scope="row">{element.code}</th>

                        {definition.champs
                          .filter(
                            (champ) =>
                              champ.nom !== "code" &&
                              champ.nom !== "actif",
                          )
                          .map((champ) => (
                            <td key={champ.nom}>
                              {afficherValeur(element[champ.nom])}
                            </td>
                          ))}

                        <td>
                          <span
                            className={`badge ${
                              element.actif ? "badge-ok" : "badge-neutre"
                            }`}
                          >
                            {element.actif ? "Actif" : "Désactivé"}
                          </span>
                          {element.protege && (
                            <span className="date-ligne">
                              {" "}· Protégé
                            </span>
                          )}
                        </td>

                        {definition.peut_modifier && (
                          <td>
                            <div className="actions actions-gauche">
                              <button
                                type="button"
                                className="bouton bouton-secondaire petit"
                                onClick={() => ouvrirModification(element)}
                                disabled={envoi}
                              >
                                Modifier
                              </button>

                              {definition.desactivable && (
                                <button
                                  type="button"
                                  className="bouton bouton-secondaire petit"
                                  onClick={() =>
                                    void basculerActivation(element)
                                  }
                                  disabled={envoi}
                                >
                                  {element.actif
                                    ? "Désactiver"
                                    : "Réactiver"}
                                </button>
                              )}
                            </div>
                          </td>
                        )}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </Reveal>
      )}
      {confirmationActivation && (
        <div
          role="presentation"
          onClick={(e) => {
            if (e.target === e.currentTarget && !envoi) {
              setConfirmationActivation(null);
            }
          }}
          onKeyDown={(e) => {
            if (e.key === "Escape" && !envoi) {
              setConfirmationActivation(null);
            }
          }}
          style={{
            position: "fixed",
            inset: 0,
            zIndex: 2000,
            display: "grid",
            placeItems: "center",
            padding: "1rem",
            backgroundColor: "rgba(7, 18, 30, 0.62)",
          }}
        >
          <section
            role="alertdialog"
            aria-modal="true"
            aria-labelledby="confirmation-activation-titre"
            aria-describedby="confirmation-activation-description"
            style={{
              width: "min(100%, 28rem)",
              boxSizing: "border-box",
              padding: "1.5rem",
              borderRadius: "1rem",
              backgroundColor: "#ffffff",
              color: "#182635",
              boxShadow: "0 24px 70px rgba(0, 0, 0, 0.28)",
              border: "1px solid #e5e7eb",
            }}
          >
            <h2
              id="confirmation-activation-titre"
              style={{ marginTop: 0, marginBottom: "0.75rem" }}
            >
              Confirmer l'action
            </h2>

            <p id="confirmation-activation-description">
              Voulez-vous{" "}
              <strong>
                {confirmationActivation.actif ? "désactiver" : "réactiver"}
              </strong>{" "}
              l'élément{" "}
              <strong>{confirmationActivation.code}</strong> ?
            </p>

            <p style={{ color: "#526273", fontSize: "0.9rem" }}>
              Cette opération sera enregistrée dans le journal d'audit.
            </p>

            <div
              className="actions actions-gauche"
              style={{ marginTop: "1.5rem", justifyContent: "flex-end" }}
            >
              <button
                type="button"
                onClick={() => void confirmerActivation()}
                disabled={envoi}
              >
                {envoi ? "Traitement…" : "Confirmer"}
              </button>

              <button
                type="button"
                className="bouton bouton-secondaire"
                onClick={() => setConfirmationActivation(null)}
                disabled={envoi}
              >
                Annuler
              </button>
            </div>
          </section>
        </div>
      )}
    </>
  );
}