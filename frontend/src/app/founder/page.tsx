"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import api from "@/lib/api";

type StaffRow = {
  email: string;
  staff_role: string | null;
  account_done: boolean;
  questions_done: boolean;
  recipes_done: boolean;
  opening_stock_done: boolean;
  all_done: boolean;
  last_active_at: string | null;
};

type RestaurantRow = {
  id: number;
  name: string;
  tenant_name: string | null;
  today: {
    deliveries: number;
    handovers: number;
    closes: number;
    open_problems: number;
  };
  on_file?: {
    deliveries: number;
    handovers: number;
    closes: number;
  };
  staff: StaffRow[];
};

export default function FounderHomePage() {
  const [rows, setRows] = useState<RestaurantRow[]>([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    api
      .get("/api/v1/founder/restaurants")
      .then((r) => {
        if (!cancelled) setRows(r.data.restaurants ?? []);
      })
      .catch((err: { response?: { status?: number } }) => {
        if (!cancelled) {
          const status = err.response?.status;
          setError(status ? `Could not load restaurants (HTTP ${status}).` : "Could not load restaurants.");
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  if (loading) return <p className="text-sm text-zinc-400">Loading…</p>;
  if (error) return <p className="text-sm text-red-300">{error}</p>;
  if (rows.length === 0) {
    return <p className="text-sm text-zinc-400">No restaurants on the platform yet.</p>;
  }

  return (
    <div className="space-y-4">
      <h1 className="text-xl font-light text-zinc-100">Client restaurants</h1>
      <ul className="space-y-3">
        {rows.map((row) => (
          <li key={row.id} className="owner-glass-panel rounded-2xl p-4">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <Link href={`/founder/${row.id}`} className="text-base font-medium text-[var(--accent)] hover:underline">
                {row.name || "Restaurant"} · {row.tenant_name}
              </Link>
              {row.today.open_problems > 0 && (
                <span className="text-xs font-medium text-amber-300">{row.today.open_problems} open problems</span>
              )}
            </div>
            <p className="mt-2 text-sm text-zinc-400">
              Today: {row.today.deliveries} deliveries · {row.today.handovers} handovers · {row.today.closes} closes
            </p>
            {row.on_file && (row.on_file.deliveries + row.on_file.handovers + row.on_file.closes) > 0 && (
              <p className="mt-1 text-sm text-zinc-300">
                On file: {row.on_file.deliveries} deliveries · {row.on_file.handovers} handovers · {row.on_file.closes} closes
              </p>
            )}
            <ul className="mt-3 space-y-1 text-xs text-zinc-500">
              {row.staff.slice(0, 6).map((s) => (
                <li key={s.email}>
                  {s.email} — {s.all_done ? "setup done" : "in progress"} ({[
                    s.account_done && "account",
                    s.questions_done && "questions",
                    s.recipes_done && "recipes",
                    s.opening_stock_done && "stock",
                  ]
                    .filter(Boolean)
                    .join(", ") || "starting"})
                </li>
              ))}
            </ul>
          </li>
        ))}
      </ul>
    </div>
  );
}