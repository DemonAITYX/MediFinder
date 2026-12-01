import { useEffect, useRef, useState } from "react";
import {
  ChevronRight,
  MessageSquare,
  Search,
  Sparkles,
  X,
} from "lucide-react";
import {
  CatalogSearchIcon,
  InteractionIcon,
  SideEffectIcon,
} from "../components/MediFinderArtwork";
import { suggestDrugs } from "../services/api";
import type { DrugSuggestItem } from "../types/drug";
import type { SearchMode } from "../utils/router";

interface HomePageProps {
  onSearchCatalog: (opts?: { q?: string; indication?: string }) => void;
  onOpenMode: (mode: SearchMode) => void;
  onSelectDrug: (drugId: string) => void;
  onOpenAsisten: () => void;
}

const POPULAR_CHIPS = [
  "Demam",
  "Hipertensi",
  "Diabetes Melitus Tipe 2",
  "GERD",
  "Nyeri Sendi",
];

function formatCompactIdr(value: number | null): string | null {
  if (value === null || Number.isNaN(value)) return null;
  return new Intl.NumberFormat("id-ID", {
    style: "currency",
    currency: "IDR",
    maximumFractionDigits: 0,
  }).format(value);
}

export function HomePage({
  onSearchCatalog,
  onOpenMode,
  onSelectDrug,
  onOpenAsisten,
}: HomePageProps) {
  const [heroQuery, setHeroQuery] = useState("");
  const [suggestions, setSuggestions] = useState<DrugSuggestItem[]>([]);
  const [suggestLoading, setSuggestLoading] = useState(false);
  const [suggestFuzzy, setSuggestFuzzy] = useState(false);
  const [dropdownOpen, setDropdownOpen] = useState(false);
  const [activeIndex, setActiveIndex] = useState(-1);
  const searchBoxRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const trimmed = heroQuery.trim();
    if (trimmed.length < 2) {
      setSuggestions([]);
      setSuggestFuzzy(false);
      setSuggestLoading(false);
      setActiveIndex(-1);
      return;
    }

    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      setSuggestLoading(true);
      try {
        const res = await suggestDrugs({
          q: trimmed,
          source: "ALL",
          limit: 8,
          signal: controller.signal,
        });
        setSuggestions(res.data);
        setSuggestFuzzy(Boolean(res.fuzzy_matched));
        setActiveIndex(-1);
      } catch (err) {
        if ((err as Error).name !== "AbortError") {
          setSuggestions([]);
          setSuggestFuzzy(false);
        }
      } finally {
        if (!controller.signal.aborted) {
          setSuggestLoading(false);
        }
      }
    }, 200);

    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [heroQuery]);

  useEffect(() => {
    const handleClickOutside = (event: MouseEvent) => {
      if (
        searchBoxRef.current &&
        !searchBoxRef.current.contains(event.target as Node)
      ) {
        setDropdownOpen(false);
      }
    };
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  const handleHeroSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (dropdownOpen && activeIndex >= 0 && suggestions[activeIndex]) {
      setDropdownOpen(false);
      onSelectDrug(suggestions[activeIndex].id);
      return;
    }
    setDropdownOpen(false);
    onSearchCatalog({ q: heroQuery.trim() });
  };

  const handleHeroKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (!dropdownOpen || suggestions.length === 0) return;
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setActiveIndex((prev) => (prev + 1) % suggestions.length);
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActiveIndex((prev) => (prev <= 0 ? suggestions.length - 1 : prev - 1));
    } else if (e.key === "Escape") {
      setDropdownOpen(false);
      setActiveIndex(-1);
    }
  };

  return (
    <div className="flex flex-col bg-[#F2F6F3] text-[#0F172A]">
      {/* HERO */}
      <section
        aria-label="Pengantar"
        className="overflow-x-clip border-b-4 border-[#F2784B] bg-[#1A4B36]"
      >
        <div className="mx-auto flex w-full max-w-[1200px] flex-col gap-12 px-6 py-16">
          <div className="flex flex-wrap items-center justify-between gap-8">
            <div className="flex min-w-0 flex-[1_1_560px] flex-col gap-6">
              <div className="flex flex-col gap-3.5">
                <p className="text-[13px] font-bold uppercase tracking-[0.08em] text-[#D5E8DD]">
                  Portal pengetahuan obat semantik dan farmakovigilans
                </p>
                <h1 className="text-[clamp(38px,5.6vw,64px)] font-bold leading-[1.04] tracking-[-0.025em] text-[#FFFFFF]">
                  Temukan obat, pahami{" "}
                  <span className="text-[#F2784B]">risikonya</span>
                </h1>
                <span
                  aria-hidden="true"
                  className="block h-1 w-14 rounded-sm bg-[#F2784B]"
                />
                <p className="max-w-[600px] text-[19px] font-medium leading-[1.55] text-[#D5E8DD]">
                  Cari monograf klinis, telusuri efek samping dari laporan dunia
                  nyata, dan periksa interaksi antarobat. Semuanya dari satu{" "}
                  <strong className="font-bold text-[#FFFFFF]">
                    Knowledge Graph
                  </strong>{" "}
                  yang menyatukan data lokal Indonesia dan internasional.
                </p>
              </div>

              <form
                onSubmit={handleHeroSubmit}
                className="flex flex-wrap gap-2.5"
              >
                <div
                  ref={searchBoxRef}
                  className="relative min-w-0 flex-[1_1_280px]"
                >
                  <label htmlFor="home-q" className="sr-only">
                    Cari obat
                  </label>
                  <Search
                    aria-hidden="true"
                    className="pointer-events-none absolute left-4 top-[18px] h-5 w-5 text-[#475569]"
                  />
                  <input
                    id="home-q"
                    type="text"
                    role="combobox"
                    aria-expanded={dropdownOpen && heroQuery.trim().length >= 2}
                    aria-controls="home-suggest-list"
                    aria-autocomplete="list"
                    autoComplete="off"
                    value={heroQuery}
                    onFocus={() => setDropdownOpen(true)}
                    onChange={(e) => {
                      setHeroQuery(e.target.value);
                      setDropdownOpen(true);
                    }}
                    onKeyDown={handleHeroKeyDown}
                    placeholder="Nama obat, merek, kode ATC, atau keluhan"
                    className="h-14 w-full rounded-lg border border-[#FFFFFF] bg-[#FFFFFF] pl-[46px] pr-11 text-base text-[#0F172A] placeholder:text-[#64748B] focus:outline-none"
                  />
                  {heroQuery && (
                    <button
                      type="button"
                      aria-label="Hapus kata kunci"
                      onClick={() => {
                        setHeroQuery("");
                        setSuggestions([]);
                        setDropdownOpen(false);
                      }}
                      className="absolute right-2 top-2 inline-flex h-10 w-10 items-center justify-center rounded-md text-[#64748B] hover:bg-[#F1F5F9] hover:text-[#0F172A]"
                    >
                      <X className="h-4 w-4" />
                    </button>
                  )}

                  {dropdownOpen && heroQuery.trim().length >= 2 && (
                    <div
                      id="home-suggest-list"
                      role="listbox"
                      aria-label="Saran obat"
                      className="absolute left-0 right-0 top-[60px] z-40 overflow-hidden rounded-lg border border-[#CBD5E1] bg-[#FFFFFF] shadow-xl"
                    >
                      {suggestFuzzy && suggestions.length > 0 && (
                        <div className="flex items-center gap-2 border-b border-[#FED7AA] bg-[#FFF7ED] px-4 py-2 text-xs font-semibold text-[#9A3412]">
                          <Sparkles className="h-3.5 w-3.5 flex-none" />
                          <span>
                            Menampilkan obat paling mirip dengan &ldquo;{heroQuery.trim()}&rdquo;
                          </span>
                        </div>
                      )}

                      {suggestLoading && suggestions.length === 0 ? (
                        <div className="px-4 py-3 text-sm text-[#475569]">
                          Mencari obat yang cocok...
                        </div>
                      ) : suggestions.length === 0 ? (
                        <div className="px-4 py-3 text-sm text-[#475569]">
                          Tidak ada saran langsung untuk &ldquo;{heroQuery.trim()}&rdquo;.
                        </div>
                      ) : (
                        <ul className="max-h-[340px] divide-y divide-[#E2E8F0] overflow-y-auto">
                          {suggestions.map((item, idx) => {
                            const isActive = idx === activeIndex;
                            const showMatchedHint =
                              item.matched_text &&
                              item.matched_text.toLowerCase() !== item.name.toLowerCase();
                            const het = formatCompactIdr(item.het_price_idr);
                            return (
                              <li key={item.id} role="option" aria-selected={isActive}>
                                <button
                                  type="button"
                                  onMouseDown={(e) => e.preventDefault()}
                                  onClick={() => {
                                    setDropdownOpen(false);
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
                                    <span className="rounded bg-[#EDF4F0] px-2 py-1 text-[11px] font-semibold text-[#123826]">
                                      {item.drug_category || item.catalog_source || "Obat"}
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
                          setDropdownOpen(false);
                          onSearchCatalog({ q: heroQuery.trim() });
                        }}
                        className="flex w-full items-center justify-between border-t border-[#E2E8F0] bg-[#F8FAFC] px-4 py-2.5 text-left text-sm font-semibold text-[#1A4B36] hover:bg-[#EDF4F0]"
                      >
                        <span>
                          Lihat semua hasil untuk &ldquo;{heroQuery.trim()}&rdquo; di Katalog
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

              <div className="flex flex-col gap-2">
                <span
                  id="home-pop"
                  className="text-[13px] font-semibold uppercase tracking-[0.04em] text-[#D5E8DD]"
                >
                  Sering dicari
                </span>
                <div
                  role="group"
                  aria-labelledby="home-pop"
                  className="flex flex-wrap gap-2"
                >
                  {POPULAR_CHIPS.map((chip) => (
                    <button
                      key={chip}
                      type="button"
                      onClick={() => onSearchCatalog({ indication: chip })}
                      className="inline-flex min-h-[44px] items-center rounded-full border border-[#8FB5A1] px-4 text-sm font-medium text-[#FFFFFF] hover:bg-[#235C43]"
                    >
                      {chip}
                    </button>
                  ))}
                </div>
              </div>
            </div>

            {/* Ilustrasi 3D kapsul, tablet, jantung, dan salib medis (Desain Albariqi) */}
            <div className="hidden flex-[0_1_440px] justify-center lg:flex">
              <svg
                viewBox="0 0 420 380"
                width="420"
                height="380"
                role="img"
                aria-label="Ilustrasi kapsul, tablet, jantung, dan salib medis"
                className="block h-auto max-w-full"
              >
                <defs>
                  <linearGradient id="h3d-or" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0" stopColor="#FFA582" />
                    <stop offset=".42" stopColor="#F2784B" />
                    <stop offset="1" stopColor="#C9532A" />
                  </linearGradient>
                  <linearGradient id="h3d-cr" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0" stopColor="#FFFFFF" />
                    <stop offset=".45" stopColor="#F1EEE6" />
                    <stop offset="1" stopColor="#C9C6BC" />
                  </linearGradient>
                  <linearGradient id="h3d-gr" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0" stopColor="#3F8A68" />
                    <stop offset=".42" stopColor="#1A4B36" />
                    <stop offset="1" stopColor="#0D2B1F" />
                  </linearGradient>
                  <radialGradient id="h3d-heart" cx=".35" cy=".3" r=".85">
                    <stop offset="0" stopColor="#FFB293" />
                    <stop offset=".5" stopColor="#F2784B" />
                    <stop offset="1" stopColor="#BF4C25" />
                  </radialGradient>
                  <radialGradient id="h3d-ball-or" cx=".35" cy=".3" r=".8">
                    <stop offset="0" stopColor="#FFC1A6" />
                    <stop offset=".55" stopColor="#F2784B" />
                    <stop offset="1" stopColor="#C9532A" />
                  </radialGradient>
                  <radialGradient id="h3d-ball-gr" cx=".35" cy=".3" r=".8">
                    <stop offset="0" stopColor="#5AA583" />
                    <stop offset=".55" stopColor="#1A4B36" />
                    <stop offset="1" stopColor="#0D2B1F" />
                  </radialGradient>
                  <radialGradient id="h3d-disc" cx=".4" cy=".3" r=".9">
                    <stop offset="0" stopColor="#FFFFFF" />
                    <stop offset="1" stopColor="#DCEAE2" />
                  </radialGradient>
                  <filter
                    id="h3d-blur"
                    filterUnits="userSpaceOnUse"
                    x="-160"
                    y="-160"
                    width="320"
                    height="320"
                  >
                    <feGaussianBlur stdDeviation="9" />
                  </filter>
                  <filter
                    id="h3d-soft"
                    filterUnits="userSpaceOnUse"
                    x="-160"
                    y="-160"
                    width="320"
                    height="320"
                  >
                    <feGaussianBlur stdDeviation="2.2" />
                  </filter>
                  <filter
                    id="h3d-blur-root"
                    filterUnits="userSpaceOnUse"
                    x="0"
                    y="200"
                    width="420"
                    height="180"
                  >
                    <feGaussianBlur stdDeviation="9" />
                  </filter>
                </defs>

                <circle cx="210" cy="190" r="158" fill="#235C43" />
                <circle cx="210" cy="190" r="146" fill="url(#h3d-disc)" />
                <ellipse
                  cx="210"
                  cy="322"
                  rx="120"
                  ry="14"
                  fill="#1A4B36"
                  opacity=".16"
                  filter="url(#h3d-blur-root)"
                />

                <g transform="translate(96 96) rotate(-10)">
                  <ellipse
                    cx="6"
                    cy="52"
                    rx="38"
                    ry="8"
                    fill="#0D2B1F"
                    opacity=".3"
                    filter="url(#h3d-blur)"
                  />
                  <path
                    d="M0 -34 V34 M-34 0 H34"
                    stroke="#0D2B1F"
                    strokeWidth="28"
                    strokeLinecap="round"
                    fill="none"
                    transform="translate(7 9)"
                  />
                  <path
                    d="M0 -34 V34 M-34 0 H34"
                    stroke="url(#h3d-gr)"
                    strokeWidth="28"
                    strokeLinecap="round"
                    fill="none"
                  />
                  <path
                    d="M-5 -28 V-6"
                    stroke="#FFFFFF"
                    strokeWidth="5"
                    strokeLinecap="round"
                    opacity=".35"
                    filter="url(#h3d-soft)"
                  />
                  <path
                    d="M-28 -5 H-8"
                    stroke="#FFFFFF"
                    strokeWidth="5"
                    strokeLinecap="round"
                    opacity=".3"
                    filter="url(#h3d-soft)"
                  />
                </g>

                <g transform="translate(322 98) rotate(8)">
                  <ellipse
                    cx="4"
                    cy="58"
                    rx="40"
                    ry="8"
                    fill="#7A2D12"
                    opacity=".28"
                    filter="url(#h3d-blur)"
                  />
                  <path
                    d="M0 50 C-14 40 -52 18 -52 -14 C-52 -36 -36 -48 -22 -48 C-10 -48 -3 -41 0 -34 C3 -41 10 -48 22 -48 C36 -48 52 -36 52 -14 C52 18 14 40 0 50 Z"
                    fill="url(#h3d-heart)"
                  />
                  <path
                    d="M-38 -26 C-38 -36 -30 -40 -22 -39"
                    stroke="#FFFFFF"
                    strokeWidth="6"
                    strokeLinecap="round"
                    fill="none"
                    opacity=".6"
                    filter="url(#h3d-soft)"
                  />
                  <path
                    d="M-42 4 H-18 L-9 -14 L2 22 L11 -4 H42"
                    stroke="#FFF4EC"
                    strokeWidth="5"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    fill="none"
                  />
                </g>

                <g transform="translate(205 186) rotate(-34)">
                  <ellipse
                    cx="14"
                    cy="64"
                    rx="104"
                    ry="13"
                    fill="#1A4B36"
                    opacity=".28"
                    filter="url(#h3d-blur)"
                  />
                  <path
                    d="M0 -44 H-58 A44 44 0 0 0 -58 44 H0 Z"
                    fill="url(#h3d-or)"
                  />
                  <path
                    d="M0 -44 H58 A44 44 0 0 1 58 44 H0 Z"
                    fill="url(#h3d-cr)"
                  />
                  <rect x="-2" y="-44" width="4" height="88" fill="#000" opacity=".12" />
                  <rect
                    x="-92"
                    y="-34"
                    width="78"
                    height="11"
                    rx="5.5"
                    fill="#FFFFFF"
                    opacity=".55"
                    filter="url(#h3d-soft)"
                  />
                  <rect
                    x="14"
                    y="-34"
                    width="78"
                    height="11"
                    rx="5.5"
                    fill="#FFFFFF"
                    opacity=".95"
                    filter="url(#h3d-soft)"
                  />
                  <rect
                    x="-96"
                    y="26"
                    width="80"
                    height="6"
                    rx="3"
                    fill="#FFFFFF"
                    opacity=".16"
                  />
                </g>

                <g transform="translate(96 292) rotate(26) scale(.58)">
                  <ellipse
                    cx="10"
                    cy="64"
                    rx="100"
                    ry="12"
                    fill="#1A4B36"
                    opacity=".3"
                    filter="url(#h3d-blur)"
                  />
                  <path
                    d="M0 -44 H-58 A44 44 0 0 0 -58 44 H0 Z"
                    fill="url(#h3d-gr)"
                  />
                  <path
                    d="M0 -44 H58 A44 44 0 0 1 58 44 H0 Z"
                    fill="url(#h3d-or)"
                  />
                  <rect x="-2" y="-44" width="4" height="88" fill="#000" opacity=".14" />
                  <rect
                    x="-92"
                    y="-34"
                    width="78"
                    height="11"
                    rx="5.5"
                    fill="#FFFFFF"
                    opacity=".4"
                    filter="url(#h3d-soft)"
                  />
                  <rect
                    x="14"
                    y="-34"
                    width="78"
                    height="11"
                    rx="5.5"
                    fill="#FFFFFF"
                    opacity=".6"
                    filter="url(#h3d-soft)"
                  />
                </g>

                <g transform="translate(312 296) rotate(-12)">
                  <ellipse
                    cx="6"
                    cy="30"
                    rx="58"
                    ry="12"
                    fill="#1A4B36"
                    opacity=".3"
                    filter="url(#h3d-blur)"
                  />
                  <ellipse cx="0" cy="14" rx="52" ry="28" fill="#C9532A" />
                  <rect x="-52" y="-2" width="104" height="16" fill="#C9532A" />
                  <ellipse cx="0" cy="-2" rx="52" ry="28" fill="url(#h3d-or)" />
                  <ellipse cx="0" cy="-4" rx="46" ry="23" fill="#F2784B" />
                  <path
                    d="M-34 -4 H34"
                    stroke="#C9532A"
                    strokeWidth="5"
                    strokeLinecap="round"
                  />
                  <path
                    d="M-34 -1 H34"
                    stroke="#FFB293"
                    strokeWidth="2"
                    strokeLinecap="round"
                    opacity=".7"
                  />
                  <ellipse
                    cx="-22"
                    cy="-16"
                    rx="14"
                    ry="4"
                    fill="#FFFFFF"
                    opacity=".6"
                    filter="url(#h3d-soft)"
                  />
                </g>

                <circle cx="58" cy="196" r="13" fill="url(#h3d-ball-or)" />
                <ellipse cx="53" cy="190" rx="4" ry="2.5" fill="#fff" opacity=".65" />
                <circle cx="372" cy="196" r="10" fill="url(#h3d-ball-gr)" />
                <ellipse cx="368" cy="191" rx="3.5" ry="2" fill="#fff" opacity=".5" />
                <circle cx="210" cy="40" r="9" fill="url(#h3d-ball-or)" />
                <ellipse cx="207" cy="36" rx="3" ry="2" fill="#fff" opacity=".65" />
              </svg>
            </div>
          </div>
        </div>
      </section>

      {/* MODUL: APA SAJA YANG BISA DILAKUKAN */}
      <section
        aria-labelledby="h-modul"
        className="mx-auto flex w-full max-w-[1200px] flex-col gap-8 px-6 pb-6 pt-[72px]"
      >
        <div className="flex flex-col gap-2.5">
          <h2
            id="h-modul"
            className="text-[clamp(26px,3.6vw,36px)] font-bold leading-[1.15] tracking-[-0.01em] text-[#1A4B36]"
          >
            Apa saja yang bisa dilakukan di MediFinder
          </h2>
          <p className="max-w-[760px] text-base leading-[1.6] text-[#475569]">
            Mulai dari mencari obat dan membaca monograf klinis lengkap, melacak
            pemicu efek samping, memeriksa kombinasi obat, hingga bertanya
            langsung ke Asisten Obat.
          </p>
        </div>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <article className="flex flex-col gap-3.5 rounded-xl border border-[#E2E8F0] bg-[#FFFFFF] p-7">
            <span className="inline-flex h-14 w-14 flex-none items-center justify-center rounded-[10px] bg-[#E3EEE8] text-[#1A4B36]">
              <CatalogSearchIcon className="h-9 w-9" />
            </span>
            <h3 className="text-[21px] font-bold leading-[1.25] text-[#123826]">
              Cari Obat &amp; Baca Monograf
            </h3>
            <ul className="list-disc space-y-2 pl-4 text-[14.5px] leading-[1.55] text-[#334155]">
              <li>
                Telusuri 3.500+ obat lewat nama, merek, keluhan, atau kode
                ATC/UNII.
              </li>
              <li>
                Saring menurut golongan obat, grup terapi, dan sumber katalog.
              </li>
              <li>
                Lihat dosis, mekanisme kerja, estimasi HET, dan skor keamanan
                FAERS.
              </li>
            </ul>
            <button
              type="button"
              onClick={() => onOpenMode("catalog")}
              className="mt-auto inline-flex min-h-[44px] items-center gap-1.5 self-start text-[15px] font-semibold text-[#1A4B36] hover:text-[#123826]"
            >
              Buka Katalog
              <ChevronRight className="h-4 w-4" />
            </button>
          </article>

          <article className="flex flex-col gap-3.5 rounded-xl border border-[#F8D3C2] bg-[#FFF1EA] p-7">
            <span className="inline-flex h-14 w-14 flex-none items-center justify-center rounded-[10px] bg-[#FFFFFF] text-[#9A3412]">
              <SideEffectIcon className="h-10 w-10" />
            </span>
            <h3 className="text-[21px] font-bold leading-[1.25] text-[#7C2D12]">
              Lacak Pemicu Efek Samping
            </h3>
            <ul className="list-disc space-y-2 pl-4 text-[14.5px] leading-[1.55] text-[#334155]">
              <li>
                Telusuri balik keluhan seperti mual, pusing, atau insomnia ke
                obat pemicunya.
              </li>
              <li>
                Saring laporan berdasarkan kelompok usia (anak, dewasa, lansia)
                dan jenis kelamin.
              </li>
              <li>
                Bandingkan jumlah laporan serius/fatal beserta istilah MedDRA.
              </li>
            </ul>
            <button
              type="button"
              onClick={() => onOpenMode("reaction")}
              className="mt-auto inline-flex min-h-[44px] items-center gap-1.5 self-start text-[15px] font-semibold text-[#7C2D12] hover:text-[#9A3412]"
            >
              Cari Pemicu
              <ChevronRight className="h-4 w-4" />
            </button>
          </article>

          <article className="flex flex-col gap-3.5 rounded-xl border border-[#C8DDD1] bg-[#E3EEE8] p-7">
            <span className="inline-flex h-14 w-14 flex-none items-center justify-center rounded-[10px] bg-[#FFFFFF] text-[#1A4B36]">
              <InteractionIcon className="h-10 w-10" />
            </span>
            <h3 className="text-[21px] font-bold leading-[1.25] text-[#123826]">
              Periksa Interaksi Multi-Obat
            </h3>
            <ul className="list-disc space-y-2 pl-4 text-[14.5px] leading-[1.55] text-[#334155]">
              <li>
                Masukkan dua atau lebih obat sekaligus untuk mengecek seluruh
                kombinasi silang.
              </li>
              <li>
                Ketahui tingkat keparahan interaksi (kontraindikasi hingga
                ringan) dan sumber buktinya.
              </li>
              <li>
                Pantau sinyal polifarmasi serius dari laporan dunia nyata FAERS.
              </li>
            </ul>
            <button
              type="button"
              onClick={() => onOpenMode("checker")}
              className="mt-auto inline-flex min-h-[44px] items-center gap-1.5 self-start text-[15px] font-semibold text-[#1A4B36] hover:text-[#123826]"
            >
              Periksa Interaksi
              <ChevronRight className="h-4 w-4" />
            </button>
          </article>

          <article className="flex flex-col gap-3.5 rounded-xl border border-[#1A4B36] bg-[#1A4B36] p-7 text-[#FFFFFF]">
            <span className="inline-flex h-14 w-14 flex-none items-center justify-center rounded-[10px] bg-[#F2784B] text-[#FFFFFF]">
              <MessageSquare className="h-7 w-7" />
            </span>
            <h3 className="text-[21px] font-bold leading-[1.25] text-[#FFFFFF]">
              Tanya Asisten Obat Cerdas
            </h3>
            <ul className="list-disc space-y-2 pl-4 text-[14.5px] leading-[1.55] text-[#D5E8DD]">
              <li>
                Tanyakan rekomendasi obat sesuai gejala sekaligus obat rutin
                yang sedang diminum.
              </li>
              <li>
                Dapatkan peringatan otomatis untuk kombinasi obat yang perlu
                dihindari.
              </li>
              <li>
                Buka langsung halaman DrugCard terverifikasi dari tiap obat yang
                dirujuk.
              </li>
            </ul>
            <button
              type="button"
              onClick={onOpenAsisten}
              className="mt-auto inline-flex h-12 items-center justify-center self-start rounded-lg border border-[#FFFFFF] bg-[#FFFFFF] px-5 text-[15px] font-semibold text-[#1A4B36] hover:bg-[#EDF4F0]"
            >
              Buka Asisten
            </button>
          </article>
        </div>
      </section>

      {/* CARA KERJA */}
      <section
        aria-labelledby="h-cara"
        className="mx-auto flex w-full max-w-[1200px] flex-col gap-8 px-6 pb-[72px] pt-14"
      >
        <h2
          id="h-cara"
          className="text-[clamp(26px,3.6vw,36px)] font-bold leading-[1.15] tracking-[-0.01em] text-[#1A4B36]"
        >
          Dari pencarian ke keputusan yang terinformasi
        </h2>
        <ol className="grid list-none grid-cols-1 gap-4 p-0 md:grid-cols-3">
          {[
            {
              num: "01",
              title: "Cari",
              desc: "Ketik nama obat, kode ATC atau UNII, mekanisme kerja, atau keluhan. Persempit dengan filter golongan dan sumber katalog.",
            },
            {
              num: "02",
              title: "Telusuri DrugCard",
              desc: "Buka monograf untuk dosis, klasifikasi ATC, label FDA, interaksi, dan profil keamanan dari laporan FAERS.",
            },
            {
              num: "03",
              title: "Periksa kombinasi",
              desc: "Masukkan beberapa obat untuk melihat interaksi dan polifarmasi berisiko, atau tanyakan langsung ke Asisten Obat.",
            },
          ].map((step) => (
            <li
              key={step.num}
              className="flex flex-col gap-3 rounded-xl border border-[#E2E8F0] bg-[#FFFFFF] p-7"
            >
              <span className="flex flex-col items-start gap-2">
                <span className="text-[48px] font-bold leading-none text-[#1A4B36]">
                  {step.num}
                </span>
                <span
                  aria-hidden="true"
                  className="block h-1 w-10 rounded-sm bg-[#F2784B]"
                />
              </span>
              <h3 className="text-xl font-bold text-[#123826]">{step.title}</h3>
              <p className="text-[15px] leading-[1.65] text-[#334155]">
                {step.desc}
              </p>
            </li>
          ))}
        </ol>
      </section>

      {/* PREVIEW DRUGCARD */}
      <section
        aria-labelledby="h-dc"
        className="border-y border-[#C8DDD1] bg-[#E3EEE8]"
      >
        <div className="mx-auto flex w-full max-w-[1200px] flex-wrap items-center gap-12 px-6 py-[72px]">
          <div className="flex min-w-0 flex-[1_1_400px] flex-col gap-5">
            <h2
              id="h-dc"
              className="text-[clamp(26px,3.6vw,36px)] font-bold leading-[1.15] tracking-[-0.01em] text-[#1A4B36]"
            >
              Monograf klinis dalam satu halaman
            </h2>
            <ul className="flex list-none flex-col gap-3 p-0">
              {[
                {
                  n: "1",
                  title: "Ringkasan dan dosis.",
                  body: "Deskripsi, komposisi, dosis, indikasi, efek samping.",
                },
                {
                  n: "2",
                  title: "Farmakologi, ATC, dan FDA Label.",
                  body: "Hierarki lima tingkat dan monograf SPL.",
                },
                {
                  n: "3",
                  title: "Interaksi dan polifarmasi.",
                  body: "Obat, makanan, dan pola laporan serius.",
                },
                {
                  n: "4",
                  title: "Keamanan FAERS dan demografi.",
                  body: "Reaksi terbanyak per kelompok pasien.",
                },
              ].map((item) => (
                <li key={item.n} className="flex items-start gap-3">
                  <span
                    aria-hidden="true"
                    className="inline-flex h-7 w-7 flex-none items-center justify-center rounded-md bg-[#1A4B36] text-[13px] font-bold text-[#FFFFFF]"
                  >
                    {item.n}
                  </span>
                  <span className="text-base leading-[1.55] text-[#0F172A]">
                    <strong>{item.title}</strong> {item.body}
                  </span>
                </li>
              ))}
            </ul>
            <div>
              <button
                type="button"
                onClick={() => onSelectDrug("ibuprofen-400mg")}
                className="inline-flex h-12 items-center justify-center rounded-lg border border-[#1A4B36] bg-[#1A4B36] px-6 text-[15px] font-semibold text-[#FFFFFF] hover:bg-[#123826]"
              >
                Lihat contoh DrugCard
              </button>
            </div>
          </div>

          <div className="min-w-0 flex-[1_1_440px]">
            <div
              onClick={() => onSelectDrug("ibuprofen-400mg")}
              role="button"
              tabIndex={0}
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === " ") {
                  e.preventDefault();
                  onSelectDrug("ibuprofen-400mg");
                }
              }}
              aria-label="Buka contoh DrugCard Ibuprofen 400 mg"
              className="cursor-pointer overflow-hidden rounded-xl border border-[#C8DDD1] bg-[#FFFFFF] hover:border-[#1A4B36]"
            >
              <div className="flex flex-wrap items-start justify-between gap-4 px-[22px] py-5">
                <div className="flex min-w-0 flex-col gap-2.5">
                  <div className="flex flex-wrap gap-1.5">
                    <span className="inline-block rounded bg-[#F1F5F9] px-2 py-1.5 text-xs font-semibold leading-none text-[#334155]">
                      OAINS
                    </span>
                    <span className="inline-block rounded bg-[#FEE2E2] px-2 py-1.5 text-xs font-semibold leading-none text-[#991B1B]">
                      Obat Keras
                    </span>
                  </div>
                  <span className="text-[26px] font-bold leading-[1.15] text-[#123826]">
                    Ibuprofen 400 mg
                  </span>
                  <span className="text-sm text-[#475569]">
                    Merek dagang: Proris, Bufect, Brufen
                  </span>
                </div>
                <div className="flex flex-col gap-0.5 rounded-lg border border-[#D5E8DD] bg-[#EDF4F0] px-4 py-3">
                  <span className="text-xs text-[#475569]">
                    Skor Keamanan FAERS
                  </span>
                  <span className="text-[28px] font-bold leading-none text-[#0F172A]">
                    78
                    <span className="text-sm font-medium text-[#475569]">
                      /100
                    </span>
                  </span>
                </div>
              </div>
              <div className="flex gap-1 overflow-x-auto border-t border-[#E2E8F0] px-3">
                <span className="inline-flex min-h-[44px] items-center whitespace-nowrap border-b-[3px] border-[#F2784B] px-3 text-sm font-bold text-[#1A4B36]">
                  Ringkasan
                </span>
                <span className="inline-flex min-h-[44px] items-center whitespace-nowrap px-3 text-sm text-[#475569]">
                  Farmakologi
                </span>
                <span className="inline-flex min-h-[44px] items-center whitespace-nowrap px-3 text-sm text-[#475569]">
                  Interaksi
                </span>
                <span className="inline-flex min-h-[44px] items-center whitespace-nowrap px-3 text-sm text-[#475569]">
                  FAERS
                </span>
              </div>
              <div className="flex flex-col gap-2.5 bg-[#F2F6F3] px-[22px] pb-[22px] pt-[18px]">
                <div className="flex flex-wrap justify-between gap-x-4 gap-y-1.5 border-b border-[#E2E8F0] pb-2.5 text-sm">
                  <span className="text-[#475569]">Dosis dewasa</span>
                  <span className="font-semibold text-[#0F172A]">
                    200-400 mg tiap 4-6 jam
                  </span>
                </div>
                <div className="flex flex-wrap justify-between gap-x-4 gap-y-1.5 border-b border-[#E2E8F0] pb-2.5 text-sm">
                  <span className="text-[#475569]">Kode ATC</span>
                  <span className="font-mono font-medium text-[#0F172A]">
                    M01AE01
                  </span>
                </div>
                <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1.5 text-sm">
                  <span className="text-[#475569]">
                    Interaksi dengan Warfarin
                  </span>
                  <span className="inline-block rounded border border-[#FDBA74] bg-[#FFEDD5] px-2 py-1 text-xs font-semibold leading-none text-[#9A3412]">
                    Berat
                  </span>
                </div>
                <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1.5 text-sm">
                  <span className="text-[#475569]">
                    Interaksi dengan Captopril
                  </span>
                  <span className="inline-block rounded border border-[#FDE047] bg-[#FEF9C3] px-2 py-1 text-xs font-semibold leading-none text-[#854D0E]">
                    Sedang
                  </span>
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* CTA */}
      <section aria-labelledby="h-cta" className="bg-[#F2784B]">
        <div className="mx-auto flex w-full max-w-[1200px] flex-wrap items-center justify-between gap-6 px-6 py-14">
          <div className="flex min-w-0 flex-[1_1_420px] flex-col gap-2">
            <h2
              id="h-cta"
              className="text-[clamp(26px,3.6vw,36px)] font-bold leading-[1.15] tracking-[-0.01em] text-[#FFFFFF]"
            >
              Mulai dari satu pencarian
            </h2>
            <p className="max-w-[560px] text-[17px] leading-[1.55] text-[#FFFFFF]">
              Buka katalog untuk menelusuri obat, atau tanyakan keluhan Anda ke
              Asisten Obat.
            </p>
          </div>
          <div className="flex flex-wrap gap-3">
            <button
              type="button"
              onClick={() => onOpenMode("catalog")}
              className="inline-flex h-12 items-center justify-center rounded-lg border border-[#1A4B36] bg-[#1A4B36] px-6 text-[15px] font-semibold text-[#FFFFFF] hover:bg-[#123826]"
            >
              Buka Katalog Obat
            </button>
            <button
              type="button"
              onClick={onOpenAsisten}
              className="inline-flex h-12 items-center justify-center rounded-lg border border-[#0F172A] bg-[#FFFFFF] px-6 text-[15px] font-semibold text-[#0F172A] hover:bg-[#EDF4F0]"
            >
              Tanya Asisten Obat
            </button>
          </div>
        </div>
      </section>

      {/* FOOTER */}
      <footer className="bg-[#123826] text-[#D5E8DD]">
        <div className="mx-auto flex w-full max-w-[1200px] flex-col gap-8 px-6 pb-24 pt-12">
          <div className="flex flex-wrap justify-between gap-x-14 gap-y-8">
            <div className="flex max-w-[380px] flex-[1_1_280px] flex-col gap-3.5">
              <img
                src="/logo-medifinder-dark.png"
                alt="MediFinder, Medicine and Pharmacy Search"
                width={220}
                className="block h-auto self-start"
              />
              <p className="text-sm leading-[1.65] text-[#D5E8DD]">
                Portal pengetahuan obat semantik dan farmakovigilans berbasis
                Knowledge Graph.
              </p>
            </div>

            <nav
              aria-label="Navigasi footer"
              className="flex flex-col gap-1"
            >
              <span className="mb-1.5 text-xs font-bold uppercase tracking-[0.08em] text-[#8FB5A1]">
                Jelajahi
              </span>
              <button
                type="button"
                onClick={() => onOpenMode("catalog")}
                className="inline-flex min-h-[36px] items-center text-left text-[15px] text-[#FFFFFF] hover:text-[#F2784B]"
              >
                Katalog Obat
              </button>
              <button
                type="button"
                onClick={() => onOpenMode("reaction")}
                className="inline-flex min-h-[36px] items-center text-left text-[15px] text-[#FFFFFF] hover:text-[#F2784B]"
              >
                Efek Samping
              </button>
              <button
                type="button"
                onClick={() => onOpenMode("checker")}
                className="inline-flex min-h-[36px] items-center text-left text-[15px] text-[#FFFFFF] hover:text-[#F2784B]"
              >
                Cek Interaksi
              </button>
              <button
                type="button"
                onClick={() => onSelectDrug("ibuprofen-400mg")}
                className="inline-flex min-h-[36px] items-center text-left text-[15px] text-[#FFFFFF] hover:text-[#F2784B]"
              >
                Contoh DrugCard
              </button>
            </nav>

            <div className="flex max-w-[300px] flex-col gap-1">
              <span className="mb-1.5 text-xs font-bold uppercase tracking-[0.08em] text-[#8FB5A1]">
                Sumber data
              </span>
              <span className="text-[15px] leading-[1.8] text-[#FFFFFF]">
                IONI BPOM, Farmaplus Kemenkes, DrugBank, OpenFDA (SPL dan
                FAERS), MedDRA, WHO ATC
              </span>
            </div>
          </div>

          <p className="border-t border-[#3C7A5E] pt-5 text-[13px] leading-[1.7] text-[#D5E8DD]">
            Informasi pada MediFinder disusun dari IONI BPOM, Farmaplus
            Kemenkes, OpenFDA Drug Label (SPL), dan OpenFDA FAERS. Skor keamanan
            FAERS bersifat empiris dan bukan bukti sebab-akibat. Informasi ini
            bersifat edukatif dan tidak menggantikan konsultasi dengan dokter
            atau apoteker.
          </p>
        </div>
      </footer>
    </div>
  );
}
