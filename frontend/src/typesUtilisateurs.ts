export interface OptionCode {
  code: string;
  libelle: string;
}

export interface OptionsUtilisateurs {
  roles: OptionCode[];
  services: OptionCode[];
}

export interface Utilisateur {
  id: number;
  username: string;
  nom: string;
  first_name: string;
  last_name: string;
  email: string;
  matricule: string;
  service: OptionCode | null;
  roles: string[];
  is_active: boolean;
  est_expire: boolean;
  date_expiration: string | null;
  verrouille: boolean;
  mdp_defini: boolean;
  last_login: string | null;
  date_joined: string;
  gerable: boolean;
  est_moi: boolean;
  photo_url?: string | null;
}

export interface PageUtilisateurs {
  count: number;
  next: string | null;
  previous: string | null;
  results: Utilisateur[];
}

export interface ReponseLien {
  utilisateur: Utilisateur;
  lien_definition: string | null;
}