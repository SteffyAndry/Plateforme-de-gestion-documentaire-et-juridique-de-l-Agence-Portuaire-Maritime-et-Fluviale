export function dateFr(valeur: string | null | undefined): string {
  if (!valeur) return "";
  const brut = valeur.length === 10 ? `${valeur}T00:00:00` : valeur;
  return new Intl.DateTimeFormat("fr-FR", { dateStyle: "long" }).format(new Date(brut));
}

export function tailleFichier(octets: number): string {
  if (octets < 1024) return `${octets} o`;
  if (octets < 1024 * 1024) return `${(octets / 1024).toFixed(1)} Ko`;
  return `${(octets / (1024 * 1024)).toFixed(1)} Mo`;
}

export function tailleGrande(octets: number): string {
  const giga = octets / 1024 ** 3;
  if (giga >= 1) return `${giga.toFixed(1)} Go`;
  return tailleFichier(octets);
}