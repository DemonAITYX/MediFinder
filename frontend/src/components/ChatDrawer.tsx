import { useState } from "react";
import { AlertTriangle, MessageSquare, Send, ShieldCheck, X } from "lucide-react";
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
}

export function ChatDrawer({
  isOpen,
  onToggle,
  onSelectDrug,
}: ChatDrawerProps) {
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [messages, setMessages] = useState<ChatMessageItem[]>([
    {
      id: "welcome",
      role: "assistant",
      content:
        "Silakan tanyakan saran obat sesuai keluhan (sertakan obat rutin jika ada untuk cek interaksi otomatis), efek samping pada kelompok usia tertentu, atau perbandingan obat.",
    },
  ]);

  const handleSend = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = input.trim();
    if (!trimmed || loading) return;

    const history = messages
      .filter((m) => m.id !== "welcome")
      .slice(-4)
      .map((m) => ({ role: m.role, content: m.content }));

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
      const assistantMsg: ChatMessageItem = {
        id: `assistant-${Date.now()}`,
        role: "assistant",
        content: response.data.answer,
        referencedDrugs: response.data.referenced_drugs,
        recommendedDrugs: response.data.recommended_drugs,
        avoidedDrugs: response.data.avoided_drugs,
      };
      setMessages((prev) => [...prev, assistantMsg]);
    } catch (err) {
      const errorMsg: ChatMessageItem = {
        id: `error-${Date.now()}`,
        role: "assistant",
        content:
          err instanceof Error
            ? `Gagal memproses pertanyaan: ${err.message}`
            : "Terjadi kesalahan saat menghubungi layanan asisten obat.",
      };
      setMessages((prev) => [...prev, errorMsg]);
    } finally {
      setLoading(false);
    }
  };

  if (!isOpen) {
    return (
      <div className="fixed bottom-5 right-5 z-40">
        <button
          type="button"
          onClick={onToggle}
          className="inline-flex items-center gap-2 rounded border border-[#0F766E] bg-[#0F766E] px-4 py-2.5 text-sm font-medium text-[#FFFFFF] hover:bg-[#0D655E]"
        >
          <MessageSquare className="h-4 w-4" />
          Asisten Rekomendasi Obat
        </button>
      </div>
    );
  }

  return (
    <aside
      aria-label="Asisten Informasi Obat"
      className="fixed bottom-0 right-0 top-0 z-50 flex w-full max-w-md flex-col border-l border-[#E2E8F0] bg-[#FFFFFF]"
    >
      <div className="flex items-center justify-between border-b border-[#E2E8F0] px-4 py-3.5">
        <div className="flex items-center gap-2">
          <MessageSquare className="h-4 w-4 text-[#0F766E]" />
          <div>
            <h2 className="text-sm font-semibold text-[#0F172A]">
              Asisten Rekomendasi Obat
            </h2>
            <p className="text-xs text-[#475569]">
              Berbasis Knowledge Graph, Cek Interaksi & FAERS
            </p>
          </div>
        </div>
        <button
          type="button"
          onClick={onToggle}
          aria-label="Tutup panel asisten"
          className="rounded border border-[#E2E8F0] bg-[#FAFAFA] p-1.5 text-[#475569] hover:border-[#0F766E] hover:text-[#0F172A]"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      <div className="flex-1 space-y-4 overflow-y-auto bg-[#FAFAFA] p-4">
        {messages.map((msg) => {
          const isUser = msg.role === "user";

          return (
            <div
              key={msg.id}
              className={`rounded-md border p-3.5 text-sm ${
                isUser
                  ? "ml-6 border-[#0F766E] bg-[#FFFFFF] text-[#0F172A]"
                  : "mr-4 border-[#E2E8F0] bg-[#FFFFFF] text-[#0F172A]"
              }`}
            >
              <p className="mb-1 text-[11px] font-semibold uppercase tracking-wide text-[#475569]">
                {isUser ? "Pertanyaan Anda" : "Asisten MediFinder"}
              </p>
              <p className="whitespace-pre-line leading-relaxed text-[#0F172A]">
                {msg.content}
              </p>

              {!isUser && msg.avoidedDrugs && msg.avoidedDrugs.length > 0 && (
                <div className="mt-3 rounded border border-[#B91C1C] bg-[#FAFAFA] p-2.5">
                  <p className="mb-1.5 flex items-center gap-1 text-xs font-semibold text-[#B91C1C]">
                    <AlertTriangle className="h-3.5 w-3.5" />
                    Peringatan Interaksi (Hindari Kombinasi):
                  </p>
                  <ul className="space-y-1 text-xs text-[#475569]">
                    {msg.avoidedDrugs.map((drug) => (
                      <li key={drug.id}>
                        <button
                          type="button"
                          onClick={() => {
                            onSelectDrug(drug.id);
                            onToggle();
                          }}
                          className="font-semibold text-[#B91C1C] hover:underline"
                        >
                          {drug.name}
                        </button>
                        {drug.reason ? `: ${drug.reason}` : ""}
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {!isUser && msg.recommendedDrugs && msg.recommendedDrugs.length > 0 && (
                <div className="mt-3 border-t border-[#E2E8F0] pt-2.5">
                  <p className="mb-1.5 flex items-center gap-1 text-xs font-semibold text-[#0F766E]">
                    <ShieldCheck className="h-3.5 w-3.5" />
                    Opsi Obat Terverifikasi Graf:
                  </p>
                  <div className="flex flex-wrap gap-1.5">
                    {msg.recommendedDrugs.slice(0, 6).map((drug) => (
                      <button
                        key={drug.id}
                        type="button"
                        onClick={() => {
                          onSelectDrug(drug.id);
                          onToggle();
                        }}
                        className="rounded border border-[#0F766E] bg-[#FFFFFF] px-2.5 py-1 text-xs font-medium text-[#0F766E] hover:bg-[#0F766E] hover:text-[#FFFFFF]"
                      >
                        {drug.name}
                        {drug.requires_prescription === false ? " (OTC)" : ""}
                      </button>
                    ))}
                  </div>
                </div>
              )}

              {!isUser &&
                (!msg.recommendedDrugs || msg.recommendedDrugs.length === 0) &&
                msg.referencedDrugs &&
                msg.referencedDrugs.length > 0 && (
                  <div className="mt-3 border-t border-[#E2E8F0] pt-2.5">
                    <p className="mb-1.5 text-xs font-semibold text-[#475569]">
                      Obat yang Dirujuk:
                    </p>
                    <div className="flex flex-wrap gap-1.5">
                      {msg.referencedDrugs.map((drug) => (
                        <button
                          key={drug.id}
                          type="button"
                          onClick={() => {
                            onSelectDrug(drug.id);
                            onToggle();
                          }}
                          className="rounded border border-[#0F766E] bg-[#FFFFFF] px-2.5 py-1 text-xs font-medium text-[#0F766E] hover:bg-[#0F766E] hover:text-[#FFFFFF]"
                        >
                          {drug.name}
                        </button>
                      ))}
                    </div>
                  </div>
                )}
            </div>
          );
        })}

        {loading && (
          <div className="mr-4 rounded-md border border-[#E2E8F0] bg-[#FFFFFF] p-3.5 text-xs text-[#475569]">
            Menelusuri Knowledge Graph, mengecek interaksi, dan menyusun rekomendasi...
          </div>
        )}
      </div>

      <form
        onSubmit={handleSend}
        className="flex items-center gap-2 border-t border-[#E2E8F0] bg-[#FFFFFF] p-3"
      >
        <input
          type="text"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Contoh: Saya demam tapi minum Captopril, obat apa yang aman?"
          disabled={loading}
          className="flex-1 rounded border border-[#E2E8F0] bg-[#FFFFFF] px-3 py-2 text-sm text-[#0F172A] placeholder:text-[#94A3B8] focus:border-[#0F766E] focus:outline-none disabled:bg-[#FAFAFA]"
        />
        <button
          type="submit"
          disabled={loading || !input.trim()}
          aria-label="Kirim pertanyaan"
          className="inline-flex items-center gap-1.5 rounded bg-[#0F766E] px-3.5 py-2 text-sm font-medium text-[#FFFFFF] hover:bg-[#0D655E] disabled:opacity-50"
        >
          <Send className="h-4 w-4" />
          Kirim
        </button>
      </form>
    </aside>
  );
}
