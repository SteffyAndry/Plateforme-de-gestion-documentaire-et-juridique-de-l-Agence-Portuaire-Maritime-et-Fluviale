import { cookie, ErreurApi, EVENEMENT_SESSION } from "./api";
import type { Notif, PageNotifs } from "./typesNotifications";

/** Émis après une lecture : la cloche et les pages se rafraîchissent. */
export const EVENEMENT_NOTIFICATIONS = "jdoc:notifications";

async function appeler<T>(
  chemin: string,
  methode: "GET" | "POST",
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
  if (!reponse.ok) {
    if (reponse.status === 401 || reponse.status === 403) {
      window.dispatchEvent(new Event(EVENEMENT_SESSION));
    }
    throw new ErreurApi(
      reponse.status,
      reponse.status === 404
        ? "Notification introuvable."
        : reponse.status === 401 || reponse.status === 403
          ? "Session expirée ou accès refusé."
          : "Les notifications sont momentanément indisponibles.",
    );
  }
  return (await reponse.json()) as T;
}

function prevenir() {
  window.dispatchEvent(new Event(EVENEMENT_NOTIFICATIONS));
}

export const apiN = {
  compteur: (signal?: AbortSignal) =>
    appeler<{ non_lues: number }>("/api/notifications/compteur/", "GET", undefined, signal),
  liste: (params: { taille?: number; page?: number; nonLues?: boolean }, signal?: AbortSignal) => {
    const url = new URLSearchParams();
    if (params.taille) url.set("taille", String(params.taille));
    if (params.page && params.page > 1) url.set("page", String(params.page));
    if (params.nonLues) url.set("lue", "false");
    const requete = url.toString();
    return appeler<PageNotifs>(`/api/notifications/${requete ? `?${requete}` : ""}`, "GET", undefined, signal);
  },
  lire: async (id: number) => {
    const reponse = await appeler<{ notification: Notif; non_lues: number }>(
      `/api/notifications/${id}/lue/`,
      "POST",
      {},
    );
    prevenir();
    return reponse;
  },
  toutLire: async () => {
    const reponse = await appeler<{ marquees: number; non_lues: number }>(
      "/api/notifications/tout-lire/",
      "POST",
      {},
    );
    prevenir();
    return reponse;
  },
};