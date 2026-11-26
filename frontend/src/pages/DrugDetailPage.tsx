import { useEffect, useState } from "react";
import {
  Activity,
  AlertTriangle,
  ArrowLeft,
  ChevronDown,
  ChevronUp,
  Database,
  ExternalLink,
  FileText,
  GitFork,
  ShieldCheck,
  Users,
} from "lucide-react";
import {
  getDrugDetail,
  getDrugJsonLd,
  getDrugRdfUrl,
  getDrugReasoning,
  getDrugXmlUrl,
} from "../services/api";
import type {
  DrugDetail,
  DrugReasoningSummary,
  SchemaOrgDrugJsonLd,
} from "../types/drug";

interface DrugDetailPageProps {
  drugId: string;
  onBack: () => void;
  onSelectDrug: (drugId: string) => void;
  onFilterByIndication: (indication: string) => void;
  onFilterByAtc?: (atcPrefix: string) => void;
}

type DetailTab = "overview" | "pharmacology" | "interactions" | "safety";

function getSeverityBadgeClass(severity: string): string {
  if (severity === "Kontraindikasi" || severity === "Berat") {
    return "border-[#B91C1C] text-[#B91C1C] bg-[#FFFFFF]";
  }
  if (severity === "Sedang") {
    return "border-[#B45309] text-[#B45309] bg-[#FFFFFF]";
  }
  return "border-[#0F766E] text-[#0F766E] bg-[#FFFFFF]";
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
  const [semanticOpen, setSemanticOpen] = useState(false);
  const [reasoning, setReasoning] = useState<DrugReasoningSummary | null>(null);
  const [reasoningLoading, setReasoningLoading] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setActiveTab("overview");
    setDemoFilter("all");
    setSemanticOpen(false);
    setReasoning(null);

    const loadDrug = async () => {
      setLoading(true);
      setError(null);
      try {
        const [detailRes, jsonLdRes] = await Promise.all([
          getDrugDetail(drugId),
          getDrugJsonLd(drugId),
        ]);
        if (cancelled) return;
        setDetail(detailRes.data);
        setJsonLd(jsonLdRes);
      } catch (err) {
        if (cancelled) return;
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

  // Pertemuan 4: Injeksi dinamis <link rel="schema.DC"> & <meta name="DC.*"> ke <head>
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

  const handleToggleSemanticPanel = () => {
    const nextOpen = !semanticOpen;
    setSemanticOpen(nextOpen);
    if (nextOpen && !reasoning && !reasoningLoading) {
      setReasoningLoading(true);
      getDrugReasoning(drugId)
        .then((res) => setReasoning(res.data))
        .catch(() => setReasoning(null))
        .finally(() => setReasoningLoading(false));
    }
  };

  if (loading) {
    return (
      <div className="rounded-md border border-[#E2E8F0] bg-[#FFFFFF] p-8 text-center text-sm text-[#475569]">
        Memuat monograf klinis obat...
      </div>
    );
  }

  if (error || !detail) {
    return (
      <div className="space-y-4 rounded-md border border-[#E2E8F0] bg-[#FFFFFF] p-6">
        <button
          type="button"
          onClick={onBack}
          className="inline-flex items-center gap-1.5 text-sm font-medium text-[#0F766E]"
        >
          <ArrowLeft className="h-4 w-4" />
          Kembali ke Katalog
        </button>
        <p className="text-sm text-[#B91C1C]">
          {error || "Data obat tidak ditemukan."}
        </p>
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

  return (
    <div className="space-y-6">
      <div>
        <button
          type="button"
          onClick={onBack}
          className="inline-flex items-center gap-1.5 rounded border border-[#E2E8F0] bg-[#FFFFFF] px-3 py-1.5 text-sm font-medium text-[#0F172A] hover:border-[#0F766E] hover:text-[#0F766E]"
        >
          <ArrowLeft className="h-4 w-4" />
          Kembali ke Katalog
        </button>
      </div>

      {/* Header DrugCard bergaya DrugBank */}
      <header className="rounded-md border border-[#E2E8F0] bg-[#FFFFFF] p-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="space-y-1.5">
            <div className="flex flex-wrap items-center gap-2">
              <p className="text-xs font-semibold uppercase tracking-wide text-[#0F766E]">
                {detail.therapeutic_class || "Monograf Klinis Obat"}
              </p>
              {detail.catalog_source && (
                <span className="rounded border border-[#E2E8F0] bg-[#FAFAFA] px-2 py-0.5 text-[11px] font-medium text-[#475569]">
                  {detail.catalog_source === "IONI-ID"
                    ? "IONI-ID (Kurasi IONI & Farmaplus)"
                    : detail.catalog_source === "FDA-SPL-ID"
                      ? "FDA-SPL-ID (Lokalisasi OpenFDA SPL)"
                      : detail.catalog_source}
                </span>
              )}
              {detail.farmaplus_profile?.drug_category && (
                <span className="rounded border border-[#E2E8F0] bg-[#FAFAFA] px-2 py-0.5 text-[11px] font-medium text-[#0F172A]">
                  {detail.farmaplus_profile.drug_category}
                </span>
              )}
              {detail.farmaplus_profile?.requires_prescription !== null &&
                detail.farmaplus_profile?.requires_prescription !== undefined && (
                  <span className="rounded border border-[#E2E8F0] bg-[#FAFAFA] px-2 py-0.5 text-[11px] font-medium text-[#475569]">
                    {detail.farmaplus_profile.requires_prescription
                      ? "Wajib Resep Dokter"
                      : "Tanpa Resep Dokter"}
                  </span>
                )}
            </div>
            <h2 className="text-2xl font-semibold text-[#0F172A]">
              {detail.name}
            </h2>
            {detail.brand_names.length > 0 && (
              <p className="text-sm text-[#475569]">
                Merek dagang: {detail.brand_names.join(", ")}
              </p>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-4">
            {safetyScore !== null && safetyScore !== undefined && (
              <div className="rounded border border-[#E2E8F0] bg-[#FAFAFA] px-3.5 py-2 text-right">
                <p className="flex items-center justify-end gap-1 text-[11px] font-medium text-[#475569]">
                  <ShieldCheck className="h-3.5 w-3.5 text-[#0F766E]" />
                  Skor Keamanan FAERS
                </p>
                <p className="text-lg font-semibold text-[#0F172A]">
                  {safetyScore}
                  <span className="text-xs font-normal text-[#475569]">/100</span>
                </p>
              </div>
            )}
            {detail.farmaplus_profile?.het_price_idr ? (
              <div className="text-right">
                <p className="text-xs text-[#475569]">
                  Estimasi HET ({detail.farmaplus_profile.packaging || "Per Kemasan"})
                </p>
                <p className="text-xl font-semibold text-[#0F172A]">
                  {new Intl.NumberFormat("id-ID", {
                    style: "currency",
                    currency: "IDR",
                    maximumFractionDigits: 0,
                  }).format(detail.farmaplus_profile.het_price_idr)}
                </p>
              </div>
            ) : null}
          </div>
        </div>

        {/* Tab Navigasi Monograf DrugCard */}
        <nav className="mt-5 flex flex-wrap gap-2 border-t border-[#E2E8F0] pt-4">
          {[
            { id: "overview" as DetailTab, label: "Ringkasan & Dosis" },
            { id: "pharmacology" as DetailTab, label: "Farmakologi, ATC & FDA Label" },
            {
              id: "interactions" as DetailTab,
              label: `Interaksi & Polifarmasi (${detailedInteractions.length + polyRisks.length})`,
            },
            {
              id: "safety" as DetailTab,
              label: `Keamanan FAERS & Demografi (${detail.faers_safety?.primary_suspect_reports ?? 0})`,
            },
          ].map((tab) => (
            <button
              key={tab.id}
              type="button"
              onClick={() => setActiveTab(tab.id)}
              className={`rounded border px-3 py-1.5 text-xs font-medium ${
                activeTab === tab.id
                  ? "border-[#0F766E] bg-[#0F766E] text-[#FFFFFF]"
                  : "border-[#E2E8F0] bg-[#FAFAFA] text-[#475569] hover:border-[#0F766E] hover:text-[#0F766E]"
              }`}
            >
              {tab.label}
            </button>
          ))}
        </nav>
      </header>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Kolom Utama */}
        <div className="space-y-6 lg:col-span-8">
          {activeTab === "overview" && (
            <>
              <section className="rounded-md border border-[#E2E8F0] bg-[#FFFFFF] p-6">
                <h3 className="mb-2 flex items-center gap-2 text-sm font-semibold text-[#0F172A]">
                  <FileText className="h-4 w-4 text-[#0F766E]" />
                  Deskripsi Klinis & Zat Aktif
                </h3>
                <p className="text-sm leading-relaxed text-[#475569]">
                  {detail.description || "Deskripsi klinis belum tersedia."}
                </p>
                {detail.mechanism_of_action_id && (
                  <div className="mt-4 rounded border border-[#E2E8F0] bg-[#FAFAFA] p-3.5">
                    <p className="text-xs font-semibold uppercase tracking-wide text-[#0F766E]">
                      Mekanisme Kerja (Bahasa Indonesia)
                    </p>
                    <p className="mt-1 text-sm leading-relaxed text-[#0F172A]">
                      {detail.mechanism_of_action_id}
                    </p>
                  </div>
                )}
                <div className="mt-4 border-t border-[#E2E8F0] pt-4">
                  <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-[#475569]">
                    Komposisi Zat Aktif
                  </p>
                  <div className="flex flex-wrap gap-2">
                    {detail.active_ingredients.length > 0 ? (
                      detail.active_ingredients.map((ing) => (
                        <span
                          key={ing}
                          className="rounded border border-[#E2E8F0] bg-[#FAFAFA] px-2.5 py-1 text-xs font-medium text-[#0F172A]"
                        >
                          {ing}
                        </span>
                      ))
                    ) : (
                      <span className="text-xs text-[#475569]">Tidak tercatat</span>
                    )}
                  </div>
                </div>
              </section>

              <section className="rounded-md border border-[#E2E8F0] bg-[#FFFFFF] p-6">
                <h3 className="mb-3 text-sm font-semibold text-[#0F172A]">
                  Informasi Dosis & Rute Pemberian
                </h3>
                <div className="overflow-hidden rounded border border-[#E2E8F0]">
                  <table className="w-full border-collapse text-sm">
                    <tbody className="divide-y divide-[#E2E8F0]">
                      <tr>
                        <th className="w-44 bg-[#FAFAFA] px-4 py-2.5 text-left text-xs font-semibold text-[#475569]">
                          Dosis Dewasa
                        </th>
                        <td className="px-4 py-2.5 text-[#0F172A]">
                          {detail.dosage.adult || "Tidak tercantum pada label FDA (rujuk monograf klinis)"}
                        </td>
                      </tr>
                      <tr>
                        <th className="bg-[#FAFAFA] px-4 py-2.5 text-left text-xs font-semibold text-[#475569]">
                          Dosis Anak
                        </th>
                        <td className="px-4 py-2.5 text-[#0F172A]">
                          {detail.dosage.child || "Tidak tercantum pada label FDA"}
                        </td>
                      </tr>
                      <tr>
                        <th className="bg-[#FAFAFA] px-4 py-2.5 text-left text-xs font-semibold text-[#475569]">
                          Dosis Maksimal Harian
                        </th>
                        <td className="px-4 py-2.5 text-[#0F172A]">
                          {detail.dosage.max_daily || "Tidak tercantum pada label FDA"}
                        </td>
                      </tr>
                      <tr>
                        <th className="bg-[#FAFAFA] px-4 py-2.5 text-left text-xs font-semibold text-[#475569]">
                          Rute Pemberian
                        </th>
                        <td className="px-4 py-2.5 text-[#0F172A]">
                          {detail.dosage.route || "Tidak tercatat"}
                        </td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </section>

              <section className="rounded-md border border-[#E2E8F0] bg-[#FFFFFF] p-6">
                <h3 className="mb-3 text-sm font-semibold text-[#0F172A]">
                  Indikasi Penyakit (Klik untuk Filter Katalog)
                </h3>
                <div className="flex flex-wrap gap-2">
                  {detail.indications.length > 0 ? (
                    detail.indications.map((ind) => (
                      <button
                        key={ind}
                        type="button"
                        onClick={() => onFilterByIndication(ind)}
                        className="rounded border border-[#0F766E] bg-[#FFFFFF] px-3 py-1 text-xs font-medium text-[#0F766E] hover:bg-[#0F766E] hover:text-[#FFFFFF]"
                      >
                        {ind}
                      </button>
                    ))
                  ) : (
                    <span className="text-xs text-[#475569]">
                      Belum ada indikasi tercatat.
                    </span>
                  )}
                </div>
              </section>

              <section className="rounded-md border border-[#E2E8F0] bg-[#FFFFFF] p-6">
                <h3 className="mb-3 text-sm font-semibold text-[#0F172A]">
                  Efek Samping Klinis (Monograf)
                </h3>
                <ul className="list-disc space-y-1 pl-5 text-sm text-[#475569]">
                  {detail.side_effects.map((eff) => (
                    <li key={eff}>{eff}</li>
                  ))}
                  {detail.secondary_side_effects.map((eff) => (
                    <li key={eff}>{eff} (sekunder)</li>
                  ))}
                  {detail.side_effects.length === 0 &&
                    detail.secondary_side_effects.length === 0 && (
                      <li>Lihat tab Keamanan FAERS untuk profil reaksi pasca-pemasaran MedDRA.</li>
                    )}
                </ul>
              </section>
            </>
          )}

          {activeTab === "pharmacology" && (
            <>
              <section className="rounded-md border border-[#E2E8F0] bg-[#FFFFFF] p-6 space-y-4">
                <h3 className="text-sm font-semibold text-[#0F172A]">
                  Hierarki Klasifikasi WHO ATC (5-Level SKOS)
                </h3>
                {detail.atc_hierarchy.length > 0 ? (
                  <ol className="space-y-2">
                    {detail.atc_hierarchy.map((lvl) => (
                      <li
                        key={lvl.code}
                        className="flex items-center justify-between rounded border border-[#E2E8F0] bg-[#FAFAFA] px-3 py-2 text-xs"
                        style={{ marginLeft: `${(lvl.level - 1) * 12}px` }}
                      >
                        <div>
                          <span className="font-mono font-semibold text-[#0F766E]">
                            L{lvl.level} • {lvl.code}
                          </span>
                          <span className="ml-2 text-[#0F172A]">{lvl.label}</span>
                        </div>
                        {onFilterByAtc && lvl.level <= 4 && (
                          <button
                            type="button"
                            onClick={() => onFilterByAtc(lvl.code)}
                            className="text-[11px] font-medium text-[#0F766E] hover:underline"
                          >
                            Filter Kelas
                          </button>
                        )}
                      </li>
                    ))}
                  </ol>
                ) : (
                  <p className="text-xs text-[#475569]">
                    Hierarki kode ATC belum tersedia untuk entitas ini.
                  </p>
                )}
              </section>

              <section className="rounded-md border border-[#E2E8F0] bg-[#FFFFFF] p-6 space-y-4">
                <h3 className="text-sm font-semibold text-[#0F172A]">
                  Taksonomi Farmakologi Terstandar FDA (OpenFDA)
                </h3>
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 text-xs">
                  {[
                    { title: "Established Pharmacologic Class (EPC)", items: detail.pharmacologic_classes.epc },
                    { title: "Mechanism of Action (MoA)", items: detail.pharmacologic_classes.moa },
                    { title: "Physiologic Effect (PE)", items: detail.pharmacologic_classes.pe },
                    { title: "Chemical Structure (CS)", items: detail.pharmacologic_classes.cs },
                  ].map((group) => (
                    <div key={group.title} className="rounded border border-[#E2E8F0] bg-[#FAFAFA] p-3">
                      <p className="font-semibold text-[#475569]">{group.title}</p>
                      <div className="mt-2 flex flex-wrap gap-1.5">
                        {group.items.length > 0 ? (
                          group.items.map((item) => (
                            <span
                              key={item}
                              className="rounded border border-[#E2E8F0] bg-[#FFFFFF] px-2 py-0.5 text-[#0F172A]"
                            >
                              {item}
                            </span>
                          ))
                        ) : (
                          <span className="text-[#94A3B8]">-</span>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              </section>

              <section className="rounded-md border border-[#E2E8F0] bg-[#FFFFFF] p-6 space-y-4">
                <div className="flex items-center justify-between">
                  <h3 className="text-sm font-semibold text-[#0F172A]">
                    Monograf Resmi OpenFDA Drug Label (SPL)
                  </h3>
                  {detail.fda_label?.fda_label_url && (
                    <a
                      href={detail.fda_label.fda_label_url}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 text-xs font-medium text-[#0F766E] hover:underline"
                    >
                      <ExternalLink className="h-3 w-3" />
                      DailyMed SPL
                    </a>
                  )}
                </div>
                <dl className="space-y-3 text-xs">
                  {[
                    { label: "Mekanisme Kerja (MoA)", val: detail.fda_label?.mechanism_of_action },
                    { label: "Farmakologi Klinis", val: detail.fda_label?.clinical_pharmacology },
                    { label: "Kontraindikasi", val: detail.fda_label?.contraindications },
                    { label: "Peringatan Klinis", val: detail.fda_label?.warnings },
                    { label: "Ringkasan Interaksi Label FDA", val: detail.fda_label?.drug_interactions_summary },
                  ].map((row) =>
                    row.val ? (
                      <div key={row.label} className="rounded border border-[#E2E8F0] bg-[#FAFAFA] p-3">
                        <dt className="font-semibold text-[#0F172A]">{row.label}</dt>
                        <dd className="mt-1 leading-relaxed text-[#475569]">{row.val}</dd>
                      </div>
                    ) : null
                  )}
                  {!detail.fda_label?.mechanism_of_action &&
                    !detail.fda_label?.clinical_pharmacology &&
                    !detail.fda_label?.contraindications &&
                    !detail.fda_label?.warnings && (
                      <p className="text-[#475569]">
                        Teks monograf SPL FDA belum tersedia untuk sediaan ini.
                      </p>
                    )}
                </dl>
              </section>
            </>
          )}

          {activeTab === "interactions" && (
            <>
              <section className="rounded-md border border-[#E2E8F0] bg-[#FFFFFF] p-6">
                <h3 className="mb-3 flex items-center gap-2 text-sm font-semibold text-[#0F172A]">
                  <AlertTriangle className="h-4 w-4 text-[#0F766E]" />
                  Interaksi Obat Klinis (IONI BPOM & OpenFDA Drug Label SPL)
                </h3>
                {detailedInteractions.length > 0 ? (
                  <ul className="space-y-2.5">
                    {detailedInteractions.map((inter) => (
                      <li
                        key={`${inter.target_uri}-${inter.source}`}
                        className="rounded border border-[#E2E8F0] bg-[#FAFAFA] p-3.5 text-sm"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="font-semibold text-[#0F172A]">
                              {inter.target_name}
                            </span>
                            <span
                              className={`rounded border px-2 py-0.5 text-[11px] font-medium ${getSeverityBadgeClass(
                                inter.severity
                              )}`}
                            >
                              {inter.severity}
                            </span>
                            <span className="rounded border border-[#E2E8F0] bg-[#FFFFFF] px-2 py-0.5 text-[11px] text-[#475569]">
                              {inter.source}
                            </span>
                          </div>
                          {inter.target_drug_id && (
                            <button
                              type="button"
                              onClick={() => onSelectDrug(inter.target_drug_id!)}
                              className="text-xs font-medium text-[#0F766E] hover:underline"
                            >
                              Buka Monograf
                            </button>
                          )}
                        </div>
                        <p className="mt-1.5 text-xs leading-relaxed text-[#475569]">
                          {inter.description}
                        </p>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="text-sm text-[#475569]">
                    Tidak ada interaksi klinis yang tercatat saat ini.
                  </p>
                )}
              </section>

              <section className="rounded-md border border-[#E2E8F0] bg-[#FFFFFF] p-6">
                <h3 className="mb-3 text-sm font-semibold text-[#0F172A]">
                  Interaksi Makanan & Minuman (Standar DrugBank)
                </h3>
                {detail.food_interactions.length > 0 ? (
                  <ul className="list-disc space-y-1.5 pl-5 text-sm text-[#475569]">
                    {detail.food_interactions.map((fi) => (
                      <li key={fi}>{fi}</li>
                    ))}
                  </ul>
                ) : (
                  <p className="text-xs text-[#475569]">
                    Tidak ada catatan interaksi makanan khusus.
                  </p>
                )}
              </section>

              <section className="rounded-md border border-[#E2E8F0] bg-[#FFFFFF] p-6">
                <h3 className="mb-1 flex items-center gap-2 text-sm font-semibold text-[#0F172A]">
                  <Activity className="h-4 w-4 text-[#0F766E]" />
                  Pola Polifarmasi Berisiko Dunia Nyata (OpenFDA FAERS)
                </h3>
                <p className="mb-3 text-xs text-[#475569]">
                  Kombinasi obat yang sering muncul bersamaan pada laporan kasus serius (rawat inap/fatal/interacting) di FAERS.
                </p>
                {polyRisks.length > 0 ? (
                  <div className="space-y-2">
                    {polyRisks.map((pr) => (
                      <div
                        key={pr.partner_uri}
                        className="rounded border border-[#E2E8F0] bg-[#FAFAFA] p-3 text-xs"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="font-semibold text-[#0F172A]">
                              {pr.partner_name}
                            </span>
                            <span className="rounded border border-[#E2E8F0] bg-[#FFFFFF] px-2 py-0.5 text-[11px] text-[#475569]">
                              {pr.role_pattern}
                            </span>
                          </div>
                          {pr.partner_drug_id && (
                            <button
                              type="button"
                              onClick={() => onSelectDrug(pr.partner_drug_id!)}
                              className="font-medium text-[#0F766E] hover:underline"
                            >
                              Lihat Obat
                            </button>
                          )}
                        </div>
                        <p className="mt-1 text-[#475569]">
                          Co-report serius: {pr.co_report_count} | Rawat inap: {pr.hospitalization_count} | Fatal: {pr.death_count}
                        </p>
                        {pr.top_reactions.length > 0 && (
                          <p className="mt-1 text-[#475569]">
                            Reaksi MedDRA terbanyak: {pr.top_reactions.join(", ")}
                          </p>
                        )}
                      </div>
                    ))}
                  </div>
                ) : (
                  <p className="text-xs text-[#475569]">
                    Belum ada pola polifarmasi serius yang melampaui ambang laporan pada shard FAERS ini.
                  </p>
                )}
              </section>
            </>
          )}

          {activeTab === "safety" && (
            <>
              <section className="rounded-md border border-[#E2E8F0] bg-[#FFFFFF] p-6">
                <h3 className="mb-3 flex items-center gap-2 text-sm font-semibold text-[#0F172A]">
                  <ShieldCheck className="h-4 w-4 text-[#0F766E]" />
                  Ringkasan Farmakovigilans & Skor Keamanan Empiris (OpenFDA FAERS)
                </h3>
                <div className="grid grid-cols-2 gap-3 sm:grid-cols-5 text-xs">
                  {[
                    { label: "Skor Keamanan", value: safetyScore != null ? `${safetyScore}/100` : "-" },
                    { label: "Laporan Suspect", value: detail.faers_safety.primary_suspect_reports },
                    { label: "Kasus Serius", value: detail.faers_safety.serious_reports },
                    { label: "Rawat Inap", value: detail.faers_safety.hospitalization_reports },
                    { label: "Kasus Fatal", value: detail.faers_safety.death_reports },
                  ].map((stat) => (
                    <div key={stat.label} className="rounded border border-[#E2E8F0] bg-[#FAFAFA] p-2.5">
                      <p className="text-[#475569]">{stat.label}</p>
                      <p className="mt-1 text-base font-semibold text-[#0F172A]">{stat.value}</p>
                    </div>
                  ))}
                </div>

                <div className="mt-5">
                  <h4 className="mb-2 text-xs font-semibold uppercase tracking-wide text-[#475569]">
                    Reaksi Efek Samping Terbanyak (Tertaut MedDRA & Wikidata)
                  </h4>
                  {detail.faers_safety.top_reactions.length > 0 ? (
                    <div className="overflow-x-auto rounded border border-[#E2E8F0]">
                      <table className="w-full border-collapse text-left text-xs">
                        <thead>
                          <tr className="border-b border-[#E2E8F0] bg-[#FAFAFA] text-[#475569]">
                            <th className="px-3 py-2">Istilah MedDRA PT</th>
                            <th className="px-3 py-2">Laporan</th>
                            <th className="px-3 py-2">Serius / Fatal</th>
                            <th className="px-3 py-2">Ontologi Medis</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-[#E2E8F0]">
                          {detail.faers_safety.top_reactions.map((rxn) => (
                            <tr key={rxn.effect}>
                              <td className="px-3 py-2 font-medium text-[#0F172A]">
                                {rxn.effect}
                                {rxn.id_label && (
                                  <span className="ml-1.5 text-[#475569]">({rxn.id_label})</span>
                                )}
                              </td>
                              <td className="px-3 py-2 font-mono">{rxn.report_count}</td>
                              <td className="px-3 py-2 font-mono text-[#475569]">
                                {rxn.serious_count} / {rxn.death_count}
                              </td>
                              <td className="px-3 py-2">
                                <div className="flex flex-wrap gap-2">
                                  {rxn.meddra_uri && (
                                    <a
                                      href={rxn.meddra_uri}
                                      target="_blank"
                                      rel="noreferrer"
                                      className="text-[#0F766E] hover:underline"
                                    >
                                      MedDRA{rxn.meddra_code ? `:${rxn.meddra_code}` : ""}
                                    </a>
                                  )}
                                  {rxn.wikidata_uri && (
                                    <a
                                      href={rxn.wikidata_uri}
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
                  ) : (
                    <p className="text-xs text-[#475569]">
                      Belum ada laporan reaksi klinis MedDRA untuk obat ini pada shard FAERS.
                    </p>
                  )}
                </div>
              </section>

              <section className="rounded-md border border-[#E2E8F0] bg-[#FFFFFF] p-6">
                <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                  <h3 className="flex items-center gap-2 text-sm font-semibold text-[#0F172A]">
                    <Users className="h-4 w-4 text-[#0F766E]" />
                    Profil Demografis Pasien (Usia & Jenis Kelamin)
                  </h3>
                  <div className="flex flex-wrap gap-1.5">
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
                        onClick={() => setDemoFilter(opt.k)}
                        className={`rounded border px-2 py-0.5 text-[11px] font-medium ${
                          demoFilter === opt.k
                            ? "border-[#0F766E] bg-[#0F766E] text-[#FFFFFF]"
                            : "border-[#E2E8F0] bg-[#FAFAFA] text-[#475569]"
                        }`}
                      >
                        {opt.label}
                      </button>
                    ))}
                  </div>
                </div>
                {filteredDemographics.length > 0 ? (
                  <div className="overflow-x-auto rounded border border-[#E2E8F0]">
                    <table className="w-full border-collapse text-left text-xs">
                      <thead>
                        <tr className="border-b border-[#E2E8F0] bg-[#FAFAFA] text-[#475569]">
                          <th className="px-3 py-2">Strata Pasien</th>
                          <th className="px-3 py-2">Efek Samping (MedDRA)</th>
                          <th className="px-3 py-2">Laporan</th>
                          <th className="px-3 py-2">Kasus Serius</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-[#E2E8F0]">
                        {filteredDemographics.map((item, idx) => (
                          <tr key={`${item.stratum_value}-${item.effect}-${idx}`}>
                            <td className="px-3 py-2 font-medium capitalize text-[#0F172A]">
                              {item.stratum_value}
                              <span className="ml-1 text-[11px] text-[#475569]">
                                (n={item.strata_total_reports})
                              </span>
                            </td>
                            <td className="px-3 py-2 text-[#0F172A]">
                              {item.effect}
                              {item.id_label ? ` (${item.id_label})` : ""}
                            </td>
                            <td className="px-3 py-2 font-mono">{item.report_count}</td>
                            <td className="px-3 py-2 font-mono text-[#475569]">{item.serious_count}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : (
                  <p className="text-xs text-[#475569]">
                    Tidak ada laporan pada filter demografis yang dipilih.
                  </p>
                )}
              </section>
            </>
          )}
        </div>

        {/* Kolom Kanan: Identifier Global & Relasi Graf Multi-Dimensi */}
        <div className="space-y-6 lg:col-span-4">
          <section className="rounded-md border border-[#E2E8F0] bg-[#FFFFFF] p-5">
            <h3 className="mb-3 text-sm font-semibold text-[#0F172A]">
              Identitas Global & Farmakokinetik
            </h3>
            <dl className="grid grid-cols-2 gap-2 text-xs">
              <div className="rounded border border-[#E2E8F0] bg-[#FAFAFA] p-2">
                <dt className="font-semibold text-[#475569]">Kode ATC</dt>
                <dd className="mt-0.5 font-mono text-[#0F172A]">
                  {detail.external_links?.atc_code || "-"}
                </dd>
              </div>
              <div className="rounded border border-[#E2E8F0] bg-[#FAFAFA] p-2">
                <dt className="font-semibold text-[#475569]">FDA UNII</dt>
                <dd className="mt-0.5 font-mono text-[#0F172A]">
                  {detail.external_links?.unii || "-"}
                </dd>
              </div>
              <div className="rounded border border-[#E2E8F0] bg-[#FAFAFA] p-2">
                <dt className="font-semibold text-[#475569]">RxCUI</dt>
                <dd className="mt-0.5 font-mono text-[#0F172A]">
                  {detail.external_links?.rxcui || "-"}
                </dd>
              </div>
              <div className="rounded border border-[#E2E8F0] bg-[#FAFAFA] p-2">
                <dt className="font-semibold text-[#475569]">Nomor CAS</dt>
                <dd className="mt-0.5 font-mono text-[#0F172A]">
                  {detail.external_links?.cas_number || "-"}
                </dd>
              </div>
              <div className="rounded border border-[#E2E8F0] bg-[#FAFAFA] p-2">
                <dt className="font-semibold text-[#475569]">Bioavailabilitas</dt>
                <dd className="mt-0.5 text-[#0F172A]">
                  {detail.external_links?.bioavailability || "Tidak tercantum"}
                </dd>
              </div>
              <div className="rounded border border-[#E2E8F0] bg-[#FAFAFA] p-2">
                <dt className="font-semibold text-[#475569]">Waktu Paruh</dt>
                <dd className="mt-0.5 text-[#0F172A]">
                  {detail.external_links?.elimination_half_life || "Tidak tercantum"}
                </dd>
              </div>
              <div className="col-span-2 rounded border border-[#E2E8F0] bg-[#FAFAFA] p-2">
                <dt className="font-semibold text-[#475569]">Sumber Data</dt>
                <dd className="mt-0.5 text-[#0F172A]">
                  {detail.dublin_core?.source || "IONI BPOM & OpenFDA"}
                </dd>
              </div>
            </dl>
            <div className="mt-3 flex flex-wrap gap-2">
              {detail.external_links?.dbpedia_uri && (
                <a
                  href={detail.external_links.dbpedia_uri}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 rounded border border-[#0F766E] bg-[#FFFFFF] px-2.5 py-1 text-xs font-medium text-[#0F766E] hover:bg-[#0F766E] hover:text-[#FFFFFF]"
                >
                  <ExternalLink className="h-3 w-3" />
                  DBpedia
                </a>
              )}
              {detail.external_links?.drugbank_url && (
                <a
                  href={detail.external_links.drugbank_url}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 rounded border border-[#E2E8F0] bg-[#FAFAFA] px-2.5 py-1 text-xs font-medium text-[#0F172A] hover:border-[#0F766E] hover:text-[#0F766E]"
                >
                  <ExternalLink className="h-3 w-3" />
                  DrugBank ({detail.external_links.drugbank_id})
                </a>
              )}
            </div>
          </section>

          {/* Panel Interoperabilitas Standar Semantik (P2, P3, P4, P7, P11, P12) */}
          <section className="rounded-md border border-[#E2E8F0] bg-[#FFFFFF] p-5">
            <button
              type="button"
              onClick={handleToggleSemanticPanel}
              className="flex w-full items-center justify-between text-left"
            >
              <span className="flex items-center gap-2 text-sm font-semibold text-[#0F172A]">
                <Database className="h-4 w-4 text-[#0F766E]" />
                Standar Semantik & Inferensi OWL 2 RL
              </span>
              {semanticOpen ? (
                <ChevronUp className="h-4 w-4 text-[#475569]" />
              ) : (
                <ChevronDown className="h-4 w-4 text-[#475569]" />
              )}
            </button>
            <p className="mt-1 text-xs text-[#475569]">
              Ekspor DrugBank XML, JSON-LD, RDF (Turtle/RDF-XML/N-Triples), Dublin Core & jejak reasoning.
            </p>

            {semanticOpen && (
              <div className="mt-4 space-y-4 border-t border-[#E2E8F0] pt-3 text-xs">
                <div>
                  <p className="mb-2 font-semibold text-[#475569]">
                    Ekspor Multi-Format (XML / JSON-LD / SPARQL CONSTRUCT RDF)
                  </p>
                  <div className="flex flex-wrap gap-1.5">
                    {[
                      { label: "XML DrugBank", href: getDrugXmlUrl(detail.id) },
                      { label: "JSON-LD", href: `/api/drugs/${encodeURIComponent(detail.id)}/jsonld` },
                      { label: "Turtle (.ttl)", href: getDrugRdfUrl(detail.id, "turtle") },
                      { label: "RDF/XML", href: getDrugRdfUrl(detail.id, "xml") },
                      { label: "N-Triples (.nt)", href: getDrugRdfUrl(detail.id, "nt") },
                    ].map((exp) => (
                      <a
                        key={exp.label}
                        href={exp.href}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 rounded border border-[#E2E8F0] bg-[#FAFAFA] px-2.5 py-1 font-mono text-[11px] font-medium text-[#0F172A] hover:border-[#0F766E] hover:text-[#0F766E]"
                      >
                        <ExternalLink className="h-3 w-3" />
                        {exp.label}
                      </a>
                    ))}
                  </div>
                </div>

                <div>
                  <p className="mb-1.5 font-semibold text-[#475569]">
                    Jejak Inferensi OWL 2 RL (Asserted vs Inferred)
                  </p>
                  {reasoningLoading ? (
                    <p className="text-[#475569]">Memuat jejak inferensi...</p>
                  ) : reasoning ? (
                    <div className="space-y-2 rounded border border-[#E2E8F0] bg-[#FAFAFA] p-3">
                      <div>
                        <span className="font-semibold text-[#0F172A]">Grup Terapi SKOS (skos:broader+): </span>
                        <span className="text-[#475569]">
                          {reasoning.inferred_relations.skos_top_groups_property_path?.join(", ") || "-"}
                        </span>
                      </div>
                      <div>
                        <span className="font-semibold text-[#0F172A]">Invers (obat:diobatiOleh): </span>
                        <span className="text-[#475569]">
                          {reasoning.inferred_relations.inverse_diobatiOleh_indications?.slice(0, 6).join(", ") || "-"}
                        </span>
                      </div>
                      <div>
                        <span className="font-semibold text-[#0F172A]">Simetris (berinteraksiDengan): </span>
                        <span className="text-[#475569]">
                          {reasoning.inferred_relations.symmetric_berinteraksiDengan_targets?.slice(0, 6).join(", ") || "-"}
                        </span>
                      </div>
                      <div>
                        <span className="font-semibold text-[#0F172A]">Transitif (memilikiEfekSamaDengan): </span>
                        <span className="text-[#475569]">
                          {reasoning.inferred_relations.transitive_memilikiEfekSamaDengan?.slice(0, 5).join(", ") || "-"}
                        </span>
                      </div>
                      <div className="border-t border-[#E2E8F0] pt-2">
                        <p className="font-semibold text-[#0F766E]">Aksioma Aktif:</p>
                        <ul className="mt-1 list-disc space-y-0.5 pl-4 text-[11px] text-[#475569]">
                          {reasoning.axioms_applied.map((ax) => (
                            <li key={ax}>{ax}</li>
                          ))}
                        </ul>
                      </div>
                    </div>
                  ) : (
                    <p className="text-[#475569]">Data jejak inferensi belum tersedia.</p>
                  )}
                </div>

                {detail.dublin_core && (
                  <div className="border-t border-[#E2E8F0] pt-2">
                    <p className="mb-1 font-semibold text-[#475569]">Metadata Dublin Core (DCMES)</p>
                    <p className="font-mono text-[11px] text-[#475569]">
                      ID: {detail.dublin_core.identifier || detail.uri}
                    </p>
                    {detail.dublin_core.rights && (
                      <p className="mt-0.5 text-[11px] text-[#475569]">
                        Lisensi: {detail.dublin_core.rights}
                      </p>
                    )}
                  </div>
                )}
              </div>
            )}
          </section>

          {[
            {
              title: "Obat dalam Cabang ATC Sama (SKOS)",
              items: detail.related_drugs.same_atc_class,
              empty: "Belum ada obat lain pada cabang ATC yang sama.",
            },
            {
              title: "Obat dengan Mekanisme / Kelas FDA Sama",
              items: detail.related_drugs.same_pharmacologic_class,
              empty: "Belum ada obat lain dengan MoA/EPC FDA yang sama.",
            },
            {
              title: "Obat dengan Zat Aktif Sama",
              items: detail.related_drugs.same_active_ingredient,
              empty: "Belum ada sediaan lain dengan zat aktif sama.",
            },
          ].map((panel) => (
            <section
              key={panel.title}
              className="rounded-md border border-[#E2E8F0] bg-[#FFFFFF] p-5"
            >
              <h3 className="mb-3 flex items-center gap-2 text-sm font-semibold text-[#0F172A]">
                <GitFork className="h-4 w-4 text-[#0F766E]" />
                {panel.title}
              </h3>
              {panel.items.length > 0 ? (
                <ul className="space-y-1.5">
                  {panel.items.slice(0, 8).map((rel) => (
                    <li key={rel.uri}>
                      <button
                        type="button"
                        onClick={() => onSelectDrug(rel.id)}
                        className="flex w-full items-center justify-between rounded border border-[#E2E8F0] bg-[#FAFAFA] px-3 py-2 text-left text-xs font-medium text-[#0F172A] hover:border-[#0F766E]"
                      >
                        <span>{rel.name}</span>
                        <span className="text-[#0F766E]">Buka</span>
                      </button>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-xs text-[#475569]">{panel.empty}</p>
              )}
            </section>
          ))}
        </div>
      </div>
    </div>
  );
}
