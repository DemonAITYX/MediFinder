import { useEffect, useRef, useState } from "react";
import {
  ChevronLeft,
  ChevronRight,
  ExternalLink,
  LayoutGrid,
  Plus,
  Search,
  Sparkles,
  Table2,
  X,
} from "lucide-react";
import {
  InteractionIllustration,
  SideEffectIllustration,
} from "../components/MediFinderArtwork";
import {
  askDrugInteraction,
  checkMultiDrugInteractions,
  getTaxonomyGroups,
  searchByReaction,
  searchDrugs,
  suggestDrugs,
} from "../services/api";
import type {
  DrugSearchItem,
  DrugSuggestItem,
  InteractionAskData,
  InteractionCheckFinding,
  PaginationMeta,
  ReactionDrugHit,
  TherapeuticGroupItem,
} from "../types/drug";
import {
  DEFAULT_SEARCH_PARAMS,
  type CatalogRouteParams,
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
  "Hipertensi",
  "Diabetes Melitus Tipe 2",
  "Rinitis Alergi",
  "GERD",
  "Nyeri Sendi",
  "Batuk Berdahak",
  "Asam Urat",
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

const SOURCE_TABS = [
  { value: "ID", label: "Katalog Indonesia (IONI + SPL)" },
  { value: "IONI-ID", label: "Kurasi IONI + HET" },
  { value: "FDA-SPL-ID", label: "Lokalisasi OpenFDA SPL" },
  { value: "OpenFDA", label: "OpenFDA Global" },
  { value: "ALL", label: "Semua (IONI + OpenFDA)" },
];

function formatIdr(value: number | null): string {
  if (value === null || Number.isNaN(value)) return "-";
  return new Intl.NumberFormat("id-ID", {
    style: "currency",
    currency: "IDR",
    maximumFractionDigits: 0,
  }).format(value);
}

function formatNum(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "0";
  return value.toLocaleString("id-ID");
}

function getCategoryStyle(category: string | null): string {
  if (!category) return "bg-[#F1F5F9] text-[#334155]";
  if (category.includes("FDA Rx")) return "bg-[#FEF3C7] text-[#92400E]";
  if (category.includes("FDA OTC")) return "bg-[#D5E8DD] text-[#123826]";
  if (category.includes("Terbatas")) return "bg-[#DBEAFE] text-[#1E40AF]";
  if (category.includes("Obat Bebas")) return "bg-[#DCFCE7] text-[#166534]";
  if (category.includes("Obat Keras")) return "bg-[#FEE2E2] text-[#991B1B]";
  return "bg-[#F1F5F9] text-[#334155]";
}

function getSeverityBadgeClass(severity: string): string {
  const s = severity.toLowerCase();
  if (s.includes("kontra")) return "bg-[#991B1B] text-[#FFFFFF]";
  if (s.includes("berat") || s.includes("mayor") || s.includes("major")) {
    return "border border-[#FDBA74] bg-[#FFEDD5] text-[#9A3412]";
  }
  if (s.includes("sedang") || s.includes("moderat")) {
    return "border border-[#FDE047] bg-[#FEF9C3] text-[#854D0E]";
  }
  return "border border-[#CBD5E1] bg-[#F1F5F9] text-[#475569]";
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

  // Input teks lokal disinkronkan dengan routeParams
  const [queryText, setQueryText] = useState(routeParams.q);
  const [indicationFilter, setIndicationFilter] = useState(routeParams.indication);
  const [atcInput, setAtcInput] = useState(routeParams.atc);
  const [taxonomyGroups, setTaxonomyGroups] = useState<TherapeuticGroupItem[]>([]);
  const [pagination, setPagination] = useState<PaginationMeta | null>(null);
  const [viewMode, setViewMode] = useState<"cards" | "table">("cards");
  const [drugs, setDrugs] = useState<DrugSearchItem[]>([]);
  const [catalogFuzzyMatched, setCatalogFuzzyMatched] = useState(false);
  const [catalogCorrectedTerms, setCatalogCorrectedTerms] = useState<string[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [refreshNonce, setRefreshNonce] = useState(0);

  // Mode 2: Pencarian Efek Samping (FAERS + MedDRA + Demografi)
  const [reactionQuery, setReactionQuery] = useState("Nausea");
  const [reactionAppliedQuery, setReactionAppliedQuery] = useState("Nausea");
  const [reactionAge, setReactionAge] = useState("");
  const [reactionSex, setReactionSex] = useState("");
  const [reactionAppliedAge, setReactionAppliedAge] = useState("");
  const [reactionAppliedSex, setReactionAppliedSex] = useState("");
  const [reactionHits, setReactionHits] = useState<ReactionDrugHit[]>([]);
  const [reactionFuzzyMatched, setReactionFuzzyMatched] = useState(false);
  const [reactionCorrectedTerms, setReactionCorrectedTerms] = useState<string[]>([]);
  const [reactionLoading, setReactionLoading] = useState(false);
  const [reactionError, setReactionError] = useState<string | null>(null);
  const reactionReqIdRef = useRef(0);

  // Mode 3: Cek Interaksi & Polifarmasi
  const [checkerInput, setCheckerInput] = useState("");
  const [checkerSuggestions, setCheckerSuggestions] = useState<DrugSuggestItem[]>([]);
  const [checkerSuggestFuzzy, setCheckerSuggestFuzzy] = useState(false);
  const [checkerDropdownOpen, setCheckerDropdownOpen] = useState(false);
  const [checkerActiveIdx, setCheckerActiveIdx] = useState(-1);
  const checkerBoxRef = useRef<HTMLDivElement>(null);
  const [checkerDrugs, setCheckerDrugs] = useState<string[]>([
    "ibuprofen-400mg",
    "captopril-25mg",
  ]);
  const [checkerCheckedCount, setCheckerCheckedCount] = useState(0);
  const [checkerFindings, setCheckerFindings] = useState<InteractionCheckFinding[]>([]);
  const [checkerAskResult, setCheckerAskResult] = useState<InteractionAskData | null>(null);
  const [checkerLoading, setCheckerLoading] = useState(false);
  const [checkerError, setCheckerError] = useState<string | null>(null);
  const [checkerHasRun, setCheckerHasRun] = useState(false);
  const checkerReqIdRef = useRef(0);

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
    setAtcInput(routeParams.atc);
  }, [routeParams.atc]);

  // Live debounced search untuk Katalog Obat (mengetik langsung memperbarui hasil)
  useEffect(() => {
    if (mode !== "catalog") return;
    const nextQ = queryText.trim();
    const nextIndication = indicationFilter.trim();
    const nextAtc = atcInput.trim().toUpperCase();
    if (
      nextQ === routeParams.q &&
      nextIndication === routeParams.indication &&
      nextAtc === routeParams.atc
    ) {
      return;
    }

    const timer = window.setTimeout(() => {
      onRouteParamsChange(
        {
          ...routeParams,
          mode: "catalog",
          q: nextQ,
          indication: nextIndication,
          atc: nextAtc,
          page: 1,
        },
        { replace: true }
      );
    }, 280);

    return () => window.clearTimeout(timer);
  }, [
    mode,
    queryText,
    indicationFilter,
    atcInput,
    routeParams,
    onRouteParamsChange,
  ]);

  useEffect(() => {
    if (mode !== "catalog") return;

    const controller = new AbortController();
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
          signal: controller.signal,
        });
        if (cancelled) return;
        setDrugs(result.data);
        setPagination(result.pagination ?? null);
        setCatalogFuzzyMatched(Boolean(result.fuzzy_matched));
        setCatalogCorrectedTerms(result.corrected_terms ?? []);
      } catch (err) {
        if (cancelled || (err as Error).name === "AbortError") return;
        setError(
          err instanceof Error
            ? err.message
            : "Gagal mengambil data katalog obat dari server."
        );
        setDrugs([]);
        setPagination(null);
        setCatalogFuzzyMatched(false);
        setCatalogCorrectedTerms([]);
      } finally {
        if (!cancelled) {
          setLoading(false);
        }
      }
    };

    void loadCatalog();
    return () => {
      cancelled = true;
      controller.abort();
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
    const cleaned = q.trim();
    if (!cleaned) {
      setReactionError("Masukkan keluhan atau istilah efek samping terlebih dahulu.");
      return;
    }
    if (cleaned.length < 2) {
      setReactionError("Masukkan minimal 2 karakter untuk mencari efek samping.");
      return;
    }
    const reqId = ++reactionReqIdRef.current;
    setReactionAppliedQuery(cleaned);
    setReactionAppliedAge(age);
    setReactionAppliedSex(sex);
    setReactionLoading(true);
    setReactionError(null);
    try {
      const res = await searchByReaction({
        q: cleaned,
        ageGroup: age || undefined,
        sex: sex || undefined,
        limit: 40,
      });
      if (reqId !== reactionReqIdRef.current) return;
      setReactionHits(res.data);
      setReactionFuzzyMatched(Boolean(res.fuzzy_matched));
      setReactionCorrectedTerms(res.corrected_terms ?? []);
    } catch (err) {
      if (reqId !== reactionReqIdRef.current) return;
      setReactionError(
        err instanceof Error ? err.message : "Gagal mencari obat pemicu efek samping."
      );
      setReactionHits([]);
      setReactionFuzzyMatched(false);
      setReactionCorrectedTerms([]);
    } finally {
      if (reqId === reactionReqIdRef.current) {
        setReactionLoading(false);
      }
    }
  };

  useEffect(() => {
    const activeTerm = reactionQuery.trim() || reactionAppliedQuery.trim();
    if (mode === "reaction" && activeTerm.length >= 2) {
      void runReactionSearch(activeTerm, reactionAge, reactionSex);
    }
  }, [mode, reactionAge, reactionSex]);

  // Live debounced search untuk Efek Samping saat mengetik
  useEffect(() => {
    if (mode !== "reaction") return;
    const cleaned = reactionQuery.trim();
    if (cleaned.length < 2 || cleaned === reactionAppliedQuery) return;
    const timer = window.setTimeout(() => {
      void runReactionSearch(cleaned, reactionAge, reactionSex);
    }, 350);
    return () => window.clearTimeout(timer);
  }, [mode, reactionQuery, reactionAppliedQuery, reactionAge, reactionSex]);

  // Autocomplete obat untuk input Cek Interaksi
  useEffect(() => {
    if (mode !== "checker") return;
    const trimmed = checkerInput.trim();
    if (trimmed.length < 2) {
      setCheckerSuggestions([]);
      setCheckerSuggestFuzzy(false);
      setCheckerActiveIdx(-1);
      return;
    }
    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      try {
        const res = await suggestDrugs({
          q: trimmed,
          source: "ALL",
          limit: 6,
          signal: controller.signal,
        });
        setCheckerSuggestions(res.data);
        setCheckerSuggestFuzzy(Boolean(res.fuzzy_matched));
        setCheckerActiveIdx(-1);
      } catch (err) {
        if ((err as Error).name !== "AbortError") {
          setCheckerSuggestions([]);
          setCheckerSuggestFuzzy(false);
        }
      }
    }, 200);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [mode, checkerInput]);

  useEffect(() => {
    const handleClickOutside = (event: MouseEvent) => {
      if (
        checkerBoxRef.current &&
        !checkerBoxRef.current.contains(event.target as Node)
      ) {
        setCheckerDropdownOpen(false);
      }
    };
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  const runInteractionCheck = async (ids: string[]) => {
    if (ids.length < 2) {
      setCheckerError(
        "Tambahkan minimal 2 obat ke daftar uji sebelum memeriksa interaksi."
      );
      return;
    }
    if (ids.length > 10) {
      setCheckerError("Maksimal 10 obat yang dapat diperiksa sekaligus.");
      return;
    }
    const reqId = ++checkerReqIdRef.current;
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
      if (reqId !== checkerReqIdRef.current) return;
      setCheckerFindings(res.data.findings);
      setCheckerAskResult(askRes ? askRes.data : null);
      setCheckerCheckedCount(ids.length);
      setCheckerHasRun(true);
    } catch (err) {
      if (reqId !== checkerReqIdRef.current) return;
      setCheckerError(
        err instanceof Error ? err.message : "Gagal memeriksa interaksi obat."
      );
      setCheckerFindings([]);
      setCheckerAskResult(null);
    } finally {
      if (reqId === checkerReqIdRef.current) {
        setCheckerLoading(false);
      }
    }
  };

  useEffect(() => {
    if (mode === "checker" && !checkerHasRun && checkerDrugs.length >= 2) {
      void runInteractionCheck(checkerDrugs);
    }
  }, [mode]);

  const applyCatalogFilters = () => {
    const nextQ = queryText.trim();
    const nextIndication = indicationFilter.trim();
    const nextAtc = atcInput.trim().toUpperCase();
    const isUnchanged =
      nextQ === routeParams.q &&
      nextIndication === routeParams.indication &&
      nextAtc === routeParams.atc &&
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
      atc: nextAtc,
      page: 1,
    });
  };

  const handleCatalogSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    applyCatalogFilters();
  };

  const handleReset = () => {
    setQueryText("");
    setIndicationFilter("");
    setAtcInput("");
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

  const addCheckerDrugValue = (rawVal: string) => {
    const val = rawVal.trim();
    if (!val) return;
    if (val.length < 2) {
      setCheckerError("Masukkan minimal 2 karakter untuk nama atau ID obat.");
      return;
    }
    if (checkerDrugs.some((d) => d.toLowerCase() === val.toLowerCase())) {
      setCheckerInput("");
      setCheckerDropdownOpen(false);
      setCheckerError(`Obat '${val}' sudah ada di daftar uji.`);
      return;
    }
    if (checkerDrugs.length >= 10) {
      setCheckerError("Maksimal 10 obat yang dapat diperiksa sekaligus.");
      return;
    }
    setCheckerDrugs((prev) => [...prev, val]);
    setCheckerInput("");
    setCheckerSuggestions([]);
    setCheckerDropdownOpen(false);
    setCheckerActiveIdx(-1);
    setCheckerError(null);
    setCheckerHasRun(false);
    setCheckerFindings([]);
    setCheckerAskResult(null);
  };

  const addCheckerDrug = (e: React.FormEvent) => {
    e.preventDefault();
    if (
      checkerDropdownOpen &&
      checkerActiveIdx >= 0 &&
      checkerSuggestions[checkerActiveIdx]
    ) {
      addCheckerDrugValue(checkerSuggestions[checkerActiveIdx].id);
      return;
    }
    addCheckerDrugValue(checkerInput);
  };

  const reactionStrataParts: string[] = [];
  if (reactionAppliedAge === "anak") reactionStrataParts.push("Anak (<18 thn)");
  if (reactionAppliedAge === "dewasa") reactionStrataParts.push("Dewasa (18-59 thn)");
  if (reactionAppliedAge === "lansia") reactionStrataParts.push("Lansia (>=60 thn)");
  if (reactionAppliedSex === "laki-laki") reactionStrataParts.push("Laki-laki");
  if (reactionAppliedSex === "perempuan") reactionStrataParts.push("Perempuan");

  const pairCount =
    checkerCheckedCount >= 2
      ? (checkerCheckedCount * (checkerCheckedCount - 1)) / 2
      : 0;

  return (
    <div className="flex flex-col bg-[#F2F6F3] text-[#0F172A]">
      {/* ================================================================= */}
      {/* MODE 1: KATALOG OBAT                                              */}
      {/* ================================================================= */}
      {mode === "catalog" && (
        <>
          <section className="overflow-hidden border-b-4 border-[#F2784B] bg-[#1A4B36]">
            <div className="mx-auto flex w-full max-w-[1200px] flex-wrap items-center justify-between gap-8 px-6 pb-11 pt-12">
              <div className="flex min-w-0 flex-[1_1_560px] flex-col gap-5">
                <div className="flex flex-col gap-3">
                  <h1 className="text-[clamp(36px,5vw,52px)] font-bold leading-[1.05] tracking-[-0.02em] text-[#FFFFFF]">
                    Katalog <span className="text-[#F2784B]">Obat</span>
                  </h1>
                  <span
                    aria-hidden="true"
                    className="block h-1 w-14 rounded-sm bg-[#F2784B]"
                  />
                  <p className="max-w-[600px] text-lg font-medium leading-[1.5] text-[#D5E8DD]">
                    Satu pencarian untuk monograf{" "}
                    <strong className="font-bold text-[#FFFFFF]">
                      IONI BPOM
                    </strong>
                    ,{" "}
                    <strong className="font-bold text-[#FFFFFF]">
                      Farmaplus Kemenkes
                    </strong>
                    , dan{" "}
                    <strong className="font-bold text-[#FFFFFF]">
                      OpenFDA
                    </strong>{" "}
                    dalam satu Knowledge Graph.
                  </p>
                </div>

                <form
                  onSubmit={handleCatalogSubmit}
                  className="flex flex-wrap gap-2.5"
                >
                  <label htmlFor="catalog-q" className="sr-only">
                    Nama obat, merek, kode UNII, kode ATC, atau mekanisme kerja
                  </label>
                  <div className="relative flex min-w-0 flex-[1_1_280px]">
                    <Search
                      aria-hidden="true"
                      className="pointer-events-none absolute left-4 top-[18px] h-5 w-5 text-[#475569]"
                    />
                    <input
                      id="catalog-q"
                      type="text"
                      value={queryText}
                      onChange={(e) => setQueryText(e.target.value)}
                      placeholder="Nama obat, merek, zat aktif, kode UNII/ATC, atau mekanisme kerja"
                      className="h-14 w-full rounded-lg border border-[#FFFFFF] bg-[#FFFFFF] pl-[46px] pr-11 text-base text-[#0F172A] placeholder:text-[#64748B] focus:outline-none"
                    />
                    {queryText && (
                      <button
                        type="button"
                        aria-label="Hapus kata kunci katalog"
                        onClick={() => setQueryText("")}
                        className="absolute right-2 top-2 inline-flex h-10 w-10 items-center justify-center rounded-md text-[#64748B] hover:bg-[#F1F5F9] hover:text-[#0F172A]"
                      >
                        <X className="h-4 w-4" />
                      </button>
                    )}
                  </div>
                  <button
                    type="submit"
                    className="inline-flex h-14 items-center justify-center gap-2 rounded-lg border border-[#F2784B] bg-[#F2784B] px-7 text-base font-bold text-[#FFFFFF] hover:bg-[#E4673A]"
                  >
                    Cari Obat
                  </button>
                </form>

                <div className="flex flex-col gap-2">
                  <span
                    id="catalog-pintasan"
                    className="text-[13px] font-semibold uppercase tracking-[0.04em] text-[#D5E8DD]"
                  >
                    Pintasan indikasi populer
                  </span>
                  <div
                    role="group"
                    aria-labelledby="catalog-pintasan"
                    className="flex flex-wrap gap-2"
                  >
                    {QUICK_INDICATIONS.map((ind) => {
                      const active =
                        indicationFilter.toLowerCase() === ind.toLowerCase();
                      return (
                        <button
                          key={ind}
                          type="button"
                          aria-pressed={active}
                          onClick={() => {
                            const nextInd = active ? "" : ind;
                            setIndicationFilter(nextInd);
                            onRouteParamsChange({
                              ...routeParams,
                              mode: "catalog",
                              q: queryText.trim(),
                              indication: nextInd,
                              atc: atcInput.trim().toUpperCase(),
                              page: 1,
                            });
                          }}
                          className={`min-h-[44px] rounded-full px-4 text-sm ${
                            active
                              ? "border border-[#FFFFFF] bg-[#FFFFFF] font-bold text-[#1A4B36]"
                              : "border border-[#8FB5A1] bg-transparent font-medium text-[#FFFFFF] hover:bg-[#235C43]"
                          }`}
                        >
                          {ind}
                        </button>
                      );
                    })}
                  </div>
                </div>
              </div>

              {/* Ilustrasi kaca pembesar kapsul (Desain Albariqi) */}
              <div
                aria-hidden="true"
                className="hidden flex-[0_1_340px] justify-center lg:flex"
              >
                <svg width="320" height="280" viewBox="0 0 320 280">
                  <circle cx="170" cy="140" r="130" fill="#235C43" />
                  <circle cx="170" cy="140" r="92" fill="#2C6B50" />
                  <circle cx="48" cy="52" r="14" fill="#F2784B" />
                  <circle cx="288" cy="226" r="10" fill="#D5E8DD" />
                  <circle cx="40" cy="214" r="7" fill="#D5E8DD" />
                  <g transform="rotate(-38 160 130)">
                    <path
                      d="M118 96 h42 v68 h-42 a34 34 0 0 1 0 -68z"
                      fill="#F2784B"
                    />
                    <path
                      d="M160 96 h42 a34 34 0 0 1 0 68 h-42z"
                      fill="#FFFFFF"
                    />
                    <rect
                      x="126"
                      y="106"
                      width="8"
                      height="30"
                      rx="4"
                      fill="#FFFFFF"
                      opacity="0.55"
                    />
                  </g>
                  <circle
                    cx="160"
                    cy="130"
                    r="82"
                    fill="none"
                    stroke="#FFFFFF"
                    strokeWidth="9"
                  />
                  <line
                    x1="218"
                    y1="190"
                    x2="266"
                    y2="238"
                    stroke="#FFFFFF"
                    strokeWidth="14"
                    strokeLinecap="round"
                  />
                </svg>
              </div>
            </div>
          </section>

          <main className="mx-auto flex w-full max-w-[1200px] flex-col gap-7 px-6 pb-24 pt-8">
            <div className="flex flex-col items-start gap-6 lg:flex-row">
              {/* SIDEBAR FILTER */}
              <aside
                aria-label="Filter lanjutan"
                className="flex w-full flex-col gap-[18px] rounded-lg border border-[#E2E8F0] bg-[#FFFFFF] p-5 lg:w-[280px] lg:flex-none"
              >
                <h2 className="text-xl font-bold tracking-[-0.01em] text-[#1A4B36]">
                  Filter
                </h2>

                <div className="flex flex-col gap-1.5">
                  <label
                    htmlFor="filter-indication"
                    className="text-sm font-semibold text-[#0F172A]"
                  >
                    Indikasi atau keluhan
                  </label>
                  <input
                    id="filter-indication"
                    type="text"
                    value={indicationFilter}
                    onChange={(e) => setIndicationFilter(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") {
                        e.preventDefault();
                        applyCatalogFilters();
                      }
                    }}
                    placeholder="Contoh: Demam, GERD"
                    className="h-[44px] w-full rounded-md border border-[#CBD5E1] bg-[#FFFFFF] px-3 text-[15px] text-[#0F172A] placeholder:text-[#64748B]"
                  />
                </div>

                <div className="flex flex-col gap-1.5">
                  <label
                    htmlFor="filter-atc"
                    className="text-sm font-semibold text-[#0F172A]"
                  >
                    Prefix kode ATC
                  </label>
                  <input
                    id="filter-atc"
                    type="text"
                    value={atcInput}
                    onChange={(e) => setAtcInput(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") {
                        e.preventDefault();
                        applyCatalogFilters();
                      }
                    }}
                    placeholder="Contoh: M01A"
                    className="h-[44px] w-full rounded-md border border-[#CBD5E1] bg-[#FFFFFF] px-3 font-mono text-[15px] text-[#0F172A] placeholder:text-[#64748B]"
                  />
                </div>

                <div className="flex flex-col gap-1.5">
                  <label
                    htmlFor="filter-category"
                    className="text-sm font-semibold text-[#0F172A]"
                  >
                    Golongan obat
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
                          atc: atcInput.trim().toUpperCase(),
                          category: e.target.value,
                          page: 1,
                        },
                        { replace: true }
                      )
                    }
                    className="h-[44px] w-full rounded-md border border-[#CBD5E1] bg-[#FFFFFF] px-3 text-[15px] text-[#0F172A]"
                  >
                    {DRUG_CATEGORIES.map((cat) => (
                      <option key={cat} value={cat}>
                        {cat}
                      </option>
                    ))}
                  </select>
                </div>

                {taxonomyGroups.length > 0 && selectedSource !== "OpenFDA" && (
                  <div className="flex flex-col gap-1.5">
                    <label
                      htmlFor="filter-group"
                      className="text-sm font-semibold text-[#0F172A]"
                    >
                      Grup terapi
                    </label>
                    <select
                      id="filter-group"
                      value={selectedGroup}
                      onChange={(e) =>
                        onRouteParamsChange(
                          {
                            ...routeParams,
                            q: queryText.trim(),
                            indication: indicationFilter.trim(),
                            atc: atcInput.trim().toUpperCase(),
                            group: e.target.value,
                            page: 1,
                          },
                          { replace: true }
                        )
                      }
                      className="h-[44px] w-full rounded-md border border-[#CBD5E1] bg-[#FFFFFF] px-3 text-[15px] text-[#0F172A]"
                    >
                      <option value="">Semua Grup Terapi</option>
                      {taxonomyGroups.map((grp) => (
                        <option key={grp.id} value={grp.id}>
                          {grp.label} ({grp.drug_count})
                        </option>
                      ))}
                    </select>
                  </div>
                )}

                <div className="flex flex-col gap-1.5">
                  <label
                    htmlFor="filter-sort"
                    className="text-sm font-semibold text-[#0F172A]"
                  >
                    Urutkan
                  </label>
                  <select
                    id="filter-sort"
                    value={sortBy}
                    onChange={(e) =>
                      onRouteParamsChange(
                        {
                          ...routeParams,
                          q: queryText.trim(),
                          indication: indicationFilter.trim(),
                          atc: atcInput.trim().toUpperCase(),
                          sort: e.target.value,
                          page: 1,
                        },
                        { replace: true }
                      )
                    }
                    className="h-[44px] w-full rounded-md border border-[#CBD5E1] bg-[#FFFFFF] px-3 text-[15px] text-[#0F172A]"
                  >
                    <option value="source_then_name">Prioritas Katalog ID</option>
                    <option value="safety_score">
                      Skor Keamanan Empiris (Tertinggi)
                    </option>
                    <option value="faers_reports">Laporan FAERS Terbanyak</option>
                    <option value="name">Nama A-Z</option>
                  </select>
                </div>

                {atcPrefix && (
                  <span className="inline-flex min-h-[44px] items-center gap-1 self-start rounded-full border border-[#B5D3C3] bg-[#EDF4F0] pl-3 pr-1 text-sm font-semibold text-[#123826]">
                    <span className="font-mono">ATC: {atcPrefix}*</span>
                    <button
                      type="button"
                      aria-label="Hapus filter ATC"
                      onClick={() => {
                        setAtcInput("");
                        onRouteParamsChange({
                          ...routeParams,
                          atc: "",
                          page: 1,
                        });
                      }}
                      className="inline-flex h-9 w-9 items-center justify-center text-[#123826] hover:text-[#991B1B]"
                    >
                      <X className="h-4 w-4" />
                    </button>
                  </span>
                )}

                <div className="flex flex-wrap gap-2.5">
                  <button
                    type="button"
                    onClick={applyCatalogFilters}
                    className="inline-flex h-[44px] flex-[1_1_120px] items-center justify-center rounded-md border border-[#1A4B36] bg-[#1A4B36] px-5 text-[15px] font-semibold text-[#FFFFFF] hover:bg-[#123826]"
                  >
                    Cari Obat
                  </button>
                  <button
                    type="button"
                    onClick={handleReset}
                    className="inline-flex h-[44px] flex-[1_1_80px] items-center justify-center rounded-md border border-[#CBD5E1] bg-[#FFFFFF] px-4 text-[15px] font-semibold text-[#0F172A] hover:bg-[#F1F5F9]"
                  >
                    Reset
                  </button>
                </div>
              </aside>

              {/* HASIL PENCARIAN */}
              <section
                aria-label="Hasil pencarian"
                className="flex min-w-0 w-full flex-1 flex-col gap-4"
              >
                {/* Tab Sumber Katalog */}
                <div
                  role="tablist"
                  aria-label="Sumber katalog"
                  className="flex gap-1 overflow-x-auto rounded-lg border border-[#E2E8F0] bg-[#FFFFFF] px-3"
                >
                  {SOURCE_TABS.map((t) => {
                    const active = selectedSource === t.value;
                    return (
                      <button
                        key={t.value}
                        type="button"
                        role="tab"
                        aria-selected={active}
                        onClick={() =>
                          onRouteParamsChange({
                            ...routeParams,
                            q: queryText.trim(),
                            indication: indicationFilter.trim(),
                            atc: atcInput.trim().toUpperCase(),
                            source: t.value,
                            group: t.value === "OpenFDA" ? "" : routeParams.group,
                            page: 1,
                          })
                        }
                        className={`min-h-[52px] whitespace-nowrap border-b-[3px] px-4 text-[15px] ${
                          active
                            ? "border-[#F2784B] font-bold text-[#1A4B36]"
                            : "border-transparent font-medium text-[#475569] hover:border-[#CBD5E1] hover:text-[#0F172A]"
                        }`}
                      >
                        {t.label}
                      </button>
                    );
                  })}
                </div>

                {/* Bar Info & Kontrol Tampilan */}
                <div className="flex flex-wrap items-center justify-between gap-4">
                  <div className="flex flex-col gap-0.5">
                    <p
                      aria-live="polite"
                      className="text-[15px] font-semibold text-[#0F172A]"
                    >
                      {loading
                        ? "Memuat katalog obat..."
                        : pagination && pagination.total > 0 && drugs.length > 0
                          ? `Menampilkan ${formatNum(pagination.offset + 1)}-${formatNum(
                              Math.min(
                                pagination.offset + drugs.length,
                                pagination.total
                              )
                            )} dari ${formatNum(pagination.total)} obat terindeks`
                          : pagination && pagination.total > 0 && drugs.length === 0
                            ? `Halaman di luar rentang (${formatNum(pagination.total)} obat terindeks)`
                            : drugs.length === 0
                              ? "Tidak ada hasil"
                              : `${formatNum(drugs.length)} obat ditemukan`}
                    </p>
                    <p className="text-sm text-[#475569]">
                      {pagination
                        ? `Halaman ${formatNum(pagination.page)} dari ${formatNum(
                            pagination.total_pages
                          )} - ${pageSize} obat per halaman`
                        : `${pageSize} obat per halaman`}
                    </p>
                  </div>

                  <div className="flex flex-wrap items-center gap-4">
                    <div className="flex items-center gap-2">
                      <label htmlFor="pp" className="text-sm text-[#475569]">
                        Per halaman
                      </label>
                      <select
                        id="pp"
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
                        className="h-[44px] w-[88px] rounded-md border border-[#CBD5E1] bg-[#FFFFFF] px-3 text-[15px] text-[#0F172A]"
                      >
                        <option value={24}>24</option>
                        <option value={36}>36</option>
                        <option value={72}>72</option>
                      </select>
                    </div>

                    <div
                      role="group"
                      aria-label="Mode tampilan"
                      className="inline-flex"
                    >
                      <button
                        type="button"
                        aria-pressed={viewMode === "cards"}
                        onClick={() => setViewMode("cards")}
                        className={`inline-flex h-[44px] items-center gap-2 rounded-l-md border px-4 text-sm font-semibold ${
                          viewMode === "cards"
                            ? "border-[#1A4B36] bg-[#1A4B36] text-[#FFFFFF]"
                            : "border-[#CBD5E1] bg-[#FFFFFF] text-[#0F172A]"
                        }`}
                      >
                        <LayoutGrid className="h-4 w-4" />
                        Kartu
                      </button>
                      <button
                        type="button"
                        aria-pressed={viewMode === "table"}
                        onClick={() => setViewMode("table")}
                        className={`inline-flex h-[44px] items-center gap-2 rounded-r-md border border-l-0 px-4 text-sm font-semibold ${
                          viewMode === "table"
                            ? "border-[#1A4B36] bg-[#1A4B36] text-[#FFFFFF]"
                            : "border-[#CBD5E1] bg-[#FFFFFF] text-[#0F172A]"
                        }`}
                      >
                        <Table2 className="h-4 w-4" />
                        Tabel
                      </button>
                    </div>
                  </div>
                </div>

                {error && (
                  <div className="rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-5 py-4 text-sm font-medium text-[#991B1B]">
                    {error}
                  </div>
                )}

                {!loading && !error && catalogFuzzyMatched && drugs.length > 0 && (
                  <div
                    role="status"
                    className="flex items-start gap-2.5 rounded-lg border border-[#FED7AA] bg-[#FFF7ED] px-4 py-3 text-sm text-[#9A3412]"
                  >
                    <Sparkles className="mt-0.5 h-4 w-4 flex-none" />
                    <div>
                      <span className="font-semibold">
                        Pencarian toleran salah ketik aktif.
                      </span>{" "}
                      Tidak ditemukan kecocokan persis untuk{" "}
                      <strong className="font-bold">
                        &ldquo;{routeParams.q || routeParams.indication}&rdquo;
                      </strong>
                      . Menampilkan hasil paling mirip
                      {catalogCorrectedTerms.length > 0
                        ? `: ${catalogCorrectedTerms.slice(0, 4).join(", ")}`
                        : "."}
                    </div>
                  </div>
                )}

                {!loading && drugs.length === 0 && !error && (
                  <div className="flex flex-col items-center gap-2 rounded-lg border border-[#E2E8F0] bg-[#FFFFFF] px-6 py-10 text-center">
                    <h2 className="text-xl font-bold text-[#1A4B36]">
                      Tidak ada obat yang cocok
                    </h2>
                    <p className="max-w-[480px] text-[15px] text-[#475569]">
                      Ubah kata kunci atau longgarkan filter golongan dan sumber
                      katalog, lalu coba lagi.
                    </p>
                    <button
                      type="button"
                      onClick={handleReset}
                      className="mt-2 inline-flex h-[44px] items-center justify-center rounded-md border border-[#CBD5E1] bg-[#FFFFFF] px-5 text-[15px] font-semibold text-[#0F172A] hover:bg-[#F1F5F9]"
                    >
                      Reset filter
                    </button>
                  </div>
                )}

                {/* VIEW KARTU (Desain Albariqi) */}
                {viewMode === "cards" && drugs.length > 0 && (
                  <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                    {drugs.map((drug) => {
                      const score = drug.empirical_safety_score;
                      const ringClass =
                        score !== null && score >= 80
                          ? "border-[#1A4B36]"
                          : "border-[#F2784B]";
                      const activeIngText =
                        drug.active_ingredients && drug.active_ingredients.length > 0
                          ? drug.active_ingredients.slice(0, 2).join(", ")
                          : null;
                      const classText =
                        drug.therapeutic_class ||
                        drug.pharmacologic_epc?.[0] ||
                        "-";

                      return (
                        <article
                          key={drug.id}
                          role="button"
                          tabIndex={0}
                          onClick={() => onSelectDrug(drug.id)}
                          onKeyDown={(e) => {
                            if (e.key === "Enter" || e.key === " ") {
                              e.preventDefault();
                              onSelectDrug(drug.id);
                            }
                          }}
                          className="flex cursor-pointer flex-col overflow-hidden rounded-lg border border-[#E2E8F0] bg-[#FFFFFF] hover:border-[#1A4B36]"
                        >
                          <div
                            className={`flex items-center justify-between gap-2 px-4 py-2.5 text-xs font-bold ${getCategoryStyle(
                              drug.drug_category
                            )}`}
                          >
                            <span>{drug.drug_category || "Monograf Obat"}</span>
                            <span className="font-medium">
                              {drug.catalog_source || "MediFinder"}
                            </span>
                          </div>

                          <div className="flex flex-1 flex-col gap-3.5 p-4">
                            <div className="flex items-start justify-between gap-3">
                              <div className="flex min-w-0 flex-col gap-1">
                                <h3 className="text-[19px] font-bold leading-[1.25] text-[#123826]">
                                  {drug.name}
                                </h3>
                                {drug.brand_names && drug.brand_names.length > 0 && (
                                  <p className="text-xs font-medium text-[#1A4B36]">
                                    Merek: {drug.brand_names.slice(0, 3).join(", ")}
                                  </p>
                                )}
                                {activeIngText && (
                                  <p className="text-sm text-[#475569]">
                                    {activeIngText}
                                  </p>
                                )}
                                <p className="text-[13px] leading-[1.5] text-[#475569]">
                                  {classText}
                                </p>
                              </div>

                              {score !== null && score !== undefined && (
                                <div className="flex flex-none flex-col items-center gap-1">
                                  <div
                                    className={`flex h-[60px] w-[60px] flex-col items-center justify-center rounded-full border-[5px] bg-[#FFFFFF] leading-none ${ringClass}`}
                                  >
                                    <span className="text-[19px] font-bold text-[#0F172A]">
                                      {score}
                                    </span>
                                    <span className="mt-0.5 text-[10px] text-[#475569]">
                                      /100
                                    </span>
                                  </div>
                                  <span className="text-[11px] text-[#475569]">
                                    Skor FAERS
                                  </span>
                                </div>
                              )}
                            </div>

                            {(drug.atc_code || drug.unii) && (
                              <div className="flex flex-wrap gap-1.5">
                                {drug.atc_code && (
                                  <span className="inline-flex items-baseline gap-1.5 rounded bg-[#EDF4F0] px-2 py-1 text-xs text-[#475569]">
                                    ATC{" "}
                                    <span className="font-mono font-medium text-[#0F172A]">
                                      {drug.atc_code}
                                    </span>
                                  </span>
                                )}
                                {drug.unii && (
                                  <span className="inline-flex items-baseline gap-1.5 rounded bg-[#EDF4F0] px-2 py-1 text-xs text-[#475569]">
                                    UNII{" "}
                                    <span className="font-mono font-medium text-[#0F172A]">
                                      {drug.unii}
                                    </span>
                                  </span>
                                )}
                              </div>
                            )}

                            {drug.indications.length > 0 && (
                              <div className="flex flex-wrap gap-1.5">
                                {drug.indications.slice(0, 3).map((ind) => (
                                  <span
                                    key={ind}
                                    className="rounded-full border border-[#CBD5E1] bg-[#FFFFFF] px-2.5 py-1 text-[13px] text-[#334155]"
                                  >
                                    {ind}
                                  </span>
                                ))}
                              </div>
                            )}

                            <div className="mt-auto flex items-center justify-between gap-3 border-t border-[#E2E8F0] pt-3">
                              <div className="flex flex-col gap-0.5">
                                <span className="text-xs text-[#475569]">
                                  {drug.het_price_idr
                                    ? "Estimasi HET"
                                    : "Laporan FAERS"}
                                </span>
                                <span className="text-[15px] font-bold text-[#0F172A]">
                                  {drug.het_price_idr
                                    ? formatIdr(drug.het_price_idr)
                                    : formatNum(drug.faers_report_count ?? 0)}
                                </span>
                              </div>
                              <span className="inline-flex min-h-[44px] items-center gap-1.5 rounded-md bg-[#1A4B36] px-3.5 text-sm font-semibold text-[#FFFFFF] hover:bg-[#123826]">
                                Buka DrugCard
                                <ChevronRight className="h-4 w-4" />
                              </span>
                            </div>
                          </div>
                        </article>
                      );
                    })}
                  </div>
                )}

                {/* VIEW TABEL (Desain Albariqi) */}
                {viewMode === "table" && drugs.length > 0 && (
                  <div className="overflow-x-auto rounded-lg border border-[#E2E8F0] bg-[#FFFFFF]">
                    <table className="w-full min-w-[920px] border-collapse text-left text-sm">
                      <thead>
                        <tr className="border-b border-[#E2E8F0] bg-[#EDF4F0] text-xs font-semibold uppercase tracking-[0.04em] text-[#475569]">
                          <th className="px-5 py-3">Obat</th>
                          <th className="px-4 py-3">Golongan</th>
                          <th className="px-4 py-3">Kelas farmakologi</th>
                          <th className="px-4 py-3">ATC</th>
                          <th className="px-4 py-3">UNII</th>
                          <th className="px-4 py-3">Indikasi</th>
                          <th className="px-4 py-3">Skor</th>
                          <th className="px-5 py-3">Monograf</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-[#E2E8F0]">
                        {drugs.map((drug) => (
                          <tr
                            key={drug.id}
                            role="button"
                            tabIndex={0}
                            onClick={() => onSelectDrug(drug.id)}
                            onKeyDown={(e) => {
                              if (e.key === "Enter" || e.key === " ") {
                                e.preventDefault();
                                onSelectDrug(drug.id);
                              }
                            }}
                            className="cursor-pointer hover:bg-[#EDF4F0]"
                          >
                            <td className="px-5 py-3.5">
                              <div className="text-[15px] font-bold text-[#123826]">
                                {drug.name}
                              </div>
                              <div className="text-xs text-[#475569]">
                                {drug.het_price_idr
                                  ? formatIdr(drug.het_price_idr)
                                  : `${formatNum(drug.faers_report_count ?? 0)} laporan FAERS`}
                              </div>
                            </td>
                            <td className="px-4 py-3.5">
                              <span
                                className={`inline-block rounded px-2 py-1.5 text-xs font-semibold leading-none ${getCategoryStyle(
                                  drug.drug_category
                                )}`}
                              >
                                {drug.drug_category || drug.catalog_source || "-"}
                              </span>
                            </td>
                            <td className="px-4 py-3.5 text-[#475569]">
                              {drug.therapeutic_class ||
                                drug.pharmacologic_epc?.[0] ||
                                "-"}
                            </td>
                            <td className="px-4 py-3.5 font-mono text-xs text-[#0F172A]">
                              {drug.atc_code || "-"}
                            </td>
                            <td className="px-4 py-3.5 font-mono text-xs text-[#0F172A]">
                              {drug.unii || "-"}
                            </td>
                            <td className="px-4 py-3.5 text-[#334155]">
                              {drug.indications.slice(0, 3).join(", ") || "-"}
                            </td>
                            <td className="px-4 py-3.5 font-bold text-[#0F172A]">
                              {drug.empirical_safety_score != null ? (
                                <>
                                  {drug.empirical_safety_score}
                                  <span className="font-medium text-[#475569]">
                                    /100
                                  </span>
                                </>
                              ) : (
                                "-"
                              )}
                            </td>
                            <td className="px-5 py-3.5 font-semibold text-[#1A4B36]">
                              Buka DrugCard
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}

                {/* PAGINATION */}
                {pagination && pagination.total_pages > 1 && (
                  <nav
                    aria-label="Navigasi halaman katalog"
                    className="flex flex-wrap items-center justify-center gap-2 pt-2"
                  >
                    <button
                      type="button"
                      disabled={!pagination.has_prev || loading}
                      onClick={() => handlePageChange(Math.max(1, page - 1))}
                      className="inline-flex h-[44px] items-center gap-1 rounded-md border border-[#CBD5E1] bg-[#FFFFFF] px-3 text-sm font-medium text-[#0F172A] hover:bg-[#EDF4F0] disabled:cursor-not-allowed disabled:text-[#64748B] disabled:opacity-60"
                    >
                      <ChevronLeft className="h-4 w-4" />
                      Sebelumnya
                    </button>
                    {getPageNumbers(pagination.page, pagination.total_pages).map(
                      (p, idx) =>
                        p === "..." ? (
                          <span
                            key={`ellipsis-${idx}`}
                            className="inline-flex h-[44px] min-w-[44px] items-center justify-center rounded-md border border-[#CBD5E1] bg-[#FFFFFF] px-3 text-sm text-[#475569]"
                          >
                            ...
                          </span>
                        ) : (
                          <button
                            key={p}
                            type="button"
                            disabled={loading}
                            aria-current={
                              p === pagination.page ? "page" : undefined
                            }
                            onClick={() => handlePageChange(p)}
                            className={`h-[44px] min-w-[44px] rounded-md border px-3 text-sm font-medium ${
                              p === pagination.page
                                ? "border-[#1A4B36] bg-[#1A4B36] text-[#FFFFFF]"
                                : "border-[#CBD5E1] bg-[#FFFFFF] text-[#0F172A] hover:bg-[#EDF4F0]"
                            }`}
                          >
                            {formatNum(p)}
                          </button>
                        )
                    )}
                    <button
                      type="button"
                      disabled={!pagination.has_next || loading}
                      onClick={() =>
                        handlePageChange(
                          Math.min(pagination.total_pages, page + 1)
                        )
                      }
                      className="inline-flex h-[44px] items-center gap-1 rounded-md border border-[#CBD5E1] bg-[#FFFFFF] px-3 text-sm font-medium text-[#0F172A] hover:bg-[#EDF4F0] disabled:cursor-not-allowed disabled:text-[#64748B] disabled:opacity-60"
                    >
                      Berikutnya
                      <ChevronRight className="h-4 w-4" />
                    </button>
                  </nav>
                )}
              </section>
            </div>

            <footer className="rounded-lg bg-[#1A4B36] px-6 py-5 text-[13px] leading-[1.6] text-[#D5E8DD]">
              Data katalog obat bersumber dari IONI BPOM, Farmaplus Kemenkes,
              OpenFDA Drug Label (SPL), dan OpenFDA FAERS. Skor Keamanan FAERS
              bersifat empiris dan tidak menggantikan konsultasi dengan tenaga
              kesehatan.
            </footer>
          </main>
        </>
      )}

      {/* ================================================================= */}
      {/* MODE 2: CARI PEMICU EFEK SAMPING (FAERS + MedDRA + Demografi)     */}
      {/* ================================================================= */}
      {mode === "reaction" && (
        <>
          <section className="overflow-hidden border-b-4 border-[#F2784B] bg-[#1A4B36]">
            <div className="mx-auto flex w-full max-w-[1200px] flex-col gap-6 px-6 pb-9 pt-8">
              <div className="flex flex-wrap items-center justify-between gap-6">
                <div className="flex min-w-0 flex-[1_1_520px] flex-col gap-3">
                  <h1 className="text-[clamp(34px,5vw,48px)] font-bold leading-[1.1] tracking-[-0.02em] text-[#FFFFFF]">
                    Cari Pemicu{" "}
                    <span className="text-[#F2784B]">Efek Samping</span>
                  </h1>
                  <span
                    aria-hidden="true"
                    className="block h-1 w-14 rounded-sm bg-[#F2784B]"
                  />
                  <p className="max-w-[640px] text-lg font-medium leading-[1.5] text-[#D5E8DD]">
                    Telusuri balik dari keluhan ke obat yang dilaporkan memicunya,
                    berdasarkan laporan{" "}
                    <strong className="font-bold text-[#FFFFFF]">
                      OpenFDA FAERS
                    </strong>{" "}
                    yang dipetakan ke istilah{" "}
                    <strong className="font-bold text-[#FFFFFF]">MedDRA</strong>.
                  </p>
                </div>

                {/* Ilustrasi 2D Efek Samping sejajar dengan tajuk hero */}
                <div
                  aria-hidden="true"
                  className="hidden flex-none items-center justify-center md:flex lg:pr-4"
                >
                  <SideEffectIllustration className="block h-auto w-[210px] lg:w-[244px]" />
                </div>
              </div>

              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  void runReactionSearch(reactionQuery, reactionAge, reactionSex);
                }}
                className="flex flex-col gap-5 rounded-lg border border-[#E2E8F0] bg-[#FFFFFF] p-6"
              >
                <div className="flex flex-col gap-1.5">
                  <label
                    htmlFor="reaction-q"
                    className="text-sm font-semibold text-[#0F172A]"
                  >
                    Keluhan atau efek samping (istilah MedDRA atau Bahasa
                    Indonesia)
                  </label>
                  <div className="relative">
                    <Search
                      aria-hidden="true"
                      className="pointer-events-none absolute left-3 top-[13px] h-[18px] w-[18px] text-[#475569]"
                    />
                    <input
                      id="reaction-q"
                      type="text"
                      value={reactionQuery}
                      onChange={(e) => setReactionQuery(e.target.value)}
                      placeholder="Contoh: Mual, Susah Tidur, Pusing, Ruam Kulit, Nausea"
                      className="h-[44px] w-full rounded-md border border-[#CBD5E1] bg-[#FFFFFF] pl-10 pr-10 text-[15px] text-[#0F172A] placeholder:text-[#64748B]"
                    />
                    {reactionQuery && (
                      <button
                        type="button"
                        aria-label="Hapus kata kunci efek samping"
                        onClick={() => setReactionQuery("")}
                        className="absolute right-1.5 top-1.5 inline-flex h-8 w-8 items-center justify-center rounded text-[#64748B] hover:bg-[#F1F5F9] hover:text-[#0F172A]"
                      >
                        <X className="h-4 w-4" />
                      </button>
                    )}
                  </div>
                </div>

                <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                  <div className="flex flex-col gap-1.5">
                    <label
                      htmlFor="reaction-age"
                      className="text-sm font-semibold text-[#0F172A]"
                    >
                      Kelompok usia pasien
                    </label>
                    <select
                      id="reaction-age"
                      value={reactionAge}
                      onChange={(e) => setReactionAge(e.target.value)}
                      className="h-[44px] w-full rounded-md border border-[#CBD5E1] bg-[#FFFFFF] px-3 text-[15px] text-[#0F172A]"
                    >
                      <option value="">Semua Usia</option>
                      <option value="anak">Anak (&lt;18 thn)</option>
                      <option value="dewasa">Dewasa (18-59 thn)</option>
                      <option value="lansia">Lansia (&gt;=60 thn)</option>
                    </select>
                  </div>
                  <div className="flex flex-col gap-1.5">
                    <label
                      htmlFor="reaction-sex"
                      className="text-sm font-semibold text-[#0F172A]"
                    >
                      Jenis kelamin pasien
                    </label>
                    <select
                      id="reaction-sex"
                      value={reactionSex}
                      onChange={(e) => setReactionSex(e.target.value)}
                      className="h-[44px] w-full rounded-md border border-[#CBD5E1] bg-[#FFFFFF] px-3 text-[15px] text-[#0F172A]"
                    >
                      <option value="">Semua</option>
                      <option value="laki-laki">Laki-laki</option>
                      <option value="perempuan">Perempuan</option>
                    </select>
                  </div>
                </div>

                <div className="flex flex-col gap-2">
                  <span
                    id="reaction-pintasan"
                    className="text-sm font-semibold text-[#0F172A]"
                  >
                    Pintasan keluhan populer
                  </span>
                  <div
                    role="group"
                    aria-labelledby="reaction-pintasan"
                    className="flex flex-wrap gap-2"
                  >
                    {QUICK_REACTIONS.map((rx) => {
                      const active =
                        reactionAppliedQuery.toLowerCase() === rx.toLowerCase();
                      return (
                        <button
                          key={rx}
                          type="button"
                          aria-pressed={active}
                          onClick={() => {
                            setReactionQuery(rx);
                            void runReactionSearch(rx, reactionAge, reactionSex);
                          }}
                          className={`min-h-[44px] rounded-full border px-4 text-sm font-medium ${
                            active
                              ? "border-[#1A4B36] bg-[#1A4B36] text-[#FFFFFF]"
                              : "border-[#CBD5E1] bg-[#FFFFFF] text-[#0F172A] hover:bg-[#F1F5F9]"
                          }`}
                        >
                          {rx}
                        </button>
                      );
                    })}
                  </div>
                </div>

                <div>
                  <button
                    type="submit"
                    disabled={reactionLoading}
                    className="inline-flex h-[44px] items-center justify-center gap-2 rounded-md border border-[#1A4B36] bg-[#1A4B36] px-5 text-[15px] font-semibold text-[#FFFFFF] hover:bg-[#123826] disabled:opacity-60"
                  >
                    <Search className="h-[18px] w-[18px]" />
                    {reactionLoading ? "Mencari..." : "Cari Pemicu"}
                  </button>
                </div>
              </form>
            </div>
          </section>

          <main className="mx-auto flex w-full max-w-[1200px] flex-col gap-7 px-6 pb-24 pt-8">
            <section
              aria-label="Obat terlapor"
              className="flex flex-col gap-4"
            >
              {reactionError && (
                <div className="rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-5 py-4 text-sm font-semibold text-[#991B1B]">
                  {reactionError}
                </div>
              )}

              {!reactionLoading &&
                !reactionError &&
                reactionFuzzyMatched &&
                reactionHits.length > 0 && (
                  <div
                    role="status"
                    className="flex items-start gap-2.5 rounded-lg border border-[#FED7AA] bg-[#FFF7ED] px-4 py-3 text-sm text-[#9A3412]"
                  >
                    <Sparkles className="mt-0.5 h-4 w-4 flex-none" />
                    <div>
                      <span className="font-semibold">
                        Pencarian toleran salah ketik aktif.
                      </span>{" "}
                      Menampilkan istilah efek samping paling mirip untuk{" "}
                      <strong className="font-bold">
                        &ldquo;{reactionAppliedQuery}&rdquo;
                      </strong>
                      {reactionCorrectedTerms.length > 0
                        ? `: ${reactionCorrectedTerms.slice(0, 3).join(", ")}`
                        : "."}
                    </div>
                  </div>
                )}

              <div className="flex flex-col gap-1">
                <h2
                  aria-live="polite"
                  className="text-[22px] font-bold tracking-[-0.01em] text-[#1A4B36]"
                >
                  Obat terlapor untuk {reactionAppliedQuery}
                </h2>
                <p className="text-sm text-[#475569]">
                  {reactionStrataParts.length > 0
                    ? `Strata demografi aktif: ${reactionStrataParts.join(
                        ", "
                      )}. Urutan berdasarkan jumlah laporan.`
                    : "Seluruh pasien. Urutan berdasarkan jumlah laporan."}
                </p>
              </div>

              {reactionLoading && reactionHits.length === 0 ? (
                <div className="rounded-lg border border-[#E2E8F0] bg-[#FFFFFF] px-6 py-10 text-center text-[15px] text-[#475569]">
                  Mencari obat pemicu efek samping dari laporan OpenFDA FAERS...
                </div>
              ) : !reactionLoading && !reactionError && reactionHits.length === 0 ? (
                <div className="flex flex-col items-center gap-2 rounded-lg border border-[#E2E8F0] bg-[#FFFFFF] px-6 py-10 text-center">
                  <h3 className="text-xl font-bold text-[#1A4B36]">
                    Istilah tidak ditemukan
                  </h3>
                  <p className="max-w-[520px] text-[15px] leading-[1.6] text-[#475569]">
                    Coba istilah MedDRA berbahasa Inggris atau gunakan salah
                    satu pintasan keluhan populer di atas.
                  </p>
                </div>
              ) : reactionHits.length > 0 ? (
                <div className="overflow-x-auto rounded-lg border border-[#E2E8F0] bg-[#FFFFFF]">
                  <table className="w-full min-w-[860px] border-collapse text-left text-sm">
                    <thead>
                      <tr className="border-b border-[#E2E8F0] bg-[#EDF4F0] text-xs font-semibold uppercase tracking-[0.04em] text-[#475569]">
                        <th className="px-5 py-3">Obat terlapor</th>
                        <th className="px-4 py-3">Istilah MedDRA</th>
                        <th className="px-4 py-3">Laporan FAERS</th>
                        <th className="px-4 py-3">Serius / Fatal</th>
                        <th className="px-4 py-3">Skor</th>
                        <th className="px-5 py-3">Tautan ontologi</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#E2E8F0]">
                      {reactionHits.map((hit) => (
                        <tr
                          key={`${hit.drug_id}-${hit.effect}-${hit.stratum_info ?? "all"}`}
                          className="hover:bg-[#EDF4F0]"
                        >
                          <td className="px-5 py-3.5">
                            <button
                              type="button"
                              onClick={() => onSelectDrug(hit.drug_id)}
                              className="text-left text-[15px] font-semibold text-[#1A4B36] hover:text-[#123826] hover:underline"
                            >
                              {hit.drug_name}
                            </button>
                            {hit.stratum_info && (
                              <div className="mt-0.5 text-xs capitalize text-[#475569]">
                                Strata: {hit.stratum_info}
                              </div>
                            )}
                          </td>
                          <td className="px-4 py-3.5 text-[#0F172A]">
                            {hit.effect}
                            {hit.id_label ? ` (${hit.id_label})` : ""}
                          </td>
                          <td className="px-4 py-3.5 font-semibold text-[#0F172A]">
                            {formatNum(hit.report_count)}
                          </td>
                          <td className="px-4 py-3.5">
                            <span className="font-semibold text-[#0F172A]">
                              {formatNum(hit.serious_count)}
                            </span>{" "}
                            <span className="text-[#475569]">
                              / {formatNum(hit.death_count)}
                            </span>
                          </td>
                          <td className="px-4 py-3.5 font-bold text-[#0F172A]">
                            {hit.empirical_safety_score != null ? (
                              <>
                                {hit.empirical_safety_score}
                                <span className="font-medium text-[#475569]">
                                  /100
                                </span>
                              </>
                            ) : (
                              "-"
                            )}
                          </td>
                          <td className="px-5 py-3.5">
                            <div className="flex flex-wrap gap-4">
                              {hit.meddra_uri && (
                                <a
                                  href={hit.meddra_uri}
                                  target="_blank"
                                  rel="noreferrer"
                                  className="inline-flex items-center gap-1 text-sm font-semibold text-[#1A4B36] hover:text-[#123826] hover:underline"
                                >
                                  MedDRA
                                  <ExternalLink className="h-3.5 w-3.5" />
                                </a>
                              )}
                              {hit.wikidata_uri && (
                                <a
                                  href={hit.wikidata_uri}
                                  target="_blank"
                                  rel="noreferrer"
                                  className="inline-flex items-center gap-1 text-sm font-semibold text-[#1A4B36] hover:text-[#123826] hover:underline"
                                >
                                  Wikidata
                                  <ExternalLink className="h-3.5 w-3.5" />
                                </a>
                              )}
                            </div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : null}
            </section>

            <footer className="rounded-lg bg-[#1A4B36] px-6 py-5 text-[13px] leading-[1.6] text-[#D5E8DD]">
              Laporan OpenFDA FAERS menunjukkan kejadian efek samping yang
              dilaporkan secara sukarela pasca-pemasaran dan bukan merupakan
              bukti sebab-akibat langsung. Konsultasikan keluhan Anda dengan
              dokter atau apoteker.
            </footer>
          </main>
        </>
      )}

      {/* ================================================================= */}
      {/* MODE 3: CEK INTERAKSI DAN POLIFARMASI                             */}
      {/* ================================================================= */}
      {mode === "checker" && (
        <>
          <section className="overflow-x-clip border-b-4 border-[#F2784B] bg-[#1A4B36]">
            <div className="mx-auto flex w-full max-w-[1200px] flex-col gap-6 px-6 pb-9 pt-8">
              <div className="flex flex-wrap items-center justify-between gap-6">
                <div className="flex min-w-0 flex-[1_1_520px] flex-col gap-3">
                  <h1 className="text-[clamp(34px,5vw,48px)] font-bold leading-[1.1] tracking-[-0.02em] text-[#FFFFFF]">
                    Cek Interaksi{" "}
                    <span className="text-[#F2784B]">dan Polifarmasi</span>
                  </h1>
                  <span
                    aria-hidden="true"
                    className="block h-1 w-14 rounded-sm bg-[#F2784B]"
                  />
                  <p className="max-w-[660px] text-lg font-medium leading-[1.5] text-[#D5E8DD]">
                    Periksa seluruh kombinasi obat terhadap{" "}
                    <strong className="font-bold text-[#FFFFFF]">
                      IONI BPOM
                    </strong>
                    , label{" "}
                    <strong className="font-bold text-[#FFFFFF]">
                      OpenFDA SPL
                    </strong>
                    , dan sinyal polifarmasi serius{" "}
                    <strong className="font-bold text-[#FFFFFF]">FAERS</strong>.
                  </p>
                </div>

                {/* Ilustrasi 2D Cek Interaksi sejajar dengan tajuk hero */}
                <div
                  aria-hidden="true"
                  className="hidden flex-none items-center justify-center md:flex lg:pr-4"
                >
                  <InteractionIllustration className="block h-auto w-[210px] lg:w-[244px]" />
                </div>
              </div>

              <section
                aria-label="Daftar obat uji"
                className="flex flex-col gap-5 rounded-lg border border-[#E2E8F0] bg-[#FFFFFF] p-6"
              >
                <form
                  onSubmit={addCheckerDrug}
                  className="flex flex-col gap-1.5"
                >
                  <label
                    htmlFor="checker-input"
                    className="text-sm font-semibold text-[#0F172A]"
                  >
                    Nama obat atau ID obat
                  </label>
                  <div className="flex flex-wrap gap-2">
                    <div
                      ref={checkerBoxRef}
                      className="relative min-w-0 flex-[1_1_280px]"
                    >
                      <input
                        id="checker-input"
                        type="text"
                        role="combobox"
                        aria-expanded={
                          checkerDropdownOpen && checkerSuggestions.length > 0
                        }
                        aria-controls="checker-suggest-list"
                        aria-autocomplete="list"
                        autoComplete="off"
                        value={checkerInput}
                        onFocus={() => setCheckerDropdownOpen(true)}
                        onChange={(e) => {
                          setCheckerInput(e.target.value);
                          setCheckerDropdownOpen(true);
                        }}
                        onKeyDown={(e) => {
                          if (
                            !checkerDropdownOpen ||
                            checkerSuggestions.length === 0
                          ) {
                            return;
                          }
                          if (e.key === "ArrowDown") {
                            e.preventDefault();
                            setCheckerActiveIdx(
                              (prev) => (prev + 1) % checkerSuggestions.length
                            );
                          } else if (e.key === "ArrowUp") {
                            e.preventDefault();
                            setCheckerActiveIdx((prev) =>
                              prev <= 0 ? checkerSuggestions.length - 1 : prev - 1
                            );
                          } else if (e.key === "Escape") {
                            setCheckerDropdownOpen(false);
                            setCheckerActiveIdx(-1);
                          }
                        }}
                        placeholder="Ketik nama obat atau merek (contoh: para, furosemide, omeprazole)"
                        className="h-[44px] w-full rounded-md border border-[#CBD5E1] bg-[#FFFFFF] pl-3 pr-9 text-[15px] text-[#0F172A] placeholder:text-[#64748B]"
                      />
                      {checkerInput && (
                        <button
                          type="button"
                          aria-label="Hapus input obat uji"
                          onClick={() => {
                            setCheckerInput("");
                            setCheckerSuggestions([]);
                            setCheckerDropdownOpen(false);
                          }}
                          className="absolute right-1.5 top-1.5 inline-flex h-8 w-8 items-center justify-center rounded text-[#64748B] hover:bg-[#F1F5F9] hover:text-[#0F172A]"
                        >
                          <X className="h-4 w-4" />
                        </button>
                      )}

                      {checkerDropdownOpen && checkerSuggestions.length > 0 && (
                        <div
                          id="checker-suggest-list"
                          role="listbox"
                          aria-label="Saran obat untuk cek interaksi"
                          className="absolute left-0 right-0 top-[48px] z-40 overflow-hidden rounded-lg border border-[#CBD5E1] bg-[#FFFFFF] shadow-lg"
                        >
                          {checkerSuggestFuzzy && (
                            <div className="flex items-center gap-1.5 border-b border-[#FED7AA] bg-[#FFF7ED] px-3 py-1.5 text-xs font-semibold text-[#9A3412]">
                              <Sparkles className="h-3.5 w-3.5 flex-none" />
                              <span>Menampilkan obat paling mirip</span>
                            </div>
                          )}
                          <ul className="max-h-[260px] divide-y divide-[#E2E8F0] overflow-y-auto">
                            {checkerSuggestions.map((item, idx) => {
                              const active = idx === checkerActiveIdx;
                              return (
                                <li
                                  key={item.id}
                                  role="option"
                                  aria-selected={active}
                                >
                                  <button
                                    type="button"
                                    onMouseDown={(e) => e.preventDefault()}
                                    onClick={() => addCheckerDrugValue(item.id)}
                                    className={`flex w-full items-center justify-between gap-2 px-3 py-2.5 text-left text-sm ${
                                      active
                                        ? "bg-[#EDF4F0]"
                                        : "bg-[#FFFFFF] hover:bg-[#F2F6F3]"
                                    }`}
                                  >
                                    <div className="min-w-0 flex-1">
                                      <div className="truncate font-semibold text-[#123826]">
                                        {item.name}
                                      </div>
                                      <div className="truncate font-mono text-xs text-[#64748B]">
                                        {item.id}
                                        {item.matched_text &&
                                        item.matched_text.toLowerCase() !==
                                          item.name.toLowerCase()
                                          ? ` · ${item.matched_text}`
                                          : ""}
                                      </div>
                                    </div>
                                    <span className="flex-none rounded bg-[#EDF4F0] px-2 py-0.5 text-[11px] font-semibold text-[#1A4B36]">
                                      + Tambah
                                    </span>
                                  </button>
                                </li>
                              );
                            })}
                          </ul>
                        </div>
                      )}
                    </div>
                    <button
                      type="submit"
                      className="inline-flex h-[44px] items-center justify-center gap-2 whitespace-nowrap rounded-md border border-[#CBD5E1] bg-[#FFFFFF] px-5 text-[15px] font-semibold text-[#0F172A] hover:bg-[#F1F5F9]"
                    >
                      <Plus className="h-4 w-4" />
                      Tambah Obat
                    </button>
                  </div>
                </form>

                <div className="flex flex-col gap-2">
                  <span
                    id="checker-list-label"
                    className="text-sm font-semibold text-[#0F172A]"
                  >
                    Daftar uji ({checkerDrugs.length} obat)
                  </span>
                  <ul
                    aria-labelledby="checker-list-label"
                    className="flex list-none flex-wrap gap-2 p-0"
                  >
                    {checkerDrugs.map((d) => (
                      <li
                        key={d}
                        className="inline-flex min-h-[44px] items-center gap-1 rounded-full border border-[#B5D3C3] bg-[#EDF4F0] pl-3.5 pr-1 text-sm font-semibold text-[#123826]"
                      >
                        <span className="font-mono">{d}</span>
                        <button
                          type="button"
                          aria-label={`Hapus ${d}`}
                          onClick={() => {
                            setCheckerDrugs((prev) =>
                              prev.filter((x) => x !== d)
                            );
                            setCheckerError(null);
                            setCheckerHasRun(false);
                            setCheckerFindings([]);
                            setCheckerAskResult(null);
                          }}
                          className="inline-flex h-9 w-9 items-center justify-center text-[#123826] hover:text-[#991B1B]"
                        >
                          <X className="h-4 w-4" />
                        </button>
                      </li>
                    ))}
                  </ul>
                </div>

                <div className="flex flex-wrap items-center gap-3">
                  <button
                    type="button"
                    disabled={checkerLoading}
                    onClick={() => void runInteractionCheck(checkerDrugs)}
                    className="inline-flex h-[44px] items-center justify-center rounded-md border border-[#1A4B36] bg-[#1A4B36] px-5 text-[15px] font-semibold text-[#FFFFFF] hover:bg-[#123826] disabled:opacity-60"
                  >
                    {checkerLoading ? "Memeriksa..." : "Cek Interaksi"}
                  </button>
                  <span className="text-sm text-[#475569]">
                    Minimal 2 obat, maksimal 10 obat untuk diperiksa.
                  </span>
                </div>

                {checkerError && (
                  <p
                    role="alert"
                    className="rounded-md border border-[#FECACA] bg-[#FEF2F2] px-3.5 py-3 text-sm font-semibold text-[#991B1B]"
                  >
                    {checkerError}
                  </p>
                )}
              </section>
            </div>
          </section>

          <main className="mx-auto flex w-full max-w-[1200px] flex-col gap-7 px-6 pb-24 pt-8">
            <section
              aria-label="Hasil pemeriksaan"
              className="flex flex-col gap-4"
            >
              {checkerHasRun && !checkerError && (
                <>
                  <div className="flex flex-col gap-1">
                    <h2
                      aria-live="polite"
                      className="text-[22px] font-bold tracking-[-0.01em] text-[#1A4B36]"
                    >
                      {checkerFindings.length > 0
                        ? `${checkerFindings.length} temuan interaksi pada ${checkerCheckedCount} obat`
                        : "Hasil pemeriksaan"}
                    </h2>
                    <p className="text-sm text-[#475569]">
                      {pairCount} pasangan obat diperiksa terhadap IONI BPOM,
                      OpenFDA SPL, dan FAERS.
                    </p>
                  </div>

                  {checkerAskResult && (
                    <div className="rounded-lg border border-[#CBD5E1] bg-[#FFFFFF] px-5 py-4 text-sm">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-semibold text-[#0F172A]">
                          Verifikasi pasangan utama ({checkerAskResult.drug_a}{" "}
                          &harr; {checkerAskResult.drug_b}):
                        </span>
                        <span
                          className={`inline-block rounded px-2.5 py-1 text-xs font-bold leading-none ${
                            checkerAskResult.has_recorded_interaction
                              ? "bg-[#991B1B] text-[#FFFFFF]"
                              : "bg-[#D5E8DD] text-[#123826]"
                          }`}
                        >
                          {checkerAskResult.has_recorded_interaction
                            ? "Tercatat pada Knowledge Graph"
                            : "Belum Tercatat"}
                        </span>
                      </div>
                      <p className="mt-1.5 text-sm leading-[1.6] text-[#475569]">
                        {checkerAskResult.open_world_note}
                      </p>
                    </div>
                  )}

                  {checkerFindings.length === 0 && !checkerLoading && (
                    <div className="flex flex-col gap-1.5 rounded-lg border border-[#E2E8F0] bg-[#FFFFFF] px-6 py-7">
                      <h3 className="text-lg font-bold text-[#0F172A]">
                        Tidak ada catatan interaksi
                      </h3>
                      <p className="text-[15px] leading-[1.6] text-[#475569]">
                        Tidak ditemukan catatan interaksi pada Knowledge Graph
                        untuk kombinasi obat ini. Ini bukan jaminan bahwa
                        kombinasi tersebut aman; tetap konsultasikan dengan
                        dokter atau apoteker.
                      </p>
                    </div>
                  )}

                  {checkerFindings.map((f, idx) => (
                    <article
                      key={`${f.drug_a_id}-${f.drug_b_id}-${f.kind}-${idx}`}
                      className="flex flex-col gap-4 rounded-lg border border-[#E2E8F0] bg-[#FFFFFF] p-6"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-3">
                        <h3 className="text-lg font-bold text-[#0F172A]">
                          {f.drug_a_name} + {f.drug_b_name}
                        </h3>
                        <span
                          className={`inline-block rounded px-2.5 py-1.5 text-xs font-bold leading-none ${getSeverityBadgeClass(
                            f.severity
                          )}`}
                        >
                          {f.severity}
                        </span>
                      </div>

                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="mr-1 text-[13px] text-[#475569]">
                          Sumber bukti
                        </span>
                        <span className="inline-block rounded bg-[#F1F5F9] px-2 py-1 text-xs font-medium text-[#334155]">
                          {f.kind === "clinical_interaction"
                            ? f.source
                            : `Polifarmasi FAERS (${f.role_pattern})`}
                        </span>
                      </div>

                      <p className="max-w-[860px] text-[15px] leading-[1.65] text-[#1E293B]">
                        {f.description}
                      </p>

                      {f.kind === "faers_polypharmacy" && (
                        <div className="grid grid-cols-2 gap-3 border-t border-[#E2E8F0] pt-4 sm:grid-cols-4">
                          <div className="flex flex-col gap-0.5">
                            <span className="text-xs text-[#475569]">
                              Co-report FAERS
                            </span>
                            <strong className="text-xl text-[#0F172A]">
                              {formatNum(f.co_report_count ?? 0)}
                            </strong>
                          </div>
                          <div className="flex flex-col gap-0.5">
                            <span className="text-xs text-[#475569]">
                              Rawat inap
                            </span>
                            <strong className="text-xl text-[#0F172A]">
                              {formatNum(f.hospitalization_count ?? 0)}
                            </strong>
                          </div>
                          <div className="flex flex-col gap-0.5">
                            <span className="text-xs text-[#475569]">
                              Kasus fatal
                            </span>
                            <strong className="text-xl text-[#0F172A]">
                              {formatNum(f.death_count ?? 0)}
                            </strong>
                          </div>
                          <div className="flex flex-col gap-0.5">
                            <span className="text-xs text-[#475569]">
                              Reaksi MedDRA terbanyak
                            </span>
                            <span className="text-sm font-semibold leading-[1.5] text-[#0F172A]">
                              {f.top_reactions.length > 0
                                ? f.top_reactions.join(", ")
                                : "-"}
                            </span>
                          </div>
                        </div>
                      )}
                    </article>
                  ))}
                </>
              )}
            </section>

            <footer className="rounded-lg bg-[#1A4B36] px-6 py-5 text-[13px] leading-[1.6] text-[#D5E8DD]">
              Hasil pemeriksaan interaksi dan sinyal polifarmasi bersumber dari
              IONI BPOM, OpenFDA Drug Label (SPL), dan OpenFDA FAERS. Informasi
              ini bersifat edukatif dan bukan pengganti penilaian klinis dokter
              atau apoteker.
            </footer>
          </main>
        </>
      )}
    </div>
  );
}
