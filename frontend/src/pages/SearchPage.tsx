import { useEffect, useState } from "react";
import {
  ChevronRight,
  Code2,
  Database,
  FileCode,
  Filter,
  LayoutGrid,
  Search,
  Table2,
} from "lucide-react";
import { getXmlExportUrl, searchDrugs } from "../services/api";
import type { DrugSearchItem } from "../types/drug";

interface SearchPageProps {
  initialIndication?: string;
  onSelectDrug: (drugId: string) => void;
}

const DRUG_CATEGORIES = [
  "Semua Golongan",
  "Obat Bebas",
  "Obat Bebas Terbatas",
  "Obat Keras",
];

const QUICK_INDICATIONS = [
  "Demam",
  "Hipertensi",
  "Diabetes Melitus Tipe 2",
  "Rinitis Alergi",
  "GERD",
  "Nyeri Sendi",
];

const THERAPEUTIC_CLASSES = [
  "Semua Kelas Terapi",
  "Analgesik dan Antipiretik",
  "Analgesik Antiinflamasi Nonsteroid (OAINS)",
  "Antibiotik Penisilin",
  "Antibiotik Fluorokuinolon",
  "Antibiotik Makrolida",
  "Antibiotik Sefalosporin",
  "Antihipertensi Calcium Channel Blocker",
  "Antihipertensi ACE Inhibitor",
  "Antihipertensi Angiotensin II Receptor Blocker",
  "Antihipertensi Beta-Blocker Kardioselektif",
  "Diuretik Kuat (Loop Diuretic)",
  "Antidiabetes Biguanide",
  "Antidiabetes Sulfonilurea",
  "Antidiabetes DPP-4 Inhibitor",
  "Antihistamin Generasi Kedua",
  "Antihistamin Generasi Pertama",
  "Obat Lambung Proton Pump Inhibitor (PPI)",
  "Obat Lambung Antasida",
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
  if (category === "Obat Bebas") return "bg-[#15803D]";
  if (category === "Obat Bebas Terbatas") return "bg-[#1D4ED8]";
  if (category === "Obat Keras") return "bg-[#B91C1C]";
  return "bg-[#94A3B8]";
}

