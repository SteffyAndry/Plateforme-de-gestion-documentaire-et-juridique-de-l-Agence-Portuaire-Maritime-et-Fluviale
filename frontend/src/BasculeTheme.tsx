import { useEffect, useState } from "react";

type Theme = "clair" | "sombre";

const CLE = "jdoc-theme";

function themeInitial(): Theme {
  try {
    const memorise = window.localStorage.getItem(CLE);
    if (memorise === "clair" || memorise === "sombre") return memorise;
  } catch {
    // Stockage indisponible : on suit le réglage du système.
  }
  return window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "sombre" : "clair";
}

/** Bouton « mode sombre / mode clair » : le choix est mémorisé dans le navigateur. */
export default function BasculeTheme() {
  const [theme, setTheme] = useState<Theme>(themeInitial);

  useEffect(() => {
    document.documentElement.dataset.theme = theme === "sombre" ? "dark" : "light";
  }, [theme]);

  function basculer() {
    const suivant: Theme = theme === "sombre" ? "clair" : "sombre";
    const racine = document.documentElement;
    racine.classList.add("bascule-theme");
    window.setTimeout(() => racine.classList.remove("bascule-theme"), 500);
    try {
      window.localStorage.setItem(CLE, suivant);
    } catch {
      // Le choix reste valable jusqu'à la fermeture de la page.
    }
    setTheme(suivant);
  }

  const sombre = theme === "sombre";
  return (
    <button
      type="button"
      className="theme-bouton"
      aria-pressed={sombre}
      aria-label={sombre ? "Passer en mode clair" : "Passer en mode sombre"}
      title={sombre ? "Mode clair" : "Mode sombre"}
      onClick={basculer}
    >
      <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true" className="theme-icone">
        <g className="theme-soleil" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round">
          <circle cx="12" cy="12" r="4" />
          <path d="M12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6l1.4 1.4M17 17l1.4 1.4M5.6 18.4L7 17M17 7l1.4-1.4" />
        </g>
        <path
          className="theme-lune"
          d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.8"
          strokeLinejoin="round"
        />
      </svg>
    </button>
  );
}
