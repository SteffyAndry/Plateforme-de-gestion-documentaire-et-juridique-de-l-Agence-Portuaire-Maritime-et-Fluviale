import { cookie, EVENEMENT_SESSION } from "./api";
import type {
  OptionsUtilisateurs,
  PageUtilisateurs,
  ReponseLien,
  Utilisateur,
} from "./typesUtilisateurs";

function textes(valeur: unknown): string[] {
  if (typeof valeur === "string") return [valeur];
  if (Array.isArray(valeur)) return valeur.flatMap(textes);
  if (valeur && typeof valeur === "object") {
    return Object.values(valeur as Record<string, unknown>).flatMap(textes);
  }
  return [];
}

export class ErreurFormulaire extends Error {
  statut: number;
  brut: unknown;
  constructor(statut: number, message: string, brut: unknown = null) {
    super(message);
    this.statut = statut;
    this.brut = brut;
  }
  /** Tous les messages d'un champ (le serveur peut en renvoyer plusieurs). */
  messages(champ: string): string[] {
    if (!this.brut || typeof this.brut !== "object") return [];
    return textes((this.brut as Record<string, unknown>)[champ]);
  }
  /** Premier message de chaque champ en erreur. */
  champs(): Record<string, string> {
    const sortie: Record<string, string> = {};
    if (this.brut && typeof this.brut === "object") {
      for (const cle of Object.keys(this.brut as object)) {
        if (cle === "detail") continue;
        const premier = textes((this.brut as Record<string, unknown>)[cle])[0];
        if (premier) sortie[cle] = premier;
      }
    }
    return sortie;
  }
}

function messagePar(statut: number, brut: unknown, interne: boolean): string {
  const detail =
    brut && typeof brut === "object" && "detail" in brut
      ? String((brut as { detail: unknown }).detail)
      : "";
  if (statut === 400) return detail || "Le formulaire contient des erreurs : corrigez les champs signalés.";
  if (statut === 401 || statut === 403) {
    return interne ? "Accès refusé : cette page est réservée à l'administrateur applicatif." : "Accès refusé.";
  }
  if (statut === 404) return "Compte introuvable.";
  if (statut === 429) return "Trop de requêtes : réessayez dans un instant.";
  return "Le service est momentanément indisponible.";
}

async function appeler<T>(
  methode: "GET" | "POST" | "PATCH",
  chemin: string,
  corps?: unknown,
  interne = true,
  signal?: AbortSignal,
): Promise<T> {
  const entetes: Record<string, string> = { Accept: "application/json" };
  if (methode !== "GET") {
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
    if (interne && (reponse.status === 401 || reponse.status === 403)) {
      window.dispatchEvent(new Event(EVENEMENT_SESSION));
    }
    throw new ErreurFormulaire(reponse.status, messagePar(reponse.status, brut, interne), brut);
  }
  return brut as T;
}


async function appelerFichier(
  chemin: string,
  fichier: File,
): Promise<{ detail: string; photo_url: string | null }> {
  if (!cookie("csrftoken")) {
    await fetch("/api/auth/csrf/", { credentials: "same-origin" });
  }

  const corps = new FormData();
  corps.append("photo", fichier);

  const reponse = await fetch(chemin, {
    method: "POST",
    credentials: "same-origin",
    headers: {
      Accept: "application/json",
      "X-CSRFToken": cookie("csrftoken"),
    },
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

    throw new ErreurFormulaire(
      reponse.status,
      messagePar(reponse.status, brut, true),
      brut,
    );
  }

  return brut as { detail: string; photo_url: string | null };
}

const BASE = "/api/admin/utilisateurs";

export const apiU = {
  options: (signal?: AbortSignal) =>
    appeler<OptionsUtilisateurs>("GET", `${BASE}/options/`, undefined, true, signal),
  liste: (params: Record<string, string>, signal?: AbortSignal) => {
    const url = new URLSearchParams(params).toString();
    return appeler<PageUtilisateurs>("GET", `${BASE}/${url ? `?${url}` : ""}`, undefined, true, signal);
  },
  detail: (id: number, signal?: AbortSignal) =>
    appeler<Utilisateur>("GET", `${BASE}/${id}/`, undefined, true, signal),
  creer: (charge: Record<string, unknown>) => appeler<ReponseLien>("POST", `${BASE}/`, charge),
  photo: (id: number, fichier: File) => appelerFichier(`${BASE}/${id}/photo/`, fichier),
  modifier: (id: number, charge: Record<string, unknown>) =>
    appeler<Utilisateur>("PATCH", `${BASE}/${id}/`, charge),
  roles: (id: number, roles: string[]) => appeler<Utilisateur>("POST", `${BASE}/${id}/roles/`, { roles }),
  desactiver: (id: number) => appeler<Utilisateur>("POST", `${BASE}/${id}/desactiver/`, {}),
  reactiver: (id: number) => appeler<Utilisateur>("POST", `${BASE}/${id}/reactiver/`, {}),
  deverrouiller: (id: number) => appeler<Utilisateur>("POST", `${BASE}/${id}/deverrouiller/`, {}),
  lien: (id: number) => appeler<ReponseLien>("POST", `${BASE}/${id}/lien/`, {}),
  supprimer: (id: number, motif: string) =>
    appeler<{ detail: string; session_terminee: boolean }>(
      "POST",
      `${BASE}/${id}/supprimer/`,
      { motif, confirmation: true },
    ),
  verifierLien: (uid: string, token: string) =>
    appeler<{ username: string; nom: string }>(
      "GET",
      `/api/auth/mot-de-passe/verifier/?uid=${encodeURIComponent(uid)}&token=${encodeURIComponent(token)}`,
      undefined,
      false,
    ),
  definirMotDePasse: (uid: string, token: string, nouveau: string) =>
    appeler<{ detail: string }>("POST", "/api/auth/mot-de-passe/definir/", { uid, token, nouveau }, false),
};