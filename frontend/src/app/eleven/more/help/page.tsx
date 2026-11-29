"use client";

import { useEffect, useState } from "react";
import OwnerShell from "@/components/eleven/OwnerShell";
import api from "@/lib/api";
import { getErrorMessage } from "@/lib/errors";

const FALLBACK = `Home — today's sales, what needs your OK, what you're waiting on, done today.
Money — sales, costs, bills, dishes, cash.
Stock — levels, reorder, handovers, suppliers, prep for the kitchen.
More — team, alerts, handovers, help, sign out.
Settings — reports schedule, targets, connections.
Ask OS — ask about any page or your live numbers in plain English.`;

export default function HelpPage() {
  const [text, setText] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    api
      .get<{ pages?: string }>("/api/v1/eleven/help")
      .then((r) => {
        const body = r.data?.pages;
        setText(typeof body === "string" && body.trim() ? body : FALLBACK);
      })
      .catch((err) => {
        setError(getErrorMessage(err, "Help could not be loaded."));
        setText(FALLBACK);
      })
      .finally(() => setLoading(false));
  }, []);

  return (
    <OwnerShell title="Help">
      {loading && <p className="text-sm text-zinc-400">Loading…</p>}
      {error && <p className="text-sm text-amber-200">{error}</p>}
      <pre className="whitespace-pre-wrap text-sm text-zinc-300">{text}</pre>
    </OwnerShell>
  );
}