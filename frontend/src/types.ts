export interface Ref {
  code: string;
  libelle: string;
}
export type RefOuNul = Ref | null;

export interface Resultat {
  public_id: string;
  titre: string;
  type: RefOuNul;
  est_juridique: boolean;
  numero: string;
  annee: number | null;
  code?: string | null;
  reference: string;
  date: string | null;
  statut: RefOuNul;
  date_derniere_verification: string | null;
  resume: string;
  extrait: string;
  source: string;
  pertinence?: number;
  date_publication?: string;
}

export interface Page<T> {
  count: number;
  next: string | null;
  previous: string | null;
  results: T[];
}

export interface Categorie {
  code: string;
  libelle: string;
  nombre: number;
  enfants: Categorie[];
}

export interface DossierPublic {
  public_id: string;
  nom: string;
  nombre: number;
}

export interface NavigationDossiersPublique {
  dossier_courant: DossierPublic | null;
  breadcrumbs: DossierPublic[];
  dossiers: DossierPublic[];
  documents: Resultat[];
}

export interface LienTexte {
  public_id: string;
  type: RefOuNul;
  numero: string;
  annee: number | null;
  titre: string;
}

export interface Lien {
  relation: string;
  date_effet: string | null;
  precision: string;
  texte: LienTexte;
}

export interface HistoriqueStatut {
  statut: Ref;
  du: string;
  au: string | null;
}

export interface TexteJuridique {
  type: RefOuNul;
  numero: string;
  annee: number | null;
  titre_officiel: string;
  objet: string;
  date_texte: string | null;
  date_publication: string | null;
  date_entree_vigueur: string | null;
  autorite: RefOuNul;
  domaine: RefOuNul;
  reference_publication: string;
  statut: Ref & { est_applicable: boolean };
  date_derniere_verification: string | null;
  historique_statuts: HistoriqueStatut[];
  relations: Lien[];
}

export interface Fiche {
  public_id: string;
  titre: string;
  description: string;
  code: string | null;
  type: RefOuNul;
  langue: RefOuNul;
  est_juridique: boolean;
  reference: string;
  date: string | null;
  source: string;
  mots_cles: string[];
  version: {
    numero: number;
    date_validation: string | null;
    nom_fichier: string;
    mime: string;
    taille_octets: number;
    sha256: string;
  };
  fichier_url: string;
  consulter_url: string;
  texte_juridique: TexteJuridique | null;
}