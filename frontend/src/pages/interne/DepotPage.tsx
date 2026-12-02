import { FormEvent, useState } from "react";
import type { ChangeEvent, ReactNode } from "react";
import { Link } from "react-router-dom";
import { lire, useDonnees, useTitre } from "../../api";
import { apiDocuments, envoyerFichier, ErreurEnvoi } from "../../apiDocuments";
import { ChargementCartes, Erreur } from "../../composants";
import { BarreEnvoi, controlerFichier, ZoneFichier } from "../../composantsInternes";
import type { DepotReponse, DossierOption, OptionsDepot } from "../../typesDocuments";

interface Champs {
  titre: string;
  niveau_confidentialite: string;
  service: string;
  dossier: string;
  categorie: string;
  langue: string;
  description: string;
  auteur: string;
  source: string;
  reference: string;
  date_document: string;
  est_juridique: boolean;
}
type ChampTexte = Exclude<keyof Champs, "est_juridique">;

const OPTIONNELS: ChampTexte[] = [
  "categorie",
  "dossier",
  "langue",
  "description",
  "auteur",
  "source",
  "reference",
  "date_document",
];

function titreDepuisNom(nom: string): string {
  return nom.replace(/\.[^.]+$/, "").replace(/[_-]+/g, " ").trim();
}

function valeursInitiales(o: OptionsDepot): Champs {
  return {
    titre: "",
    niveau_confidentialite:
      o.niveaux.find((n) => n.code === "interne")?.code ?? o.niveaux[0]?.code ?? "",
    service: o.service_defaut ?? o.services[0]?.code ?? "",
    dossier: "",
    categorie: "",
    langue: o.langues.find((l) => l.code === "fr")?.code ?? "",
    description: "",
    auteur: "",
    source: "",
    reference: "",
    date_document: "",
    est_juridique: false,
  };
}

function Champ({
  id,
  libelle,
  requis,
  erreur,
  aide,
  large,
  children,
}: {
  id: string;
  libelle: string;
  requis?: boolean;
  erreur?: string;
  aide?: string;
  large?: boolean;
  children: ReactNode;
}) {
  return (
    <div className={`champ ${large ? "champ-large" : ""}`}>
      <label htmlFor={id}>
        {libelle}
        {requis && <span className="requis" aria-hidden="true"> *</span>}
      </label>
      {children}
      {aide && !erreur && <p className="aide-champ">{aide}</p>}
      {erreur && (
        <p className="erreur-champ" id={`${id}-erreur`} role="alert">
          {erreur}
        </p>
      )}
    </div>
  );
}

function Succes({ reponse, onAutre }: { reponse: DepotReponse; onAutre: () => void }) {
  return (
    <div className="succes" role="status">
      <svg className="coche" viewBox="0 0 52 52" aria-hidden="true">
        <circle cx="26" cy="26" r="24" />
        <path d="M15 27l8 8 15-17" />
      </svg>
      <h3>Document déposé</h3>
      <p>
        « {reponse.document.titre} » a été enregistré (version n° {reponse.version.numero}). Son
        contenu sera indexé en arrière-plan pour la recherche plein texte.
      </p>
      <div className="actions-succes">
        <Link className="bouton" to={`/interne/documents/${reponse.document.public_id}`}>
          Voir le document
        </Link>
        <button type="button" className="bouton-secondaire" onClick={onAutre}>
          Déposer un autre document
        </button>
      </div>
    </div>
  );
}

