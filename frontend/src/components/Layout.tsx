import { Send } from "lucide-react";
import { NavLink, Outlet } from "react-router";
import { cn } from "@/lib/utils";
import { QuotaBadge } from "./QuotaBadge";

const nav = [
  { to: "/", label: "Search", end: true },
  { to: "/people", label: "People", end: false },
  { to: "/profile", label: "Profile", end: true },
];

export function Layout() {
  return (
    <div className="min-h-screen">
      <header className="sticky top-0 z-10 border-b border-zinc-200 bg-white/80 backdrop-blur">
        <div className="mx-auto flex h-14 max-w-6xl items-center gap-6 px-6">
          <NavLink to="/" className="flex items-center gap-2 font-semibold text-zinc-900">
            <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-brand-600 text-white">
              <Send className="h-3.5 w-3.5" />
            </span>
            Outreach
          </NavLink>
          <nav className="flex gap-1">
            {nav.map((n) => (
              <NavLink key={n.to} to={n.to} end={n.end}
                className={({ isActive }) => cn("rounded-md px-3 py-1.5 text-sm font-medium",
                  isActive ? "bg-zinc-100 text-zinc-900" : "text-zinc-500 hover:text-zinc-900")}>
                {n.label}
              </NavLink>
            ))}
          </nav>
          <div className="ml-auto">
            <QuotaBadge />
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-6xl px-6 py-8">
        <Outlet />
      </main>
    </div>
  );
}
