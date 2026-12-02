import { assurerCsrf, cookie, ErreurApi, EVENEMENT_SESSION, lire } from "./api";
import type { Page } from "./types";
import type {
  ApercuSuppressionDossier,
  ReponseSuppressionDossier,
  ContenuDossierGED,
  DiagnosticSuppressionDefinitive,
  DocumentInterne,
  OptionsDepot,
  ResultatInterne,
  VersionInterne,
  EtatOcrDocument,
} from "./typesDocuments";

type Parametres = Record<string, string | number | undefined>;

interface ReponseSuppressionDefinitive {
  detail: string;
  resultat?: unknown;
}

async function diagnosticSuppressionDefinitive(
  id: string,
  signal?: AbortSignal,
): Promise<DiagnosticSuppressionDefinitive> {
  return lire<DiagnosticSuppressionDefinitive>(
    `/api/documents/${encodeURIComponent(id)}/suppression-definitive/`,
    {},
    signal,
    true,
  );
}
async function supprimerDefinitivement(
  id: string,
  motif: string,
): Promise<ReponseSuppressionDefinitive> {
  await assurerCsrf();

  const reponse = await fetch(
    `/api/documents/${encodeURIComponent(id)}/suppression-definitive/`,
    {
      method: "POST",
      credentials: "same-origin",
      headers: {
        Accept: "application/json",
        "Content-Type": "application/json",
        "X-CSRFToken": cookie("csrftoken"),
      },
      body: JSON.stringify({ motif }),
    },
  );

  let corps: unknown = null;

  try {
    corps = await reponse.json();
  } catch {
    corps = null;
  }

  if (reponse.status === 401 || reponse.status === 403) {
    window.dispatchEvent(new Event(EVENEMENT_SESSION));
  }

  if (!reponse.ok) {
    const detail =
      corps !== null &&
      typeof corps === "object" &&
      "detail" in corps &&
      typeof (corps as { detail?: unknown }).detail === "string"
        ? (corps as { detail: string }).detail
        : "";

    const message =
      detail ||
      (reponse.status === 409
        ? "La suppression définitive est refusée : le document ne satisfait pas les conditions de purge."
        : "La suppression définitive n'a pas pu être effectuée.");

    throw new ErreurApi(reponse.status, message);
  }

  return corps as ReponseSuppressionDefinitive;
}



async function apercuSuppressionDossier(
  id: string,
  signal?: AbortSignal,
): Promise<ApercuSuppressionDossier> {
  return lire<ApercuSuppressionDossier>(
    `/api/documents/dossiers/${encodeURIComponent(id)}/suppression/`,
    {},
    signal,
    true,
  );
}

async function supprimerDossier(
  id: string,
  empreinte: string,
): Promise<ReponseSuppressionDossier> {
  await assurerCsrf();

  const reponse = await fetch(
    `/api/documents/dossiers/${encodeURIComponent(id)}/suppression/`,
    {
      method: "DELETE",
      credentials: "same-origin",
      headers: {
        Accept: "application/json",
        "Content-Type": "application/json",
        "X-CSRFToken": cookie("csrftoken"),
      },
      body: JSON.stringify({ empreinte }),
    },
  );

  let corps: unknown = null;

  try {
    corps = await reponse.json();
  } catch {
    corps = null;
  }

  if (reponse.status === 401 || reponse.status === 403) {
    window.dispatchEvent(new Event(EVENEMENT_SESSION));
  }

  if (!reponse.ok) {
    const detail =
      corps !== null &&
      typeof corps === "object" &&
      "detail" in corps &&
      typeof (corps as { detail?: unknown }).detail === "string"
        ? (corps as { detail: string }).detail
        : "";

    throw new ErreurApi(
      reponse.status,
      detail || "La suppression logique du dossier n'a pas pu être effectuée.",
    );
  }

  return corps as ReponseSuppressionDossier;
}

export const apiDocuments = {
  apercuSuppressionDossier,
  supprimerDossier,
  diagnosticSuppressionDefinitive,
  supprimerDefinitivement,
  options: (signal?: AbortSignal) =>
    lire<OptionsDepot>("/api/interne/options-depot/", {}, signal, true),
  explorateur: (dossier: string | null, signal?: AbortSignal) =>
    lire<ContenuDossierGED>(
      "/api/documents/dossiers/explorateur/",
      dossier ? { dossier } : {},
      signal,
      true,
    ),
  recherche: (params: Parametres, signal?: AbortSignal) =>
    lire<Page<ResultatInterne>>("/api/recherche/", params, signal, true),
  document: (id: string, signal?: AbortSignal) =>
    lire<DocumentInterne>(`/api/documents/${id}/`, {}, signal, true),
  versions: (id: string, signal?: AbortSignal) =>
    lire<VersionInterne[]>(`/api/documents/${id}/versions/`, {}, signal, true),
  ocr: (id: string, signal?: AbortSignal) =>
    lire<EtatOcrDocument>(`/api/documents/${id}/ocr/`, {}, signal, true),
};

