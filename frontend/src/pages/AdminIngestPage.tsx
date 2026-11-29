import { useCallback, useEffect, useState } from "react";
import {
  Activity,
  BarChart3,
  CheckCircle2,
  Database,
  Download,
  FileJson,
  Globe,
  HardDrive,
  KeyRound,
  LogOut,
  Pause,
  Play,
  Plus,
  RefreshCw,
  RotateCcw,
  Terminal,
  Upload,
  XCircle,
} from "lucide-react";
import {
  cancelAdminJob,
  createAdminSourceJob,
  downloadAdminReport,
  getAdminJobLogs,
  getAdminJobs,
  getAdminOverview,
  getAdminReports,
  getAdminSources,
  patchAdminWorkerConfig,
  pauseAdminWorker,
  publishAdminNow,
  resumeAdminWorker,
  retryAdminJob,
  uploadAdminPayload,
  verifyAdminToken,
  type AdminJob,
  type AdminOverviewData,
  type AdminReportsData,
  type AdminSourceItem,
  type UploadPreviewResult,
} from "../services/api";

type AdminTab = "reports" | "input" | "catalog" | "queue";

const TOKEN_STORAGE_KEY = "medifinder_admin_token";

function formatNumber(n: number | undefined): string {
  return (n ?? 0).toLocaleString("id-ID");
}

