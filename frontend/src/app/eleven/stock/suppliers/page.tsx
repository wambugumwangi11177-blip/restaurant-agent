"use client";

import HistoricalReport from "@/components/eleven/HistoricalReport";
import OwnerShell from "@/components/eleven/OwnerShell";
import ExplainedCard, { type Verdict } from "@/components/eleven/charts/ExplainedCard";
import { useOwnerGet } from "@/hooks/useOwnerV11";

export default function StockSuppliersPage() {
  const { data } = useOwnerGet<{
    rows?: { name: string; lead_days: number | null; on_time_pct: number | null; dated_deliveries: number; price_jump?: boolean }[];
    has_data?: boolean;
    empty?: string;
  }>("/api/v1/eleven/stock/suppliers", []);
  const rows = data?.rows ?? [];
  const ranked = [...rows].sort((a, b) => (b.lead_days ?? -1) - (a.lead_days ?? -1));
  const longest = ranked[0];
  const verdict: Verdict = { tone: "neutral", text: "Compare lead days before setting an order date." };

  return (
    <OwnerShell title="Suppliers">
      <HistoricalReport focus="receiving" />
      <ExplainedCard
        title="Supplier reliability"
        headline={longest?.lead_days != null ? `${longest.name} · ${longest.lead_days} lead days on file` : undefined}
        verdict={data?.has_data ? verdict : undefined}
        what="Lead times on supplier profiles and on-time rates from dated purchase orders."
        why="On time counts deliveries received by the promised time, divided by deliveries with both timestamps."
        freshness="As entered · supplier profiles and purchase orders"
        hasData={!!data?.has_data}
        emptyHint={data?.empty ?? "Starts when deliveries are logged."}
      >
        <ul className="space-y-2 text-sm">
          {ranked.map((r) => (
            <li key={r.name} className="owner-glass-inner flex flex-wrap justify-between gap-2 px-3 py-2">
              <span className="text-zinc-100">{r.name}</span>
              <span className="text-xs text-zinc-400">
                {r.lead_days ?? "—"}d lead · {r.on_time_pct == null ? "On-time rate unmeasured" : `${r.on_time_pct}% on time across ${r.dated_deliveries} dated deliveries`}
                {r.price_jump ? " · price jump flagged" : ""}
              </span>
            </li>
          ))}
        </ul>
      </ExplainedCard>
    </OwnerShell>
  );
}