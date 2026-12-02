import { FormEvent, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Reveal } from "../../anim";
import { useDonnees, useTitre } from "../../api";
import { useAuth } from "../../auth";
import { apiU, ErreurFormulaire } from "../../apiUtilisateurs";
import { ChargementCartes, Erreur, Ligne } from "../../composants";
import { BadgesCompte, ChipsRoles, derniereConnexion } from "../../composantsUtilisateurs";
import { Champ, propsChamp } from "../../composantsFormulaire";
import { dateFr } from "../../format";
import type { Utilisateur } from "../../typesUtilisateurs";

type Confirmation = "desactiver" | "lien" | "supprimer" | null;

export default function UtilisateurDetail() {
  const { id = "" } = useParams();
  const numero = Number(id);
  const navigate = useNavigate();
  const { utilisateur: acteur, deconnecter } = useAuth();
  const [revision, setRevision] = useState(0);
  const fiche = useDonnees((s) => apiU.detail(numero, s), `u-${id}-${revision}`);
  const options = useDonnees((s) => apiU.options(s), "u-options");
  useTitre(fiche.donnees?.username ?? "Utilisateur");

  const [identite, setIdentite] = useState({
    first_name: "",
    last_name: "",
    email: "",
    matricule: "",
    service: "",
    date_expiration: "",
  });
  const [rolesChoisis, setRolesChoisis] = useState<string[]>([]);
  const [erreurs, setErreurs] = useState<Record<string, string>>({});
  const [erreurGenerale, setErreurGenerale] = useState("");
  const [message, setMessage] = useState("");
  const [lienDev, setLienDev] = useState("");
  const [confirmer, setConfirmer] = useState<Confirmation>(null);
  const [motifSuppression, setMotifSuppression] = useState("");
  const [confirmationSuppression, setConfirmationSuppression] = useState(false);
  const [occupe, setOccupe] = useState(false);

  useEffect(() => {
    const u = fiche.donnees;
    if (!u) return;
    setIdentite({
      first_name: u.first_name,
      last_name: u.last_name,
      email: u.email,
      matricule: u.matricule,
      service: u.service?.code ?? "",
      date_expiration: u.date_expiration ?? "",
    });
    setRolesChoisis(u.roles);
  }, [fiche.donnees]);

  async function executer(travail: () => Promise<unknown>, succes: string) {
    setOccupe(true);
    setErreurs({});
    setErreurGenerale("");
    setMessage("");
    try {
      await travail();
      setMessage(succes);
      setConfirmer(null);
      setRevision((n) => n + 1);
    } catch (e) {
      if (e instanceof ErreurFormulaire) {
        setErreurs(e.champs());
        setErreurGenerale(e.message);
      } else {
        setErreurGenerale("L'action a échoué.");
      }
    } finally {
      setOccupe(false);
    }
  }

  function enregistrer(evenement: FormEvent<HTMLFormElement>, u: Utilisateur) {
    evenement.preventDefault();
    const charge: Record<string, unknown> = {
      first_name: identite.first_name.trim(),
      last_name: identite.last_name.trim(),
      email: identite.email.trim(),
      matricule: identite.matricule.trim(),
    };
    if (!u.est_moi) {
      charge.service = identite.service || null;
      charge.date_expiration = identite.date_expiration || null;
    }
    void executer(() => apiU.modifier(u.id, charge), "Les informations sont enregistrées.");
  }

  async function envoyerLien(u: Utilisateur) {
    setLienDev("");
    await executer(async () => {
      const reponse = await apiU.lien(u.id);
      if (reponse.lien_definition) setLienDev(reponse.lien_definition);
    }, u.mdp_defini ? "Le lien de réinitialisation est envoyé." : "Le lien d'activation est renvoyé.");
  }

  async function supprimerCompte(
    evenement: FormEvent<HTMLFormElement>,
    u: Utilisateur,
  ) {
    evenement.preventDefault();
    setOccupe(true);
    setErreurs({});
    setErreurGenerale("");
    setMessage("");

    try {
      const reponse = await apiU.supprimer(u.id, motifSuppression.trim());

      if (reponse.session_terminee) {
        await deconnecter();
        navigate("/connexion", { replace: true });
      } else {
        navigate("/interne/utilisateurs", { replace: true });
      }
    } catch (erreur) {
      if (erreur instanceof ErreurFormulaire) {
        setErreurs(erreur.champs());
        setErreurGenerale(erreur.message);
      } else {
        setErreurGenerale("La suppression du compte a échoué.");
      }
    } finally {
      setOccupe(false);
    }
  }

  if (fiche.chargement && !fiche.donnees) return <ChargementCartes n={2} liste />;
  if (fiche.erreur || !fiche.donnees) {
    return (
      <>
        <Erreur texte={fiche.erreur ?? "Compte introuvable."} />
        <p>
          <Link to="/interne/utilisateurs">← Retour aux utilisateurs</Link>
        </p>
      </>
    );
  }

  const u = fiche.donnees;
  const verrouille = !u.gerable;
  const rolesModifies =
    [...rolesChoisis].sort().join("|") !== [...u.roles].sort().join("|");
  const peutSupprimer = Boolean(
    acteur?.roles.includes("ROLE_ADMIN_APPLICATIF") && u.gerable,
  );
  return (
    <>
      <div className="entete-page">
        <div>
          <h2>{u.nom || u.username}</h2>
          <p className="meta">
            <span>{u.username}</span>
            <BadgesCompte u={u} />
            {u.est_moi && <span className="badge badge-info">C'est vous</span>}
          </p>
        </div>
        <Link className="bouton bouton-secondaire" to="/interne/utilisateurs">
          ← Retour aux utilisateurs
        </Link>
      </div>

      {verrouille && (
        <p className="avertissement" role="note">
          Ce compte (administrateur système ou superutilisateur) n'est pas gérable depuis l'application : il se gère au
          niveau de l'infrastructure.
        </p>
      )}
      {message && (
        <p className="succes-ligne" role="status">
          {message}
        </p>
      )}
      {erreurGenerale && (
        <p className="erreur" role="alert">
          {erreurGenerale}
        </p>
      )}
      {lienDev && (
        <div className="panneau-dev">
          <p>
            <strong>Mode développement.</strong> Lien (aussi affiché dans le terminal du serveur) :
          </p>
          <p className="empreinte">{lienDev}</p>
        </div>
      )}

      <Reveal>
        <section className="encadre" aria-labelledby="titre-identite">
          <h3 id="titre-identite">Informations</h3>
          <form onSubmit={(e) => enregistrer(e, u)} className="formulaire-depot sans-cadre" noValidate>
            <div className="grille-depot">
              <Champ id="first_name" label="Prénom" erreur={erreurs.first_name}>
                <input id="first_name" disabled={verrouille} maxLength={150} value={identite.first_name} onChange={(e) => setIdentite({ ...identite, first_name: e.target.value })} {...propsChamp("first_name", erreurs)} />
              </Champ>
              <Champ id="last_name" label="Nom" erreur={erreurs.last_name}>
                <input id="last_name" disabled={verrouille} maxLength={150} value={identite.last_name} onChange={(e) => setIdentite({ ...identite, last_name: e.target.value })} {...propsChamp("last_name", erreurs)} />
              </Champ>
              <Champ id="email" label="Adresse e-mail" erreur={erreurs.email}>
                <input id="email" type="email" disabled={verrouille} maxLength={254} value={identite.email} onChange={(e) => setIdentite({ ...identite, email: e.target.value })} {...propsChamp("email", erreurs)} />
              </Champ>
              <Champ id="matricule" label="Matricule" erreur={erreurs.matricule}>
                <input id="matricule" disabled={verrouille} maxLength={50} value={identite.matricule} onChange={(e) => setIdentite({ ...identite, matricule: e.target.value })} {...propsChamp("matricule", erreurs)} />
              </Champ>
              <Champ id="service" label="Service" erreur={erreurs.service} aide={u.est_moi ? "Vous ne pouvez pas modifier votre propre service." : undefined}>
                <select id="service" disabled={verrouille || u.est_moi} value={identite.service} onChange={(e) => setIdentite({ ...identite, service: e.target.value })} {...propsChamp("service", erreurs)}>
                  <option value="">Aucun service</option>
                  {options.donnees?.services.map((s) => (
                    <option key={s.code} value={s.code}>
                      {s.libelle}
                    </option>
                  ))}
                </select>
              </Champ>
              <Champ
                id="date_expiration"
                label="Expiration du compte"
                erreur={erreurs.date_expiration}
                aide={u.est_moi ? "Vous ne pouvez pas modifier votre propre expiration." : "Une date passée fait expirer le compte immédiatement ; vide = sans expiration."}
              >
                <input id="date_expiration" type="date" disabled={verrouille || u.est_moi} value={identite.date_expiration} onChange={(e) => setIdentite({ ...identite, date_expiration: e.target.value })} {...propsChamp("date_expiration", erreurs)} />
              </Champ>
            </div>
            {!verrouille && (
              <div className="actions actions-gauche">
                <button type="submit" disabled={occupe}>
                  {occupe && <span className="chargeur" aria-hidden="true" />}
                  Enregistrer
                </button>
              </div>
            )}
          </form>
          <dl className="details">
            <Ligne titre="Créé le" valeur={dateFr(u.date_joined)} />
            <Ligne titre="Dernière connexion" valeur={derniereConnexion(u)} />
          </dl>
        </section>
      </Reveal>

      <Reveal>
        <section className="encadre" aria-labelledby="titre-roles-compte">
          <h3 id="titre-roles-compte">Rôles</h3>
          <ChipsRoles roles={u.roles} />
          {!verrouille && !u.est_moi && options.donnees && (
            <fieldset className="cases-roles">
              <legend className="sr-seul">Rôles attribuables</legend>
              {options.donnees.roles.map((r) => (
                <label key={r.code} className="case-role">
                  <input
                    type="checkbox"
                    checked={rolesChoisis.includes(r.code)}
                    onChange={() =>
                      setRolesChoisis((choisis) =>
                        choisis.includes(r.code) ? choisis.filter((x) => x !== r.code) : [...choisis, r.code],
                      )
                    }
                  />
                  <span>{r.libelle}</span>
                </label>
              ))}
              <p className="champ-aide">
                Les droits changent immédiatement. Les rôles juridiques engagent la validité et la publication des
                textes : à demander au Service juridique.
              </p>
              <div className="actions actions-gauche">
                <button type="button" disabled={occupe || !rolesModifies} onClick={() => void executer(() => apiU.roles(u.id, rolesChoisis), "Les rôles sont enregistrés.")}>
                  Enregistrer les rôles
                </button>
              </div>
            </fieldset>
          )}
          {u.est_moi && <p className="champ-aide">Vous ne pouvez pas modifier vos propres rôles.</p>}
        </section>
      </Reveal>

      {!verrouille && (
        <Reveal>
          <section className="encadre" aria-labelledby="titre-actions-compte">
            <h3 id="titre-actions-compte">Accès au compte</h3>
            {!confirmer && (
              <div className="barre-actions">
                {u.verrouille && (
                  <button type="button" disabled={occupe} onClick={() => void executer(() => apiU.deverrouiller(u.id), "Le compte est déverrouillé.")}>
                    Déverrouiller le compte
                  </button>
                )}
                {u.is_active && !u.est_expire && (
                  <button type="button" className="bouton-secondaire bouton" disabled={occupe} onClick={() => setConfirmer("lien")}>
                    {u.mdp_defini ? "Envoyer un lien de réinitialisation" : "Renvoyer le lien d'activation"}
                  </button>
                )}
                {!u.est_moi && u.is_active && (
                  <button type="button" className="bouton-danger" disabled={occupe} onClick={() => setConfirmer("desactiver")}>
                    Désactiver le compte
                  </button>
                )}
                {!u.est_moi && !u.is_active && (
                  <button type="button" disabled={occupe} onClick={() => void executer(() => apiU.reactiver(u.id), "Le compte est réactivé.")}>
                    Réactiver le compte
                  </button>
                )}
                {peutSupprimer && (
                  <button
                    type="button"
                    className="bouton-danger"
                    disabled={occupe}
                    onClick={() => {
                      setMotifSuppression("");
                      setConfirmationSuppression(false);
                      setErreurs({});
                      setConfirmer("supprimer");
                    }}
                  >
                    Supprimer le compte
                  </button>
                )}
              </div>
            )}
            {confirmer === "desactiver" && (
              <div className="panneau-action">
                <h3>Désactiver le compte ?</h3>
                <p>
                  {u.nom || u.username} ne pourra plus se connecter, et sa session ouverte cessera de fonctionner. Le compte
                  et son historique sont conservés.
                </p>
                <div className="actions actions-gauche">
                  <button type="button" className="bouton-danger" disabled={occupe} onClick={() => void executer(() => apiU.desactiver(u.id), "Le compte est désactivé.")}>
                    Confirmer la désactivation
                  </button>
                  <button type="button" className="bouton bouton-secondaire" onClick={() => setConfirmer(null)}>
                    Annuler
                  </button>
                </div>
              </div>
            )}
            {confirmer === "supprimer" && (
              <div className="panneau-action">
                <h3>Confirmer la suppression du compte</h3>

                <p className="avertissement" role="alert">
                  Cette opération est irréversible depuis l'application. Le compte sera
                  désactivé, ses rôles et ses secrets d'authentification seront retirés,
                  et les informations personnelles de son profil seront anonymisées.
                  Les documents, publications, validations et traces d'audit seront conservés.
                </p>

                {u.est_moi && (
                  <p>
                    Vous supprimez votre propre compte : votre session sera fermée immédiatement.
                    Vérifiez qu'un autre administrateur applicatif pourra continuer à gérer la plateforme.
                  </p>
                )}

                <form
                  className="formulaire-depot sans-cadre"
                  onSubmit={(evenement) => void supprimerCompte(evenement, u)}
                >
                  <div className="champ">
                    <label htmlFor="motif-suppression">
                      Motif obligatoire de la suppression
                    </label>
                    <textarea
                      id="motif-suppression"
                      rows={4}
                      minLength={10}
                      maxLength={1000}
                      required
                      value={motifSuppression}
                      onChange={(evenement) => setMotifSuppression(evenement.target.value)}
                      aria-invalid={Boolean(erreurs.motif)}
                    />
                    {erreurs.motif && <p className="erreur">{erreurs.motif}</p>}
                    <p className="champ-aide">
                      10 caractères minimum, 1 000 maximum.
                    </p>
                  </div>

                  <label className="case-role">
                    <input
                      type="checkbox"
                      checked={confirmationSuppression}
                      onChange={(evenement) =>
                        setConfirmationSuppression(evenement.target.checked)
                      }
                    />
                    <span>
                      Je confirme avoir compris les conséquences de cette suppression.
                    </span>
                  </label>

                  <div className="actions actions-gauche">
                    <button
                      type="submit"
                      className="bouton-danger"
                      disabled={
                        occupe ||
                        motifSuppression.trim().length < 10 ||
                        !confirmationSuppression
                      }
                    >
                      {occupe && <span className="chargeur" aria-hidden="true" />}
                      Confirmer la suppression
                    </button>

                    <button
                      type="button"
                      className="bouton bouton-secondaire"
                      disabled={occupe}
                      onClick={() => {
                        setConfirmer(null);
                        setMotifSuppression("");
                        setConfirmationSuppression(false);
                        setErreurs({});
                      }}
                    >
                      Annuler
                    </button>
                  </div>
                </form>
              </div>
            )}
            {confirmer === "lien" && (
              <div className="panneau-action">
                <h3>{u.mdp_defini ? "Réinitialiser le mot de passe ?" : "Renvoyer le lien d'activation ?"}</h3>
                <p>
                  Un e-mail avec un lien à usage unique (valable 2 jours) sera envoyé à <strong>{u.email}</strong>. Vous ne
                  verrez jamais le mot de passe choisi.
                </p>
                <div className="actions actions-gauche">
                  <button type="button" disabled={occupe} onClick={() => void envoyerLien(u)}>
                    Envoyer le lien
                  </button>
                  <button type="button" className="bouton bouton-secondaire" onClick={() => setConfirmer(null)}>
                    Annuler
                  </button>
                </div>
              </div>
            )}
          </section>
        </Reveal>
      )}
    </>
  );
}