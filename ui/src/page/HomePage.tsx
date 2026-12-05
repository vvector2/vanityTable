import { useCallback, useEffect, useState } from "react";
import { isCancel } from "axios";
import { errorMessage } from "../api/client";
import { fetchSearches } from "../api/searches";
import type { Search } from "../types";
import AiSearchPrompt from "../components/AiSearchPrompt";
import Header from "../components/Header";
import SearchCard from "../components/SearchCard";

function SearchList({ reloadKey, reload }: { reloadKey: number; reload: () => void }) {
  const [searches, setSearches] = useState<Search[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    setSearches(null);
    setLoadError(null);

    fetchSearches(controller.signal)
      .then(setSearches)
      .catch((error: unknown) => {
        if (!isCancel(error)) setLoadError(errorMessage(error));
      });

    return () => controller.abort();
  }, [reloadKey]);

  if (loadError) {
    return (
      <div className="empty-state card-surface load-error" role="alert">
        <p>Nie udało się wczytać wyszukiwań. {loadError}</p>
        <button type="button" className="btn-pager btn-retry" onClick={reload}>
          Spróbuj ponownie
        </button>
      </div>
    );
  }
  if (!searches) {
    return (
      <p className="empty-state" aria-busy="true">
        Wczytywanie wyszukiwań…
      </p>
    );
  }
  if (searches.length === 0) {
    return <p className="empty-state card-surface">Nie masz jeszcze żadnych wyszukiwań.</p>;
  }
  return (
    <div className="search-cards">
      {searches.map((search) => (
        <SearchCard key={search.id} search={search} />
      ))}
    </div>
  );
}

export default function HomePage() {
  const [reloadKey, setReloadKey] = useState(0);
  const reload = useCallback(() => setReloadKey((key) => key + 1), []);

  return (
    <div className="app">
      <Header />
      <main className="home-main">
        <AiSearchPrompt onCreated={reload} />
        <h2 className="section-title">Moje wyszukiwania</h2>
        <SearchList reloadKey={reloadKey} reload={reload} />
      </main>
    </div>
  );
}
