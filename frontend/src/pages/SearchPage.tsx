import { useEffect, useState } from "react";
import {
  Activity,
  AlertTriangle,
  ChevronLeft,
  ChevronRight,
  LayoutGrid,
  Search,
  ShieldCheck,
  Table2,
} from "lucide-react";
import {
  askDrugInteraction,
  checkMultiDrugInteractions,
  getTaxonomyGroups,
  searchByReaction,
  searchDrugs,
} from "../services/api";
import type {
  DrugSearchItem,
  InteractionAskData,
  InteractionCheckFinding,
  PaginationMeta,
  ReactionDrugHit,
  TherapeuticGroupItem,
} from "../types/drug";
import {
  DEFAULT_SEARCH_PARAMS,
  type CatalogRouteParams,
  type SearchMode,
} from "../utils/router";

interface SearchPageProps {
  routeParams: CatalogRouteParams;
  onRouteParamsChange: (
    next: CatalogRouteParams,
    options?: { replace?: boolean }
  ) => void;
  onSelectDrug: (drugId: string) => void;
}

const DRUG_CATEGORIES = [
  "Semua Golongan",
  "Obat Bebas",
  "Obat Bebas Terbatas",
  "Obat Keras",
  "Obat Keras (FDA Rx)",
  "Obat Bebas (FDA OTC)",
];

const QUICK_INDICATIONS = [
  "Demam",
  "Batuk Berdahak",
  "Batuk Kering",
  "Sakit Maag",
  "Hipertensi",
  "Diabetes Melitus Tipe 2",
  "Asam Urat",
  "Vertigo",
  "Rinitis Alergi",
];

const QUICK_REACTIONS = [
  "Nausea",
  "Insomnia",
  "Headache",
  "Dizziness",
  "Diarrhoea",
  "Rash",
  "Fatigue",
  "Hypoglycaemia",
];

function formatIdr(value: number | null): string {
  if (value === null || Number.isNaN(value)) return "-";
  return new Intl.NumberFormat("id-ID", {
    style: "currency",
    currency: "IDR",
    maximumFractionDigits: 0,
  }).format(value);
}

function getCategoryDotClass(category: string | null): string {
  if (category?.includes("Obat Bebas Terbatas")) return "bg-[#1D4ED8]";
  if (category?.includes("Obat Bebas")) return "bg-[#15803D]";
  if (category?.includes("Obat Keras")) return "bg-[#B91C1C]";
  return "bg-[#94A3B8]";
}

