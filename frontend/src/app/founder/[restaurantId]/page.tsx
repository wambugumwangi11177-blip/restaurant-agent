"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import api from "@/lib/api";

type Problem = {
  id: number;
  person_name: string;
  screen: string;
  message: string;
  kind: string;
  status_code: number | null;
  resolved: boolean;
  time: string;
};

type Event = {
  id: number;
  person_name: string;
  label: string;
  summary: string;
  time: string;
  needs_attention: boolean;
};

type Activity = {
  problems: Problem[];
  events: Event[];
  people: { id: number; name: string }[];
};

export default function FounderRestaurantPage() {
  const params = useParams();
  const restaurantId = String(params.restaurantId);
  const [activity, setActivity] = useState<Activity | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState<number | null>(null);

  const load = useCallback(() => {
    setError("");
    api
      .get(`/api/v1/founder/restaurants/${restaurantId}/team-activity`, { params: { limit: 40 } })
      .then((r) => setActivity(r.data))
      .catch((err: { response?: { status?: number; data?: { detail?: string } } }) => {
        const detail = err.response?.data?.detail;
        const status = err.response?.status;
        if (status && detail) setError(`Error ${status}: ${detail}`);
        else if (status) setError(`Could not load team activity (HTTP ${status}).`);
        else setError("Could not load team activity.");
      });
  }, [restaurantId]);

  useEffect(() => {
    load();
  }, [load]);

  async function resolveProblem(id: number) {
    setBusy(id);
    try {
      await api.post(`/api/v1/founder/problems/${id}/resolve`);
      load();
    } finally {
      setBusy(null);
    }
  }

  if (error) return <p className="text-sm text-red-300">{error}</p>;
  if (!activity) return <p className="text-sm text-zinc-400">Loading…</p>;

  return (
    <div className="space-y-4">
      <Link href="/founder" className="text-sm text-zinc-400 hover:underline">
        ← All restaurants
      </Link>
      <h1 className="text-xl font-light text-zinc-100">Team activity</h1>

      <section className="owner-glass-panel rounded-2xl p-4">
        <h2 className="text-lg font-light">Problems</h2>
        {activity.problems.length === 0 ? (
          <p className="mt-2 text-sm text-zinc-400">No problems reported.</p>
        ) : (
          <ul className="mt-3 divide-y divide-white/10">
            {activity.problems.map((p) => (
              <li key={p.id} className="py-3 text-sm">
                <p className="font-medium text-zinc-200">
                  {p.person_name} · {p.screen}
                </p>
                <p className="text-zinc-400">{p.message}</p>
                <p className="text-xs text-zinc-500">{p.time}</p>
                {!p.resolved ? (
                  <button
                    type="button"
                    disabled={busy === p.id}
                    className="leviii-btn-primary mt-2 px-3 py-1.5 text-xs"
                    onClick={() => void resolveProblem(p.id)}
                  >
                    Mark resolved
                  </button>
                ) : (
                  <p className="mt-1 text-xs text-zinc-500">Resolved</p>
                )}
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="owner-glass-panel rounded-2xl p-4">
        <h2 className="text-lg font-light">Recent activity</h2>
        {activity.events.length === 0 ? (
          <p className="mt-2 text-sm text-zinc-400">No handovers, deliveries, closes, or expenses on record yet.</p>
        ) : (
          <ul className="mt-3 space-y-2 text-sm text-zinc-300">
            {activity.events.map((e) => (
              <li key={e.id} className={e.needs_attention ? "text-amber-200" : ""}>
                <span className="text-zinc-500">{e.time}</span> {e.person_name}: {e.summary || e.label}
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}