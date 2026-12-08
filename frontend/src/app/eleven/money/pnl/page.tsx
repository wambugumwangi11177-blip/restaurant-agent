"use client";

import { useEffect, useState } from "react";
import HistoricalReport from "@/components/eleven/HistoricalReport";
import OwnerShell from "@/components/eleven/OwnerShell";
import ExplainedCard from "@/components/eleven/charts/ExplainedCard";
import { WaterfallBlock, plainLine } from "@/components/eleven/v11/ChartBlocks";
import api from "@/lib/api";

type Line = { line: string; kes: number; pct_sales: number | null };
type Ledger = { lines: Line[]; period: string; has_sales: boolean; locked: boolean;
  coverage?: { expense_groups: { category: string; kes: number }[]; recurring_kes: number } };
const amount = (value: number) => value.toLocaleString("en-KE", {minimumFractionDigits: 2, maximumFractionDigits: 2});
const deduction = (name: string) => ["Food cost", "Bills", "Pay"].includes(name);

export default function MonthlyPnlPage() {
  const [period, setPeriod] = useState("");
  const [periods, setPeriods] = useState<string[]>([]);
  const [data, setData] = useState<Ledger | null>(null);
  const [error, setError] = useState("");
  const [revision, refresh] = useState(0);
  useEffect(() => {
    let active = true;
    api.get("/api/v1/eleven/money/pnl/periods").then(r => {
      if (!active) return;
      const found = (r.data.periods ?? []).map((row: {period: string}) => row.period);
      setPeriods(found);
      setPeriod(current => current || found[0] || new Date().toISOString().slice(0,7));
    }).catch(() => { if (active) setError("Months with recorded sales could not be loaded. Choose a month to retry."); });
    return () => { active = false; };
  }, []);
  useEffect(() => {
    let active = true;
    setData(null);
    if (!period) return;
    setError("");
    api.get<Ledger>(`/api/v1/eleven/money/pnl/monthly/${period}`).then(r => {
      if (active) setData(r.data);
    }).catch(() => { if (active) setError("The ledger for this month could not be loaded."); });
    return () => { active = false; };
  }, [period, revision]);
  const ledger = data?.period === period ? data : null;
  const lines = ledger?.lines ?? [];
  const result = lines.find(row => row.line === "Net");
  const has = !!ledger && (ledger.has_sales || lines.some(row => row.kes !== 0));
  const month = period || "Selected month";
  async function download(kind: "pdf" | "xlsx") {
    try {
      const response = await api.get(`/api/v1/eleven/money/export/monthly/${period}.${kind}`, { responseType: "blob" });
      const url = URL.createObjectURL(response.data);
      const anchor = document.createElement("a"); anchor.href = url; anchor.download = `pnl-${period}.${kind}`; anchor.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch { setError("The export could not be downloaded."); }
  }
  async function lock() {
    try { await api.post(`/api/v1/eleven/money/pnl/monthly/${period}/lock`); refresh(v => v+1); }
    catch { setError("This month could not be locked."); }
  }
  return <OwnerShell title="Full P&L"><HistoricalReport><div className="space-y-3">
    <label className="owner-glass-panel flex flex-wrap items-center gap-3 rounded-2xl px-4 py-3 text-sm text-zinc-300">Month
      <input type="month" value={period} onChange={e => setPeriod(e.target.value)} className="min-h-10 rounded-xl bg-black/30 px-3" />
      <span className="text-xs">Months with sales · {periods.join(", ") || "none loaded"}</span>
    </label>
    {error && <p role="alert" className="text-sm text-red-300">{error}</p>}
    <ExplainedCard title={month + " · result as entered"} headline={result ? amount(result.kes) + " KES" : undefined}
      sub={result?.pct_sales != null ? result.pct_sales + "% of paid sales" : undefined}
      what="Paid orders less estimated ingredients, running costs and recorded shift pay."
      why="The sales and ingredient windows use UTC order timestamps. Expenses and shift pay use their business dates. Revenue feeds, recipe costs and payroll coverage require reconciliation."
      freshness={ledger?.locked ? "Locked monthly snapshot" : "Entered records · selected calendar month"}
      hasData={has} pending={!data && !error} loadError={error} emptyHint="No sales or costs recorded for this month.">
      <table className="w-full text-sm"><thead><tr className="text-zinc-400"><th className="text-left">Monthly line</th><th className="text-right">KES</th><th className="text-right">% sales</th></tr></thead>
        <tbody>{lines.map(row => { const sign = deduction(row.line) ? -1 : 1; return <tr key={row.line} className="border-t border-white/10">
          <th scope="row" className="py-2 text-left font-normal">{plainLine(row.line)}</th>
          <td className="py-2 text-right tabular-nums">{amount(row.kes === 0 ? 0 : sign*row.kes)}</td>
          <td className="py-2 text-right tabular-nums">{row.pct_sales == null ? "—" : Number((sign*row.pct_sales).toFixed(1))+"%"}</td>
        </tr>; })}</tbody>
      </table>
    </ExplainedCard>
    <WaterfallBlock data={has ? {has_sales:true,steps:lines.map(row => ({label:row.line,kes:deduction(row.line) ? -row.kes : row.kes}))} : null} hrefDetail={false}/>
    <section className="owner-glass-panel space-y-2 p-4 text-sm"><h2 className="font-medium">Running costs by source · KES</h2>
      {ledger?.coverage ? <dl>{[...ledger.coverage.expense_groups,{category:"Approved recurring accruals",kes:ledger.coverage.recurring_kes}].map(row =>
        <div key={row.category} className="flex justify-between gap-3 border-b border-white/10 py-1.5"><dt>{row.category}</dt><dd className="tabular-nums">{amount(row.kes)}</dd></div>)}</dl> : <p>Category detail unavailable for this selection.</p>}
    </section>
    <section className="owner-glass-panel space-y-2 p-4 text-sm"><h2 className="font-medium">Before treating this as net profit</h2>
      <p>Shift pay covers recorded shifts only. Payroll entered as an expense already sits in running costs. Check for overlap.</p>
      <p>Sales excluding tax, financing adjustments and after-tax profit are unverified. An unpriced ingredient can understate food cost.</p>
    </section>
    {has && <div className="flex flex-wrap gap-2">{(["xlsx","pdf"] as const).map(kind => <button className="owner-oat-highlight px-3 py-2 text-sm" key={kind} onClick={() => download(kind)}>Download {kind.toUpperCase()}</button>)}
      {!ledger?.locked && ledger?.has_sales && <button className="owner-oat-highlight px-3 py-2 text-sm" onClick={lock}>Lock month</button>}</div>}
  </div></HistoricalReport></OwnerShell>;
}

