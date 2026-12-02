export interface Profil {
  username: string;
  nom: string;
  email: string;
  service: string | null;
  photo_url?: string | null;
  roles: string[];
}

export const LIBELLES_ROLES: Record<string, string> = {
  ROLE_ADMIN_SYSTEME: "Administrateur système",
  ROLE_ADMIN_APPLICATIF: "Administrateur applicatif",
  ROLE_AGENT_JURIDIQUE: "Agent juridique",
  ROLE_RESPONSABLE_JURIDIQUE: "Responsable du Service juridique",
  ROLE_AGENT_APMF: "Agent APMF",
};

export interface LigneStatut {
  code: string;
  libelle: string;
  nombre: number;
}

export interface LigneTexte {
  public_id: string;
  titre: string;
  statut: { code: string; libelle: string };
  date: string;
}

export interface Juridique {
  total: number;
  en_vigueur: number;
  abroges: number;
  a_verifier: number;
  en_attente_validation: number | null;
  par_statut: LigneStatut[];
  recents: LigneTexte[];
  modifies: LigneTexte[];
}

export interface LigneDocument {
  public_id: string;
  titre: string;
  type: string;
  niveau: string;
  date: string;
}

export interface Ged {
  documents: number;
  dossiers: number;
  echeances: number;
  par_service: { service: string; nombre: number }[];
  recents: LigneDocument[];
}

export interface FileTraitement {
  en_attente: number;
  en_cours: number;
  echec: number;
}

export interface Technique {
  indexation: FileTraitement;
  ocr: FileTraitement;
  disque: { total: number; libre: number } | null;
  base_de_donnees: string;
}

export interface PortailPublic {
  documents_publies: number;
  textes_en_vigueur: number;
  categories: number;
}

export interface TableauDeBord {
  roles: string[];
  portail_public: PortailPublic;
  sections: { juridique?: Juridique; ged?: Ged; technique?: Technique };
}