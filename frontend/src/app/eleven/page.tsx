"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import HistoricalReport from "@/components/eleven/HistoricalReport";
import OwnerShell from "@/components/eleven/OwnerShell";
import ApprovalCard from "@/components/approvals/ApprovalCard";
import { feedEventLine, useOwnerFeed, type FeedEvent } from "@/components/eleven/OwnerFeed";
import api from "@/lib/api";
import { formatKes } from "@/lib/formatKes";

type Today = {
  history?: {first:string; last:string; tickets:number; kes:number};
  has_sales: boolean;
  sales_kes: number;
  tickets: number;
  cash_expected_kes: number;
  cash_expected_note?: string | null;
  empty_sales?: string;
};

type DoneToday = { summary: string | null; empty: string };

type Setup = { steps: { id: string; done: boolean; label: string; href: string }[]; all_done: boolean };

function kesStake(item: FeedEvent): number {
  const cents = (item as { amount_cents?: number }).amount_cents;
  if (typeof cents === "number") return cents;
  return 0;
}

export default function ElevenHomePage() {
  const { data, error, refresh } = useOwnerFeed();
  const [today, setToday] = useState<Today | null>(null);
  const [todayError, setTodayError] = useState("");
  const [done, setDone] = useState<DoneToday | null>(null);
  const [setup, setSetup] = useState<Setup | null>(null);

  useEffect(() => {
    const bust = { params: { _: Date.now() }, headers: { "Cache-Control": "no-cache" }, timeout: 40_000 };
    api
      .get("/api/v1/eleven/home/bootstrap", bust)
      .then((r) => {
        setToday(r.data.today);
        setDone(r.data.done_today);
        setSetup(r.data.setup);
        setTodayError("");
      })
      .catch(() => {
        setToday(null);
        setTodayError("Today's summary could not be loaded.");
      });
  }, []);

  const pending = useMemo(() => {
    const items = (data?.pending ?? []).filter((item) => feedEventLine(item));
    return [...items].sort((a, b) => kesStake(b) - kesStake(a));
  }, [data?.pending]);

  const waiting = (data?.events ?? []).filter((e) => e.approval_card_title?.toLowerCase().includes("waiting"));

  const showSetup = setup && !setup.all_done && (!today?.has_sales || pending.length === 0);
  const feedReady = Boolean(data);

  return (
    <OwnerShell title="Home"><HistoricalReport compact />
      {error && <p className="text-sm text-red-300">{error}</p>}
      {todayError && <p className="text-sm text-red-300">{todayError}</p>}
      {!feedReady && !error && <p className="text-sm text-zinc-500">Loading decisions…</p>}
      <div className="owner-premium-stack">
          <div className="owner-glass-panel flex flex-wrap items-baseline justify-between gap-2 px-4 py-3">
            <TodaySummary today={today} failed={Boolean(todayError)} />
          </div>

          <h2 className="owner-label">Needs you</h2>
          {!feedReady ? (
            <p className="text-sm text-zinc-400">Loading what needs you…</p>
          ) : pending.length === 0 ? (
            <p className="text-sm text-zinc-400">
              {data?.attention?.sentence || "Nothing needs you right now."}
            </p>
          ) : (
            <ul className="space-y-3">
              {pending.map((item: FeedEvent) => (
                <li key={`${item.kind}-${item.id}`}>
                  <Link href={`/eleven/decisions/${item.kind}/${item.id}`} className="block">
                    {item.approval_card_title ? (
                      <ApprovalCard item={item} />
                    ) : (
                      <DecisionButton item={item} />
                    )}
                  </Link>
                </li>
              ))}
            </ul>
          )}

          {feedReady && waiting.length > 0 && (
            <>
              <h2 className="owner-label mt-4">Waiting on others</h2>
              <ul className="space-y-2 text-sm text-zinc-300">
                {waiting.slice(0, 8).map((item) => (
                  <li key={`wait-${item.kind}-${item.id}`} className="owner-glass-panel px-3 py-2">
                    {feedEventLine(item)}
                  </li>
                ))}
              </ul>
            </>
          )}

          <h2 className="owner-label mt-4">Done today</h2>
          <p className="text-sm text-zinc-300">{done?.summary ?? done?.empty ?? "—"}</p>

          {showSetup && (
            <>
              <h2 className="owner-label mt-4">Get started</h2>
              <ul className="space-y-2">
                {setup.steps.filter((s) => !s.done).map((step) => (
                  <li key={step.id}>
                    <Link href={step.href} className="owner-oat-highlight block px-3 py-3 text-sm">
                      {step.label}
                    </Link>
                  </li>
                ))}
              </ul>
            </>
          )}
        </div>
    </OwnerShell>
  );
}

function TodaySummary({ today, failed }: { today: Today | null; failed?: boolean }) {
  if (failed) return <p className="text-sm text-red-300">Could not load today&apos;s sales.</p>;
  if (!today) return <p className="text-sm text-zinc-400">Loading today…</p>;
  if (!today.has_sales) {
    return (
      <>
        <p className="text-lg text-zinc-100">No paid tickets recorded today</p>
        {today.history ? <div className="w-full space-y-1 text-sm">
          <p>{formatKes(today.history.kes)} from {today.history.tickets} recorded tickets</p>
          <p className="text-xs text-zinc-400">{today.history.first} to {today.history.last} · paid orders</p>
          <div className="flex flex-wrap gap-4 pt-2 text-sm underline"><Link href="/eleven/money/pnl">Monthly P&amp;L</Link><Link href="/eleven/stock/prep">Prep plan</Link><Link href="/eleven/money/bills">Bill Radar</Link></div>
        </div> : <p className="text-xs text-zinc-400">{today.empty_sales}</p>}
      </>
    );
  }
  return (
    <>
      <p className="text-lg text-zinc-100">
        Today&apos;s sales: {formatKes(today.sales_kes)} · {today.tickets} tickets
      </p>
      <p className="text-sm text-zinc-400">
        Cash expected at close: {formatKes(today.cash_expected_kes)}
        {today.cash_expected_note ? ` — ${today.cash_expected_note}` : ""}
      </p>
    </>
  );
}

function DecisionButton({ item }: { item: FeedEvent }) {
  return (
    <div className="owner-oat-highlight flex min-h-11 items-center px-3 text-[0.9375rem] text-[var(--text)]">
      {feedEventLine(item)}
    </div>
  );
}