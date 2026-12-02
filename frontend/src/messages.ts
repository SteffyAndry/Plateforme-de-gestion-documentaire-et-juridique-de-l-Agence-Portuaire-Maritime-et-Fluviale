import { useCallback, useEffect, useState } from "react";

function lireMessage(cle: string): string {
  if (typeof window === "undefined") return "";

  try {
    return window.sessionStorage.getItem(cle) ?? "";
  } catch {
    return "";
  }
}

/**
 * Conserve un message dans l'onglet courant, même après actualisation.
 * Le message est supprimé lorsqu'on lui affecte une chaîne vide.
 */
export function useMessagePersistant(
  cle: string,
): [string, (valeur: string) => void] {
  const [message, setMessage] = useState(() => lireMessage(cle));

  useEffect(() => {
    setMessage(lireMessage(cle));
  }, [cle]);

  const modifier = useCallback(
    (valeur: string) => {
      setMessage(valeur);

      if (typeof window === "undefined") return;

      try {
        if (valeur) {
          window.sessionStorage.setItem(cle, valeur);
        } else {
          window.sessionStorage.removeItem(cle);
        }
      } catch {
        // Le message reste visible dans l'état React même si le stockage est indisponible.
      }
    },
    [cle],
  );

  return [message, modifier];
}
