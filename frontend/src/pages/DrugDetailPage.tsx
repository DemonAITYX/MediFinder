import { useEffect, useState } from "react";
import { ArrowLeft, ChevronRight, ExternalLink } from "lucide-react";
import { getDrugDetail, getDrugJsonLd } from "../services/api";
import type { DrugDetail, SchemaOrgDrugJsonLd } from "../types/drug";

interface DrugDetailPageProps {
  drugId: string;
  onBack: () => void;
  onSelectDrug: (drugId: string) => void;
  onFilterByIndication: (indication: string) => void;
  onFilterByAtc?: (atcPrefix: string) => void;
}

type DetailTab = "overview" | "pharmacology" | "interactions" | "safety";

function formatNum(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "0";
  return value.toLocaleString("id-ID");
}

function getCategoryBadgeClass(category: string | null): string {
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

export function DrugDetailPage({
  drugId,
  onBack,
  onSelectDrug,
  onFilterByIndication,
  onFilterByAtc,
}: DrugDetailPageProps) {
  const [detail, setDetail] = useState<DrugDetail | null>(null);
  const [jsonLd, setJsonLd] = useState<SchemaOrgDrugJsonLd | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<DetailTab>("overview");
  const [demoFilter, setDemoFilter] = useState<string>("all");

  useEffect(() => {
    let cancelled = false;
    setActiveTab("overview");
    setDemoFilter("all");

    const loadDrug = async () => {
      setLoading(true);
      setError(null);
      setDetail(null);
      setJsonLd(null);
      try {
        const [detailRes, jsonLdRes] = await Promise.all([
          getDrugDetail(drugId),
          getDrugJsonLd(drugId).catch(() => null),
        ]);
        if (cancelled) return;
        setDetail(detailRes.data);
        setJsonLd(jsonLdRes);
      } catch (err) {
        if (cancelled) return;
        setDetail(null);
        setJsonLd(null);
        setError(
          err instanceof Error
            ? err.message
            : "Gagal memuat detail informasi obat."
        );
      } finally {
        if (!cancelled) {
          setLoading(false);
        }
      }
    };

    void loadDrug();

    return () => {
      cancelled = true;
    };
  }, [drugId]);

  // Injeksi senyap schema.org/Drug JSON-LD ke <head> (tidak ditampilkan sebagai kode di halaman)
  useEffect(() => {
    const existing = document.getElementById("medifinder-jsonld");
    if (existing) existing.remove();
    if (!jsonLd) return;

    const script = document.createElement("script");
    script.id = "medifinder-jsonld";
    script.type = "application/ld+json";
    script.textContent = JSON.stringify(jsonLd);
    document.head.appendChild(script);

    return () => {
      const node = document.getElementById("medifinder-jsonld");
      if (node) node.remove();
    };
  }, [jsonLd]);

  // Injeksi senyap metadata Dublin Core <meta name="DC.*"> ke <head>
  useEffect(() => {
    const cleanup = () => {
      document
        .querySelectorAll('[data-medifinder-dc="true"]')
        .forEach((el) => el.remove());
    };
    cleanup();
    if (!detail) return cleanup;

    const dcLink = document.createElement("link");
    dcLink.rel = "schema.DC";
    dcLink.href = "http://purl.org/dc/elements/1.1/";
    dcLink.setAttribute("data-medifinder-dc", "true");
    document.head.appendChild(dcLink);

    const dc = detail.dublin_core;
    const metaPairs: Array<[string, string | null | undefined]> = [
      ["DC.title", dc?.title || `Monograf Obat ${detail.name}`],
      ["DC.creator", dc?.creator || "Tim Kurasi MediFinder"],
      ["DC.subject", dc?.subject || detail.therapeutic_class],
      ["DC.description", dc?.description || detail.description],
      ["DC.publisher", dc?.publisher || "MediFinder Semantic Health Data"],
      ["DC.date", dc?.date],
      ["DC.type", dc?.type || "Dataset"],
      ["DC.format", dc?.format || "application/ld+json"],
      ["DC.identifier", dc?.identifier || detail.uri],
      ["DC.source", dc?.source || detail.catalog_source],
      ["DC.language", dc?.language || "id"],
      ["DC.rights", dc?.rights],
    ];
    for (const [name, content] of metaPairs) {
      if (!content) continue;
      const meta = document.createElement("meta");
      meta.name = name;
      meta.content = content;
      meta.setAttribute("data-medifinder-dc", "true");
      document.head.appendChild(meta);
    }

    return cleanup;
  }, [detail]);

  if (loading) {
    return (
      <div className="mx-auto max-w-[1200px] px-6 py-12">
        <div className="rounded-lg border border-[#E2E8F0] bg-[#FFFFFF] p-8 text-center text-[15px] text-[#475569]">
          Memuat informasi obat...
        </div>
      </div>
    );
  }

  if (error || !detail) {
    return (
      <div className="mx-auto max-w-[1200px] px-6 py-12">
        <div className="space-y-4 rounded-lg border border-[#E2E8F0] bg-[#FFFFFF] p-6">
          <button
            type="button"
            onClick={onBack}
            className="inline-flex min-h-[44px] items-center gap-1.5 text-sm font-semibold text-[#1A4B36] hover:text-[#123826]"
          >
            <ArrowLeft className="h-4 w-4" />
            Kembali ke Katalog Obat
          </button>
          <p className="text-sm font-medium text-[#991B1B]">
            {error || "Data obat tidak ditemukan."}
          </p>
        </div>
      </div>
    );
  }

  const demographics = detail.faers_safety?.demographics ?? [];
  const filteredDemographics =
    demoFilter === "all"
      ? demographics
      : demographics.filter((d) => d.stratum_value === demoFilter);

  const detailedInteractions = detail.related_drugs?.detailed_interactions ?? [];
  const polyRisks = detail.faers_safety?.polypharmacy_risks ?? [];
  const safetyScore = detail.faers_safety?.empirical_safety_score;

  const tabs: Array<{ id: DetailTab; label: string }> = [
    { id: "overview", label: "Ringkasan & Aturan Pakai" },
    { id: "pharmacology", label: "Cara Kerja & Info Resmi" },
    {
      id: "interactions",
      label: `Interaksi Obat (${detailedInteractions.length + polyRisks.length})`,
    },
    {
      id: "safety",
      label: `Laporan Efek Samping (${formatNum(
        detail.faers_safety?.primary_suspect_reports ?? 0
      )})`,
    },
  ];

  const identitasRows = [
    { label: "Kode Kelompok (ATC)", value: detail.external_links?.atc_code || "-", mono: true },
    { label: "Kode UNII", value: detail.external_links?.unii || "-", mono: true },
    { label: "Nomor CAS", value: detail.external_links?.cas_number || "-", mono: true },
    {
      label: "Tingkat penyerapan",
      value: detail.external_links?.bioavailability || "Tidak tercantum",
      mono: false,
    },
    {
      label: "Lama bertahan di tubuh",
      value: detail.external_links?.elimination_half_life || "Tidak tercantum",
      mono: false,
    },
    {
      label: "Sumber informasi",
      value: detail.dublin_core?.source || "BPOM, Kemenkes, FDA",
      mono: false,
    },
  ];

  const relatedGroups = [
    {
      title: "Obat sejenis",
      items: detail.related_drugs.same_atc_class,
      empty: "Belum ada obat lain pada kelompok yang sama.",
    },
    {
      title: "Obat dengan cara kerja serupa",
      items: detail.related_drugs.same_pharmacologic_class,
      empty: "Belum ada obat lain dengan cara kerja serupa.",
    },
    {
      title: "Obat dengan kandungan sama",
      items: detail.related_drugs.same_active_ingredient,
      empty: "Belum ada obat lain dengan kandungan sama.",
    },
  ];

  return (
    <div className="flex flex-col bg-[#F2F6F3] text-[#0F172A]">
      {/* HERO HEADER DRUGCARD (Desain Albariqi) */}
      <div className="border-b-4 border-[#F2784B] bg-[#1A4B36]">
        <div className="mx-auto flex w-full max-w-[1200px] flex-col gap-4 px-6 pb-8 pt-4">
          <button
            type="button"
            onClick={onBack}
            className="inline-flex min-h-[44px] items-center gap-1.5 self-start text-sm font-semibold text-[#FFFFFF] hover:text-[#D5E8DD]"
          >
            <ArrowLeft className="h-4 w-4" />
            Kembali ke Katalog Obat
          </button>

          <header className="overflow-hidden rounded-lg border border-[#E2E8F0] bg-[#FFFFFF]">
            <div className="flex flex-wrap items-start justify-between gap-6 px-6 pb-5 pt-6">
              <div className="flex min-w-0 flex-[1_1_420px] flex-col gap-3">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="inline-block rounded bg-[#F1F5F9] px-2 py-1.5 text-xs font-bold leading-none text-[#334155]">
                    {detail.therapeutic_class || "Informasi Obat"}
                  </span>
                  {detail.catalog_source && (
                    <span className="inline-block rounded bg-[#F1F5F9] px-2 py-1.5 text-xs font-bold leading-none text-[#334155]">
                      {detail.catalog_source === "IONI-ID"
                        ? "Katalog Indonesia (BPOM)"
                        : detail.catalog_source === "FDA-SPL-ID"
                          ? "Terjemahan FDA"
                          : detail.catalog_source}
                    </span>
                  )}
                  {detail.farmaplus_profile?.drug_category && (
                    <span
                      className={`inline-block rounded px-2 py-1.5 text-xs font-bold leading-none ${getCategoryBadgeClass(
                        detail.farmaplus_profile.drug_category
                      )}`}
                    >
                      {detail.farmaplus_profile.drug_category}
                    </span>
                  )}
                  {detail.farmaplus_profile?.requires_prescription !== null &&
                    detail.farmaplus_profile?.requires_prescription !==
                      undefined && (
                      <span
                        className={`inline-block rounded border px-2 py-1.5 text-xs font-bold leading-none ${
                          detail.farmaplus_profile.requires_prescription
                            ? "border-[#991B1B] bg-[#FFFFFF] text-[#991B1B]"
                            : "border-[#1A4B36] bg-[#EDF4F0] text-[#1A4B36]"
                        }`}
                      >
                        {detail.farmaplus_profile.requires_prescription
                          ? "Wajib Resep Dokter"
                          : "Tanpa Resep Dokter"}
                      </span>
                    )}
                </div>

                <h1 className="text-[clamp(26px,4vw,34px)] font-bold leading-[1.15] tracking-[-0.01em] text-[#0F172A]">
                  {detail.name}
                </h1>

                {detail.brand_names.length > 0 && (
                  <p className="text-[15px] leading-[1.6] text-[#475569]">
                    <span className="font-semibold text-[#0F172A]">
                      Merek dagang:
                    </span>{" "}
                    {detail.brand_names.join(", ")}
                  </p>
                )}
              </div>

              {(safetyScore != null || detail.farmaplus_profile?.het_price_idr) && (
                <div className="flex flex-wrap gap-8 rounded-lg border border-[#D5E8DD] bg-[#EDF4F0] px-5 py-4">
                  {safetyScore != null && (
                    <div className="flex flex-col gap-1">
                      <span className="text-xs text-[#475569]">
                        Skor Keamanan
                      </span>
                      <span className="text-[34px] font-bold leading-none text-[#0F172A]">
                        {safetyScore}
                        <span className="text-base font-medium text-[#475569]">
                          /100
                        </span>
                      </span>
                    </div>
                  )}
                  {detail.farmaplus_profile?.het_price_idr ? (
                    <div className="flex flex-col gap-1">
                      <span className="text-xs text-[#475569]">
                        Kisaran Harga (
                        {detail.farmaplus_profile.packaging || "Per Kemasan"})
                      </span>
                      <span className="text-2xl font-bold leading-tight text-[#123826]">
                        {new Intl.NumberFormat("id-ID", {
                          style: "currency",
                          currency: "IDR",
                          maximumFractionDigits: 0,
                        }).format(detail.farmaplus_profile.het_price_idr)}
                      </span>
                    </div>
                  ) : null}
                </div>
              )}
            </div>

            <div
              role="tablist"
              aria-label="Bagian monograf"
              className="flex gap-1 overflow-x-auto border-t border-[#E2E8F0] px-4"
            >
              {tabs.map((tab) => {
                const active = activeTab === tab.id;
                return (
                  <button
                    key={tab.id}
                    type="button"
                    role="tab"
                    aria-selected={active}
                    onClick={() => setActiveTab(tab.id)}
                    className={`min-h-[48px] whitespace-nowrap border-b-2 px-4 text-[15px] ${
                      active
                        ? "border-[#F2784B] font-semibold text-[#1A4B36]"
                        : "border-transparent font-medium text-[#475569] hover:border-[#CBD5E1] hover:text-[#0F172A]"
                    }`}
                  >
                    {tab.label}
                  </button>
                );
              })}
            </div>
          </header>
        </div>
      </div>

      {/* KONTEN UTAMA 2 KOLOM */}
      <main className="mx-auto flex w-full max-w-[1200px] flex-col gap-6 px-6 pb-24 pt-8">
        <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-12">
          {/* KOLOM KIRI: TAB MONOGRAF */}
          <div className="flex flex-col gap-6 lg:col-span-8">
            {activeTab === "overview" && (
              <>
                <section className="flex flex-col gap-3 rounded-lg border border-[#E2E8F0] bg-[#FFFFFF] p-6">
                  <h2 className="text-xl font-bold tracking-[-0.01em] text-[#1A4B36]">
                    Tentang obat ini
                  </h2>
                  <p className="max-w-[720px] text-[15px] leading-[1.7] text-[#1E293B]">
                    {detail.description || "Penjelasan obat belum tersedia."}
                  </p>

                  {detail.mechanism_of_action_id && (
                    <div className="mt-1 rounded-md border border-[#D5E8DD] bg-[#EDF4F0] p-4">
                      <p className="text-xs font-bold uppercase tracking-[0.04em] text-[#1A4B36]">
                        Cara kerja obat
                      </p>
                      <p className="mt-1 text-[15px] leading-[1.65] text-[#0F172A]">
                        {detail.mechanism_of_action_id}
                      </p>
                    </div>
                  )}

                  <div className="mt-1 flex flex-col gap-1.5">
                    <span className="text-[13px] font-semibold text-[#475569]">
                      Kandungan utama
                    </span>
                    {detail.active_ingredients.length > 0 ? (
                      <p className="text-[15px] text-[#0F172A]">
                        {detail.active_ingredients.join(", ")}
                      </p>
                    ) : (
                      <p className="text-sm text-[#475569]">Tidak tercatat</p>
                    )}
                  </div>
                </section>

                <section className="flex flex-col gap-1 rounded-lg border border-[#E2E8F0] bg-[#FFFFFF] p-6">
                  <h2 className="mb-2 text-xl font-bold tracking-[-0.01em] text-[#1A4B36]">
                    Aturan pakai &amp; dosis
                  </h2>
                  {[
                    {
                      k: "Dosis dewasa",
                      v:
                        detail.dosage.adult ||
                        "Tidak tercantum pada kemasan (tanyakan ke dokter atau apoteker)",
                    },
                    {
                      k: "Dosis anak",
                      v: detail.dosage.child || "Tidak tercantum pada kemasan",
                    },
                    {
                      k: "Dosis maksimal harian",
                      v:
                        detail.dosage.max_daily || "Tidak tercantum pada kemasan",
                    },
                    {
                      k: "Cara penggunaan",
                      v: detail.dosage.route || "Tidak tercatat",
                    },
                  ].map((row) => (
                    <div
                      key={row.k}
                      className="flex flex-wrap gap-x-6 gap-y-1 border-t border-[#E2E8F0] py-3.5"
                    >
                      <span className="w-[200px] flex-none text-sm font-semibold text-[#475569]">
                        {row.k}
                      </span>
                      <span className="min-w-0 flex-1 text-[15px] leading-[1.6] text-[#0F172A]">
                        {row.v}
                      </span>
                    </div>
                  ))}
                </section>

                <section className="flex flex-col gap-3 rounded-lg border border-[#E2E8F0] bg-[#FFFFFF] p-6">
                  <h2 className="text-xl font-bold tracking-[-0.01em] text-[#1A4B36]">
                    Kegunaan
                  </h2>
                  <div className="flex flex-wrap gap-2">
                    {detail.indications.length > 0 ? (
                      detail.indications.map((ind) => (
                        <button
                          key={ind}
                          type="button"
                          onClick={() => onFilterByIndication(ind)}
                          className="inline-flex min-h-[44px] items-center rounded-full border border-[#CBD5E1] bg-[#FFFFFF] px-3.5 text-sm font-medium text-[#0F172A] hover:border-[#1A4B36] hover:bg-[#EDF4F0] hover:text-[#1A4B36]"
                        >
                          {ind}
                        </button>
                      ))
                    ) : (
                      <span className="text-sm text-[#475569]">
                        Belum ada info kegunaan tercatat.
                      </span>
                    )}
                  </div>
                  <p className="text-[13px] text-[#475569]">
                    Klik salah satu kegunaan di atas untuk melihat obat lain
                    yang serupa.
                  </p>
                </section>

                <section className="flex flex-wrap gap-6 rounded-lg border border-[#E2E8F0] bg-[#FFFFFF] p-6">
                  <div className="flex min-w-[240px] flex-1 flex-col gap-2.5">
                    <h2 className="text-xl font-bold tracking-[-0.01em] text-[#1A4B36]">
                      Efek samping yang umum
                    </h2>
                    {detail.side_effects.length > 0 ? (
                      <ul className="list-disc space-y-1 pl-5 text-[15px] leading-[1.8] text-[#0F172A]">
                        {detail.side_effects.map((eff) => (
                          <li key={eff}>{eff}</li>
                        ))}
                      </ul>
                    ) : (
                      <p className="text-sm text-[#475569]">
                        Lihat tab Laporan Efek Samping untuk daftar keluhan yang
                        pernah dilaporkan.
                      </p>
                    )}
                  </div>
                  {detail.secondary_side_effects.length > 0 && (
                    <div className="flex min-w-[240px] flex-1 flex-col gap-2.5">
                      <h2 className="text-xl font-bold tracking-[-0.01em] text-[#1A4B36]">
                        Efek samping lainnya
                      </h2>
                      <ul className="list-disc space-y-1 pl-5 text-[15px] leading-[1.8] text-[#0F172A]">
                        {detail.secondary_side_effects.map((eff) => (
                          <li key={eff}>{eff}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                </section>
              </>
            )}

            {activeTab === "pharmacology" && (
              <>
                <section className="flex flex-col gap-1 rounded-lg border border-[#E2E8F0] bg-[#FFFFFF] p-6">
                  <h2 className="text-xl font-bold tracking-[-0.01em] text-[#1A4B36]">
                    Kelompok obat (WHO ATC)
                  </h2>
                  <p className="mb-3 text-sm text-[#475569]">
                    Urutan kelompok obat dari umum ke khusus. Klik Lihat Obat
                    Serupa untuk mencari obat di kelompok yang sama.
                  </p>
                  {detail.atc_hierarchy.length > 0 ? (
                    detail.atc_hierarchy.map((lvl) => (
                      <div
                        key={lvl.code}
                        className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 border-t border-[#E2E8F0] py-2"
                      >
                        <div
                          className="flex min-w-0 flex-wrap items-baseline gap-x-3 gap-y-1"
                          style={{
                            paddingLeft: `${Math.max(0, lvl.level - 1) * 18}px`,
                          }}
                        >
                          <span className="w-6 text-xs font-bold text-[#475569]">
                            L{lvl.level}
                          </span>
                          <span className="font-mono text-sm font-medium text-[#0F172A]">
                            {lvl.code}
                          </span>
                          <span className="text-[15px] text-[#0F172A]">
                            {lvl.label}
                          </span>
                        </div>
                        {onFilterByAtc && lvl.level <= 4 && (
                          <button
                            type="button"
                            onClick={() => onFilterByAtc(lvl.code)}
                            className="inline-flex min-h-[44px] items-center text-sm font-semibold text-[#1A4B36] hover:text-[#123826] hover:underline"
                          >
                            Lihat Obat Serupa
                          </button>
                        )}
                      </div>
                    ))
                  ) : (
                    <p className="text-sm text-[#475569]">
                      Info kelompok obat belum tersedia.
                    </p>
                  )}
                </section>

                <section className="flex flex-col gap-1 rounded-lg border border-[#E2E8F0] bg-[#FFFFFF] p-6">
                  <h2 className="mb-2 text-xl font-bold tracking-[-0.01em] text-[#1A4B36]">
                    Kategori &amp; cara kerja obat
                  </h2>
                  {[
                    {
                      k: "Golongan obat",
                      items: detail.pharmacologic_classes.epc,
                    },
                    {
                      k: "Cara kerja",
                      items: detail.pharmacologic_classes.moa,
                    },
                    {
                      k: "Efek pada tubuh",
                      items: detail.pharmacologic_classes.pe,
                    },
                    {
                      k: "Kelompok senyawa",
                      items: detail.pharmacologic_classes.cs,
                    },
                  ].map((row) => (
                    <div
                      key={row.k}
                      className="flex flex-wrap gap-x-6 gap-y-1 border-t border-[#E2E8F0] py-3.5"
                    >
                      <span className="w-[240px] flex-none text-sm font-semibold text-[#475569]">
                        {row.k}
                      </span>
                      <span className="min-w-0 flex-1 text-[15px] text-[#0F172A]">
                        {row.items.length > 0 ? row.items.join(", ") : "-"}
                      </span>
                    </div>
                  ))}
                </section>

                <section className="flex flex-col gap-4 rounded-lg border border-[#E2E8F0] bg-[#FFFFFF] p-6">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <h2 className="text-xl font-bold tracking-[-0.01em] text-[#1A4B36]">
                      Informasi label resmi (FDA)
                    </h2>
                    {detail.fda_label?.fda_label_url && (
                      <a
                        href={detail.fda_label.fda_label_url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex min-h-[44px] items-center gap-1.5 text-sm font-semibold text-[#1A4B36] hover:text-[#123826] hover:underline"
                      >
                        Lihat Label Resmi
                        <ExternalLink className="h-3.5 w-3.5" />
                      </a>
                    )}
                  </div>
                  {[
                    {
                      h: "Cara kerja obat",
                      t: detail.fda_label?.mechanism_of_action,
                    },
                    {
                      h: "Info kerja obat di tubuh",
                      t: detail.fda_label?.clinical_pharmacology,
                    },
                    {
                      h: "Kapan tidak boleh diminum",
                      t: detail.fda_label?.contraindications,
                    },
                    { h: "Peringatan penting", t: detail.fda_label?.warnings },
                    {
                      h: "Catatan interaksi obat",
                      t: detail.fda_label?.drug_interactions_summary,
                    },
                  ].map((row) =>
                    row.t ? (
                      <div
                        key={row.h}
                        className="flex flex-col gap-1 border-t border-[#E2E8F0] pt-3.5"
                      >
                        <h3 className="text-sm font-semibold text-[#475569]">
                          {row.h}
                        </h3>
                        <p className="max-w-[760px] text-[15px] leading-[1.7] text-[#1E293B]">
                          {row.t}
                        </p>
                      </div>
                    ) : null
                  )}
                  {!detail.fda_label?.mechanism_of_action &&
                    !detail.fda_label?.clinical_pharmacology &&
                    !detail.fda_label?.contraindications &&
                    !detail.fda_label?.warnings &&
                    !detail.fda_label?.drug_interactions_summary && (
                      <p className="text-sm text-[#475569]">
                        Informasi label resmi belum tersedia untuk obat ini.
                      </p>
                    )}
                </section>
              </>
            )}

            {activeTab === "interactions" && (
              <>
                <section className="flex flex-col gap-1 rounded-lg border border-[#E2E8F0] bg-[#FFFFFF] p-6">
                  <h2 className="text-xl font-bold tracking-[-0.01em] text-[#1A4B36]">
                    Interaksi dengan obat lain
                  </h2>
                  <p className="mb-3 text-sm text-[#475569]">
                    Berdasarkan data resmi BPOM dan FDA
                  </p>
                  {detailedInteractions.length > 0 ? (
                    detailedInteractions.map((inter) => (
                      <div
                        key={`${inter.target_uri}-${inter.source}`}
                        className="flex flex-col gap-2 border-t border-[#E2E8F0] py-4"
                      >
                        <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
                          <strong className="text-base text-[#0F172A]">
                            {inter.target_name}
                          </strong>
                          <span
                            className={`inline-block rounded px-2 py-1 text-xs font-bold leading-none ${getSeverityBadgeClass(
                              inter.severity
                            )}`}
                          >
                            {inter.severity}
                          </span>
                          <span className="text-[13px] text-[#475569]">
                            {inter.source}
                          </span>
                        </div>
                        <p className="max-w-[760px] text-[15px] leading-[1.65] text-[#1E293B]">
                          {inter.description}
                        </p>
                        {inter.target_drug_id && (
                          <button
                            type="button"
                            onClick={() => onSelectDrug(inter.target_drug_id!)}
                            className="inline-flex min-h-[44px] items-center gap-1 self-start text-sm font-semibold text-[#1A4B36] hover:text-[#123826]"
                          >
                            Lihat Detail Obat
                            <ChevronRight className="h-4 w-4" />
                          </button>
                        )}
                      </div>
                    ))
                  ) : (
                    <p className="text-sm text-[#475569]">
                      Belum ada catatan interaksi obat saat ini.
                    </p>
                  )}
                </section>

                <section className="flex flex-col gap-3 rounded-lg border border-[#E2E8F0] bg-[#FFFFFF] p-6">
                  <h2 className="text-xl font-bold tracking-[-0.01em] text-[#1A4B36]">
                    Interaksi makanan dan minuman
                  </h2>
                  {detail.food_interactions.length > 0 ? (
                    <ul className="max-w-[760px] list-disc space-y-1 pl-5 text-[15px] leading-[1.8] text-[#0F172A]">
                      {detail.food_interactions.map((fi) => (
                        <li key={fi}>{fi}</li>
                      ))}
                    </ul>
                  ) : (
                    <p className="text-sm text-[#475569]">
                      Tidak ada catatan interaksi makanan khusus.
                    </p>
                  )}
                </section>

                <section className="flex flex-col gap-1 rounded-lg border border-[#E2E8F0] bg-[#FFFFFF] p-6">
                  <h2 className="text-xl font-bold tracking-[-0.01em] text-[#1A4B36]">
                    Risiko saat diminum bersama obat lain
                  </h2>
                  <p className="mb-3 text-sm text-[#475569]">
                    Pasangan obat yang sering muncul pada laporan efek samping
                    serius
                  </p>
                  {polyRisks.length > 0 ? (
                    polyRisks.map((pr) => (
                      <div
                        key={pr.partner_uri}
                        className="flex flex-col gap-3 border-t border-[#E2E8F0] py-4"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <strong className="text-base text-[#0F172A]">
                            {detail.name} + {pr.partner_name}
                          </strong>
                          {pr.partner_drug_id && (
                            <button
                              type="button"
                              onClick={() => onSelectDrug(pr.partner_drug_id!)}
                              className="text-sm font-semibold text-[#1A4B36] hover:underline"
                            >
                              Lihat Obat
                            </button>
                          )}
                        </div>
                        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                          <div className="flex flex-col gap-0.5">
                            <span className="text-xs text-[#475569]">
                              Laporan bersamaan
                            </span>
                            <strong className="text-lg text-[#0F172A]">
                              {formatNum(pr.co_report_count)}
                            </strong>
                          </div>
                          <div className="flex flex-col gap-0.5">
                            <span className="text-xs text-[#475569]">
                              Rawat inap
                            </span>
                            <strong className="text-lg text-[#0F172A]">
                              {formatNum(pr.hospitalization_count)}
                            </strong>
                          </div>
                          <div className="flex flex-col gap-0.5">
                            <span className="text-xs text-[#475569]">
                              Kasus fatal
                            </span>
                            <strong className="text-lg text-[#0F172A]">
                              {formatNum(pr.death_count)}
                            </strong>
                          </div>
                          <div className="flex flex-col gap-0.5">
                            <span className="text-xs text-[#475569]">
                              Keluhan terbanyak
                            </span>
                            <span className="text-sm font-semibold leading-[1.5] text-[#0F172A]">
                              {pr.top_reactions.length > 0
                                ? pr.top_reactions.join(", ")
                                : "-"}
                            </span>
                          </div>
                        </div>
                      </div>
                    ))
                  ) : (
                    <p className="text-sm text-[#475569]">
                      Belum ada laporan risiko serius dari penggunaan bersamaan
                      dengan obat lain.
                    </p>
                  )}
                </section>
              </>
            )}

            {activeTab === "safety" && (
              <>
                <section
                  aria-label="Ringkasan keamanan obat"
                  className="grid grid-cols-2 gap-3 sm:grid-cols-5"
                >
                  {[
                    {
                      k: "Skor Keamanan",
                      v: safetyScore != null ? String(safetyScore) : "-",
                      unit: safetyScore != null ? "/100" : "",
                    },
                    {
                      k: "Total Laporan",
                      v: formatNum(detail.faers_safety.primary_suspect_reports),
                      unit: "",
                    },
                    {
                      k: "Kasus Serius",
                      v: formatNum(detail.faers_safety.serious_reports),
                      unit: "",
                    },
                    {
                      k: "Rawat Inap",
                      v: formatNum(detail.faers_safety.hospitalization_reports),
                      unit: "",
                    },
                    {
                      k: "Kasus Fatal",
                      v: formatNum(detail.faers_safety.death_reports),
                      unit: "",
                    },
                  ].map((m) => (
                    <div
                      key={m.k}
                      className="flex flex-col gap-1.5 rounded-lg border border-[#E2E8F0] bg-[#FFFFFF] p-4"
                    >
                      <span className="text-[13px] text-[#475569]">{m.k}</span>
                      <span className="text-[26px] font-bold leading-none text-[#0F172A]">
                        {m.v}
                        {m.unit && (
                          <span className="text-sm font-medium text-[#475569]">
                            {m.unit}
                          </span>
                        )}
                      </span>
                    </div>
                  ))}
                </section>

                <section className="flex flex-col gap-3 rounded-lg border border-[#E2E8F0] bg-[#FFFFFF] p-6">
                  <h2 className="text-xl font-bold tracking-[-0.01em] text-[#1A4B36]">
                    Keluhan efek samping terbanyak
                  </h2>
                  {detail.faers_safety.top_reactions.length > 0 ? (
                    <div className="overflow-x-auto">
                      <table className="w-full min-w-[600px] border-collapse text-left text-sm">
                        <thead>
                          <tr className="border-b border-[#E2E8F0] text-xs font-semibold uppercase tracking-[0.04em] text-[#475569]">
                            <th className="py-2.5 pr-4">Keluhan / Efek Samping</th>
                            <th className="px-3 py-2.5">Jumlah Laporan</th>
                            <th className="px-3 py-2.5">Serius / Fatal</th>
                            <th className="py-2.5 pl-3">Referensi</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-[#E2E8F0]">
                          {detail.faers_safety.top_reactions.map((rxn) => (
                            <tr key={rxn.effect} className="hover:bg-[#F8FAFC]">
                              <td className="py-3 pr-4 text-[15px] text-[#0F172A]">
                                {rxn.effect}
                                {rxn.id_label ? ` (${rxn.id_label})` : ""}
                              </td>
                              <td className="px-3 py-3 font-semibold text-[#0F172A]">
                                {formatNum(rxn.report_count)}
                              </td>
                              <td className="px-3 py-3 text-[#475569]">
                                {formatNum(rxn.serious_count)} /{" "}
                                {formatNum(rxn.death_count)}
                              </td>
                              <td className="py-3 pl-3">
                                <div className="flex flex-wrap gap-4">
                                  {rxn.meddra_uri && (
                                    <a
                                      href={rxn.meddra_uri}
                                      target="_blank"
                                      rel="noreferrer"
                                      className="font-semibold text-[#1A4B36] hover:underline"
                                    >
                                      MedDRA
                                    </a>
                                  )}
                                  {rxn.wikidata_uri && (
                                    <a
                                      href={rxn.wikidata_uri}
                                      target="_blank"
                                      rel="noreferrer"
                                      className="font-semibold text-[#1A4B36] hover:underline"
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
                  ) : (
                    <p className="text-sm text-[#475569]">
                      Belum ada laporan efek samping untuk obat ini.
                    </p>
                  )}
                </section>

                <section className="flex flex-col gap-4 rounded-lg border border-[#E2E8F0] bg-[#FFFFFF] p-6">
                  <h2 className="text-xl font-bold tracking-[-0.01em] text-[#1A4B36]">
                    Laporan berdasarkan usia &amp; jenis kelamin
                  </h2>
                  <div
                    role="group"
                    aria-label="Filter usia dan jenis kelamin"
                    className="flex flex-wrap gap-2"
                  >
                    {[
                      { k: "all", label: "Semua" },
                      { k: "anak", label: "Anak (<18)" },
                      { k: "dewasa", label: "Dewasa (18-59)" },
                      { k: "lansia", label: "Lansia (>=60)" },
                      { k: "laki-laki", label: "Laki-laki" },
                      { k: "perempuan", label: "Perempuan" },
                    ].map((opt) => (
                      <button
                        key={opt.k}
                        type="button"
                        aria-pressed={demoFilter === opt.k}
                        onClick={() => setDemoFilter(opt.k)}
                        className={`min-h-[44px] rounded-full border px-4 text-sm font-medium ${
                          demoFilter === opt.k
                            ? "border-[#1A4B36] bg-[#1A4B36] text-[#FFFFFF]"
                            : "border-[#CBD5E1] bg-[#FFFFFF] text-[#0F172A] hover:bg-[#F1F5F9]"
                        }`}
                      >
                        {opt.label}
                      </button>
                    ))}
                  </div>

                  {filteredDemographics.length > 0 ? (
                    <div className="overflow-x-auto">
                      <table className="w-full min-w-[580px] border-collapse text-left text-sm">
                        <thead>
                          <tr className="border-b border-[#E2E8F0] text-xs font-semibold uppercase tracking-[0.04em] text-[#475569]">
                            <th className="py-2.5 pr-4">Kelompok pasien</th>
                            <th className="px-3 py-2.5">
                              Keluhan / Efek Samping
                            </th>
                            <th className="px-3 py-2.5">Jumlah Laporan</th>
                            <th className="py-2.5 pl-3">Kasus serius</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-[#E2E8F0]">
                          {filteredDemographics.map((item, idx) => (
                            <tr
                              key={`${item.stratum_value}-${item.effect}-${idx}`}
                              className="hover:bg-[#F8FAFC]"
                            >
                              <td className="py-3 pr-4 font-semibold capitalize text-[#0F172A]">
                                {item.stratum_value}
                                <span className="ml-1.5 text-xs font-normal text-[#475569]">
                                  (total {formatNum(item.strata_total_reports)})
                                </span>
                              </td>
                              <td className="px-3 py-3 text-[#334155]">
                                {item.effect}
                                {item.id_label ? ` (${item.id_label})` : ""}
                              </td>
                              <td className="px-3 py-3 font-medium text-[#0F172A]">
                                {formatNum(item.report_count)}
                              </td>
                              <td className="py-3 pl-3 text-[#475569]">
                                {formatNum(item.serious_count)}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  ) : (
                    <p className="text-sm text-[#475569]">
                      Belum ada laporan untuk kelompok pasien yang dipilih.
                    </p>
                  )}
                </section>
              </>
            )}
          </div>

          {/* KOLOM KANAN: SIDEBAR INFO RINGKAS & OBAT TERKAIT */}
          <aside
            aria-label="Panel samping"
            className="flex flex-col gap-6 lg:col-span-4"
          >
            <section className="flex flex-col gap-1 rounded-lg border border-[#E2E8F0] bg-[#FFFFFF] p-5">
              <h2 className="mb-2 text-lg font-bold tracking-[-0.01em] text-[#1A4B36]">
                Info ringkas &amp; referensi
              </h2>
              {identitasRows.map((row) => (
                <div
                  key={row.label}
                  className="flex justify-between gap-4 border-t border-[#E2E8F0] py-2.5 text-sm"
                >
                  <span className="text-[#475569]">{row.label}</span>
                  <span
                    className={`text-right font-medium text-[#0F172A] ${
                      row.mono ? "font-mono" : ""
                    }`}
                  >
                    {row.value}
                  </span>
                </div>
              ))}
              {(detail.external_links?.dbpedia_uri ||
                detail.external_links?.drugbank_url) && (
                <div className="flex flex-wrap gap-x-5 border-t border-[#E2E8F0] pt-1.5">
                  {detail.external_links?.dbpedia_uri && (
                    <a
                      href={detail.external_links.dbpedia_uri}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex min-h-[44px] items-center gap-1 text-sm font-semibold text-[#1A4B36] hover:text-[#123826] hover:underline"
                    >
                      DBpedia
                      <ExternalLink className="h-3.5 w-3.5" />
                    </a>
                  )}
                  {detail.external_links?.drugbank_url && (
                    <a
                      href={detail.external_links.drugbank_url}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex min-h-[44px] items-center gap-1 text-sm font-semibold text-[#1A4B36] hover:text-[#123826] hover:underline"
                    >
                      DrugBank ({detail.external_links.drugbank_id})
                      <ExternalLink className="h-3.5 w-3.5" />
                    </a>
                  )}
                </div>
              )}
            </section>

            <section className="flex flex-col gap-4 rounded-lg border border-[#E2E8F0] bg-[#FFFFFF] p-5">
              <h2 className="text-lg font-bold tracking-[-0.01em] text-[#1A4B36]">
                Obat terkait
              </h2>
              {relatedGroups.map((group) => (
                <div
                  key={group.title}
                  className="flex flex-col gap-2 border-t border-[#E2E8F0] pt-3.5"
                >
                  <h3 className="text-[13px] font-semibold text-[#475569]">
                    {group.title}
                  </h3>
                  {group.items.length > 0 ? (
                    <div className="flex flex-wrap gap-2">
                      {group.items.slice(0, 8).map((rel) => (
                        <button
                          key={rel.uri}
                          type="button"
                          onClick={() => onSelectDrug(rel.id)}
                          className="inline-flex min-h-[40px] items-center rounded-full border border-[#CBD5E1] bg-[#FFFFFF] px-3.5 text-left text-sm font-medium text-[#0F172A] hover:border-[#1A4B36] hover:bg-[#EDF4F0] hover:text-[#1A4B36]"
                        >
                          {rel.name}
                        </button>
                      ))}
                    </div>
                  ) : (
                    <p className="text-xs text-[#475569]">{group.empty}</p>
                  )}
                </div>
              ))}
            </section>
          </aside>
        </div>

        <footer className="rounded-lg bg-[#1A4B36] px-6 py-5 text-[13px] leading-[1.6] text-[#D5E8DD]">
          Informasi pada halaman ini dirangkum dari sumber resmi BPOM, Farmaplus
          Kemenkes, dan FDA. Selalu konsultasikan dengan dokter atau apoteker
          sebelum mengonsumsi obat.
        </footer>
      </main>
    </div>
  );
}
