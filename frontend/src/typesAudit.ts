export interface OptionCode {
  code: string;
  libelle: string;
}

export interface OptionsAudit {
  actions: OptionCode[];
  resultats: OptionCode[];
  types_objet: OptionCode[];
  peut_verifier: boolean;
  portee: "complet" | "juridique";
}

export interface EvenementAudit {
  rang: number;
  horodatage: string;
  utilisateur: string;
  action: string;
  action_libelle: string;
  objet_type: string;
  objet_id: string;
  ip: string | null;
  resultat: string;
  resultat_libelle: string;
  a_details: boolean;
}

export interface DetailAudit extends EvenementAudit {
  user_agent: string;
  ancienne_valeur: unknown;
  nouvelle_valeur: unknown;
  hash_precedent: string;
  hash_courant: string;
}

export interface PageAudit {
  count: number;
  next: string | null;
  previous: string | null;
  results: EvenementAudit[];
}

export interface VerificationChaine {
  intact: boolean;
  controles: number;
  anomalies_total: number;
  anomalies: { rang: number; probleme: string }[];
  duree_ms: number;
}