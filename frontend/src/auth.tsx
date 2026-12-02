import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from "react";
import type { ReactNode } from "react";
import { Navigate, useLocation } from "react-router-dom";
import { api, envoyer, ErreurApi, EVENEMENT_SESSION } from "./api";
import { Chargement } from "./composants";
import type { Profil } from "./typesInterne";

export type EtapeConnexion =
  | "ok"
  | "verification"
  | "activation"
  | "double_configuration"
  | "double_verification";

export interface Activation {
  secret: string;
  qr: string;
  emetteur: string;
  compte: string;
}

interface ReponseSecondFacteur {
  profil: Profil;
  codes_secours?: string[];
  codes_secours_restants?: number | null;
}

interface Contexte {
  utilisateur: Profil | null;
  chargement: boolean;
  expiree: boolean;
  connecter: (
    identifiant: string,
    motDePasse: string,
  ) => Promise<EtapeConnexion>;
  configurerMotDePasseSecondaire: (
    nouveau: string,
    confirmation: string,
  ) => Promise<void>;
  verifierMotDePasseSecondaire: (motDePasse: string) => Promise<void>;
  annulerMotDePasseSecondaire: () => Promise<void>;
  demarrerActivation: () => Promise<Activation>;
  confirmerActivation: (code: string) => Promise<string[]>;
  verifierSecondFacteur: (
    valeur: string,
    secours: boolean,
  ) => Promise<number | null>;
  terminerConnexion: () => void;
  annulerSecondFacteur: () => Promise<void>;
  deconnecter: () => Promise<void>;
  mettreAJourPhoto: (photo_url: string | null) => void;
}

const ContexteAuth = createContext<Contexte | null>(null);

const MESSAGES_CONNEXION: Record<number, string> = {
  400: "Renseignez l'identifiant et le mot de passe.",
  401: "Identifiant ou mot de passe incorrect.",
  403: "La vérification de sécurité a échoué. Rechargez la page puis réessayez.",
  429: "Trop de tentatives échouées : réessayez dans quelques minutes.",
  0: "Le service est momentanément indisponible.",
};

const MESSAGES_MFA: Record<number, string> = {
  400: "Saisissez le code à 6 chiffres (ou un code de secours).",
  401: "Code incorrect.",
  403: "La vérification de sécurité a échoué. Rechargez la page puis réessayez.",
  410: "La vérification a expiré : reconnectez-vous.",
  429: "Trop de tentatives échouées : réessayez dans quelques minutes.",
  0: "Le service est momentanément indisponible.",
};

async function appelerMfa<T>(
  chemin: string,
  corps: unknown,
): Promise<T> {
  try {
    const reponse = await envoyer<T>(chemin, corps);

    if (!reponse) {
      throw new Error(MESSAGES_MFA[0]);
    }

    return reponse;
  } catch (erreur) {
    if (erreur instanceof ErreurApi) {
      throw new Error(
        MESSAGES_MFA[erreur.statut] ?? MESSAGES_MFA[0],
      );
    }

    throw erreur instanceof Error
      ? erreur
      : new Error(MESSAGES_MFA[0]);
  }
}

