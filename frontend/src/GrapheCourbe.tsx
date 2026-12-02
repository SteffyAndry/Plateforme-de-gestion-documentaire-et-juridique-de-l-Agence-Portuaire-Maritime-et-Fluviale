import { useEffect, useId, useRef, useState } from "react";
import type { CSSProperties } from "react";

export interface PointGraphe {
  libelle: string;
  nombre: number;
}

const L0 = 680;
const H0 = 340;
const MARGE = { gauche: 46, droite: 28, haut: 40, bas: 74 };
const COULEUR_PRINCIPALE = "#38bdf8";
const COULEUR_CUMUL = "#fbbf24";

function borner(v: number, min: number, max: number): number {
  return Math.max(min, Math.min(max, v));
}

/** Pas « rond » de l'axe vertical (1, 2, 5, 10…). */
function pasAxe(maximum: number): number {
  const brut = Math.max(1, maximum) / 4;
  const puissance = Math.pow(10, Math.floor(Math.log10(brut)));
  const f = brut / puissance;
  const multiple = f <= 1 ? 1 : f <= 2 ? 2 : f <= 5 ? 5 : 10;
  return multiple * puissance;
}

/** Courbe lisse (Catmull-Rom) sans dépassement au-dessus ou en dessous des points. */
function courbe(points: [number, number][]): string {
  if (points.length === 0) return "";
  const debut = `M${points[0][0].toFixed(1)},${points[0][1].toFixed(1)}`;
  if (points.length === 1) return debut;
  let d = debut;
  for (let i = 0; i < points.length - 1; i++) {
    const p0 = points[i - 1] ?? points[i];
    const p1 = points[i];
    const p2 = points[i + 1];
    const p3 = points[i + 2] ?? p2;
    const haut = Math.min(p1[1], p2[1]);
    const bas = Math.max(p1[1], p2[1]);
    const c1x = p1[0] + (p2[0] - p0[0]) / 6;
    const c1y = borner(p1[1] + (p2[1] - p0[1]) / 6, haut, bas);
    const c2x = p2[0] - (p3[0] - p1[0]) / 6;
    const c2y = borner(p2[1] - (p3[1] - p1[1]) / 6, haut, bas);
    d += ` C${c1x.toFixed(1)},${c1y.toFixed(1)} ${c2x.toFixed(1)},${c2y.toFixed(1)} ${p2[0].toFixed(1)},${p2[1].toFixed(1)}`;
  }
  return d;
}

/** Découpe un libellé en 3 lignes maximum. */
function lignesLibelle(texte: string, max: number): string[] {
  const mots = texte.split(/\s+/).filter(Boolean);
  const lignes: string[] = [];
  let courante = "";
  for (const mot of mots) {
    if (courante && (courante + " " + mot).length > max) {
      lignes.push(courante);
      courante = mot;
    } else {
      courante = courante ? `${courante} ${mot}` : mot;
    }
  }
  if (courante) lignes.push(courante);
  const retenues = lignes.slice(0, 3).map((l) => (l.length > max ? `${l.slice(0, max - 1)}…` : l));
  if (lignes.length > 3) retenues[2] = `${retenues[2].replace(/…$/, "")}…`;
  return retenues;
}

const nombreFr = (n: number) => n.toLocaleString("fr-FR");

/**
 * Courbes animées calculées uniquement à partir des données reçues :
 * le nombre par catégorie et le cumul de ces nombres.
 */
