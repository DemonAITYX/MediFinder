import { useState } from "react";
import { MessageSquare, Send, X } from "lucide-react";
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
        "Silakan ajukan pertanyaan terkait indikasi, dosis, efek samping, atau interaksi obat pada katalog MediFinder.",
    },
  ]);

  const handleSend = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = input.trim();
    if (!trimmed || loading) return;

    const userMsg: ChatMessageItem = {
      id: `user-${Date.now()}`,
      role: "user",
      content: trimmed,
    };

    setMessages((prev) => [...prev, userMsg]);
    setInput("");
    setLoading(true);

    try {
      const response = await sendChatMessage(trimmed);
      const assistantMsg: ChatMessageItem = {
        id: `assistant-${Date.now()}`,
        role: "assistant",
        content: response.data.answer,
        referencedDrugs: response.data.referenced_drugs,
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
          Asisten Informasi Obat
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
              Asisten Informasi Obat
            </h2>
            <p className="text-xs text-[#475569]">
              Informasi Dosis, Indikasi & Interaksi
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

              {!isUser && msg.referencedDrugs && msg.referencedDrugs.length > 0 && (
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
            Sedang mencari informasi obat dan menyusun jawaban...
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
          placeholder="Tanyakan dosis, indikasi, atau interaksi obat..."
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
