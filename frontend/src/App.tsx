import { useState } from "react";
import { MessageSquare, Pill } from "lucide-react";
import { ChatDrawer } from "./components/ChatDrawer";
import { DrugDetailPage } from "./pages/DrugDetailPage";
import { SearchPage } from "./pages/SearchPage";

export function App() {
  const [selectedDrugId, setSelectedDrugId] = useState<string | null>(null);
  const [indicationQuery, setIndicationQuery] = useState("");
  const [atcPrefix, setAtcPrefix] = useState("");
  const [isChatOpen, setIsChatOpen] = useState(false);

  const handleFilterByIndication = (indication: string) => {
    setIndicationQuery(indication);
    setAtcPrefix("");
    setSelectedDrugId(null);
  };

  const handleFilterByAtc = (prefix: string) => {
    setAtcPrefix(prefix);
    setIndicationQuery("");
    setSelectedDrugId(null);
  };

  return (
    <div className="min-h-screen bg-[#FAFAFA] text-[#0F172A]">
      <header className="border-b border-[#E2E8F0] bg-[#FFFFFF]">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-4 py-4 sm:px-6">
          <button
            type="button"
            onClick={() => {
              setSelectedDrugId(null);
              setIndicationQuery("");
              setAtcPrefix("");
            }}
            className="flex items-center gap-2.5 text-left"
          >
            <div className="flex h-8 w-8 items-center justify-center rounded border border-[#E2E8F0] bg-[#FAFAFA] text-[#0F766E]">
              <Pill className="h-4 w-4" />
            </div>
            <div>
              <h1 className="text-base font-semibold tracking-tight text-[#0F172A]">
                MediFinder
              </h1>
              <p className="text-xs text-[#475569]">
                Portal Pengetahuan Obat Semantik & Farmakovigilans
              </p>
            </div>
          </button>
          <div className="flex items-center gap-2.5">
            <button
              type="button"
              onClick={() => setIsChatOpen((prev) => !prev)}
              className="inline-flex items-center gap-1.5 rounded border border-[#0F766E] bg-[#FFFFFF] px-3 py-1.5 text-xs font-medium text-[#0F766E] hover:bg-[#0F766E] hover:text-[#FFFFFF]"
            >
              <MessageSquare className="h-3.5 w-3.5" />
              {isChatOpen ? "Tutup Asisten" : "Asisten Obat"}
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-4 py-6 sm:px-6">
        {selectedDrugId ? (
          <DrugDetailPage
            drugId={selectedDrugId}
            onBack={() => setSelectedDrugId(null)}
            onSelectDrug={(id) => setSelectedDrugId(id)}
            onFilterByIndication={handleFilterByIndication}
            onFilterByAtc={handleFilterByAtc}
          />
        ) : (
          <SearchPage
            initialIndication={indicationQuery}
            initialAtcPrefix={atcPrefix}
            onSelectDrug={(id) => setSelectedDrugId(id)}
          />
        )}
      </main>

      <ChatDrawer
        isOpen={isChatOpen}
        onToggle={() => setIsChatOpen((prev) => !prev)}
        onSelectDrug={(id) => setSelectedDrugId(id)}
      />
    </div>
  );
}

export default App;
