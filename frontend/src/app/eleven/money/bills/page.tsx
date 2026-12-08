"use client";

import HistoricalReport from "@/components/eleven/HistoricalReport";
import OwnerShell from "@/components/eleven/OwnerShell";
import ExplainedCard from "@/components/eleven/charts/ExplainedCard";
import { useOwnerGet } from "@/hooks/useOwnerV11";
import { formatKes } from "@/lib/formatKes";
import { fmtDay } from "@/lib/chartFormat";
import { Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

export default function MoneyBillsPage() {
  const { data } = useOwnerGet<{
    invoice_summary?: {count:number;open_count:number;known_open_kes:number;zero_balance_count:number;unknown_count:number};
    open_invoices?: {reference:string;due:string|null;kes:number}[];
    has_sales?: boolean;
    has_data?: boolean;
    paid?: number;
    due?: number;
    unknown?: number;
    cash_after_bills?: { day: string; after_bills_kes: number }[];
    lowest_after_bills_kes?: number;
    lowest_day?: string;
    lowest_bill_label?: string;
    empty?: string;
  }>("/api/v1/eleven/money/bills", []);

  const series = data?.cash_after_bills ?? [];
  const lowestKes = data?.lowest_after_bills_kes;
  const lowestDay = data?.lowest_day;
  const lowestBill = data?.lowest_bill_label;

  return (
    <OwnerShell title="Bills & cash">
      <HistoricalReport focus="supplier_invoices" />
      <div className="owner-premium-stack">
        {data?.invoice_summary && <section className="owner-glass-panel space-y-2 p-4 text-sm">
          <h2 className="text-xs uppercase text-zinc-400">Bill Radar · supplier invoice records</h2>
          <p className="text-xl">{formatKes(data.invoice_summary.known_open_kes)} recorded open</p>
          <p>{data.invoice_summary.open_count} open · {data.invoice_summary.zero_balance_count} settled · {data.invoice_summary.unknown_count} without balance · {data.invoice_summary.count} invoices</p>
          <p className="text-xs text-zinc-400">Balances as recorded in the invoice history. Confirm later payments before paying.</p>
          <table className="w-full text-left"><thead><tr><th>Invoice</th><th>Due</th><th className="text-right">Open KES</th></tr></thead>
            <tbody>{data.open_invoices?.map(row=><tr className="border-t border-white/10" key={row.reference}><td className="py-1">{row.reference}</td><td>{row.due ?? "Unrecorded"}</td><td className="text-right tabular-nums">{row.kes.toFixed(2)}</td></tr>)}</tbody></table>
        </section>}
        <ExplainedCard
          title="Recurring bill statuses"
          headline={`${data?.due ?? 0} due · ${data?.paid ?? 0} paid · ${data?.unknown ?? 0} unknown`}
          what="Running costs your team entered. You approve each payment — nothing is auto-paid."
          freshness="As entered"
          hasData={Boolean(data?.has_sales || (data?.due ?? 0) + (data?.paid ?? 0) + (data?.unknown ?? 0) > 0)}
          emptyHint={data?.empty ?? "Starts when bills are in Settings."}
        >
          <p className="text-sm text-zinc-300">Open Money for the cash-after-bills trend on the main page.</p>
        </ExplainedCard>

        <ExplainedCard
          title="Cash after bills · model from zero"
          headline={
            lowestKes != null
              ? `Lowest point: ${formatKes(lowestKes)}${lowestBill ? ` after ${lowestBill}` : ""}`
              : undefined
          }
          sub={lowestDay ? `Running total dipped on ${fmtDay(lowestDay)}` : undefined}
          verdict={
            lowestKes != null && lowestKes < 0
              ? { tone: "bad", text: lowestBill ? `${lowestBill} pushed the running total below zero.` : "Bills pushed the running total below zero." }
              : series.length
                ? { tone: "good", text: "The model stays above its starting zero." }
                : undefined
          }
          what="Recorded sales less billed expenses, accumulated from an assumed KES 0."
          why="A reconciled opening bank and till balance is needed to estimate funds available. Supplier invoice balances are shown separately."
          freshness="As entered · bills and sales so far"
          hasData={series.length > 0}
          emptyHint={data?.empty ?? "Starts when bills are in Settings."}
        >
          <ResponsiveContainer width="100%" height={180}>
            <LineChart data={series} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
              <XAxis dataKey="day" tickFormatter={fmtDay} tick={{ fill: "#a1a1aa", fontSize: 10 }} axisLine={false} tickLine={false} />
              <YAxis hide />
              <Tooltip labelFormatter={(l) => fmtDay(String(l))} formatter={(v) => formatKes(Number(v))} />
              <Line type="monotone" dataKey="after_bills_kes" stroke="#c4b5a8" strokeWidth={2} dot={false} />
            </LineChart>
          </ResponsiveContainer>
        </ExplainedCard>
      </div>
    </OwnerShell>
  );
}