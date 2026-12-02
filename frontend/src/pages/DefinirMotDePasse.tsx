import { FormEvent, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useDonnees, useTitre } from "../api";
import { apiU, ErreurFormulaire } from "../apiUtilisateurs";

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

export default function DefinirMotDePasse() {
  useTitre("Définir votre mot de passe");
  const { uid = "", token = "" } = useParams();
  const lien = useDonnees((s) => apiU.verifierLien(uid, token).then((r) => (s.aborted ? r : r)), `${uid}-${token}`);
  const [nouveau, setNouveau] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const [visible, setVisible] = useState(false);
  const [messages, setMessages] = useState<string[]>([]);
  const [envoi, setEnvoi] = useState(false);
  const [fait, setFait] = useState(false);

  async function soumettre(evenement: FormEvent<HTMLFormElement>) {
    evenement.preventDefault();
    if (nouveau.length < 4 || nouveau.length > 12) {
      setMessages(["Le mot de passe doit contenir entre 4 et 12 caractères."]);
      return;
    }
    if (nouveau !== confirmation) {
      setMessages(["Les deux mots de passe ne sont pas identiques."]);
      return;
    }
    setEnvoi(true);
    setMessages([]);
    try {
      await apiU.definirMotDePasse(uid, token, nouveau);
      setFait(true);
    } catch (e) {
      if (e instanceof ErreurFormulaire) {
        const detaillees = e.messages("nouveau");
        setMessages(detaillees.length > 0 ? detaillees : [e.message]);
      } else {
        setMessages(["La définition du mot de passe a échoué."]);
      }
    } finally {
      setEnvoi(false);
    }
  }

  const niveau = force(nouveau);
  return (
    <div className="conteneur contenu">
      <div className="carte-connexion monte definition">
        {lien.chargement && <p role="status">Vérification du lien…</p>}

        {!lien.chargement && (lien.erreur || !lien.donnees) && (
          <>
            <h2>Lien invalide ou expiré</h2>
            <p>
              Ce lien n'est plus utilisable : il a déjà servi, il a expiré (2 jours) ou le compte est désactivé.
              Demandez à l'administrateur de vous renvoyer un lien.
            </p>
            <p>
              <Link to="/connexion">Aller à la connexion</Link>
            </p>
          </>
        )}

        {lien.donnees && fait && (
          <section className="succes" aria-live="polite">
            <svg className="succes-icone" viewBox="0 0 52 52" aria-hidden="true">
              <circle cx="26" cy="26" r="24" />
              <path d="M15 27l8 8 14-16" />
            </svg>
            <h2>Mot de passe défini</h2>
            <p>
              Vous pouvez maintenant vous connecter avec l'identifiant <strong>{lien.donnees.username}</strong>.
            </p>
            <Link className="bouton" to="/connexion">
              Se connecter
            </Link>
          </section>
        )}

        {lien.donnees && !fait && (
          <>
            <h2>Définissez votre mot de passe</h2>
            <p className="connexion-aide">
              Compte : <strong>{lien.donnees.nom || lien.donnees.username}</strong> ({lien.donnees.username})
            </p>
            {messages.length > 0 && (
              <div className="erreur" role="alert">
                <ul className="liste-erreurs">
                  {messages.map((m) => (
                    <li key={m}>{m}</li>
                  ))}
                </ul>
              </div>
            )}
            <form onSubmit={soumettre} noValidate>
              <div className="champ">
                <label htmlFor="nouveau">Nouveau mot de passe</label>
                <div className="mdp">
                  <input
                    id="nouveau"
                    type={visible ? "text" : "password"}
                    autoComplete="new-password"
                    minLength={4} maxLength={12}
                    value={nouveau}
                    onChange={(e) => setNouveau(e.target.value)}
                    aria-describedby="regles-mdp"
                    autoFocus
                  />
                  <button type="button" aria-controls="nouveau" aria-pressed={visible} onClick={() => setVisible((v) => !v)}>
                    {visible ? "Masquer" : "Afficher"}
                  </button>
                </div>
                <div className={`force force-${niveau}`} aria-live="polite">
                  <span className="force-segments" aria-hidden="true">
                    <span />
                    <span />
                    <span />
                    <span />
                  </span>
                  <span className="force-texte">
                    {nouveau ? `Solidité : ${LIBELLES_FORCE[niveau]}` : "Saisissez un mot de passe"}
                  </span>
                </div>
              </div>
              <div className="champ">
                <label htmlFor="confirmation">Confirmez le mot de passe</label>
                <input
                  id="confirmation"
                  type={visible ? "text" : "password"}
                  autoComplete="new-password"
                  minLength={4} maxLength={12}
                  value={confirmation}
                  onChange={(e) => setConfirmation(e.target.value)}
                />
              </div>
              <ul className="regles-mdp" id="regles-mdp">
                <li className={nouveau.length >= 4 && nouveau.length <= 12 ? "ok" : ""}>Entre 4 et 12 caractères</li>
                <li>Pas uniquement des chiffres, ni un mot de passe courant</li>
                <li>Pas trop proche de votre identifiant ou de votre nom</li>
              </ul>
              <button type="submit" className="bouton-plein" disabled={envoi}>
                {envoi && <span className="chargeur" aria-hidden="true" />}
                {envoi ? "Enregistrement…" : "Enregistrer le mot de passe"}
              </button>
            </form>
          </>
        )}
      </div>
    </div>
  );
}