import { useRef, useState } from "react";
import type { FormEvent } from "react";
import { Navigate, useLocation } from "react-router-dom";
import { useTitre } from "../api";
import { useAuth } from "../auth";
import type { Activation } from "../auth";
import "../mfa.css";

const POINTS = [
  "Dépôt et gestion des documents de votre service",
  "Référentiel juridique et circuit de validation",
  "Traçabilité complète de chaque action",
];

type Etape =
  | "mdp"
  | "double_configuration"
  | "double_verification"
  | "verification"
  | "activation"
  | "codes"
  | "avertissement";

const TITRES: Record<Etape, string> = {
  mdp: "Connexion",
  double_configuration: "Définir le second mot de passe",
  double_verification: "Vérification du compte administrateur",
  verification: "Vérification en deux étapes",
  activation: "Activer la vérification en deux étapes",
  codes: "Codes de secours",
  avertissement: "Code de secours utilisé",
};

function grouper(secret: string): string {
  return secret.replace(/(.{4})/g, "$1 ").trim();
}

export default function Connexion() {
  useTitre("Connexion");

  const {
    utilisateur,
    connecter,
    expiree,
    demarrerActivation,
    confirmerActivation,
    verifierSecondFacteur,
    configurerMotDePasseSecondaire,
    verifierMotDePasseSecondaire,
    annulerMotDePasseSecondaire,
    terminerConnexion,
    annulerSecondFacteur,
  } = useAuth();

  const lieu = useLocation();
  const depuis =
    (lieu.state as { depuis?: string } | null)?.depuis ??
    "/interne";

  const [etape, setEtape] = useState<Etape>("mdp");
  const [identifiant, setIdentifiant] = useState("");
  const [motDePasse, setMotDePasse] = useState("");
  const [visible, setVisible] = useState(false);
  const [motDePasseSecondaire, setMotDePasseSecondaire] = useState("");
  const [confirmationSecondaire, setConfirmationSecondaire] = useState("");
  const [visibleSecondaire, setVisibleSecondaire] = useState(false);
  const [code, setCode] = useState("");
  const [secours, setSecours] = useState(false);
  const [activation, setActivation] = useState<Activation | null>(null);
  const [codesSecours, setCodesSecours] = useState<string[]>([]);
  const [restants, setRestants] = useState(0);
  const [conserve, setConserve] = useState(false);
  const [copie, setCopie] = useState(false);
  const [erreur, setErreur] = useState("");
  const [envoi, setEnvoi] = useState(false);
  const [secoue, setSecoue] = useState(false);

  const champMotDePasse = useRef<HTMLInputElement>(null);
  const champCode = useRef<HTMLInputElement>(null);

  if (utilisateur) {
    return <Navigate to={depuis} replace />;
  }

  function echec(message: string) {
    setErreur(message);
    setSecoue(true);
  }

  async function soumettre(
    evenement: FormEvent<HTMLFormElement>,
  ) {
    evenement.preventDefault();

    if (!identifiant.trim() || !motDePasse) {
      echec("Renseignez l'identifiant et le mot de passe.");
      return;
    }

    setEnvoi(true);
    setErreur("");

    try {
      const suite = await connecter(
        identifiant.trim(),
        motDePasse,
      );

      setMotDePasse("");

      if (suite === "double_configuration") {
        setEtape("double_configuration");
      } else if (suite === "double_verification") {
        setEtape("double_verification");
      } else if (suite === "verification") {
        setEtape("verification");
      } else if (suite === "activation") {
        setEtape("activation");
        setActivation(await demarrerActivation());
      }
    } catch (e) {
      echec(
        e instanceof Error
          ? e.message
          : "Connexion impossible.",
      );

      setMotDePasse("");
      champMotDePasse.current?.focus();
    } finally {
      setEnvoi(false);
    }
  }

  async function configurerSecondaire(
    evenement: FormEvent<HTMLFormElement>,
  ) {
    evenement.preventDefault();

    if (!motDePasseSecondaire || !confirmationSecondaire) {
      echec("Saisissez et confirmez votre second mot de passe.");
      return;
    }

    if (
      motDePasseSecondaire.length < 4 ||
      motDePasseSecondaire.length > 12
    ) {
      echec("Le second mot de passe doit contenir entre 4 et 12 caractères.");
      return;
    }

    if (motDePasseSecondaire !== confirmationSecondaire) {
      echec("Les deux mots de passe secondaires ne sont pas identiques.");
      return;
    }

    setEnvoi(true);
    setErreur("");

    try {
      await configurerMotDePasseSecondaire(
        motDePasseSecondaire,
        confirmationSecondaire,
      );
    } catch (e) {
      echec(
        e instanceof Error
          ? e.message
          : "La configuration du second mot de passe a échoué.",
      );
    } finally {
      setEnvoi(false);
    }
  }

  async function verifierSecondaire(
    evenement: FormEvent<HTMLFormElement>,
  ) {
    evenement.preventDefault();

    if (!motDePasseSecondaire) {
      echec("Saisissez votre second mot de passe.");
      return;
    }

    setEnvoi(true);
    setErreur("");

    try {
      await verifierMotDePasseSecondaire(motDePasseSecondaire);
      setMotDePasseSecondaire("");
    } catch (e) {
      echec(
        e instanceof Error
          ? e.message
          : "La vérification du second mot de passe a échoué.",
      );
      setMotDePasseSecondaire("");
    } finally {
      setEnvoi(false);
    }
  }

  async function verifier(
    evenement: FormEvent<HTMLFormElement>,
  ) {
    evenement.preventDefault();

    const valeur = code.trim();

    if (!valeur) {
      echec(
        secours
          ? "Saisissez un code de secours."
          : "Saisissez le code à 6 chiffres.",
      );
      return;
    }

    setEnvoi(true);
    setErreur("");

    try {
      const reste = await verifierSecondFacteur(
        valeur,
        secours,
      );

      if (reste !== null) {
        setRestants(reste);
        setEtape("avertissement");
        setCode("");
      }
    } catch (e) {
      echec(
        e instanceof Error
          ? e.message
          : "Vérification impossible.",
      );

      setCode("");
      champCode.current?.focus();
    } finally {
      setEnvoi(false);
    }
  }

  async function confirmer(
    evenement: FormEvent<HTMLFormElement>,
  ) {
    evenement.preventDefault();

    const valeur = code.trim();

    if (!valeur) {
      echec(
        "Saisissez le code à 6 chiffres affiché par votre application.",
      );
      return;
    }

    setEnvoi(true);
    setErreur("");

    try {
      const codes = await confirmerActivation(valeur);

      setCodesSecours(codes);
      setCode("");
      setConserve(false);
      setCopie(false);
      setEtape("codes");
    } catch (e) {
      echec(
        e instanceof Error
          ? e.message
          : "Activation impossible.",
      );

      setCode("");
      champCode.current?.focus();
    } finally {
      setEnvoi(false);
    }
  }

  async function copier() {
    try {
      await navigator.clipboard.writeText(
        codesSecours.join("\n"),
      );
      setCopie(true);
    } catch {
      setErreur(
        "Copie impossible : recopiez les codes à la main.",
      );
    }
  }

  async function retour() {
    await annulerSecondFacteur();

    setEtape("mdp");
    setCode("");
    setSecours(false);
    setActivation(null);
    setErreur("");
    setCodesSecours([]);
    setConserve(false);
    setCopie(false);
  }

  async function retourDoubleSecondaire() {
    await annulerMotDePasseSecondaire();

    setEtape("mdp");
    setMotDePasseSecondaire("");
    setConfirmationSecondaire("");
    setVisibleSecondaire(false);
    setErreur("");
  }

  const champsCode = (
    <div className="champ">
      <label htmlFor="code">
        {etape === "verification" && secours
          ? "Code de secours"
          : "Code à 6 chiffres"}
      </label>

      <input
        id="code"
        name="code"
        ref={champCode}
        value={code}
        onChange={(e) => setCode(e.target.value)}
        autoComplete={
          etape === "verification" && secours
            ? "off"
            : "one-time-code"
        }
        inputMode={
          etape === "verification" && secours
            ? "text"
            : "numeric"
        }
        maxLength={
          etape === "verification" && secours
            ? 16
            : 8
        }
        autoFocus
      />
    </div>
  );

  return (
    <div className="connexion">
      <aside className="connexion-visuel">
        <div className="hero-orbes" aria-hidden="true">
          <span />
          <span />
        </div>

        <div className="connexion-visuel-interne">
          <p className="hero-sur monte">Espace interne</p>

          <h1
            className="monte"
            style={{ animationDelay: "80ms" }}
          >
            Le référentiel de l'APMF, à portée de main
          </h1>

          <ul className="points">
            {POINTS.map((p, i) => (
              <li
                key={p}
                className="monte"
                style={{
                  animationDelay: `${200 + i * 120}ms`,
                }}
              >
                <svg
                  viewBox="0 0 24 24"
                  width="20"
                  height="20"
                  aria-hidden="true"
                >
                  <circle
                    cx="12"
                    cy="12"
                    r="10"
                    fill="rgba(255,255,255,0.16)"
                  />
                  <path
                    d="M7.5 12.5l3 3 6-6.5"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="2"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                  />
                </svg>
                {p}
              </li>
            ))}
          </ul>
        </div>
      </aside>

      <div className="connexion-zone">
        <div
          className={`carte-connexion monte ${
            secoue ? "secoue" : ""
          }`}
          onAnimationEnd={(e) => {
            if (e.animationName === "secoue") {
              setSecoue(false);
            }
          }}
        >
          <h2>{TITRES[etape]}</h2>

          {etape === "mdp" && (
            <p className="connexion-aide">
              Accès réservé aux agents habilités de l'APMF.
            </p>
          )}

          {etape === "mdp" && expiree && (
            <p className="avertissement" role="status">
              Votre session a expiré. Reconnectez-vous pour
              continuer.
            </p>
          )}

          {erreur && (
            <p className="erreur" role="alert">
              {erreur}
            </p>
          )}

          {etape === "mdp" && (
            <>
              <form onSubmit={soumettre} noValidate>
                <div className="champ">
                  <label htmlFor="identifiant">
                    Identifiant
                  </label>

                  <input
                    id="identifiant"
                    name="username"
                    autoComplete="username"
                    maxLength={150}
                    value={identifiant}
                    onChange={(e) =>
                      setIdentifiant(e.target.value)
                    }
                    autoFocus
                  />
                </div>

                <div className="champ">
                  <label htmlFor="mdp">Mot de passe</label>

                  <div className="mdp">
                    <input
                      id="mdp"
                      name="password"
                      ref={champMotDePasse}
                      type={visible ? "text" : "password"}
                      autoComplete="current-password"
                      maxLength={128}
                      value={motDePasse}
                      onChange={(e) =>
                        setMotDePasse(e.target.value)
                      }
                    />

                    <button
                      type="button"
                      aria-controls="mdp"
                      aria-pressed={visible}
                      onClick={() => setVisible((v) => !v)}
                    >
                      {visible ? "Masquer" : "Afficher"}
                    </button>
                  </div>
                </div>

                <button
                  type="submit"
                  className="bouton-plein"
                  disabled={envoi}
                >
                  {envoi && (
                    <span
                      className="chargeur"
                      aria-hidden="true"
                    />
                  )}
                  {envoi ? "Connexion…" : "Se connecter"}
                </button>
              </form>

              <p className="connexion-note">
                Votre session se ferme après 30 minutes
                d'inactivité. Après plusieurs tentatives
                échouées, le compte est temporairement
                verrouillé.
              </p>
            </>
          )}

          {etape === "double_configuration" && (
            <>
              <p className="connexion-aide">
                Pour sécuriser ce compte administrateur, définissez un
                second mot de passe différent de votre mot de passe habituel.
                Vous devrez le saisir à chaque connexion.
              </p>

              <form onSubmit={configurerSecondaire} noValidate>
                <div className="champ">
                  <label htmlFor="mdp-secondaire">
                    Second mot de passe
                  </label>

                  <div className="mdp">
                    <input
                      id="mdp-secondaire"
                      name="nouveau"
                      type={visibleSecondaire ? "text" : "password"}
                      autoComplete="new-password"
                      minLength={4} maxLength={12}
                      value={motDePasseSecondaire}
                      onChange={(e) => setMotDePasseSecondaire(e.target.value)}
                      autoFocus
                    />

                    <button
                      type="button"
                      aria-controls="mdp-secondaire"
                      aria-pressed={visibleSecondaire}
                      onClick={() => setVisibleSecondaire((v) => !v)}
                    >
                      {visibleSecondaire ? "Masquer" : "Afficher"}
                    </button>
                  </div>
                </div>

                <div className="champ">
                  <label htmlFor="confirmation-secondaire">
                    Confirmer le second mot de passe
                  </label>

                  <input
                    id="confirmation-secondaire"
                    name="confirmation"
                    type={visibleSecondaire ? "text" : "password"}
                    autoComplete="new-password"
                    minLength={4} maxLength={12}
                    value={confirmationSecondaire}
                    onChange={(e) => setConfirmationSecondaire(e.target.value)}
                  />
                </div>

                <ul className="regles-mdp">
                  <li>Entre 4 et 12 caractères</li>
                  <li>Différent du mot de passe habituel</li>
                  <li>Évitez un mot de passe courant ou facile à deviner</li>
                </ul>

                <button
                  type="submit"
                  className="bouton-plein"
                  disabled={envoi}
                >
                  {envoi && <span className="chargeur" aria-hidden="true" />}
                  {envoi ? "Enregistrement…" : "Enregistrer et continuer"}
                </button>
              </form>

              <div className="mfa-actions">
                <button
                  type="button"
                  className="mfa-lien"
                  onClick={retourDoubleSecondaire}
                >
                  Retour
                </button>
              </div>
            </>
          )}

          {etape === "double_verification" && (
            <>
              <p className="connexion-aide">
                Votre mot de passe habituel a été accepté.
                Saisissez maintenant votre second mot de passe administrateur
                pour terminer la connexion.
              </p>

              <form onSubmit={verifierSecondaire} noValidate>
                <div className="champ">
                  <label htmlFor="verification-secondaire">
                    Second mot de passe
                  </label>

                  <div className="mdp">
                    <input
                      id="verification-secondaire"
                      name="password"
                      type={visibleSecondaire ? "text" : "password"}
                      autoComplete="off"
                      maxLength={128}
                      value={motDePasseSecondaire}
                      onChange={(e) => setMotDePasseSecondaire(e.target.value)}
                      autoFocus
                    />

                    <button
                      type="button"
                      aria-controls="verification-secondaire"
                      aria-pressed={visibleSecondaire}
                      onClick={() => setVisibleSecondaire((v) => !v)}
                    >
                      {visibleSecondaire ? "Masquer" : "Afficher"}
                    </button>
                  </div>
                </div>

                <button
                  type="submit"
                  className="bouton-plein"
                  disabled={envoi || !motDePasseSecondaire}
                >
                  {envoi && <span className="chargeur" aria-hidden="true" />}
                  {envoi ? "Vérification…" : "Vérifier et me connecter"}
                </button>
              </form>

              <div className="mfa-actions">
                <button
                  type="button"
                  className="mfa-lien"
                  onClick={retourDoubleSecondaire}
                >
                  Retour
                </button>
              </div>
            </>
          )}

          {etape === "verification" && (
            <>
              <p className="connexion-aide">
                {secours
                  ? "Saisissez l'un de vos codes de secours. Chaque code ne sert qu'une fois."
                  : "Saisissez le code à 6 chiffres affiché par votre application d'authentification."}
              </p>

              <form onSubmit={verifier} noValidate>
                {champsCode}

                <button
                  type="submit"
                  className="bouton-plein"
                  disabled={envoi}
                >
                  {envoi && (
                    <span
                      className="chargeur"
                      aria-hidden="true"
                    />
                  )}
                  {envoi ? "Vérification…" : "Vérifier"}
                </button>
              </form>

              <div className="mfa-actions">
                <button
                  type="button"
                  className="mfa-lien"
                  onClick={() => {
                    setSecours((s) => !s);
                    setCode("");
                    setErreur("");
                  }}
                >
                  {secours
                    ? "Utiliser mon application d'authentification"
                    : "Utiliser un code de secours"}
                </button>

                <button
                  type="button"
                  className="mfa-lien"
                  onClick={retour}
                >
                  Retour
                </button>
              </div>
            </>
          )}

          {etape === "activation" && (
            <>
              <p className="connexion-aide">
                Votre compte administrateur exige une
                vérification en deux étapes.
              </p>

              {!activation && !erreur && (
                <p role="status">
                  Préparation de l'activation…
                </p>
              )}

              {activation && (
                <>
                  <ol className="mfa-etapes">
                    <li>
                      Installez une application
                      d'authentification (FreeOTP, Google
                      Authenticator, Microsoft Authenticator…).
                    </li>
                    <li>
                      Scannez le QR code, ou saisissez la clé
                      ci-dessous.
                    </li>
                    <li>
                      Saisissez le code à 6 chiffres affiché.
                    </li>
                  </ol>

                  <div className="mfa-qr">
                    <img
                      src={activation.qr}
                      width={200}
                      height={200}
                      alt="QR code à scanner avec votre application d'authentification"
                    />
                  </div>

                  <p>Clé de configuration manuelle :</p>
                  <p className="mfa-secret">
                    {grouper(activation.secret)}
                  </p>

                  <form onSubmit={confirmer} noValidate>
                    {champsCode}

                    <button
                      type="submit"
                      className="bouton-plein"
                      disabled={envoi}
                    >
                      {envoi && (
                        <span
                          className="chargeur"
                          aria-hidden="true"
                        />
                      )}
                      {envoi
                        ? "Activation…"
                        : "Activer et me connecter"}
                    </button>
                  </form>
                </>
              )}

              <div className="mfa-actions">
                <button
                  type="button"
                  className="mfa-lien"
                  onClick={retour}
                >
                  Retour
                </button>
              </div>
            </>
          )}

          {etape === "codes" && (
            <>
              <p className="connexion-aide">
                Conservez ces 10 codes en lieu sûr
                (gestionnaire de mots de passe, coffre).
                Ils ne seront plus jamais affichés. Chaque
                code ne sert qu'une fois si vous perdez
                votre téléphone.
              </p>

              <ul
                className="mfa-codes"
                aria-label="Codes de secours"
              >
                {codesSecours.map((c) => (
                  <li key={c}>{c}</li>
                ))}
              </ul>

              <div className="mfa-actions">
                <button
                  type="button"
                  className="bouton bouton-secondaire"
                  onClick={copier}
                >
                  {copie ? "Codes copiés" : "Copier les codes"}
                </button>
              </div>

              <label className="mfa-case" htmlFor="conserve">
                <input
                  id="conserve"
                  type="checkbox"
                  checked={conserve}
                  onChange={(e) =>
                    setConserve(e.target.checked)
                  }
                />
                J'ai conservé ces codes en lieu sûr.
              </label>

              <button
                type="button"
                className="bouton-plein"
                disabled={
                  !conserve || codesSecours.length !== 10
                }
                onClick={terminerConnexion}
              >
                Continuer
              </button>
            </>
          )}

          {etape === "avertissement" && (
            <>
              <p className="avertissement" role="status">
                {restants > 0
                  ? `Il vous reste ${restants} code${restants > 1 ? "s" : ""} de secours.`
                  : "Vous n'avez plus de code de secours."}{" "}
                Si vous avez perdu votre téléphone, faites
                réinitialiser votre second facteur par
                l'administrateur système.
              </p>

              <button
                type="button"
                className="bouton-plein"
                onClick={terminerConnexion}
              >
                Continuer
              </button>
            </>
          )}
        </div>
      </div>
    </div>
  );
}