import { cookie, ErreurApi, EVENEMENT_SESSION } from "./api";
import type {
  DetailRubrique,
  IndexReferentiels,
  ElementReferentiel,
} from "./typesReferentiels";

function messageErreur(statut: number, donnees: unknown): string {
  if (statut === 401 || statut === 403) {
    return "Vous ne disposez pas des droits nécessaires pour cette action.";
  }

  if (donnees && typeof donnees === "object") {
    const objet = donnees as Record<string, unknown>;

    if (typeof objet.detail === "string") {
      return objet.detail;
    }

    const champs = Object.entries(objet)
      .map(([nom, valeur]) => {
        const texte = Array.isArray(valeur)
          ? valeur.map(String).join(", ")
          : String(valeur);

        return `${nom} : ${texte}`;
      })
      .join(" · ");

    if (champs) return champs;
  }

  return "Une erreur est survenue lors de la communication avec le serveur.";
}

async function verifier(reponse: Response): Promise<Response> {
  if (reponse.ok) return reponse;

  if (reponse.status === 401 || reponse.status === 403) {
    window.dispatchEvent(new Event(EVENEMENT_SESSION));
  }

  let donnees: unknown = null;

  try {
    donnees = await reponse.json();
  } catch {
    donnees = null;
  }

  throw new ErreurApi(reponse.status, messageErreur(reponse.status, donnees));
}

async function lire<T>(chemin: string, signal?: AbortSignal): Promise<T> {
  const reponse = await verifier(
    await fetch(chemin, {
      method: "GET",
      credentials: "same-origin",
      headers: { Accept: "application/json" },
      signal,
    }),
  );

  return (await reponse.json()) as T;
}

async function modifier(
  chemin: string,
  methode: "POST" | "PATCH",
  donnees: Record<string, unknown> = {},
): Promise<unknown> {
  if (!cookie("csrftoken")) {
    await fetch("/api/auth/csrf/", {
      credentials: "same-origin",
    });
  }

  const reponse = await verifier(
    await fetch(chemin, {
      method: methode,
      credentials: "same-origin",
      headers: {
        Accept: "application/json",
        "Content-Type": "application/json",
        "X-CSRFToken": cookie("csrftoken"),
      },
      body: JSON.stringify(donnees),
    }),
  );

  return (await reponse.json()) as unknown;
}

function cheminRubrique(slug: string): string {
  return `/api/referentiels/${encodeURIComponent(slug)}/`;
}

export const apiReferentiels = {
  index: (signal?: AbortSignal) =>
    lire<IndexReferentiels>("/api/referentiels/", signal),

  rubrique: (slug: string, signal?: AbortSignal) =>
    lire<DetailRubrique>(cheminRubrique(slug), signal),

  creer: (slug: string, donnees: Record<string, unknown>) =>
    modifier(cheminRubrique(slug), "POST", donnees),

  modifier: (
    slug: string,
    id: number,
    donnees: Record<string, unknown>,
  ) =>
    modifier(
      `${cheminRubrique(slug)}${id}/`,
      "PATCH",
      donnees,
    ),

  changerActivation: (
    slug: string,
    element: ElementReferentiel,
    actif: boolean,
  ) =>
    modifier(
      `${cheminRubrique(slug)}${element.id}/${actif ? "reactiver" : "desactiver"}/`,
      "POST",
    ),
};