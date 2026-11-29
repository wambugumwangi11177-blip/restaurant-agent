"use client";

import { useAuth } from "@/context/AuthContext";
import { tierHome, type StaffTier } from "@/lib/permissions";
import { useRouter } from "next/navigation";
import { useEffect } from "react";

export default function ElevenLayout({ children }: { children: React.ReactNode }) {
  const { user, isLoading } = useAuth();
  const router = useRouter();
  const ownerRole = user?.role === "admin" || user?.role === "superadmin";
  const ownerTier = user?.staff_role === "owner";
  const allowed = ownerRole && ownerTier && !user?.is_founder;

  useEffect(() => {
    if (isLoading) return;
    if (!user) router.replace("/login");
    else if (user.is_founder) router.replace("/founder");
    else if (!ownerRole || !ownerTier) router.replace(tierHome(user.staff_role as StaffTier | null));
    else if (!allowed) router.replace("/login");
  }, [user, isLoading, ownerRole, ownerTier, allowed, router]);

  if (isLoading || !allowed) {
    return (
      <p role="status" className="owner-glass-theme p-6 text-zinc-300">
        Checking account access…
      </p>
    );
  }
  return children;
}
