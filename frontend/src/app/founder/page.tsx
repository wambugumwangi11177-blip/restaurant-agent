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
  staff: StaffRow[];
};

export default function FounderHomePage() {
  const [rows, setRows] = useState<RestaurantRow[]>([]);
  const [error, setError] = useState("");

  useEffect(() => {
    api
      .get("/api/v1/founder/restaurants")
      .then((r) => setRows(r.data.restaurants ?? []))
      .catch(() => setError("Could not load restaurants."));
  }, []);

  if (error) return <p className="text-sm text-red-300">{error}</p>;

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