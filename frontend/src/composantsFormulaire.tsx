import type { ReactNode } from "react";

export function Champ({
  id,
  label,
  erreur,
  obligatoire,
  aide,
  children,
}: {
  id: string;
  label: string;
  erreur?: string;
  obligatoire?: boolean;
  aide?: string;
  children: ReactNode;
}) {
  return (
    <div className="champ">
      <label htmlFor={id}>
        {label}
        {obligatoire && (
          <span className="requis" aria-hidden="true">
            {" "}
            *
          </span>
        )}
      </label>
      {children}
      {aide && !erreur && (
        <p className="champ-aide" id={`${id}-aide`}>
          {aide}
        </p>
      )}
      {erreur && (
        <p className="champ-erreur" id={`${id}-erreur`} role="alert">
          {erreur}
        </p>
      )}
    </div>
  );
}

/** Attributs d'accessibilité d'un champ en erreur. */
export function propsChamp(id: string, erreurs: Record<string, string>) {
  return erreurs[id] ? { "aria-invalid": true as const, "aria-describedby": `${id}-erreur` } : {};
}