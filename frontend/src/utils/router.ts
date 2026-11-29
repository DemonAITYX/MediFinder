export type SearchMode = "catalog" | "reaction" | "checker";

export interface CatalogRouteParams {
  mode: SearchMode;
  q: string;
  indication: string;
  atc: string;
  group: string;
  category: string;
  source: string;
  sort: string;
  page: number;
  pageSize: number;
}

export type AppRoute =
  | { kind: "home" }
  | { kind: "drug"; drugId: string }
  | { kind: "search"; params: CatalogRouteParams }
  | { kind: "admin" };

export const DEFAULT_SEARCH_PARAMS: CatalogRouteParams = {
  mode: "catalog",
  q: "",
  indication: "",
  atc: "",
  group: "",
  category: "Semua Golongan",
  source: "ID",
  sort: "source_then_name",
  page: 1,
  pageSize: 36,
};

const VALID_MODES = new Set<SearchMode>(["catalog", "reaction", "checker"]);
const VALID_PAGE_SIZES = new Set<number>([24, 36, 72]);
const SEARCH_QUERY_KEYS = [
  "tab",
  "q",
  "indication",
  "atc",
  "group",
  "category",
  "source",
  "sort",
  "page",
  "pageSize",
];

export function parseLocation(pathname: string, search: string): AppRoute {
  const drugMatch = pathname.match(/^\/drugs\/([^/?#]+)\/?$/);
  if (drugMatch) {
    try {
      const drugId = decodeURIComponent(drugMatch[1]).trim();
      if (drugId) {
        return { kind: "drug", drugId };
      }
    } catch {
      // Fallback ke halaman katalog jika encoding URL tidak valid
    }
  }

  const sp = new URLSearchParams(search);
  const hasSearchParam = SEARCH_QUERY_KEYS.some((key) => sp.has(key));
  const normalizedPath = pathname.replace(/\/+$/, "") || "/";
  const isOpsHost =
    typeof window !== "undefined" &&
    window.location.hostname.toLowerCase().startsWith("ops.");

  if (
    normalizedPath === "/admin" ||
    normalizedPath.startsWith("/admin/") ||
    (isOpsHost && normalizedPath === "/" && !hasSearchParam)
  ) {
    return { kind: "admin" };
  }

  if (normalizedPath === "/" && !hasSearchParam) {
    return { kind: "home" };
  }

  const rawMode = sp.get("tab") as SearchMode | null;
  let mode: SearchMode =
    rawMode && VALID_MODES.has(rawMode) ? rawMode : DEFAULT_SEARCH_PARAMS.mode;
  if (!rawMode) {
    if (normalizedPath === "/efek-samping") mode = "reaction";
    else if (normalizedPath === "/interaksi") mode = "checker";
  }

  const parsedPage = Number.parseInt(sp.get("page") ?? "", 10);
  const page = Number.isFinite(parsedPage) && parsedPage >= 1 ? parsedPage : 1;

  const parsedPageSize = Number.parseInt(sp.get("pageSize") ?? "", 10);
  const pageSize = VALID_PAGE_SIZES.has(parsedPageSize)
    ? parsedPageSize
    : DEFAULT_SEARCH_PARAMS.pageSize;

  return {
    kind: "search",
    params: {
      mode,
      q: sp.get("q") ?? "",
      indication: sp.get("indication") ?? "",
      atc: sp.get("atc") ?? "",
      group: sp.get("group") ?? "",
      category: sp.get("category") || DEFAULT_SEARCH_PARAMS.category,
      source: sp.get("source") || DEFAULT_SEARCH_PARAMS.source,
      sort: sp.get("sort") || DEFAULT_SEARCH_PARAMS.sort,
      page,
      pageSize,
    },
  };
}

export function buildRouteUrl(route: AppRoute): string {
  if (route.kind === "admin") {
    return "/admin";
  }
  if (route.kind === "home") {
    return "/";
  }
  if (route.kind === "drug") {
    return `/drugs/${encodeURIComponent(route.drugId)}`;
  }

  const { params } = route;
  const sp = new URLSearchParams();
  if (params.mode !== DEFAULT_SEARCH_PARAMS.mode) {
    sp.set("tab", params.mode);
  }
  if (params.q.trim()) {
    sp.set("q", params.q.trim());
  }
  if (params.indication.trim()) {
    sp.set("indication", params.indication.trim());
  }
  if (params.atc.trim()) {
    sp.set("atc", params.atc.trim());
  }
  if (params.group.trim()) {
    sp.set("group", params.group.trim());
  }
  if (params.category && params.category !== DEFAULT_SEARCH_PARAMS.category) {
    sp.set("category", params.category);
  }
  if (params.source && params.source !== DEFAULT_SEARCH_PARAMS.source) {
    sp.set("source", params.source);
  }
  if (params.sort && params.sort !== DEFAULT_SEARCH_PARAMS.sort) {
    sp.set("sort", params.sort);
  }
  if (params.page > 1) {
    sp.set("page", String(params.page));
  }
  if (params.pageSize !== DEFAULT_SEARCH_PARAMS.pageSize) {
    sp.set("pageSize", String(params.pageSize));
  }

  const qs = sp.toString();
  return qs ? `/?${qs}` : "/?tab=catalog";
}

export interface HistoryNavState {
  fromApp?: boolean;
  fromCatalog?: boolean;
}

export function syncBrowserHistory(
  route: AppRoute,
  options?: { replace?: boolean; state?: HistoryNavState }
): boolean {
  const targetUrl = buildRouteUrl(route);
  const currentUrl = `${window.location.pathname}${window.location.search}`;
  const nextState: HistoryNavState = options?.state ?? { fromApp: true };

  if (options?.replace) {
    window.history.replaceState(nextState, "", targetUrl);
    return targetUrl !== currentUrl;
  }

  if (targetUrl !== currentUrl) {
    window.history.pushState(nextState, "", targetUrl);
    return true;
  }

  return false;
}
