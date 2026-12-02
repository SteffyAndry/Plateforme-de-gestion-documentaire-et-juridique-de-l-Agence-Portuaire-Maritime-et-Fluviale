import { cookie, ErreurApi, EVENEMENT_SESSION } from "./api";
import type { AutreTexte, ReponseRelations } from "./typesRelations";
import type {
  EtatWorkflow,
  FicheJuridiqueReponse,
  GroupeATraiter,
} from "./typesWorkflow";

function messageParDefaut(statut: number): string {
  if (statut === 401 || statut === 403) return "Vous n'avez pas le droit d'effectuer cette action.";
  if (statut === 404) return "Élément introuvable.";
  if (statut === 429) return "Trop de requêtes : réessayez dans un instant.";
  return "Le service est momentanément indisponible.";
}

/** Résume les erreurs de validation du serveur : « champ : message · champ : message ». */
function resumeErreurs(donnees: unknown): string {
  if (!donnees || typeof donnees !== "object") return "";
  const morceaux: string[] = [];
  for (const [cle, valeur] of Object.entries(donnees as Record<string, unknown>)) {
    if (cle === "detail") continue;
    const texte = Array.isArray(valeur) ? String(valeur[0] ?? "") : typeof valeur === "string" ? valeur : "";
    if (texte) morceaux.push(`${cle} : ${texte}`);
  }
  return morceaux.join(" · ");
}

async function appeler<T>(
  chemin: string,
  methode: "GET" | "POST" | "PUT" | "DELETE",
  corps?: unknown,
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
  let donnees: unknown = null;
  try {
    donnees = await reponse.json();
  } catch {
    donnees = null;
  }
  if (!reponse.ok) {
    if (reponse.status === 401 || reponse.status === 403) {
      window.dispatchEvent(new Event(EVENEMENT_SESSION));
    }
    const detail =
      donnees && typeof donnees === "object" && "detail" in donnees
        ? String((donnees as { detail: unknown }).detail)
        : "";
    const message =
      reponse.status === 400
        ? detail ||
          resumeErreurs(donnees) ||
          "Le formulaire contient des erreurs : corrigez les champs signalés."
        : messageParDefaut(reponse.status);
    throw new ErreurApi(reponse.status, message);
  }
  return donnees as T;
}

export const apiW = {
  workflow: (id: string, signal?: AbortSignal) =>
    appeler<EtatWorkflow>(`/api/documents/${id}/workflow/`, "GET", undefined, signal),
  agir: (id: string, code: string, commentaire: string) =>
    appeler<EtatWorkflow>(`/api/documents/${id}/workflow/${code}/`, "POST", { commentaire }),
  fiche: (id: string, signal?: AbortSignal) =>
    appeler<FicheJuridiqueReponse>(`/api/documents/${id}/juridique/`, "GET", undefined, signal),
  enregistrerFiche: (id: string, charge: Record<string, unknown>) =>
    appeler<FicheJuridiqueReponse>(`/api/documents/${id}/juridique/`, "PUT", charge),
  aTraiter: (signal?: AbortSignal) =>
    appeler<{ groupes: GroupeATraiter[] }>("/api/workflow/a-traiter/", "GET", undefined, signal),
  relations: (id: string, signal?: AbortSignal) =>
    appeler<ReponseRelations>(`/api/documents/${id}/relations/`, "GET", undefined, signal),
  creerRelation: (id: string, charge: Record<string, unknown>) =>
    appeler<ReponseRelations>(`/api/documents/${id}/relations/`, "POST", charge),
  validerRelation: (id: string, relation: number) =>
    appeler<ReponseRelations>(`/api/documents/${id}/relations/${relation}/valider/`, "POST", {}),
  supprimerRelation: (id: string, relation: number) =>
    appeler<null>(`/api/documents/${id}/relations/${relation}/`, "DELETE"),
  textes: (q: string, exclure: string, signal?: AbortSignal) =>
    appeler<{ textes: AutreTexte[] }>(
      `/api/juridique/textes/?q=${encodeURIComponent(q)}&exclure=${encodeURIComponent(exclure)}`,
      "GET",
      undefined,
      signal,
    ),
};