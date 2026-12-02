export type TypeChampReferentiel =
  | "texte"
  | "long"
  | "entier"
  | "booleen"
  | "choix"
  | "reference";

export interface ChoixReferentiel {
  valeur: string;
  libelle: string;
}

export interface ChampReferentiel {
  nom: string;
  libelle: string;
  type: TypeChampReferentiel;
  obligatoire: boolean;
  creation_seule: boolean;
  une_fois: boolean;
  choix: ChoixReferentiel[];
  aide: string;
  sensible: boolean;
  minimum: number | null;
  maximum: number | null;
  longueur: number;
}

export interface ResumeRubrique {
  slug: string;
  libelle: string;
  description: string;
  peut_modifier: boolean;
  nombre: number;
}

export interface IndexReferentiels {
  rubriques: ResumeRubrique[];
}

export interface DefinitionRubrique {
  slug: string;
  libelle: string;
  description: string;
  peut_modifier: boolean;
  creation: boolean;
  desactivable: boolean;
  lecture_seule: string[];
  champs: ChampReferentiel[];
}

export interface ElementReferentiel {
  id: number;
  code: string;
  actif: boolean;
  protege: boolean;
  [cle: string]: unknown;
}

export interface DetailRubrique {
  rubrique: DefinitionRubrique;
  elements: ElementReferentiel[];
}