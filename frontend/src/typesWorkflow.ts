export interface Etape {
  code: string;
  libelle: string;
}

export interface ActionWorkflow {
  code: string;
  libelle: string;
  ton: "primaire" | "secondaire" | "danger";
  motif_obligatoire: boolean;
  confirmer: boolean;
  invite: string;
  bloquee: boolean;
  raison: string;
}

export interface LigneHistorique {
  de: string;
  vers: string;
  acteur: string;
  commentaire: string;
  date: string;
}

export interface InfoPublication {
  etat: string;
  date_publication: string;
  date_retrait: string | null;
  motif_retrait: string;
}

export interface EtatWorkflow {
  est_juridique: boolean;
  etat: string;
  etat_libelle: string;
  position: number;
  alerte: boolean;
  etapes: Etape[];
  actions: ActionWorkflow[];
  fiche_complete: boolean;
  lacunes: string[];
  validation_en_attente: boolean;
  historique: LigneHistorique[];
  publication: InfoPublication | null;
}

export interface FicheValeurs {
  type_texte: string | null;
  numero: string;
  annee: number | null;
  code: string | null;
  titre_officiel: string;
  objet: string;
  date_texte: string | null;
  date_publication: string | null;
  date_entree_vigueur: string | null;
  autorite: string | null;
  domaine: string | null;
  langue: string | null;
  source: string;
  reference_publication: string;
  statut: string | null;
  date_derniere_verification: string | null;
  verifie_par: string | null;
}

export interface FicheJuridiqueReponse {
  est_juridique: boolean;
  existe: boolean;
  modifiable: boolean;
  niveau_confidentialite: string;
  fiche: FicheValeurs | null;
}

export interface ElementATraiter {
  public_id: string;
  titre: string;
  numero: string;
  statut: string | null;
  date: string;
}

export interface GroupeATraiter {
  code: string;
  titre: string;
  pour_moi: boolean;
  elements: ElementATraiter[];
}