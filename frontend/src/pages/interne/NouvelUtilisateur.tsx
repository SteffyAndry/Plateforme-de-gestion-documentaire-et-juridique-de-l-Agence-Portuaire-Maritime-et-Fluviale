import { FormEvent, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useDonnees, useTitre } from "../../api";
import { apiU, ErreurFormulaire } from "../../apiUtilisateurs";
import { ChargementCartes, Erreur } from "../../composants";
import { Champ, propsChamp } from "../../composantsFormulaire";
import type { ReponseLien } from "../../typesUtilisateurs";

interface Valeurs {
  username: string;
  first_name: string;
  last_name: string;
  email: string;
  matricule: string;
  service: string;
  date_expiration: string;
}

const VIDE: Valeurs = {
  username: "",
  first_name: "",
  last_name: "",
  email: "",
  matricule: "",
  service: "",
  date_expiration: "",
};

export default function NouvelUtilisateur() {
  useTitre("Nouvel utilisateur");
  const options = useDonnees((s) => apiU.options(s), "u-options");
  const [valeurs, setValeurs] = useState<Valeurs>(VIDE);
  const [rolesChoisis, setRolesChoisis] = useState<string[]>([]);
  const [erreurs, setErreurs] = useState<Record<string, string>>({});
  const [generale, setGenerale] = useState("");
  const [envoi, setEnvoi] = useState(false);
  const [reussite, setReussite] = useState<ReponseLien | null>(null);
  const [photo, setPhoto] = useState<File | null>(null);
  const [erreurPhoto, setErreurPhoto] = useState("");
  const [messagePhoto, setMessagePhoto] = useState("");
  const apercuPhoto = useMemo(() => photo ? URL.createObjectURL(photo) : null, [photo]);
  useEffect(() => () => { if (apercuPhoto) URL.revokeObjectURL(apercuPhoto); }, [apercuPhoto]);

  function maj<K extends keyof Valeurs>(cle: K, valeur: string) {
    setValeurs((v) => ({ ...v, [cle]: valeur }));
  }

  function basculerRole(code: string) {
    setRolesChoisis((r) => (r.includes(code) ? r.filter((x) => x !== code) : [...r, code]));
  }

  function choisirPhoto(fichier: File | null) {
    setErreurPhoto("");
    setMessagePhoto("");

    if (!fichier) {
      setPhoto(null);
      return;
    }

    if (!["image/jpeg", "image/png"].includes(fichier.type)) {
      setPhoto(null);
      setErreurPhoto("Choisissez une image JPEG ou PNG.");
      return;
    }

    if (fichier.size > 5 * 1024 * 1024) {
      setPhoto(null);
      setErreurPhoto("La photo ne doit pas dépasser 5 Mo.");
      return;
    }

    setPhoto(fichier);
  }

  async function soumettre(evenement: FormEvent<HTMLFormElement>) {
    evenement.preventDefault();
    const locales: Record<string, string> = {};
    if (!valeurs.username.trim()) locales.username = "L'identifiant est obligatoire.";
    if (!valeurs.email.trim()) locales.email = "L'adresse e-mail est obligatoire.";
    if (Object.keys(locales).length > 0) {
      setErreurs(locales);
      setGenerale("Le formulaire contient des erreurs : corrigez les champs signalés.");
      return;
    }
    setEnvoi(true);
    setErreurs({});
    setGenerale("");
    setErreurPhoto("");
    setMessagePhoto("");
    try {
      const reponse = await apiU.creer({
        username: valeurs.username.trim(),
        first_name: valeurs.first_name.trim(),
        last_name: valeurs.last_name.trim(),
        email: valeurs.email.trim(),
        matricule: valeurs.matricule.trim(),
        service: valeurs.service || null,
        date_expiration: valeurs.date_expiration || null,
        roles: rolesChoisis,
      });
      setReussite(reponse);

      if (photo) {
        try {
          const resultatPhoto = await apiU.photo(reponse.utilisateur.id, photo);
          setReussite({
            ...reponse,
            utilisateur: {
              ...reponse.utilisateur,
              photo_url: resultatPhoto.photo_url,
            },
          });
          setMessagePhoto("La photo de profil a également été ajoutée.");
        } catch (erreurPhotoEnvoi) {
          setMessagePhoto(
            "Le compte est créé, mais la photo n'a pas pu être envoyée. Vous pourrez réessayer ultérieurement.",
          );
        }
      }
    } catch (e) {
      if (e instanceof ErreurFormulaire) {
        setErreurs(e.champs());
        setGenerale(e.message);
      } else {
        setGenerale("La création a échoué.");
      }
    } finally {
      setEnvoi(false);
    }
  }

  if (options.chargement) return <ChargementCartes n={2} liste />;
  if (options.erreur || !options.donnees) return <Erreur texte={options.erreur ?? "Formulaire indisponible."} />;

  if (reussite) {
    const u = reussite.utilisateur;
    return (
      <section className="succes" aria-live="polite">
        <svg className="succes-icone" viewBox="0 0 52 52" aria-hidden="true">
          <circle cx="26" cy="26" r="24" />
          <path d="M15 27l8 8 14-16" />
        </svg>
        <h2>Compte créé</h2>
        {messagePhoto && <p className="succes-ligne" role="status">{messagePhoto}</p>}
        <p>
          Le compte de <strong>{u.nom || u.username}</strong> est créé, sans mot de passe. Un e-mail contenant un lien à
          usage unique a été envoyé à <strong>{u.email}</strong> : l'agent y définira lui-même son mot de passe.
        </p>
        {reussite.lien_definition && (
          <div className="panneau-dev">
            <p>
              <strong>Mode développement.</strong> Lien de définition du mot de passe (aussi affiché dans le terminal du
              serveur) :
            </p>
            <p className="empreinte">{reussite.lien_definition}</p>
          </div>
        )}
        <div className="actions">
          <Link className="bouton" to={`/interne/utilisateurs/${u.id}`}>
            Ouvrir la fiche
          </Link>
          <button
            type="button"
            className="bouton bouton-secondaire"
            onClick={() => {
              setReussite(null);
              setValeurs(VIDE);
              setRolesChoisis([]);
              setPhoto(null);
              setErreurPhoto("");
              setMessagePhoto("");
            }}
          >
            Créer un autre compte
          </button>
        </div>
      </section>
    );
  }

  return (
    <>
      <div className="entete-page">
        <h2>Nouvel utilisateur</h2>
        <Link className="bouton bouton-secondaire" to="/interne/utilisateurs">
          ← Retour aux utilisateurs
        </Link>
      </div>
      <p className="compte-resultats">
        Vous ne choisissez pas de mot de passe : l'agent le définira lui-même grâce à un lien envoyé par e-mail.
      </p>
      <form onSubmit={soumettre} className="formulaire-depot" noValidate>
        {generale && (
          <p className="erreur" role="alert">
            {generale}
          </p>
        )}
        <div className="grille-depot">
          <Champ id="username" label="Identifiant de connexion" obligatoire erreur={erreurs.username} aide="Non modifiable ensuite.">
            <input id="username" maxLength={150} autoComplete="off" value={valeurs.username} onChange={(e) => maj("username", e.target.value)} {...propsChamp("username", erreurs)} />
          </Champ>
          <Champ id="email" label="Adresse e-mail institutionnelle" obligatoire erreur={erreurs.email}>
            <input id="email" type="email" maxLength={254} autoComplete="off" value={valeurs.email} onChange={(e) => maj("email", e.target.value)} {...propsChamp("email", erreurs)} />
          </Champ>
          <Champ id="first_name" label="Prénom" erreur={erreurs.first_name}>
            <input id="first_name" maxLength={150} value={valeurs.first_name} onChange={(e) => maj("first_name", e.target.value)} {...propsChamp("first_name", erreurs)} />
          </Champ>
          <Champ id="last_name" label="Nom" erreur={erreurs.last_name}>
            <input id="last_name" maxLength={150} value={valeurs.last_name} onChange={(e) => maj("last_name", e.target.value)} {...propsChamp("last_name", erreurs)} />
          </Champ>
          <Champ id="matricule" label="Matricule" erreur={erreurs.matricule}>
            <input id="matricule" maxLength={50} value={valeurs.matricule} onChange={(e) => maj("matricule", e.target.value)} {...propsChamp("matricule", erreurs)} />
          </Champ>
          <Champ id="service" label="Service" erreur={erreurs.service}>
            <select id="service" value={valeurs.service} onChange={(e) => maj("service", e.target.value)} {...propsChamp("service", erreurs)}>
              <option value="">Aucun service</option>
              {options.donnees.services.map((s) => (
                <option key={s.code} value={s.code}>
                  {s.libelle}
                </option>
              ))}
            </select>
          </Champ>
          <Champ id="date_expiration" label="Expiration du compte" erreur={erreurs.date_expiration} aide="Facultatif : le compte cesse de fonctionner à la fin de ce jour.">
            <input id="date_expiration" type="date" value={valeurs.date_expiration} onChange={(e) => maj("date_expiration", e.target.value)} {...propsChamp("date_expiration", erreurs)} />
          </Champ>
        </div>

        <div className="photo-choix">
          <label htmlFor="photo-nouvel-utilisateur">Photo de profil (facultative)</label>
          <div className="photo-choix-contenu">
            {apercuPhoto ? (
              <img className="photo-profil-apercu" src={apercuPhoto} alt="Aperçu de la photo choisie" />
            ) : (
              <div className="photo-profil-placeholder" aria-hidden="true">+</div>
            )}
            <div>
              <input
                id="photo-nouvel-utilisateur"
                type="file"
                accept="image/jpeg,image/png"
                onChange={(e) => choisirPhoto(e.currentTarget.files?.[0] ?? null)}
              />
              <p className="champ-aide">JPEG ou PNG, 5 Mo maximum. Vous pouvez laisser ce champ vide.</p>
              {erreurPhoto && <p className="erreur" role="alert">{erreurPhoto}</p>}
              {photo && <p className="champ-aide">Fichier sélectionné : {photo.name}</p>}
            </div>
          </div>
        </div>

        <fieldset className="cases-roles">
          <legend>Rôles</legend>
          {options.donnees.roles.map((r) => (
            <label key={r.code} className="case-role">
              <input type="checkbox" checked={rolesChoisis.includes(r.code)} onChange={() => basculerRole(r.code)} />
              <span>{r.libelle}</span>
            </label>
          ))}
          {erreurs.roles && (
            <p className="champ-erreur" role="alert">
              {erreurs.roles}
            </p>
          )}
          <p className="champ-aide">
            Principe du moindre privilège : n'attribuez que les rôles nécessaires. Les rôles juridiques engagent la
            validité et la publication des textes.
          </p>
        </fieldset>

        <div className="actions actions-gauche">
          <button type="submit" disabled={envoi}>
            {envoi && <span className="chargeur" aria-hidden="true" />}
            {envoi ? "Création…" : "Créer le compte"}
          </button>
        </div>
      </form>
    </>
  );
}