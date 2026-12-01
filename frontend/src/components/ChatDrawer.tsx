import { useEffect, useRef, useState } from "react";
import { AlertTriangle, MessageSquare, Send, X } from "lucide-react";
import { sendChatMessage } from "../services/api";
import type { ReferencedDrug } from "../types/drug";

interface ChatDrawerProps {
  isOpen: boolean;
  onToggle: () => void;
  onSelectDrug: (drugId: string) => void;
}

interface ChatMessageItem {
  id: string;
  role: "user" | "assistant";
  content: string;
  referencedDrugs?: ReferencedDrug[];
  recommendedDrugs?: ReferencedDrug[];
  avoidedDrugs?: ReferencedDrug[];
  showNote?: boolean;
  isError?: boolean;
}

const MAX_HISTORY_ITEM_CHARS = 1000;

function toPlainText(raw: string): string {
  return raw
    .replace(/\r\n/g, "\n")
    .replace(/^```.*$/gm, "")
    .replace(/^\s{0,3}#{1,6}\s+/gm, "")
    .replace(/^\s*(?:>\s*)+/gm, "")
    .replace(/!\[([^\]]*)\]\([^)]*\)/g, "$1")
    .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
    .replace(/`([^`]+)`/g, "$1")
    .replace(/\*\*\*([^\n*]+?)\*\*\*/g, "$1")
    .replace(/\*\*([^\n*]+?)\*\*/g, "$1")
    .replace(/__([^\n_]+?)__/g, "$1")
    .replace(/~~([^\n~]+?)~~/g, "$1")
    .replace(/\*\*/g, "")
    .replace(/\n{3,}/g, "\n\n")
    .trim();
}

const QUICK_PROMPTS = [
  "Saya demam tapi rutin minum Captopril, obat apa yang aman?",
  "Obat batuk berdahak tanpa resep untuk dewasa?",
  "Apa efek samping ibuprofen yang sering terjadi pada lansia?",
  "Daftar obat darah tinggi dengan harga di bawah Rp 10.000",
];

export function ChatDrawer({
  isOpen,
  onToggle,
  onSelectDrug,
}: ChatDrawerProps) {
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const logRef = useRef<HTMLDivElement | null>(null);
  const [messages, setMessages] = useState<ChatMessageItem[]>([
    {
      id: "welcome",
      role: "assistant",
      content:
        "Halo! Saya Asisten Obat MediFinder. Tanyakan rekomendasi obat sesuai keluhan Anda (sebutkan juga obat rutin yang sedang diminum agar saya bisa cek keamanannya), efek samping obat, atau kisaran harga obat.",
    },
  ]);

  useEffect(() => {
    if (!isOpen) return;
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        onToggle();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isOpen, onToggle]);

  useEffect(() => {
    if (isOpen && logRef.current) {
      logRef.current.scrollTop = logRef.current.scrollHeight;
    }
  }, [isOpen, messages, loading]);

  const submitQuestion = async (rawQuestion: string) => {
    const trimmed = rawQuestion.trim().slice(0, 1000);
    if (!trimmed || loading) return;

    const history = messages
      .filter((m) => m.id !== "welcome" && !m.isError && !m.id.startsWith("error-"))
      .slice(-4)
      .map((m) => ({
        role: m.role,
        content: m.content.trim().slice(0, MAX_HISTORY_ITEM_CHARS),
      }))
      .filter((m) => m.content.length > 0);

    const userMsg: ChatMessageItem = {
      id: `user-${Date.now()}`,
      role: "user",
      content: trimmed,
    };

    setMessages((prev) => [...prev, userMsg]);
    setInput("");
    setLoading(true);

    try {
      const response = await sendChatMessage(trimmed, history);
      const plainAnswer = toPlainText(response.data.answer || "");
      const assistantMsg: ChatMessageItem = {
        id: `assistant-${Date.now()}`,
        role: "assistant",
        content:
          plainAnswer ||
          "Maaf, jawaban belum dapat ditampilkan. Silakan ulangi pertanyaan Anda.",
        referencedDrugs: response.data.referenced_drugs,
        recommendedDrugs: response.data.recommended_drugs,
        avoidedDrugs: response.data.avoided_drugs,
        showNote: true,
      };
      setMessages((prev) => [...prev, assistantMsg]);
    } catch (err) {
      const detail =
        err instanceof Error && err.message && err.message !== "[object Object]"
          ? err.message
          : "Layanan asisten sedang mengalami kendala.";
      const errorMsg: ChatMessageItem = {
        id: `error-${Date.now()}`,
        role: "assistant",
        content: `Gagal memproses pertanyaan: ${detail}. Silakan coba kirim ulang pertanyaan Anda.`,
        isError: true,
      };
      setMessages((prev) => [...prev, errorMsg]);
    } finally {
      setLoading(false);
    }
  };

  const handleSend = async (e: React.FormEvent) => {
    e.preventDefault();
    await submitQuestion(input);
  };

  if (!isOpen) {
    return (
      <div className="fixed bottom-6 right-6 z-40">
        <button
          type="button"
          onClick={onToggle}
          className="inline-flex h-12 items-center gap-2.5 rounded-lg border border-[#1A4B36] bg-[#1A4B36] px-5 text-[15px] font-semibold text-[#FFFFFF] hover:bg-[#123826]"
        >
          <MessageSquare className="h-5 w-5" />
          Asisten Rekomendasi Obat
        </button>
      </div>
    );
  }

  return (
    <aside
      aria-label="Asisten Rekomendasi Obat"
      className="fixed bottom-0 right-0 top-0 z-50 flex w-full max-w-[440px] flex-col border-l border-[#E2E8F0] bg-[#FFFFFF] text-[#0F172A]"
    >
      <div className="flex items-start justify-between gap-3 border-b-4 border-[#F2784B] bg-[#1A4B36] px-5 py-4">
        <div className="flex flex-col gap-0.5">
          <h2 className="text-lg font-bold text-[#FFFFFF]">
            Asisten Rekomendasi Obat
          </h2>
          <p className="text-[13px] leading-[1.5] text-[#D5E8DD]">
            Bantu pilih obat yang aman, cek interaksi obat, dan lihat laporan
            efek samping
          </p>
        </div>
        <button
          type="button"
          onClick={onToggle}
          aria-label="Tutup asisten"
          className="inline-flex h-[44px] w-[44px] flex-none items-center justify-center rounded-md border border-[#CBD5E1] bg-[#FFFFFF] text-[#0F172A] hover:bg-[#EDF4F0]"
        >
          <X className="h-[18px] w-[18px]" />
        </button>
      </div>

      <div
        ref={logRef}
        role="log"
        aria-label="Percakapan"
        className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto bg-[#F2F6F3] p-5"
      >
        {messages.length <= 1 && (
          <div className="rounded-lg border border-[#E2E8F0] bg-[#FFFFFF] p-4">
            <p className="mb-2.5 text-xs font-semibold uppercase tracking-[0.04em] text-[#475569]">
              Contoh pertanyaan cepat
            </p>
            <div className="flex flex-col gap-2">
              {QUICK_PROMPTS.map((prompt) => (
                <button
                  key={prompt}
                  type="button"
                  disabled={loading}
                  onClick={() => void submitQuestion(prompt)}
                  className="rounded-md border border-[#CBD5E1] bg-[#FFFFFF] px-3 py-2 text-left text-sm text-[#0F172A] hover:border-[#1A4B36] hover:bg-[#EDF4F0] hover:text-[#1A4B36] disabled:opacity-50"
                >
                  {prompt}
                </button>
              ))}
            </div>
          </div>
        )}

        {messages.map((msg) => {
          const isUser = msg.role === "user";

          if (isUser) {
            return (
              <div
                key={msg.id}
                className="max-w-[88%] self-end rounded-lg bg-[#1A4B36] px-3.5 py-3 text-[15px] leading-[1.55] text-[#FFFFFF]"
              >
                {msg.content}
              </div>
            );
          }

          return (
            <div
              key={msg.id}
              className={`flex flex-col gap-3 rounded-lg border p-4 ${
                msg.isError
                  ? "border-[#FECACA] bg-[#FEF2F2]"
                  : "border-[#E2E8F0] bg-[#FFFFFF]"
              }`}
            >
              <p
                className={`whitespace-pre-wrap break-words text-[15px] leading-[1.6] ${
                  msg.isError ? "text-[#7F1D1D]" : "text-[#0F172A]"
                }`}
              >
                {msg.content}
              </p>

              {msg.avoidedDrugs && msg.avoidedDrugs.length > 0 && (
                <div className="flex flex-col gap-2.5 rounded-md border border-[#FECACA] bg-[#FEF2F2] p-3">
                  <div className="flex items-center gap-2 text-sm font-bold text-[#991B1B]">
                    <AlertTriangle className="h-[18px] w-[18px] flex-none" />
                    Peringatan interaksi: hindari kombinasi
                  </div>
                  {msg.avoidedDrugs.map((drug) => (
                    <div key={drug.id} className="flex flex-col gap-0.5">
                      <button
                        type="button"
                        onClick={() => {
                          onSelectDrug(drug.id);
                          onToggle();
                        }}
                        className="self-start text-left text-sm font-bold text-[#7F1D1D] hover:underline"
                      >
                        {drug.name}
                      </button>
                      {drug.reason && (
                        <span className="text-sm leading-[1.5] text-[#7F1D1D]">
                          {drug.reason}
                        </span>
                      )}
                    </div>
                  ))}
                </div>
              )}

              {msg.recommendedDrugs && msg.recommendedDrugs.length > 0 && (
                <div className="flex flex-col gap-2">
                  <span className="text-[13px] font-semibold text-[#475569]">
                    Pilihan obat yang disarankan
                  </span>
                  <div className="flex flex-wrap gap-2">
                    {msg.recommendedDrugs.slice(0, 6).map((drug) => (
                      <button
                        key={drug.id}
                        type="button"
                        onClick={() => {
                          onSelectDrug(drug.id);
                          onToggle();
                        }}
                        className="inline-flex min-h-[44px] items-center rounded-md border border-[#1A4B36] bg-[#FFFFFF] px-3 text-sm font-semibold text-[#1A4B36] hover:bg-[#EDF4F0]"
                      >
                        {drug.name}
                        {drug.requires_prescription === false ? " (Tanpa Resep)" : ""}
                      </button>
                    ))}
                  </div>
                </div>
              )}

              {msg.referencedDrugs && msg.referencedDrugs.length > 0 && (
                <div className="flex flex-col gap-2">
                  <span className="text-[13px] font-semibold text-[#475569]">
                    Obat yang dibahas
                  </span>
                  <div className="flex flex-wrap gap-2">
                    {msg.referencedDrugs.map((drug) => (
                      <button
                        key={drug.id}
                        type="button"
                        onClick={() => {
                          onSelectDrug(drug.id);
                          onToggle();
                        }}
                        className="inline-flex min-h-[44px] items-center rounded-md border border-[#CBD5E1] bg-[#FFFFFF] px-3 text-sm font-semibold text-[#0F172A] hover:bg-[#F1F5F9]"
                      >
                        {drug.name}
                      </button>
                    ))}
                  </div>
                </div>
              )}

              {msg.showNote && (
                <p className="border-t border-[#E2E8F0] pt-2.5 text-xs leading-[1.5] text-[#475569]">
                  Informasi dirangkum dari referensi BPOM, Kemenkes, dan FDA.
                  Bukan pengganti konsultasi dengan dokter atau apoteker.
                </p>
              )}
            </div>
          );
        })}

        {loading && (
          <div className="rounded-lg border border-[#E2E8F0] bg-[#FFFFFF] p-4 text-sm text-[#475569]">
            Sedang mencari info obat, mengecek interaksi, dan menyiapkan
            jawaban...
          </div>
        )}
      </div>

      <form
        onSubmit={handleSend}
        className="flex flex-col gap-2 border-t border-[#E2E8F0] bg-[#FFFFFF] px-5 py-4"
      >
        <label
          htmlFor="asisten-pesan"
          className="text-[13px] font-semibold text-[#475569]"
        >
          Pertanyaan Anda
        </label>
        <div className="flex gap-2">
          <input
            id="asisten-pesan"
            type="text"
            maxLength={1000}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Saya demam tapi minum Captopril, obat apa yang aman?"
            disabled={loading}
            className="h-[44px] min-w-0 flex-1 rounded-md border border-[#CBD5E1] bg-[#FFFFFF] px-3 text-[15px] text-[#0F172A] placeholder:text-[#64748B] disabled:bg-[#F2F6F3]"
          />
          <button
            type="submit"
            disabled={loading || !input.trim()}
            aria-label="Kirim pertanyaan"
            className="inline-flex h-[44px] items-center gap-2 rounded-md border border-[#1A4B36] bg-[#1A4B36] px-4 text-[15px] font-semibold text-[#FFFFFF] hover:bg-[#123826] disabled:opacity-50"
          >
            <Send className="h-4 w-4" />
            Kirim
          </button>
        </div>
      </form>
    </aside>
  );
}
