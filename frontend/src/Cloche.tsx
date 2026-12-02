import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { mouvementReduit } from "./anim";
import { apiN, EVENEMENT_NOTIFICATIONS } from "./apiNotifications";
import { useAuth } from "./auth";
import { ilYa } from "./temps";
import type { Notif } from "./typesNotifications";

const INTERVALLE_MS = 30000;

export default function Cloche() {
  const { utilisateur } = useAuth();
  const navigate = useNavigate();
  const [nombre, setNombre] = useState(0);
  const [ouvert, setOuvert] = useState(false);
  const [liste, setListe] = useState<Notif[] | null>(null);
  const [erreur, setErreur] = useState("");
  const [sonne, setSonne] = useState(false);
  const precedent = useRef<number | null>(null);
  const zone = useRef<HTMLDivElement>(null);
  const bouton = useRef<HTMLButtonElement>(null);

  const actualiser = useCallback(async () => {
    try {
      const { non_lues } = await apiN.compteur();
      if (precedent.current !== null && non_lues > precedent.current && !mouvementReduit()) {
        setSonne(true);
      }
      precedent.current = non_lues;
      setNombre(non_lues);
    } catch {
      // Silencieux : la cloche réessaie au prochain passage.
    }
  }, []);

  const charger = useCallback(async () => {
    try {
      const page = await apiN.liste({ taille: 8 });
      setListe(page.results);
      setErreur("");
    } catch (e) {
      setErreur(e instanceof Error ? e.message : "Notifications indisponibles.");
    }
  }, []);

  // Interrogation régulière du compteur tant qu'un utilisateur est connecté.
  useEffect(() => {
    if (!utilisateur) {
      precedent.current = null;
      setNombre(0);
      setListe(null);
      setOuvert(false);
      return;
    }
    void actualiser();
    const minuteur = window.setInterval(() => void actualiser(), INTERVALLE_MS);
    const auRetour = () => {
      if (document.visibilityState === "visible") void actualiser();
    };
    document.addEventListener("visibilitychange", auRetour);
    return () => {
      window.clearInterval(minuteur);
      document.removeEventListener("visibilitychange", auRetour);
    };
  }, [utilisateur, actualiser]);

  // Une lecture faite ailleurs (page des notifications) met la cloche à jour.
  useEffect(() => {
    if (!utilisateur) return;
    const surEvenement = () => {
      void actualiser();
      if (ouvert) void charger();
    };
    window.addEventListener(EVENEMENT_NOTIFICATIONS, surEvenement);
    return () => window.removeEventListener(EVENEMENT_NOTIFICATIONS, surEvenement);
  }, [utilisateur, ouvert, actualiser, charger]);

  // Fermeture : clic à l'extérieur ou touche Échap.
  useEffect(() => {
    if (!ouvert) return;
    const dehors = (e: MouseEvent) => {
      if (zone.current && !zone.current.contains(e.target as Node)) setOuvert(false);
    };
    const echap = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setOuvert(false);
        bouton.current?.focus();
      }
    };
    document.addEventListener("mousedown", dehors);
    document.addEventListener("keydown", echap);
    return () => {
      document.removeEventListener("mousedown", dehors);
      document.removeEventListener("keydown", echap);
    };
  }, [ouvert]);

  function basculer() {
    const suivant = !ouvert;
    setOuvert(suivant);
    if (suivant) void charger();
  }

  async function ouvrir(n: Notif) {
    if (!n.lue) {
      try {
        const reponse = await apiN.lire(n.id);
        precedent.current = reponse.non_lues;
        setNombre(reponse.non_lues);
        setListe((l) => l?.map((x) => (x.id === n.id ? { ...x, lue: true } : x)) ?? null);
      } catch {
        // La navigation continue même si le marquage échoue.
      }
    }
    setOuvert(false);
    if (n.lien) navigate(n.lien);
  }

  async function toutLire() {
    try {
      const reponse = await apiN.toutLire();
      precedent.current = reponse.non_lues;
      setNombre(reponse.non_lues);
      setListe((l) => l?.map((x) => ({ ...x, lue: true })) ?? null);
    } catch (e) {
      setErreur(e instanceof Error ? e.message : "Action impossible.");
    }
  }

  if (!utilisateur) return null;

  const etiquette =
    nombre > 0 ? `Notifications : ${nombre} non lue${nombre > 1 ? "s" : ""}` : "Notifications";
  return (
    <div className="cloche-zone" ref={zone}>
      <button
        ref={bouton}
        type="button"
        className="cloche"
        aria-expanded={ouvert}
        aria-controls="panneau-notifications"
        aria-label={etiquette}
        onClick={basculer}
      >
        <svg
          viewBox="0 0 24 24"
          width="22"
          height="22"
          aria-hidden="true"
          className={sonne ? "sonne" : ""}
          onAnimationEnd={() => setSonne(false)}
        >
          <path
            d="M6 9a6 6 0 0 1 12 0c0 5 2 6.5 2 6.5H4S6 14 6 9z M10 19a2 2 0 0 0 4 0"
            fill="none"
            stroke="currentColor"
            strokeWidth="1.8"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
        {nombre > 0 && (
          <span className="cloche-badge" key={nombre} aria-hidden="true">
            {nombre > 99 ? "99+" : nombre}
          </span>
        )}
      </button>

      {ouvert && (
        <div id="panneau-notifications" className="cloche-panneau" role="region" aria-label="Notifications">
          <div className="cloche-entete">
            <strong>Notifications</strong>
            {nombre > 0 && (
              <button type="button" className="lien" onClick={() => void toutLire()}>
                Tout marquer comme lu
              </button>
            )}
          </div>
          {erreur && (
            <p className="erreur" role="alert">
              {erreur}
            </p>
          )}
          {!erreur && liste === null && <p className="vide-petit cloche-vide">Chargement…</p>}
          {liste !== null && liste.length === 0 && <p className="vide-petit cloche-vide">Aucune notification.</p>}
          {liste !== null && liste.length > 0 && (
            <ul className="notif-liste">
              {liste.map((n) => (
                <li key={n.id}>
                  <button
                    type="button"
                    className={`notif-item ${n.lue ? "" : "non-lue"}`}
                    onClick={() => void ouvrir(n)}
                  >
                    <span className="notif-point" aria-hidden="true" />
                    <span className="notif-texte">
                      <span className="notif-type">
                        {n.type_libelle}
                        {!n.lue && <span className="sr-seul"> (non lue)</span>}
                      </span>
                      <span className="notif-message">{n.message}</span>
                      <span className="date-ligne">{ilYa(n.created_at)}</span>
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
          <div className="cloche-pied">
            <Link to="/interne/notifications" onClick={() => setOuvert(false)}>
              Voir toutes les notifications
            </Link>
          </div>
        </div>
      )}
      <span className="sr-seul" role="status">
        {nombre > 0 ? `${nombre} notification${nombre > 1 ? "s" : ""} non lue${nombre > 1 ? "s" : ""}` : ""}
      </span>
    </div>
  );
}