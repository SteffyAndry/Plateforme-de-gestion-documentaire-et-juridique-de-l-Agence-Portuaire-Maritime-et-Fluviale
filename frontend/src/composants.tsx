import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { dateFr } from "./format";
import type { RefOuNul, Resultat } from "./types";

const ACCENTS: Record<string, string> = {
  a: "aàâäáãå",
  c: "cç",
  e: "eéèêë",
  i: "iîïíì",
  o: "oôöóòõ",
  u: "uùûüú",
  y: "yÿý",
  n: "nñ",
};

function sansAccent(texte: string): string {
  return texte.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
}

function motif(termes: string[]): RegExp {
  const parties = termes.map((terme) =>
    [...terme]
      .map((c) => (ACCENTS[c] ? `[${ACCENTS[c]}]` : c.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")))
      .join(""),
  );
  return new RegExp(`(${parties.join("|")})`, "gi");
}

/** Surligne les mots recherchés. Le texte reste du texte : aucun HTML n'est injecté. */
export function Surligne({ texte, q }: { texte: string; q: string }) {
  const termes = (sansAccent(q).match(/[\p{L}\p{N}]+/gu) ?? []).filter((t) => t.length >= 3).slice(0, 8);
  if (!texte || termes.length === 0) return <>{texte}</>;
  return (
    <>
      {texte.split(motif(termes)).map((morceau, i) =>
        i % 2 === 1 ? <mark key={i}>{morceau}</mark> : <span key={i}>{morceau}</span>,
      )}
    </>
  );
}

const CLASSES_STATUT: Record<string, string> = {
  en_vigueur: "ok",
  publie: "ok",
  abroge: "alerte",
  remplace: "alerte",
  suspendu: "alerte",
  a_verifier: "attention",
  non_verifie: "attention",
  modifie: "info",
  partiellement_en_vigueur: "info",
};

/** Le statut est toujours écrit en toutes lettres : la couleur seule ne porte pas l'information. */
export function Statut({ statut }: { statut: RefOuNul }) {
  if (!statut) return null;
  return (
    <span className={`badge badge-${CLASSES_STATUT[statut.code] ?? "neutre"}`}>
      <span className="point" aria-hidden="true" />
      {statut.libelle}
    </span>
  );
}

export function Carte({ r, q }: { r: Resultat; q: string }) {
  const identite = [r.numero && `n° ${r.numero}`, r.annee].filter(Boolean).join(" · ");
  return (
    <article className="carte">
      <h3 className="carte-titre">
        <Link to={`/documents/${r.public_id}`}>{r.titre}</Link>
      </h3>
      <p className="meta">
        {r.type && <span>{r.type.libelle}</span>}
        {identite && <span>{identite}</span>}
        {r.date && <span>{dateFr(r.date)}</span>}
        <Statut statut={r.statut} />
      </p>
      {r.reference && <p className="reference">Référence : {r.reference}</p>}
      {r.resume && <p>{r.resume}</p>}
      {r.extrait && (
        <p className="extrait">
          <Surligne texte={r.extrait} q={q} />
        </p>
      )}
      {r.source && <p className="source">Source : {r.source}</p>}
    </article>
  );
}

const CHEMIN_VAGUE = "M0,60 C150,20 350,100 600,60 C850,20 1050,100 1200,60 L1200,120 L0,120 Z";

/** Vagues animées en bas d'une bannière (décor maritime). */
export function Vagues({ basses = false }: { basses?: boolean }) {
  const vague = (classe: string) => (
    <div className={`vague ${classe}`}>
      <svg viewBox="0 0 1200 120" preserveAspectRatio="none">
        <path d={CHEMIN_VAGUE} />
      </svg>
      <svg viewBox="0 0 1200 120" preserveAspectRatio="none">
        <path d={CHEMIN_VAGUE} />
      </svg>
    </div>
  );
  return (
    <div className={`vagues ${basses ? "vagues-basses" : ""}`} aria-hidden="true">
      {vague("vague-arriere")}
      {vague("vague-avant")}
    </div>
  );
}

export function Bandeau({
  titre,
  sousTitre,
  children,
}: {
  titre: string;
  sousTitre?: string;
  children?: ReactNode;
}) {
  return (
    <section className="bandeau">
      <div className="hero-orbes" aria-hidden="true">
        <span />
        <span />
      </div>
      <div className="conteneur bandeau-interne">
        <h1 className="monte">{titre}</h1>
        {sousTitre && (
          <p className="monte" style={{ animationDelay: "100ms" }}>
            {sousTitre}
          </p>
        )}
        {children}
      </div>
      <Vagues basses />
    </section>
  );
}

export function Chargement({ texte = "Chargement…" }: { texte?: string }) {
  return (
    <p role="status" className="info-chargement">
      {texte}
    </p>
  );
}

/** Cartes « squelette » qui brillent pendant le chargement. */
export function ChargementCartes({ n = 3, liste = false }: { n?: number; liste?: boolean }) {
  return (
    <div role="status">
      <span className="sr-seul">Chargement en cours…</span>
      <div className={liste ? "resultats" : "grille"} aria-hidden="true">
        {Array.from({ length: n }, (_, i) => (
          <div className="carte squelette-carte" key={i}>
            <div className="squelette squelette-titre" />
            <div className="squelette squelette-ligne" />
            <div className="squelette squelette-ligne court" />
          </div>
        ))}
      </div>
    </div>
  );
}

export function Erreur({ texte }: { texte: string }) {
  return (
    <p role="alert" className="erreur">
      {texte}
    </p>
  );
}

export function Ligne({ titre, valeur }: { titre: string; valeur: string | number | null | undefined }) {
  if (valeur === null || valeur === undefined || valeur === "") return null;
  return (
    <>
      <dt>{titre}</dt>
      <dd>{valeur}</dd>
    </>
  );
}