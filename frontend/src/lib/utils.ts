import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export function timeAgo(iso: string): string {
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return new Date(iso).toLocaleDateString();
}

/** One-line human summary of a search's parameters. */
export function describeSearch(kind: string, params: Record<string, unknown>): string {
  if (kind === "description") return `“${String(params.description ?? "")}”`;
  return (["title", "company", "location", "keywords"] as const)
    .filter((k) => params[k])
    .map((k) => `${k}: ${String(params[k])}`)
    .join(" · ");
}