export function AuthProvider({
  children,
}: {
  children: ReactNode;
}) {
  const [utilisateur, setUtilisateur] = useState<Profil | null>(null);
  const [enAttente, setEnAttente] = useState<Profil | null>(null);
  const [chargement, setChargement] = useState(true);
  const [expiree, setExpiree] = useState(false);

  // Au démarrage, rechercher une session déjà ouverte.
  useEffect(() => {
    let actif = true;

    api
      .moi()
      .then((profil) => {
        if (actif) {
          setUtilisateur(profil);
        }
      })
      .catch(() => {
        if (actif) {
          setUtilisateur(null);
        }
      })
      .finally(() => {
        if (actif) {
          setChargement(false);
        }
      });

    return () => {
      actif = false;
    };
  }, []);

  // Une route interne peut signaler une session expirée.
  useEffect(() => {
    const verifier = () => {
      api
        .moi()
        .then((profil) => {
          setUtilisateur(profil);
          setExpiree(false);
        })
        .catch(() => {
          setUtilisateur(null);
          setExpiree(true);
        });
    };

    window.addEventListener(EVENEMENT_SESSION, verifier);

    return () => {
      window.removeEventListener(EVENEMENT_SESSION, verifier);
    };
  }, []);

  const connecter = useCallback(
    async (
      identifiant: string,
      motDePasse: string,
    ): Promise<EtapeConnexion> => {
      try {
        const reponse = await envoyer<
          | Profil
          | { mfa: "verification" | "activation" }
          | { double_mdp: "verification" | "configuration" }
        >("/api/auth/login/", {
          username: identifiant,
          password: motDePasse,
        });

        if (!reponse) {
          throw new Error(MESSAGES_CONNEXION[0]);
        }

        if ("double_mdp" in reponse) {
          return reponse.double_mdp === "configuration"
            ? "double_configuration"
            : "double_verification";
        }

        if ("mfa" in reponse) {
          return reponse.mfa;
        }

        setUtilisateur(reponse);
        setEnAttente(null);
        setExpiree(false);

        return "ok";
      } catch (erreur) {
        if (erreur instanceof ErreurApi) {
          throw new Error(
            MESSAGES_CONNEXION[erreur.statut] ??
              MESSAGES_CONNEXION[0],
          );
        }

        throw erreur instanceof Error
          ? erreur
          : new Error(MESSAGES_CONNEXION[0]);
      }
    },
    [],
  );

  const configurerMotDePasseSecondaire = useCallback(
    async (nouveau: string, confirmation: string): Promise<void> => {
      const reponse = await envoyer<Profil>(
        "/api/auth/mot-de-passe-secondaire/configurer/",
        { nouveau, confirmation },
      );

      if (!reponse) {
        throw new Error("La configuration du second mot de passe a échoué.");
      }

      setUtilisateur(reponse);
      setEnAttente(null);
      setExpiree(false);
    },
    [],
  );

  const verifierMotDePasseSecondaire = useCallback(
    async (motDePasse: string): Promise<void> => {
      const reponse = await envoyer<Profil>(
        "/api/auth/mot-de-passe-secondaire/verifier/",
        { password: motDePasse },
      );

      if (!reponse) {
        throw new Error("La vérification du second mot de passe a échoué.");
      }

      setUtilisateur(reponse);
      setEnAttente(null);
      setExpiree(false);
    },
    [],
  );

  const annulerMotDePasseSecondaire = useCallback(async () => {
    try {
      await envoyer("/api/auth/mot-de-passe-secondaire/annuler/");
    } catch {
      // L'état d'attente expire également côté serveur après cinq minutes.
    }
  }, []);

  const demarrerActivation = useCallback(
    () =>
      appelerMfa<Activation>(
        "/api/auth/mfa/activation/",
        {},
      ),
    [],
  );

  const confirmerActivation = useCallback(
    async (code: string): Promise<string[]> => {
      const reponse = await appelerMfa<ReponseSecondFacteur>(
        "/api/auth/mfa/activation/confirmer/",
        { code },
      );

      setEnAttente(reponse.profil);

      return reponse.codes_secours ?? [];
    },
    [],
  );

  const verifierSecondFacteur = useCallback(
    async (
      valeur: string,
      secours: boolean,
    ): Promise<number | null> => {
      const reponse = await appelerMfa<ReponseSecondFacteur>(
        "/api/auth/mfa/verifier/",
        secours
          ? { code_secours: valeur }
          : { code: valeur },
      );

      const restants = reponse.codes_secours_restants ?? null;

      if (restants !== null) {
        setEnAttente(reponse.profil);
        return restants;
      }

      setUtilisateur(reponse.profil);
      setEnAttente(null);
      setExpiree(false);

      return null;
    },
    [],
  );

  const terminerConnexion = useCallback(() => {
    if (enAttente) {
      setUtilisateur(enAttente);
      setEnAttente(null);
      setExpiree(false);
    }
  }, [enAttente]);

  const annulerSecondFacteur = useCallback(async () => {
    try {
      await envoyer("/api/auth/mfa/annuler/");
    } catch {
      // L'attente côté serveur expire également après quelques minutes.
    }

    setEnAttente(null);
  }, []);

  const deconnecter = useCallback(async () => {
    try {
      await envoyer("/api/auth/logout/");
    } catch {
      // La session React locale est fermée dans tous les cas.
    }

    setUtilisateur(null);
    setEnAttente(null);
    setExpiree(false);
  }, []);

  const mettreAJourPhoto = useCallback((photo_url: string | null) => {
    // Forcer le rechargement lorsque le fichier est remplacé à la même adresse.
    const photoActualisee = photo_url
      ? `${photo_url}${photo_url.includes("?") ? "&" : "?"}v=${Date.now()}`
      : null;

    setUtilisateur((actuel) =>
      actuel ? { ...actuel, photo_url: photoActualisee } : actuel,
    );
  }, []);

  const valeur = useMemo(
    () => ({
      utilisateur,
      chargement,
      expiree,
      connecter,
      configurerMotDePasseSecondaire,
      verifierMotDePasseSecondaire,
      annulerMotDePasseSecondaire,
      demarrerActivation,
      confirmerActivation,
      verifierSecondFacteur,
      terminerConnexion,
      annulerSecondFacteur,
      deconnecter,
      mettreAJourPhoto,
    }),
    [
      utilisateur,
      chargement,
      expiree,
      connecter,
      configurerMotDePasseSecondaire,
      verifierMotDePasseSecondaire,
      annulerMotDePasseSecondaire,
      demarrerActivation,
      confirmerActivation,
      verifierSecondFacteur,
      terminerConnexion,
      annulerSecondFacteur,
      deconnecter,
      mettreAJourPhoto,
    ],
  );

  return (
    <ContexteAuth.Provider value={valeur}>
      {children}
    </ContexteAuth.Provider>
  );
}

export function useAuth(): Contexte {
  const contexte = useContext(ContexteAuth);

  if (!contexte) {
    throw new Error(
      "useAuth doit être utilisé dans AuthProvider.",
    );
  }

  return contexte;
}

/** Les routes internes ne s'affichent que pour un utilisateur connecté. */
export function RouteProtegee({
  children,
}: {
  children: ReactNode;
}) {
  const { utilisateur, chargement } = useAuth();
  const lieu = useLocation();

  if (chargement) {
    return (
      <div className="conteneur contenu">
        <Chargement texte="Vérification de la session…" />
      </div>
    );
  }

  if (!utilisateur) {
    return (
      <Navigate
        to="/connexion"
        replace
        state={{ depuis: lieu.pathname }}
      />
    );
  }

  return <>{children}</>;
}