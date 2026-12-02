interface Props {
  /** Page courante (à partir de 1). */
  page: number;
  /** Nombre total de pages. */
  pages: number;
  /** Appelée avec le numéro de la page demandée. */
  onAller: (numero: number) => void;
  /** Nom accessible de la navigation. */
  libelle?: string;
}

/** Numéros affichés : 1 … 4 5 6 … 12 (les « … » sont représentés par null). */
function numeros(page: number, pages: number): (number | null)[] {
  if (pages <= 7) return Array.from({ length: pages }, (_, i) => i + 1);
  const liste: (number | null)[] = [1];
  const debut = Math.max(2, page - 1);
  const fin = Math.min(pages - 1, page + 1);
  if (debut > 2) liste.push(null);
  for (let n = debut; n <= fin; n++) liste.push(n);
  if (fin < pages - 1) liste.push(null);
  liste.push(pages);
  return liste;
}

/**
 * Pagination numérotée : « « 1 2 3 … 12 » ».
 * Ne s'affiche que s'il y a plus d'une page.
 */
export default function PaginationNumerotee({ page, pages, onAller, libelle = "Pagination" }: Props) {
  if (pages <= 1) return null;

  return (
    <nav aria-label={libelle} className="pagination-num">
      <ul>
        {page > 1 && (
          <li>
            <button type="button" className="pagination-fleche" aria-label="Page précédente" onClick={() => onAller(page - 1)}>
              <span aria-hidden="true">«</span>
            </button>
          </li>
        )}
        {numeros(page, pages).map((n, i) =>
          n === null ? (
            <li key={`points-${i}`} className="pagination-points" aria-hidden="true">
              …
            </li>
          ) : (
            <li key={n}>
              <button
                type="button"
                aria-label={`Page ${n}`}
                aria-current={n === page ? "page" : undefined}
                onClick={() => (n === page ? undefined : onAller(n))}
              >
                {n}
              </button>
            </li>
          ),
        )}
        {page < pages && (
          <li>
            <button type="button" className="pagination-fleche" aria-label="Page suivante" onClick={() => onAller(page + 1)}>
              <span aria-hidden="true">»</span>
            </button>
          </li>
        )}
      </ul>
      <p className="sr-seul" role="status">
        Page {page} sur {pages}
      </p>
    </nav>
  );
}
