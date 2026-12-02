import { useEffect, useState } from "react";
import type { CSSProperties } from "react";
import { Link } from "react-router-dom";
import { Compteur, Reveal } from "../../anim";
import { useDonnees, useTitre } from "../../api";
import { apiQ } from "../../apiQualite";
import { ChargementCartes, Erreur } from "../../composants";
import type { Anomalie, Indicateur, LigneAnomalie } from "../../typesQualite";

function tonJauge(i: Indicateur): string {
  if (i.valeur === null) return "neutre";
  const bon = i.sens === "haut" ? i.valeur : 100 - i.valeur;
  if (bon >= 90) return "ok";
  if (bon >= 70) return "attention";
  return "alerte";
}

function Jauge({ i }: { i: Indicateur }) {
  const part = i.valeur === null ? 0 : Math.max(0, Math.min(1, i.valeur / 100));
  const ton = tonJauge(i);
  const style = { "--pct": String(part) } as CSSProperties;
  const lecture = i.valeur === null ? "non mesurable" : `${i.valeur} %`;
  return (
    <div className="jauge-carte">
      <div className={`jauge jauge-${ton}`} role="img" aria-label={`${i.libelle} : ${lecture}`}>
        <svg viewBox="0 0 100 100" aria-hidden="true">
          <circle className="jauge-piste" cx="50" cy="50" r="42" />
          <circle className="jauge-arc" cx="50" cy="50" r="42" style={style} />
        </svg>
        <span className="jauge-valeur">
          {i.valeur === null ? (
            "–"
          ) : (
            <>
              <Compteur valeur={Math.round(i.valeur)} />
              <small> %</small>
            </>
          )}
        </span>
      </div>
      <h3>{i.libelle}</h3>
      <p className="date-ligne">{i.description}</p>
      <p className="fraction">
        {i.denominateur === 0 ? "Aucun élément concerné" : `${i.numerateur} sur ${i.denominateur}`}
      </p>
    </div>
  );
}

function ListeAnomalie({ code }: { code: string }) {
  const [lignes, setLignes] = useState<LigneAnomalie[]>([]);
  const [page, setPage] = useState(1);
  const [total, setTotal] = useState(0);
  const [charge, setCharge] = useState(true);
  const [erreur, setErreur] = useState("");

  useEffect(() => {
    const controle = new AbortController();
    setCharge(true);
    apiQ
      .anomalie(code, page, controle.signal)
      .then((reponse) => {
        setLignes((precedentes) => (page === 1 ? reponse.results : [...precedentes, ...reponse.results]));
        setTotal(reponse.count);
        setErreur("");
      })
      .catch((e: unknown) => {
        if (!controle.signal.aborted) setErreur(e instanceof Error ? e.message : "Liste indisponible.");
      })
      .finally(() => {
        if (!controle.signal.aborted) setCharge(false);
      });
    return () => controle.abort();
  }, [code, page]);

  return (
    <div className="liste-qualite">
      {erreur && <Erreur texte={erreur} />}
      <ul className="lignes-qualite">
        {lignes.map((l) => (
          <li key={l.public_id}>
            <Link to={`/interne/documents/${l.public_id}`} className="titre-ligne">
              {l.titre}
            </Link>
            <span className="date-ligne">
              {l.numero ? ` · n° ${l.numero}` : ""}
              {l.statut ? ` · ${l.statut}` : ""}
            </span>
            {l.detail && <p className="detail-qualite">{l.detail}</p>}
          </li>
        ))}
      </ul>
      {charge && <p className="date-ligne" role="status">Chargement…</p>}
      {!charge && lignes.length < total && (
        <button type="button" className="bouton bouton-secondaire petit" onClick={() => setPage((p) => p + 1)}>
          Charger plus ({lignes.length} sur {total})
        </button>
      )}
    </div>
  );
}

function CarteAnomalie({ a, ouverte, surBascule }: { a: Anomalie; ouverte: boolean; surBascule: () => void }) {
  const vide = a.nombre === 0;
  return (
    <article className={`anomalie ${vide ? "ok" : a.ton}`}>
      <header className="anomalie-entete">
        <span className="anomalie-nombre">
          <Compteur valeur={a.nombre} />
        </span>
        <h3>{a.libelle}</h3>
      </header>
      <p className="date-ligne">{a.description}</p>
      {vide ? (
        <p className="anomalie-ok">
          <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
            <path d="M5 12.5l4.5 4.5L19 7.5" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
          Aucune anomalie
        </p>
      ) : (
        <button type="button" className="bouton bouton-secondaire petit" aria-expanded={ouverte} onClick={surBascule}>
          {ouverte ? "Masquer les textes" : "Voir les textes concernés"}
        </button>
      )}
      {ouverte && !vide && <ListeAnomalie code={a.code} />}
    </article>
  );
}

export default function QualiteCorpus() {
  useTitre("Qualité du corpus");
  const [revision, setRevision] = useState(0);
  const synthese = useDonnees((s) => apiQ.synthese(s), `qualite-${revision}`);
  const [ouvertes, setOuvertes] = useState<string[]>([]);

  function basculer(code: string) {
    setOuvertes((o) => (o.includes(code) ? o.filter((x) => x !== code) : [...o, code]));
  }

  if (synthese.chargement && !synthese.donnees) return <ChargementCartes n={4} />;
  if (synthese.erreur || !synthese.donnees) return <Erreur texte={synthese.erreur ?? "Contrôle indisponible."} />;

  const d = synthese.donnees;
  const anomalies = [...d.anomalies].sort((a, b) => Number(a.nombre === 0) - Number(b.nombre === 0));
  const aTraiter = d.anomalies.filter((a) => a.ton !== "info").reduce((somme, a) => somme + a.nombre, 0);
  return (
    <>
      <div className="entete-page">
        <h2>Qualité du corpus</h2>
        <button
          type="button"
          className="bouton bouton-secondaire"
          onClick={() => {
            setRevision((n) => n + 1);
          }}
          disabled={synthese.chargement}
        >
          {synthese.chargement ? "Actualisation…" : "Actualiser"}
        </button>
      </div>
      <p className="compte-resultats">
        Contrôle du corpus juridique ({d.total_textes} texte{d.total_textes > 1 ? "s" : ""}). Les chiffres sont calculés à
        chaque ouverture ; le seuil de qualité de l'OCR est de {d.seuil_ocr} sur 100.
      </p>

      {d.total_textes === 0 ? (
        <p className="vide">Le corpus juridique est vide pour le moment.</p>
      ) : (
        <>
          <Reveal>
            <div className="jauges">
              {d.indicateurs.map((i) => (
                <Jauge key={i.code} i={i} />
              ))}
            </div>
          </Reveal>

          <p className={`synthese-qualite ${aTraiter === 0 ? "ok" : "attention"}`} role="status">
            {aTraiter === 0
              ? "Aucune anomalie à traiter : le corpus est conforme aux contrôles."
              : `${aTraiter} anomalie${aTraiter > 1 ? "s" : ""} à traiter dans le corpus.`}
          </p>

          <Reveal>
            <div className="anomalies-grille">
              {anomalies.map((a) => (
                <CarteAnomalie key={`${a.code}-${revision}`} a={a} ouverte={ouvertes.includes(a.code)} surBascule={() => basculer(a.code)} />
              ))}
            </div>
          </Reveal>
        </>
      )}
    </>
  );
}