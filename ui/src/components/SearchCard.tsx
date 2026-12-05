import { criteriaChips } from "../format";
import { searchHref } from "../router";
import type { Search } from "../types";

const COUNT_LABELS = [
  ["new", "Nowe"],
  ["accepted", "Zaakceptowane"],
  ["rejected", "Odrzucone"],
] as const;

function ArrowIcon() {
  return (
    <svg
      width="16"
      height="16"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2.2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M5 12h14M13 6l6 6-6 6" />
    </svg>
  );
}

export default function SearchCard({ search }: { search: Search }) {
  const { criteria, counts } = search;
  const chips = criteriaChips(criteria);

  return (
    <article className="search-card card-surface">
      {search.imageUrl && (
        <img className="search-card-image" src={search.imageUrl} alt="" loading="lazy" />
      )}
      <div className="search-card-top">
        <h3>{search.title}</h3>
        <span className="badge badge-active">
          <span className="sync-dot" />
          Aktywne
        </span>
      </div>
      <div className="chips">
        {chips.map((chip) => (
          <span key={chip} className="chip">
            {chip}
          </span>
        ))}
      </div>
      <div className="counts">
        {COUNT_LABELS.map(([status, label]) => (
          <div
            key={status}
            className={status === "new" && counts.new > 0 ? "count highlight" : "count"}
          >
            <span className="count-num">{counts[status]}</span>
            <span className="count-label">{label}</span>
          </div>
        ))}
      </div>
      <a className="open-search" href={searchHref(search.id)}>
        Otwórz ogłoszenia
        <ArrowIcon />
      </a>
    </article>
  );
}
