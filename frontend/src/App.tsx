import { useState } from "react";
import { Pill } from "lucide-react";
import { ChatDrawer } from "./components/ChatDrawer";
import { DrugDetailPage } from "./pages/DrugDetailPage";
import { SearchPage } from "./pages/SearchPage";

export function App() {
  const [selectedDrugId, setSelectedDrugId] = useState<string | null>(null);
  const [indicationQuery, setIndicationQuery] = useState("");

  const handleFilterByIndication = (indication: string) => {
    setIndicationQuery(indication);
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
                Katalog Semantik Obat Indonesia
              </p>
            </div>
          </button>
          <span className="rounded border border-[#E2E8F0] bg-[#FAFAFA] px-2.5 py-1 text-xs font-medium text-[#475569]">
            OWL 2 RL + SPARQL 1.1
          </span>
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-4 py-6 sm:px-6">
        {selectedDrugId ? (
          <DrugDetailPage
            drugId={selectedDrugId}
            onBack={() => setSelectedDrugId(null)}
            onSelectDrug={(id) => setSelectedDrugId(id)}
            onFilterByIndication={handleFilterByIndication}
          />
        ) : (
          <SearchPage
            initialIndication={indicationQuery}
            onSelectDrug={(id) => setSelectedDrugId(id)}
          />
        )}
      </main>

      <ChatDrawer onSelectDrug={(id) => setSelectedDrugId(id)} />
    </div>
  );
}

export default App;