function FormulaireDepot({ o }: { o: OptionsDepot }) {
  const [champs, setChamps] = useState<Champs>(() => valeursInitiales(o));
  const [fichier, setFichier] = useState<File | null>(null);
  const [erreurs, setErreurs] = useState<Record<string, string>>({});
  const [general, setGeneral] = useState("");
  const [envoi, setEnvoi] = useState(false);
  const [progres, setProgres] = useState(0);
  const [reponse, setReponse] = useState<DepotReponse | null>(null);

  const listeDossiers = useDonnees(
    (signal) => lire<DossierOption[]>("/api/documents/dossiers/", {}, signal, true),
    "dossiers-depot",
  );

  const maj = (cle: ChampTexte) => (
    e: ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>,
  ) => {
    const valeur = e.target.value;
    setChamps((c) => ({
      ...c,
      [cle]: valeur,
      ...(cle === "service" ? { dossier: "" } : {}),
    }));
  };
  const attrs = (id: string) =>
    erreurs[id] ? { "aria-invalid": true, "aria-describedby": `${id}-erreur` } : {};

  function choisir(f: File) {
    const probleme = controlerFichier(f, o.extensions, o.taille_max_octets);
    setFichier(probleme ? null : f);
    setErreurs((e) => {
      const suivant = { ...e };
      if (probleme) suivant.fichier = probleme;
      else delete suivant.fichier;
      return suivant;
    });
    if (!probleme) setChamps((c) => (c.titre ? c : { ...c, titre: titreDepuisNom(f.name) }));
  }

  function reinitialiser() {
    setChamps(valeursInitiales(o));
    setFichier(null);
    setErreurs({});
    setGeneral("");
    setProgres(0);
    setReponse(null);
  }

  async function soumettre(evenement: FormEvent<HTMLFormElement>) {
    evenement.preventDefault();
    const locales: Record<string, string> = {};
    if (!fichier) locales.fichier = erreurs.fichier ?? "Choisissez le fichier à déposer.";
    if (!champs.titre.trim()) locales.titre = "Le titre est obligatoire.";
    if (!champs.niveau_confidentialite) locales.niveau_confidentialite = "Choisissez un niveau.";
    if (!champs.service) locales.service = "Choisissez le service.";
    if (Object.keys(locales).length > 0) {
      setErreurs(locales);
      setGeneral("Le formulaire contient des erreurs : vérifiez les champs signalés.");
      const premier = ["fichier", "titre", "niveau_confidentialite", "service"].find(
        (id) => locales[id],
      );
      window.setTimeout(() => document.getElementById(premier ?? "titre")?.focus(), 0);
      return;
    }

    const formulaire = new FormData();
    formulaire.append("fichier", fichier as File);
    formulaire.append("titre", champs.titre.trim());
    formulaire.append("niveau_confidentialite", champs.niveau_confidentialite);
    formulaire.append("service", champs.service);
    for (const cle of OPTIONNELS) {
      const valeur = champs[cle].trim();
      if (valeur) formulaire.append(cle, valeur);
    }
    if (champs.est_juridique) formulaire.append("est_juridique", "true");

    setEnvoi(true);
    setProgres(0);
    setErreurs({});
    setGeneral("");
    try {
      setReponse(await envoyerFichier<DepotReponse>("/api/documents/", formulaire, setProgres));
    } catch (erreur) {
      if (erreur instanceof ErreurEnvoi) {
        setGeneral(erreur.message);
        setErreurs(erreur.champs);
        const premier = Object.keys(erreur.champs)[0];
        if (premier) window.setTimeout(() => document.getElementById(premier)?.focus(), 0);
      } else {
        setGeneral("Le dépôt a échoué. Réessayez dans un instant.");
      }
    } finally {
      setEnvoi(false);
    }
  }

  if (reponse) return <Succes reponse={reponse} onAutre={reinitialiser} />;

  const dossiersService = (listeDossiers.donnees ?? []).filter(
    (d) => d.etat === "ACTIF" && d.service_code === champs.service,
  );

  const categoriesRacines = o.categories.filter((c) => !c.parent);
  return (
    <form onSubmit={soumettre} noValidate className="formulaire-depot">
      {general && (
        <p className="erreur" role="alert">
          {general}
        </p>
      )}

      <fieldset>
        <legend>1. Le fichier</legend>
        <ZoneFichier
          id="fichier"
          etiquette="Déposez votre document ici"
          fichier={fichier}
          extensions={o.extensions}
          tailleMax={o.taille_max_octets}
          erreur={erreurs.fichier}
          onChoisir={choisir}
        />
      </fieldset>

      <fieldset>
        <legend>2. Description du document</legend>
        <div className="grille-formulaire">
          <Champ id="titre" libelle="Titre" requis erreur={erreurs.titre} large>
            <input id="titre" name="titre" maxLength={500} value={champs.titre} onChange={maj("titre")} aria-required="true" {...attrs("titre")} />
          </Champ>
          <Champ id="categorie" libelle="Type de document" erreur={erreurs.categorie}>
            <select id="categorie" name="categorie" value={champs.categorie} onChange={maj("categorie")} {...attrs("categorie")}>
              <option value="">Aucune</option>
              {categoriesRacines.map((racine) => {
                const enfants = o.categories.filter((c) => c.parent === racine.code);
                if (enfants.length === 0) {
                  return (
                    <option key={racine.code} value={racine.code}>
                      {racine.libelle}
                    </option>
                  );
                }
                return (
                  <optgroup key={racine.code} label={racine.libelle}>
                    <option value={racine.code}>{racine.libelle} (général)</option>
                    {enfants.map((c) => (
                      <option key={c.code} value={c.code}>
                        {c.libelle}
                      </option>
                    ))}
                  </optgroup>
                );
              })}
            </select>
          </Champ>
          <Champ id="description" libelle="Description" erreur={erreurs.description} large>
            <textarea id="description" name="description" rows={3} value={champs.description} onChange={maj("description")} {...attrs("description")} />
          </Champ>
        </div>
      </fieldset>

      <fieldset>
        <legend>3. Accès et rattachement</legend>
        <div className="grille-formulaire">
          <Champ
            id="niveau_confidentialite"
            libelle="Niveau de confidentialité"
            requis
            erreur={erreurs.niveau_confidentialite}
            aide="Détermine qui peut consulter et télécharger le document."
          >
            <select id="niveau_confidentialite" name="niveau_confidentialite" value={champs.niveau_confidentialite} onChange={maj("niveau_confidentialite")} aria-required="true" {...attrs("niveau_confidentialite")}>
              <option value="">Choisir…</option>
              {o.niveaux.map((n) => (
                <option key={n.code} value={n.code}>
                  {n.libelle}
                </option>
              ))}
            </select>
          </Champ>
          <Champ id="service" libelle="Service" requis erreur={erreurs.service}>
            <select id="service" name="service" value={champs.service} onChange={maj("service")} aria-required="true" {...attrs("service")}>
              <option value="">Choisir…</option>
              {o.services.map((s) => (
                <option key={s.code} value={s.code}>
                  {s.libelle}
                </option>
              ))}
            </select>
          </Champ>
          <Champ
            id="dossier"
            libelle="Dossier (facultatif)"
            erreur={erreurs.dossier}
            aide={
              listeDossiers.erreur
                ? "Impossible de charger la liste des dossiers accessibles."
                : "Choisissez un dossier actif du service sélectionné, ou laissez ce champ vide."
            }
          >
            <select
              id="dossier"
              name="dossier"
              value={champs.dossier}
              onChange={maj("dossier")}
              disabled={listeDossiers.chargement || !champs.service}
              {...attrs("dossier")}
            >
              <option value="">
                {listeDossiers.chargement ? "Chargement des dossiers…" : "Aucun dossier"}
              </option>
              {dossiersService.map((d) => (
                <option key={d.public_id} value={d.public_id}>
                  {d.parent_nom ? `${d.parent_nom} / ` : ""}{d.nom}
                </option>
              ))}
            </select>
          </Champ>
          <Champ id="langue" libelle="Langue" erreur={erreurs.langue}>
            <select id="langue" name="langue" value={champs.langue} onChange={maj("langue")} {...attrs("langue")}>
              <option value="">Non précisée</option>
              {o.langues.map((l) => (
                <option key={l.code} value={l.code}>
                  {l.libelle}
                </option>
              ))}
            </select>
          </Champ>
        </div>
      </fieldset>

      <fieldset>
        <legend>4. Références (facultatif)</legend>
        <div className="grille-formulaire">
          <Champ id="reference" libelle="Référence" erreur={erreurs.reference}>
            <input id="reference" name="reference" maxLength={255} value={champs.reference} onChange={maj("reference")} {...attrs("reference")} />
          </Champ>
          <Champ id="date_document" libelle="Date du document" erreur={erreurs.date_document}>
            <input id="date_document" name="date_document" type="date" value={champs.date_document} onChange={maj("date_document")} {...attrs("date_document")} />
          </Champ>
          <Champ id="auteur" libelle="Auteur" erreur={erreurs.auteur}>
            <input id="auteur" name="auteur" maxLength={255} value={champs.auteur} onChange={maj("auteur")} {...attrs("auteur")} />
          </Champ>
          <Champ id="source" libelle="Source" erreur={erreurs.source}>
            <input id="source" name="source" maxLength={500} value={champs.source} onChange={maj("source")} {...attrs("source")} />
          </Champ>
        </div>
        {o.peut_deposer_juridique && (
          <label className="case">
            <input
              type="checkbox"
              checked={champs.est_juridique}
              onChange={(e) => {
                const coche = e.target.checked;
                setChamps((c) => ({ ...c, est_juridique: coche }));
              }}
            />
            <span>
              Ce document est un texte juridique
              <span className="aide-champ">
                Il suivra le circuit de validation du Service juridique avant toute publication.
              </span>
            </span>
          </label>
        )}
      </fieldset>

      {envoi && <BarreEnvoi part={progres} />}

      <div className="actions-formulaire">
        <button type="submit" disabled={envoi}>
          {envoi && <span className="chargeur" aria-hidden="true" />}
          {envoi ? "Dépôt en cours…" : "Déposer le document"}
        </button>
        <Link to="/interne/documents">Annuler</Link>
      </div>
    </form>
  );
}

export default function DepotPage() {
  useTitre("Déposer un document");
  const { donnees, erreur, chargement } = useDonnees((s) => apiDocuments.options(s), "options-depot");

  return (
    <>
      <div className="page-interne-entete">
        <h2>Déposer un document</h2>
      </div>
      {chargement && <ChargementCartes n={2} liste />}
      {erreur && <Erreur texte={erreur} />}
      {donnees && !donnees.peut_deposer && (
        <p className="avertissement" role="note">
          Votre profil ne permet pas de déposer des documents.
        </p>
      )}
      {donnees && donnees.peut_deposer && donnees.services.length === 0 && (
        <p className="erreur" role="alert">
          Aucun service n'est rattaché à votre compte : contactez l'administrateur applicatif.
        </p>
      )}
      {donnees && donnees.peut_deposer && donnees.services.length > 0 && <FormulaireDepot o={donnees} />}
    </>
  );
}