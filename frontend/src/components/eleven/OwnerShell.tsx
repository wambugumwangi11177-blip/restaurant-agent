"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useAuth } from "@/context/AuthContext";
import { Home, Wallet, Package, MoreHorizontal, MessageCircle } from "lucide-react";
import NotificationBell from "@/components/NotificationBell";
import "@/styles/owner-glass.css";

const NAV = [
  { href: "/eleven", label: "Home", icon: Home, match: (p: string) => p === "/eleven", center: false },
  { href: "/eleven/money", label: "Money", icon: Wallet, match: (p: string) => p.startsWith("/eleven/money"), center: false },
  { href: "/eleven/ask", label: "Ask OS", icon: MessageCircle, match: (p: string) => p.startsWith("/eleven/ask"), center: true },
  { href: "/eleven/stock", label: "Stock", icon: Package, match: (p: string) => p.startsWith("/eleven/stock"), center: false },
  {
    href: "/eleven/more",
    label: "More",
    icon: MoreHorizontal,
    match: (p: string) =>
      p.startsWith("/eleven/more") ||
      p.startsWith("/eleven/team") ||
      ["/eleven/dishes", "/eleven/sales-dishes", "/eleven/cash-check", "/eleven/staff", "/eleven/settings", "/eleven/reports", "/eleven/alerts", "/eleven/approvals", "/eleven/activity", "/eleven/deliveries", "/eleven/import", "/eleven/settings/team-rules"].some(
        (x) => p.startsWith(x),
      ),
    center: false,
  },
] as const;

export default function OwnerShell({
  title,
  children,
}: {
  title: string;
  children: React.ReactNode;
}) {
  const pathname = usePathname() ?? "";
  const { user } = useAuth();
  const siteName = user?.restaurant_name?.trim() || user?.tenant_name?.trim() || "Your restaurant";
  const initial = (siteName[0] || "R").toUpperCase();

  return (
    <div className="owner-glass-theme owner-desktop-nav">
      <header className="owner-glass-panel owner-shell-header flex max-w-3xl items-center justify-between rounded-full px-5 py-3 md:ml-6 md:mr-auto md:w-auto md:max-w-3xl">
        <div className="min-w-0">
          <p className="truncate text-[10px] uppercase tracking-wide text-zinc-500">{siteName}</p>
          <h1 className="min-w-0 truncate pl-0.5 text-lg text-[var(--text)]">{title}</h1>
        </div>
        <div className="flex items-center gap-2">
          <NotificationBell ownerHome="/eleven" />
          <Link
            href="/eleven/settings"
            className="flex h-9 w-9 items-center justify-center rounded-full border border-[var(--border)] bg-[var(--accent)] text-xs font-bold text-[var(--bg)]"
            aria-label="Settings"
          >
            {initial}
          </Link>
        </div>
      </header>
      <main className="owner-main-pad mx-auto max-w-3xl px-4 py-4 md:px-6 md:pb-4">{children}</main>

      <nav
        aria-label="Main"
        className="owner-glass-panel owner-nav owner-nav-desktop fixed left-1/2 z-50 flex h-[72px] w-[calc(100%-24px)] max-w-[420px] -translate-x-1/2 items-center justify-around rounded-full px-2 md:left-4 md:h-auto md:w-[88px] md:max-w-none md:translate-x-0 md:flex-col md:gap-2 md:py-4"
      >
        {NAV.map(({ href, label, icon: Icon, match, center }) => {
          const active = match(pathname);
          return (
            <Link
              key={href}
              href={href}
              className={`flex min-h-11 min-w-[52px] flex-col items-center justify-center gap-0.5 rounded-full text-[10px] font-medium md:min-w-0 md:w-full ${
                active ? "text-[var(--text)]" : "text-zinc-400"
              } ${center ? "-mt-5 md:mt-0" : ""}`}
            >
              <span
                className={`flex items-center justify-center rounded-full ${
                  center
                    ? `h-14 w-14 border border-[var(--border)] bg-[var(--accent)] text-[var(--bg)] shadow-lg ${active ? "ring-2 ring-zinc-200/30" : ""}`
                    : `h-10 w-10 ${active ? "nav-pill-active" : ""}`
                }`}
              >
                <Icon size={center ? 26 : 22} strokeWidth={1.75} />
              </span>
              <span className="md:hidden">{label}</span>
            </Link>
          );
        })}
      </nav>
    </div>
  );
}
