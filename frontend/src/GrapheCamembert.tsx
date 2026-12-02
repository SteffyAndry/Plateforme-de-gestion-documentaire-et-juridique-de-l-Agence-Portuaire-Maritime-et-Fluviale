import { useEffect, useId, useRef, useState } from "react";
import type { CSSProperties } from "react";

export interface PointGraphe {
  libelle: string;
  nombre: number;
  /** Unité propre à cette donnée (sinon : l'unité générale du graphique). */
  unite?: string;
}

/** Couleurs des tranches : le bleu de la charte en premier, puis des teintes vives. */
const PALETTE = [
  "#1d6fb8",
  "#e11d6c",
  "#16a34a",
  "#f59e0b",
  "#38bdf8",
  "#7c3aed",
  "#f97316",
  "#14b8a6",
  "#84cc16",
  "#ef4444",
  "#a855f7",
  "#64748b",
];

interface Geometrie {
  W: number;
  H: number;
  cx: number;
  cy: number;
  rx: number;
  ry: number;
  ep: number;
}

/** Grand écran : camembert au centre, étiquettes reliées par des traits de chaque côté. */
const LARGE: Geometrie = { W: 960, H: 430, cx: 480, cy: 190, rx: 200, ry: 116, ep: 30 };
/** Petit écran : camembert seul, la légende passe en dessous. */
const COMPACT: Geometrie = { W: 460, H: 300, cx: 230, cy: 130, rx: 168, ry: 98, ep: 26 };

interface Tranche {
  i: number;
  libelle: string;
  nombre: number;
  part: number;
  a0: number;
  a1: number;
  mid: number;
  couleur: string;
}

interface Etiquette {
  t: Tranche;
  droite: boolean;
  ax: number;
  ay: number;
  ly: number;
}

const rad = (degres: number) => (degres * Math.PI) / 180;
const f = (n: number) => n.toFixed(1);
const nombreFr = (n: number) => n.toLocaleString("fr-FR");

function melanger(hex: string, cible: number, t: number): string {
  const n = parseInt(hex.slice(1), 16);
  const m = (c: number) => Math.round(c + (cible - c) * t);
  return `rgb(${m((n >> 16) & 255)},${m((n >> 8) & 255)},${m(n & 255)})`;
}
const eclaircir = (hex: string, t: number) => melanger(hex, 255, t);
const assombrir = (hex: string, t: number) => melanger(hex, 0, t);

function couper(texte: string, max: number): string {
  return texte.length > max ? `${texte.slice(0, max - 1)}…` : texte;
}

function pourcentage(part: number): string {
  const p = part * 100;
  return p > 0 && p < 1 ? "< 1 %" : `${Math.round(p)} %`;
}

/** Répartit les étiquettes d'un côté pour qu'elles ne se chevauchent pas. */
function repartir(
  liste: { t: Tranche; ax: number; ay: number; droite: boolean }[],
  haut: number,
  bas: number,
): Etiquette[] {
  const tri = [...liste].sort((a, b) => a.ay - b.ay);
  if (tri.length === 0) return [];
  const espace = tri.length > 1 ? Math.min(52, (bas - haut) / (tri.length - 1)) : 52;
  const ys = tri.map((e) => e.ay);
  for (let k = 0; k < ys.length; k++) {
    ys[k] = k === 0 ? Math.max(haut, ys[k]) : Math.max(ys[k], ys[k - 1] + espace);
  }
  for (let k = ys.length - 1; k >= 0; k--) {
    ys[k] = k === ys.length - 1 ? Math.min(bas, ys[k]) : Math.min(ys[k], ys[k + 1] - espace);
  }
  return tri.map((e, k) => ({ ...e, ly: ys[k] }));
}

/**
 * Camembert 3D éclaté. Les parts sont calculées uniquement à partir
 * des données reçues (même interface que l'ancien graphique en courbe).
 */
