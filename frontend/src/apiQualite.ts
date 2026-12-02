import { EVENEMENT_SESSION } from "./api";
import type { PageAnomalie, Synthese } from "./typesQualite";

async function lire<T>(chemin: string, signal?: AbortSignal): Promise<T> {
  const reponse = await fetch(chemin, {
    headers: { Accept: "application/json" },
    credentials: "same-origin",
    signal,
  });
  if (!reponse.ok) {
    if (reponse.status === 401 || reponse.status === 403) {
      window.dispatchEvent(new Event(EVENEMENT_SESSION));
    }
    throw new Error(
      reponse.status === 403
        ? "Cette page est réservée au Service juridique."
        : reponse.status === 404
          ? "Contrôle introuvable."
          : "Le service est momentanément indisponible.",
    );
  }
  return (await reponse.json()) as T;
}

export const apiQ = {
  synthese: (signal?: AbortSignal) => lire<Synthese>("/api/qualite/", signal),
  anomalie: (code: string, page: number, signal?: AbortSignal) =>
    lire<PageAnomalie>(
      `/api/qualite/${encodeURIComponent(code)}/${page > 1 ? `?page=${page}` : ""}`,
      signal,
    ),
};