import { FormEvent, useState } from "react";
import { Reveal } from "../../anim";
import { useDonnees, useTitre } from "../../api";
import { apiC } from "../../apiCompte";
import { ErreurFormulaire } from "../../apiUtilisateurs";
import { ChargementCartes, Erreur, Ligne } from "../../composants";
import { Champ, propsChamp } from "../../composantsFormulaire";
import { ChipsRoles } from "../../composantsUtilisateurs";
import { dateFr } from "../../format";
import { useAuth } from "../../auth";

const LIBELLES_FORCE = ["Trop court", "Faible", "Correct", "Bon", "Solide"];

/** Jauge indicative : le serveur applique la vraie politique de mot de passe. */
function force(mdp: string): number {
  if (mdp.length < 4) return 0;
  let points = 1;
  if (mdp.length >= 8) points++;
  if (/[a-z]/.test(mdp) && /[A-Z]/.test(mdp)) points++;
  if (/\d/.test(mdp) && /[^A-Za-z0-9]/.test(mdp)) points++;
  return Math.min(points, 4);
}

export default function MonCompte() {
  useTitre("Mon compte");
  const { mettreAJourPhoto } = useAuth();
  const [revision, setRevision] = useState(0);
  const compte = useDonnees((s) => apiC.compte(s), `compte-${revision}`);

  const [ancien, setAncien] = useState("");
  const [nouveau, setNouveau] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const [visible, setVisible] = useState(false);
  const [erreurs, setErreurs] = useState<Record<string, string>>({});
  const [messagesNouveau, setMessagesNouveau] = useState<string[]>([]);
  const [generale, setGenerale] = useState("");
  const [succes, setSucces] = useState(false);
  const [envoi, setEnvoi] = useState(false);
  const [photoEnvoi, setPhotoEnvoi] = useState(false);
  const [photoErreur, setPhotoErreur] = useState("");
  const [photoMessage, setPhotoMessage] = useState("");

  // États indépendants du changement de mot de passe secondaire.
  const [ancienSecondaire, setAncienSecondaire] = useState("");
  const [nouveauSecondaire, setNouveauSecondaire] = useState("");
  const [confirmationSecondaire, setConfirmationSecondaire] = useState("");
  const [visibleSecondaire, setVisibleSecondaire] = useState(false);
  const [erreursSecondaires, setErreursSecondaires] = useState<Record<string, string>>({});
  const [messagesNouveauSecondaire, setMessagesNouveauSecondaire] = useState<string[]>([]);
  const [generaleSecondaire, setGeneraleSecondaire] = useState("");
  const [succesSecondaire, setSuccesSecondaire] = useState(false);
  const [envoiSecondaire, setEnvoiSecondaire] = useState(false);


  async function televerserPhoto(fichier: File | null) {
    if (!fichier) return;

    setPhotoErreur("");
    setPhotoMessage("");

    if (!["image/jpeg", "image/png"].includes(fichier.type)) {
      setPhotoErreur("Choisissez une image JPEG ou PNG.");
      return;
    }
    if (fichier.size > 5 * 1024 * 1024) {
      setPhotoErreur("La photo ne doit pas dépasser 5 Mo.");
      return;
    }

    setPhotoEnvoi(true);
    try {
      const resultat = await apiC.enregistrerPhoto(fichier);
      mettreAJourPhoto(resultat.photo_url);
      setRevision((n) => n + 1);
      setPhotoMessage("Votre photo de profil a été enregistrée.");
    } catch (erreur) {
      setPhotoErreur(
        erreur instanceof Error
          ? erreur.message
          : "Impossible d'enregistrer la photo.",
      );
    } finally {
      setPhotoEnvoi(false);
    }
  }

  async function supprimerPhoto() {
    setPhotoErreur("");
    setPhotoMessage("");
    setPhotoEnvoi(true);

    try {
      const resultat = await apiC.supprimerPhoto();
      mettreAJourPhoto(resultat.photo_url);
      setRevision((n) => n + 1);
      setPhotoMessage("Votre photo de profil a été supprimée.");
    } catch (erreur) {
      setPhotoErreur(
        erreur instanceof Error
          ? erreur.message
          : "Impossible de supprimer la photo.",
      );
    } finally {
      setPhotoEnvoi(false);
    }
  }

  async function soumettre(evenement: FormEvent<HTMLFormElement>) {
    evenement.preventDefault();
    setSucces(false);
    setGenerale("");
    const locales: Record<string, string> = {};
    if (!ancien) locales.ancien = "Saisissez votre mot de passe actuel.";
    if (!nouveau) locales.nouveau = "Saisissez le nouveau mot de passe.";
    else if (nouveau.length < 4 || nouveau.length > 12) locales.nouveau = "Le mot de passe doit contenir entre 4 et 12 caractères.";
    else if (nouveau !== confirmation) locales.confirmation = "Les deux mots de passe ne sont pas identiques.";
    if (Object.keys(locales).length > 0) {
      setErreurs(locales);
      setMessagesNouveau([]);
      return;
    }
    setEnvoi(true);
    setErreurs({});
    setMessagesNouveau([]);
    try {
      await apiC.changerMotDePasse(ancien, nouveau);
      setSucces(true);
      setAncien("");
      setNouveau("");
      setConfirmation("");
      setRevision((n) => n + 1);
    } catch (e) {
      if (e instanceof ErreurFormulaire) {
        const anciens = e.messages("ancien");
        const nouveaux = e.messages("nouveau");
        setErreurs(anciens[0] ? { ancien: anciens[0] } : {});
        setMessagesNouveau(nouveaux);
        if (anciens.length === 0 && nouveaux.length === 0) setGenerale(e.message);
      } else {
        setGenerale("Le changement a échoué.");
      }
    } finally {
      setEnvoi(false);
    }
  }

  async function soumettreSecondaire(evenement: FormEvent<HTMLFormElement>) {
    evenement.preventDefault();
    setSuccesSecondaire(false);
    setGeneraleSecondaire("");

    const locales: Record<string, string> = {};

    if (!ancienSecondaire) {
      locales.actuel = "Saisissez votre mot de passe secondaire actuel.";
    }

    if (!nouveauSecondaire) {
      locales.nouveau = "Saisissez le nouveau mot de passe secondaire.";
    } else if (nouveauSecondaire.length < 4 || nouveauSecondaire.length > 12) {
      locales.nouveau = "Le mot de passe doit contenir entre 4 et 12 caractères.";
    }

    if (!confirmationSecondaire) {
      locales.confirmation = "Confirmez le nouveau mot de passe secondaire.";
    } else if (nouveauSecondaire !== confirmationSecondaire) {
      locales.confirmation = "Les deux mots de passe ne sont pas identiques.";
    }

    if (Object.keys(locales).length > 0) {
      setErreursSecondaires(locales);
      setMessagesNouveauSecondaire([]);
      return;
    }

    setEnvoiSecondaire(true);
    setErreursSecondaires({});
    setMessagesNouveauSecondaire([]);

    try {
      await apiC.changerMotDePasseSecondaire(
        ancienSecondaire,
        nouveauSecondaire,
        confirmationSecondaire,
      );

      setSuccesSecondaire(true);
      setAncienSecondaire("");
      setNouveauSecondaire("");
      setConfirmationSecondaire("");
      setRevision((n) => n + 1);
    } catch (erreur) {
      if (erreur instanceof ErreurFormulaire) {
        const actuels = erreur.messages("actuel");
        const nouveaux = erreur.messages("nouveau");
        const confirmations = erreur.messages("confirmation");

        setErreursSecondaires({
          ...(actuels[0] ? { actuel: actuels[0] } : {}),
          ...(confirmations[0] ? { confirmation: confirmations[0] } : {}),
        });
        setMessagesNouveauSecondaire(nouveaux);

        if (erreur.statut === 409) {
          setGeneraleSecondaire(
            "Le mot de passe secondaire n'est plus configuré. Reconnectez-vous pour le configurer.",
          );
        } else if (
          actuels.length === 0 &&
          nouveaux.length === 0 &&
          confirmations.length === 0
        ) {
          setGeneraleSecondaire(erreur.message);
        }
      } else {
        setGeneraleSecondaire(
          "Le changement du mot de passe secondaire a échoué.",
        );
      }
    } finally {
      setEnvoiSecondaire(false);
    }
  }

  if (compte.chargement && !compte.donnees) return <ChargementCartes n={2} liste />;
  if (compte.erreur || !compte.donnees) return <Erreur texte={compte.erreur ?? "Compte indisponible."} />;

  const c = compte.donnees;
  const nomPhoto = c.nom || c.username;
  const initialesPhoto = nomPhoto.split(/\s+/).slice(0, 2).map((mot) => mot.charAt(0).toUpperCase()).join("");
  const niveau = force(nouveau);
  const niveauSecondaire = force(nouveauSecondaire);

  const adminMotDePasseSecondaire = c.roles.some(
    (role) =>
      role === "ROLE_ADMIN_APPLICATIF" ||
      role === "ROLE_ADMIN_SYSTEME",
  );

  return (
    <>
      <div className="entete-page">
        <h2>Mon compte</h2>
      </div>

      <Reveal>
        <section className="encadre" aria-labelledby="titre-mes-infos">
          <h3 id="titre-mes-infos">Mes informations</h3>
          <div className="photo-profil-zone">
            {c.photo_url ? (
              <img className="photo-profil-apercu" src={c.photo_url} alt="Photo de profil" />
            ) : (
              <div className="photo-profil-placeholder" aria-label="Aucune photo de profil">
                {initialesPhoto}
              </div>
            )}
            <div className="photo-profil-commandes">
              <p className="champ-aide">Photo de profil facultative. Formats JPEG ou PNG, 5 Mo maximum.</p>
              <label className="bouton bouton-secondaire" htmlFor="photo-compte">
                {photoEnvoi ? "Envoi en cours…" : c.photo_url ? "Remplacer la photo" : "Ajouter une photo"}
              </label>
              <input
                className="photo-profil-input"
                id="photo-compte"
                type="file"
                accept="image/jpeg,image/png"
                disabled={photoEnvoi}
                onChange={(e) => {
                  const fichier = e.currentTarget.files?.[0] ?? null;
                  e.currentTarget.value = "";
                  void televerserPhoto(fichier);
                }}
              />
              {c.photo_url && (
                <button
                  type="button"
                  className="bouton bouton-secondaire"
                  disabled={photoEnvoi}
                  onClick={() => void supprimerPhoto()}
                >
                  Supprimer la photo
                </button>
              )}
              {photoErreur && <p className="erreur" role="alert">{photoErreur}</p>}
              {photoMessage && <p className="succes-ligne" role="status">{photoMessage}</p>}
            </div>
          </div>
          <dl className="details">
            <Ligne titre="Nom" valeur={c.nom || c.username} />
            <Ligne titre="Identifiant" valeur={c.username} />
            <Ligne titre="Adresse e-mail" valeur={c.email} />
            <Ligne titre="Matricule" valeur={c.matricule} />
            <Ligne titre="Service" valeur={c.service ?? "Aucun service rattaché"} />
            <Ligne titre="Compte créé le" valeur={dateFr(c.date_joined)} />
            <Ligne titre="Dernière connexion" valeur={c.last_login ? dateFr(c.last_login) : "Première connexion"} />
            <Ligne titre="Dernier changement de mot de passe" valeur={c.mdp_change_le ? dateFr(c.mdp_change_le) : "Non renseigné"} />
            <Ligne titre="Expiration du compte" valeur={c.date_expiration ? dateFr(c.date_expiration) : "Aucune"} />
          </dl>
          <h4>Mes rôles</h4>
          <ChipsRoles roles={c.roles} />
          <p className="champ-aide">Ces informations sont gérées par l'administrateur applicatif.</p>
        </section>
      </Reveal>

      <Reveal>
        <section className="encadre" aria-labelledby="titre-changement-mdp">
          <h3 id="titre-changement-mdp">Changer mon mot de passe</h3>
          <p className="champ-aide">
            Vos autres sessions ouvertes seront fermées et un e-mail d'alerte vous sera envoyé. Votre session actuelle
            reste ouverte.
          </p>
          {succes && (
            <p className="succes-ligne" role="status">
              Votre mot de passe est modifié. Vos autres sessions ont été fermées.
            </p>
          )}
          {generale && (
            <p className="erreur" role="alert">
              {generale}
            </p>
          )}
          <form onSubmit={soumettre} className="formulaire-depot sans-cadre" noValidate>
            <Champ id="ancien" label="Mot de passe actuel" erreur={erreurs.ancien}>
              <input
                id="ancien"
                type={visible ? "text" : "password"}
                autoComplete="current-password"
                maxLength={128}
                value={ancien}
                onChange={(e) => setAncien(e.target.value)}
                {...propsChamp("ancien", erreurs)}
              />
            </Champ>
            <Champ id="nouveau" label="Nouveau mot de passe" erreur={erreurs.nouveau}>
              <input
                id="nouveau"
                type={visible ? "text" : "password"}
                autoComplete="new-password"
                minLength={4} maxLength={12}
                value={nouveau}
                onChange={(e) => setNouveau(e.target.value)}
                aria-describedby="regles-mdp"
                {...(messagesNouveau.length > 0 ? { "aria-invalid": true as const } : {})}
              />
              <div className={`force force-${niveau}`} aria-live="polite">
                <span className="force-segments" aria-hidden="true">
                  <span />
                  <span />
                  <span />
                  <span />
                </span>
                <span className="force-texte">{nouveau ? `Solidité : ${LIBELLES_FORCE[niveau]}` : "Saisissez un mot de passe"}</span>
              </div>
              {messagesNouveau.length > 0 && (
                <ul className="liste-erreurs champ-erreur" role="alert">
                  {messagesNouveau.map((m) => (
                    <li key={m}>{m}</li>
                  ))}
                </ul>
              )}
            </Champ>
            <Champ id="confirmation" label="Confirmez le nouveau mot de passe" erreur={erreurs.confirmation}>
              <input
                id="confirmation"
                type={visible ? "text" : "password"}
                autoComplete="new-password"
                minLength={4} maxLength={12}
                value={confirmation}
                onChange={(e) => setConfirmation(e.target.value)}
                {...propsChamp("confirmation", erreurs)}
              />
            </Champ>
            <ul className="regles-mdp" id="regles-mdp">
              <li className={nouveau.length >= 4 && nouveau.length <= 12 ? "ok" : ""}>Entre 4 et 12 caractères</li>
              <li>Pas uniquement des chiffres, ni un mot de passe courant</li>
              <li>Différent de votre mot de passe actuel, et pas trop proche de votre identifiant</li>
            </ul>
            <label className="case-role">
              <input type="checkbox" checked={visible} onChange={(e) => setVisible(e.target.checked)} />
              <span>Afficher les mots de passe</span>
            </label>
            <div className="actions actions-gauche">
              <button type="submit" disabled={envoi}>
                {envoi && <span className="chargeur" aria-hidden="true" />}
                {envoi ? "Enregistrement…" : "Changer mon mot de passe"}
              </button>
            </div>
          </form>
        </section>
      </Reveal>

      {adminMotDePasseSecondaire && (
        <Reveal>
          <section className="encadre compte-secondaire" aria-labelledby="titre-mdp-secondaire">
            <h3 id="titre-mdp-secondaire">Changer mon mot de passe secondaire</h3>

            {c.mot_de_passe_secondaire_configure ? (
              <>
                <p className="champ-aide">
                  Ce mot de passe est distinct de votre mot de passe principal. Il protège
                  l'accès à votre compte administrateur lors de la connexion.
                </p>

                {succesSecondaire && (
                  <p className="succes-ligne" role="status">
                    Votre mot de passe secondaire a été modifié.
                  </p>
                )}

                {generaleSecondaire && (
                  <p className="erreur" role="alert">
                    {generaleSecondaire}
                  </p>
                )}

                <form
                  onSubmit={soumettreSecondaire}
                  className="formulaire-depot sans-cadre compte-secondaire-formulaire"
                  noValidate
                >
                  <Champ
                    id="actuel-secondaire"
                    label="Mot de passe secondaire actuel"
                    erreur={erreursSecondaires.actuel}
                  >
                    <input
                      id="actuel-secondaire"
                      type={visibleSecondaire ? "text" : "password"}
                      autoComplete="current-password"
                      maxLength={128}
                      value={ancienSecondaire}
                      onChange={(e) => setAncienSecondaire(e.target.value)}
                      {...propsChamp("actuel", erreursSecondaires)}
                    />
                  </Champ>

                  <Champ
                    id="nouveau-secondaire"
                    label="Nouveau mot de passe secondaire"
                    erreur={erreursSecondaires.nouveau}
                  >
                    <input
                      id="nouveau-secondaire"
                      type={visibleSecondaire ? "text" : "password"}
                      autoComplete="new-password"
                      minLength={4}
                      maxLength={12}
                      value={nouveauSecondaire}
                      onChange={(e) => setNouveauSecondaire(e.target.value)}
                      aria-describedby="regles-mdp-secondaire"
                      {...(messagesNouveauSecondaire.length > 0
                        ? { "aria-invalid": true as const }
                        : {})}
                    />
                    <div className={`force force-${niveauSecondaire}`} aria-live="polite">
                      <span className="force-segments" aria-hidden="true">
                        <span />
                        <span />
                        <span />
                        <span />
                      </span>
                      <span className="force-texte">
                        {nouveauSecondaire
                          ? `Solidité : ${LIBELLES_FORCE[niveauSecondaire]}`
                          : "Saisissez un mot de passe"}
                      </span>
                    </div>
                    {messagesNouveauSecondaire.length > 0 && (
                      <ul className="liste-erreurs champ-erreur" role="alert">
                        {messagesNouveauSecondaire.map((message) => (
                          <li key={message}>{message}</li>
                        ))}
                      </ul>
                    )}
                  </Champ>

                  <Champ
                    id="confirmation-secondaire"
                    label="Confirmez le nouveau mot de passe secondaire"
                    erreur={erreursSecondaires.confirmation}
                  >
                    <input
                      id="confirmation-secondaire"
                      type={visibleSecondaire ? "text" : "password"}
                      autoComplete="new-password"
                      minLength={4}
                      maxLength={12}
                      value={confirmationSecondaire}
                      onChange={(e) => setConfirmationSecondaire(e.target.value)}
                      {...propsChamp("confirmation", erreursSecondaires)}
                    />
                  </Champ>

                  <ul className="regles-mdp" id="regles-mdp-secondaire">
                    <li className={nouveauSecondaire.length >= 4 && nouveauSecondaire.length <= 12 ? "ok" : ""}>
                      Entre 4 et 12 caractères
                    </li>
                    <li>Pas uniquement des chiffres, ni un mot de passe courant</li>
                    <li>Différent du mot de passe principal et du mot de passe secondaire actuel</li>
                  </ul>

                  <label className="case-role">
                    <input
                      type="checkbox"
                      checked={visibleSecondaire}
                      onChange={(e) => setVisibleSecondaire(e.target.checked)}
                    />
                    <span>Afficher les mots de passe secondaires</span>
                  </label>

                  <div className="actions actions-gauche">
                    <button type="submit" disabled={envoiSecondaire}>
                      {envoiSecondaire && <span className="chargeur" aria-hidden="true" />}
                      {envoiSecondaire
                        ? "Enregistrement…"
                        : "Changer mon mot de passe secondaire"}
                    </button>
                  </div>
                </form>
              </>
            ) : (
              <p className="avertissement" role="status">
                Aucun mot de passe secondaire n'est configuré pour ce compte.
                Il doit être configuré pendant le parcours de connexion avant de pouvoir
                être modifié ici.
              </p>
            )}
          </section>
        </Reveal>
      )}

      <Reveal>
        <section className="encadre" aria-labelledby="titre-securite-session">
          <h3 id="titre-securite-session">Sécurité de la session</h3>
          <p>
            Votre session se ferme après <strong>30 minutes d'inactivité</strong>. Après plusieurs tentatives de
            connexion échouées, un compte est temporairement verrouillé. Toutes vos actions sont enregistrées dans le
            journal d'audit.
          </p>
        </section>
      </Reveal>
    </>
  );
}