"use client";

import HistoricalReport from "@/components/eleven/HistoricalReport";
import OwnerShell from "@/components/eleven/OwnerShell";
import ExplainedCard from "@/components/eleven/charts/ExplainedCard";
import { useOwnerGet } from "@/hooks/useOwnerV11";

import { plural } from "@/lib/pluralize";

function plateLabel(n?: number) {
  if (n == null) return "—";
  return plural(n, "serving");
}

export default function StockPrepPage() {
  const { data } = useOwnerGet<{ items?: { dish?: string; name?: string; plates?: number }[]; date?: string; replay?: boolean; sample_dates?: string[]; has_data?: boolean; empty?: string }>(
    "/api/v1/eleven/stock/prep",
    [],
  );
  const items = data?.items ?? [];
  const totalPlates = items.reduce((a, it) => a + (it.plates ?? 0), 0);

  return (
    <OwnerShell title="Prep">
      <HistoricalReport focus="production_batches" />
      <ExplainedCard
        title={`${data?.replay ? "Historical prep replay" : "Prep plan"} · ${data?.date ?? "…"}`}
        headline={items.length ? `${plural(items.length, "dish", "dishes")} · about ${plural(totalPlates, "serving")}` : undefined}
        verdict={{ tone: "neutral", text: "Check each line before service." }}
        what="Paid servings per dish across observed services on the same weekday. Each average rounds up to whole servings."
        why="Days without any paid ticket are excluded because coverage is unknown."
        freshness={`Recorded comparison dates · ${data?.sample_dates?.join(", ") || "none"}`}
        hasData={!!data?.has_data}
        emptyHint={data?.empty ?? "Starts when dishes sell."}
      >
        <ul className="space-y-2 text-sm">
          {items.map((it, i) => (
            <li key={i} className="owner-glass-inner flex justify-between gap-2 px-3 py-2">
              <span>{it.dish || it.name}</span>
              <span className="text-zinc-400">{plateLabel(it.plates)}</span>
            </li>
          ))}
        </ul>
      </ExplainedCard>
    </OwnerShell>
  );
}