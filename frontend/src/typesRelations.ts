export interface AutreTexte {
  public_id: string;
  titre: string;
  numero: string;
  annee: number | null;
  type: string;
}

export interface RelationLigne {
  id: number;
  sens: "entrante" | "sortante";
  relation: string;
  autre: AutreTexte;
  date_effet: string | null;
  precision: string;
  validee: boolean;
  valide_par: string | null;
  date_validation: string | null;
  cree_par: string | null;
  effet_sur_statut: boolean;
  peut_valider: boolean;
  peut_supprimer: boolean;
}

export interface TypeRelationOption {
  code: string;
  libelle: string;
}

export interface ReponseRelations {
  existe: boolean;
  peut_ajouter: boolean;
  types: TypeRelationOption[];
  relations: RelationLigne[];
}