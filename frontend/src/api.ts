import { useEffect, useState } from "react";
import type { Categorie, Fiche, NavigationDossiersPublique, Page, Resultat } from "./types";
import type { Profil, TableauDeBord } from "./typesInterne";

export class ErreurApi extends Error {
  statut: number;
  champs: Record<string, string>;

  constructor(
    statut: number,
    message: string,
    champs: Record<string, string> = {},
  ) {
    super(message);
    this.statut = statut;
    this.champs = champs;
  }
}

type Parametres = Record<string, string | number | undefined>;

/** Émis quand une route interne répond « non autorisé » : la session a peut-être expiré. */
export const EVENEMENT_SESSION = "jdoc:session-expiree";

function message(statut: number): string {
  if (statut === 400) return "Critères de recherche invalides : vérifiez les dates et l'année.";
  if (statut === 401 || statut === 403) return "Accès non autorisé.";
  if (statut === 404) return "Document introuvable ou inaccessible.";
  if (statut === 429) return "Trop de requêtes : réessayez dans un instant.";
  return "Le service est momentanément indisponible.";
}

export function cookie(nom: string): string {
  const trouve = document.cookie.split("; ").find((c) => c.startsWith(`${nom}=`));
  return trouve ? decodeURIComponent(trouve.slice(nom.length + 1)) : "";
}

function controler(reponse: Response, interne: boolean): void {
  if (reponse.ok) return;
  if (interne && (reponse.status === 401 || reponse.status === 403)) {
    window.dispatchEvent(new Event(EVENEMENT_SESSION));
  }
  throw new ErreurApi(reponse.status, message(reponse.status));
}

/** Lit les erreurs de validation renvoyées par Django REST Framework. */
async function controlerMutation(reponse: Response): Promise<void> {
  if (reponse.ok) return;

  let donnees: unknown = null;

  try {
    donnees = await reponse.json();
  } catch {
    donnees = null;
  }

  const champs: Record<string, string> = {};
  const morceaux: string[] = [];

  if (donnees && typeof donnees === "object") {
    for (const [cle, valeur] of Object.entries(
      donnees as Record<string, unknown>,
    )) {
      if (cle === "detail") continue;

      let texte = "";

      if (Array.isArray(valeur)) {
        texte = valeur
          .map((element) => {
            if (typeof element === "string") return element;
            if (typeof element === "number") return String(element);
            return "";
          })
          .filter(Boolean)
          .join(" ");
      } else if (typeof valeur === "string") {
        texte = valeur;
      }

      if (!texte) continue;

      champs[cle] = texte;
      const libelle =
        cle === "non_field_errors"
          ? "Formulaire"
          : cle.replace(/_/g, " ");

      morceaux.push(`${libelle} : ${texte}`);
    }
  }

  const detail =
    donnees &&
    typeof donnees === "object" &&
    "detail" in donnees &&
    typeof (donnees as { detail?: unknown }).detail === "string"
      ? (donnees as { detail: string }).detail
      : "";

  const texte =
    reponse.status === 400
      ? detail ||
        morceaux.join(" · ") ||
        "Le formulaire contient des erreurs : vérifiez les champs signalés."
      : detail || message(reponse.status);

  throw new ErreurApi(reponse.status, texte, champs);
}

export async function lire<T>(
  chemin: string,
  params: Parametres = {},
  signal?: AbortSignal,
  interne = false,
): Promise<T> {
  const url = new URL(chemin, window.location.origin);
  for (const [cle, valeur] of Object.entries(params)) {
    if (valeur !== undefined && valeur !== "") url.searchParams.set(cle, String(valeur));
  }
  const reponse = await fetch(url, {
    headers: { Accept: "application/json" },
    credentials: "same-origin",
    signal,
  });
  controler(reponse, interne);
  return (await reponse.json()) as T;
}

export async function assurerCsrf(): Promise<void> {
  if (!cookie("csrftoken")) {
    await fetch("/api/auth/csrf/", { credentials: "same-origin" });
  }
}

/** Requête qui modifie l'état du serveur : le jeton CSRF est envoyé dans X-CSRFToken. */
export async function envoyer<T>(
  chemin: string,
  corps?: unknown,
  methode = "POST",
): Promise<T | undefined> {
  await assurerCsrf();
  const reponse = await fetch(chemin, {
    method: methode,
    credentials: "same-origin",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      "X-CSRFToken": cookie("csrftoken"),
    },
    body: corps === undefined ? undefined : JSON.stringify(corps),
  });
  await controlerMutation(reponse);
  if (reponse.status === 204) return undefined;
  return (await reponse.json()) as T;
}

export const api = {
  recherche: (params: Parametres, signal?: AbortSignal) =>
    lire<Page<Resultat>>("/api/public/recherche/", params, signal),
  fiche: (id: string, signal?: AbortSignal) =>
    lire<Fiche>(`/api/public/documents/${id}/`, {}, signal),
  categories: (signal?: AbortSignal) => lire<Categorie[]>("/api/public/categories/", {}, signal),
  dossiers: (dossier: string | undefined, signal?: AbortSignal) =>
    lire<NavigationDossiersPublique>("/api/public/dossiers/", { dossier }, signal),
  recents: (taille: number, signal?: AbortSignal) =>
    lire<Resultat[]>("/api/public/recents/", { taille }, signal),
  moi: (signal?: AbortSignal) => lire<Profil>("/api/auth/moi/", {}, signal, false),
  tableau: (signal?: AbortSignal) =>
    lire<TableauDeBord>("/api/interne/tableau-de-bord/", {}, signal, true),
};

interface Etat<T> {
  donnees: T | null;
  erreur: string | null;
  chargement: boolean;
}

/** Charge des données ; `cle` identifie la requête (changer la clé relance le chargement). */
export function useDonnees<T>(charger: (signal: AbortSignal) => Promise<T>, cle: string): Etat<T> {
  const [etat, setEtat] = useState<Etat<T>>({ donnees: null, erreur: null, chargement: true });
  useEffect(() => {
    const controle = new AbortController();
    setEtat((precedent) => ({ ...precedent, erreur: null, chargement: true }));
    charger(controle.signal)
      .then((donnees) => setEtat({ donnees, erreur: null, chargement: false }))
      .catch((erreur: unknown) => {
        if (controle.signal.aborted) return;
        const texte = erreur instanceof Error ? erreur.message : "Erreur inconnue.";
        setEtat({ donnees: null, erreur: texte, chargement: false });
      });
    return () => controle.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cle]);
  return etat;
}

export function useTitre(titre: string) {
  useEffect(() => {
    document.title = `${titre} · JDoc APMF`;
  }, [titre]);
}