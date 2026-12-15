import { useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  ArrowLeftRight,
  ArrowUpDown,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ClipboardCheck,
  ExternalLink,
  LayoutGrid,
  Plus,
  RotateCcw,
  Search,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
  Table2,
  Trash2,
  Users,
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

const QUICK_REACTIONS: Array<{ label: string; query: string }> = [
  { label: "Mual", query: "Nausea" },
  { label: "Susah Tidur", query: "Insomnia" },
  { label: "Sakit Kepala", query: "Headache" },
  { label: "Pusing", query: "Dizziness" },
  { label: "Diare", query: "Diarrhoea" },
  { label: "Ruam Kulit", query: "Rash" },
  { label: "Lelah", query: "Fatigue" },
  { label: "Gula Darah Rendah", query: "Hypoglycaemia" },
];

const REACTION_AGE_OPTIONS: Array<{ value: string; label: string }> = [
  { value: "", label: "Semua Usia" },
  { value: "anak", label: "Anak (<18 thn)" },
  { value: "dewasa", label: "Dewasa (18-59 thn)" },
  { value: "lansia", label: "Lansia (>=60 thn)" },
];

const REACTION_SEX_OPTIONS: Array<{ value: string; label: string }> = [
  { value: "", label: "Semua Jenis Kelamin" },
  { value: "laki-laki", label: "Laki-laki" },
  { value: "perempuan", label: "Perempuan" },
];

const CHECKER_PRESETS: Array<{
  label: string;
  drugs: Array<{ id: string; name: string }>;
}> = [
  {
    label: "Ibuprofen + Captopril",
    drugs: [
      { id: "ibuprofen-400mg", name: "Ibuprofen" },
      { id: "captopril-25mg", name: "Captopril" },
    ],
  },
  {
    label: "Clopidogrel + Warfarin",
    drugs: [
      { id: "clopidogrel-75mg", name: "Clopidogrel" },
      { id: "warfarin-2mg", name: "Warfarin" },
    ],
  },
  {
    label: "Clopidogrel + Omeprazole",
    drugs: [
      { id: "clopidogrel-75mg", name: "Clopidogrel" },
      { id: "omeprazole-20mg", name: "Omeprazole" },
    ],
  },
  {
    label: "Ibuprofen + Captopril + Furosemide",
    drugs: [
      { id: "ibuprofen-400mg", name: "Ibuprofen" },
      { id: "captopril-25mg", name: "Captopril" },
      { id: "furosemide-40mg", name: "Furosemide" },
    ],
  },
];

const INITIAL_CHECKER_LABELS: Record<string, string> = {
  "ibuprofen-400mg": "Ibuprofen",
  "captopril-25mg": "Captopril",
  "clopidogrel-75mg": "Clopidogrel",
  "warfarin-2mg": "Warfarin",
  "omeprazole-20mg": "Omeprazole",
  "furosemide-40mg": "Furosemide",
};

const SOURCE_TABS = [
  {
    value: "ID",
    label: "Katalog Indonesia",
    hint: "Gabungan obat resmi BPOM & terjemahan FDA",
  },
  {
    value: "IONI-ID",
    label: "BPOM & Harga",
    hint: "Obat resmi Indonesia dilengkapi kisaran harga HET",
  },
  {
    value: "FDA-SPL-ID",
    label: "Terjemahan FDA",
    hint: "Monografi obat FDA dalam bahasa Indonesia",
  },
  {
    value: "OpenFDA",
    label: "Internasional (FDA)",
    hint: "Katalog referensi internasional dari FDA",
  },
  {
    value: "ALL",
    label: "Semua Sumber",
    hint: "Seluruh data obat Indonesia dan internasional",
  },
];

function getCategoryDotClass(category: string): string {
  if (category.includes("FDA Rx")) return "bg-[#D97706]";
  if (category.includes("FDA OTC")) return "bg-[#0F766E]";
  if (category.includes("Terbatas")) return "bg-[#2563EB]";
  if (category.includes("Obat Bebas")) return "bg-[#16A34A]";
  if (category.includes("Obat Keras")) return "bg-[#DC2626]";
  return "bg-[#64748B]";
}

function getSafetyScoreStyle(score: number): {
  box: string;
  num: string;
  label: string;
} {
  if (score >= 80) {
    return {
      box: "border-[#B5D3C3] bg-[#EDF4F0]",
      num: "text-[#123826]",
      label: "Tinggi",
    };
  }
  if (score >= 60) {
    return {
      box: "border-[#FDE68A] bg-[#FEFCE8]",
      num: "text-[#854D0E]",
      label: "Cukup",
    };
  }
  return {
    box: "border-[#FDBA74] bg-[#FFF7ED]",
    num: "text-[#9A3412]",
    label: "Waspada",
  };
}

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

function getSeverityBorderClass(severity: string): string {
  const s = severity.toLowerCase();
  if (s.includes("kontra")) return "border-l-[#991B1B]";
  if (s.includes("berat") || s.includes("mayor") || s.includes("major")) {
    return "border-l-[#EA580C]";
  }
  if (s.includes("sedang") || s.includes("moderat")) {
    return "border-l-[#CA8A04]";
  }
  return "border-l-[#64748B]";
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
  const [mobileFilterOpen, setMobileFilterOpen] = useState(false);
  const [catalogSuggestions, setCatalogSuggestions] = useState<DrugSuggestItem[]>([]);
  const [catalogSuggestLoading, setCatalogSuggestLoading] = useState(false);
  const [catalogSuggestFuzzy, setCatalogSuggestFuzzy] = useState(false);
  const [catalogDropdownOpen, setCatalogDropdownOpen] = useState(false);
  const [catalogActiveIdx, setCatalogActiveIdx] = useState(-1);
  const catalogBoxRef = useRef<HTMLDivElement>(null);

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
  const [reactionViewMode, setReactionViewMode] = useState<"cards" | "table">("cards");
  const [reactionMobileFilterOpen, setReactionMobileFilterOpen] = useState(false);
  const reactionReqIdRef = useRef(0);

  // Mode 3: Cek Interaksi & Polifarmasi
  const [checkerInput, setCheckerInput] = useState("");
  const [checkerSuggestions, setCheckerSuggestions] = useState<DrugSuggestItem[]>([]);
  const [checkerSuggestLoading, setCheckerSuggestLoading] = useState(false);
  const [checkerSuggestFuzzy, setCheckerSuggestFuzzy] = useState(false);
  const [checkerDropdownOpen, setCheckerDropdownOpen] = useState(false);
  const [checkerActiveIdx, setCheckerActiveIdx] = useState(-1);
  const checkerBoxRef = useRef<HTMLDivElement>(null);
  const [checkerDrugs, setCheckerDrugs] = useState<string[]>([
    "ibuprofen-400mg",
    "captopril-25mg",
  ]);
  const [checkerDrugNames, setCheckerDrugNames] = useState<Record<string, string>>(
    INITIAL_CHECKER_LABELS
  );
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

  // Autocomplete obat untuk input Cek Interaksi (selaras dengan search engine Beranda)
  useEffect(() => {
    if (mode !== "checker") return;
    const trimmed = checkerInput.trim();
    if (trimmed.length < 2) {
      setCheckerSuggestions([]);
      setCheckerSuggestFuzzy(false);
      setCheckerSuggestLoading(false);
      setCheckerActiveIdx(-1);
      return;
    }
    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      setCheckerSuggestLoading(true);
      try {
        const res = await suggestDrugs({
          q: trimmed,
          source: "ALL",
          limit: 8,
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
      } finally {
        if (!controller.signal.aborted) {
          setCheckerSuggestLoading(false);
        }
      }
    }, 200);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [mode, checkerInput]);

  // Autocomplete cepat untuk pencarian Katalog Obat (selaras dengan Beranda)
  useEffect(() => {
    if (mode !== "catalog") return;
    const trimmed = queryText.trim();
    if (trimmed.length < 2) {
      setCatalogSuggestions([]);
      setCatalogSuggestFuzzy(false);
      setCatalogSuggestLoading(false);
      setCatalogActiveIdx(-1);
      return;
    }
    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      setCatalogSuggestLoading(true);
      try {
        const res = await suggestDrugs({
          q: trimmed,
          source: selectedSource || "ALL",
          limit: 8,
          signal: controller.signal,
        });
        setCatalogSuggestions(res.data);
        setCatalogSuggestFuzzy(Boolean(res.fuzzy_matched));
        setCatalogActiveIdx(-1);
      } catch (err) {
        if ((err as Error).name !== "AbortError") {
          setCatalogSuggestions([]);
          setCatalogSuggestFuzzy(false);
        }
      } finally {
        if (!controller.signal.aborted) {
          setCatalogSuggestLoading(false);
        }
      }
    }, 200);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [mode, queryText, selectedSource]);

  useEffect(() => {
    const handleClickOutside = (event: MouseEvent) => {
      if (
        checkerBoxRef.current &&
        !checkerBoxRef.current.contains(event.target as Node)
      ) {
        setCheckerDropdownOpen(false);
      }
      if (
        catalogBoxRef.current &&
        !catalogBoxRef.current.contains(event.target as Node)
      ) {
        setCatalogDropdownOpen(false);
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
    if (
      catalogDropdownOpen &&
      catalogActiveIdx >= 0 &&
      catalogSuggestions[catalogActiveIdx]
    ) {
      setCatalogDropdownOpen(false);
      onSelectDrug(catalogSuggestions[catalogActiveIdx].id);
      return;
    }
    setCatalogDropdownOpen(false);
    applyCatalogFilters();
  };

  const handleCatalogKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (!catalogDropdownOpen || catalogSuggestions.length === 0) return;
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setCatalogActiveIdx((prev) => (prev + 1) % catalogSuggestions.length);
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setCatalogActiveIdx((prev) =>
        prev <= 0 ? catalogSuggestions.length - 1 : prev - 1
      );
    } else if (e.key === "Escape") {
      setCatalogDropdownOpen(false);
      setCatalogActiveIdx(-1);
    }
  };

  const handleReset = () => {
    setQueryText("");
    setIndicationFilter("");
    setAtcInput("");
    setCatalogDropdownOpen(false);
    onRouteParamsChange({ ...DEFAULT_SEARCH_PARAMS });
    setRefreshNonce((prev) => prev + 1);
  };

  const selectedGroupLabel =
    taxonomyGroups.find((g) => g.id === selectedGroup)?.label || selectedGroup;

  const activeSourceMeta =
    SOURCE_TABS.find((t) => t.value === selectedSource) ?? SOURCE_TABS[0];

  const activeCatalogFilters: Array<{
    key: string;
    label: string;
    onClear: () => void;
  }> = [];

  if (routeParams.q) {
    activeCatalogFilters.push({
      key: "q",
      label: `Kata kunci: "${routeParams.q}"`,
      onClear: () => {
        setQueryText("");
        onRouteParamsChange({ ...routeParams, q: "", page: 1 });
      },
    });
  }
  if (routeParams.indication) {
    activeCatalogFilters.push({
      key: "indication",
      label: `Keluhan: ${routeParams.indication}`,
      onClear: () => {
        setIndicationFilter("");
        onRouteParamsChange({ ...routeParams, indication: "", page: 1 });
      },
    });
  }
  if (selectedCategory !== "Semua Golongan") {
    activeCatalogFilters.push({
      key: "category",
      label: `Golongan: ${selectedCategory}`,
      onClear: () =>
        onRouteParamsChange({
          ...routeParams,
          category: "Semua Golongan",
          page: 1,
        }),
    });
  }
  if (selectedGroup) {
    activeCatalogFilters.push({
      key: "group",
      label: `Kelompok: ${selectedGroupLabel}`,
      onClear: () =>
        onRouteParamsChange({ ...routeParams, group: "", page: 1 }),
    });
  }
  if (atcPrefix) {
    activeCatalogFilters.push({
      key: "atc",
      label: `ATC: ${atcPrefix}*`,
      onClear: () => {
        setAtcInput("");
        onRouteParamsChange({ ...routeParams, atc: "", page: 1 });
      },
    });
  }

  const sidebarFilterCount =
    (routeParams.indication ? 1 : 0) +
    (selectedCategory !== "Semua Golongan" ? 1 : 0) +
    (selectedGroup ? 1 : 0) +
    (atcPrefix ? 1 : 0);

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

  const addCheckerDrugValue = (rawVal: string, displayName?: string) => {
    const val = rawVal.trim();
    if (!val) return;
    if (val.length < 2) {
      setCheckerError("Masukkan minimal 2 karakter untuk nama atau ID obat.");
      return;
    }
    if (checkerDrugs.some((d) => d.toLowerCase() === val.toLowerCase())) {
      setCheckerInput("");
      setCheckerDropdownOpen(false);
      setCheckerError(`Obat '${displayName || val}' sudah ada di daftar uji.`);
      return;
    }
    if (checkerDrugs.length >= 10) {
      setCheckerError("Maksimal 10 obat yang dapat diperiksa sekaligus.");
      return;
    }
    setCheckerDrugs((prev) => [...prev, val]);
    if (displayName) {
      setCheckerDrugNames((prev) => ({ ...prev, [val]: displayName }));
    }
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
      const picked = checkerSuggestions[checkerActiveIdx];
      addCheckerDrugValue(picked.id, picked.name);
      return;
    }
    addCheckerDrugValue(checkerInput);
  };

  const applyCheckerPreset = (
    presetDrugs: Array<{ id: string; name: string }>
  ) => {
    const ids = presetDrugs.map((d) => d.id);
    setCheckerDrugs(ids);
    setCheckerDrugNames((prev) => {
      const next = { ...prev };
      for (const item of presetDrugs) {
        next[item.id] = item.name;
      }
      return next;
    });
    setCheckerInput("");
    setCheckerSuggestions([]);
    setCheckerDropdownOpen(false);
    setCheckerError(null);
    void runInteractionCheck(ids);
  };

  const reactionStrataParts: string[] = [];
  if (reactionAppliedAge === "anak") reactionStrataParts.push("Anak (<18 thn)");
  if (reactionAppliedAge === "dewasa") reactionStrataParts.push("Dewasa (18-59 thn)");
  if (reactionAppliedAge === "lansia") reactionStrataParts.push("Lansia (>=60 thn)");
  if (reactionAppliedSex === "laki-laki") reactionStrataParts.push("Laki-laki");
  if (reactionAppliedSex === "perempuan") reactionStrataParts.push("Perempuan");

  const reactionActiveFilterCount =
    (reactionAge ? 1 : 0) + (reactionSex ? 1 : 0);

  const pairCount =
    checkerCheckedCount >= 2
      ? (checkerCheckedCount * (checkerCheckedCount - 1)) / 2
      : 0;

  const pendingPairCount =
    checkerDrugs.length >= 2
      ? (checkerDrugs.length * (checkerDrugs.length - 1)) / 2
      : 0;

  const clinicalFindingCount = checkerFindings.filter(
    (f) => f.kind === "clinical_interaction"
  ).length;
  const polypharmacyFindingCount = checkerFindings.filter(
    (f) => f.kind === "faers_polypharmacy"
  ).length;

  return (
    <div className="flex flex-col bg-[#F2F6F3] text-[#0F172A]">
      {/* ================================================================= */}
      {/* MODE 1: KATALOG OBAT                                              */}
      {/* ================================================================= */}
      {mode === "catalog" && (
        <>
          <section className="overflow-x-clip border-b-4 border-[#F2784B] bg-[#1A4B36]">
            <div className="mx-auto flex w-full max-w-[1200px] flex-wrap items-center justify-between gap-8 px-6 pb-8 pt-8 lg:pb-9 lg:pt-9">
              <div className="flex min-w-0 flex-[1_1_580px] flex-col gap-4">
                <div className="flex flex-col gap-2.5">
                  <h1 className="text-[clamp(32px,4.5vw,46px)] font-bold leading-[1.08] tracking-[-0.02em] text-[#FFFFFF]">
                    Katalog <span className="text-[#F2784B]">Obat</span>
                  </h1>
                  <span
                    aria-hidden="true"
                    className="block h-1 w-14 rounded-sm bg-[#F2784B]"
                  />
                  <p className="max-w-[620px] text-base font-medium leading-[1.55] text-[#D5E8DD] sm:text-[17px]">
                    Temukan informasi aturan pakai, keamanan, dan kisaran harga
                    obat dari{" "}
                    <strong className="font-bold text-[#FFFFFF]">BPOM</strong>,{" "}
                    <strong className="font-bold text-[#FFFFFF]">
                      Farmaplus Kemenkes
                    </strong>
                    , dan{" "}
                    <strong className="font-bold text-[#FFFFFF]">FDA</strong>.
                  </p>
                </div>

                {/* Alur 3 Langkah Cepat agar pengguna langsung paham cara pakai */}
                <ol
                  aria-label="Alur pencarian katalog obat"
                  className="flex flex-wrap items-center gap-x-5 gap-y-2 text-[13px] font-medium text-[#D5E8DD]"
                >
                  <li className="inline-flex items-center gap-2">
                    <span className="inline-flex h-5 w-5 flex-none items-center justify-center rounded-full bg-[#F2784B] text-[11px] font-bold text-[#FFFFFF]">
                      1
                    </span>
                    <span>Cari nama, merek, atau keluhan</span>
                  </li>
                  <li className="inline-flex items-center gap-2">
                    <span className="inline-flex h-5 w-5 flex-none items-center justify-center rounded-full bg-[#2C6B50] text-[11px] font-bold text-[#FFFFFF]">
                      2
                    </span>
                    <span>Saring sumber &amp; golongan obat</span>
                  </li>
                  <li className="inline-flex items-center gap-2">
                    <span className="inline-flex h-5 w-5 flex-none items-center justify-center rounded-full bg-[#2C6B50] text-[11px] font-bold text-[#FFFFFF]">
                      3
                    </span>
                    <span>Klik kartu untuk lihat detail</span>
                  </li>
                </ol>

                {/* Search Engine dengan Autocomplete (selaras dengan Beranda) */}
                <form
                  onSubmit={handleCatalogSubmit}
                  className="flex flex-wrap gap-2.5 pt-1"
                >
                  <label htmlFor="catalog-q" className="sr-only">
                    Nama obat, merek dagang, zat aktif, atau keluhan
                  </label>
                  <div
                    ref={catalogBoxRef}
                    className="relative flex min-w-0 flex-[1_1_280px]"
                  >
                    <Search
                      aria-hidden="true"
                      className="pointer-events-none absolute left-4 top-[18px] h-5 w-5 text-[#475569]"
                    />
                    <input
                      id="catalog-q"
                      type="text"
                      role="combobox"
                      aria-expanded={
                        catalogDropdownOpen && queryText.trim().length >= 2
                      }
                      aria-controls="catalog-suggest-list"
                      aria-autocomplete="list"
                      autoComplete="off"
                      value={queryText}
                      onFocus={() => setCatalogDropdownOpen(true)}
                      onChange={(e) => {
                        setQueryText(e.target.value);
                        setCatalogDropdownOpen(true);
                      }}
                      onKeyDown={handleCatalogKeyDown}
                      placeholder="Ketik nama obat, merek dagang, kandungan, atau keluhan"
                      className="h-14 w-full rounded-lg border border-[#FFFFFF] bg-[#FFFFFF] pl-[46px] pr-11 text-base text-[#0F172A] placeholder:text-[#64748B] focus:outline-none"
                    />
                    {queryText && (
                      <button
                        type="button"
                        aria-label="Hapus kata kunci katalog"
                        onClick={() => {
                          setQueryText("");
                          setCatalogSuggestions([]);
                          setCatalogDropdownOpen(false);
                        }}
                        className="absolute right-2 top-2 inline-flex h-10 w-10 items-center justify-center rounded-md text-[#64748B] hover:bg-[#F1F5F9] hover:text-[#0F172A]"
                      >
                        <X className="h-4 w-4" />
                      </button>
                    )}

                    {catalogDropdownOpen && queryText.trim().length >= 2 && (
                      <div
                        id="catalog-suggest-list"
                        role="listbox"
                        aria-label="Saran obat katalog"
                        className="absolute left-0 right-0 top-[60px] z-40 overflow-hidden rounded-lg border border-[#CBD5E1] bg-[#FFFFFF] shadow-sm"
                      >
                        {catalogSuggestFuzzy &&
                          catalogSuggestions.length > 0 && (
                            <div className="flex items-center gap-2 border-b border-[#FED7AA] bg-[#FFF7ED] px-4 py-2 text-xs font-semibold text-[#9A3412]">
                              <Sparkles className="h-3.5 w-3.5 flex-none" />
                              <span>
                                Menampilkan obat paling mirip dengan &ldquo;
                                {queryText.trim()}&rdquo;
                              </span>
                            </div>
                          )}

                        {catalogSuggestLoading &&
                        catalogSuggestions.length === 0 ? (
                          <div className="px-4 py-3 text-sm text-[#475569]">
                            Mencari obat yang cocok...
                          </div>
                        ) : catalogSuggestions.length === 0 ? (
                          <div className="px-4 py-3 text-sm text-[#475569]">
                            Tidak ada saran langsung untuk &ldquo;
                            {queryText.trim()}&rdquo;.
                          </div>
                        ) : (
                          <ul className="max-h-[320px] divide-y divide-[#E2E8F0] overflow-y-auto">
                            {catalogSuggestions.map((item, idx) => {
                              const isActive = idx === catalogActiveIdx;
                              const showMatchedHint =
                                item.matched_text &&
                                item.matched_text.toLowerCase() !==
                                  item.name.toLowerCase();
                              const het =
                                item.het_price_idr !== null
                                  ? formatIdr(item.het_price_idr)
                                  : null;
                              return (
                                <li
                                  key={item.id}
                                  role="option"
                                  aria-selected={isActive}
                                >
                                  <button
                                    type="button"
                                    onMouseDown={(e) => e.preventDefault()}
                                    onClick={() => {
                                      setCatalogDropdownOpen(false);
                                      onSelectDrug(item.id);
                                    }}
                                    className={`flex w-full items-center justify-between gap-3 px-4 py-3 text-left transition-colors ${
                                      isActive
                                        ? "bg-[#EDF4F0]"
                                        : "bg-[#FFFFFF] hover:bg-[#F2F6F3]"
                                    }`}
                                  >
                                    <div className="min-w-0 flex-1">
                                      <div className="truncate text-[15px] font-bold text-[#123826]">
                                        {item.name}
                                      </div>
                                      <div className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs text-[#475569]">
                                        {showMatchedHint && (
                                          <span className="font-medium text-[#1A4B36]">
                                            Cocok: {item.matched_text}
                                          </span>
                                        )}
                                        {item.atc_code && (
                                          <span className="font-mono text-[#334155]">
                                            ATC {item.atc_code}
                                          </span>
                                        )}
                                        {het && <span>HET {het}</span>}
                                      </div>
                                    </div>
                                    <div className="flex flex-none items-center gap-2">
                                      <span className="hidden rounded bg-[#EDF4F0] px-2 py-1 text-[11px] font-semibold text-[#123826] sm:inline-block">
                                        {item.drug_category ||
                                          item.catalog_source ||
                                          "Obat"}
                                      </span>
                                      <ChevronRight className="h-4 w-4 text-[#64748B]" />
                                    </div>
                                  </button>
                                </li>
                              );
                            })}
                          </ul>
                        )}

                        <button
                          type="button"
                          onMouseDown={(e) => e.preventDefault()}
                          onClick={() => {
                            setCatalogDropdownOpen(false);
                            applyCatalogFilters();
                          }}
                          className="flex w-full items-center justify-between border-t border-[#E2E8F0] bg-[#F8FAFC] px-4 py-2.5 text-left text-sm font-semibold text-[#1A4B36] hover:bg-[#EDF4F0]"
                        >
                          <span>
                            Tampilkan semua hasil &ldquo;{queryText.trim()}
                            &rdquo; di daftar bawah
                          </span>
                          <ChevronRight className="h-4 w-4" />
                        </button>
                      </div>
                    )}
                  </div>
                  <button
                    type="submit"
                    className="inline-flex h-14 items-center justify-center gap-2 rounded-lg border border-[#F2784B] bg-[#F2784B] px-7 text-base font-bold text-[#FFFFFF] hover:bg-[#E4673A]"
                  >
                    Cari Obat
                  </button>
                </form>

                {/* Pintasan Keluhan Populer */}
                <div className="flex flex-col gap-2">
                  <span
                    id="catalog-pintasan"
                    className="text-xs font-semibold uppercase tracking-[0.05em] text-[#D5E8DD]"
                  >
                    Pintasan keluhan populer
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
                          className={`min-h-[38px] rounded-full px-3.5 text-sm transition-colors ${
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
                className="hidden flex-[0_1_280px] justify-center lg:flex"
              >
                <svg width="260" height="230" viewBox="0 0 320 280">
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

          <main className="mx-auto flex w-full max-w-[1200px] flex-col gap-6 px-6 pb-24 pt-7">
            {/* Tombol Buka/Tutup Filter pada layar kecil (mobile/tablet) */}
            <div className="flex items-center justify-between gap-3 lg:hidden">
              <button
                type="button"
                aria-expanded={mobileFilterOpen}
                onClick={() => setMobileFilterOpen((prev) => !prev)}
                className="inline-flex h-[44px] items-center gap-2 rounded-lg border border-[#CBD5E1] bg-[#FFFFFF] px-4 text-sm font-semibold text-[#0F172A] hover:bg-[#F8FAFC]"
              >
                <SlidersHorizontal className="h-4 w-4 text-[#1A4B36]" />
                <span>Filter Katalog</span>
                {sidebarFilterCount > 0 && (
                  <span className="inline-flex h-5 min-w-[20px] items-center justify-center rounded-full bg-[#1A4B36] px-1.5 text-xs font-bold text-[#FFFFFF]">
                    {sidebarFilterCount}
                  </span>
                )}
                <ChevronDown
                  className={`h-4 w-4 text-[#64748B] transition-transform ${
                    mobileFilterOpen ? "rotate-180" : ""
                  }`}
                />
              </button>

              {activeCatalogFilters.length > 0 && (
                <button
                  type="button"
                  onClick={handleReset}
                  className="inline-flex h-[44px] items-center gap-1.5 rounded-lg border border-[#CBD5E1] bg-[#FFFFFF] px-3.5 text-sm font-semibold text-[#475569] hover:text-[#0F172A]"
                >
                  <RotateCcw className="h-3.5 w-3.5" />
                  Reset
                </button>
              )}
            </div>

            <div className="flex flex-col items-start gap-6 lg:flex-row">
              {/* SIDEBAR FILTER (Sticky di desktop, rapi & dikelompokkan jelas) */}
              <aside
                aria-label="Filter lanjutan"
                className={`${
                  mobileFilterOpen ? "flex" : "hidden"
                } w-full flex-col gap-5 rounded-xl border border-[#E2E8F0] bg-[#FFFFFF] p-5 lg:sticky lg:top-6 lg:flex lg:w-[290px] lg:flex-none`}
              >
                <div className="flex items-center justify-between gap-2 border-b border-[#E2E8F0] pb-3.5">
                  <div className="flex items-center gap-2">
                    <SlidersHorizontal className="h-4 w-4 text-[#1A4B36]" />
                    <h2 className="text-[17px] font-bold tracking-[-0.01em] text-[#1A4B36]">
                      Filter Katalog
                    </h2>
                    {sidebarFilterCount > 0 && (
                      <span className="inline-flex h-5 min-w-[20px] items-center justify-center rounded-full bg-[#EDF4F0] px-1.5 text-xs font-bold text-[#1A4B36]">
                        {sidebarFilterCount}
                      </span>
                    )}
                  </div>
                  {activeCatalogFilters.length > 0 && (
                    <button
                      type="button"
                      onClick={handleReset}
                      className="inline-flex items-center gap-1 text-xs font-semibold text-[#991B1B] hover:underline"
                    >
                      <RotateCcw className="h-3.5 w-3.5" />
                      Reset
                    </button>
                  )}
                </div>

                {/* 1. Golongan Obat — 1 klik langsung saring dengan titik indikator warna */}
                <div className="flex flex-col gap-2">
                  <span className="text-xs font-bold uppercase tracking-[0.04em] text-[#475569]">
                    Golongan Obat
                  </span>
                  <div
                    role="radiogroup"
                    aria-label="Golongan obat"
                    className="flex flex-col gap-1"
                  >
                    {DRUG_CATEGORIES.map((cat) => {
                      const active = selectedCategory === cat;
                      return (
                        <button
                          key={cat}
                          type="button"
                          role="radio"
                          aria-checked={active}
                          onClick={() =>
                            onRouteParamsChange(
                              {
                                ...routeParams,
                                q: queryText.trim(),
                                indication: indicationFilter.trim(),
                                atc: atcInput.trim().toUpperCase(),
                                category: cat,
                                page: 1,
                              },
                              { replace: true }
                            )
                          }
                          className={`flex min-h-[38px] w-full items-center gap-2.5 rounded-lg border px-3 py-1.5 text-left text-sm transition-colors ${
                            active
                              ? "border-[#1A4B36] bg-[#EDF4F0] font-semibold text-[#123826]"
                              : "border-transparent bg-transparent font-medium text-[#334155] hover:bg-[#F8FAFC]"
                          }`}
                        >
                          <span
                            aria-hidden="true"
                            className={`h-2.5 w-2.5 flex-none rounded-full ${getCategoryDotClass(
                              cat
                            )}`}
                          />
                          <span className="truncate">{cat}</span>
                        </button>
                      );
                    })}
                  </div>
                </div>

                {/* 2. Kelompok Penyakit (Taksonomi Terapi) */}
                {taxonomyGroups.length > 0 && selectedSource !== "OpenFDA" && (
                  <div className="flex flex-col gap-1.5 border-t border-[#E2E8F0] pt-4">
                    <label
                      htmlFor="filter-group"
                      className="text-xs font-bold uppercase tracking-[0.04em] text-[#475569]"
                    >
                      Kelompok Penyakit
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
                      className="h-[42px] w-full rounded-lg border border-[#CBD5E1] bg-[#FFFFFF] px-3 text-sm text-[#0F172A] focus:border-[#1A4B36] focus:outline-none"
                    >
                      <option value="">Semua Kelompok</option>
                      {taxonomyGroups.map((grp) => (
                        <option key={grp.id} value={grp.id}>
                          {grp.label} ({grp.drug_count})
                        </option>
                      ))}
                    </select>
                  </div>
                )}

                {/* 3. Keluhan / Indikasi Spesifik */}
                <div className="flex flex-col gap-1.5 border-t border-[#E2E8F0] pt-4">
                  <label
                    htmlFor="filter-indication"
                    className="text-xs font-bold uppercase tracking-[0.04em] text-[#475569]"
                  >
                    Keluhan atau Penyakit
                  </label>
                  <div className="relative">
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
                      placeholder="Contoh: Demam, GERD, Batuk"
                      className="h-[42px] w-full rounded-lg border border-[#CBD5E1] bg-[#FFFFFF] pl-3 pr-9 text-sm text-[#0F172A] placeholder:text-[#64748B] focus:border-[#1A4B36] focus:outline-none"
                    />
                    {indicationFilter && (
                      <button
                        type="button"
                        aria-label="Hapus filter keluhan"
                        onClick={() => {
                          setIndicationFilter("");
                          onRouteParamsChange({
                            ...routeParams,
                            indication: "",
                            page: 1,
                          });
                        }}
                        className="absolute right-1.5 top-1.5 inline-flex h-7 w-7 items-center justify-center rounded text-[#64748B] hover:bg-[#F1F5F9] hover:text-[#0F172A]"
                      >
                        <X className="h-3.5 w-3.5" />
                      </button>
                    )}
                  </div>
                </div>

                {/* 4. Filter Teknis (Opsional) — Kode ATC */}
                <div className="flex flex-col gap-1.5 border-t border-[#E2E8F0] pt-4">
                  <div className="flex items-center justify-between gap-2">
                    <label
                      htmlFor="filter-atc"
                      className="text-xs font-bold uppercase tracking-[0.04em] text-[#475569]"
                    >
                      Kode ATC
                    </label>
                    <span className="text-[11px] font-medium text-[#64748B]">
                      Opsional
                    </span>
                  </div>
                  <div className="relative">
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
                      placeholder="Contoh: M01A, C09"
                      className="h-[42px] w-full rounded-lg border border-[#CBD5E1] bg-[#FFFFFF] pl-3 pr-9 font-mono text-sm text-[#0F172A] placeholder:font-sans placeholder:text-[#64748B] focus:border-[#1A4B36] focus:outline-none"
                    />
                    {atcInput && (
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
                        className="absolute right-1.5 top-1.5 inline-flex h-7 w-7 items-center justify-center rounded text-[#64748B] hover:bg-[#F1F5F9] hover:text-[#0F172A]"
                      >
                        <X className="h-3.5 w-3.5" />
                      </button>
                    )}
                  </div>
                  <p className="text-xs leading-[1.45] text-[#64748B]">
                    Kode standar WHO untuk menyaring kelas farmakologi tertentu.
                  </p>
                </div>

                <p className="rounded-lg bg-[#F8FAFC] px-3 py-2 text-xs text-[#475569]">
                  Setiap perubahan filter langsung memperbarui daftar obat secara
                  otomatis.
                </p>
              </aside>

              {/* CONTAINER HASIL PENCARIAN */}
              <section
                aria-label="Hasil pencarian"
                className="flex min-w-0 w-full flex-1 flex-col gap-4"
              >
                {/* Toolbar Terpadu: Tab Sumber Data + Jumlah Hasil + Urutkan + Mode Tampilan */}
                <div className="overflow-hidden rounded-xl border border-[#E2E8F0] bg-[#FFFFFF]">
                  {/* Baris 1: Sumber Katalog */}
                  <div
                    role="tablist"
                    aria-label="Sumber katalog"
                    className="flex gap-1 overflow-x-auto border-b border-[#E2E8F0] px-3"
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
                              group:
                                t.value === "OpenFDA" ? "" : routeParams.group,
                              page: 1,
                            })
                          }
                          className={`min-h-[48px] whitespace-nowrap border-b-[3px] px-3.5 text-sm transition-colors ${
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

                  {/* Baris 2: Info hasil + Urutkan + Per Halaman + Kartu/Tabel */}
                  <div className="flex flex-wrap items-center justify-between gap-3 bg-[#FAFCFB] px-4 py-3">
                    <div className="flex min-w-0 flex-col gap-0.5">
                      <p
                        aria-live="polite"
                        className="text-sm font-bold text-[#0F172A]"
                      >
                        {loading
                          ? "Memuat katalog obat..."
                          : pagination &&
                              pagination.total > 0 &&
                              drugs.length > 0
                            ? `Menampilkan ${formatNum(
                                pagination.offset + 1
                              )}-${formatNum(
                                Math.min(
                                  pagination.offset + drugs.length,
                                  pagination.total
                                )
                              )} dari ${formatNum(pagination.total)} obat`
                            : pagination &&
                                pagination.total > 0 &&
                                drugs.length === 0
                              ? `Halaman di luar rentang (${formatNum(
                                  pagination.total
                                )} obat)`
                              : drugs.length === 0
                                ? "Tidak ada obat ditemukan"
                                : `${formatNum(drugs.length)} obat ditemukan`}
                      </p>
                      <p className="text-xs text-[#475569]">
                        {activeSourceMeta.hint}
                        {pagination && pagination.total_pages > 1
                          ? ` · Hal. ${formatNum(pagination.page)}/${formatNum(
                              pagination.total_pages
                            )}`
                          : ""}
                      </p>
                    </div>

                    <div className="flex flex-wrap items-center gap-2.5">
                      {/* Kontrol Urutkan (dipindah dari sidebar ke toolbar hasil) */}
                      <div className="flex items-center gap-1.5">
                        <label
                          htmlFor="filter-sort"
                          className="inline-flex items-center gap-1 text-xs font-semibold text-[#475569]"
                        >
                          <ArrowUpDown className="h-3.5 w-3.5" />
                          <span className="hidden sm:inline">Urutkan</span>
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
                          className="h-[38px] rounded-md border border-[#CBD5E1] bg-[#FFFFFF] px-2.5 text-sm font-medium text-[#0F172A] focus:border-[#1A4B36] focus:outline-none"
                        >
                          <option value="source_then_name">
                            Utamakan Indonesia
                          </option>
                          <option value="safety_score">
                            Skor Aman Tertinggi
                          </option>
                          <option value="faers_reports">
                            Laporan Efek Samping
                          </option>
                          <option value="name">Nama A-Z</option>
                        </select>
                      </div>

                      {/* Per halaman */}
                      <div className="flex items-center gap-1.5">
                        <label
                          htmlFor="pp"
                          className="sr-only sm:not-sr-only sm:text-xs sm:font-semibold sm:text-[#475569]"
                        >
                          Tampil
                        </label>
                        <select
                          id="pp"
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
                          className="h-[38px] rounded-md border border-[#CBD5E1] bg-[#FFFFFF] px-2.5 text-sm font-medium text-[#0F172A] focus:border-[#1A4B36] focus:outline-none"
                        >
                          <option value={24}>24</option>
                          <option value={36}>36</option>
                          <option value={72}>72</option>
                        </select>
                      </div>

                      {/* Toggle Kartu / Tabel */}
                      <div
                        role="group"
                        aria-label="Mode tampilan"
                        className="inline-flex"
                      >
                        <button
                          type="button"
                          aria-pressed={viewMode === "cards"}
                          onClick={() => setViewMode("cards")}
                          className={`inline-flex h-[38px] items-center gap-1.5 rounded-l-md border px-3 text-xs font-semibold transition-colors ${
                            viewMode === "cards"
                              ? "border-[#1A4B36] bg-[#1A4B36] text-[#FFFFFF]"
                              : "border-[#CBD5E1] bg-[#FFFFFF] text-[#0F172A] hover:bg-[#F8FAFC]"
                          }`}
                        >
                          <LayoutGrid className="h-3.5 w-3.5" />
                          Kartu
                        </button>
                        <button
                          type="button"
                          aria-pressed={viewMode === "table"}
                          onClick={() => setViewMode("table")}
                          className={`inline-flex h-[38px] items-center gap-1.5 rounded-r-md border border-l-0 px-3 text-xs font-semibold transition-colors ${
                            viewMode === "table"
                              ? "border-[#1A4B36] bg-[#1A4B36] text-[#FFFFFF]"
                              : "border-[#CBD5E1] bg-[#FFFFFF] text-[#0F172A] hover:bg-[#F8FAFC]"
                          }`}
                        >
                          <Table2 className="h-3.5 w-3.5" />
                          Tabel
                        </button>
                      </div>
                    </div>
                  </div>
                </div>

                {/* Bar Filter Aktif — selalu terlihat jelas apa yang sedang disaring */}
                {activeCatalogFilters.length > 0 && (
                  <div
                    aria-label="Filter yang sedang aktif"
                    className="flex flex-wrap items-center gap-2 rounded-lg border border-[#D5E8DD] bg-[#FFFFFF] px-4 py-2.5"
                  >
                    <span className="text-xs font-bold uppercase tracking-[0.04em] text-[#475569]">
                      Filter aktif:
                    </span>
                    {activeCatalogFilters.map((chip) => (
                      <span
                        key={chip.key}
                        className="inline-flex items-center gap-1 rounded-full border border-[#B5D3C3] bg-[#EDF4F0] pl-3 pr-1.5 py-1 text-xs font-semibold text-[#123826]"
                      >
                        <span>{chip.label}</span>
                        <button
                          type="button"
                          aria-label={`Hapus ${chip.label}`}
                          onClick={chip.onClear}
                          className="inline-flex h-5 w-5 items-center justify-center rounded-full text-[#123826] hover:bg-[#D5E8DD] hover:text-[#991B1B]"
                        >
                          <X className="h-3 w-3" />
                        </button>
                      </span>
                    ))}
                    <button
                      type="button"
                      onClick={handleReset}
                      className="ml-auto text-xs font-semibold text-[#991B1B] hover:underline"
                    >
                      Hapus semua
                    </button>
                  </div>
                )}

                {error && (
                  <div className="rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-5 py-4 text-sm font-medium text-[#991B1B]">
                    {error}
                  </div>
                )}

                {!loading &&
                  !error &&
                  catalogFuzzyMatched &&
                  drugs.length > 0 && (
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
                          &ldquo;{routeParams.q || routeParams.indication}
                          &rdquo;
                        </strong>
                        . Menampilkan hasil paling mirip
                        {catalogCorrectedTerms.length > 0
                          ? `: ${catalogCorrectedTerms.slice(0, 4).join(", ")}`
                          : "."}
                      </div>
                    </div>
                  )}

                {/* Skeleton Loading saat katalog pertama kali dimuat */}
                {loading && drugs.length === 0 && (
                  <div
                    aria-label="Memuat daftar obat"
                    className="grid grid-cols-1 gap-4 md:grid-cols-2"
                  >
                    {Array.from({ length: 6 }).map((_, idx) => (
                      <div
                        key={idx}
                        className="flex animate-pulse flex-col overflow-hidden rounded-xl border border-[#E2E8F0] bg-[#FFFFFF]"
                      >
                        <div className="h-10 border-b border-[#E2E8F0] bg-[#F8FAFC] px-4 py-2.5" />
                        <div className="flex flex-col gap-3 p-4">
                          <div className="h-5 w-2/3 rounded bg-[#E2E8F0]" />
                          <div className="h-3.5 w-1/2 rounded bg-[#EDF4F0]" />
                          <div className="h-3.5 w-4/5 rounded bg-[#F1F5F9]" />
                          <div className="flex gap-2 pt-1">
                            <div className="h-6 w-20 rounded-full bg-[#F1F5F9]" />
                            <div className="h-6 w-24 rounded-full bg-[#F1F5F9]" />
                          </div>
                        </div>
                        <div className="mt-auto flex items-center justify-between border-t border-[#E2E8F0] bg-[#FAFCFB] px-4 py-3">
                          <div className="h-8 w-24 rounded bg-[#E2E8F0]" />
                          <div className="h-9 w-28 rounded-md bg-[#E2E8F0]" />
                        </div>
                      </div>
                    ))}
                  </div>
                )}

                {!loading && drugs.length === 0 && !error && (
                  <div className="flex flex-col items-center gap-2.5 rounded-xl border border-[#E2E8F0] bg-[#FFFFFF] px-6 py-12 text-center">
                    <span className="inline-flex h-12 w-12 items-center justify-center rounded-full bg-[#EDF4F0] text-[#1A4B36]">
                      <Search className="h-6 w-6" />
                    </span>
                    <h2 className="text-xl font-bold text-[#1A4B36]">
                      Tidak ada obat yang cocok
                    </h2>
                    <p className="max-w-[460px] text-sm leading-[1.6] text-[#475569]">
                      Coba ubah kata kunci pencarian, pilih tab{" "}
                      <strong className="font-semibold text-[#0F172A]">
                        Semua Sumber
                      </strong>
                      , atau hapus sebagian filter di sisi kiri.
                    </p>
                    <button
                      type="button"
                      onClick={handleReset}
                      className="mt-2 inline-flex h-[42px] items-center justify-center gap-2 rounded-lg border border-[#1A4B36] bg-[#1A4B36] px-5 text-sm font-semibold text-[#FFFFFF] hover:bg-[#123826]"
                    >
                      <RotateCcw className="h-4 w-4" />
                      Reset semua filter
                    </button>
                  </div>
                )}

                {/* VIEW KARTU OBAT (Hierarki klinis bersih & mudah dipindai) */}
                {viewMode === "cards" && drugs.length > 0 && (
                  <div
                    className={`grid grid-cols-1 gap-4 md:grid-cols-2 transition-opacity ${
                      loading ? "opacity-60" : "opacity-100"
                    }`}
                  >
                    {drugs.map((drug) => {
                      const score = drug.empirical_safety_score;
                      const scoreStyle =
                        score !== null && score !== undefined
                          ? getSafetyScoreStyle(score)
                          : null;
                      const activeIngText =
                        drug.active_ingredients &&
                        drug.active_ingredients.length > 0
                          ? drug.active_ingredients.slice(0, 2).join(", ")
                          : null;
                      const classText =
                        drug.therapeutic_class ||
                        drug.pharmacologic_epc?.[0] ||
                        null;
                      const visibleIndications = drug.indications.slice(0, 3);
                      const remainingIndications =
                        drug.indications.length - visibleIndications.length;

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
                          className="group flex h-full cursor-pointer flex-col overflow-hidden rounded-xl border border-[#E2E8F0] bg-[#FFFFFF] transition-colors hover:border-[#1A4B36] focus:outline-none focus:ring-2 focus:ring-[#1A4B36]"
                        >
                          {/* Baris Metadata Atas: Golongan + Sumber + ATC */}
                          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E2E8F0] bg-[#F8FAFC] px-4 py-2.5">
                            <span
                              className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs font-bold leading-none ${getCategoryStyle(
                                drug.drug_category
                              )}`}
                            >
                              {drug.drug_category || "Info Obat"}
                            </span>

                            <div className="flex items-center gap-1.5">
                              {drug.atc_code && (
                                <span
                                  title={`Kode WHO ATC ${drug.atc_code}`}
                                  className="rounded border border-[#CBD5E1] bg-[#FFFFFF] px-2 py-0.5 font-mono text-[11px] font-semibold text-[#334155]"
                                >
                                  ATC {drug.atc_code}
                                </span>
                              )}
                              <span className="text-[11px] font-semibold text-[#64748B]">
                                {drug.catalog_source || "MediFinder"}
                              </span>
                            </div>
                          </div>

                          {/* Isi Utama Kartu */}
                          <div className="flex flex-1 flex-col gap-3.5 p-4">
                            <div className="flex items-start justify-between gap-3">
                              <div className="flex min-w-0 flex-1 flex-col gap-1">
                                <h3 className="text-[18px] font-bold leading-[1.3] text-[#123826] group-hover:text-[#1A4B36]">
                                  {drug.name}
                                </h3>

                                {drug.brand_names &&
                                  drug.brand_names.length > 0 && (
                                    <p className="truncate text-xs font-semibold text-[#1A4B36]">
                                      Merek:{" "}
                                      <span className="font-medium">
                                        {drug.brand_names
                                          .slice(0, 3)
                                          .join(", ")}
                                      </span>
                                    </p>
                                  )}

                                {activeIngText && (
                                  <p className="text-xs leading-[1.45] text-[#475569]">
                                    <span className="font-semibold text-[#334155]">
                                      Zat aktif:
                                    </span>{" "}
                                    {activeIngText}
                                  </p>
                                )}

                                {classText && (
                                  <p className="line-clamp-1 text-xs text-[#64748B]">
                                    {classText}
                                  </p>
                                )}
                              </div>

                              {/* Indikator Skor Keamanan Empiris */}
                              {score !== null &&
                                score !== undefined &&
                                scoreStyle && (
                                  <div
                                    title="Skor keamanan empiris (0-100) berdasarkan laporan keamanan obat"
                                    className={`flex flex-none flex-col items-center rounded-lg border px-2.5 py-2 text-center ${scoreStyle.box}`}
                                  >
                                    <span className="inline-flex items-center gap-1 text-[10px] font-bold uppercase tracking-[0.03em] text-[#475569]">
                                      <ShieldCheck className="h-3 w-3" />
                                      Aman
                                    </span>
                                    <span
                                      className={`mt-0.5 text-lg font-bold leading-none ${scoreStyle.num}`}
                                    >
                                      {score}
                                      <span className="text-[11px] font-medium text-[#64748B]">
                                        /100
                                      </span>
                                    </span>
                                    <span
                                      className={`mt-1 text-[10px] font-semibold ${scoreStyle.num}`}
                                    >
                                      {scoreStyle.label}
                                    </span>
                                  </div>
                                )}
                            </div>

                            {/* Kegunaan Utama */}
                            {visibleIndications.length > 0 && (
                              <div className="flex flex-col gap-1.5">
                                <span className="text-[11px] font-semibold uppercase tracking-[0.04em] text-[#64748B]">
                                  Kegunaan utama
                                </span>
                                <div className="flex flex-wrap gap-1.5">
                                  {visibleIndications.map((ind) => (
                                    <span
                                      key={ind}
                                      className="rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-2.5 py-1 text-xs font-medium text-[#334155]"
                                    >
                                      {ind}
                                    </span>
                                  ))}
                                  {remainingIndications > 0 && (
                                    <span className="rounded-md bg-[#EDF4F0] px-2 py-1 text-xs font-semibold text-[#1A4B36]">
                                      +{remainingIndications} lainnya
                                    </span>
                                  )}
                                </div>
                              </div>
                            )}
                          </div>

                          {/* Footer Kartu: Harga / Laporan + Tombol Detail */}
                          <div className="mt-auto flex items-center justify-between gap-3 border-t border-[#E2E8F0] bg-[#FAFCFB] px-4 py-3">
                            <div className="flex flex-col gap-0.5">
                              <span className="text-[11px] font-medium text-[#64748B]">
                                {drug.het_price_idr
                                  ? "Kisaran Harga (HET)"
                                  : "Laporan Efek Samping"}
                              </span>
                              <span className="text-[15px] font-bold text-[#0F172A]">
                                {drug.het_price_idr
                                  ? formatIdr(drug.het_price_idr)
                                  : `${formatNum(
                                      drug.faers_report_count ?? 0
                                    )} laporan`}
                              </span>
                            </div>
                            <span className="inline-flex h-[38px] items-center gap-1.5 rounded-lg bg-[#1A4B36] px-3.5 text-sm font-semibold text-[#FFFFFF] group-hover:bg-[#123826]">
                              Lihat Detail
                              <ChevronRight className="h-4 w-4" />
                            </span>
                          </div>
                        </article>
                      );
                    })}
                  </div>
                )}

                {/* VIEW TABEL */}
                {viewMode === "table" && drugs.length > 0 && (
                  <div
                    className={`overflow-x-auto rounded-xl border border-[#E2E8F0] bg-[#FFFFFF] transition-opacity ${
                      loading ? "opacity-60" : "opacity-100"
                    }`}
                  >
                    <table className="w-full min-w-[920px] border-collapse text-left text-sm">
                      <thead>
                        <tr className="border-b border-[#E2E8F0] bg-[#EDF4F0] text-xs font-semibold uppercase tracking-[0.04em] text-[#475569]">
                          <th className="px-5 py-3">Obat &amp; Harga</th>
                          <th className="px-4 py-3">Golongan</th>
                          <th className="px-4 py-3">Kelas Obat</th>
                          <th className="px-4 py-3">Kode ATC</th>
                          <th className="px-4 py-3">Kegunaan Utama</th>
                          <th className="px-4 py-3">Skor Aman</th>
                          <th className="px-5 py-3 text-right">Aksi</th>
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
                            className="cursor-pointer hover:bg-[#F2F6F3]"
                          >
                            <td className="px-5 py-3.5">
                              <div className="text-[15px] font-bold text-[#123826]">
                                {drug.name}
                              </div>
                              <div className="mt-0.5 text-xs text-[#475569]">
                                {drug.het_price_idr
                                  ? `HET ${formatIdr(drug.het_price_idr)}`
                                  : `${formatNum(
                                      drug.faers_report_count ?? 0
                                    )} laporan efek samping`}
                              </div>
                            </td>
                            <td className="px-4 py-3.5">
                              <span
                                className={`inline-block rounded px-2 py-1.5 text-xs font-semibold leading-none ${getCategoryStyle(
                                  drug.drug_category
                                )}`}
                              >
                                {drug.drug_category ||
                                  drug.catalog_source ||
                                  "-"}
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
                            <td className="px-5 py-3.5 text-right">
                              <span className="inline-flex items-center gap-1 font-semibold text-[#1A4B36]">
                                Detail
                                <ChevronRight className="h-4 w-4" />
                              </span>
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
                      className="inline-flex h-[42px] items-center gap-1 rounded-lg border border-[#CBD5E1] bg-[#FFFFFF] px-3 text-sm font-medium text-[#0F172A] hover:bg-[#EDF4F0] disabled:cursor-not-allowed disabled:text-[#64748B] disabled:opacity-60"
                    >
                      <ChevronLeft className="h-4 w-4" />
                      Sebelumnya
                    </button>
                    {getPageNumbers(
                      pagination.page,
                      pagination.total_pages
                    ).map((p, idx) =>
                      p === "..." ? (
                        <span
                          key={`ellipsis-${idx}`}
                          className="inline-flex h-[42px] min-w-[42px] items-center justify-center rounded-lg border border-[#CBD5E1] bg-[#FFFFFF] px-3 text-sm text-[#475569]"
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
                          className={`h-[42px] min-w-[42px] rounded-lg border px-3 text-sm font-medium ${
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
                      className="inline-flex h-[42px] items-center gap-1 rounded-lg border border-[#CBD5E1] bg-[#FFFFFF] px-3 text-sm font-medium text-[#0F172A] hover:bg-[#EDF4F0] disabled:cursor-not-allowed disabled:text-[#64748B] disabled:opacity-60"
                    >
                      Berikutnya
                      <ChevronRight className="h-4 w-4" />
                    </button>
                  </nav>
                )}
              </section>
            </div>

            <footer className="rounded-xl bg-[#1A4B36] px-6 py-5 text-[13px] leading-[1.6] text-[#D5E8DD]">
              Data obat bersumber dari BPOM, Farmaplus Kemenkes, dan FDA. Skor
              keamanan didasarkan pada laporan pengguna dan tidak menggantikan
              konsultasi dengan dokter atau apoteker.
            </footer>
          </main>
        </>
      )}

      {/* ================================================================= */}
      {/* MODE 2: CARI PEMICU EFEK SAMPING (FAERS + MedDRA + Demografi)     */}
      {/* ================================================================= */}
      {mode === "reaction" && (
        <>
          <section className="overflow-x-clip border-b-4 border-[#F2784B] bg-[#1A4B36]">
            <div className="mx-auto flex w-full max-w-[1200px] flex-wrap items-center justify-between gap-8 px-6 pb-8 pt-8 lg:pb-9 lg:pt-9">
              <div className="flex min-w-0 flex-[1_1_580px] flex-col gap-4">
                <div className="flex flex-col gap-2.5">
                  <h1 className="text-[clamp(32px,4.5vw,46px)] font-bold leading-[1.08] tracking-[-0.02em] text-[#FFFFFF]">
                    Cari Penyebab{" "}
                    <span className="text-[#F2784B]">Efek Samping</span>
                  </h1>
                  <span
                    aria-hidden="true"
                    className="block h-1 w-14 rounded-sm bg-[#F2784B]"
                  />
                  <p className="max-w-[620px] text-base font-medium leading-[1.55] text-[#D5E8DD] sm:text-[17px]">
                    Lacak obat apa yang paling sering dilaporkan memicu keluhan
                    tertentu berdasarkan laporan efek samping pasien{" "}
                    <strong className="font-bold text-[#FFFFFF]">
                      FDA FAERS
                    </strong>{" "}
                    dan terminologi{" "}
                    <strong className="font-bold text-[#FFFFFF]">MedDRA</strong>.
                  </p>
                </div>

                {/* Alur 3 Langkah Cepat */}
                <ol
                  aria-label="Alur pencarian efek samping"
                  className="flex flex-wrap items-center gap-x-5 gap-y-2 text-[13px] font-medium text-[#D5E8DD]"
                >
                  <li className="inline-flex items-center gap-2">
                    <span className="inline-flex h-5 w-5 flex-none items-center justify-center rounded-full bg-[#F2784B] text-[11px] font-bold text-[#FFFFFF]">
                      1
                    </span>
                    <span>Ketik atau pilih keluhan</span>
                  </li>
                  <li className="inline-flex items-center gap-2">
                    <span className="inline-flex h-5 w-5 flex-none items-center justify-center rounded-full bg-[#2C6B50] text-[11px] font-bold text-[#FFFFFF]">
                      2
                    </span>
                    <span>Saring usia &amp; jenis kelamin</span>
                  </li>
                  <li className="inline-flex items-center gap-2">
                    <span className="inline-flex h-5 w-5 flex-none items-center justify-center rounded-full bg-[#2C6B50] text-[11px] font-bold text-[#FFFFFF]">
                      3
                    </span>
                    <span>Bandingkan laporan &amp; buka detail</span>
                  </li>
                </ol>

                {/* Search Engine Efek Samping (selaras dengan Beranda & Katalog) */}
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    void runReactionSearch(
                      reactionQuery,
                      reactionAge,
                      reactionSex
                    );
                  }}
                  className="flex flex-wrap gap-2.5 pt-1"
                >
                  <label htmlFor="reaction-q" className="sr-only">
                    Keluhan atau efek samping yang dirasakan
                  </label>
                  <div className="relative flex min-w-0 flex-[1_1_280px]">
                    <Search
                      aria-hidden="true"
                      className="pointer-events-none absolute left-4 top-[18px] h-5 w-5 text-[#475569]"
                    />
                    <input
                      id="reaction-q"
                      type="text"
                      value={reactionQuery}
                      onChange={(e) => setReactionQuery(e.target.value)}
                      placeholder="Ketik keluhan atau efek samping (mis. Mual, Pusing, Insomnia, Ruam)"
                      className="h-14 w-full rounded-lg border border-[#FFFFFF] bg-[#FFFFFF] pl-[46px] pr-11 text-base text-[#0F172A] placeholder:text-[#64748B] focus:outline-none"
                    />
                    {reactionQuery && (
                      <button
                        type="button"
                        aria-label="Hapus kata kunci efek samping"
                        onClick={() => setReactionQuery("")}
                        className="absolute right-2 top-2 inline-flex h-10 w-10 items-center justify-center rounded-md text-[#64748B] hover:bg-[#F1F5F9] hover:text-[#0F172A]"
                      >
                        <X className="h-4 w-4" />
                      </button>
                    )}
                  </div>
                  <button
                    type="submit"
                    disabled={reactionLoading}
                    className="inline-flex h-14 items-center justify-center gap-2 rounded-lg border border-[#F2784B] bg-[#F2784B] px-7 text-base font-bold text-[#FFFFFF] hover:bg-[#E4673A] disabled:opacity-60"
                  >
                    {reactionLoading ? "Mencari..." : "Cari Penyebab"}
                  </button>
                </form>

                {/* Pintasan Keluhan Populer */}
                <div className="flex flex-col gap-2">
                  <span
                    id="reaction-pintasan"
                    className="text-xs font-semibold uppercase tracking-[0.05em] text-[#D5E8DD]"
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
                        reactionAppliedQuery.toLowerCase() ===
                        rx.query.toLowerCase();
                      return (
                        <button
                          key={rx.query}
                          type="button"
                          aria-pressed={active}
                          onClick={() => {
                            setReactionQuery(rx.query);
                            void runReactionSearch(
                              rx.query,
                              reactionAge,
                              reactionSex
                            );
                          }}
                          className={`min-h-[38px] rounded-full px-3.5 text-sm transition-colors ${
                            active
                              ? "border border-[#FFFFFF] bg-[#FFFFFF] font-bold text-[#1A4B36]"
                              : "border border-[#8FB5A1] bg-transparent font-medium text-[#FFFFFF] hover:bg-[#235C43]"
                          }`}
                        >
                          {rx.label}
                        </button>
                      );
                    })}
                  </div>
                </div>
              </div>

              {/* Ilustrasi 2D Efek Samping */}
              <div
                aria-hidden="true"
                className="hidden flex-[0_1_250px] justify-center lg:flex"
              >
                <SideEffectIllustration className="block h-auto w-[220px]" />
              </div>
            </div>
          </section>

          <main className="mx-auto flex w-full max-w-[1200px] flex-col gap-6 px-6 pb-24 pt-7">
            {/* Tombol Filter Pasien di layar kecil */}
            <div className="flex items-center justify-between gap-3 lg:hidden">
              <button
                type="button"
                aria-expanded={reactionMobileFilterOpen}
                onClick={() => setReactionMobileFilterOpen((prev) => !prev)}
                className="inline-flex h-[44px] items-center gap-2 rounded-lg border border-[#CBD5E1] bg-[#FFFFFF] px-4 text-sm font-semibold text-[#0F172A] hover:bg-[#F8FAFC]"
              >
                <Users className="h-4 w-4 text-[#1A4B36]" />
                <span>Filter Pasien</span>
                {reactionActiveFilterCount > 0 && (
                  <span className="inline-flex h-5 min-w-[20px] items-center justify-center rounded-full bg-[#1A4B36] px-1.5 text-xs font-bold text-[#FFFFFF]">
                    {reactionActiveFilterCount}
                  </span>
                )}
                <ChevronDown
                  className={`h-4 w-4 text-[#64748B] transition-transform ${
                    reactionMobileFilterOpen ? "rotate-180" : ""
                  }`}
                />
              </button>

              {reactionActiveFilterCount > 0 && (
                <button
                  type="button"
                  onClick={() => {
                    setReactionAge("");
                    setReactionSex("");
                  }}
                  className="inline-flex h-[44px] items-center gap-1.5 rounded-lg border border-[#CBD5E1] bg-[#FFFFFF] px-3.5 text-sm font-semibold text-[#475569] hover:text-[#0F172A]"
                >
                  <RotateCcw className="h-3.5 w-3.5" />
                  Reset
                </button>
              )}
            </div>

            <div className="flex flex-col items-start gap-6 lg:flex-row">
              {/* SIDEBAR FILTER PASIEN (Sticky di desktop) */}
              <aside
                aria-label="Filter profil pasien"
                className={`${
                  reactionMobileFilterOpen ? "flex" : "hidden"
                } w-full flex-col gap-5 rounded-xl border border-[#E2E8F0] bg-[#FFFFFF] p-5 lg:sticky lg:top-6 lg:flex lg:w-[290px] lg:flex-none`}
              >
                <div className="flex items-center justify-between gap-2 border-b border-[#E2E8F0] pb-3.5">
                  <div className="flex items-center gap-2">
                    <Users className="h-4 w-4 text-[#1A4B36]" />
                    <h2 className="text-[17px] font-bold tracking-[-0.01em] text-[#1A4B36]">
                      Filter Pasien
                    </h2>
                    {reactionActiveFilterCount > 0 && (
                      <span className="inline-flex h-5 min-w-[20px] items-center justify-center rounded-full bg-[#EDF4F0] px-1.5 text-xs font-bold text-[#1A4B36]">
                        {reactionActiveFilterCount}
                      </span>
                    )}
                  </div>
                  {reactionActiveFilterCount > 0 && (
                    <button
                      type="button"
                      onClick={() => {
                        setReactionAge("");
                        setReactionSex("");
                      }}
                      className="inline-flex items-center gap-1 text-xs font-semibold text-[#991B1B] hover:underline"
                    >
                      <RotateCcw className="h-3.5 w-3.5" />
                      Reset
                    </button>
                  )}
                </div>

                {/* Kelompok Usia — 1 klik langsung saring */}
                <div className="flex flex-col gap-2">
                  <span className="text-xs font-bold uppercase tracking-[0.04em] text-[#475569]">
                    Kelompok Usia
                  </span>
                  <div
                    role="radiogroup"
                    aria-label="Kelompok usia pasien"
                    className="flex flex-col gap-1"
                  >
                    {REACTION_AGE_OPTIONS.map((opt) => {
                      const active = reactionAge === opt.value;
                      return (
                        <button
                          key={opt.value || "all-age"}
                          type="button"
                          role="radio"
                          aria-checked={active}
                          onClick={() => setReactionAge(opt.value)}
                          className={`flex min-h-[38px] w-full items-center justify-between rounded-lg border px-3 py-1.5 text-left text-sm transition-colors ${
                            active
                              ? "border-[#1A4B36] bg-[#EDF4F0] font-semibold text-[#123826]"
                              : "border-transparent bg-transparent font-medium text-[#334155] hover:bg-[#F8FAFC]"
                          }`}
                        >
                          <span>{opt.label}</span>
                          {active && (
                            <span
                              aria-hidden="true"
                              className="h-2 w-2 rounded-full bg-[#1A4B36]"
                            />
                          )}
                        </button>
                      );
                    })}
                  </div>
                </div>

                {/* Jenis Kelamin — 1 klik langsung saring */}
                <div className="flex flex-col gap-2 border-t border-[#E2E8F0] pt-4">
                  <span className="text-xs font-bold uppercase tracking-[0.04em] text-[#475569]">
                    Jenis Kelamin
                  </span>
                  <div
                    role="radiogroup"
                    aria-label="Jenis kelamin pasien"
                    className="flex flex-col gap-1"
                  >
                    {REACTION_SEX_OPTIONS.map((opt) => {
                      const active = reactionSex === opt.value;
                      return (
                        <button
                          key={opt.value || "all-sex"}
                          type="button"
                          role="radio"
                          aria-checked={active}
                          onClick={() => setReactionSex(opt.value)}
                          className={`flex min-h-[38px] w-full items-center justify-between rounded-lg border px-3 py-1.5 text-left text-sm transition-colors ${
                            active
                              ? "border-[#1A4B36] bg-[#EDF4F0] font-semibold text-[#123826]"
                              : "border-transparent bg-transparent font-medium text-[#334155] hover:bg-[#F8FAFC]"
                          }`}
                        >
                          <span>{opt.label}</span>
                          {active && (
                            <span
                              aria-hidden="true"
                              className="h-2 w-2 rounded-full bg-[#1A4B36]"
                            />
                          )}
                        </button>
                      );
                    })}
                  </div>
                </div>

                {/* Panduan singkat membaca metrik */}
                <div className="flex flex-col gap-1.5 rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] p-3 text-xs leading-[1.5] text-[#475569]">
                  <span className="font-bold text-[#0F172A]">
                    Cara membaca data
                  </span>
                  <p>
                    Obat diurutkan dari jumlah laporan terbanyak. Bandingkan
                    angka <strong className="text-[#0F172A]">Serius</strong>,{" "}
                    <strong className="text-[#0F172A]">Fatal</strong>, dan{" "}
                    <strong className="text-[#0F172A]">Skor Aman</strong> lalu
                    klik kartu untuk detail lengkapnya.
                  </p>
                </div>
              </aside>

              {/* CONTAINER HASIL EFEK SAMPING */}
              <section
                aria-label="Obat terlapor"
                className="flex min-w-0 w-full flex-1 flex-col gap-4"
              >
                {/* Toolbar Hasil Terpadu */}
                <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[#E2E8F0] bg-[#FFFFFF] px-4 py-3.5">
                  <div className="flex min-w-0 flex-col gap-0.5">
                    <h2
                      aria-live="polite"
                      className="text-lg font-bold tracking-[-0.01em] text-[#1A4B36]"
                    >
                      {reactionLoading && reactionHits.length === 0
                        ? `Mencari obat untuk "${reactionAppliedQuery}"...`
                        : `Obat terlapor untuk "${reactionAppliedQuery}"`}
                    </h2>
                    <p className="text-xs text-[#475569]">
                      {reactionHits.length > 0
                        ? `${formatNum(reactionHits.length)} obat ditemukan · `
                        : ""}
                      {reactionStrataParts.length > 0
                        ? `Profil pasien: ${reactionStrataParts.join(
                            ", "
                          )} · Diurutkan dari laporan terbanyak`
                        : "Seluruh kelompok pasien · Diurutkan dari laporan terbanyak"}
                    </p>
                  </div>

                  {/* Toggle Kartu / Tabel */}
                  <div
                    role="group"
                    aria-label="Mode tampilan efek samping"
                    className="inline-flex"
                  >
                    <button
                      type="button"
                      aria-pressed={reactionViewMode === "cards"}
                      onClick={() => setReactionViewMode("cards")}
                      className={`inline-flex h-[38px] items-center gap-1.5 rounded-l-md border px-3 text-xs font-semibold transition-colors ${
                        reactionViewMode === "cards"
                          ? "border-[#1A4B36] bg-[#1A4B36] text-[#FFFFFF]"
                          : "border-[#CBD5E1] bg-[#FFFFFF] text-[#0F172A] hover:bg-[#F8FAFC]"
                      }`}
                    >
                      <LayoutGrid className="h-3.5 w-3.5" />
                      Kartu
                    </button>
                    <button
                      type="button"
                      aria-pressed={reactionViewMode === "table"}
                      onClick={() => setReactionViewMode("table")}
                      className={`inline-flex h-[38px] items-center gap-1.5 rounded-r-md border border-l-0 px-3 text-xs font-semibold transition-colors ${
                        reactionViewMode === "table"
                          ? "border-[#1A4B36] bg-[#1A4B36] text-[#FFFFFF]"
                          : "border-[#CBD5E1] bg-[#FFFFFF] text-[#0F172A] hover:bg-[#F8FAFC]"
                      }`}
                    >
                      <Table2 className="h-3.5 w-3.5" />
                      Tabel
                    </button>
                  </div>
                </div>

                {/* Bar Filter Pasien Aktif */}
                {reactionActiveFilterCount > 0 && (
                  <div
                    aria-label="Filter pasien aktif"
                    className="flex flex-wrap items-center gap-2 rounded-lg border border-[#D5E8DD] bg-[#FFFFFF] px-4 py-2.5"
                  >
                    <span className="text-xs font-bold uppercase tracking-[0.04em] text-[#475569]">
                      Filter pasien aktif:
                    </span>
                    {reactionAge && (
                      <span className="inline-flex items-center gap-1 rounded-full border border-[#B5D3C3] bg-[#EDF4F0] py-1 pl-3 pr-1.5 text-xs font-semibold text-[#123826]">
                        <span>
                          Usia:{" "}
                          {REACTION_AGE_OPTIONS.find(
                            (o) => o.value === reactionAge
                          )?.label || reactionAge}
                        </span>
                        <button
                          type="button"
                          aria-label="Hapus filter usia"
                          onClick={() => setReactionAge("")}
                          className="inline-flex h-5 w-5 items-center justify-center rounded-full text-[#123826] hover:bg-[#D5E8DD] hover:text-[#991B1B]"
                        >
                          <X className="h-3 w-3" />
                        </button>
                      </span>
                    )}
                    {reactionSex && (
                      <span className="inline-flex items-center gap-1 rounded-full border border-[#B5D3C3] bg-[#EDF4F0] py-1 pl-3 pr-1.5 text-xs font-semibold text-[#123826]">
                        <span>
                          Jenis kelamin:{" "}
                          {REACTION_SEX_OPTIONS.find(
                            (o) => o.value === reactionSex
                          )?.label || reactionSex}
                        </span>
                        <button
                          type="button"
                          aria-label="Hapus filter jenis kelamin"
                          onClick={() => setReactionSex("")}
                          className="inline-flex h-5 w-5 items-center justify-center rounded-full text-[#123826] hover:bg-[#D5E8DD] hover:text-[#991B1B]"
                        >
                          <X className="h-3 w-3" />
                        </button>
                      </span>
                    )}
                    <button
                      type="button"
                      onClick={() => {
                        setReactionAge("");
                        setReactionSex("");
                      }}
                      className="ml-auto text-xs font-semibold text-[#991B1B] hover:underline"
                    >
                      Hapus semua
                    </button>
                  </div>
                )}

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

                {/* Skeleton Loading */}
                {reactionLoading && reactionHits.length === 0 && (
                  <div
                    aria-label="Memuat obat terlapor"
                    className="grid grid-cols-1 gap-4 md:grid-cols-2"
                  >
                    {Array.from({ length: 6 }).map((_, idx) => (
                      <div
                        key={idx}
                        className="flex animate-pulse flex-col overflow-hidden rounded-xl border border-[#E2E8F0] bg-[#FFFFFF]"
                      >
                        <div className="h-10 border-b border-[#E2E8F0] bg-[#F8FAFC]" />
                        <div className="flex flex-col gap-3 p-4">
                          <div className="h-5 w-2/3 rounded bg-[#E2E8F0]" />
                          <div className="h-14 w-full rounded-lg bg-[#F1F5F9]" />
                        </div>
                        <div className="mt-auto flex items-center justify-between border-t border-[#E2E8F0] bg-[#FAFCFB] px-4 py-3">
                          <div className="h-5 w-28 rounded bg-[#E2E8F0]" />
                          <div className="h-9 w-28 rounded-md bg-[#E2E8F0]" />
                        </div>
                      </div>
                    ))}
                  </div>
                )}

                {/* Empty State */}
                {!reactionLoading &&
                  !reactionError &&
                  reactionHits.length === 0 && (
                    <div className="flex flex-col items-center gap-2.5 rounded-xl border border-[#E2E8F0] bg-[#FFFFFF] px-6 py-12 text-center">
                      <span className="inline-flex h-12 w-12 items-center justify-center rounded-full bg-[#EDF4F0] text-[#1A4B36]">
                        <Search className="h-6 w-6" />
                      </span>
                      <h3 className="text-xl font-bold text-[#1A4B36]">
                        Keluhan tidak ditemukan
                      </h3>
                      <p className="max-w-[460px] text-sm leading-[1.6] text-[#475569]">
                        Coba ubah kata kunci keluhan, longgarkan filter usia
                        atau jenis kelamin, atau klik salah satu pintasan
                        keluhan populer di atas.
                      </p>
                      {reactionActiveFilterCount > 0 && (
                        <button
                          type="button"
                          onClick={() => {
                            setReactionAge("");
                            setReactionSex("");
                          }}
                          className="mt-2 inline-flex h-[42px] items-center justify-center gap-2 rounded-lg border border-[#1A4B36] bg-[#1A4B36] px-5 text-sm font-semibold text-[#FFFFFF] hover:bg-[#123826]"
                        >
                          <RotateCcw className="h-4 w-4" />
                          Reset filter pasien
                        </button>
                      )}
                    </div>
                  )}

                {/* VIEW KARTU EFEK SAMPING */}
                {reactionViewMode === "cards" && reactionHits.length > 0 && (
                  <div
                    className={`grid grid-cols-1 gap-4 md:grid-cols-2 transition-opacity ${
                      reactionLoading ? "opacity-60" : "opacity-100"
                    }`}
                  >
                    {reactionHits.map((hit, idx) => {
                      const score = hit.empirical_safety_score;
                      const scoreStyle =
                        score !== null && score !== undefined
                          ? getSafetyScoreStyle(score)
                          : null;
                      return (
                        <article
                          key={`${hit.drug_id}-${hit.effect}-${hit.stratum_info ?? "all"}`}
                          className="flex h-full flex-col overflow-hidden rounded-xl border border-[#E2E8F0] bg-[#FFFFFF] transition-colors hover:border-[#1A4B36]"
                        >
                          {/* Baris Metadata Atas: Keluhan & Peringkat */}
                          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E2E8F0] bg-[#F8FAFC] px-4 py-2.5">
                            <span className="truncate text-xs font-bold text-[#9A3412]">
                              {hit.id_label
                                ? `${hit.id_label} (${hit.effect})`
                                : hit.effect}
                            </span>
                            <span className="flex-none rounded bg-[#EDF4F0] px-2 py-0.5 text-[11px] font-bold text-[#123826]">
                              #{idx + 1} Terbanyak
                            </span>
                          </div>

                          {/* Isi Utama Kartu */}
                          <div className="flex flex-1 flex-col gap-3.5 p-4">
                            <div className="flex items-start justify-between gap-3">
                              <div className="min-w-0 flex-1">
                                <button
                                  type="button"
                                  onClick={() => onSelectDrug(hit.drug_id)}
                                  className="text-left text-[18px] font-bold leading-[1.3] text-[#123826] hover:text-[#1A4B36] hover:underline"
                                >
                                  {hit.drug_name}
                                </button>
                                {hit.stratum_info ? (
                                  <p className="mt-1 text-xs capitalize text-[#475569]">
                                    Kelompok pasien: {hit.stratum_info}
                                  </p>
                                ) : (
                                  <p className="mt-1 text-xs text-[#64748B]">
                                    Seluruh kelompok pasien terlapor
                                  </p>
                                )}
                              </div>

                              {score !== null &&
                                score !== undefined &&
                                scoreStyle && (
                                  <div
                                    title="Skor keamanan empiris obat (0-100)"
                                    className={`flex flex-none flex-col items-center rounded-lg border px-2.5 py-2 text-center ${scoreStyle.box}`}
                                  >
                                    <span className="inline-flex items-center gap-1 text-[10px] font-bold uppercase tracking-[0.03em] text-[#475569]">
                                      <ShieldCheck className="h-3 w-3" />
                                      Aman
                                    </span>
                                    <span
                                      className={`mt-0.5 text-lg font-bold leading-none ${scoreStyle.num}`}
                                    >
                                      {score}
                                      <span className="text-[11px] font-medium text-[#64748B]">
                                        /100
                                      </span>
                                    </span>
                                    <span
                                      className={`mt-1 text-[10px] font-semibold ${scoreStyle.num}`}
                                    >
                                      {scoreStyle.label}
                                    </span>
                                  </div>
                                )}
                            </div>

                            {/* Grid 3 Metrik Laporan */}
                            <div className="grid grid-cols-3 gap-2 rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] p-3">
                              <div className="flex flex-col gap-0.5">
                                <span className="text-[11px] font-medium text-[#64748B]">
                                  Total Laporan
                                </span>
                                <strong className="text-base font-bold text-[#0F172A]">
                                  {formatNum(hit.report_count)}
                                </strong>
                              </div>
                              <div className="flex flex-col gap-0.5 border-l border-[#E2E8F0] pl-2.5">
                                <span className="text-[11px] font-medium text-[#64748B]">
                                  Kasus Serius
                                </span>
                                <strong className="text-base font-bold text-[#9A3412]">
                                  {formatNum(hit.serious_count)}
                                </strong>
                              </div>
                              <div className="flex flex-col gap-0.5 border-l border-[#E2E8F0] pl-2.5">
                                <span className="text-[11px] font-medium text-[#64748B]">
                                  Kasus Fatal
                                </span>
                                <strong
                                  className={`text-base font-bold ${
                                    (hit.death_count ?? 0) > 0
                                      ? "text-[#991B1B]"
                                      : "text-[#0F172A]"
                                  }`}
                                >
                                  {formatNum(hit.death_count)}
                                </strong>
                              </div>
                            </div>
                          </div>

                          {/* Footer Kartu: Referensi + Lihat Detail */}
                          <div className="mt-auto flex items-center justify-between gap-3 border-t border-[#E2E8F0] bg-[#FAFCFB] px-4 py-3">
                            <div className="flex flex-wrap items-center gap-3">
                              {hit.meddra_uri && (
                                <a
                                  href={hit.meddra_uri}
                                  target="_blank"
                                  rel="noreferrer"
                                  className="inline-flex items-center gap-1 text-xs font-semibold text-[#1A4B36] hover:underline"
                                >
                                  MedDRA
                                  <ExternalLink className="h-3 w-3" />
                                </a>
                              )}
                              {hit.wikidata_uri && (
                                <a
                                  href={hit.wikidata_uri}
                                  target="_blank"
                                  rel="noreferrer"
                                  className="inline-flex items-center gap-1 text-xs font-semibold text-[#1A4B36] hover:underline"
                                >
                                  Wikidata
                                  <ExternalLink className="h-3 w-3" />
                                </a>
                              )}
                              {!hit.meddra_uri && !hit.wikidata_uri && (
                                <span className="text-xs text-[#64748B]">
                                  Sumber: FDA FAERS
                                </span>
                              )}
                            </div>

                            <button
                              type="button"
                              onClick={() => onSelectDrug(hit.drug_id)}
                              className="inline-flex h-[38px] items-center gap-1.5 rounded-lg bg-[#1A4B36] px-3.5 text-sm font-semibold text-[#FFFFFF] hover:bg-[#123826]"
                            >
                              Lihat Detail
                              <ChevronRight className="h-4 w-4" />
                            </button>
                          </div>
                        </article>
                      );
                    })}
                  </div>
                )}

                {/* VIEW TABEL EFEK SAMPING */}
                {reactionViewMode === "table" && reactionHits.length > 0 && (
                  <div
                    className={`overflow-x-auto rounded-xl border border-[#E2E8F0] bg-[#FFFFFF] transition-opacity ${
                      reactionLoading ? "opacity-60" : "opacity-100"
                    }`}
                  >
                    <table className="w-full min-w-[860px] border-collapse text-left text-sm">
                      <thead>
                        <tr className="border-b border-[#E2E8F0] bg-[#EDF4F0] text-xs font-semibold uppercase tracking-[0.04em] text-[#475569]">
                          <th className="px-5 py-3">Nama Obat</th>
                          <th className="px-4 py-3">Keluhan / Efek Samping</th>
                          <th className="px-4 py-3">Total Laporan</th>
                          <th className="px-4 py-3">Serius / Fatal</th>
                          <th className="px-4 py-3">Skor Aman</th>
                          <th className="px-4 py-3">Referensi</th>
                          <th className="px-5 py-3 text-right">Aksi</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-[#E2E8F0]">
                        {reactionHits.map((hit) => (
                          <tr
                            key={`${hit.drug_id}-${hit.effect}-${hit.stratum_info ?? "all"}`}
                            className="hover:bg-[#F2F6F3]"
                          >
                            <td className="px-5 py-3.5">
                              <button
                                type="button"
                                onClick={() => onSelectDrug(hit.drug_id)}
                                className="text-left text-[15px] font-bold text-[#123826] hover:text-[#1A4B36] hover:underline"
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
                              {hit.id_label
                                ? `${hit.id_label} (${hit.effect})`
                                : hit.effect}
                            </td>
                            <td className="px-4 py-3.5 font-bold text-[#0F172A]">
                              {formatNum(hit.report_count)}
                            </td>
                            <td className="px-4 py-3.5">
                              <span className="font-semibold text-[#9A3412]">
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
                            <td className="px-4 py-3.5">
                              <div className="flex flex-wrap gap-3">
                                {hit.meddra_uri && (
                                  <a
                                    href={hit.meddra_uri}
                                    target="_blank"
                                    rel="noreferrer"
                                    className="inline-flex items-center gap-1 text-xs font-semibold text-[#1A4B36] hover:underline"
                                  >
                                    MedDRA
                                    <ExternalLink className="h-3 w-3" />
                                  </a>
                                )}
                                {hit.wikidata_uri && (
                                  <a
                                    href={hit.wikidata_uri}
                                    target="_blank"
                                    rel="noreferrer"
                                    className="inline-flex items-center gap-1 text-xs font-semibold text-[#1A4B36] hover:underline"
                                  >
                                    Wikidata
                                    <ExternalLink className="h-3 w-3" />
                                  </a>
                                )}
                              </div>
                            </td>
                            <td className="px-5 py-3.5 text-right">
                              <button
                                type="button"
                                onClick={() => onSelectDrug(hit.drug_id)}
                                className="inline-flex items-center gap-1 font-semibold text-[#1A4B36] hover:underline"
                              >
                                Detail
                                <ChevronRight className="h-4 w-4" />
                              </button>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </section>
            </div>

            <footer className="rounded-xl bg-[#1A4B36] px-6 py-5 text-[13px] leading-[1.6] text-[#D5E8DD]">
              Data laporan efek samping berasal dari laporan pengguna setelah
              obat beredar dan bukan merupakan bukti sebab-akibat langsung.
              Konsultasikan keluhan Anda dengan dokter atau apoteker.
            </footer>
          </main>
        </>
      )}

      {/* ================================================================= */}
      {/* MODE 3: CEK INTERAKSI OBAT (Konsep Meja Pemeriksaan 2 Tahap)      */}
      {/* ================================================================= */}
      {mode === "checker" && (
        <>
          {/* Tajuk Editorial Ringkas (tanpa kolom cari di hero — berbeda dari Katalog & Efek Samping) */}
          <section className="border-b-4 border-[#F2784B] bg-[#1A4B36]">
            <div className="mx-auto flex w-full max-w-[980px] flex-wrap items-center justify-between gap-6 px-6 py-7">
              <div className="flex min-w-0 flex-[1_1_480px] flex-col gap-2">
                <span className="text-xs font-bold uppercase tracking-[0.08em] text-[#D5E8DD]">
                  Pemeriksaan Keamanan Kombinasi Obat
                </span>
                <h1 className="text-[clamp(28px,4vw,40px)] font-bold leading-[1.1] tracking-[-0.02em] text-[#FFFFFF]">
                  Cek <span className="text-[#F2784B]">Interaksi Obat</span>
                </h1>
                <p className="max-w-[560px] text-[15px] font-medium leading-[1.55] text-[#D5E8DD]">
                  Susun 2 hingga 10 obat yang diminum bersamaan di meja
                  pemeriksaan di bawah untuk mendapatkan laporan risiko klinis
                  BPOM, FDA, dan polifarmasi FAERS.
                </p>
              </div>

              <div
                aria-hidden="true"
                className="hidden flex-none items-center justify-center md:flex"
              >
                <InteractionIllustration className="block h-auto w-[165px]" />
              </div>
            </div>
          </section>

          <main className="mx-auto flex w-full max-w-[980px] flex-col gap-6 px-6 pb-24 pt-7">
            {/* ============================================================= */}
            {/* TAHAP 1: MEJA PENYUSUNAN DAFTAR OBAT                          */}
            {/* ============================================================= */}
            <section
              aria-labelledby="checker-stage-1"
              className="rounded-xl border border-[#CBD5E1] bg-[#FFFFFF]"
            >
              {/* Header Tahap 1 */}
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#E2E8F0] px-6 py-4">
                <div className="flex items-center gap-3">
                  <span className="inline-flex items-center rounded-md bg-[#1A4B36] px-2.5 py-1 text-xs font-bold uppercase tracking-[0.04em] text-[#FFFFFF]">
                    Tahap 1
                  </span>
                  <h2
                    id="checker-stage-1"
                    className="text-lg font-bold tracking-[-0.01em] text-[#0F172A]"
                  >
                    Susun Daftar Obat yang Diminum Bersamaan
                  </h2>
                </div>
                <div className="flex items-center gap-3">
                  <span className="rounded-full bg-[#EDF4F0] px-3 py-1 text-xs font-bold text-[#123826]">
                    {checkerDrugs.length} / 10 obat
                  </span>
                  {checkerDrugs.length > 0 && (
                    <button
                      type="button"
                      onClick={() => {
                        setCheckerDrugs([]);
                        setCheckerError(null);
                        setCheckerHasRun(false);
                        setCheckerFindings([]);
                        setCheckerAskResult(null);
                      }}
                      className="inline-flex items-center gap-1 text-xs font-semibold text-[#991B1B] hover:underline"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                      Kosongkan
                    </button>
                  )}
                </div>
              </div>

              {/* Area Input Pencarian Obat + Slot Obat Terpilih */}
              <div className="flex flex-col gap-5 p-6">
                <form
                  onSubmit={addCheckerDrug}
                  className="flex flex-col gap-2"
                >
                  <label
                    htmlFor="checker-input"
                    className="text-sm font-semibold text-[#0F172A]"
                  >
                    Cari &amp; tambahkan obat
                  </label>
                  <div className="flex flex-wrap gap-2.5">
                    <div
                      ref={checkerBoxRef}
                      className="relative min-w-0 flex-[1_1_280px]"
                    >
                      <Search
                        aria-hidden="true"
                        className="pointer-events-none absolute left-4 top-[18px] h-5 w-5 text-[#475569]"
                      />
                      <input
                        id="checker-input"
                        type="text"
                        role="combobox"
                        aria-expanded={
                          checkerDropdownOpen && checkerInput.trim().length >= 2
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
                        placeholder="Ketik nama obat, merek dagang, atau zat aktif (mis. ibuprofen, warfarin)"
                        className="h-14 w-full rounded-lg border border-[#CBD5E1] bg-[#FFFFFF] pl-[46px] pr-11 text-base text-[#0F172A] placeholder:text-[#64748B] focus:border-[#1A4B36] focus:outline-none"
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
                          className="absolute right-2 top-2 inline-flex h-10 w-10 items-center justify-center rounded-md text-[#64748B] hover:bg-[#F1F5F9] hover:text-[#0F172A]"
                        >
                          <X className="h-4 w-4" />
                        </button>
                      )}

                      {checkerDropdownOpen && checkerInput.trim().length >= 2 && (
                        <div
                          id="checker-suggest-list"
                          role="listbox"
                          aria-label="Saran obat untuk cek interaksi"
                          className="absolute left-0 right-0 top-[60px] z-40 overflow-hidden rounded-lg border border-[#CBD5E1] bg-[#FFFFFF] shadow-sm"
                        >
                          {checkerSuggestFuzzy &&
                            checkerSuggestions.length > 0 && (
                              <div className="flex items-center gap-2 border-b border-[#FED7AA] bg-[#FFF7ED] px-4 py-2 text-xs font-semibold text-[#9A3412]">
                                <Sparkles className="h-3.5 w-3.5 flex-none" />
                                <span>
                                  Menampilkan obat paling mirip dengan &ldquo;
                                  {checkerInput.trim()}&rdquo;
                                </span>
                              </div>
                            )}

                          {checkerSuggestLoading &&
                          checkerSuggestions.length === 0 ? (
                            <div className="px-4 py-3 text-sm text-[#475569]">
                              Mencari obat yang cocok...
                            </div>
                          ) : checkerSuggestions.length === 0 ? (
                            <div className="px-4 py-3 text-sm text-[#475569]">
                              Tidak ada saran langsung untuk &ldquo;
                              {checkerInput.trim()}&rdquo;.
                            </div>
                          ) : (
                            <ul className="max-h-[320px] divide-y divide-[#E2E8F0] overflow-y-auto">
                              {checkerSuggestions.map((item, idx) => {
                                const active = idx === checkerActiveIdx;
                                const showMatchedHint =
                                  item.matched_text &&
                                  item.matched_text.toLowerCase() !==
                                    item.name.toLowerCase();
                                const het =
                                  item.het_price_idr !== null
                                    ? formatIdr(item.het_price_idr)
                                    : null;
                                const alreadyAdded = checkerDrugs.some(
                                  (d) =>
                                    d.toLowerCase() === item.id.toLowerCase()
                                );
                                return (
                                  <li
                                    key={item.id}
                                    role="option"
                                    aria-selected={active}
                                  >
                                    <button
                                      type="button"
                                      onMouseDown={(e) => e.preventDefault()}
                                      onClick={() =>
                                        addCheckerDrugValue(item.id, item.name)
                                      }
                                      className={`flex w-full items-center justify-between gap-3 px-4 py-3 text-left transition-colors ${
                                        active
                                          ? "bg-[#EDF4F0]"
                                          : "bg-[#FFFFFF] hover:bg-[#F2F6F3]"
                                      }`}
                                    >
                                      <div className="min-w-0 flex-1">
                                        <div className="truncate text-[15px] font-bold text-[#123826]">
                                          {item.name}
                                        </div>
                                        <div className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs text-[#475569]">
                                          {showMatchedHint && (
                                            <span className="font-medium text-[#1A4B36]">
                                              Cocok: {item.matched_text}
                                            </span>
                                          )}
                                          {item.atc_code && (
                                            <span className="font-mono text-[#334155]">
                                              ATC {item.atc_code}
                                            </span>
                                          )}
                                          {het && <span>HET {het}</span>}
                                        </div>
                                      </div>
                                      <div className="flex flex-none items-center gap-2">
                                        <span className="hidden rounded bg-[#EDF4F0] px-2 py-1 text-[11px] font-semibold text-[#123826] sm:inline-block">
                                          {item.drug_category ||
                                            item.catalog_source ||
                                            "Obat"}
                                        </span>
                                        <span
                                          className={`inline-flex items-center gap-1 rounded px-2.5 py-1 text-[11px] font-semibold ${
                                            alreadyAdded
                                              ? "bg-[#F1F5F9] text-[#475569]"
                                              : "bg-[#1A4B36] text-[#FFFFFF]"
                                          }`}
                                        >
                                          {alreadyAdded ? (
                                            "Sudah ada"
                                          ) : (
                                            <>
                                              <Plus className="h-3 w-3" />
                                              Tambah
                                            </>
                                          )}
                                        </span>
                                      </div>
                                    </button>
                                  </li>
                                );
                              })}
                            </ul>
                          )}
                        </div>
                      )}
                    </div>
                    <button
                      type="submit"
                      className="inline-flex h-14 items-center justify-center gap-2 whitespace-nowrap rounded-lg border border-[#F2784B] bg-[#F2784B] px-6 text-base font-bold text-[#FFFFFF] hover:bg-[#E4673A]"
                    >
                      <Plus className="h-5 w-5" />
                      Tambah
                    </button>
                  </div>
                </form>

                {/* Contoh Kombinasi Cepat */}
                <div className="flex flex-wrap items-center gap-2">
                  <span
                    id="checker-presets"
                    className="text-xs font-semibold text-[#475569]"
                  >
                    Coba cepat:
                  </span>
                  <div
                    role="group"
                    aria-labelledby="checker-presets"
                    className="flex flex-wrap gap-1.5"
                  >
                    {CHECKER_PRESETS.map((preset) => {
                      const presetIds = preset.drugs.map((d) => d.id);
                      const isCurrent =
                        checkerDrugs.length === presetIds.length &&
                        presetIds.every((id, i) => checkerDrugs[i] === id);
                      return (
                        <button
                          key={preset.label}
                          type="button"
                          aria-pressed={isCurrent}
                          onClick={() => applyCheckerPreset(preset.drugs)}
                          className={`rounded-full border px-3 py-1 text-xs font-semibold transition-colors ${
                            isCurrent
                              ? "border-[#1A4B36] bg-[#1A4B36] text-[#FFFFFF]"
                              : "border-[#CBD5E1] bg-[#F8FAFC] text-[#334155] hover:border-[#1A4B36] hover:bg-[#EDF4F0] hover:text-[#123826]"
                          }`}
                        >
                          {preset.label}
                        </button>
                      );
                    })}
                  </div>
                </div>

                {/* Slot Visual Obat Terpilih (Grid Kartu Mini, bukan sidebar) */}
                <div className="flex flex-col gap-2">
                  <span
                    id="checker-list-label"
                    className="text-xs font-bold uppercase tracking-[0.04em] text-[#475569]"
                  >
                    Obat pada meja pemeriksaan
                  </span>
                  <div
                    aria-labelledby="checker-list-label"
                    className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 md:grid-cols-3"
                  >
                    {checkerDrugs.map((d, idx) => {
                      const friendlyName = checkerDrugNames[d];
                      return (
                        <div
                          key={d}
                          className="flex items-center justify-between gap-2 rounded-lg border border-[#B5D3C3] bg-[#F8FBF9] px-3.5 py-2.5"
                        >
                          <div className="min-w-0 flex-1">
                            <span className="block text-[10px] font-bold uppercase tracking-[0.05em] text-[#1A4B36]">
                              Obat {idx + 1}
                            </span>
                            <div className="truncate text-sm font-bold text-[#123826]">
                              {friendlyName || d}
                            </div>
                            {friendlyName && friendlyName !== d && (
                              <div className="truncate font-mono text-[11px] text-[#64748B]">
                                {d}
                              </div>
                            )}
                          </div>
                          <button
                            type="button"
                            aria-label={`Hapus ${friendlyName || d}`}
                            onClick={() => {
                              setCheckerDrugs((prev) =>
                                prev.filter((x) => x !== d)
                              );
                              setCheckerError(null);
                              setCheckerHasRun(false);
                              setCheckerFindings([]);
                              setCheckerAskResult(null);
                            }}
                            className="inline-flex h-8 w-8 flex-none items-center justify-center rounded-md text-[#64748B] hover:bg-[#FEE2E2] hover:text-[#991B1B]"
                          >
                            <X className="h-4 w-4" />
                          </button>
                        </div>
                      );
                    })}

                    {/* Slot kosong visual jika jumlah obat < 2 agar syarat langsung terlihat */}
                    {Array.from({
                      length: Math.max(0, 2 - checkerDrugs.length),
                    }).map((_, emptyIdx) => (
                      <div
                        key={`empty-slot-${emptyIdx}`}
                        className="flex min-h-[62px] items-center justify-center rounded-lg border border-dashed border-[#CBD5E1] bg-[#F8FAFC] px-3.5 py-2.5 text-center text-xs font-medium text-[#64748B]"
                      >
                        Slot Obat {checkerDrugs.length + emptyIdx + 1} (wajib
                        diisi)
                      </div>
                    ))}
                  </div>
                </div>

                {checkerError && (
                  <p
                    role="alert"
                    className="rounded-lg border border-[#FECACA] bg-[#FEF2F2] px-4 py-3 text-sm font-semibold text-[#991B1B]"
                  >
                    {checkerError}
                  </p>
                )}
              </div>

              {/* Footer Aksi Tahap 1 */}
              <div className="flex flex-wrap items-center justify-between gap-3 rounded-b-xl border-t border-[#E2E8F0] bg-[#FAFCFB] px-6 py-4">
                <p className="text-sm text-[#475569]">
                  {checkerDrugs.length < 2 ? (
                    <>
                      Tambahkan minimal{" "}
                      <strong className="font-bold text-[#0F172A]">
                        {2 - checkerDrugs.length} obat lagi
                      </strong>{" "}
                      untuk memeriksa interaksi.
                    </>
                  ) : (
                    <>
                      Siap menganalisis{" "}
                      <strong className="font-bold text-[#0F172A]">
                        {pendingPairCount} pasangan kombinasi
                      </strong>{" "}
                      dari {checkerDrugs.length} obat.
                    </>
                  )}
                </p>

                <button
                  type="button"
                  disabled={checkerLoading || checkerDrugs.length < 2}
                  onClick={() => void runInteractionCheck(checkerDrugs)}
                  className="inline-flex h-12 items-center justify-center gap-2 rounded-lg border border-[#1A4B36] bg-[#1A4B36] px-6 text-[15px] font-bold text-[#FFFFFF] hover:bg-[#123826] disabled:cursor-not-allowed disabled:opacity-50"
                >
                  <ClipboardCheck className="h-5 w-5" />
                  {checkerLoading
                    ? "Memeriksa Kombinasi..."
                    : "Periksa Interaksi Sekarang"}
                </button>
              </div>
            </section>

            {/* ============================================================= */}
            {/* TAHAP 2: LAPORAN HASIL PEMERIKSAAN INTERAKSI                  */}
            {/* ============================================================= */}
            <section
              aria-labelledby="checker-stage-2"
              className="flex flex-col gap-4"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2.5">
                  <span className="inline-flex items-center rounded-md bg-[#EDF4F0] px-2.5 py-1 text-xs font-bold uppercase tracking-[0.04em] text-[#1A4B36]">
                    Tahap 2
                  </span>
                  <h2
                    id="checker-stage-2"
                    className="text-lg font-bold tracking-[-0.01em] text-[#1A4B36]"
                  >
                    Laporan Hasil Pemeriksaan
                  </h2>
                </div>

                {/* Legenda Risiko Ringkas Sejajar Header Laporan */}
                <div
                  aria-label="Legenda tingkat risiko"
                  className="flex flex-wrap items-center gap-1.5 text-[11px]"
                >
                  <span className="rounded bg-[#991B1B] px-2 py-0.5 font-bold text-[#FFFFFF]">
                    Kontraindikasi
                  </span>
                  <span className="rounded border border-[#FDBA74] bg-[#FFEDD5] px-2 py-0.5 font-bold text-[#9A3412]">
                    Berat
                  </span>
                  <span className="rounded border border-[#FDE047] bg-[#FEF9C3] px-2 py-0.5 font-bold text-[#854D0E]">
                    Sedang
                  </span>
                  <span className="rounded border border-[#CBD5E1] bg-[#F1F5F9] px-2 py-0.5 font-bold text-[#475569]">
                    Ringan
                  </span>
                </div>
              </div>

              {/* Loading Skeleton Laporan */}
              {checkerLoading && (
                <div
                  aria-label="Menyusun laporan pemeriksaan"
                  className="flex flex-col gap-4"
                >
                  <div className="animate-pulse rounded-xl border border-[#E2E8F0] bg-[#FFFFFF] p-6">
                    <div className="h-6 w-1/2 rounded bg-[#E2E8F0]" />
                    <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
                      <div className="h-14 rounded-lg bg-[#F1F5F9]" />
                      <div className="h-14 rounded-lg bg-[#F1F5F9]" />
                      <div className="h-14 rounded-lg bg-[#F1F5F9]" />
                      <div className="h-14 rounded-lg bg-[#F1F5F9]" />
                    </div>
                  </div>
                </div>
              )}

              {/* State Menunggu Pengecekan */}
              {!checkerLoading && !checkerHasRun && (
                <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-dashed border-[#CBD5E1] bg-[#FFFFFF] px-6 py-6">
                  <div className="flex items-start gap-3">
                    <span className="inline-flex h-10 w-10 flex-none items-center justify-center rounded-lg bg-[#EDF4F0] text-[#1A4B36]">
                      <ClipboardCheck className="h-5 w-5" />
                    </span>
                    <div className="flex flex-col gap-0.5">
                      <h3 className="text-base font-bold text-[#0F172A]">
                        {checkerDrugs.length >= 2
                          ? "Daftar obat telah diperbarui"
                          : "Menunggu minimal 2 obat"}
                      </h3>
                      <p className="text-sm text-[#475569]">
                        {checkerDrugs.length >= 2
                          ? "Klik tombol Periksa Interaksi Sekarang untuk menampilkan laporan risiko kombinasi obat terbaru."
                          : "Tambahkan minimal 2 obat pada Tahap 1 di atas, lalu jalankan pemeriksaan."}
                      </p>
                    </div>
                  </div>

                  {checkerDrugs.length >= 2 && (
                    <button
                      type="button"
                      onClick={() => void runInteractionCheck(checkerDrugs)}
                      className="inline-flex h-10 items-center justify-center gap-1.5 rounded-lg bg-[#1A4B36] px-4 text-sm font-bold text-[#FFFFFF] hover:bg-[#123826]"
                    >
                      Periksa Sekarang
                      <ChevronRight className="h-4 w-4" />
                    </button>
                  )}
                </div>
              )}

              {/* Laporan Lengkap Setelah Diperiksa */}
              {!checkerLoading &&
                checkerHasRun &&
                !checkerError &&
                (() => {
                  const hasAnyFinding =
                    checkerFindings.length > 0 ||
                    Boolean(checkerAskResult?.has_recorded_interaction);
                  return (
                    <>
                      {/* Kartu Ringkasan Laporan (Scorecard 4 Metrik) */}
                      <div
                        className={`overflow-hidden rounded-xl border border-[#E2E8F0] border-l-4 bg-[#FFFFFF] ${
                          hasAnyFinding
                            ? "border-l-[#991B1B]"
                            : "border-l-[#1A4B36]"
                        }`}
                      >
                        <div className="flex flex-wrap items-start justify-between gap-3 p-6">
                          <div className="flex items-start gap-3.5">
                            <span
                              className={`mt-0.5 inline-flex h-11 w-11 flex-none items-center justify-center rounded-lg ${
                                hasAnyFinding
                                  ? "bg-[#FEF2F2] text-[#991B1B]"
                                  : "bg-[#EDF4F0] text-[#1A4B36]"
                              }`}
                            >
                              {hasAnyFinding ? (
                                <AlertTriangle className="h-5 w-5" />
                              ) : (
                                <ShieldCheck className="h-5 w-5" />
                              )}
                            </span>
                            <div className="flex flex-col gap-1">
                              <h3
                                aria-live="polite"
                                className="text-xl font-bold tracking-[-0.01em] text-[#0F172A]"
                              >
                                {checkerFindings.length > 0
                                  ? `Ditemukan ${checkerFindings.length} Catatan Interaksi`
                                  : hasAnyFinding
                                    ? "Ada Catatan Interaksi Terdeteksi"
                                    : "Belum Ditemukan Catatan Interaksi"}
                              </h3>
                              <p className="text-sm leading-[1.55] text-[#475569]">
                                {hasAnyFinding
                                  ? "Tinjau tingkat risiko dan mekanisme interaksi pada setiap pasangan obat di bawah ini sebelum mengonsumsi bersamaan."
                                  : "Belum ada catatan interaksi yang tercatat untuk kombinasi obat ini di basis data BPOM & FDA. Tetap konsultasikan dengan dokter atau apoteker."}
                              </p>
                            </div>
                          </div>

                          <span
                            className={`inline-flex items-center rounded-md px-3 py-1.5 text-xs font-bold leading-none ${
                              hasAnyFinding
                                ? "bg-[#991B1B] text-[#FFFFFF]"
                                : "bg-[#D5E8DD] text-[#123826]"
                            }`}
                          >
                            {hasAnyFinding
                              ? "Perlu Perhatian"
                              : "Belum Ada Catatan"}
                          </span>
                        </div>

                        {/* 4-Box Clinical Scorecard */}
                        <div className="grid grid-cols-2 gap-3 border-t border-[#E2E8F0] bg-[#FAFCFB] px-6 py-4 sm:grid-cols-4">
                          <div className="rounded-lg border border-[#E2E8F0] bg-[#FFFFFF] px-3.5 py-2.5">
                            <span className="block text-[11px] font-medium text-[#64748B]">
                              Obat Diuji
                            </span>
                            <strong className="text-xl font-bold text-[#0F172A]">
                              {checkerCheckedCount}
                            </strong>
                          </div>
                          <div className="rounded-lg border border-[#E2E8F0] bg-[#FFFFFF] px-3.5 py-2.5">
                            <span className="block text-[11px] font-medium text-[#64748B]">
                              Pasangan Diperiksa
                            </span>
                            <strong className="text-xl font-bold text-[#0F172A]">
                              {pairCount}
                            </strong>
                          </div>
                          <div className="rounded-lg border border-[#E2E8F0] bg-[#FFFFFF] px-3.5 py-2.5">
                            <span className="block text-[11px] font-medium text-[#64748B]">
                              Interaksi Klinis
                            </span>
                            <strong
                              className={`text-xl font-bold ${
                                clinicalFindingCount > 0
                                  ? "text-[#991B1B]"
                                  : "text-[#0F172A]"
                              }`}
                            >
                              {clinicalFindingCount}
                            </strong>
                          </div>
                          <div className="rounded-lg border border-[#E2E8F0] bg-[#FFFFFF] px-3.5 py-2.5">
                            <span className="block text-[11px] font-medium text-[#64748B]">
                              Polifarmasi FAERS
                            </span>
                            <strong
                              className={`text-xl font-bold ${
                                polypharmacyFindingCount > 0
                                  ? "text-[#9A3412]"
                                  : "text-[#0F172A]"
                              }`}
                            >
                              {polypharmacyFindingCount}
                            </strong>
                          </div>
                        </div>

                        {checkerAskResult && (
                          <div className="border-t border-[#E2E8F0] bg-[#F8FAFC] px-6 py-3 text-xs leading-[1.6] text-[#475569]">
                            <strong className="font-semibold text-[#0F172A]">
                              Cek cepat pasangan utama (
                              {checkerDrugNames[checkerAskResult.drug_a] ||
                                checkerAskResult.drug_a}{" "}
                              &harr;{" "}
                              {checkerDrugNames[checkerAskResult.drug_b] ||
                                checkerAskResult.drug_b}
                              ):
                            </strong>{" "}
                            {hasAnyFinding
                              ? "Tercatat memiliki interaksi pada Knowledge Graph MediFinder."
                              : "Belum tercatat memiliki interaksi saat ini (Open World Assumption — bukan jaminan bebas interaksi)."}
                          </div>
                        )}
                      </div>

                      {/* Kartu Detail Tiap Temuan (Alert Card dengan Garis Warna Risiko di Kiri) */}
                      {checkerFindings.map((f, idx) => (
                        <article
                          key={`${f.drug_a_id}-${f.drug_b_id}-${f.kind}-${idx}`}
                          className={`flex flex-col overflow-hidden rounded-xl border border-[#E2E8F0] border-l-4 bg-[#FFFFFF] ${getSeverityBorderClass(
                            f.severity
                          )}`}
                        >
                          {/* Header Pasangan Obat (Persamaan Visual Obat A <-> Obat B) */}
                          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#E2E8F0] bg-[#F8FAFC] px-6 py-4">
                            <div className="flex flex-wrap items-center gap-2">
                              <button
                                type="button"
                                onClick={() => onSelectDrug(f.drug_a_id)}
                                className="rounded-lg border border-[#B5D3C3] bg-[#FFFFFF] px-3 py-1.5 text-[15px] font-bold text-[#123826] hover:border-[#1A4B36] hover:bg-[#EDF4F0]"
                              >
                                {f.drug_a_name}
                              </button>
                              <span
                                aria-hidden="true"
                                className="inline-flex h-7 w-7 items-center justify-center rounded-full bg-[#EDF4F0] text-[#1A4B36]"
                              >
                                <ArrowLeftRight className="h-3.5 w-3.5" />
                              </span>
                              <button
                                type="button"
                                onClick={() => onSelectDrug(f.drug_b_id)}
                                className="rounded-lg border border-[#B5D3C3] bg-[#FFFFFF] px-3 py-1.5 text-[15px] font-bold text-[#123826] hover:border-[#1A4B36] hover:bg-[#EDF4F0]"
                              >
                                {f.drug_b_name}
                              </button>
                            </div>

                            <div className="flex flex-wrap items-center gap-2">
                              <span
                                className={`inline-block rounded-md px-3 py-1.5 text-xs font-bold leading-none ${getSeverityBadgeClass(
                                  f.severity
                                )}`}
                              >
                                Risiko: {f.severity}
                              </span>
                              <span className="rounded-md border border-[#E2E8F0] bg-[#FFFFFF] px-2.5 py-1 text-xs font-semibold text-[#334155]">
                                {f.kind === "clinical_interaction"
                                  ? f.source
                                  : "Polifarmasi FAERS"}
                              </span>
                            </div>
                          </div>

                          {/* Isi Penjelasan Klinis */}
                          <div className="flex flex-col gap-3.5 px-6 py-5">
                            <div className="flex flex-col gap-1">
                              <span className="text-[11px] font-bold uppercase tracking-[0.04em] text-[#64748B]">
                                {f.kind === "clinical_interaction"
                                  ? "Dampak & Mekanisme Interaksi"
                                  : "Ringkasan Laporan Penggunaan Bersamaan"}
                              </span>
                              <p className="text-[15px] leading-[1.65] text-[#1E293B]">
                                {f.description}
                              </p>
                            </div>

                            {f.kind === "faers_polypharmacy" && (
                              <div className="grid grid-cols-2 gap-3 rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] p-3.5 sm:grid-cols-4">
                                <div className="flex flex-col gap-0.5">
                                  <span className="text-[11px] font-medium text-[#64748B]">
                                    Laporan bersamaan
                                  </span>
                                  <strong className="text-lg font-bold text-[#0F172A]">
                                    {formatNum(f.co_report_count ?? 0)}
                                  </strong>
                                </div>
                                <div className="flex flex-col gap-0.5">
                                  <span className="text-[11px] font-medium text-[#64748B]">
                                    Rawat inap
                                  </span>
                                  <strong className="text-lg font-bold text-[#9A3412]">
                                    {formatNum(f.hospitalization_count ?? 0)}
                                  </strong>
                                </div>
                                <div className="flex flex-col gap-0.5">
                                  <span className="text-[11px] font-medium text-[#64748B]">
                                    Kasus fatal
                                  </span>
                                  <strong className="text-lg font-bold text-[#991B1B]">
                                    {formatNum(f.death_count ?? 0)}
                                  </strong>
                                </div>
                                <div className="flex flex-col gap-0.5">
                                  <span className="text-[11px] font-medium text-[#64748B]">
                                    Keluhan terbanyak
                                  </span>
                                  <span className="text-xs font-semibold leading-[1.45] text-[#0F172A]">
                                    {f.top_reactions.length > 0
                                      ? f.top_reactions.join(", ")
                                      : "-"}
                                  </span>
                                </div>
                              </div>
                            )}

                            <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[#E2E8F0] pt-3 text-xs text-[#64748B]">
                              <span>
                                Klik nama obat di atas untuk membuka halaman
                                informasi lengkapnya.
                              </span>
                              <span className="font-semibold text-[#475569]">
                                Jenis:{" "}
                                {f.kind === "clinical_interaction"
                                  ? "Interaksi Klinis"
                                  : "Sinyal Polifarmasi FAERS"}
                              </span>
                            </div>
                          </div>
                        </article>
                      ))}
                    </>
                  );
                })()}
            </section>

            <footer className="rounded-xl bg-[#1A4B36] px-6 py-5 text-[13px] leading-[1.6] text-[#D5E8DD]">
              Hasil pemeriksaan interaksi obat bersumber dari data resmi BPOM
              dan FDA. Informasi ini bersifat edukatif dan bukan pengganti saran
              dokter atau apoteker.
            </footer>
          </main>
        </>
      )}
    </div>
  );
}
