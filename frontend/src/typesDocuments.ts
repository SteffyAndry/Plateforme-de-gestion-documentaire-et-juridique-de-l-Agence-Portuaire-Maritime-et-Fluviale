import type { Ref, Resultat } from "./types";

export interface Option {
  code: string;
  libelle: string;
}

export interface OptionTypeTexte extends Option {
  abreviation: string;
}
export interface OptionCategorie extends Option {
  parent: string | null;
}
export interface OptionNiveau extends Option {
  rang: number;
}
export interface OptionStatut extends Option {
  autorise_publication: boolean;
}

export interface Referentiels {
  types_document: Option[];
  niveaux: OptionNiveau[];
  categories: OptionCategorie[];
  langues: Option[];
  services: Option[];
  service_defaut: string | null;
  peut_deposer: boolean;
  peut_deposer_juridique: boolean;
  extensions: string[];
  taille_max_octets: number;
  types_texte: OptionTypeTexte[];
  autorites: Option[];
  domaines: Option[];
  statuts_juridiques: OptionStatut[];
}

export type ResultatInterne = Resultat & {
  niveau_confidentialite: Ref | null;
  service: Ref | null;
  url: string;
};

export interface DocumentDetail {
  public_id: string;
  titre: string;
  description: string;
  code: string | null;
  type_document: string | null;
  categorie: string | null;
  service: string | null;
  service_code: string | null;
  niveau_confidentialite: string | null;
  dossier: string | null;
  dossier_public_id: string | null;
  regle_conservation: string | null;
  regle_conservation_code: string | null;
  conservation_jusqua: string | null;
  auteur: string;
  reference: string;
  source: string;
  date_document: string | null;
  etat_cycle: string;
  est_juridique: boolean;
  created_at: string;
  updated_at: string;
}

export interface ControleEligibiliteSuppression {
  code: string;
  libelle: string;
  ok: boolean;
  detail: string;
  action_recommandee: string;
  intervention_requise: string;
}

export interface DiagnosticSuppressionDefinitive {
  eligible: boolean;
  detail: string;
  checks: ControleEligibiliteSuppression[];
  nombre_versions: number;
  nombre_fichiers: number;
}
export interface VersionDoc {
  numero: number;
  nom_original: string;
  mime: string;
  taille_octets: number;
  sha256: string;
  statut: string;
  est_original: boolean;
  motif: string;
  auteur: string;
  date_validation: string | null;
  created_at: string;
  fichier_url: string;
  consulter_url: string;
}

export interface DepotReponse {
  document: DocumentDetail;
  version: VersionDoc;
}

export type OptionRef = Option;

export interface DossierOption {
  public_id: string;
  nom: string;
  parent_public_id: string | null;
  parent_nom: string | null;
  service: string;
  service_code: string;
  niveau_confidentialite: string;
  niveau_confidentialite_code: string;
  etat: string;
  created_at: string;
  updated_at: string;
}

export interface DossierExplorateur extends DossierOption {
  nombre_documents: number;
  nombre_documents_directs: number;
  nombre_sous_dossiers: number;
}

export interface ElementFilAriane {
  public_id: string;
  nom: string;
}

export interface ApercuSuppressionDossier {
  public_id: string;
  nom: string;
  nombre_sous_dossiers: number;
  nombre_documents: number;
  empreinte: string;
}

export interface ReponseSuppressionDossier {
  detail: string;
  nombre_sous_dossiers: number;
  nombre_documents_conserves: number;
}

export interface ContenuDossierGED {
  dossier_courant: DossierExplorateur | null;
  fil_ariane: ElementFilAriane[];
  dossiers: DossierExplorateur[];
  documents: DocumentInterne[];
}

export interface RegleConservationOption {
  code: string;
  libelle: string;
  duree_mois: number | null;
  sort_final: string;
}

export interface OptionsDepot {
  peut_deposer: boolean;
  peut_deposer_juridique: boolean;
  service_defaut: string | null;
  extensions: string[];
  taille_max_octets: number;
  types_document: OptionRef[];
  niveaux: OptionNiveau[];
  categories: OptionCategorie[];
  langues: OptionRef[];
  services: OptionRef[];
}

export type DocumentInterne = DocumentDetail;
export type VersionInterne = VersionDoc;
export type StatutOcrDocument =
  | "INDEXATION_EN_ATTENTE"
  | "ANALYSE_EN_COURS"
  | "EN_ATTENTE"
  | "EN_COURS"
  | "OK"
  | "ECHEC"
  | "NON_APPLICABLE";

export interface EtatOcrVersion {
  numero: number;
  nom_original: string;
  statut_ocr: StatutOcrDocument;
  moteur: string | null;
  qualite: number | null;
  source_texte: "OCR" | "NATIF" | null;
  texte_apercu: string;
  longueur_texte: number;
  indexe_le: string | null;
}

export interface EtatOcrDocument {
  versions: EtatOcrVersion[];
}