export function SearchPage({
  routeParams,
  onRouteParamsChange,
  onSelectDrug,
}: SearchPageProps) {
  const mode = routeParams.mode;
  const atcPrefix = routeParams.atc;
  const selectedGroup = routeParams.group;
  const selectedCategory = routeParams.category;
  const selectedSource = routeParams.source;
  const sortBy = routeParams.sort;
  const page = routeParams.page;
  const pageSize = routeParams.pageSize;

  // State input teks lokal (disinkronkan dengan routeParams saat Back/Forward/Reset)
  const [queryText, setQueryText] = useState(routeParams.q);
  const [indicationFilter, setIndicationFilter] = useState(routeParams.indication);
  const [taxonomyGroups, setTaxonomyGroups] = useState<TherapeuticGroupItem[]>([]);
  const [showAllGroups, setShowAllGroups] = useState(false);
  const [pagination, setPagination] = useState<PaginationMeta | null>(null);
  const [viewMode, setViewMode] = useState<"cards" | "table">("cards");
  const [drugs, setDrugs] = useState<DrugSearchItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [refreshNonce, setRefreshNonce] = useState(0);

  // State Mode 2: Pencarian Efek Samping (FAERS + MedDRA + Demografi)
  const [reactionQuery, setReactionQuery] = useState("Nausea");
  const [reactionAge, setReactionAge] = useState("");
  const [reactionSex, setReactionSex] = useState("");
  const [reactionHits, setReactionHits] = useState<ReactionDrugHit[]>([]);
  const [reactionLoading, setReactionLoading] = useState(false);
  const [reactionError, setReactionError] = useState<string | null>(null);

  // State Mode 3: Multi-Drug Interaction & Polypharmacy Checker + SPARQL ASK (OWA)
  const [checkerInput, setCheckerInput] = useState("");
  const [checkerDrugs, setCheckerDrugs] = useState<string[]>([
    "ibuprofen-400mg",
    "captopril-25mg",
  ]);
  const [checkerFindings, setCheckerFindings] = useState<InteractionCheckFinding[]>([]);
  const [checkerAskResult, setCheckerAskResult] = useState<InteractionAskData | null>(null);
  const [checkerLoading, setCheckerLoading] = useState(false);
  const [checkerError, setCheckerError] = useState<string | null>(null);
  const [checkerHasRun, setCheckerHasRun] = useState(false);

  useEffect(() => {
    let cancelled = false;
    const grpSrc = selectedSource === "OpenFDA" ? "ID" : selectedSource;
    getTaxonomyGroups(grpSrc)
      .then((res) => {
        if (!cancelled) setTaxonomyGroups(res.data);
      })
      .catch(() => {
        // Biarkan kosong jika gagal memuat grup taksonomi
      });
    return () => {
      cancelled = true;
    };
  }, [selectedSource]);

  useEffect(() => {
    setQueryText(routeParams.q);
  }, [routeParams.q]);

  useEffect(() => {
    setIndicationFilter(routeParams.indication);
  }, [routeParams.indication]);

  useEffect(() => {
    if (mode !== "catalog") return;

    let cancelled = false;
    const loadCatalog = async () => {
      setLoading(true);
      setError(null);
      try {
        const result = await searchDrugs({
          q: routeParams.q,
          indication: routeParams.indication,
          category: selectedCategory === "Semua Golongan" ? undefined : selectedCategory,
          source: selectedSource === "ALL" ? undefined : selectedSource,
          atcPrefix: atcPrefix || undefined,
          therapeuticGroup: selectedGroup || undefined,
          sortBy,
          limit: pageSize,
          offset: (page - 1) * pageSize,
        });
        if (cancelled) return;
        setDrugs(result.data);
        setPagination(result.pagination ?? null);
      } catch (err) {
        if (cancelled) return;
        setError(
          err instanceof Error
            ? err.message
            : "Gagal mengambil data katalog obat dari server."
        );
        setDrugs([]);
        setPagination(null);
      } finally {
        if (!cancelled) {
          setLoading(false);
        }
      }
    };

    void loadCatalog();
    return () => {
      cancelled = true;
    };
  }, [
    mode,
    routeParams.q,
    routeParams.indication,
    selectedCategory,
    selectedSource,
    atcPrefix,
    selectedGroup,
    sortBy,
    page,
    pageSize,
    refreshNonce,
  ]);

  const runReactionSearch = async (q: string, age: string, sex: string) => {
    if (!q.trim()) return;
    setReactionLoading(true);
    setReactionError(null);
    try {
      const res = await searchByReaction({
        q,
        ageGroup: age || undefined,
        sex: sex || undefined,
        limit: 40,
      });
      setReactionHits(res.data);
    } catch (err) {
      setReactionError(
        err instanceof Error ? err.message : "Gagal mencari obat pemicu efek samping."
      );
      setReactionHits([]);
    } finally {
      setReactionLoading(false);
    }
  };

  useEffect(() => {
    if (mode === "reaction" && reactionQuery.trim()) {
      void runReactionSearch(reactionQuery, reactionAge, reactionSex);
    }
  }, [mode, reactionAge, reactionSex]);

  const runInteractionCheck = async (ids: string[]) => {
    if (ids.length < 2) {
      setCheckerError("Masukkan minimal 2 obat untuk diperiksa.");
      return;
    }
    setCheckerLoading(true);
    setCheckerError(null);
    setCheckerAskResult(null);
    try {
      const [res, askRes] = await Promise.all([
        checkMultiDrugInteractions(ids),
        ids.length >= 2
          ? askDrugInteraction(ids[0], ids[1]).catch(() => null)
          : Promise.resolve(null),
      ]);
      setCheckerFindings(res.data.findings);
      setCheckerAskResult(askRes ? askRes.data : null);
      setCheckerHasRun(true);
    } catch (err) {
      setCheckerError(
        err instanceof Error ? err.message : "Gagal memeriksa interaksi obat."
      );
      setCheckerFindings([]);
      setCheckerAskResult(null);
    } finally {
      setCheckerLoading(false);
    }
  };

  const handleModeChange = (nextMode: SearchMode) => {
    if (nextMode === mode) return;
    onRouteParamsChange({ ...routeParams, mode: nextMode });
  };

  const handleCatalogSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const nextQ = queryText.trim();
    const nextIndication = indicationFilter.trim();
    const isUnchanged =
      nextQ === routeParams.q &&
      nextIndication === routeParams.indication &&
      page === 1;
    if (isUnchanged) {
      setRefreshNonce((prev) => prev + 1);
      return;
    }
    onRouteParamsChange({
      ...routeParams,
      mode: "catalog",
      q: nextQ,
      indication: nextIndication,
      page: 1,
    });
  };

  const handleReset = () => {
    setQueryText("");
    setIndicationFilter("");
    onRouteParamsChange({ ...DEFAULT_SEARCH_PARAMS });
    setRefreshNonce((prev) => prev + 1);
  };

  const handlePageChange = (nextPage: number) => {
    if (nextPage === page) return;
    onRouteParamsChange({ ...routeParams, page: nextPage });
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  const getPageNumbers = (current: number, totalPages: number): Array<number | "..."> => {
    if (totalPages <= 7) {
      return Array.from({ length: totalPages }, (_, i) => i + 1);
    }
    const pages: Array<number | "..."> = [1];
    if (current > 3) pages.push("...");
    const start = Math.max(2, current - 1);
    const end = Math.min(totalPages - 1, current + 1);
    for (let p = start; p <= end; p++) pages.push(p);
    if (current < totalPages - 2) pages.push("...");
    pages.push(totalPages);
    return pages;
  };

  const addCheckerDrug = (e: React.FormEvent) => {
    e.preventDefault();
    const val = checkerInput.trim();
    if (!val || checkerDrugs.includes(val)) return;
    setCheckerDrugs((prev) => [...prev, val]);
    setCheckerInput("");
  };

  return (
    <div className="space-y-6">
      {/* Navigasi Mode Portal */}
      <div className="flex flex-wrap gap-2">
        {[
          { id: "catalog" as SearchMode, label: "Katalog Obat (IONI + OpenFDA)", icon: Search },
          { id: "reaction" as SearchMode, label: "Cari Pemicu Efek Samping (FAERS MedDRA)", icon: Activity },
          { id: "checker" as SearchMode, label: "Cek Interaksi & Polifarmasi", icon: AlertTriangle },
        ].map((tab) => {
          const Icon = tab.icon;
          return (
            <button
              key={tab.id}
              type="button"
              onClick={() => handleModeChange(tab.id)}
              className={`inline-flex items-center gap-2 rounded border px-3.5 py-2 text-xs font-medium ${
                mode === tab.id
                  ? "border-[#0F766E] bg-[#0F766E] text-[#FFFFFF]"
                  : "border-[#E2E8F0] bg-[#FFFFFF] text-[#475569] hover:border-[#0F766E] hover:text-[#0F766E]"
              }`}
            >
              <Icon className="h-3.5 w-3.5" />
              {tab.label}
            </button>
          );
        })}
      </div>

      {/* MODE 1: KATALOG OBAT */}
      {mode === "catalog" && (
        <>
          <section className="rounded-md border border-[#E2E8F0] bg-[#FFFFFF] p-6">
            <div className="mb-4 flex flex-wrap items-start justify-between gap-4">
              <div>
                <p className="text-xs font-semibold uppercase tracking-wide text-[#0F766E]">
                  DrugBank Versi Indonesia &bull; Web Semantik & OWL 2 RL
                </p>
                <h2 className="mt-1 text-xl font-semibold text-[#0F172A]">
                  Katalog Obat Esensial Indonesia, Taksonomi SKOS, Interaksi & Farmakovigilans
                </h2>
                <p className="mt-1 text-sm text-[#475569]">
                  1.000+ monograf obat lengkap berbahasa Indonesia (100 kurasi IONI BPOM + HET Farmaplus &amp; 900+ lokalisasi terverifikasi OpenFDA Drug Label SPL &amp; FAERS).
                </p>
              </div>
              <div className="flex flex-wrap gap-1.5 rounded border border-[#E2E8F0] bg-[#FAFAFA] p-1">
                {[
                  { value: "ID", label: "Katalog Indonesia (1.000+)" },
                  { value: "IONI-ID", label: "Kurasi IONI + HET (100)" },
                  { value: "FDA-SPL-ID", label: "Lokalisasi SPL (900+)" },
                  { value: "ALL", label: "Semua Katalog" },
                ].map((srcOpt) => (
                  <button
                    key={srcOpt.value}
                    type="button"
                    onClick={() =>
                      onRouteParamsChange({
                        ...routeParams,
                        q: queryText.trim(),
                        indication: indicationFilter.trim(),
                        source: srcOpt.value,
                        group: srcOpt.value === "OpenFDA" ? "" : routeParams.group,
                        page: 1,
                      })
                    }
                    className={`rounded px-2.5 py-1 text-xs font-medium ${
                      selectedSource === srcOpt.value
                        ? "bg-[#0F766E] text-[#FFFFFF]"
                        : "text-[#475569] hover:text-[#0F172A]"
                    }`}
                  >
                    {srcOpt.label}
                  </button>
                ))}
              </div>
            </div>

            <form
              onSubmit={handleCatalogSubmit}
              className="grid grid-cols-1 gap-4 md:grid-cols-6"
            >
              <div className="md:col-span-2">
                <label htmlFor="search-q" className="mb-1 block text-xs font-medium text-[#475569]">
                  Nama Obat / Merek / UNII / ATC / MoA
                </label>
                <div className="relative">
                  <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-[#475569]" />
                  <input
                    id="search-q"
                    type="text"
                    value={queryText}
                    onChange={(e) => setQueryText(e.target.value)}
                    placeholder="Contoh: Paracetamol, M01A, Cyclooxygenase"
                    className="w-full rounded border border-[#E2E8F0] bg-[#FFFFFF] py-2 pl-9 pr-3 text-sm text-[#0F172A] placeholder:text-[#94A3B8] focus:border-[#0F766E] focus:outline-none"
                  />
                </div>
              </div>

              <div>
                <label htmlFor="search-indication" className="mb-1 block text-xs font-medium text-[#475569]">
                  Indikasi / Keluhan
                </label>
                <input
                  id="search-indication"
                  type="text"
                  value={indicationFilter}
                  onChange={(e) => setIndicationFilter(e.target.value)}
                  placeholder="Demam, Darah Tinggi"
                  className="w-full rounded border border-[#E2E8F0] bg-[#FFFFFF] px-3 py-2 text-sm text-[#0F172A] placeholder:text-[#94A3B8] focus:border-[#0F766E] focus:outline-none"
                />
              </div>

              <div>
                <label htmlFor="filter-source" className="mb-1 block text-xs font-medium text-[#475569]">
                  Sumber Katalog
                </label>
                <select
                  id="filter-source"
                  value={selectedSource}
                  onChange={(e) =>
                    onRouteParamsChange(
                      {
                        ...routeParams,
                        q: queryText.trim(),
                        indication: indicationFilter.trim(),
                        source: e.target.value,
                        page: 1,
                      },
                      { replace: true }
                    )
                  }
                  className="w-full rounded border border-[#E2E8F0] bg-[#FFFFFF] px-3 py-2 text-sm text-[#0F172A] focus:border-[#0F766E] focus:outline-none"
                >
                  <option value="ID">Katalog Indonesia (1.000+)</option>
                  <option value="IONI-ID">Kurasi IONI + HET (100)</option>
                  <option value="FDA-SPL-ID">Lokalisasi OpenFDA SPL (900+)</option>
                  <option value="OpenFDA">OpenFDA Global (EN)</option>
                  <option value="ALL">Semua Katalog</option>
                </select>
              </div>

              <div>
                <label htmlFor="filter-category" className="mb-1 block text-xs font-medium text-[#475569]">
                  Golongan Obat
                </label>
                <select
                  id="filter-category"
                  value={selectedCategory}
                  onChange={(e) =>
                    onRouteParamsChange(
                      {
                        ...routeParams,
                        q: queryText.trim(),
                        indication: indicationFilter.trim(),
                        category: e.target.value,
                        page: 1,
                      },
                      { replace: true }
                    )
                  }
                  className="w-full rounded border border-[#E2E8F0] bg-[#FFFFFF] px-3 py-2 text-sm text-[#0F172A] focus:border-[#0F766E] focus:outline-none"
                >
                  {DRUG_CATEGORIES.map((cat) => (
                    <option key={cat} value={cat}>
                      {cat}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label htmlFor="sort-by" className="mb-1 block text-xs font-medium text-[#475569]">
                  Urutkan Berdasarkan
                </label>
                <select
                  id="sort-by"
                  value={sortBy}
                  onChange={(e) =>
                    onRouteParamsChange(
                      {
                        ...routeParams,
                        q: queryText.trim(),
                        indication: indicationFilter.trim(),
                        sort: e.target.value,
                        page: 1,
                      },
                      { replace: true }
                    )
                  }
                  className="w-full rounded border border-[#E2E8F0] bg-[#FFFFFF] px-3 py-2 text-sm text-[#0F172A] focus:border-[#0F766E] focus:outline-none"
                >
                  <option value="source_then_name">Prioritas Katalog ID</option>
                  <option value="safety_score">Skor Keamanan Empiris (Tertinggi)</option>
                  <option value="faers_reports">Laporan FAERS Terbanyak</option>
                  <option value="name">Nama A-Z</option>
                </select>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-3 md:col-span-6">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-xs font-medium text-[#475569]">Indikasi populer:</span>
                  {QUICK_INDICATIONS.map((ind) => (
                    <button
                      key={ind}
                      type="button"
                      onClick={() => {
                        setIndicationFilter(ind);
                        onRouteParamsChange({
                          ...routeParams,
                          mode: "catalog",
                          q: queryText.trim(),
                          indication: ind,
                          page: 1,
                        });
                      }}
                      className={`rounded border px-2.5 py-1 text-xs font-medium ${
                        indicationFilter.toLowerCase() === ind.toLowerCase()
                          ? "border-[#0F766E] bg-[#0F766E] text-[#FFFFFF]"
                          : "border-[#E2E8F0] bg-[#FAFAFA] text-[#475569] hover:border-[#0F766E] hover:text-[#0F766E]"
                      }`}
                    >
                      {ind}
                    </button>
                  ))}
                  {atcPrefix && (
                    <span className="rounded border border-[#0F766E] bg-[#FAFAFA] px-2.5 py-1 font-mono text-xs text-[#0F766E]">
                      ATC: {atcPrefix}*
                    </span>
                  )}
                </div>
                <div className="flex items-center gap-2">
                  <button
                    type="submit"
                    className="rounded bg-[#0F766E] px-4 py-2 text-sm font-medium text-[#FFFFFF] hover:bg-[#0D655E]"
                  >
                    Cari Obat
                  </button>
                  <button
                    type="button"
                    onClick={handleReset}
                    className="rounded border border-[#E2E8F0] bg-[#FFFFFF] px-4 py-2 text-sm font-medium text-[#475569] hover:border-[#0F766E] hover:text-[#0F172A]"
                  >
                    Reset
                  </button>
                </div>
              </div>

              {taxonomyGroups.length > 0 && selectedSource !== "OpenFDA" && (
                <div className="border-t border-[#E2E8F0] pt-3 md:col-span-6">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="mr-1 text-xs font-medium text-[#475569]">
                      Grup Terapi SKOS (Property Path):
                    </span>
                    <button
                      type="button"
                      onClick={() =>
                        onRouteParamsChange({
                          ...routeParams,
                          group: "",
                          page: 1,
                        })
                      }
                      className={`rounded border px-2 py-0.5 text-[11px] font-medium ${
                        !selectedGroup
                          ? "border-[#0F766E] bg-[#0F766E] text-[#FFFFFF]"
                          : "border-[#E2E8F0] bg-[#FAFAFA] text-[#475569] hover:border-[#0F766E]"
                      }`}
                    >
                      Semua Grup
                    </button>
                    {(showAllGroups ? taxonomyGroups : taxonomyGroups.slice(0, 8)).map((grp) => (
                      <button
                        key={grp.id}
                        type="button"
                        onClick={() =>
                          onRouteParamsChange({
                            ...routeParams,
                            group: selectedGroup === grp.id ? "" : grp.id,
                            page: 1,
                          })
                        }
                        className={`rounded border px-2 py-0.5 text-[11px] font-medium ${
                          selectedGroup === grp.id
                            ? "border-[#0F766E] bg-[#0F766E] text-[#FFFFFF]"
                            : "border-[#E2E8F0] bg-[#FAFAFA] text-[#475569] hover:border-[#0F766E] hover:text-[#0F766E]"
                        }`}
                      >
                        {grp.label} ({grp.drug_count})
                      </button>
                    ))}
                    {taxonomyGroups.length > 8 && (
                      <button
                        type="button"
                        onClick={() => setShowAllGroups((prev) => !prev)}
                        className="rounded border border-[#E2E8F0] bg-[#FFFFFF] px-2 py-0.5 text-[11px] font-medium text-[#0F766E] hover:border-[#0F766E]"
                      >
                        {showAllGroups
                          ? "Ringkas"
                          : `Lihat semua (${taxonomyGroups.length})`}
                      </button>
                    )}
                  </div>
                </div>
              )}
            </form>
          </section>

          <section className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h3 className="text-sm font-semibold text-[#0F172A]">Daftar Obat Terindeks</h3>
                <p className="text-xs text-[#475569]">
                  {loading
                    ? "Memuat katalog..."
                    : pagination && pagination.total > 0
                      ? `Menampilkan ${(pagination.offset + 1).toLocaleString("id-ID")}-${Math.min(
                          pagination.offset + drugs.length,
                          pagination.total
                        ).toLocaleString("id-ID")} dari ${pagination.total.toLocaleString("id-ID")} obat terindeks (Halaman ${pagination.page}/${pagination.total_pages})`
                      : `${drugs.length} obat ditemukan`}
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <select
                  aria-label="Jumlah obat per halaman"
                  value={pageSize}
                  onChange={(e) =>
                    onRouteParamsChange(
                      {
                        ...routeParams,
                        pageSize: Number(e.target.value),
                        page: 1,
                      },
                      { replace: true }
                    )
                  }
                  className="rounded border border-[#E2E8F0] bg-[#FFFFFF] px-2.5 py-1.5 text-xs text-[#0F172A] focus:border-[#0F766E] focus:outline-none"
                >
                  <option value={24}>24 / halaman</option>
                  <option value={36}>36 / halaman</option>
                  <option value={72}>72 / halaman</option>
                </select>
                <div className="flex items-center gap-1.5 rounded border border-[#E2E8F0] bg-[#FFFFFF] p-1">
                  <button
                    type="button"
                    onClick={() => setViewMode("cards")}
                    className={`inline-flex items-center gap-1.5 rounded px-2.5 py-1 text-xs font-medium ${
                      viewMode === "cards"
                        ? "bg-[#0F766E] text-[#FFFFFF]"
                        : "text-[#475569] hover:text-[#0F172A]"
                    }`}
                  >
                    <LayoutGrid className="h-3.5 w-3.5" />
                    Kartu
                  </button>
                  <button
                    type="button"
                    onClick={() => setViewMode("table")}
                    className={`inline-flex items-center gap-1.5 rounded px-2.5 py-1 text-xs font-medium ${
                      viewMode === "table"
                        ? "bg-[#0F766E] text-[#FFFFFF]"
                        : "text-[#475569] hover:text-[#0F172A]"
                    }`}
                  >
                    <Table2 className="h-3.5 w-3.5" />
                    Tabel
                  </button>
                </div>
              </div>
            </div>

            {error && (
              <div className="rounded-md border border-[#E2E8F0] bg-[#FFFFFF] px-6 py-4 text-sm text-[#B91C1C]">
                {error}
              </div>
            )}

            {viewMode === "cards" ? (
              <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
                {!loading && drugs.length === 0 && (
                  <div className="col-span-full rounded-md border border-[#E2E8F0] bg-[#FFFFFF] px-6 py-10 text-center text-sm text-[#475569]">
                    Tidak ada obat yang cocok dengan kriteria pencarian.
                  </div>
                )}
                {drugs.map((drug) => (
                  <article
                    key={drug.id}
                    onClick={() => onSelectDrug(drug.id)}
                    className="flex cursor-pointer flex-col justify-between rounded-md border border-[#E2E8F0] bg-[#FFFFFF] p-5 hover:border-[#0F766E]"
                  >
                    <div>
                      <div className="mb-2 flex items-center justify-between gap-2">
                        <span className="inline-flex items-center gap-1.5 rounded border border-[#E2E8F0] bg-[#FAFAFA] px-2 py-0.5 text-[11px] font-medium text-[#0F172A]">
                          <span
                            className={`inline-block h-2 w-2 rounded-full ${getCategoryDotClass(
                              drug.drug_category
                            )}`}
                          />
                          {drug.drug_category || drug.catalog_source || "Obat"}
                        </span>
                        {drug.empirical_safety_score != null && (
                          <span className="inline-flex items-center gap-1 rounded border border-[#E2E8F0] bg-[#FAFAFA] px-2 py-0.5 font-mono text-[11px] text-[#0F766E]">
                            <ShieldCheck className="h-3 w-3" />
                            {drug.empirical_safety_score}/100
                          </span>
                        )}
                      </div>

                      <h4 className="text-base font-semibold text-[#0F172A]">{drug.name}</h4>
                      <p className="mt-0.5 text-xs text-[#475569]">
                        {drug.therapeutic_class || drug.pharmacologic_epc?.[0] || "-"}
                      </p>

                      {drug.atc_code && (
                        <p className="mt-1 font-mono text-[11px] text-[#475569]">
                          ATC: {drug.atc_code}
                          {drug.unii ? ` • UNII: ${drug.unii}` : ""}
                        </p>
                      )}

                      {drug.indications.length > 0 && (
                        <div className="mt-3 flex flex-wrap gap-1.5">
                          {drug.indications.slice(0, 3).map((ind) => (
                            <span
                              key={ind}
                              className="rounded border border-[#E2E8F0] bg-[#FAFAFA] px-2 py-0.5 text-[11px] text-[#475569]"
                            >
                              {ind}
                            </span>
                          ))}
                        </div>
                      )}
                    </div>

                    <div className="mt-4 flex items-center justify-between border-t border-[#E2E8F0] pt-3">
                      <div>
                        <p className="text-[11px] text-[#475569]">
                          {drug.het_price_idr ? "Estimasi HET" : "Laporan FAERS"}
                        </p>
                        <p className="text-sm font-semibold text-[#0F172A]">
                          {drug.het_price_idr
                            ? formatIdr(drug.het_price_idr)
                            : `${drug.faers_report_count ?? 0} laporan`}
                        </p>
                      </div>
                      <span className="inline-flex items-center gap-1 text-xs font-medium text-[#0F766E]">
                        Buka DrugCard
                        <ChevronRight className="h-3.5 w-3.5" />
                      </span>
                    </div>
                  </article>
                ))}
              </div>
            ) : (
              <div className="overflow-x-auto rounded-md border border-[#E2E8F0] bg-[#FFFFFF]">
                <table className="w-full border-collapse text-left text-sm">
                  <thead>
                    <tr className="border-b border-[#E2E8F0] bg-[#FAFAFA] text-xs font-semibold uppercase tracking-wide text-[#475569]">
                      <th className="px-4 py-3">Nama Obat</th>
                      <th className="px-4 py-3">Golongan</th>
                      <th className="px-4 py-3">ATC / UNII</th>
                      <th className="px-4 py-3">Skor Keamanan</th>
                      <th className="px-4 py-3">HET / FAERS</th>
                      <th className="px-4 py-3 text-right">Detail</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#E2E8F0]">
                    {drugs.map((drug) => (
                      <tr
                        key={drug.id}
                        onClick={() => onSelectDrug(drug.id)}
                        className="cursor-pointer hover:bg-[#FAFAFA]"
                      >
                        <td className="px-4 py-3">
                          <div className="font-medium text-[#0F172A]">{drug.name}</div>
                          <div className="text-xs text-[#475569]">{drug.therapeutic_class || "-"}</div>
                        </td>
                        <td className="px-4 py-3 text-xs text-[#475569]">
                          {drug.drug_category || drug.catalog_source || "-"}
                        </td>
                        <td className="px-4 py-3 font-mono text-xs text-[#475569]">
                          <div>{drug.atc_code || "-"}</div>
                          <div>{drug.unii || "-"}</div>
                        </td>
                        <td className="px-4 py-3 font-mono text-xs text-[#0F766E]">
                          {drug.empirical_safety_score != null ? `${drug.empirical_safety_score}/100` : "-"}
                        </td>
                        <td className="px-4 py-3 text-xs text-[#0F172A]">
                          {drug.het_price_idr ? formatIdr(drug.het_price_idr) : `${drug.faers_report_count ?? 0} FAERS`}
                        </td>
                        <td className="px-4 py-3 text-right text-xs font-medium text-[#0F766E]">
                          Lihat
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            {/* Kontrol Pagination Server-Side */}
            {pagination && pagination.total_pages > 1 && (
              <nav
                aria-label="Navigasi halaman katalog"
                className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-[#E2E8F0] bg-[#FFFFFF] px-4 py-3"
              >
                <p className="text-xs text-[#475569]">
                  Halaman <span className="font-semibold text-[#0F172A]">{pagination.page}</span> dari{" "}
                  <span className="font-semibold text-[#0F172A]">{pagination.total_pages}</span> ({pagination.total.toLocaleString("id-ID")} total obat)
                </p>
                <div className="flex flex-wrap items-center gap-1.5">
                  <button
                    type="button"
                    disabled={!pagination.has_prev || loading}
                    onClick={() => handlePageChange(Math.max(1, page - 1))}
                    className="inline-flex items-center gap-1 rounded border border-[#E2E8F0] bg-[#FFFFFF] px-2.5 py-1.5 text-xs font-medium text-[#0F172A] hover:border-[#0F766E] hover:text-[#0F766E] disabled:opacity-40"
                  >
                    <ChevronLeft className="h-3.5 w-3.5" />
                    Sebelumnya
                  </button>
                  {getPageNumbers(pagination.page, pagination.total_pages).map((p, idx) =>
                    p === "..." ? (
                      <span key={`ellipsis-${idx}`} className="px-2 text-xs text-[#475569]">
                        ...
                      </span>
                    ) : (
                      <button
                        key={p}
                        type="button"
                        disabled={loading}
                        onClick={() => handlePageChange(p)}
                        className={`min-w-[32px] rounded border px-2.5 py-1.5 text-xs font-medium ${
                          p === pagination.page
                            ? "border-[#0F766E] bg-[#0F766E] text-[#FFFFFF]"
                            : "border-[#E2E8F0] bg-[#FAFAFA] text-[#0F172A] hover:border-[#0F766E] hover:text-[#0F766E]"
                        }`}
                      >
                        {p}
                      </button>
                    )
                  )}
                  <button
                    type="button"
                    disabled={!pagination.has_next || loading}
                    onClick={() => handlePageChange(Math.min(pagination.total_pages, page + 1))}
                    className="inline-flex items-center gap-1 rounded border border-[#E2E8F0] bg-[#FFFFFF] px-2.5 py-1.5 text-xs font-medium text-[#0F172A] hover:border-[#0F766E] hover:text-[#0F766E] disabled:opacity-40"
                  >
                    Berikutnya
                    <ChevronRight className="h-3.5 w-3.5" />
                  </button>
                </div>
              </nav>
            )}
          </section>
        </>
      )}

      {/* MODE 2: PENCARIAN EFEK SAMPING BERDASARKAN KELUHAN (FAERS + MedDRA + Demografi) */}
      {mode === "reaction" && (
        <section className="space-y-4 rounded-md border border-[#E2E8F0] bg-[#FFFFFF] p-6">
          <div>
            <p className="text-xs font-semibold uppercase tracking-wide text-[#0F766E]">
              Farmakovigilans OpenFDA FAERS & MedDRA
            </p>
            <h2 className="mt-1 text-lg font-semibold text-[#0F172A]">
              Cari Obat Pemicu Efek Samping Berdasarkan Keluhan & Demografi Pasien
            </h2>
            <p className="mt-1 text-xs text-[#475569]">
              Mendukung istilah standar MedDRA (Inggris) maupun sinonim Bahasa Indonesia (mis. Mual, Susah Tidur, Pusing, Ruam Kulit).
            </p>
          </div>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              void runReactionSearch(reactionQuery, reactionAge, reactionSex);
            }}
            className="grid grid-cols-1 gap-3 md:grid-cols-5"
          >
            <div className="md:col-span-2">
              <label className="mb-1 block text-xs font-medium text-[#475569]">
                Keluhan / Efek Samping (MedDRA / ID)
              </label>
              <input
                type="text"
                value={reactionQuery}
                onChange={(e) => setReactionQuery(e.target.value)}
                placeholder="Contoh: Insomnia, Nausea, Mual, Rash"
                className="w-full rounded border border-[#E2E8F0] px-3 py-2 text-sm text-[#0F172A] focus:border-[#0F766E] focus:outline-none"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-[#475569]">
                Kelompok Usia
              </label>
              <select
                value={reactionAge}
                onChange={(e) => setReactionAge(e.target.value)}
                className="w-full rounded border border-[#E2E8F0] bg-[#FFFFFF] px-3 py-2 text-sm text-[#0F172A]"
              >
                <option value="">Semua Usia</option>
                <option value="anak">Anak (&lt;18 thn)</option>
                <option value="dewasa">Dewasa (18-59 thn)</option>
                <option value="lansia">Lansia (&gt;=60 thn)</option>
              </select>
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-[#475569]">
                Jenis Kelamin
              </label>
              <select
                value={reactionSex}
                onChange={(e) => setReactionSex(e.target.value)}
                className="w-full rounded border border-[#E2E8F0] bg-[#FFFFFF] px-3 py-2 text-sm text-[#0F172A]"
              >
                <option value="">Semua</option>
                <option value="laki-laki">Laki-laki</option>
                <option value="perempuan">Perempuan</option>
              </select>
            </div>
            <div className="flex items-end">
              <button
                type="submit"
                className="w-full rounded bg-[#0F766E] px-4 py-2 text-sm font-medium text-[#FFFFFF] hover:bg-[#0D655E]"
              >
                Cari Pemicu
              </button>
            </div>
          </form>

          <div className="flex flex-wrap gap-1.5">
            {QUICK_REACTIONS.map((rx) => (
              <button
                key={rx}
                type="button"
                onClick={() => {
                  setReactionQuery(rx);
                  void runReactionSearch(rx, reactionAge, reactionSex);
                }}
                className="rounded border border-[#E2E8F0] bg-[#FAFAFA] px-2.5 py-1 text-xs text-[#475569] hover:border-[#0F766E] hover:text-[#0F766E]"
              >
                {rx}
              </button>
            ))}
          </div>

          {reactionError && <p className="text-sm text-[#B91C1C]">{reactionError}</p>}

          <div className="overflow-x-auto rounded border border-[#E2E8F0]">
            <table className="w-full border-collapse text-left text-xs">
              <thead>
                <tr className="border-b border-[#E2E8F0] bg-[#FAFAFA] text-[#475569]">
                  <th className="px-3 py-2.5">Obat Terlapor</th>
                  <th className="px-3 py-2.5">Istilah MedDRA</th>
                  <th className="px-3 py-2.5">Laporan FAERS</th>
                  <th className="px-3 py-2.5">Serius / Fatal</th>
                  <th className="px-3 py-2.5">Skor Keamanan</th>
                  <th className="px-3 py-2.5">Tautan Ontologi</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E2E8F0]">
                {!reactionLoading && reactionHits.length === 0 && (
                  <tr>
                    <td colSpan={6} className="px-4 py-6 text-center text-[#475569]">
                      Tidak ditemukan laporan untuk keluhan dan filter demografis tersebut.
                    </td>
                  </tr>
                )}
                {reactionHits.map((hit) => (
                  <tr key={`${hit.drug_id}-${hit.effect}`} className="hover:bg-[#FAFAFA]">
                    <td className="px-3 py-2.5">
                      <button
                        type="button"
                        onClick={() => onSelectDrug(hit.drug_id)}
                        className="font-semibold text-[#0F766E] hover:underline"
                      >
                        {hit.drug_name}
                      </button>
                      {hit.stratum_info && (
                        <span className="ml-2 rounded border border-[#E2E8F0] bg-[#FFFFFF] px-1.5 py-0.5 text-[10px] capitalize text-[#475569]">
                          {hit.stratum_info}
                        </span>
                      )}
                    </td>
                    <td className="px-3 py-2.5 text-[#0F172A]">
                      {hit.effect}
                      {hit.id_label ? ` (${hit.id_label})` : ""}
                    </td>
                    <td className="px-3 py-2.5 font-mono font-semibold">{hit.report_count}</td>
                    <td className="px-3 py-2.5 font-mono text-[#475569]">
                      {hit.serious_count} / {hit.death_count}
                    </td>
                    <td className="px-3 py-2.5 font-mono text-[#0F766E]">
                      {hit.empirical_safety_score != null ? `${hit.empirical_safety_score}/100` : "-"}
                    </td>
                    <td className="px-3 py-2.5">
                      <div className="flex gap-2">
                        {hit.meddra_uri && (
                          <a
                            href={hit.meddra_uri}
                            target="_blank"
                            rel="noreferrer"
                            className="text-[#0F766E] hover:underline"
                          >
                            MedDRA
                          </a>
                        )}
                        {hit.wikidata_uri && (
                          <a
                            href={hit.wikidata_uri}
                            target="_blank"
                            rel="noreferrer"
                            className="text-[#475569] hover:text-[#0F766E] hover:underline"
                          >
                            Wikidata
                          </a>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {/* MODE 3: MULTI-DRUG INTERACTION & POLYPHARMACY CHECKER */}
      {mode === "checker" && (
        <section className="space-y-4 rounded-md border border-[#E2E8F0] bg-[#FFFFFF] p-6">
          <div>
            <p className="text-xs font-semibold uppercase tracking-wide text-[#0F766E]">
              DrugBank-Style Interaction & Polypharmacy Checker
            </p>
            <h2 className="mt-1 text-lg font-semibold text-[#0F172A]">
              Periksa Interaksi Klinis & Risiko Polifarmasi Multi-Obat
            </h2>
            <p className="mt-1 text-xs text-[#475569]">
              Mengecek kombinasi silang berdasarkan relasi resmi IONI BPOM, OpenFDA Drug Label (SPL), serta sinyal polifarmasi serius OpenFDA FAERS.
            </p>
          </div>

          <form onSubmit={addCheckerDrug} className="flex flex-wrap gap-2">
            <input
              type="text"
              value={checkerInput}
              onChange={(e) => setCheckerInput(e.target.value)}
              placeholder="Tambah nama obat atau ID (mis. furosemide, valsartan, omeprazole)"
              className="flex-1 rounded border border-[#E2E8F0] px-3 py-2 text-sm text-[#0F172A] focus:border-[#0F766E] focus:outline-none"
            />
            <button
              type="submit"
              className="rounded border border-[#0F766E] bg-[#FFFFFF] px-4 py-2 text-sm font-medium text-[#0F766E] hover:bg-[#0F766E] hover:text-[#FFFFFF]"
            >
              Tambah Obat
            </button>
            <button
              type="button"
              onClick={() => void runInteractionCheck(checkerDrugs)}
              disabled={checkerLoading || checkerDrugs.length < 2}
              className="rounded bg-[#0F766E] px-4 py-2 text-sm font-medium text-[#FFFFFF] hover:bg-[#0D655E] disabled:opacity-50"
            >
              {checkerLoading ? "Memeriksa..." : "Cek Interaksi"}
            </button>
          </form>

          <div className="flex flex-wrap items-center gap-2">
            {checkerDrugs.map((d) => (
              <span
                key={d}
                className="inline-flex items-center gap-1.5 rounded border border-[#E2E8F0] bg-[#FAFAFA] px-2.5 py-1 text-xs font-medium text-[#0F172A]"
              >
                {d}
                <button
                  type="button"
                  onClick={() => setCheckerDrugs((prev) => prev.filter((x) => x !== d))}
                  className="text-[#475569] hover:text-[#B91C1C]"
                >
                  x
                </button>
              </span>
            ))}
          </div>

          {checkerError && <p className="text-sm text-[#B91C1C]">{checkerError}</p>}

          {checkerAskResult && (
            <div className="rounded border border-[#E2E8F0] bg-[#FAFAFA] p-3 text-xs">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-mono font-semibold text-[#0F172A]">
                  SPARQL ASK ({checkerAskResult.drug_a} &harr; {checkerAskResult.drug_b}):
                </span>
                <span
                  className={`rounded border px-2 py-0.5 font-mono text-[11px] font-medium ${
                    checkerAskResult.has_recorded_interaction
                      ? "border-[#B91C1C] bg-[#FFFFFF] text-[#B91C1C]"
                      : "border-[#0F766E] bg-[#FFFFFF] text-[#0F766E]"
                  }`}
                >
                  {checkerAskResult.has_recorded_interaction ? "TRUE (Tercatat)" : "FALSE (Belum Tercatat)"}
                </span>
              </div>
              <p className="mt-1.5 leading-relaxed text-[#475569]">
                {checkerAskResult.open_world_note}
              </p>
            </div>
          )}

          {checkerHasRun && !checkerLoading && checkerFindings.length === 0 && (
            <div className="rounded border border-[#E2E8F0] bg-[#FAFAFA] p-4 text-sm text-[#0F766E]">
              Tidak ditemukan interaksi klinis atau pola polifarmasi serius tercatat antar obat yang dipilih pada Knowledge Graph saat ini.
            </div>
          )}

          {checkerFindings.length > 0 && (
            <ul className="space-y-3">
              {checkerFindings.map((f, idx) => (
                <li
                  key={`${f.drug_a_id}-${f.drug_b_id}-${f.kind}-${idx}`}
                  className="rounded border border-[#E2E8F0] bg-[#FAFAFA] p-4 text-sm"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-semibold text-[#0F172A]">
                        {f.drug_a_name} + {f.drug_b_name}
                      </span>
                      <span className="rounded border border-[#B91C1C] bg-[#FFFFFF] px-2 py-0.5 text-[11px] font-medium text-[#B91C1C]">
                        {f.severity}
                      </span>
                      <span className="rounded border border-[#E2E8F0] bg-[#FFFFFF] px-2 py-0.5 text-[11px] text-[#475569]">
                        {f.kind === "clinical_interaction"
                          ? f.source
                          : `Polifarmasi FAERS (${f.role_pattern})`}
                      </span>
                    </div>
                  </div>
                  <p className="mt-1.5 text-xs leading-relaxed text-[#475569]">
                    {f.description}
                  </p>
                  {f.kind === "faers_polypharmacy" && (
                    <p className="mt-1 font-mono text-[11px] text-[#475569]">
                      Co-report: {f.co_report_count ?? 0} | Rawat inap: {f.hospitalization_count ?? 0} | Fatal: {f.death_count ?? 0}
                      {f.top_reactions.length > 0 ? ` | Reaksi: ${f.top_reactions.join(", ")}` : ""}
                    </p>
                  )}
                </li>
              ))}
            </ul>
          )}
        </section>
      )}
    </div>
  );
}
