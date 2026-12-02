import { useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";

/** Vrai si le visiteur a demandé de réduire les animations dans son système. */
export function mouvementReduit(): boolean {
  return (
    typeof window !== "undefined" &&
    typeof window.matchMedia === "function" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches
  );
}

/** Vrai quand la page a défilé au-delà du seuil (en pixels). */
export function useDefilement(seuil: number): boolean {
  const [passe, setPasse] = useState(false);
  useEffect(() => {
    const maj = () => setPasse(window.scrollY > seuil);
    maj();
    window.addEventListener("scroll", maj, { passive: true });
    return () => window.removeEventListener("scroll", maj);
  }, [seuil]);
  return passe;
}

/** Fait tourner une liste d'exemples (pour le champ de recherche). */
export function useExemples(exemples: string[]): string {
  const [indice, setIndice] = useState(0);
  useEffect(() => {
    if (mouvementReduit() || exemples.length < 2) return;
    const minuteur = window.setInterval(() => setIndice((n) => (n + 1) % exemples.length), 3200);
    return () => window.clearInterval(minuteur);
  }, [exemples.length]);
  return exemples[indice % exemples.length];
}

/** Apparition progressive quand l'élément entre dans l'écran. */
export function Reveal({
  children,
  delai = 0,
  className = "",
}: {
  children: ReactNode;
  delai?: number;
  className?: string;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const [vu, setVu] = useState(mouvementReduit());
  useEffect(() => {
    if (vu) return;
    const element = ref.current;
    if (!element) return;
    if (!("IntersectionObserver" in window)) {
      setVu(true);
      return;
    }
    const observateur = new IntersectionObserver(
      (entrees) => {
        if (entrees.some((e) => e.isIntersecting)) {
          setVu(true);
          observateur.disconnect();
        }
      },
      { threshold: 0.12, rootMargin: "0px 0px -40px 0px" },
    );
    observateur.observe(element);
    return () => observateur.disconnect();
  }, [vu]);
  return (
    <div
      ref={ref}
      className={`reveal ${vu ? "reveal-visible" : ""} ${className}`}
      style={{ transitionDelay: `${delai}ms` }}
    >
      {children}
    </div>
  );
}

/** Nombre qui s'incrémente jusqu'à sa valeur quand il devient visible. */
export function Compteur({ valeur }: { valeur: number }) {
  const [affiche, setAffiche] = useState(mouvementReduit() ? valeur : 0);
  const ref = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    if (mouvementReduit()) {
      setAffiche(valeur);
      return;
    }
    const element = ref.current;
    if (!element) return;
    let image = 0;
    let lance = false;
    const demarrer = () => {
      const debut = performance.now();
      const duree = 1400;
      const etape = (maintenant: number) => {
        const progres = Math.min(1, (maintenant - debut) / duree);
        setAffiche(Math.round(valeur * (1 - Math.pow(1 - progres, 3))));
        if (progres < 1) image = requestAnimationFrame(etape);
      };
      image = requestAnimationFrame(etape);
    };
    const observateur = new IntersectionObserver(
      (entrees) => {
        if (!lance && entrees.some((e) => e.isIntersecting)) {
          lance = true;
          demarrer();
          observateur.disconnect();
        }
      },
      { threshold: 0.4 },
    );
    observateur.observe(element);
    return () => {
      observateur.disconnect();
      cancelAnimationFrame(image);
    };
  }, [valeur]);
  return <span ref={ref}>{affiche.toLocaleString("fr-FR")}</span>;
}

/** Fine barre en haut de page qui indique la progression de la lecture. */
export function BarreProgression() {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    let attente = false;
    const maj = () => {
      attente = false;
      const element = ref.current;
      if (!element) return;
      const racine = document.documentElement;
      const maximum = racine.scrollHeight - racine.clientHeight;
      const part = maximum > 0 ? Math.min(1, window.scrollY / maximum) : 0;
      element.style.transform = `scaleX(${part})`;
    };
    const surDefilement = () => {
      if (!attente) {
        attente = true;
        requestAnimationFrame(maj);
      }
    };
    window.addEventListener("scroll", surDefilement, { passive: true });
    window.addEventListener("resize", surDefilement);
    maj();
    return () => {
      window.removeEventListener("scroll", surDefilement);
      window.removeEventListener("resize", surDefilement);
    };
  }, []);
  return (
    <div className="progression" aria-hidden="true">
      <div ref={ref} className="progression-barre" />
    </div>
  );
}

export function RetourHaut() {
  const visible = useDefilement(600);
  return (
    <button
      type="button"
      className={`haut ${visible ? "visible" : ""}`}
      aria-label="Retour en haut de la page"
      aria-hidden={!visible}
      tabIndex={visible ? 0 : -1}
      onClick={() => window.scrollTo({ top: 0, behavior: mouvementReduit() ? "auto" : "smooth" })}
    >
      <svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true">
        <path
          d="M12 19V5M5 12l7-7 7 7"
          fill="none"
          stroke="currentColor"
          strokeWidth="2.2"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </svg>
    </button>
  );
}