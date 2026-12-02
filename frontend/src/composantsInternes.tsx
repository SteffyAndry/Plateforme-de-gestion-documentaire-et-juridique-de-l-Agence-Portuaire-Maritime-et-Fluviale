import { useState } from "react";
import { Link } from "react-router-dom";
import { Statut, Surligne } from "./composants";
import { dateFr, tailleFichier } from "./format";
import type { ResultatInterne } from "./typesDocuments";

export function tonNiveau(libelle: string | null | undefined): string {
  const t = (libelle ?? "").toLowerCase();
  if (t.includes("restreint")) return "alerte";
  if (t.includes("confidentiel")) return "attention";
  if (t.includes("interne")) return "info";
  if (t.includes("public")) return "ok";
  return "neutre";
}

export function NiveauBadge({ libelle }: { libelle: string | null | undefined }) {
  if (!libelle) return null;
  return <span className={`badge badge-${tonNiveau(libelle)}`}>{libelle}</span>;
}

/** Contrôle côté navigateur (confort) : le serveur refait toujours les mêmes contrôles. */
export function controlerFichier(fichier: File, extensions: string[], tailleMax: number): string | null {
  const point = fichier.name.lastIndexOf(".");
  const extension = point >= 0 ? fichier.name.slice(point).toLowerCase() : "";
  if (!extensions.includes(extension)) {
    return `Format non autorisé${extension ? ` (${extension})` : ""}. Formats acceptés : ${extensions.join(", ")}.`;
  }
  if (fichier.size === 0) return "Le fichier est vide.";
  if (fichier.size > tailleMax) {
    return `Fichier trop volumineux (maximum ${tailleFichier(tailleMax)}).`;
  }
  return null;
}

export function CarteInterne({ r, q }: { r: ResultatInterne; q: string }) {
  const identite = [r.numero && `n° ${r.numero}`, r.annee].filter(Boolean).join(" · ");
  return (
    <article className="carte">
      <h3 className="carte-titre">
        <Link to={`/interne/documents/${r.public_id}`}>{r.titre}</Link>
      </h3>
      <p className="meta">
        {r.type && <span>{r.type.libelle}</span>}
        {identite && <span>{identite}</span>}
        {r.service && <span>{r.service.libelle}</span>}
        {r.date && <span>{dateFr(r.date)}</span>}
        <NiveauBadge libelle={r.niveau_confidentialite?.libelle} />
        <Statut statut={r.statut} />
      </p>
      {r.reference && <p className="reference">Référence : {r.reference}</p>}
      {r.resume && <p>{r.resume}</p>}
      {r.extrait && (
        <p className="extrait">
          <Surligne texte={r.extrait} q={q} />
        </p>
      )}
    </article>
  );
}

interface PropsZone {
  id: string;
  etiquette: string;
  fichier: File | null;
  extensions: string[];
  tailleMax: number;
  erreur?: string;
  onChoisir: (fichier: File) => void;
}

/** Zone de dépôt : glisser-déposer ou parcourir ; entièrement utilisable au clavier. */
export function ZoneFichier({ id, etiquette, fichier, extensions, tailleMax, erreur, onChoisir }: PropsZone) {
  const [survol, setSurvol] = useState(false);
  const accepter = (liste: FileList | null) => {
    const premier = liste?.[0];
    if (premier) onChoisir(premier);
  };
  const classes = [
    "dropzone",
    survol ? "survol" : "",
    fichier ? "rempli" : "",
    erreur ? "invalide" : "",
  ].join(" ");
  return (
    <div>
      <input
        id={id}
        type="file"
        className="fichier-entree sr-seul"
        accept={extensions.join(",")}
        aria-describedby={erreur ? `${id}-erreur` : undefined}
        aria-invalid={erreur ? true : undefined}
        onChange={(e) => {
          accepter(e.target.files);
          e.target.value = "";
        }}
      />
      <label
        htmlFor={id}
        className={classes}
        onDragOver={(e) => {
          e.preventDefault();
          setSurvol(true);
        }}
        onDragLeave={() => setSurvol(false)}
        onDrop={(e) => {
          e.preventDefault();
          setSurvol(false);
          accepter(e.dataTransfer.files);
        }}
      >
        <svg className="dropzone-icone" viewBox="0 0 24 24" aria-hidden="true">
          <path d="M12 16V4M7 9l5-5 5 5M5 20h14" />
        </svg>
        <span className="dropzone-titre">{fichier ? fichier.name : etiquette}</span>
        <span className="dropzone-aide">
          {fichier
            ? `${tailleFichier(fichier.size)} · cliquez ou déposez un autre fichier pour le remplacer`
            : `Glissez le fichier ici ou cliquez pour parcourir. Formats : ${extensions.join(", ")} · ${tailleFichier(tailleMax)} maximum.`}
        </span>
      </label>
      {erreur && (
        <p className="erreur-champ" id={`${id}-erreur`} role="alert">
          {erreur}
        </p>
      )}
    </div>
  );
}

export function BarreEnvoi({ part }: { part: number }) {
  const pourcent = Math.round(part * 100);
  return (
    <div className="envoi" aria-live="polite">
      <div
        className="envoi-piste"
        role="progressbar"
        aria-label="Envoi du fichier"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={pourcent}
      >
        <div className="envoi-barre" style={{ transform: `scaleX(${part})` }} />
      </div>
      <p className="envoi-texte">
        {part < 1 ? `Envoi du fichier… ${pourcent} %` : "Fichier reçu, traitement par le serveur…"}
      </p>
    </div>
  );
}