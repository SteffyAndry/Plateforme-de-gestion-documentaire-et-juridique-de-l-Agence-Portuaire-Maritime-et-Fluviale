import { cookie, EVENEMENT_SESSION } from "./api";
import { ErreurFormulaire } from "./apiUtilisateurs";

export interface Compte {
  username: string;
  nom: string;
  email: string;
  matricule: string;
  service: string | null;
  roles: string[];
  last_login: string | null;
  date_joined: string;
  mdp_change_le: string | null;
  date_expiration: string | null;
  photo_url?: string | null;
  mot_de_passe_secondaire_configure: boolean;
}

async function appeler<T>(
  methode: "GET" | "POST",
  chemin: string,
  corps?: unknown,
  signal?: AbortSignal,
): Promise<T> {
  const entetes: Record<string, string> = { Accept: "application/json" };
  if (methode === "POST") {
    if (!cookie("csrftoken")) await fetch("/api/auth/csrf/", { credentials: "same-origin" });
    entetes["Content-Type"] = "application/json";
    entetes["X-CSRFToken"] = cookie("csrftoken");
  }
  const reponse = await fetch(chemin, {
    method: methode,
    credentials: "same-origin",
    headers: entetes,
    body: corps === undefined ? undefined : JSON.stringify(corps),
    signal,
  });
  let brut: unknown = null;
  try {
    brut = await reponse.json();
  } catch {
    brut = null;
  }
  if (!reponse.ok) {
    if (reponse.status === 401 || reponse.status === 403) {
      window.dispatchEvent(new Event(EVENEMENT_SESSION));
    }
    const message =
      reponse.status === 400
        ? "Le formulaire contient des erreurs : corrigez les champs signalés."
        : reponse.status === 429
          ? "Trop de tentatives : réessayez dans une minute."
          : reponse.status === 401 || reponse.status === 403
            ? "Votre session a expiré : reconnectez-vous."
            : "Le service est momentanément indisponible.";
    throw new ErreurFormulaire(reponse.status, message, brut);
  }
  return brut as T;
}


async function appelerFichier(
  methode: "POST" | "DELETE",
  fichier?: File,
): Promise<{ detail: string; photo_url: string | null }> {
  if (!cookie("csrftoken")) {
    await fetch("/api/auth/csrf/", { credentials: "same-origin" });
  }

  const entetes: Record<string, string> = {
    Accept: "application/json",
    "X-CSRFToken": cookie("csrftoken"),
  };

  const corps = fichier ? new FormData() : undefined;
  if (corps && fichier) corps.append("photo", fichier);

  const reponse = await fetch("/api/auth/photo/", {
    method: methode,
    credentials: "same-origin",
    headers: entetes,
    body: corps,
  });

  let brut: unknown = null;
  try {
    brut = await reponse.json();
  } catch {
    brut = null;
  }

  if (!reponse.ok) {
    if (reponse.status === 401 || reponse.status === 403) {
      window.dispatchEvent(new Event(EVENEMENT_SESSION));
    }

    const detail =
      brut && typeof brut === "object" && "detail" in brut
        ? String((brut as { detail: unknown }).detail)
        : "";

    const message =
      reponse.status === 400
        ? "La photo est invalide. Vérifiez son format et sa taille."
        : reponse.status === 401 || reponse.status === 403
          ? "Votre session a expiré : reconnectez-vous."
          : "Impossible d'enregistrer la photo pour le moment.";

    throw new ErreurFormulaire(reponse.status, detail || message, brut);
  }

  return brut as { detail: string; photo_url: string | null };
}

export const apiC = {
  compte: (signal?: AbortSignal) => appeler<Compte>("GET", "/api/auth/compte/", undefined, signal),
  changerMotDePasse: (ancien: string, nouveau: string) =>
    appeler<{ detail: string }>("POST", "/api/auth/mot-de-passe/changer/", { ancien, nouveau }),
  changerMotDePasseSecondaire: (actuel: string, nouveau: string, confirmation: string) =>
    appeler<{ detail: string }>(
      "POST",
      "/api/auth/mot-de-passe-secondaire/changer/",
      { actuel, nouveau, confirmation },
    ),
  enregistrerPhoto: (fichier: File) => appelerFichier("POST", fichier),
  supprimerPhoto: () => appelerFichier("DELETE"),
};