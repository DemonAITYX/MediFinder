import { useCallback, useEffect, useState } from "react";
import { MessageSquare } from "lucide-react";
import { ChatDrawer } from "./components/ChatDrawer";
import { AdminIngestPage } from "./pages/AdminIngestPage";
import { DrugDetailPage } from "./pages/DrugDetailPage";
import { HomePage } from "./pages/HomePage";
import { SearchPage } from "./pages/SearchPage";
import {
  DEFAULT_SEARCH_PARAMS,
  parseLocation,
  syncBrowserHistory,
  type AppRoute,
  type CatalogRouteParams,
  type HistoryNavState,
  type SearchMode,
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
    navigate({ kind: "home" }, { scrollTop: true });
  }, [navigate]);

  const handleOpenMode = useCallback(
    (mode: SearchMode) => {
      navigate(
        {
          kind: "search",
          params: { ...DEFAULT_SEARCH_PARAMS, mode },
        },
        { scrollTop: true }
      );
    },
    [navigate]
  );

  const handleSearchFromHome = useCallback(
    (opts?: { q?: string; indication?: string }) => {
      navigate(
        {
          kind: "search",
          params: {
            ...DEFAULT_SEARCH_PARAMS,
            mode: "catalog",
            q: opts?.q ?? "",
            indication: opts?.indication ?? "",
          },
        },
        { scrollTop: true }
      );
    },
    [navigate]
  );

  const activeNav =
    route.kind === "home"
      ? "home"
      : route.kind === "search"
        ? route.params.mode
        : "none";

  const navItems: Array<{
    id: "home" | SearchMode;
    label: string;
    onClick: () => void;
  }> = [
    { id: "home", label: "Beranda", onClick: handleGoHome },
    { id: "catalog", label: "Katalog Obat", onClick: () => handleOpenMode("catalog") },
    { id: "reaction", label: "Efek Samping", onClick: () => handleOpenMode("reaction") },
    { id: "checker", label: "Cek Interaksi", onClick: () => handleOpenMode("checker") },
  ];

  return (
    <div className="flex min-h-screen flex-col bg-[#F2F6F3] text-[#0F172A]">
      <header className="border-b border-[#E2E8F0] bg-[#FFFFFF]">
        <div className="mx-auto flex min-h-[72px] w-full max-w-[1200px] flex-wrap items-center justify-between gap-x-8 gap-y-3 px-6 py-3">
          <div className="flex flex-wrap items-center gap-x-10 gap-y-2">
            <button
              type="button"
              onClick={handleGoHome}
              aria-label="MediFinder Beranda"
              className="inline-flex min-h-[48px] items-center text-left"
            >
              <span className="relative block h-[48px] w-[185px] overflow-hidden">
                <img
                  src="/logo-medifinder-light.jpg"
                  alt="MediFinder, Medicine and Pharmacy Search"
                  className="absolute block max-w-none"
                  style={{ width: "224.5px", left: "-19.6px", top: "-44px" }}
                />
              </span>
            </button>

            <nav
              aria-label="Menu utama"
              className="flex flex-wrap gap-x-6 gap-y-1"
            >
              {navItems.map((item) => {
                const isActive = activeNav === item.id;
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={item.onClick}
                    aria-current={isActive ? "page" : undefined}
                    className={`inline-flex min-h-[44px] items-center border-b-2 px-1 text-[15px] ${
                      isActive
                        ? "border-[#F2784B] font-semibold text-[#1A4B36] hover:text-[#123826]"
                        : "border-transparent font-medium text-[#475569] hover:border-[#CBD5E1] hover:text-[#0F172A]"
                    }`}
                  >
                    {item.label}
                  </button>
                );
              })}
            </nav>
          </div>

          <button
            type="button"
            aria-expanded={isChatOpen}
            onClick={() => setIsChatOpen((prev) => !prev)}
            className={`inline-flex h-[44px] items-center gap-2 rounded-md border border-[#1A4B36] px-4 text-sm font-semibold ${
              isChatOpen
                ? "bg-[#1A4B36] text-[#FFFFFF] hover:bg-[#123826]"
                : "bg-[#FFFFFF] text-[#1A4B36] hover:bg-[#EDF4F0]"
            }`}
          >
            <MessageSquare className="h-[18px] w-[18px]" />
            {isChatOpen ? "Tutup Asisten" : "Asisten Obat"}
          </button>
        </div>
      </header>

      <div className="flex-1">
        {route.kind === "admin" ? (
          <AdminIngestPage />
        ) : route.kind === "home" ? (
          <HomePage
            onSearchCatalog={handleSearchFromHome}
            onOpenMode={handleOpenMode}
            onSelectDrug={handleSelectDrug}
            onOpenAsisten={() => setIsChatOpen(true)}
          />
        ) : route.kind === "drug" ? (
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
      </div>

      <ChatDrawer
        isOpen={isChatOpen}
        onToggle={() => setIsChatOpen((prev) => !prev)}
        onSelectDrug={handleSelectDrug}
      />
    </div>
  );
}

export default App;
