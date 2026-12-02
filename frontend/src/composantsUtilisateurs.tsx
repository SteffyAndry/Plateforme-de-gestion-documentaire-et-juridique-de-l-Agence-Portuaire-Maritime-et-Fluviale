import { dateFr } from "./format";
import { LIBELLES_ROLES } from "./typesInterne";
import type { Utilisateur } from "./typesUtilisateurs";

export function ChipsRoles({ roles }: { roles: string[] }) {
  if (roles.length === 0) return <span className="date-ligne">Aucun rôle</span>;
  return (
    <ul className="chips-roles" aria-label="Rôles">
      {roles.map((r) => (
        <li key={r} className="chip-role">
          {LIBELLES_ROLES[r] ?? r}
        </li>
      ))}
    </ul>
  );
}

/** L'état du compte est toujours écrit en toutes lettres. */
export function BadgesCompte({ u }: { u: Utilisateur }) {
  const badges: { texte: string; ton: string }[] = [];
  if (!u.is_active) badges.push({ texte: "Désactivé", ton: "alerte" });
  else if (u.est_expire) badges.push({ texte: "Expiré", ton: "attention" });
  if (u.verrouille) badges.push({ texte: "Verrouillé", ton: "alerte" });
  if (u.is_active && !u.mdp_defini) badges.push({ texte: "Mot de passe à définir", ton: "attention" });
  if (badges.length === 0) badges.push({ texte: "Actif", ton: "ok" });
  return (
    <span className="statuts-compte">
      {badges.map((b) => (
        <span key={b.texte} className={`badge badge-${b.ton}`}>
          <span className="point" aria-hidden="true" />
          {b.texte}
        </span>
      ))}
    </span>
  );
}

export function derniereConnexion(u: Utilisateur): string {
  return u.last_login ? dateFr(u.last_login) : "Jamais connecté";
}