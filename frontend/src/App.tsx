import { useCallback, useEffect, useState } from "react";
import { MessageSquare, Pill } from "lucide-react";
import { ChatDrawer } from "./components/ChatDrawer";
import { DrugDetailPage } from "./pages/DrugDetailPage";
import { SearchPage } from "./pages/SearchPage";
import {
  DEFAULT_SEARCH_PARAMS,
  parseLocation,
  syncBrowserHistory,
  type AppRoute,
  type CatalogRouteParams,
  type HistoryNavState,
} from "./utils/router";

export function App() {
  const [route, setRoute] = useState<AppRoute>(() =>
    parseLocation(window.location.pathname, window.location.search)
  );
  const [isChatOpen, setIsChatOpen] = useState(false);

  useEffect(() => {
    const handlePopState = () => {
      setRoute(parseLocation(window.location.pathname, window.location.search));
    };
    window.addEventListener("popstate", handlePopState);
    return () => window.removeEventListener("popstate", handlePopState);
  }, []);

  const navigate = useCallback(
    (
      nextRoute: AppRoute,
      options?: { replace?: boolean; fromCatalog?: boolean; scrollTop?: boolean }
    ) => {
      syncBrowserHistory(nextRoute, {
        replace: options?.replace,
        state: {
          fromApp: true,
          fromCatalog: Boolean(options?.fromCatalog),
        },
      });
      setRoute(nextRoute);
      if (options?.scrollTop) {
        window.scrollTo({ top: 0, behavior: "auto" });
      }
    },
    []
  );

  const handleSelectDrug = useCallback(
    (drugId: string) => {
      navigate(
        { kind: "drug", drugId },
        { fromCatalog: route.kind === "search", scrollTop: true }
      );
    },
    [navigate, route.kind]
  );

  const handleBackToCatalog = useCallback(() => {
    const histState = window.history.state as HistoryNavState | null;
    if (histState?.fromApp && histState?.fromCatalog) {
      window.history.back();
      return;
    }
    navigate(
      { kind: "search", params: { ...DEFAULT_SEARCH_PARAMS } },
      { scrollTop: true }
    );
  }, [navigate]);

  const handleFilterByIndication = useCallback(
    (indication: string) => {
      navigate(
        {
          kind: "search",
          params: { ...DEFAULT_SEARCH_PARAMS, indication },
        },
        { scrollTop: true }
      );
    },
    [navigate]
  );

  const handleFilterByAtc = useCallback(
    (prefix: string) => {
      navigate(
        {
          kind: "search",
          params: { ...DEFAULT_SEARCH_PARAMS, atc: prefix },
        },
        { scrollTop: true }
      );
    },
    [navigate]
  );

  const handleSearchParamsChange = useCallback(
    (nextParams: CatalogRouteParams, options?: { replace?: boolean }) => {
      navigate({ kind: "search", params: nextParams }, { replace: options?.replace });
    },
    [navigate]
  );

  const handleGoHome = useCallback(() => {
    navigate(
      { kind: "search", params: { ...DEFAULT_SEARCH_PARAMS } },
      { scrollTop: true }
    );
  }, [navigate]);

  return (
    <div className="min-h-screen bg-[#FAFAFA] text-[#0F172A]">
      <header className="border-b border-[#E2E8F0] bg-[#FFFFFF]">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-4 py-4 sm:px-6">
          <button
            type="button"
            onClick={handleGoHome}
            className="flex items-center gap-2.5 text-left"
          >
            <div className="flex h-8 w-8 items-center justify-center rounded border border-[#E2E8F0] bg-[#FAFAFA] text-[#0F766E]">
              <Pill className="h-4 w-4" />
            </div>
            <div>
              <h1 className="text-base font-semibold tracking-tight text-[#0F172A]">
                MediFinder
              </h1>
              <p className="text-xs text-[#475569]">
                DrugBank Indonesia &bull; Portal Pengetahuan Obat Semantik & Farmakovigilans
              </p>
            </div>
          </button>
          <div className="flex items-center gap-2.5">
            <button
              type="button"
              onClick={() => setIsChatOpen((prev) => !prev)}
              className="inline-flex items-center gap-1.5 rounded border border-[#0F766E] bg-[#FFFFFF] px-3 py-1.5 text-xs font-medium text-[#0F766E] hover:bg-[#0F766E] hover:text-[#FFFFFF]"
            >
              <MessageSquare className="h-3.5 w-3.5" />
              {isChatOpen ? "Tutup Asisten" : "Asisten Obat"}
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-4 py-6 sm:px-6">
        {route.kind === "drug" ? (
          <DrugDetailPage
            drugId={route.drugId}
            onBack={handleBackToCatalog}
            onSelectDrug={handleSelectDrug}
            onFilterByIndication={handleFilterByIndication}
            onFilterByAtc={handleFilterByAtc}
          />
        ) : (
          <SearchPage
            routeParams={route.params}
            onRouteParamsChange={handleSearchParamsChange}
            onSelectDrug={handleSelectDrug}
          />
        )}
      </main>

      <ChatDrawer
        isOpen={isChatOpen}
        onToggle={() => setIsChatOpen((prev) => !prev)}
        onSelectDrug={handleSelectDrug}
      />
    </div>
  );
}

export default App;
