import { useEffect, useRef, useState } from "react";
import type { FormEvent, ReactNode } from "react";
import { useDonnees } from "../../api";
import { useMessagePersistant } from "../../messages";
import { apiW } from "../../apiWorkflow";
import { Chargement, Erreur, Ligne } from "../../composants";

import { dateFr } from "../../format";
import type { Option, Referentiels } from "../../typesDocuments";
import type { FicheValeurs } from "../../typesWorkflow";

interface Valeurs {
  type_texte: string;
  numero: string;
  annee: string;
  titre_officiel: string;
  objet: string;
  date_texte: string;
  date_publication: string;
  date_entree_vigueur: string;
  autorite: string;
  domaine: string;
  langue: string;
  source: string;
  reference_publication: string;
  statut: string;
}

const VIDE: Valeurs = {
  type_texte: "",
  numero: "",
  annee: "",
  titre_officiel: "",
  objet: "",
  date_texte: "",
  date_publication: "",
  date_entree_vigueur: "",
  autorite: "",
  domaine: "",
  langue: "",
  source: "",
  reference_publication: "",
  statut: "",
};

function propsChamp(id: keyof Valeurs, erreurs: Record<string, string>) {
  const erreur = erreurs[id];
  return {
    "aria-invalid": Boolean(erreur),
    "aria-describedby": erreur ? `erreur-${id}` : undefined,
  };
}

function Champ({
  id,
  label,
  obligatoire,
  erreur,
  aide,
  children,
}: {
  id: string;
  label: string;
  obligatoire?: boolean;
  erreur?: string;
  aide?: string;
  children: ReactNode;
}) {
  return (
    <div className="champ">
      <label htmlFor={id}>
        {label}
        {obligatoire && <span className="requis" aria-hidden="true"> *</span>}
      </label>
      {children}
      {erreur && (
        <p className="erreur" id={`erreur-${id}`} role="alert">
          {erreur}
        </p>
      )}
      {aide && <p className="aide-champ">{aide}</p>}
    </div>
  );
}
function depuis(f: FicheValeurs | null): Valeurs {
  if (!f) return VIDE;
  return {
    type_texte: f.type_texte ?? "",
    numero: f.numero,
    annee: f.annee ? String(f.annee) : "",
    titre_officiel: f.titre_officiel,
    objet: f.objet,
    date_texte: f.date_texte ?? "",
    date_publication: f.date_publication ?? "",
    date_entree_vigueur: f.date_entree_vigueur ?? "",
    autorite: f.autorite ?? "",
    domaine: f.domaine ?? "",
    langue: f.langue ?? "",
    source: f.source,
    reference_publication: f.reference_publication,
    statut: f.statut ?? "",
  };
}

function libelle(liste: Option[] | undefined, code: string | null | undefined): string {
  if (!code) return "";
  return liste?.find((o) => o.code === code)?.libelle ?? code;
}

function codeAutomatique(
  valeurs: Valeurs,
  types: Referentiels["types_texte"] | undefined,
): string {
  const type = types?.find((t) => t.code === valeurs.type_texte);
  const numero = valeurs.numero.trim();
  const annee = valeurs.annee.trim() || valeurs.date_texte.slice(0, 4);
  const abreviation = type?.abreviation?.trim().toUpperCase() ?? "";

  if (!abreviation || !numero || !/^\d{4}$/.test(annee)) {
    return "";
  }

  return `${abreviation}-${numero}-${annee}`;
}

function Selection({
  id,
  valeur,
  options,
  surChangement,
  erreurs,
  vide,
}: {
  id: keyof Valeurs;
  valeur: string;
  options: { code: string; libelle: string }[];
  surChangement: (v: string) => void;
  erreurs: Record<string, string>;
  vide: string;
}) {
  return (
    <select id={id} value={valeur} onChange={(e) => surChangement(e.target.value)} {...propsChamp(id, erreurs)}>
      <option value="">{vide}</option>
      {options.map((o) => (
        <option key={o.code} value={o.code}>
          {o.libelle}
        </option>
      ))}
    </select>
  );
}

