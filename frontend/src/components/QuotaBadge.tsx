import { Gauge } from "lucide-react";
import { useUsage } from "@/api/hooks";
import { cn } from "@/lib/utils";

const LABELS = {
  linkedin_search: "LinkedIn searches",
  description_search: "Described searches",
  email_lookup: "Email lookups",
} as const;

/** Shows today's free Monid quota; hover/focus for the per-tool breakdown. */
export function QuotaBadge() {
  const { data } = useUsage();
  if (!data) return null;
  const emails = data.tools.email_lookup;
  const low = emails.remaining <= 5;
  const resets = new Date(data.resets_at_utc).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });

  return (
    <div className="group relative">
      <button type="button"
        className={cn("flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-medium",
          low ? "border-amber-300 bg-amber-50 text-amber-800" : "border-zinc-200 bg-white text-zinc-700")}>
        <Gauge className="h-3.5 w-3.5" />
        {emails.remaining} email lookups left today
      </button>
      <div className="invisible absolute right-0 top-full z-20 mt-2 w-64 rounded-lg border border-zinc-200 bg-white p-3 text-xs shadow-lg opacity-0 transition group-hover:visible group-hover:opacity-100 group-focus-within:visible group-focus-within:opacity-100">
        <p className="mb-2 font-medium text-zinc-900">Free Monid quota (today)</p>
        {(Object.keys(LABELS) as (keyof typeof LABELS)[]).map((k) => (
          <div key={k} className="flex justify-between py-0.5 text-zinc-600">
            <span>{LABELS[k]}</span>
            <span className="tabular-nums">{data.tools[k].used} / {data.tools[k].limit}</span>
          </div>
        ))}
        <p className="mt-2 text-zinc-400">Resets at {resets} (midnight UTC). Counts only calls made from this app.</p>
      </div>
    </div>
  );
}