/** Erreur d'un envoi de fichier : message général et erreurs champ par champ. */
export class ErreurEnvoi extends Error {
  statut: number;
  champs: Record<string, string>;
  constructor(statut: number, message: string, champs: Record<string, string> = {}) {
    super(message);
    this.statut = statut;
    this.champs = champs;
  }
}

function extraireChamps(corps: unknown): Record<string, string> {
  const champs: Record<string, string> = {};
  if (!corps || typeof corps !== "object" || "detail" in corps) return champs;
  for (const [cle, valeur] of Object.entries(corps as Record<string, unknown>)) {
    if (Array.isArray(valeur)) {
      champs[cle] = valeur.filter((v): v is string => typeof v === "string").join(" ");
    } else if (typeof valeur === "string") {
      champs[cle] = valeur;
    }
  }
  return champs;
}

function erreurDepuis(statut: number, corps: unknown): ErreurEnvoi {
  if (statut === 400) {
    const detail =
      corps && typeof corps === "object" ? (corps as { detail?: unknown }).detail : undefined;
    if (typeof detail === "string") return new ErreurEnvoi(400, detail);
    return new ErreurEnvoi(
      400,
      "Le formulaire contient des erreurs : vérifiez les champs signalés.",
      extraireChamps(corps),
    );
  }
  if (statut === 401 || statut === 403) {
    return new ErreurEnvoi(statut, "Vous n'avez pas le droit d'effectuer cette action.");
  }
  if (statut === 404) return new ErreurEnvoi(404, "Document introuvable ou inaccessible.");
  if (statut === 413) return new ErreurEnvoi(413, "Le fichier est trop volumineux.");
  if (statut === 429) return new ErreurEnvoi(429, "Trop de requêtes : réessayez dans un instant.");
  return new ErreurEnvoi(statut, "Le service est momentanément indisponible.");
}

/** Envoi multipart avec progression (fetch ne sait pas mesurer l'envoi). */
export async function envoyerFichier<T>(
  chemin: string,
  donnees: FormData,
  surProgres?: (part: number) => void,
  signal?: AbortSignal,
): Promise<T> {
  await assurerCsrf();
  return new Promise<T>((resolve, reject) => {
    const requete = new XMLHttpRequest();
    requete.open("POST", chemin);
    requete.setRequestHeader("Accept", "application/json");
    requete.setRequestHeader("X-CSRFToken", cookie("csrftoken"));
    requete.upload.onprogress = (evenement) => {
      if (evenement.lengthComputable && surProgres) surProgres(evenement.loaded / evenement.total);
    };
    requete.onload = () => {
      let corps: unknown = null;
      try {
        corps = JSON.parse(requete.responseText);
      } catch {
        corps = null;
      }
      if (requete.status >= 200 && requete.status < 300) {
        resolve(corps as T);
        return;
      }
      if (requete.status === 401 || requete.status === 403) {
        window.dispatchEvent(new Event(EVENEMENT_SESSION));
      }
      reject(erreurDepuis(requete.status, corps));
    };
    requete.onerror = () =>
      reject(new ErreurEnvoi(0, "Connexion impossible : vérifiez votre réseau puis réessayez."));
    requete.onabort = () => reject(new ErreurEnvoi(0, "Envoi annulé."));
    signal?.addEventListener("abort", () => requete.abort());
    requete.send(donnees);
  });
}

/** Télécharge un fichier protégé ; en cas de refus, le message du serveur est conservé. */
export async function telechargerFichier(chemin: string, nom: string): Promise<void> {
  const reponse = await fetch(chemin, {
    method: "GET",
    credentials: "same-origin",
    headers: {
      Accept: "application/octet-stream, application/pdf, */*",
    },
  });

  if (!reponse.ok) {
    if (reponse.status === 401 || reponse.status === 403) {
      window.dispatchEvent(new Event(EVENEMENT_SESSION));
    }

    let detail = "";
    try {
      const corps = (await reponse.json()) as { detail?: unknown };
      if (typeof corps.detail === "string") detail = corps.detail;
    } catch {
      // La réponse peut ne pas être au format JSON.
    }

    const message =
      reponse.status === 403
        ? "Vous n'avez pas le droit de télécharger ce fichier."
        : detail || "Téléchargement impossible pour le moment.";

    throw new ErreurApi(reponse.status, message);
  }

  const contenu = await reponse.blob();

  if (contenu.size === 0) {
    throw new Error("Le serveur a retourné un fichier vide.");
  }

  const typeReponse = (reponse.headers.get("Content-Type") ?? "").toLowerCase();

  if (typeReponse.includes("text/html")) {
    throw new Error("Le serveur a retourné une page HTML au lieu du document.");
  }

  const adresse = URL.createObjectURL(contenu);
  const lien = document.createElement("a");

  lien.href = adresse;
  lien.download = nom;
  lien.style.display = "none";

  document.body.appendChild(lien);
  lien.click();
  lien.remove();

  window.setTimeout(() => URL.revokeObjectURL(adresse), 10_000);
}