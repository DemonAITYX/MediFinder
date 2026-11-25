import { useEffect, useState } from "react";
import {
  ChevronRight,
  Code2,
  Database,
  FileCode,
  Filter,
  Search,
} from "lucide-react";
import { getXmlExportUrl, searchDrugs } from "../services/api";
import type { DrugSearchItem } from "../types/drug";

interface SearchPageProps {
  initialIndication?: string;
  onSelectDrug: (drugId: string) => void;
}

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

export function SearchPage({
  initialIndication = "",
  onSelectDrug,
}: SearchPageProps) {
  const [queryText, setQueryText] = useState("");
  const [indicationFilter, setIndicationFilter] = useState(initialIndication);
  const [activeIngredientFilter, setActiveIngredientFilter] = useState("");
  const [selectedClass, setSelectedClass] = useState("Semua Kelas Terapi");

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
    activeIngredient: string
  ) => {
    setLoading(true);
    setError(null);
    try {
      const result = await searchDrugs({
        q,
        indication,
        activeIngredient,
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
    void fetchCatalog(queryText, indicationFilter, activeIngredientFilter);
  }, [indicationFilter]);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    void fetchCatalog(queryText, indicationFilter, activeIngredientFilter);
  };

  const handleReset = () => {
    setQueryText("");
    setIndicationFilter("");
    setActiveIngredientFilter("");
    setSelectedClass("Semua Kelas Terapi");
    void fetchCatalog("", "", "");
  };

  const filteredDrugs =
    selectedClass === "Semua Kelas Terapi"
      ? drugs
      : drugs.filter((item) => item.therapeutic_class === selectedClass);

  return (
    <div className="space-y-6">
      <section className="rounded-md border border-[#E2E8F0] bg-[#FFFFFF] p-6">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-lg font-semibold text-[#0F172A]">
              Pencarian Katalog Klinis Obat
            </h2>
            <p className="text-sm text-[#475569]">
              Cari berdasarkan nama generik, merek dagang, zat aktif, atau
              indikasi penyakit (termasuk sinonim SKOS).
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
          className="grid grid-cols-1 gap-4 md:grid-cols-4"
        >
          <div>
            <label
              htmlFor="search-q"
              className="mb-1 block text-xs font-medium text-[#475569]"
            >
              Nama Generik / Merek Dagang
            </label>
            <div className="relative">
              <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-[#475569]" />
              <input
                id="search-q"
                type="text"
                value={queryText}
                onChange={(e) => setQueryText(e.target.value)}
                placeholder="Contoh: Paracetamol, Panadol"
                className="w-full rounded border border-[#E2E8F0] bg-[#FFFFFF] py-2 pl-9 pr-3 text-sm text-[#0F172A] placeholder:text-[#94A3B8] focus:border-[#0F766E] focus:outline-none"
              />
            </div>
          </div>

          <div>
            <label
              htmlFor="search-indication"
              className="mb-1 block text-xs font-medium text-[#475569]"
            >
              Indikasi / Penyakit (SKOS)
            </label>
            <input
              id="search-indication"
              type="text"
              value={indicationFilter}
              onChange={(e) => setIndicationFilter(e.target.value)}
              placeholder="Contoh: Demam, Panas Tinggi"
              className="w-full rounded border border-[#E2E8F0] bg-[#FFFFFF] px-3 py-2 text-sm text-[#0F172A] placeholder:text-[#94A3B8] focus:border-[#0F766E] focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="search-ingredient"
              className="mb-1 block text-xs font-medium text-[#475569]"
            >
              Zat Aktif
            </label>
            <input
              id="search-ingredient"
              type="text"
              value={activeIngredientFilter}
              onChange={(e) => setActiveIngredientFilter(e.target.value)}
              placeholder="Contoh: Amoxicillin"
              className="w-full rounded border border-[#E2E8F0] bg-[#FFFFFF] px-3 py-2 text-sm text-[#0F172A] placeholder:text-[#94A3B8] focus:border-[#0F766E] focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="filter-class"
              className="mb-1 block text-xs font-medium text-[#475569]"
            >
              Filter Kelas Terapi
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

          <div className="flex items-center gap-2 md:col-span-4">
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
              Reset Filter
            </button>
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

      <section className="rounded-md border border-[#E2E8F0] bg-[#FFFFFF]">
        <div className="flex items-center justify-between border-b border-[#E2E8F0] px-6 py-4">
          <h3 className="text-sm font-semibold text-[#0F172A]">
            Daftar Obat Terindeks
          </h3>
          <span className="text-xs font-medium text-[#475569]">
            {loading ? "Memuat..." : `${filteredDrugs.length} entitas ditemukan`}
          </span>
        </div>

        {error && (
          <div className="border-b border-[#E2E8F0] bg-[#FAFAFA] px-6 py-4 text-sm text-[#B91C1C]">
            {error}
          </div>
        )}

        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-left text-sm">
            <thead>
              <tr className="border-b border-[#E2E8F0] bg-[#FAFAFA] text-xs font-semibold uppercase tracking-wide text-[#475569]">
                <th className="px-6 py-3">Nama Generik</th>
                <th className="px-6 py-3">Merek Dagang</th>
                <th className="px-6 py-3">Zat Aktif</th>
                <th className="px-6 py-3">Kelas Terapi</th>
                <th className="px-6 py-3">Indikasi Utama</th>
                <th className="px-6 py-3 text-right">Detail</th>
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
                  <td className="px-6 py-3.5 font-medium text-[#0F172A]">
                    {drug.name}
                  </td>
                  <td className="px-6 py-3.5 text-[#475569]">
                    {drug.brand_names.length > 0
                      ? drug.brand_names.slice(0, 3).join(", ")
                      : "-"}
                  </td>
                  <td className="px-6 py-3.5 text-[#475569]">
                    {drug.active_ingredients.length > 0
                      ? drug.active_ingredients.join(", ")
                      : "-"}
                  </td>
                  <td className="px-6 py-3.5 text-[#475569]">
                    {drug.therapeutic_class || "-"}
                  </td>
                  <td className="px-6 py-3.5 text-[#475569]">
                    {drug.indications.length > 0
                      ? drug.indications.slice(0, 3).join(", ")
                      : "-"}
                  </td>
                  <td className="px-6 py-3.5 text-right">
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
      </section>
    </div>
  );
}
