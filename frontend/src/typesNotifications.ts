export interface Notif {
  id: number;
  type: string;
  type_libelle: string;
  message: string;
  lue: boolean;
  lue_le: string | null;
  created_at: string;
  lien: string | null;
}

export interface PageNotifs {
  count: number;
  next: string | null;
  previous: string | null;
  results: Notif[];
}