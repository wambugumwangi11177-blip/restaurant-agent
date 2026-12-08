"use client";

import { useEffect, useState } from "react";
import { usePathname } from "next/navigation";
import api from "@/lib/api";

type Row = { dish: string; date: string; ingredients: { ingredient: string; quantity: number; issue_qty: number; unit: string; kitchen_has?: number }[] };

export default function PrepListPage() {
  const pathname = usePathname() ?? "";
  const [data, setData] = useState<{ date: string; replay?: boolean; sample_dates?: string[]; rows: Row[]; message?: string } | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api
      .get("/api/v1/store/prep/list", { headers: { "Cache-Control": "no-cache" }, params: { _: Date.now() } })
      .then((r) => setData(r.data))
      .catch((err: unknown) => {
        const detail = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail;
        if (detail === "questionnaire_required") {
          setError("Finish the setup questions first. Prep quantities appear after Jack names dishes and handovers.");
          return;
        }
        setError(typeof detail === "string" ? detail : "Prep list could not load.");
      });
  }, [pathname]);

  if (error) return <p className="text-sm text-red-300">{error}</p>;
  if (!data) return <p className="text-sm text-zinc-400">Loading prep list…</p>;

  return (
    <section className="owner-glass-panel space-y-3 rounded-3xl p-4">
      <h1 className="text-lg font-semibold">{data.replay ? "Historical prep replay" : "Prep"} for {data.date}</h1>
      <p className="text-sm text-zinc-400">Expected paid servings × recipe quantity, adjusted for yield. Check physical kitchen stock before issuing. Compared service dates: {data.sample_dates?.join(", ") || "none"}.</p>
      {data.message && data.rows.length === 0 ? (
        <p className="text-sm text-zinc-300">{data.message}</p>
      ) : data.rows.length === 0 ? (
        <p className="text-sm text-zinc-300">Add recipes and dated sales to see prep quantities.</p>
      ) : (
        <ul className="space-y-3">
          {data.rows.map((row) => (
            <li key={row.dish} className="rounded-2xl border border-white/10 bg-black/30 p-3 text-sm">
              <p className="font-medium text-zinc-200">{row.dish}</p>
              <ul className="mt-2 space-y-1 text-zinc-400">
                {row.ingredients
                  .filter((ing) => ing.issue_qty > 0)
                  .map((ing) => (
                  <li key={ing.ingredient}>
                    Plan {ing.issue_qty} {ing.unit} {ing.ingredient}
                    {ing.kitchen_has != null && ing.kitchen_has > 0 ? ` (kitchen has ${ing.kitchen_has})` : ""}
                  </li>
                ))}
              </ul>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}