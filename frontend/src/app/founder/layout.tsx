"use client";

import NotificationBell from "@/components/NotificationBell";
import { useAuth } from "@/context/AuthContext";
import { useRouter } from "next/navigation";
import { useEffect } from "react";

export default function FounderLayout({ children }: { children: React.ReactNode }) {
  const { user, isLoading } = useAuth();
  const router = useRouter();

  useEffect(() => {
    if (isLoading) return;
    if (!user) router.replace("/login");
  }, [user, isLoading, router]);

  if (isLoading || !user) {
    return (
      <p role="status" className="owner-glass-theme min-h-screen p-6 text-zinc-300">
        Checking founder access…
      </p>
    );
  }

  if (!user.is_founder) {
    return (
      <p role="status" className="owner-glass-theme min-h-screen p-6 text-zinc-300">
        Not found.
      </p>
    );
  }

  return (
    <div className="owner-glass-theme min-h-screen">
      <header className="flex items-center justify-between border-b border-white/10 px-4 py-3">
        <div>
          <p className="text-sm font-medium text-zinc-200">LEVIII · Founder</p>
          <p className="text-xs text-zinc-500">Read-only across restaurants · resolve screen problems</p>
        </div>
        <NotificationBell ownerHome="/founder" />
      </header>
      <main className="mx-auto max-w-4xl p-4">{children}</main>
    </div>
  );
}
