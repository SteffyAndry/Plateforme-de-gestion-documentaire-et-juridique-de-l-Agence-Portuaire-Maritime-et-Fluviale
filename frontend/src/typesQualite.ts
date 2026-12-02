export interface Indicateur {
  code: string;
  libelle: string;
  description: string;
  valeur: number | null;
  numerateur: number;
  denominateur: number;
  sens: "haut" | "bas";
}

export interface Anomalie {
  code: string;
  libelle: string;
  description: string;
  ton: "alerte" | "attention" | "info";
  nombre: number;
}

export interface Synthese {
  total_textes: number;
  seuil_ocr: number;
  indicateurs: Indicateur[];
  anomalies: Anomalie[];
}

export interface LigneAnomalie {
  public_id: string;
  titre: string;
  numero: string;
  statut: string | null;
  detail: string;
}

export interface PageAnomalie {
  count: number;
  next: string | null;
  previous: string | null;
  results: LigneAnomalie[];
}