export default function FicheJuridique({
  id,
  revision,
  surChangement,
  etatWorkflow,
}: {
  id: string;
  revision: number;
  surChangement: () => void;
  etatWorkflow: string;
}) {
  const fiche = useDonnees((s) => apiW.fiche(id, s), `${id}-fiche-${revision}`);
  const refs = useDonnees(
    (signal) =>
      fetch("/api/interne/referentiels/", {
        credentials: "same-origin",
        signal,
        headers: { Accept: "application/json" },
      }).then(async (reponse) => {
        if (!reponse.ok) {
          throw new Error(
            reponse.status === 401 || reponse.status === 403
              ? "Accès refusé aux référentiels."
              : "Impossible de charger les référentiels."
          );
        }
        return (await reponse.json()) as Referentiels;
      }),
    "referentiels"
  );
  const [valeurs, setValeurs] = useState<Valeurs>(VIDE);
  const [niveauConfidentialite, setNiveauConfidentialite] = useState("");

  // JDOC_PRESERVATION_SAISIES_V1
  // Une actualisation externe ne doit pas écraser les champs modifiés localement.
  const modificationsLocales = useRef(false);

  const [erreurs, setErreurs] = useState<Record<string, string>>({});
  const [erreurGenerale, setErreurGenerale] = useState("");
  const [confirmation, setConfirmation] = useMessagePersistant(
    `jdoc:confirmation:fiche:${id}`,
  );
  const [envoi, setEnvoi] = useState(false);

  useEffect(() => {
    if (fiche.donnees && !modificationsLocales.current) {
      setValeurs(depuis(fiche.donnees.fiche));
      setNiveauConfidentialite(fiche.donnees.niveau_confidentialite ?? "");
    }
  }, [fiche.donnees]);

  function maj<K extends keyof Valeurs>(cle: K, valeur: string) {
    modificationsLocales.current = true;
    setValeurs((v) => ({ ...v, [cle]: valeur }));
    setConfirmation("");
    setErreurGenerale("");
    setErreurs((precedentes) => {
      const suivantes = { ...precedentes };
      delete suivantes[cle];
      return suivantes;
    });
  }

  function majNiveauConfidentialite(valeur: string) {
    modificationsLocales.current = true;
    setNiveauConfidentialite(valeur);
    setConfirmation("");
    setErreurGenerale("");
    setErreurs((precedentes) => {
      const suivantes = { ...precedentes };
      delete suivantes.niveau_confidentialite;
      return suivantes;
    });
  }

  async function enregistrer(evenement: FormEvent<HTMLFormElement>) {
    evenement.preventDefault();
    setConfirmation("");
    const locales: Record<string, string> = {};
    const creation = !fiche.donnees?.existe;
    const estJuridique = fiche.donnees?.est_juridique === true;

    if (estJuridique) {
      if (creation && !valeurs.type_texte) {
        locales.type_texte = "Choisissez un type de texte.";
      }
      if (!valeurs.numero.trim()) {
        locales.numero = "Le numéro est obligatoire.";
      }
      if (!valeurs.titre_officiel.trim()) {
        locales.titre_officiel = "Le titre officiel est obligatoire.";
      }
    }
    if (Object.keys(locales).length > 0) {
      setErreurs(locales);
      setErreurGenerale("Le formulaire contient des erreurs : corrigez les champs signalés.");
      return;
    }
    const charge: Record<string, unknown> = {
      numero: valeurs.numero.trim(),
      annee: valeurs.annee ? Number(valeurs.annee) : null,
      titre_officiel: valeurs.titre_officiel.trim(),
      objet: valeurs.objet,
      date_texte: valeurs.date_texte || null,
      date_publication: valeurs.date_publication || null,
      date_entree_vigueur: valeurs.date_entree_vigueur || null,
      autorite: valeurs.autorite || null,
      domaine: valeurs.domaine || null,
      langue: valeurs.langue || null,
      source: valeurs.source,
      reference_publication: valeurs.reference_publication.trim(),
      statut: valeurs.statut || null,
    };
    if (valeurs.type_texte) charge.type_texte = valeurs.type_texte;
    if (
      etatWorkflow === "RETOUR_CORRECTION" &&
      niveauConfidentialite !== (fiche.donnees?.niveau_confidentialite ?? "")
    ) {
      charge.niveau_confidentialite = niveauConfidentialite;
    }

    setEnvoi(true);
    setErreurs({});
    setErreurGenerale("");
    setConfirmation("");
    try {
      await apiW.enregistrerFiche(id, charge);

      // Les valeurs sont maintenant enregistrées côté serveur.
      // La prochaine réponse de l'API pourra réinitialiser le formulaire.
      modificationsLocales.current = false;

      setConfirmation("Les informations complémentaires sont enregistrées.");
      surChangement();
    } catch (e) {
      if (e instanceof Error) {
        setErreurs({});
        setErreurGenerale(e.message);
      } else {
        setErreurs({});
        setErreurGenerale("L'enregistrement a échoué.");
      }
    } finally {
      setEnvoi(false);
    }
  }

  if (fiche.chargement && !fiche.donnees) return <Chargement />;
  if (fiche.erreur || !fiche.donnees) return <Erreur texte={fiche.erreur ?? "Fiche indisponible."} />;
  const r = refs.donnees;
  const { existe, modifiable, est_juridique: estJuridique } = fiche.donnees;
  const f = fiche.donnees.fiche;
  const codeGenere = codeAutomatique(valeurs, r?.types_texte);

  if (!modifiable) {
    if (!existe || !f) {
      return <p className="vide-petit">Les informations complémentaires n'ont pas encore été renseignées.</p>;
    }
    return (
      <dl className="details">
        <Ligne titre="Code" valeur={f.code} />
        <Ligne titre="Type de texte" valeur={libelle(r?.types_texte, f.type_texte)} />
        <Ligne titre="Numéro" valeur={f.numero} />
        <Ligne titre="Année" valeur={f.annee} />
        <Ligne titre="Titre officiel" valeur={f.titre_officiel} />
        <Ligne titre="Objet" valeur={f.objet} />
        <Ligne titre="Date du texte" valeur={dateFr(f.date_texte)} />
        <Ligne titre="Date de publication" valeur={dateFr(f.date_publication)} />
        <Ligne titre="Entrée en vigueur" valeur={dateFr(f.date_entree_vigueur)} />
        <Ligne titre="Autorité émettrice" valeur={libelle(r?.autorites, f.autorite)} />
        <Ligne titre="Domaine" valeur={libelle(r?.domaines, f.domaine)} />
        <Ligne titre="Langue" valeur={libelle(r?.langues, f.langue)} />
        <Ligne titre="Source" valeur={f.source} />
        <Ligne titre="Référence de publication" valeur={f.reference_publication} />
        <Ligne titre="Statut juridique" valeur={libelle(r?.statuts_juridiques, f.statut)} />
        <Ligne titre="Dernière vérification" valeur={dateFr(f.date_derniere_verification)} />
        <Ligne titre="Vérifié par" valeur={f.verifie_par} />
      </dl>
    );
  }

  return (
    <form onSubmit={enregistrer} className="formulaire-depot" noValidate>
      {erreurGenerale && (
        <p className="erreur" role="alert">
          {erreurGenerale}
        </p>
      )}
      {confirmation && (
        <p className="succes-ligne" role="status">
          {confirmation}
        </p>
      )}
      {etatWorkflow === "RETOUR_CORRECTION" && (
        <div className="avertissement" role="note">
          <p>
            Pour publier ce document sur le portail public, son niveau de confidentialité
            doit être « Public ». Vous pouvez le corriger ici avant de l'enregistrer.
          </p>
          <Champ
            id="niveau_confidentialite"
            label="Niveau de confidentialité"
            erreur={erreurs.niveau_confidentialite}
          >
            <select
              id="niveau_confidentialite"
              value={niveauConfidentialite}
              onChange={(e) => majNiveauConfidentialite(e.target.value)}
              aria-invalid={Boolean(erreurs.niveau_confidentialite)}
              aria-describedby={erreurs.niveau_confidentialite ? "erreur-niveau_confidentialite" : undefined}
            >
              <option value="">Choisir un niveau...</option>
              {(r?.niveaux ?? []).filter((niveau) => niveau.rang === 1).map((niveau) => (
                <option key={niveau.code} value={niveau.code}>
                  {niveau.libelle}
                </option>
              ))}
            </select>
          </Champ>
        </div>
      )}
      <div className="grille-depot">
        <Champ id="type_texte" label="Type de texte" obligatoire={estJuridique && !existe} erreur={erreurs.type_texte}>
          <Selection id="type_texte" valeur={valeurs.type_texte} options={r?.types_texte ?? []} surChangement={(v) => maj("type_texte", v)} erreurs={erreurs} vide="Choisir…" />
        </Champ>
        <Champ id="numero" label="Numéro" obligatoire={estJuridique} erreur={erreurs.numero}>
          <input id="numero" maxLength={100} value={valeurs.numero} onChange={(e) => maj("numero", e.target.value)} {...propsChamp("numero", erreurs)} />
        </Champ>
        <Champ id="annee" label="Année" erreur={erreurs.annee}>
          <input id="annee" type="number" min={1800} max={2200} value={valeurs.annee} onChange={(e) => maj("annee", e.target.value)} {...propsChamp("annee", erreurs)} />
        </Champ>
      </div>
      <Champ
        id="code"
        label="Code"
        aide="Généré automatiquement à partir du type de texte, du numéro et de l'année."
      >
        <input
          id="code"
          value={codeGenere}
          readOnly
          aria-readonly="true"
          placeholder="Le code apparaîtra lorsque les trois informations seront renseignées."
        />
      </Champ>
      <Champ id="titre_officiel" label="Titre officiel" obligatoire={estJuridique} erreur={erreurs.titre_officiel}>
        <input id="titre_officiel" maxLength={500} value={valeurs.titre_officiel} onChange={(e) => maj("titre_officiel", e.target.value)} {...propsChamp("titre_officiel", erreurs)} />
      </Champ>
      <Champ id="objet" label="Objet" erreur={erreurs.objet}>
        <textarea id="objet" value={valeurs.objet} onChange={(e) => maj("objet", e.target.value)} {...propsChamp("objet", erreurs)} />
      </Champ>
      <div className="grille-depot">
        <Champ id="date_texte" label="Date du texte" erreur={erreurs.date_texte} aide="Obligatoire pour la publication.">
          <input id="date_texte" type="date" value={valeurs.date_texte} onChange={(e) => maj("date_texte", e.target.value)} {...propsChamp("date_texte", erreurs)} />
        </Champ>
        <Champ id="date_publication" label="Date de publication" erreur={erreurs.date_publication}>
          <input id="date_publication" type="date" value={valeurs.date_publication} onChange={(e) => maj("date_publication", e.target.value)} {...propsChamp("date_publication", erreurs)} />
        </Champ>
        <Champ id="date_entree_vigueur" label="Entrée en vigueur" erreur={erreurs.date_entree_vigueur}>
          <input id="date_entree_vigueur" type="date" value={valeurs.date_entree_vigueur} onChange={(e) => maj("date_entree_vigueur", e.target.value)} {...propsChamp("date_entree_vigueur", erreurs)} />
        </Champ>
        <Champ id="autorite" label="Autorité émettrice" erreur={erreurs.autorite} aide="Obligatoire pour la publication.">
          <Selection id="autorite" valeur={valeurs.autorite} options={r?.autorites ?? []} surChangement={(v) => maj("autorite", v)} erreurs={erreurs} vide="Choisir…" />
        </Champ>
        <Champ id="domaine" label="Domaine juridique" erreur={erreurs.domaine}>
          <Selection id="domaine" valeur={valeurs.domaine} options={r?.domaines ?? []} surChangement={(v) => maj("domaine", v)} erreurs={erreurs} vide="Aucun" />
        </Champ>
        <Champ id="langue" label="Langue" erreur={erreurs.langue}>
          <Selection id="langue" valeur={valeurs.langue} options={r?.langues ?? []} surChangement={(v) => maj("langue", v)} erreurs={erreurs} vide="Non précisée" />
        </Champ>
      </div>
      <Champ id="source" label="Source officielle" erreur={erreurs.source} aide="Obligatoire pour la publication (journal officiel, recueil...).">
        <input id="source" value={valeurs.source} onChange={(e) => maj("source", e.target.value)} {...propsChamp("source", erreurs)} />
      </Champ>
      <Champ id="reference_publication" label="Référence de publication" erreur={erreurs.reference_publication}>
        <input id="reference_publication" maxLength={255} value={valeurs.reference_publication} onChange={(e) => maj("reference_publication", e.target.value)} {...propsChamp("reference_publication", erreurs)} />
      </Champ>
      <Champ
        id="statut"
        label="Statut juridique proposé"
        erreur={erreurs.statut}
        aide="Ce statut est proposé : il ne s'applique qu'après validation du responsable du Service juridique."
      >
        <select id="statut" value={valeurs.statut} onChange={(e) => maj("statut", e.target.value)} {...propsChamp("statut", erreurs)}>
          <option value="">Non défini</option>
          {(r?.statuts_juridiques ?? []).map((s) => (
            <option key={s.code} value={s.code}>
              {s.libelle}
              {s.autorise_publication ? "" : " (non publiable)"}
            </option>
          ))}
        </select>
      </Champ>
      <div className="actions actions-gauche">
        <button type="submit" disabled={envoi}>
          {envoi && <span className="chargeur" aria-hidden="true" />}
          {envoi ? "Enregistrement…" : "Enregistrer la fiche"}
        </button>
      </div>
    </form>
  );
}