function shortTime(iso: string | undefined): string {
  if (!iso) return "-";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString("id-ID", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

function statusPillClass(status: string): string {
  switch (status) {
    case "running":
    case "publishing":
      return "border-[#1A4B36] bg-[#EDF4F0] text-[#1A4B36]";
    case "completed":
    case "success":
      return "border-[#16A34A] bg-[#F0FDF4] text-[#166534]";
    case "queued":
      return "border-[#0284C7] bg-[#F0F9FF] text-[#075985]";
    case "paused":
    case "paused_balance":
      return "border-[#D97706] bg-[#FFFBEB] text-[#92400E]";
    case "failed":
    case "cancelled":
    case "error":
      return "border-[#DC2626] bg-[#FEF2F2] text-[#991B1B]";
    default:
      return "border-[#CBD5E1] bg-[#F8FAFC] text-[#475569]";
  }
}

export function AdminIngestPage() {
  const [token, setToken] = useState<string>(
    () => sessionStorage.getItem(TOKEN_STORAGE_KEY) || ""
  );
  const [tokenInput, setTokenInput] = useState("");
  const [authError, setAuthError] = useState("");
  const [authLoading, setAuthLoading] = useState(false);

  const [tab, setTab] = useState<AdminTab>("reports");
  const [autoRefresh, setAutoRefresh] = useState(true);
  const [notice, setNotice] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

  const [overview, setOverview] = useState<AdminOverviewData | null>(null);
  const [reports, setReports] = useState<AdminReportsData | null>(null);
  const [sources, setSources] = useState<AdminSourceItem[]>([]);
  const [jobs, setJobs] = useState<AdminJob[]>([]);

  // Tab Input JSON / Sumber
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [rawJsonText, setRawJsonText] = useState("");
  const [uploadMode, setUploadMode] = useState<"auto" | "new_drugs" | "enrich">("auto");
  const [uploadLimit, setUploadLimit] = useState(200);
  const [uploadPriority, setUploadPriority] = useState(8);
  const [previewData, setPreviewData] = useState<UploadPreviewResult | null>(null);
  const [submittingUpload, setSubmittingUpload] = useState(false);

  // Input URL / OpenFDA query
  const [extUrl, setExtUrl] = useState("");
  const [extSourceType, setExtSourceType] = useState<
    "url_json" | "ddinter_interactions" | "onsides_ade" | "openfda_api_query" | "openfda_partition"
  >("url_json");
  const [extMode, setExtMode] = useState<"new_drugs" | "enrich">("new_drugs");
  const [extPart, setExtPart] = useState(1);
  const [extSearch, setExtSearch] = useState(
    "_exists_:openfda.substance_name AND _exists_:indications_and_usage"
  );
  const [extLimit, setExtLimit] = useState(100);

  // Tab Katalog Filter
  const [catFilter, setCatFilter] = useState<string>("all");

  // Tab Queue & Config
  const [selectedJobLogsId, setSelectedJobLogsId] = useState<number | null>(null);
  const [jobLogLines, setJobLogLines] = useState<string[]>([]);
  const [cfgConcurrency, setCfgConcurrency] = useState("2");
  const [cfgBatchSize, setCfgBatchSize] = useState("3");
  const [cfgDelay, setCfgDelay] = useState("1.0");
  const [cfgThreshold, setCfgThreshold] = useState("50");
  const [cfgInterval, setCfgInterval] = useState("360");
  const [cfgAutoRefill, setCfgAutoRefill] = useState(true);
  const [cfgLoaded, setCfgLoaded] = useState(false);

  const loadAll = useCallback(async () => {
    if (!token) return;
    try {
      const [ov, rep, src, jb] = await Promise.all([
        getAdminOverview(token),
        getAdminReports(token, 24),
        getAdminSources(token),
        getAdminJobs(token),
      ]);
      setOverview(ov.data);
      setReports(rep.data);
      setSources(src.data);
      setJobs(jb.data);

      if (!cfgLoaded && ov.data.worker) {
        setCfgConcurrency(ov.data.worker.concurrency || "2");
        setCfgBatchSize(ov.data.worker.batch_size || "3");
        setCfgDelay(ov.data.worker.delay_sec || "1.0");
        setCfgThreshold(ov.data.worker.auto_publish_threshold || "50");
        setCfgInterval(ov.data.worker.auto_publish_interval_minutes || "360");
        setCfgAutoRefill(ov.data.worker.auto_refill_24x7 !== "false");
        setCfgLoaded(true);
      }

      if (selectedJobLogsId) {
        const lg = await getAdminJobLogs(token, selectedJobLogsId);
        setJobLogLines(lg.data.lines);
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Gagal memuat data";
      if (msg.includes("401") || msg.toLowerCase().includes("token")) {
        sessionStorage.removeItem(TOKEN_STORAGE_KEY);
        setToken("");
        setAuthError("Sesi berakhir atau token tidak valid.");
      }
    }
  }, [token, cfgLoaded, selectedJobLogsId]);

  useEffect(() => {
    if (!token) return;
    void loadAll();
    if (!autoRefresh) return;
    const timer = window.setInterval(() => {
      void loadAll();
    }, 5000);
    return () => window.clearInterval(timer);
  }, [token, autoRefresh, loadAll]);

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    const cleaned = tokenInput.trim();
    if (!cleaned) return;
    setAuthLoading(true);
    setAuthError("");
    try {
      await verifyAdminToken(cleaned);
      sessionStorage.setItem(TOKEN_STORAGE_KEY, cleaned);
      setToken(cleaned);
      setTokenInput("");
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : "Token ditolak.");
    } finally {
      setAuthLoading(false);
    }
  };

  const handleLogout = () => {
    sessionStorage.removeItem(TOKEN_STORAGE_KEY);
    setToken("");
    setOverview(null);
  };

  const flash = (kind: "ok" | "err", text: string) => {
    setNotice({ kind, text });
    window.setTimeout(() => setNotice(null), 6000);
  };

  const handleTogglePause = async () => {
    try {
      const isPaused = overview?.worker.paused === "true";
      if (isPaused) {
        await resumeAdminWorker(token);
        flash("ok", "Worker 24/7 dilanjutkan.");
      } else {
        await pauseAdminWorker(token);
        flash("ok", "Worker 24/7 dijeda (Mode Presentasi aktif).");
      }
      await loadAll();
    } catch (err) {
      flash("err", err instanceof Error ? err.message : "Gagal mengubah status worker.");
    }
  };

  const handlePublishNow = async () => {
    try {
      const res = await publishAdminNow(token);
      flash("ok", res.message);
      await loadAll();
    } catch (err) {
      flash("err", err instanceof Error ? err.message : "Gagal menjadwalkan publish.");
    }
  };

  const handleUploadOrPreview = async (previewOnly: boolean) => {
    if (!uploadFile && !rawJsonText.trim()) {
      flash("err", "Pilih file atau tempelkan JSON obat terlebih dahulu.");
      return;
    }
    setSubmittingUpload(true);
    try {
      const fd = new FormData();
      if (uploadFile) fd.append("file", uploadFile);
      if (rawJsonText.trim()) fd.append("raw_json", rawJsonText.trim());
      fd.append("mode", uploadMode);
      fd.append("preview_only", String(previewOnly));
      fd.append("limit", String(uploadLimit));
      fd.append("priority", String(uploadPriority));

      const res = await uploadAdminPayload(token, fd);
      setPreviewData(res.preview);
      if (!previewOnly && res.data) {
        flash(
          "ok",
          `Job #${res.data.id} berhasil masuk antrean (${res.preview.estimated_count} baris, format ${res.preview.detected_format}).`
        );
        setUploadFile(null);
        setRawJsonText("");
        setTab("queue");
        await loadAll();
      } else {
        flash("ok", `Preview berhasil: format '${res.preview.detected_format}' (${res.preview.estimated_count} baris).`);
      }
    } catch (err) {
      flash("err", err instanceof Error ? err.message : "Gagal memproses input.");
    } finally {
      setSubmittingUpload(false);
    }
  };

  const handleEnqueueExternal = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const params: Record<string, unknown> = { limit: extLimit };
      let sourceRef = extUrl.trim();
      let mode = extMode;
      if (extSourceType === "openfda_partition") {
        params.part = extPart;
        params.cleanup_zip = true;
        sourceRef = String(extPart);
        mode = "new_drugs";
      } else if (extSourceType === "openfda_api_query") {
        params.search = extSearch.trim();
        sourceRef = extSearch.trim();
        mode = "new_drugs";
      } else {
        if (!sourceRef) {
          flash("err", "Masukkan URL sumber eksternal terlebih dahulu.");
          return;
        }
        params.url = sourceRef;
      }
      const res = await createAdminSourceJob(token, {
        source_type: extSourceType,
        source_ref: sourceRef,
        mode,
        priority: 7,
        params,
      });
      flash("ok", `Job #${res.data.id} (${extSourceType}) ditambahkan ke antrean.`);
      setTab("queue");
      await loadAll();
    } catch (err) {
      flash("err", err instanceof Error ? err.message : "Gagal menambahkan sumber.");
    }
  };

  const handleQueueCatalogSource = async (src: AdminSourceItem) => {
    if (!src.one_click_supported) {
      setTab("input");
      flash("ok", `Sumber '${src.name}' memakai file/URL CSV atau JSON — silakan unggah atau tempel URL di tab ini.`);
      return;
    }
    try {
      const res = await createAdminSourceJob(token, {
        source_type: src.adapter_type,
        source_ref: src.id,
        mode: src.mode,
        priority: 6,
        params: src.default_params,
      });
      flash("ok", `Job #${res.data.id} (${src.name}) berhasil masuk antrean worker 24/7.`);
      await loadAll();
    } catch (err) {
      flash("err", err instanceof Error ? err.message : "Gagal mengantrekan sumber.");
    }
  };

  const handleSaveWorkerConfig = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await patchAdminWorkerConfig(token, {
        concurrency: Number(cfgConcurrency),
        batch_size: Number(cfgBatchSize),
        delay_sec: Number(cfgDelay),
        auto_publish_threshold: Number(cfgThreshold),
        auto_publish_interval_minutes: Number(cfgInterval),
        auto_refill_24x7: cfgAutoRefill,
      });
      flash("ok", "Konfigurasi worker 24/7 diperbarui.");
      await loadAll();
    } catch (err) {
      flash("err", err instanceof Error ? err.message : "Gagal menyimpan konfigurasi.");
    }
  };

  const handleViewLogs = async (jobId: number) => {
    setSelectedJobLogsId(jobId);
    try {
      const lg = await getAdminJobLogs(token, jobId);
      setJobLogLines(lg.data.lines);
    } catch {
      setJobLogLines(["Belum ada log tersimpan untuk job ini."]);
    }
  };

  if (!token) {
    return (
      <main className="mx-auto flex w-full max-w-[460px] flex-col gap-5 px-6 py-16">
        <div className="rounded-xl border border-[#CBD5E1] bg-[#FFFFFF] p-7">
          <div className="mb-4 flex items-center gap-3">
            <div className="flex h-11 w-11 items-center justify-center rounded-lg bg-[#1A4B36] text-[#FFFFFF]">
              <KeyRound className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-xl font-bold text-[#0F172A]">
                Operasional Ekstraktor 24/7
              </h1>
              <p className="text-sm text-[#475569]">
                Dashboard Laporan & Input Sumber Data Obat MediFinder
              </p>
            </div>
          </div>

          <form onSubmit={handleLogin} className="flex flex-col gap-3">
            <label
              htmlFor="admin-token-input"
              className="text-sm font-semibold text-[#0F172A]"
            >
              Token Akses Admin (`ADMIN_DASHBOARD_TOKEN`)
            </label>
            <input
              id="admin-token-input"
              type="password"
              value={tokenInput}
              onChange={(e) => setTokenInput(e.target.value)}
              placeholder="Masukkan token admin server..."
              className="h-11 rounded-md border border-[#CBD5E1] px-3 text-sm text-[#0F172A]"
              required
            />
            {authError && (
              <p className="rounded-md border border-[#FECACA] bg-[#FEF2F2] px-3 py-2 text-sm text-[#991B1B]">
                {authError}
              </p>
            )}
            <button
              type="submit"
              disabled={authLoading || !tokenInput.trim()}
              className="h-11 rounded-md bg-[#1A4B36] px-4 text-sm font-semibold text-[#FFFFFF] hover:bg-[#123826] disabled:opacity-50"
            >
              {authLoading ? "Memverifikasi..." : "Masuk Dashboard"}
            </button>
          </form>
        </div>
      </main>
    );
  }

  const isPaused = overview?.worker.paused === "true";
  const workerState = isPaused
    ? "paused"
    : overview?.worker.worker_status || "idle";
  const cat = overview?.catalog;
  const s24 = overview?.summary_24h;
  const sys = overview?.system;

  const hourlyBars = reports?.hourly ?? [];
  const maxBar = Math.max(1, ...hourlyBars.map((b) => b.added + b.enriched));

  const filteredSources =
    catFilter === "all"
      ? sources
      : sources.filter((s) => s.category === catFilter);

  return (
    <main className="mx-auto flex w-full max-w-[1200px] flex-col gap-6 px-6 py-7">
      {/* Header Kontrol Cepat */}
      <section className="flex flex-col gap-4 rounded-xl border border-[#CBD5E1] bg-[#FFFFFF] p-5">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex flex-col gap-1">
            <div className="flex flex-wrap items-center gap-2.5">
              <h1 className="text-2xl font-bold text-[#0F172A]">
                MediFinder Ingestor 24/7 & Laporan
              </h1>
              <span
                className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-0.5 text-xs font-bold uppercase ${statusPillClass(
                  workerState
                )}`}
              >
                <Activity className="h-3.5 w-3.5" />
                {workerState}
              </span>
              {overview?.fuseki && (
                <span
                  className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-xs font-semibold ${
                    overview.fuseki.connected
                      ? "border-[#16A34A] bg-[#F0FDF4] text-[#166534]"
                      : "border-[#DC2626] bg-[#FEF2F2] text-[#991B1B]"
                  }`}
                >
                  Fuseki: {overview.fuseki.connected ? "Terhubung" : "Terputus"}
                </span>
              )}
            </div>
            <p className="text-sm text-[#475569]">
              Model AI: <strong>{overview?.llm.model || "-"}</strong> | Heartbeat:{" "}
              {shortTime(overview?.worker.worker_heartbeat_at)} | Pending Publish:{" "}
              <strong>{overview?.worker.pending_publish_changes || "0"}</strong> /{" "}
              {overview?.worker.auto_publish_threshold || "50"}
              {sys
                ? ` | Disk bebas: ${sys.disk_free_gb} GB${
                    sys.mem_total_mb
                      ? ` | RAM: ${sys.mem_used_mb}/${sys.mem_total_mb} MB`
                      : ""
                  }`
                : ""}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={handleTogglePause}
              className={`inline-flex h-10 items-center gap-2 rounded-md border px-3.5 text-sm font-semibold ${
                isPaused
                  ? "border-[#16A34A] bg-[#16A34A] text-[#FFFFFF] hover:bg-[#15803D]"
                  : "border-[#D97706] bg-[#FFFBEB] text-[#92400E] hover:bg-[#FEF3C7]"
              }`}
            >
              {isPaused ? (
                <>
                  <Play className="h-4 w-4" /> Lanjutkan 24/7
                </>
              ) : (
                <>
                  <Pause className="h-4 w-4" /> Mode Presentasi (Jeda)
                </>
              )}
            </button>

            <button
              type="button"
              onClick={handlePublishNow}
              className="inline-flex h-10 items-center gap-2 rounded-md border border-[#1A4B36] bg-[#1A4B36] px-3.5 text-sm font-semibold text-[#FFFFFF] hover:bg-[#123826]"
            >
              <Database className="h-4 w-4" />
              Publish ke Web Sekarang
            </button>

            <button
              type="button"
              onClick={() => setAutoRefresh((v) => !v)}
              className="inline-flex h-10 items-center gap-1.5 rounded-md border border-[#CBD5E1] bg-[#FFFFFF] px-3 text-sm font-medium text-[#0F172A] hover:bg-[#F8FAFC]"
            >
              <RefreshCw className={`h-4 w-4 ${autoRefresh ? "animate-spin" : ""}`} />
              {autoRefresh ? "Live 5d" : "Manual"}
            </button>

            <button
              type="button"
              onClick={handleLogout}
              aria-label="Keluar Admin"
              className="inline-flex h-10 items-center gap-1.5 rounded-md border border-[#CBD5E1] bg-[#FFFFFF] px-3 text-sm font-medium text-[#475569] hover:bg-[#FEF2F2] hover:text-[#991B1B]"
            >
              <LogOut className="h-4 w-4" />
            </button>
          </div>
        </div>

        {notice && (
          <div
            className={`flex items-center gap-2 rounded-md border px-3.5 py-2.5 text-sm font-medium ${
              notice.kind === "ok"
                ? "border-[#BBF7D0] bg-[#F0FDF4] text-[#166534]"
                : "border-[#FECACA] bg-[#FEF2F2] text-[#991B1B]"
            }`}
          >
            {notice.kind === "ok" ? (
              <CheckCircle2 className="h-4 w-4 flex-none" />
            ) : (
              <XCircle className="h-4 w-4 flex-none" />
            )}
            <span>{notice.text}</span>
          </div>
        )}

        {/* Tab Nav */}
        <div className="flex flex-wrap gap-2 border-t border-[#E2E8F0] pt-3">
          {(
            [
              ["reports", "Laporan & Analitik", BarChart3],
              ["input", "Input JSON & Sumber", Upload],
              ["catalog", `Katalog 15 Sumber (${sources.length})`, Globe],
              [
                "queue",
                `Antrean Job (${(overview?.queue_counts.queued || 0) + (overview?.queue_counts.running || 0)} aktif)`,
                Terminal,
              ],
            ] as const
          ).map(([id, label, Icon]) => (
            <button
              key={id}
              type="button"
              onClick={() => setTab(id)}
              className={`inline-flex h-10 items-center gap-2 rounded-md border px-4 text-sm font-semibold ${
                tab === id
                  ? "border-[#1A4B36] bg-[#1A4B36] text-[#FFFFFF]"
                  : "border-[#CBD5E1] bg-[#FFFFFF] text-[#0F172A] hover:bg-[#EDF4F0]"
              }`}
            >
              <Icon className="h-4 w-4" />
              {label}
            </button>
          ))}
        </div>
      </section>

      {/* TAB 1: LAPORAN & ANALITIK */}
      {tab === "reports" && (
        <div className="flex flex-col gap-6">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <div className="rounded-xl border border-[#CBD5E1] bg-[#FFFFFF] p-4">
              <div className="text-xs font-semibold uppercase tracking-wide text-[#475569]">
                Total Obat di Katalog
              </div>
              <div className="mt-1 text-3xl font-bold text-[#1A4B36]">
                {formatNumber(cat?.total_drugs)}
              </div>
              <div className="mt-1 text-xs text-[#475569]">
                IONI-ID: {formatNumber(cat?.ioni_count)} | FDA/Global:{" "}
                {formatNumber((cat?.fda_count ?? 0) + (cat?.other_count ?? 0))}
              </div>
            </div>

            <div className="rounded-xl border border-[#CBD5E1] bg-[#FFFFFF] p-4">
              <div className="text-xs font-semibold uppercase tracking-wide text-[#475569]">
                Relasi Interaksi & Efek Samping
              </div>
              <div className="mt-1 text-3xl font-bold text-[#0F172A]">
                {formatNumber(cat?.total_interactions)}{" "}
                <span className="text-base font-medium text-[#475569]">
                  interaksi
                </span>
              </div>
              <div className="mt-1 text-xs text-[#475569]">
                Efek samping: {formatNumber(cat?.total_side_effects)} | Bahan
                aktif: {formatNumber(cat?.total_ingredients)}
              </div>
            </div>

            <div className="rounded-xl border border-[#CBD5E1] bg-[#FFFFFF] p-4">
              <div className="text-xs font-semibold uppercase tracking-wide text-[#475569]">
                Aktivitas 24 Jam Terakhir
              </div>
              <div className="mt-1 text-3xl font-bold text-[#F2784B]">
                +{formatNumber((s24?.added_24h ?? 0) + (s24?.enriched_24h ?? 0))}
              </div>
              <div className="mt-1 text-xs text-[#475569]">
                Baru: {formatNumber(s24?.added_24h)} | Diperkaya:{" "}
                {formatNumber(s24?.enriched_24h)} | Error:{" "}
                {formatNumber(s24?.errors_24h)}
              </div>
            </div>

            <div className="rounded-xl border border-[#CBD5E1] bg-[#FFFFFF] p-4">
              <div className="text-xs font-semibold uppercase tracking-wide text-[#475569]">
                Cakupan Kelengkapan Data
              </div>
              <div className="mt-2 flex flex-col gap-1.5 text-xs">
                <div className="flex justify-between">
                  <span>WHO ATC</span>
                  <strong>{cat?.pct_atc ?? 0}%</strong>
                </div>
                <div className="flex justify-between">
                  <span>DrugBank ID</span>
                  <strong>{cat?.pct_drugbank ?? 0}%</strong>
                </div>
                <div className="flex justify-between">
                  <span>FAERS Safety</span>
                  <strong>{cat?.pct_faers ?? 0}%</strong>
                </div>
              </div>
            </div>
          </div>

          {/* Grafik Per Jam + Tombol Export */}
          <section className="rounded-xl border border-[#CBD5E1] bg-[#FFFFFF] p-5">
            <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="text-lg font-bold text-[#0F172A]">
                  Grafik Ekstraksi & Pengayaan per Jam (24 Jam Terakhir)
                </h2>
                <p className="text-xs text-[#475569]">
                  Hijau: Obat Baru | Oranye: Pengayaan Relasi/Efek Samping/ATC
                </p>
              </div>
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() => void downloadAdminReport(token, "csv")}
                  className="inline-flex h-9 items-center gap-1.5 rounded-md border border-[#CBD5E1] bg-[#FFFFFF] px-3 text-xs font-semibold text-[#0F172A] hover:bg-[#EDF4F0]"
                >
                  <Download className="h-3.5 w-3.5" /> Export CSV
                </button>
                <button
                  type="button"
                  onClick={() => void downloadAdminReport(token, "json")}
                  className="inline-flex h-9 items-center gap-1.5 rounded-md border border-[#CBD5E1] bg-[#FFFFFF] px-3 text-xs font-semibold text-[#0F172A] hover:bg-[#EDF4F0]"
                >
                  <Download className="h-3.5 w-3.5" /> Export JSON
                </button>
              </div>
            </div>

            <div className="overflow-x-auto">
              <div className="flex h-40 min-w-[640px] items-end gap-1.5 border-b border-[#E2E8F0] pb-2">
                {hourlyBars.map((b) => {
                  const total = b.added + b.enriched;
                  const hAdded = Math.round((b.added / maxBar) * 120);
                  const hEnrich = Math.round((b.enriched / maxBar) * 120);
                  return (
                    <div
                      key={b.hour_iso}
                      title={`${b.hour} -> +${b.added} baru, +${b.enriched} diperkaya`}
                      className="flex flex-1 flex-col items-center justify-end gap-0.5"
                    >
                      {total > 0 && (
                        <span className="text-[10px] font-semibold text-[#475569]">
                          {total}
                        </span>
                      )}
                      <div className="flex w-full max-w-[20px] flex-col justify-end overflow-hidden rounded-t">
                        {hEnrich > 0 && (
                          <div
                            style={{ height: `${hEnrich}px` }}
                            className="w-full bg-[#F2784B]"
                          />
                        )}
                        {hAdded > 0 && (
                          <div
                            style={{ height: `${hAdded}px` }}
                            className="w-full bg-[#1A4B36]"
                          />
                        )}
                        {total === 0 && (
                          <div className="h-[2px] w-full bg-[#E2E8F0]" />
                        )}
                      </div>
                      <span className="text-[10px] text-[#64748B]">
                        {b.hour.slice(0, 2)}
                      </span>
                    </div>
                  );
                })}
              </div>
            </div>
          </section>

          {/* Grid Breakdown & Publish History */}
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <section className="rounded-xl border border-[#CBD5E1] bg-[#FFFFFF] p-5">
              <h2 className="mb-3 text-base font-bold text-[#0F172A]">
                Breakdown per Sumber Data
              </h2>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-sm">
                  <thead>
                    <tr className="border-b border-[#E2E8F0] text-xs text-[#475569]">
                      <th className="py-2 pr-2">Sumber</th>
                      <th className="py-2 pr-2">Baru</th>
                      <th className="py-2 pr-2">Diperkaya</th>
                      <th className="py-2 pr-2">Error</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(reports?.by_source ?? []).length === 0 ? (
                      <tr>
                        <td colSpan={4} className="py-4 text-center text-xs text-[#64748B]">
                          Belum ada aktivitas ekstraksi tercatat.
                        </td>
                      </tr>
                    ) : (
                      (reports?.by_source ?? []).map((row) => (
                        <tr key={row.source_type} className="border-b border-[#F1F5F9]">
                          <td className="py-2 pr-2 font-medium">{row.source_type}</td>
                          <td className="py-2 pr-2 text-[#166534]">+{row.added}</td>
                          <td className="py-2 pr-2 text-[#075985]">+{row.enriched}</td>
                          <td className="py-2 pr-2 text-[#991B1B]">{row.errors}</td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            </section>

            <section className="rounded-xl border border-[#CBD5E1] bg-[#FFFFFF] p-5">
              <h2 className="mb-3 text-base font-bold text-[#0F172A]">
                Riwayat Auto-Publish ke Knowledge Graph (Fuseki)
              </h2>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-sm">
                  <thead>
                    <tr className="border-b border-[#E2E8F0] text-xs text-[#475569]">
                      <th className="py-2 pr-2">Waktu</th>
                      <th className="py-2 pr-2">Trigger</th>
                      <th className="py-2 pr-2">Obat</th>
                      <th className="py-2 pr-2">Durasi</th>
                      <th className="py-2">Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(reports?.publish_runs ?? []).length === 0 ? (
                      <tr>
                        <td colSpan={5} className="py-4 text-center text-xs text-[#64748B]">
                          Belum ada riwayat publish oleh daemon.
                        </td>
                      </tr>
                    ) : (
                      (reports?.publish_runs ?? []).map((pr) => (
                        <tr key={pr.id} className="border-b border-[#F1F5F9]">
                          <td className="py-2 pr-2 text-xs">{shortTime(pr.created_at)}</td>
                          <td className="py-2 pr-2 text-xs font-medium">{pr.triggered_by}</td>
                          <td className="py-2 pr-2 text-xs">
                            {pr.drugs_before} → <strong>{pr.drugs_after}</strong>
                          </td>
                          <td className="py-2 pr-2 text-xs">{pr.duration_sec}s</td>
                          <td className="py-2">
                            <span
                              className={`rounded border px-2 py-0.5 text-[11px] font-semibold ${statusPillClass(
                                pr.status
                              )}`}
                            >
                              {pr.status}
                            </span>
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            </section>
          </div>

          {/* Audit Event Obat Terbaru */}
          <section className="rounded-xl border border-[#CBD5E1] bg-[#FFFFFF] p-5">
            <h2 className="mb-3 text-base font-bold text-[#0F172A]">
              50 Obat Terbaru Diproses Worker
            </h2>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead>
                  <tr className="border-b border-[#E2E8F0] text-xs text-[#475569]">
                    <th className="py-2 pr-2">Waktu</th>
                    <th className="py-2 pr-2">Obat</th>
                    <th className="py-2 pr-2">Sumber</th>
                    <th className="py-2 pr-2">Aksi</th>
                    <th className="py-2 pr-2">Model / Engine</th>
                    <th className="py-2">Keterangan</th>
                  </tr>
                </thead>
                <tbody>
                  {(reports?.recent_events ?? []).length === 0 ? (
                    <tr>
                      <td colSpan={6} className="py-4 text-center text-xs text-[#64748B]">
                        Belum ada log obat diproses.
                      </td>
                    </tr>
                  ) : (
                    (reports?.recent_events ?? []).map((ev) => (
                      <tr key={ev.id} className="border-b border-[#F1F5F9]">
                        <td className="py-2 pr-2 text-xs text-[#64748B]">
                          {shortTime(ev.created_at)}
                        </td>
                        <td className="py-2 pr-2 font-semibold text-[#0F172A]">
                          {ev.generic_name}
                        </td>
                        <td className="py-2 pr-2 text-xs">{ev.source_type}</td>
                        <td className="py-2 pr-2">
                          <span
                            className={`rounded border px-2 py-0.5 text-[11px] font-semibold ${
                              ev.action === "added"
                                ? "border-[#16A34A] bg-[#F0FDF4] text-[#166534]"
                                : ev.action === "enriched"
                                ? "border-[#0284C7] bg-[#F0F9FF] text-[#075985]"
                                : "border-[#DC2626] bg-[#FEF2F2] text-[#991B1B]"
                            }`}
                          >
                            {ev.action}
                          </span>
                        </td>
                        <td className="py-2 pr-2 text-xs">{ev.model_used || "-"}</td>
                        <td className="py-2 text-xs text-[#475569]">
                          {ev.detail ||
                            `+${ev.new_interactions} inter, +${ev.new_side_effects} efek`}
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </section>
        </div>
      )}

      {/* TAB 2: INPUT JSON & SUMBER EKSTERNAL */}
      {tab === "input" && (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          <section className="flex flex-col gap-4 rounded-xl border border-[#CBD5E1] bg-[#FFFFFF] p-5">
            <div className="flex items-center gap-2">
              <FileJson className="h-5 w-5 text-[#1A4B36]" />
              <h2 className="text-lg font-bold text-[#0F172A]">
                Upload File atau Paste JSON Obat
              </h2>
            </div>
            <p className="text-sm text-[#475569]">
              Mendukung <code>.json</code>, <code>.jsonl</code>,{" "}
              <code>.json.zip</code>, dan <code>.csv</code> (OpenFDA, DDInter,
              OnSIDES, skema MediFinder, atau JSON obat bebas yang akan
              dinormalisasi otomatis oleh API AI).
            </p>

            <div className="flex flex-col gap-1.5">
              <label className="text-xs font-semibold text-[#0F172A]">
                1. Pilih File (maks 100 MB)
              </label>
              <input
                type="file"
                accept=".json,.jsonl,.zip,.csv,.tsv,.gz"
                onChange={(e) => setUploadFile(e.target.files?.[0] ?? null)}
                className="rounded-md border border-[#CBD5E1] p-2 text-sm"
              />
            </div>

            <div className="flex flex-col gap-1.5">
              <label className="text-xs font-semibold text-[#0F172A]">
                2. Atau Paste JSON / JSONL Langsung
              </label>
              <textarea
                rows={7}
                value={rawJsonText}
                onChange={(e) => setRawJsonText(e.target.value)}
                placeholder='[{"name": "Cefixime", "indications": ["Infeksi saluran kemih"], "dosage": "200-400 mg/hari"}]'
                className="rounded-md border border-[#CBD5E1] p-3 font-mono text-xs text-[#0F172A]"
              />
            </div>

            <div className="grid grid-cols-3 gap-3">
              <div>
                <label className="text-xs font-semibold text-[#475569]">
                  Mode
                </label>
                <select
                  value={uploadMode}
                  onChange={(e) =>
                    setUploadMode(e.target.value as "auto" | "new_drugs" | "enrich")
                  }
                  className="mt-1 h-10 w-full rounded-md border border-[#CBD5E1] px-2 text-sm"
                >
                  <option value="auto">Deteksi Otomatis</option>
                  <option value="new_drugs">Tambah Obat Baru</option>
                  <option value="enrich">Perkaya Relasi/Efek</option>
                </select>
              </div>
              <div>
                <label className="text-xs font-semibold text-[#475569]">
                  Batas Baris (0=Semua)
                </label>
                <input
                  type="number"
                  min={0}
                  value={uploadLimit}
                  onChange={(e) => setUploadLimit(Number(e.target.value))}
                  className="mt-1 h-10 w-full rounded-md border border-[#CBD5E1] px-2.5 text-sm"
                />
              </div>
              <div>
                <label className="text-xs font-semibold text-[#475569]">
                  Prioritas (1-10)
                </label>
                <input
                  type="number"
                  min={1}
                  max={10}
                  value={uploadPriority}
                  onChange={(e) => setUploadPriority(Number(e.target.value))}
                  className="mt-1 h-10 w-full rounded-md border border-[#CBD5E1] px-2.5 text-sm"
                />
              </div>
            </div>

            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                disabled={submittingUpload}
                onClick={() => void handleUploadOrPreview(true)}
                className="inline-flex h-10 items-center gap-2 rounded-md border border-[#1A4B36] bg-[#FFFFFF] px-4 text-sm font-semibold text-[#1A4B36] hover:bg-[#EDF4F0]"
              >
                Preview & Deteksi Skema
              </button>
              <button
                type="button"
                disabled={submittingUpload}
                onClick={() => void handleUploadOrPreview(false)}
                className="inline-flex h-10 items-center gap-2 rounded-md bg-[#1A4B36] px-4 text-sm font-semibold text-[#FFFFFF] hover:bg-[#123826] disabled:opacity-50"
              >
                <Plus className="h-4 w-4" />
                {submittingUpload ? "Mengunggah..." : "Antrekan ke Worker 24/7"}
              </button>
            </div>

            {previewData && (
              <div className="rounded-lg border border-[#CBD5E1] bg-[#F8FAFC] p-3.5 text-xs">
                <div className="font-bold text-[#1A4B36]">
                  Format: {previewData.detected_format} | Mode:{" "}
                  {previewData.recommended_mode} | Estimasi:{" "}
                  {previewData.estimated_count} baris | Pakai LLM:{" "}
                  {previewData.requires_llm ? "Ya" : "Tidak (Langsung)"}
                </div>
                <p className="mt-1 text-[#475569]">{previewData.notes}</p>
                {previewData.sample_records.length > 0 && (
                  <pre className="mt-2 max-h-40 overflow-auto rounded bg-[#0F172A] p-2 text-[11px] text-[#E2E8F0]">
                    {JSON.stringify(previewData.sample_records[0], null, 2)}
                  </pre>
                )}
              </div>
            )}
          </section>

          <section className="flex flex-col gap-4 rounded-xl border border-[#CBD5E1] bg-[#FFFFFF] p-5">
            <div className="flex items-center gap-2">
              <Globe className="h-5 w-5 text-[#F2784B]" />
              <h2 className="text-lg font-bold text-[#0F172A]">
                Input URL Eksternal / Query OpenFDA
              </h2>
            </div>
            <p className="text-sm text-[#475569]">
              Tarik langsung dataset dari URL publik (<code>.json</code>,{" "}
              <code>.csv</code>, <code>.json.zip</code>), partisi bulk OpenFDA
              1–14, atau query OpenFDA Live REST API.
            </p>

            <form onSubmit={handleEnqueueExternal} className="flex flex-col gap-3">
              <div>
                <label className="text-xs font-semibold text-[#0F172A]">
                  Jenis Sumber
                </label>
                <select
                  value={extSourceType}
                  onChange={(e) =>
                    setExtSourceType(
                      e.target.value as
                        | "url_json"
                        | "ddinter_interactions"
                        | "onsides_ade"
                        | "openfda_api_query"
                        | "openfda_partition"
                    )
                  }
                  className="mt-1 h-10 w-full rounded-md border border-[#CBD5E1] px-2.5 text-sm"
                >
                  <option value="url_json">URL File JSON / JSONL / ZIP</option>
                  <option value="ddinter_interactions">
                    URL CSV Interaksi (DDInter)
                  </option>
                  <option value="onsides_ade">
                    URL CSV Efek Samping (OnSIDES / SIDER)
                  </option>
                  <option value="openfda_api_query">
                    Query Live OpenFDA Label API
                  </option>
                  <option value="openfda_partition">
                    Partisi Resmi OpenFDA Bulk (1-14)
                  </option>
                </select>
              </div>

              {extSourceType === "openfda_partition" ? (
                <div>
                  <label className="text-xs font-semibold text-[#0F172A]">
                    Nomor Partisi OpenFDA (1 - 14)
                  </label>
                  <input
                    type="number"
                    min={1}
                    max={14}
                    value={extPart}
                    onChange={(e) => setExtPart(Number(e.target.value))}
                    className="mt-1 h-10 w-full rounded-md border border-[#CBD5E1] px-3 text-sm"
                  />
                </div>
              ) : extSourceType === "openfda_api_query" ? (
                <div>
                  <label className="text-xs font-semibold text-[#0F172A]">
                    Parameter Search OpenFDA
                  </label>
                  <input
                    type="text"
                    value={extSearch}
                    onChange={(e) => setExtSearch(e.target.value)}
                    className="mt-1 h-10 w-full rounded-md border border-[#CBD5E1] px-3 font-mono text-xs"
                  />
                </div>
              ) : (
                <div>
                  <label className="text-xs font-semibold text-[#0F172A]">
                    URL Sumber Data (HTTPS)
                  </label>
                  <input
                    type="url"
                    value={extUrl}
                    onChange={(e) => setExtUrl(e.target.value)}
                    placeholder="https://..."
                    className="mt-1 h-10 w-full rounded-md border border-[#CBD5E1] px-3 text-sm"
                  />
                </div>
              )}

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="text-xs font-semibold text-[#475569]">
                    Mode
                  </label>
                  <select
                    value={extMode}
                    onChange={(e) =>
                      setExtMode(e.target.value as "new_drugs" | "enrich")
                    }
                    className="mt-1 h-10 w-full rounded-md border border-[#CBD5E1] px-2 text-sm"
                  >
                    <option value="new_drugs">Tambah Obat Baru</option>
                    <option value="enrich">Perkaya Relasi/Efek</option>
                  </select>
                </div>
                <div>
                  <label className="text-xs font-semibold text-[#475569]">
                    Limit Kandidat
                  </label>
                  <input
                    type="number"
                    min={1}
                    max={2000}
                    value={extLimit}
                    onChange={(e) => setExtLimit(Number(e.target.value))}
                    className="mt-1 h-10 w-full rounded-md border border-[#CBD5E1] px-3 text-sm"
                  />
                </div>
              </div>

              <button
                type="submit"
                className="mt-1 inline-flex h-10 items-center justify-center gap-2 rounded-md bg-[#F2784B] px-4 text-sm font-semibold text-[#FFFFFF] hover:bg-[#E06538]"
              >
                <Plus className="h-4 w-4" />
                Tambahkan Sumber ke Antrean
              </button>
            </form>
          </section>
        </div>
      )}

      {/* TAB 3: KATALOG 15 SUMBER OBAT */}
      {tab === "catalog" && (
        <section className="flex flex-col gap-4">
          <div className="flex flex-wrap gap-2">
            {(
              [
                ["all", "Semua Sumber"],
                ["new_drugs", "Penambah Obat Baru"],
                ["active_ingredients", "Bahan Aktif & ATC"],
                ["interactions", "Relasi Interaksi & Target"],
                ["side_effects", "Efek Samping & FAERS"],
              ] as const
            ).map(([k, lbl]) => (
              <button
                key={k}
                type="button"
                onClick={() => setCatFilter(k)}
                className={`rounded-full border px-3.5 py-1.5 text-xs font-semibold ${
                  catFilter === k
                    ? "border-[#1A4B36] bg-[#1A4B36] text-[#FFFFFF]"
                    : "border-[#CBD5E1] bg-[#FFFFFF] text-[#475569] hover:bg-[#EDF4F0]"
                }`}
              >
                {lbl}
              </button>
            ))}
          </div>

          <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
            {filteredSources.map((src) => (
              <div
                key={src.id}
                className="flex flex-col justify-between gap-3 rounded-xl border border-[#CBD5E1] bg-[#FFFFFF] p-4"
              >
                <div className="flex flex-col gap-2">
                  <div className="flex items-start justify-between gap-2">
                    <h3 className="text-base font-bold text-[#0F172A]">
                      {src.name}
                    </h3>
                    <span className="rounded bg-[#EDF4F0] px-2 py-0.5 text-[11px] font-semibold text-[#1A4B36]">
                      {src.format}
                    </span>
                  </div>
                  <p className="text-xs leading-relaxed text-[#475569]">
                    {src.description_id}
                  </p>
                  <div className="flex flex-wrap gap-1">
                    {src.fields_enriched.slice(0, 4).map((f) => (
                      <span
                        key={f}
                        className="rounded border border-[#E2E8F0] bg-[#F8FAFC] px-1.5 py-0.5 text-[10px] font-medium text-[#475569]"
                      >
                        {f}
                      </span>
                    ))}
                  </div>
                </div>

                <div className="flex items-center justify-between border-t border-[#F1F5F9] pt-3">
                  <div className="text-[11px] text-[#64748B]">
                    +{src.stats.added} baru | +{src.stats.enriched} kaya
                  </div>
                  <button
                    type="button"
                    onClick={() => void handleQueueCatalogSource(src)}
                    className="inline-flex h-8 items-center gap-1 rounded-md bg-[#1A4B36] px-3 text-xs font-semibold text-[#FFFFFF] hover:bg-[#123826]"
                  >
                    <Plus className="h-3.5 w-3.5" />
                    {src.one_click_supported ? "Antrekan" : "Input"}
                  </button>
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* TAB 4: ANTREAN JOB, KONFIGURASI & LIVE LOG */}
      {tab === "queue" && (
        <div className="flex flex-col gap-6">
          <section className="rounded-xl border border-[#CBD5E1] bg-[#FFFFFF] p-5">
            <div className="mb-3 flex items-center gap-2">
              <HardDrive className="h-5 w-5 text-[#1A4B36]" />
              <h2 className="text-base font-bold text-[#0F172A]">
                Pengaturan Worker 24/7 & Auto-Publish
              </h2>
            </div>

            <form
              onSubmit={handleSaveWorkerConfig}
              className="grid grid-cols-2 gap-3 md:grid-cols-6"
            >
              <div>
                <label className="text-xs font-semibold text-[#475569]">
                  Concurrency
                </label>
                <input
                  type="number"
                  min={1}
                  max={8}
                  value={cfgConcurrency}
                  onChange={(e) => setCfgConcurrency(e.target.value)}
                  className="mt-1 h-9 w-full rounded border border-[#CBD5E1] px-2.5 text-sm"
                />
              </div>
              <div>
                <label className="text-xs font-semibold text-[#475569]">
                  Batch Size
                </label>
                <input
                  type="number"
                  min={1}
                  max={10}
                  value={cfgBatchSize}
                  onChange={(e) => setCfgBatchSize(e.target.value)}
                  className="mt-1 h-9 w-full rounded border border-[#CBD5E1] px-2.5 text-sm"
                />
              </div>
              <div>
                <label className="text-xs font-semibold text-[#475569]">
                  Delay (dtk)
                </label>
                <input
                  type="number"
                  step="0.1"
                  min={0}
                  max={30}
                  value={cfgDelay}
                  onChange={(e) => setCfgDelay(e.target.value)}
                  className="mt-1 h-9 w-full rounded border border-[#CBD5E1] px-2.5 text-sm"
                />
              </div>
              <div>
                <label className="text-xs font-semibold text-[#475569]">
                  Auto-Publish (Obat)
                </label>
                <input
                  type="number"
                  min={1}
                  max={2000}
                  value={cfgThreshold}
                  onChange={(e) => setCfgThreshold(e.target.value)}
                  className="mt-1 h-9 w-full rounded border border-[#CBD5E1] px-2.5 text-sm"
                />
              </div>
              <div>
                <label className="text-xs font-semibold text-[#475569]">
                  Interval (Menit)
                </label>
                <input
                  type="number"
                  min={10}
                  max={10080}
                  value={cfgInterval}
                  onChange={(e) => setCfgInterval(e.target.value)}
                  className="mt-1 h-9 w-full rounded border border-[#CBD5E1] px-2.5 text-sm"
                />
              </div>
              <div className="flex flex-col justify-end gap-1.5">
                <label className="inline-flex items-center gap-2 text-xs font-semibold text-[#0F172A]">
                  <input
                    type="checkbox"
                    checked={cfgAutoRefill}
                    onChange={(e) => setCfgAutoRefill(e.target.checked)}
                  />
                  Auto-Refill 24/7
                </label>
                <button
                  type="submit"
                  className="h-9 rounded bg-[#1A4B36] px-3 text-xs font-semibold text-[#FFFFFF] hover:bg-[#123826]"
                >
                  Simpan Pengaturan
                </button>
              </div>
            </form>
          </section>

          <section className="rounded-xl border border-[#CBD5E1] bg-[#FFFFFF] p-5">
            <h2 className="mb-3 text-base font-bold text-[#0F172A]">
              Daftar Antrean Job
            </h2>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead>
                  <tr className="border-b border-[#E2E8F0] text-xs text-[#475569]">
                    <th className="py-2 pr-2">ID</th>
                    <th className="py-2 pr-2">Sumber</th>
                    <th className="py-2 pr-2">Mode</th>
                    <th className="py-2 pr-2">Status</th>
                    <th className="py-2 pr-2">Progres</th>
                    <th className="py-2 pr-2">Hasil</th>
                    <th className="py-2">Aksi</th>
                  </tr>
                </thead>
                <tbody>
                  {jobs.length === 0 ? (
                    <tr>
                      <td colSpan={7} className="py-5 text-center text-xs text-[#64748B]">
                        Antrean masih kosong.
                      </td>
                    </tr>
                  ) : (
                    jobs.map((j) => (
                      <tr key={j.id} className="border-b border-[#F1F5F9]">
                        <td className="py-2 pr-2 font-mono text-xs">#{j.id}</td>
                        <td className="py-2 pr-2">
                          <div className="font-semibold text-[#0F172A]">
                            {j.source_type}
                          </div>
                          {j.last_error && (
                            <div className="text-[11px] text-[#991B1B]">
                              {j.last_error.slice(0, 90)}
                            </div>
                          )}
                        </td>
                        <td className="py-2 pr-2 text-xs">{j.mode}</td>
                        <td className="py-2 pr-2">
                          <span
                            className={`rounded border px-2 py-0.5 text-[11px] font-semibold ${statusPillClass(
                              j.status
                            )}`}
                          >
                            {j.status}
                          </span>
                        </td>
                        <td className="py-2 pr-2 text-xs">
                          {j.processed_count} / {j.total_candidates || "?"}
                        </td>
                        <td className="py-2 pr-2 text-xs">
                          +{j.added_count} baru, +{j.enriched_count} kaya
                        </td>
                        <td className="py-2">
                          <div className="flex flex-wrap gap-1.5">
                            <button
                              type="button"
                              onClick={() => void handleViewLogs(j.id)}
                              className="rounded border border-[#CBD5E1] px-2 py-1 text-xs font-medium hover:bg-[#F8FAFC]"
                            >
                              Log
                            </button>
                            {(j.status === "failed" ||
                              j.status === "paused" ||
                              j.status === "cancelled") && (
                              <button
                                type="button"
                                onClick={() =>
                                  void retryAdminJob(token, j.id).then(loadAll)
                                }
                                className="inline-flex items-center gap-1 rounded border border-[#0284C7] px-2 py-1 text-xs font-medium text-[#075985] hover:bg-[#F0F9FF]"
                              >
                                <RotateCcw className="h-3 w-3" /> Ulangi
                              </button>
                            )}
                            {(j.status === "queued" || j.status === "running") && (
                              <button
                                type="button"
                                onClick={() =>
                                  void cancelAdminJob(token, j.id).then(loadAll)
                                }
                                className="rounded border border-[#DC2626] px-2 py-1 text-xs font-medium text-[#991B1B] hover:bg-[#FEF2F2]"
                              >
                                Batal
                              </button>
                            )}
                          </div>
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </section>

          {selectedJobLogsId && (
            <section className="rounded-xl border border-[#CBD5E1] bg-[#0F172A] p-4 text-[#E2E8F0]">
              <div className="mb-2 flex items-center justify-between text-xs">
                <strong>Live Log Job #{selectedJobLogsId}</strong>
                <button
                  type="button"
                  onClick={() => setSelectedJobLogsId(null)}
                  className="rounded border border-[#334155] px-2 py-0.5 text-[#CBD5E1]"
                >
                  Tutup
                </button>
              </div>
              <pre className="max-h-72 overflow-auto font-mono text-xs leading-relaxed">
                {jobLogLines.length
                  ? jobLogLines.join("\n")
                  : "Belum ada output log."}
              </pre>
            </section>
          )}
        </div>
      )}
    </main>
  );
}
