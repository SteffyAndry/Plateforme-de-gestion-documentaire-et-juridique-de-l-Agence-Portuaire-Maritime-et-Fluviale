import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Reveal } from "../../anim";
import { useDonnees, useTitre } from "../../api";
import { apiN, EVENEMENT_NOTIFICATIONS } from "../../apiNotifications";
import { ChargementCartes, Erreur } from "../../composants";
import PaginationNumerotee from "../../PaginationNumerotee";
import { ilYa } from "../../temps";

const TAILLE_PAGE = 20;
const CLASSES_TYPE: Record<string, string> = {
  DOCUMENT_A_VALIDER: "attention",
  DOCUMENT_REJETE: "alerte",
  DOCUMENT_PUBLIE: "ok",
  DOCUMENT_RETIRE: "alerte",
  DOCUMENT_SUPPRIME: "alerte",
};

export default function NotificationsPage() {
  useTitre("Notifications");
  const [params, setParams] = useSearchParams();
  const page = Math.max(1, Number(params.get("page")) || 1);
  const nonLues = params.get("filtre") === "non-lues";
  const [revision, setRevision] = useState(0);
  const [message, setMessage] = useState("");
  const liste = useDonnees(
    (s) => apiN.liste({ taille: TAILLE_PAGE, page, nonLues }, s),
    `notifs-${page}-${nonLues}-${revision}`,
  );

  // Une lecture faite depuis la cloche rafraîchit cette page.
  useEffect(() => {
    const surEvenement = () => setRevision((n) => n + 1);
    window.addEventListener(EVENEMENT_NOTIFICATIONS, surEvenement);
    return () => window.removeEventListener(EVENEMENT_NOTIFICATIONS, surEvenement);
  }, []);

  function filtrer(valeur: "toutes" | "non-lues") {
    const suivant = new URLSearchParams();
    if (valeur === "non-lues") suivant.set("filtre", "non-lues");
    setParams(suivant);
  }

  function allerA(numero: number) {
    const suivant = new URLSearchParams(params);
    if (numero > 1) suivant.set("page", String(numero));
    else suivant.delete("page");
    setParams(suivant);
    window.scrollTo({ top: 0 });
  }

  async function lire(id: number) {
    setMessage("");
    try {
      await apiN.lire(id);
    } catch (e) {
      setMessage(e instanceof Error ? e.message : "Action impossible.");
    }
  }

  async function toutLire() {
    setMessage("");
    try {
      const reponse = await apiN.toutLire();
      setMessage(
        reponse.marquees > 0
          ? `${reponse.marquees} notification${reponse.marquees > 1 ? "s" : ""} marquée${reponse.marquees > 1 ? "s" : ""} comme lue${reponse.marquees > 1 ? "s" : ""}.`
          : "Tout est déjà lu.",
      );
    } catch (e) {
      setMessage(e instanceof Error ? e.message : "Action impossible.");
    }
  }

  const total = liste.donnees?.count ?? 0;
  const pages = Math.max(1, Math.ceil(total / TAILLE_PAGE));
  return (
    <>
      <div className="entete-page">
        <h2>Notifications</h2>
        <button type="button" className="bouton bouton-secondaire" onClick={() => void toutLire()}>
          Tout marquer comme lu
        </button>
      </div>
      <p className="compte-resultats">Les avis liés au circuit de validation des textes juridiques.</p>

      <div className="onglets" role="group" aria-label="Filtre">
        <button
          type="button"
          className={`onglet ${nonLues ? "" : "actif"}`}
          aria-pressed={!nonLues}
          onClick={() => filtrer("toutes")}
        >
          Toutes
        </button>
        <button
          type="button"
          className={`onglet ${nonLues ? "actif" : ""}`}
          aria-pressed={nonLues}
          onClick={() => filtrer("non-lues")}
        >
          Non lues
        </button>
      </div>

      {message && (
        <p className="succes-ligne" role="status">
          {message}
        </p>
      )}
      {liste.chargement && <ChargementCartes n={3} liste />}
      {liste.erreur && <Erreur texte={liste.erreur} />}
      {liste.donnees && total === 0 && (
        <p className="vide">{nonLues ? "Aucune notification non lue." : "Aucune notification pour le moment."}</p>
      )}
      {liste.donnees && total > 0 && (
        <ol className="resultats">
          {liste.donnees.results.map((n, i) => (
            <li key={n.id}>
              <Reveal delai={Math.min(i, 6) * 50}>
                <article className={`carte notif-carte ${n.lue ? "" : "non-lue"}`}>
                  <p className="meta">
                    <span className={`badge badge-${CLASSES_TYPE[n.type] ?? "neutre"}`}>{n.type_libelle}</span>
                    <span>{ilYa(n.created_at)}</span>
                    {!n.lue && <span className="badge badge-info">Non lue</span>}
                  </p>
                  <p>{n.message}</p>
                  <div className="actions actions-gauche">
                    {n.lien && (
                      <Link className="bouton" to={n.lien} onClick={() => void lire(n.id)}>
                        Ouvrir le document
                      </Link>
                    )}
                    {!n.lue && (
                      <button type="button" className="bouton bouton-secondaire" onClick={() => void lire(n.id)}>
                        Marquer comme lue
                      </button>
                    )}
                  </div>
                </article>
              </Reveal>
            </li>
          ))}
        </ol>
      )}
      {liste.donnees && <PaginationNumerotee page={page} pages={pages} onAller={allerA} />}
    </>
  );
}