import { useState } from "react";
import {
  ChevronDown,
  ChevronUp,
  Code2,
  MessageSquare,
  Send,
  X,
} from "lucide-react";
import { sendChatMessage } from "../services/api";
import type { ReferencedDrug } from "../types/drug";

interface ChatDrawerProps {
  onSelectDrug: (drugId: string) => void;
}

interface ChatMessageItem {
  id: string;
  role: "user" | "assistant";
  content: string;
  referencedDrugs?: ReferencedDrug[];
  sparqlQuery?: string;
}

export function ChatDrawer({ onSelectDrug }: ChatDrawerProps) {
  const [isOpen, setIsOpen] = useState(false);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [expandedSparqlIds, setExpandedSparqlIds] = useState<Record<string, boolean>>({});
  const [messages, setMessages] = useState<ChatMessageItem[]>([
    {
      id: "welcome",
      role: "assistant",
      content:
        "Silakan ajukan pertanyaan terkait indikasi, dosis, efek samping, atau interaksi obat berdasarkan graf pengetahuan MediFinder.",
    },
  ]);

  const toggleSparql = (msgId: string) => {
    setExpandedSparqlIds((prev) => ({ ...prev, [msgId]: !prev[msgId] }));
  };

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
        sparqlQuery: response.sparql_query_used,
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
          onClick={() => setIsOpen(true)}
          className="inline-flex items-center gap-2 rounded border border-[#0F766E] bg-[#0F766E] px-4 py-2.5 text-sm font-medium text-[#FFFFFF] hover:bg-[#0D655E]"
        >
          <MessageSquare className="h-4 w-4" />
          Asisten Semantik Obat
        </button>
      </div>
    );
  }

  return (
    <aside
      aria-label="Asisten Semantik Obat"
      className="fixed bottom-0 right-0 top-0 z-50 flex w-full max-w-md flex-col border-l border-[#E2E8F0] bg-[#FFFFFF]"
    >
      <div className="flex items-center justify-between border-b border-[#E2E8F0] px-4 py-3.5">
        <div className="flex items-center gap-2">
          <MessageSquare className="h-4 w-4 text-[#0F766E]" />
          <div>
            <h2 className="text-sm font-semibold text-[#0F172A]">
              Asisten GraphRAG Obat
            </h2>
            <p className="text-xs text-[#475569]">
              Berbasis Subgraf SPARQL & OWL 2 RL
            </p>
          </div>
        </div>
        <button
          type="button"
          onClick={() => setIsOpen(false)}
          aria-label="Tutup panel asisten"
          className="rounded border border-[#E2E8F0] bg-[#FAFAFA] p-1.5 text-[#475569] hover:border-[#0F766E] hover:text-[#0F172A]"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      <div className="flex-1 space-y-4 overflow-y-auto bg-[#FAFAFA] p-4">
        {messages.map((msg) => {
          const isUser = msg.role === "user";
          const isSparqlOpen = Boolean(expandedSparqlIds[msg.id]);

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
                          setIsOpen(false);
                        }}
                        className="rounded border border-[#0F766E] bg-[#FFFFFF] px-2.5 py-1 text-xs font-medium text-[#0F766E] hover:bg-[#0F766E] hover:text-[#FFFFFF]"
                      >
                        {drug.name}
                      </button>
                    ))}
                  </div>
                </div>
              )}

              {!isUser && msg.sparqlQuery && (
                <div className="mt-2.5 border-t border-[#E2E8F0] pt-2">
                  <button
                    type="button"
                    onClick={() => toggleSparql(msg.id)}
                    className="inline-flex items-center gap-1.5 text-xs font-medium text-[#475569] hover:text-[#0F766E]"
                  >
                    <Code2 className="h-3.5 w-3.5" />
                    Lihat Sumber SPARQL
                    {isSparqlOpen ? (
                      <ChevronUp className="h-3.5 w-3.5" />
                    ) : (
                      <ChevronDown className="h-3.5 w-3.5" />
                    )}
                  </button>
                  {isSparqlOpen && (
                    <pre className="mt-2 max-h-48 overflow-auto rounded border border-[#E2E8F0] bg-[#FAFAFA] p-2.5 font-mono text-[11px] text-[#0F172A]">
                      {msg.sparqlQuery}
                    </pre>
                  )}
                </div>
              )}
            </div>
          );
        })}

        {loading && (
          <div className="mr-4 rounded-md border border-[#E2E8F0] bg-[#FFFFFF] p-3.5 text-xs text-[#475569]">
            Mengambil subgraf fakta dari Fuseki dan menyusun jawaban...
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
