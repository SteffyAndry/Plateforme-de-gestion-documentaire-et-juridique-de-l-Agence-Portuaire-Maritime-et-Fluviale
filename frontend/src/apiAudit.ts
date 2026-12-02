import { cookie, ErreurApi, EVENEMENT_SESSION } from "./api";
import type {
  DetailAudit,
  OptionsAudit,
  PageAudit,
  VerificationChaine,
} from "./typesAudit";

function message(statut: number, donnees: unknown): string {
  if (statut === 401 || statut === 403) return "Vous n'avez pas accès au journal d'audit.";
  if (statut === 404) return "Événement introuvable.";
  if (statut === 429) return "Trop de requêtes : réessayez dans un instant.";
  if (statut === 400 && donnees && typeof donnees === "object") {
    const premiers = Object.entries(donnees as Record<string, unknown>)
      .map(([cle, valeur]) => `${cle} : ${Array.isArray(valeur) ? String(valeur[0] ?? "") : String(valeur)}`)
      .join(" · ");
    if (premiers) return `Filtres invalides (${premiers}).`;
  }
  return "Le service est momentanément indisponible.";
}

async function reponseOk(reponse: Response): Promise<Response> {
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
  throw new ErreurApi(reponse.status, message(reponse.status, donnees));
}

function adresse(chemin: string, params: Record<string, string>): string {
  const url = new URLSearchParams();
  for (const [cle, valeur] of Object.entries(params)) {
    if (valeur) url.set(cle, valeur);
  }
  const texte = url.toString();
  return texte ? `${chemin}?${texte}` : chemin;
}

async function lire<T>(chemin: string, params: Record<string, string> = {}, signal?: AbortSignal): Promise<T> {
  const reponse = await reponseOk(
    await fetch(adresse(chemin, params), {
      headers: { Accept: "application/json" },
      credentials: "same-origin",
      signal,
    }),
  );
  return (await reponse.json()) as T;
}

async function verifierChaine(): Promise<VerificationChaine> {
  if (!cookie("csrftoken")) await fetch("/api/auth/csrf/", { credentials: "same-origin" });
  const reponse = await reponseOk(
    await fetch("/api/audit/verifier/", {
      method: "POST",
      credentials: "same-origin",
      headers: {
        Accept: "application/json",
        "Content-Type": "application/json",
        "X-CSRFToken": cookie("csrftoken"),
      },
      body: "{}",
    }),
  );
  return (await reponse.json()) as VerificationChaine;
}

/** Télécharge le CSV (avec la session) puis déclenche l'enregistrement du fichier. */
async function exporter(params: Record<string, string>): Promise<void> {
  const reponse = await reponseOk(
    await fetch(adresse("/api/audit/export/", params), { credentials: "same-origin" }),
  );
  const nomEntete = /filename="([^"]+)"/.exec(reponse.headers.get("Content-Disposition") ?? "");
  const blob = await reponse.blob();
  const lien = document.createElement("a");
  const url = URL.createObjectURL(blob);
  lien.href = url;
  lien.download = nomEntete?.[1] ?? "journal-audit.csv";
  document.body.appendChild(lien);
  lien.click();
  lien.remove();
  URL.revokeObjectURL(url);
}

export const apiAudit = {
  options: (signal?: AbortSignal) => lire<OptionsAudit>("/api/audit/options/", {}, signal),
  liste: (params: Record<string, string>, signal?: AbortSignal) =>
    lire<PageAudit>("/api/audit/", params, signal),
  detail: (rang: number, signal?: AbortSignal) => lire<DetailAudit>(`/api/audit/${rang}/`, {}, signal),
  verifier: verifierChaine,
  exporter,
};