export default function GrapheCourbe({
  donnees,
  unite,
  titre,
}: {
  donnees: PointGraphe[];
  unite: string;
  titre: string;
}) {
  const uid = useId().replace(/:/g, "");
  const [actif, setActif] = useState<number | null>(null);
  const cadre = useRef<HTMLDivElement>(null);
  const [taille, setTaille] = useState({ l: L0, h: H0 });

  // Le diagramme épouse exactement la place disponible (pas de bandes vides).
  useEffect(() => {
    const element = cadre.current;
    if (!element) return;
    const maj = () => {
      const l = Math.round(element.clientWidth);
      const h = Math.round(element.clientHeight);
      if (l > 0 && h > 0) setTaille((t) => (t.l === l && t.h === h ? t : { l, h }));
    };
    maj();
    if (typeof ResizeObserver === "undefined") return;
    const observateur = new ResizeObserver(maj);
    observateur.observe(element);
    return () => observateur.disconnect();
  }, [donnees.length]);

  if (donnees.length === 0) return <p className="vide-petit graphe-vide">Aucune donnée pour le moment.</p>;

  const L = taille.l;
  const H = taille.h;
  const n = donnees.length;
  const total = donnees.reduce((somme, d) => somme + d.nombre, 0);
  const cumuls = donnees.reduce<number[]>((liste, d) => [...liste, (liste[liste.length - 1] ?? 0) + d.nombre], []);
  const pas = pasAxe(total);
  const maximum = Math.max(pas, Math.ceil(total / pas) * pas);
  const graduations: number[] = [];
  for (let v = 0; v <= maximum + 1e-9; v += pas) graduations.push(v);

  const largeur = L - MARGE.gauche - MARGE.droite;
  const hauteur = Math.max(60, H - MARGE.haut - MARGE.bas);
  const colonne = largeur / n;
  const x = (i: number) => MARGE.gauche + (i + 0.5) * colonne;
  const y = (v: number) => MARGE.haut + hauteur - (v / maximum) * hauteur;
  const base = MARGE.haut + hauteur;

  const pointsPrincipaux: [number, number][] = donnees.map((d, i) => [x(i), y(d.nombre)]);
  const pointsCumul: [number, number][] = cumuls.map((c, i) => [x(i), y(c)]);
  const ligne = courbe(pointsPrincipaux);
  const ligneCumul = courbe(pointsCumul);
  const aire =
    n > 1
      ? `${ligne} L${x(n - 1).toFixed(1)},${base} L${x(0).toFixed(1)},${base} Z`
      : "";

  const indiceMax = donnees.reduce((m, d, i) => (d.nombre > donnees[m].nombre ? i : m), 0);
  const caracteres = Math.max(6, Math.min(26, Math.floor(colonne / 6.6)));
  const duree = 2;

  const bulle = actif === null ? null : { i: actif, largeur: 168, hauteurBulle: 74 };
  const bulleX = bulle ? borner(x(bulle.i) - bulle.largeur / 2, 6, L - bulle.largeur - 6) : 0;
  const bulleY = bulle ? Math.max(4, Math.min(pointsPrincipaux[bulle.i][1], pointsCumul[bulle.i][1]) - bulle.hauteurBulle - 12) : 0;

  const resume = `${titre} : ${donnees.map((d) => `${d.libelle} ${d.nombre}`).join(", ")}. Total ${total}.`;

  return (
    <div className="graphe">
      <ul className="graphe-legende" aria-hidden="true">
        <li>
          <span className="graphe-trait" style={{ background: COULEUR_PRINCIPALE }} /> Nombre par catégorie
        </li>
        <li>
          <span className="graphe-trait" style={{ background: COULEUR_CUMUL }} /> Cumul
        </li>
      </ul>
      <div className="graphe-cadre" ref={cadre}>
      <svg
        className="graphe-svg"
        viewBox={`0 0 ${L} ${H}`}
        role="img"
        aria-label={resume}
        onMouseLeave={() => setActif(null)}
      >
        <defs>
          <linearGradient id={`${uid}-aire`} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor={COULEUR_PRINCIPALE} stopOpacity="0.42" />
            <stop offset="100%" stopColor={COULEUR_PRINCIPALE} stopOpacity="0" />
          </linearGradient>
          <linearGradient id={`${uid}-ligne`} x1="0" y1="0" x2="1" y2="0">
            <stop offset="0%" stopColor="#7dd3fc" />
            <stop offset="100%" stopColor={COULEUR_PRINCIPALE} />
          </linearGradient>
        </defs>

        {graduations.map((v) => (
          <g key={v}>
            <line className="graphe-grille" x1={MARGE.gauche} x2={L - MARGE.droite} y1={y(v)} y2={y(v)} />
            <text className="graphe-axe" x={MARGE.gauche - 10} y={y(v) + 4} textAnchor="end">
              {nombreFr(v)}
            </text>
          </g>
        ))}
        <line className="graphe-base" x1={MARGE.gauche} x2={L - MARGE.droite} y1={base} y2={base} />

        {aire && <path className="graphe-aire" d={aire} fill={`url(#${uid}-aire)`} />}
        {n > 1 && (
          <path
            className="graphe-cumul"
            d={ligneCumul}
            pathLength={1}
            fill="none"
            stroke={COULEUR_CUMUL}
            strokeWidth="2.2"
            style={{ animationDelay: `${0.5}s` } as CSSProperties}
          />
        )}
        {n > 1 && (
          <path
            className="graphe-ligne"
            d={ligne}
            pathLength={1}
            fill="none"
            stroke={`url(#${uid}-ligne)`}
            strokeWidth="3.4"
            strokeLinecap="round"
          />
        )}

        {actif !== null && (
          <line className="graphe-guide" x1={x(actif)} x2={x(actif)} y1={MARGE.haut - 6} y2={base} />
        )}

        {donnees.map((d, i) => {
          const retard = 0.5 + duree * (n > 1 ? i / (n - 1) : 0);
          const style = { "--d": `${retard}s` } as CSSProperties;
          const lignes = lignesLibelle(d.libelle, caracteres);
          return (
            <g key={`${d.libelle}-${i}`}>
              {i === indiceMax && d.nombre > 0 && (
                <circle className="graphe-pulse" cx={x(i)} cy={y(d.nombre)} r="7" style={style} />
              )}
              <circle
                className="graphe-point graphe-point-cumul"
                cx={x(i)}
                cy={y(cumuls[i])}
                r={actif === i ? 5 : 3.6}
                style={style}
              />
              <circle className="graphe-point" cx={x(i)} cy={y(d.nombre)} r={actif === i ? 7.5 : 5.5} style={style} />
              <text className="graphe-valeur" x={x(i)} y={y(d.nombre) - 12} textAnchor="middle" style={style}>
                {nombreFr(d.nombre)}
              </text>
              <text className="graphe-etiquette" x={x(i)} y={base + 20} textAnchor="middle">
                {lignes.map((ligneTexte, k) => (
                  <tspan key={k} x={x(i)} dy={k === 0 ? 0 : 14}>
                    {ligneTexte}
                  </tspan>
                ))}
              </text>
              <rect
                className="graphe-zone"
                x={MARGE.gauche + i * colonne}
                y={MARGE.haut - 10}
                width={colonne}
                height={hauteur + MARGE.bas + 10}
                onMouseEnter={() => setActif(i)}
              />
            </g>
          );
        })}

        {bulle && (
          <g className="graphe-bulle" transform={`translate(${bulleX} ${bulleY})`} pointerEvents="none">
            <rect width={bulle.largeur} height={bulle.hauteurBulle} rx="10" />
            <text x="12" y="22" className="graphe-bulle-titre">
              {donnees[bulle.i].libelle.length > 24
                ? `${donnees[bulle.i].libelle.slice(0, 23)}…`
                : donnees[bulle.i].libelle}
            </text>
            <text x="12" y="44" className="graphe-bulle-ligne">
              <tspan fill={COULEUR_PRINCIPALE}>●</tspan> {nombreFr(donnees[bulle.i].nombre)} {unite}
              {donnees[bulle.i].nombre > 1 ? "s" : ""}
            </text>
            <text x="12" y="62" className="graphe-bulle-ligne">
              <tspan fill={COULEUR_CUMUL}>●</tspan> Cumul : {nombreFr(cumuls[bulle.i])} sur {nombreFr(total)}
            </text>
          </g>
        )}
      </svg>
      </div>

      <table className="sr-seul">
        <caption>{titre}</caption>
        <thead>
          <tr>
            <th scope="col">Catégorie</th>
            <th scope="col">Nombre</th>
            <th scope="col">Cumul</th>
          </tr>
        </thead>
        <tbody>
          {donnees.map((d, i) => (
            <tr key={`${d.libelle}-${i}`}>
              <th scope="row">{d.libelle}</th>
              <td>{d.nombre}</td>
              <td>{cumuls[i]}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
