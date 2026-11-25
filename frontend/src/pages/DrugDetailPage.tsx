import { useEffect, useState } from "react";
import {
  AlertTriangle,
  ArrowLeft,
  Code2,
  Database,
  ExternalLink,
  FileText,
  GitFork,
} from "lucide-react";
import { getDrugDetail, getDrugJsonLd } from "../services/api";
import type { DrugDetail, SchemaOrgDrugJsonLd } from "../types/drug";

interface DrugDetailPageProps {
  drugId: string;
  onBack: () => void;
  onSelectDrug: (drugId: string) => void;
  onFilterByIndication: (indication: string) => void;
}

type InspectorTab = "rdf" | "dublin_core" | "jsonld" | "sparql";

export function DrugDetailPage({
  drugId,
  onBack,
  onSelectDrug,
  onFilterByIndication,
}: DrugDetailPageProps) {
  const [detail, setDetail] = useState<DrugDetail | null>(null);
  const [jsonLd, setJsonLd] = useState<SchemaOrgDrugJsonLd | null>(null);
  const [sparqlQuery, setSparqlQuery] = useState("");
  const [activeTab, setActiveTab] = useState<InspectorTab>("rdf");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;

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
        setSparqlQuery(detailRes.sparql_query_used);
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

  // Suntikkan <script type="application/ld+json"> (schema.org/Drug) ke <head>
  useEffect(() => {
    const existing = document.getElementById("medifinder-jsonld");
    if (existing) {
      existing.remove();
    }
    if (!jsonLd) return;

    const script = document.createElement("script");
    script.id = "medifinder-jsonld";
    script.type = "application/ld+json";
    script.textContent = JSON.stringify(jsonLd);
    document.head.appendChild(script);

    return () => {
      const node = document.getElementById("medifinder-jsonld");
      if (node) {
        node.remove();
      }
    };
  }, [jsonLd]);

  if (loading) {
    return (
      <div className="rounded-md border border-[#E2E8F0] bg-[#FFFFFF] p-8 text-center text-sm text-[#475569]">
        Memuat monograf semantik obat...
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

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <button
          type="button"
          onClick={onBack}
          className="inline-flex items-center gap-1.5 rounded border border-[#E2E8F0] bg-[#FFFFFF] px-3 py-1.5 text-sm font-medium text-[#0F172A] hover:border-[#0F766E] hover:text-[#0F766E]"
        >
          <ArrowLeft className="h-4 w-4" />
          Kembali ke Katalog
        </button>
        <a
          href={`/api/drugs/${encodeURIComponent(detail.id)}/jsonld`}
          target="_blank"
          rel="noreferrer"
          className="inline-flex items-center gap-1.5 rounded border border-[#E2E8F0] bg-[#FFFFFF] px-3 py-1.5 text-xs font-medium text-[#0F172A] hover:border-[#0F766E] hover:text-[#0F766E]"
        >
          <ExternalLink className="h-3.5 w-3.5" />
          Buka Endpoint JSON-LD
        </a>
      </div>

      <header className="rounded-md border border-[#E2E8F0] bg-[#FFFFFF] p-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <p className="text-xs font-semibold uppercase tracking-wide text-[#0F766E]">
                {detail.therapeutic_class || "Katalog Klinis Obat"}
              </p>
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
            <h2 className="mt-1.5 text-2xl font-semibold text-[#0F172A]">
              {detail.name}
            </h2>
            {detail.brand_names.length > 0 && (
              <p className="mt-1 text-sm text-[#475569]">
                Merek dagang: {detail.brand_names.join(", ")}
              </p>
            )}
          </div>
          <div className="text-right">
            {detail.farmaplus_profile?.het_price_idr ? (
              <div className="mb-1.5">
                <p className="text-[11px] text-[#475569]">
                  Estimasi HET ({detail.farmaplus_profile.packaging || "Per Kemasan"})
                </p>
                <p className="text-lg font-semibold text-[#0F172A]">
                  {new Intl.NumberFormat("id-ID", {
                    style: "currency",
                    currency: "IDR",
                    maximumFractionDigits: 0,
                  }).format(detail.farmaplus_profile.het_price_idr)}
                </p>
              </div>
            ) : null}
            <span className="inline-block rounded border border-[#E2E8F0] bg-[#FAFAFA] px-2.5 py-1 font-mono text-xs text-[#475569]">
              ID: {detail.id}
            </span>
          </div>
        </div>
      </header>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Kolom Kiri: Profil Klinis */}
        <div className="space-y-6 lg:col-span-7">
          <section className="rounded-md border border-[#E2E8F0] bg-[#FFFFFF] p-6">
            <h3 className="mb-2 flex items-center gap-2 text-sm font-semibold text-[#0F172A]">
              <FileText className="h-4 w-4 text-[#0F766E]" />
              Deskripsi Klinis & Zat Aktif
            </h3>
            <p className="text-sm leading-relaxed text-[#475569]">
              {detail.description || "Deskripsi klinis belum tersedia."}
            </p>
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
                      {detail.dosage.adult || "-"}
                    </td>
                  </tr>
                  <tr>
                    <th className="bg-[#FAFAFA] px-4 py-2.5 text-left text-xs font-semibold text-[#475569]">
                      Dosis Anak
                    </th>
                    <td className="px-4 py-2.5 text-[#0F172A]">
                      {detail.dosage.child || "-"}
                    </td>
                  </tr>
                  <tr>
                    <th className="bg-[#FAFAFA] px-4 py-2.5 text-left text-xs font-semibold text-[#475569]">
                      Dosis Maksimal Harian
                    </th>
                    <td className="px-4 py-2.5 text-[#0F172A]">
                      {detail.dosage.max_daily || "-"}
                    </td>
                  </tr>
                  <tr>
                    <th className="bg-[#FAFAFA] px-4 py-2.5 text-left text-xs font-semibold text-[#475569]">
                      Rute Pemberian
                    </th>
                    <td className="px-4 py-2.5 text-[#0F172A]">
                      {detail.dosage.route || "-"}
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
              Efek Samping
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
                  <li>Belum ada catatan efek samping.</li>
                )}
            </ul>
          </section>

          <section className="rounded-md border border-[#E2E8F0] bg-[#FFFFFF] p-6">
            <h3 className="mb-3 flex items-center gap-2 text-sm font-semibold text-[#0F172A]">
              <AlertTriangle className="h-4 w-4 text-[#0F766E]" />
              Peringatan Interaksi Obat
            </h3>
            {detail.related_drugs.potential_interactions.length > 0 ? (
              <ul className="space-y-2">
                {detail.related_drugs.potential_interactions.map((inter) => (
                  <li
                    key={inter.uri}
                    className="flex items-center justify-between rounded border border-[#E2E8F0] bg-[#FAFAFA] px-3 py-2 text-sm"
                  >
                    <span className="font-medium text-[#0F172A]">
                      {inter.name}
                    </span>
                    <button
                      type="button"
                      onClick={() => onSelectDrug(inter.id)}
                      className="text-xs font-medium text-[#0F766E] hover:underline"
                    >
                      Lihat Obat
                    </button>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-sm text-[#475569]">
                Tidak ada interaksi antar-entitas obat yang tercatat pada graf.
              </p>
            )}
          </section>
        </div>

        {/* Kolom Kanan: Relasi Semantik & Inspektor RDF/SPARQL */}
        <div className="space-y-6 lg:col-span-5">
          <section className="rounded-md border border-[#E2E8F0] bg-[#FFFFFF] p-6">
            <h3 className="mb-3 text-sm font-semibold text-[#0F172A]">
              Linked Open Data (DBpedia & DrugBank)
            </h3>
            <dl className="grid grid-cols-2 gap-2.5 text-xs">
              <div className="rounded border border-[#E2E8F0] bg-[#FAFAFA] p-2.5">
                <dt className="font-semibold text-[#475569]">Kode ATC</dt>
                <dd className="mt-0.5 font-mono text-[#0F172A]">
                  {detail.external_links?.atc_code || "-"}
                </dd>
              </div>
              <div className="rounded border border-[#E2E8F0] bg-[#FAFAFA] p-2.5">
                <dt className="font-semibold text-[#475569]">Nomor CAS</dt>
                <dd className="mt-0.5 font-mono text-[#0F172A]">
                  {detail.external_links?.cas_number || "-"}
                </dd>
              </div>
              <div className="rounded border border-[#E2E8F0] bg-[#FAFAFA] p-2.5">
                <dt className="font-semibold text-[#475569]">DrugBank ID</dt>
                <dd className="mt-0.5 font-mono text-[#0F172A]">
                  {detail.external_links?.drugbank_id || "-"}
                </dd>
              </div>
              <div className="rounded border border-[#E2E8F0] bg-[#FAFAFA] p-2.5">
                <dt className="font-semibold text-[#475569]">Bentuk Sediaan</dt>
                <dd className="mt-0.5 text-[#0F172A]">
                  {detail.farmaplus_profile?.dosage_form || "-"}
                </dd>
              </div>
              <div className="col-span-2 rounded border border-[#E2E8F0] bg-[#FAFAFA] p-2.5">
                <dt className="font-semibold text-[#475569]">
                  Bioavailabilitas (DBpedia)
                </dt>
                <dd className="mt-0.5 text-[#0F172A]">
                  {detail.external_links?.bioavailability || "-"}
                </dd>
              </div>
              <div className="col-span-2 rounded border border-[#E2E8F0] bg-[#FAFAFA] p-2.5">
                <dt className="font-semibold text-[#475569]">
                  Waktu Paruh Eliminasi (DBpedia)
                </dt>
                <dd className="mt-0.5 text-[#0F172A]">
                  {detail.external_links?.elimination_half_life || "-"}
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
                  DBpedia (owl:sameAs)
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

          <section className="rounded-md border border-[#E2E8F0] bg-[#FFFFFF] p-6">
            <h3 className="mb-3 flex items-center gap-2 text-sm font-semibold text-[#0F172A]">
              <GitFork className="h-4 w-4 text-[#0F766E]" />
              Obat dengan Efek / Kelas Terapi Sama
            </h3>
            {detail.related_drugs.same_therapeutic_class.length > 0 ? (
              <ul className="space-y-2">
                {detail.related_drugs.same_therapeutic_class.map((rel) => (
                  <li key={rel.uri}>
                    <button
                      type="button"
                      onClick={() => onSelectDrug(rel.id)}
                      className="flex w-full items-center justify-between rounded border border-[#E2E8F0] bg-[#FAFAFA] px-3 py-2 text-left text-sm text-[#0F172A] hover:border-[#0F766E]"
                    >
                      <span>{rel.name}</span>
                      <span className="text-xs text-[#0F766E]">Buka</span>
                    </button>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-xs text-[#475569]">
                Belum ada obat lain dalam kelas terapi yang sama.
              </p>
            )}
          </section>

          <section className="rounded-md border border-[#E2E8F0] bg-[#FFFFFF] p-6">
            <h3 className="mb-3 text-sm font-semibold text-[#0F172A]">
              Obat dengan Zat Aktif Sama
            </h3>
            {detail.related_drugs.same_active_ingredient.length > 0 ? (
              <ul className="space-y-2">
                {detail.related_drugs.same_active_ingredient.map((rel) => (
                  <li key={rel.uri}>
                    <button
                      type="button"
                      onClick={() => onSelectDrug(rel.id)}
                      className="flex w-full items-center justify-between rounded border border-[#E2E8F0] bg-[#FAFAFA] px-3 py-2 text-left text-sm text-[#0F172A] hover:border-[#0F766E]"
                    >
                      <span>{rel.name}</span>
                      <span className="text-xs text-[#0F766E]">Buka</span>
                    </button>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-xs text-[#475569]">
                Belum ada obat lain dengan zat aktif yang sama.
              </p>
            )}
          </section>

          <section className="rounded-md border border-[#E2E8F0] bg-[#FFFFFF] p-6">
            <h3 className="mb-3 flex items-center gap-2 text-sm font-semibold text-[#0F172A]">
              <Code2 className="h-4 w-4 text-[#0F766E]" />
              Panel Inspeksi RDF & Semantik
            </h3>

            <div className="mb-4 flex flex-wrap gap-1.5 border-b border-[#E2E8F0] pb-3">
              {(
                [
                  ["rdf", "URI RDF"],
                  ["dublin_core", "Dublin Core"],
                  ["jsonld", "JSON-LD"],
                  ["sparql", "SPARQL"],
                ] as const
              ).map(([tabKey, label]) => (
                <button
                  key={tabKey}
                  type="button"
                  onClick={() => setActiveTab(tabKey)}
                  className={`rounded px-2.5 py-1 text-xs font-medium ${
                    activeTab === tabKey
                      ? "bg-[#0F766E] text-[#FFFFFF]"
                      : "border border-[#E2E8F0] bg-[#FAFAFA] text-[#475569] hover:text-[#0F172A]"
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>

            {activeTab === "rdf" && (
              <div className="space-y-2 text-xs">
                <p className="font-semibold text-[#475569]">
                  Subject Resource URI
                </p>
                <p className="break-all rounded border border-[#E2E8F0] bg-[#FAFAFA] p-2.5 font-mono text-[#0F172A]">
                  {detail.uri}
                </p>
                <p className="text-[#475569]">
                  Tipe RDF: <code className="font-mono">obat:Obat</code>,{" "}
                  <code className="font-mono">schema:Drug</code>
                </p>
              </div>
            )}

            {activeTab === "dublin_core" && (
              <dl className="space-y-2 text-xs">
                <div className="rounded border border-[#E2E8F0] bg-[#FAFAFA] p-2.5">
                  <dt className="font-semibold text-[#475569]">dc:title</dt>
                  <dd className="text-[#0F172A]">
                    {detail.dublin_core.title || "-"}
                  </dd>
                </div>
                <div className="rounded border border-[#E2E8F0] bg-[#FAFAFA] p-2.5">
                  <dt className="font-semibold text-[#475569]">dc:source</dt>
                  <dd className="text-[#0F172A]">
                    {detail.dublin_core.source || "-"}
                  </dd>
                </div>
                <div className="rounded border border-[#E2E8F0] bg-[#FAFAFA] p-2.5">
                  <dt className="font-semibold text-[#475569]">dc:publisher</dt>
                  <dd className="text-[#0F172A]">
                    {detail.dublin_core.publisher || "-"}
                  </dd>
                </div>
                <div className="rounded border border-[#E2E8F0] bg-[#FAFAFA] p-2.5">
                  <dt className="font-semibold text-[#475569]">dc:date</dt>
                  <dd className="text-[#0F172A]">
                    {detail.dublin_core.date || "-"}
                  </dd>
                </div>
                <div className="rounded border border-[#E2E8F0] bg-[#FAFAFA] p-2.5">
                  <dt className="font-semibold text-[#475569]">dc:language</dt>
                  <dd className="text-[#0F172A]">
                    {detail.dublin_core.language || "-"}
                  </dd>
                </div>
              </dl>
            )}

            {activeTab === "jsonld" && (
              <pre className="max-h-80 overflow-auto rounded border border-[#E2E8F0] bg-[#FAFAFA] p-3 font-mono text-xs text-[#0F172A]">
                {JSON.stringify(jsonLd, null, 2)}
              </pre>
            )}

            {activeTab === "sparql" && (
              <div className="space-y-2">
                <div className="flex items-center gap-1.5 text-xs font-semibold text-[#475569]">
                  <Database className="h-3.5 w-3.5 text-[#0F766E]" />
                  SPARQL 1.1 Query
                </div>
                <pre className="max-h-80 overflow-auto rounded border border-[#E2E8F0] bg-[#FAFAFA] p-3 font-mono text-xs text-[#0F172A]">
                  {sparqlQuery}
                </pre>
              </div>
            )}
          </section>
        </div>
      </div>
    </div>
  );
}