export function SearchPage({
  initialIndication = "",
  onSelectDrug,
}: SearchPageProps) {
  const [queryText, setQueryText] = useState("");
  const [indicationFilter, setIndicationFilter] = useState(initialIndication);
  const [activeIngredientFilter, setActiveIngredientFilter] = useState("");
  const [selectedCategory, setSelectedCategory] = useState("Semua Golongan");
  const [selectedClass, setSelectedClass] = useState("Semua Kelas Terapi");
  const [viewMode, setViewMode] = useState<"cards" | "table">("cards");

  const [drugs, setDrugs] = useState<DrugSearchItem[]>([]);
  const [sparqlQuery, setSparqlQuery] = useState("");
  const [showSparql, setShowSparql] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setIndicationFilter(initialIndication);
  }, [initialIndication]);

  const fetchCatalog = async (
    q: string,
    indication: string,
    activeIngredient: string,
    category: string
  ) => {
    setLoading(true);
    setError(null);
    try {
      const result = await searchDrugs({
        q,
        indication,
        activeIngredient,
        category: category === "Semua Golongan" ? undefined : category,
      });
      setDrugs(result.data);
      setSparqlQuery(result.sparql_query_used);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Gagal mengambil data katalog obat dari server."
      );
      setDrugs([]);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void fetchCatalog(
      queryText,
      indicationFilter,
      activeIngredientFilter,
      selectedCategory
    );
  }, [indicationFilter, selectedCategory]);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    void fetchCatalog(
      queryText,
      indicationFilter,
      activeIngredientFilter,
      selectedCategory
    );
  };

  const handleReset = () => {
    setQueryText("");
    setIndicationFilter("");
    setActiveIngredientFilter("");
    setSelectedCategory("Semua Golongan");
    setSelectedClass("Semua Kelas Terapi");
    void fetchCatalog("", "", "", "Semua Golongan");
  };

  const filteredDrugs =
    selectedClass === "Semua Kelas Terapi"
      ? drugs
      : drugs.filter((item) => item.therapeutic_class === selectedClass);

  return (
    <div className="space-y-6">
      {/* Panel Pencarian Katalog (Referensi Farmaplus Kemenkes) */}
      <section className="rounded-md border border-[#E2E8F0] bg-[#FFFFFF] p-6">
        <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
          <div>
            <p className="text-xs font-semibold uppercase tracking-wide text-[#0F766E]">
              Katalog Obat & Linked Open Data (Farmaplus + DBpedia + DrugBank)
            </p>
            <h2 className="mt-1 text-xl font-semibold text-[#0F172A]">
              Cari Informasi Obat, Dosis, Estimasi HET & Interaksi
            </h2>
            <p className="mt-1 text-sm text-[#475569]">
              Telusuri berdasarkan nama generik, merek dagang, zat aktif, golongan
              obat, atau indikasi medis (mendukung sinonim SKOS).
            </p>
          </div>
          <div className="flex items-center gap-2">
            <a
              href={getXmlExportUrl()}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1.5 rounded border border-[#E2E8F0] bg-[#FFFFFF] px-3 py-1.5 text-xs font-medium text-[#0F172A] hover:border-[#0F766E] hover:text-[#0F766E]"
            >
              <FileCode className="h-3.5 w-3.5" />
              Ekspor XML
            </a>
            <button
              type="button"
              onClick={() => setShowSparql((prev) => !prev)}
              className="inline-flex items-center gap-1.5 rounded border border-[#E2E8F0] bg-[#FFFFFF] px-3 py-1.5 text-xs font-medium text-[#0F172A] hover:border-[#0F766E] hover:text-[#0F766E]"
            >
              <Code2 className="h-3.5 w-3.5" />
              {showSparql ? "Tutup Inspektor SPARQL" : "Inspeksi Query SPARQL"}
            </button>
          </div>
        </div>

        <form
          onSubmit={handleSubmit}
          className="grid grid-cols-1 gap-4 md:grid-cols-5"
        >
          <div className="md:col-span-2">
            <label
              htmlFor="search-q"
              className="mb-1 block text-xs font-medium text-[#475569]"
            >
              Nama Obat / Merek Dagang / Keluhan
            </label>
            <div className="relative">
              <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-[#475569]" />
              <input
                id="search-q"
                type="text"
                value={queryText}
                onChange={(e) => setQueryText(e.target.value)}
                placeholder="Contoh: Paracetamol, Panadol, Panas Tinggi"
                className="w-full rounded border border-[#E2E8F0] bg-[#FFFFFF] py-2 pl-9 pr-3 text-sm text-[#0F172A] placeholder:text-[#94A3B8] focus:border-[#0F766E] focus:outline-none"
              />
            </div>
          </div>

          <div>
            <label
              htmlFor="search-indication"
              className="mb-1 block text-xs font-medium text-[#475569]"
            >
              Indikasi / Penyakit
            </label>
            <input
              id="search-indication"
              type="text"
              value={indicationFilter}
              onChange={(e) => setIndicationFilter(e.target.value)}
              placeholder="Contoh: Demam, GERD"
              className="w-full rounded border border-[#E2E8F0] bg-[#FFFFFF] px-3 py-2 text-sm text-[#0F172A] placeholder:text-[#94A3B8] focus:border-[#0F766E] focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="filter-category"
              className="mb-1 block text-xs font-medium text-[#475569]"
            >
              Golongan Obat
            </label>
            <select
              id="filter-category"
              value={selectedCategory}
              onChange={(e) => setSelectedCategory(e.target.value)}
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
            <label
              htmlFor="filter-class"
              className="mb-1 block text-xs font-medium text-[#475569]"
            >
              Kelas Terapi
            </label>
            <div className="relative">
              <Filter className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-[#475569]" />
              <select
                id="filter-class"
                value={selectedClass}
                onChange={(e) => setSelectedClass(e.target.value)}
                className="w-full appearance-none rounded border border-[#E2E8F0] bg-[#FFFFFF] py-2 pl-9 pr-3 text-sm text-[#0F172A] focus:border-[#0F766E] focus:outline-none"
              >
                {THERAPEUTIC_CLASSES.map((cls) => (
                  <option key={cls} value={cls}>
                    {cls}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 md:col-span-5">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-xs font-medium text-[#475569]">
                Indikasi populer:
              </span>
              {QUICK_INDICATIONS.map((ind) => (
                <button
                  key={ind}
                  type="button"
                  onClick={() => setIndicationFilter(ind)}
                  className={`rounded border px-2.5 py-1 text-xs font-medium ${
                    indicationFilter.toLowerCase() === ind.toLowerCase()
                      ? "border-[#0F766E] bg-[#0F766E] text-[#FFFFFF]"
                      : "border-[#E2E8F0] bg-[#FAFAFA] text-[#475569] hover:border-[#0F766E] hover:text-[#0F766E]"
                  }`}
                >
                  {ind}
                </button>
              ))}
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
        </form>

        {showSparql && sparqlQuery && (
          <div className="mt-4 rounded border border-[#E2E8F0] bg-[#FAFAFA] p-4">
            <div className="mb-2 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-[#475569]">
              <Database className="h-3.5 w-3.5 text-[#0F766E]" />
              Query SPARQL 1.1 Terakhir
            </div>
            <pre className="overflow-x-auto whitespace-pre-wrap font-mono text-xs text-[#0F172A]">
              {sparqlQuery}
            </pre>
          </div>
        )}
      </section>

      {/* Hasil Katalog */}
      <section className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h3 className="text-sm font-semibold text-[#0F172A]">
              Daftar Obat Terindeks
            </h3>
            <p className="text-xs text-[#475569]">
              {loading
                ? "Memuat katalog..."
                : `${filteredDrugs.length} obat ditemukan`}
            </p>
          </div>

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
              Kartu Katalog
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
              Tabel Medis
            </button>
          </div>
        </div>

        {error && (
          <div className="rounded-md border border-[#E2E8F0] bg-[#FFFFFF] px-6 py-4 text-sm text-[#B91C1C]">
            {error}
          </div>
        )}

        {viewMode === "cards" ? (
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
            {!loading && filteredDrugs.length === 0 && (
              <div className="col-span-full rounded-md border border-[#E2E8F0] bg-[#FFFFFF] px-6 py-10 text-center text-sm text-[#475569]">
                Tidak ada obat yang cocok dengan kriteria pencarian.
              </div>
            )}
            {filteredDrugs.map((drug) => (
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
                      {drug.drug_category || "Obat"}
                    </span>
                    {drug.atc_code && (
                      <span className="font-mono text-[11px] text-[#475569]">
                        ATC: {drug.atc_code}
                      </span>
                    )}
                  </div>

                  <h4 className="text-base font-semibold text-[#0F172A]">
                    {drug.name}
                  </h4>
                  <p className="mt-0.5 text-xs text-[#475569]">
                    {drug.dosage_form || "-"}
                    {drug.packaging ? ` • ${drug.packaging}` : ""}
                  </p>

                  {drug.brand_names.length > 0 && (
                    <p className="mt-2 text-xs text-[#475569]">
                      <span className="font-medium text-[#0F172A]">Merek:</span>{" "}
                      {drug.brand_names.slice(0, 3).join(", ")}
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
                    <p className="text-[11px] text-[#475569]">Estimasi HET</p>
                    <p className="text-sm font-semibold text-[#0F172A]">
                      {formatIdr(drug.het_price_idr)}
                    </p>
                  </div>
                  <span className="inline-flex items-center gap-1 text-xs font-medium text-[#0F766E]">
                    Detail Obat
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
                  <th className="px-5 py-3">Nama Generik</th>
                  <th className="px-5 py-3">Golongan & Sediaan</th>
                  <th className="px-5 py-3">Merek Dagang</th>
                  <th className="px-5 py-3">ATC / DrugBank</th>
                  <th className="px-5 py-3">Estimasi HET</th>
                  <th className="px-5 py-3 text-right">Detail</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E2E8F0]">
                {!loading && filteredDrugs.length === 0 && (
                  <tr>
                    <td
                      colSpan={6}
                      className="px-6 py-8 text-center text-sm text-[#475569]"
                    >
                      Tidak ada obat yang cocok dengan kriteria pencarian.
                    </td>
                  </tr>
                )}
                {filteredDrugs.map((drug) => (
                  <tr
                    key={drug.id}
                    onClick={() => onSelectDrug(drug.id)}
                    className="cursor-pointer bg-[#FFFFFF] hover:bg-[#FAFAFA]"
                  >
                    <td className="px-5 py-3.5">
                      <div className="font-medium text-[#0F172A]">
                        {drug.name}
                      </div>
                      <div className="text-xs text-[#475569]">
                        {drug.therapeutic_class || "-"}
                      </div>
                    </td>
                    <td className="px-5 py-3.5 text-xs text-[#475569]">
                      <div className="inline-flex items-center gap-1.5 font-medium text-[#0F172A]">
                        <span
                          className={`inline-block h-2 w-2 rounded-full ${getCategoryDotClass(
                            drug.drug_category
                          )}`}
                        />
                        {drug.drug_category || "-"}
                      </div>
                      <div>{drug.dosage_form || "-"}</div>
                    </td>
                    <td className="px-5 py-3.5 text-[#475569]">
                      {drug.brand_names.length > 0
                        ? drug.brand_names.slice(0, 3).join(", ")
                        : "-"}
                    </td>
                    <td className="px-5 py-3.5 font-mono text-xs text-[#475569]">
                      <div>{drug.atc_code || "-"}</div>
                      <div>{drug.drugbank_id || "-"}</div>
                    </td>
                    <td className="px-5 py-3.5 font-medium text-[#0F172A]">
                      {formatIdr(drug.het_price_idr)}
                    </td>
                    <td className="px-5 py-3.5 text-right">
                      <span className="inline-flex items-center gap-1 text-xs font-medium text-[#0F766E]">
                        Lihat
                        <ChevronRight className="h-3.5 w-3.5" />
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