export default function GrapheCamembert({
  donnees,
  unite,
  titre,
  couleurs,
  afficherPart = true,
}: {
  donnees: PointGraphe[];
  unite: string;
  titre: string;
  /** Couleurs imposées (une par donnée, au format #rrggbb). Sinon : palette par défaut. */
  couleurs?: string[];
  /** Faux : on affiche les valeurs (et non les pourcentages), pour des données d'unités différentes. */
  afficherPart?: boolean;
}) {
  const uid = useId().replace(/:/g, "");
  const [actif, setActif] = useState<number | null>(null);
  const [compact, setCompact] = useState(false);
  const cadre = useRef<HTMLDivElement>(null);

  // Sous 620 px de large : version compacte (légende sous le camembert).
  useEffect(() => {
    const element = cadre.current;
    if (!element) return;
    const maj = () => {
      const l = element.clientWidth;
      if (l > 0) setCompact(l < 620);
    };
    maj();
    if (typeof ResizeObserver === "undefined") return;
    const observateur = new ResizeObserver(maj);
    observateur.observe(element);
    return () => observateur.disconnect();
  }, [donnees.length]);

  const valeurs = donnees.map((d) => Math.max(0, d.nombre));
  const total = valeurs.reduce((somme, v) => somme + v, 0);

  if (donnees.length === 0 || total === 0) {
    return <p className="vide-petit graphe-vide">Aucune donnée pour le moment.</p>;
  }

  const g = compact ? COMPACT : LARGE;
  const indiceMax = valeurs.indexOf(Math.max(...valeurs));

  let angle = -90;
  const toutes: Tranche[] = donnees.map((d, i) => {
    const part = valeurs[i] / total;
    const a0 = angle;
    angle += part * 360;
    return {
      i,
      libelle: d.libelle,
      nombre: valeurs[i],
      part,
      a0,
      a1: angle,
      mid: (a0 + angle) / 2,
      couleur: couleurs?.[i] ?? PALETTE[i % PALETTE.length],
    };
  });
  const visibles = toutes.filter((t) => t.part > 0);
  const seule = visibles.length === 1;

  const P = (a: number, k = 1) => ({
    x: g.cx + k * g.rx * Math.cos(rad(a)),
    y: g.cy + k * g.ry * Math.sin(rad(a)),
  });

  const explosion = (t: Tranche) => {
    if (seule) return { ox: 0, oy: 0 };
    const e = (actif === t.i ? 22 : t.i === indiceMax ? 16 : 8) * (compact ? 0.8 : 1);
    return { ox: e * Math.cos(rad(t.mid)), oy: e * Math.sin(rad(t.mid)) * (g.ry / g.rx) };
  };

  const cheminHaut = (t: Tranche) => {
    if (t.a1 - t.a0 >= 359.9) {
      return `M${f(g.cx - g.rx)},${f(g.cy)} A${g.rx},${g.ry} 0 1 1 ${f(g.cx + g.rx)},${f(g.cy)} A${g.rx},${g.ry} 0 1 1 ${f(g.cx - g.rx)},${f(g.cy)} Z`;
    }
    const p0 = P(t.a0);
    const p1 = P(t.a1);
    const grand = t.a1 - t.a0 > 180 ? 1 : 0;
    return `M${f(g.cx)},${f(g.cy)} L${f(p0.x)},${f(p0.y)} A${g.rx},${g.ry} 0 ${grand} 1 ${f(p1.x)},${f(p1.y)} Z`;
  };

  /** Épaisseur : seule la partie avant (0° à 180°) de l'arc est visible. */
  const cheminParoi = (t: Tranche) => {
    const deb = Math.max(t.a0, 0);
    const fin = Math.min(t.a1, 180);
    if (fin - deb <= 0.01) return "";
    const p0 = P(deb);
    const p1 = P(fin);
    return `M${f(p0.x)},${f(p0.y)} A${g.rx},${g.ry} 0 0 1 ${f(p1.x)},${f(p1.y)} L${f(p1.x)},${f(p1.y + g.ep)} A${g.rx},${g.ry} 0 0 0 ${f(p0.x)},${f(p0.y + g.ep)} Z`;
  };

  /** Faces des coupes entre tranches, visibles seulement quand elles font face au spectateur. */
  const cheminsCoupes = (t: Tranche) => {
    if (t.a1 - t.a0 >= 359.9) return [];
    const coupe = (a: number) => {
      const p = P(a);
      return `M${f(g.cx)},${f(g.cy)} L${f(p.x)},${f(p.y)} L${f(p.x)},${f(p.y + g.ep)} L${f(g.cx)},${f(g.cy + g.ep)} Z`;
    };
    const chemins: string[] = [];
    if (Math.cos(rad(t.a0)) < 0) chemins.push(coupe(t.a0));
    if (Math.cos(rad(t.a1)) > 0) chemins.push(coupe(t.a1));
    return chemins;
  };

  // Les tranches du fond sont dessinées en premier.
  const ordre = [...visibles].sort((a, b) => Math.sin(rad(a.mid)) - Math.sin(rad(b.mid)));

  // Étiquettes reliées par des traits (grand écran uniquement).
  let etiquettes: Etiquette[] = [];
  if (!compact) {
    const points = visibles.map((t) => {
      const { ox, oy } = explosion(t);
      // Une tranche unique est étiquetée sur sa droite ; sinon, selon son milieu.
      const am = seule ? -30 : t.mid;
      const c = Math.cos(rad(am));
      const s = Math.sin(rad(am));
      return {
        t,
        droite: c >= 0,
        ax: g.cx + ox + g.rx * c,
        ay: g.cy + oy + g.ry * s,
      };
    });
    etiquettes = [
      ...repartir(points.filter((p) => p.droite), 46, g.H - 22),
      ...repartir(points.filter((p) => !p.droite), 46, g.H - 22),
    ];
  }

  const coudeX = (e: Etiquette) =>
    e.droite ? Math.max(e.ax + 14, g.cx + g.rx + 42) : Math.min(e.ax - 14, g.cx - g.rx - 42);
  const finX = (e: Etiquette) => (e.droite ? g.W - 14 : 14);

  const resume = `${titre} : ${donnees
    .map((d, i) =>
      afficherPart ? `${d.libelle} ${valeurs[i]} (${pourcentage(valeurs[i] / total)})` : `${d.libelle} ${valeurs[i]}`,
    )
    .join(", ")}. Total ${total}.`;

  const pluriel = (n: number, i: number) => {
    const u = donnees[i].unite ?? unite;
    return `${u}${n > 1 ? "s" : ""}`;
  };
  const sansValeur = toutes.filter((t) => t.part === 0);

  return (
    <div className={`graphe graphe-camembert${compact ? " compact" : ""}`}>
      <div className="graphe-cadre" ref={cadre}>
        <svg
          className="graphe-svg camembert-svg"
          viewBox={`0 0 ${g.W} ${g.H}`}
          preserveAspectRatio="xMidYMid meet"
          role="img"
          aria-label={resume}
          onMouseLeave={() => setActif(null)}
        >
          <defs>
            <radialGradient id={`${uid}-ombre`} cx="0.5" cy="0.5" r="0.5">
              <stop offset="0%" stopColor="#000" stopOpacity="0.55" />
              <stop offset="100%" stopColor="#000" stopOpacity="0" />
            </radialGradient>
            <radialGradient id={`${uid}-lueur`} cx="0.5" cy="0.5" r="0.5">
              <stop offset="0%" stopColor="#38bdf8" stopOpacity="0.22" />
              <stop offset="100%" stopColor="#38bdf8" stopOpacity="0" />
            </radialGradient>
            {visibles.map((t) => (
              <g key={t.i}>
                <linearGradient id={`${uid}-h${t.i}`} x1="0.1" y1="0" x2="0.9" y2="1">
                  <stop offset="0%" stopColor={eclaircir(t.couleur, 0.38)} />
                  <stop offset="55%" stopColor={t.couleur} />
                  <stop offset="100%" stopColor={assombrir(t.couleur, 0.24)} />
                </linearGradient>
                <linearGradient id={`${uid}-p${t.i}`} x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor={assombrir(t.couleur, 0.32)} />
                  <stop offset="100%" stopColor={assombrir(t.couleur, 0.58)} />
                </linearGradient>
              </g>
            ))}
          </defs>

          <ellipse
            className="camembert-lueur"
            cx={g.cx}
            cy={g.cy + g.ep / 2}
            rx={g.rx * 1.3}
            ry={g.ry * 1.6}
            fill={`url(#${uid}-lueur)`}
          />
          <ellipse
            className="camembert-ombre"
            cx={g.cx}
            cy={g.cy + g.ry + g.ep - 4}
            rx={g.rx * 1.1}
            ry={g.ry * 0.42}
            fill={`url(#${uid}-ombre)`}
          />

          {/* Les traits passent derrière les tranches : pas de croisement visible. */}
          {etiquettes.map((e) => (
            <path
              key={`trait-${e.t.i}`}
              className={`camembert-trait${actif === e.t.i ? " actif" : ""}`}
              style={{ "--d": `${(e.t.i * 0.12 + 0.55).toFixed(2)}s` } as CSSProperties}
              d={`M${f(e.ax)},${f(e.ay)} L${f(coudeX(e))},${f(e.ly)} L${f(finX(e))},${f(e.ly)}`}
              pathLength={1}
            />
          ))}

          {ordre.map((t) => {
            const { ox, oy } = explosion(t);
            const paroi = cheminParoi(t);
            const px = g.cx + 0.62 * g.rx * Math.cos(rad(t.mid));
            const py = g.cy + 0.62 * g.ry * Math.sin(rad(t.mid));
            const style = {
              "--ex": `${f(ox)}px`,
              "--ey": `${f(oy)}px`,
              "--d": `${(t.i * 0.12).toFixed(2)}s`,
              transformOrigin: `${g.cx}px ${g.cy}px`,
            } as CSSProperties;
            return (
              <g
                key={t.i}
                className={`camembert-tranche${actif === t.i ? " actif" : ""}`}
                style={style}
                onMouseEnter={() => setActif(t.i)}
              >
                {cheminsCoupes(t).map((d, k) => (
                  <path key={k} d={d} fill={assombrir(t.couleur, 0.4)} />
                ))}
                {paroi && <path d={paroi} fill={`url(#${uid}-p${t.i})`} />}
                <path
                  className="camembert-face"
                  d={cheminHaut(t)}
                  fill={`url(#${uid}-h${t.i})`}
                  stroke="rgba(255,255,255,0.42)"
                  strokeWidth="1"
                  strokeLinejoin="round"
                />
                {t.part >= (afficherPart ? (compact ? 0.09 : 0.07) : 0.05) && (
                  <text className="camembert-pct" x={px} y={py + 5} textAnchor="middle">
                    {afficherPart ? pourcentage(t.part) : nombreFr(t.nombre)}
                  </text>
                )}
              </g>
            );
          })}

          {etiquettes.map((e) => {
            const ex = coudeX(e);
            const tx = e.droite ? ex + 8 : ex - 8;
            const ancre = e.droite ? "start" : "end";
            const d = (e.t.i * 0.12 + 0.55).toFixed(2);
            return (
              <g
                key={e.t.i}
                className={`camembert-etiquette${actif === e.t.i ? " actif" : ""}`}
                style={{ "--d": `${d}s` } as CSSProperties}
                onMouseEnter={() => setActif(e.t.i)}
              >
                <circle className="camembert-point" cx={e.ax} cy={e.ay} r="3.4" />
                <circle className="camembert-puce" cx={tx + (e.droite ? 6 : -6)} cy={e.ly - 31} r="5.5" fill={e.t.couleur} />
                <text
                  className="camembert-nom"
                  x={tx + (e.droite ? 18 : -18)}
                  y={e.ly - 26}
                  textAnchor={ancre}
                >
                  {couper(e.t.libelle, 24)}
                </text>
                <text className="camembert-sous" x={tx} y={e.ly - 8} textAnchor={ancre}>
                  {nombreFr(e.t.nombre)} {pluriel(e.t.nombre, e.t.i)}
                  {afficherPart ? ` · ${pourcentage(e.t.part)}` : ""}
                </text>
              </g>
            );
          })}
        </svg>
      </div>

      {!compact && sansValeur.length > 0 && (
        <ul className="camembert-zeros" aria-hidden="true">
          {sansValeur.map((t) => (
            <li key={t.i}>
              <span className="camembert-chip" style={{ background: t.couleur }} />
              <span>{t.libelle}</span>
              <strong>
                {nombreFr(t.nombre)} {pluriel(t.nombre, t.i)}
              </strong>
            </li>
          ))}
        </ul>
      )}

      {compact && (
        <ul className="camembert-legende">
          {toutes.map((t) => (
            <li
              key={t.i}
              className={actif === t.i ? "actif" : ""}
              onMouseEnter={() => setActif(t.i)}
              onMouseLeave={() => setActif(null)}
            >
              <span className="camembert-chip" style={{ background: t.couleur }} aria-hidden="true" />
              <span className="camembert-legende-nom">{t.libelle}</span>
              <strong>{nombreFr(t.nombre)}</strong>
              <span className="camembert-legende-pct">
                {afficherPart ? pourcentage(t.part) : pluriel(t.nombre, t.i)}
              </span>
            </li>
          ))}
        </ul>
      )}

      <table className="sr-seul">
        <caption>{titre}</caption>
        <thead>
          <tr>
            <th scope="col">Catégorie</th>
            <th scope="col">Nombre</th>
            {afficherPart && <th scope="col">Part</th>}
          </tr>
        </thead>
        <tbody>
          {toutes.map((t) => (
            <tr key={t.i}>
              <th scope="row">{t.libelle}</th>
              <td>{t.nombre}</td>
              {afficherPart && <td>{pourcentage(t.part)}</td>}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
