import { CheckCircle2, ExternalLink, Mail, PenLine } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import type { Person } from "@/api/client";
import { useEnrich, useUsage } from "@/api/hooks";
import { EmailCell } from "./EmailCell";
import { Button, buttonVariants, Card } from "./ui";

export function ResultsTable({ people, searchId }: { people: Person[]; searchId: string }) {
  const enrich = useEnrich(searchId);
  const { data: usage } = useUsage();
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [inFlight, setInFlight] = useState<Set<string>>(new Set());
  const [errors, setErrors] = useState<Record<string, string>>({});

  const lookable = people.filter((p) => p.email_status === "unknown" && p.linkedin_url);
  const chosen = lookable.filter((p) => selected.has(p.id));
  const remaining = usage?.tools.email_lookup.remaining ?? Infinity;

  async function find(ids: string[], force = false) {
    setInFlight((s) => new Set([...s, ...ids]));
    // Started one after another; the backend spaces the actual Monid calls ~21 s apart.
    for (const personId of ids) {
      try {
        await enrich.mutateAsync({ personId, force });
        setErrors(({ [personId]: _, ...rest }) => rest);
      } catch (e) {
        setErrors((x) => ({ ...x, [personId]: (e as Error).message }));
      } finally {
        setInFlight((s) => { const n = new Set(s); n.delete(personId); return n; });
      }
    }
    setSelected(new Set());
  }

  const toggle = (id: string) => setSelected((s) => {
    const n = new Set(s);
    if (n.has(id)) n.delete(id); else n.add(id);
    return n;
  });
  const allChosen = lookable.length > 0 && chosen.length === lookable.length;

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-zinc-500">
          {people.length} {people.length === 1 ? "person" : "people"}
          {lookable.length > 0 && <> · tick the ones you want, then find their emails</>}
        </p>
        {lookable.length > 0 && (
          <Button size="sm" disabled={chosen.length === 0 || chosen.length > remaining}
            onClick={() => find(chosen.map((p) => p.id))}
            title={chosen.length > remaining ? `Only ${remaining} lookups left today` : undefined}>
            <Mail className="h-3.5 w-3.5" /> Find emails for {chosen.length || "selected"}
          </Button>
        )}
      </div>

      <Card className="overflow-x-auto">
        <table className="w-full text-left text-sm">
          <thead className="border-b border-zinc-200 bg-zinc-50 text-xs font-medium text-zinc-500">
            <tr>
              <th className="w-10 px-4 py-2.5">
                <input type="checkbox" aria-label="Select all" checked={allChosen} disabled={!lookable.length}
                  onChange={() => setSelected(allChosen ? new Set() : new Set(lookable.map((p) => p.id)))} />
              </th>
              <th className="px-4 py-2.5">Person</th>
              <th className="px-4 py-2.5">Company</th>
              <th className="px-4 py-2.5">Location</th>
              <th className="px-4 py-2.5">Email</th>
              <th className="px-4 py-2.5" />
            </tr>
          </thead>
          <tbody className="divide-y divide-zinc-100">
            {people.map((p) => {
              const canPick = p.email_status === "unknown" && !!p.linkedin_url;
              return (
                <tr key={p.id} className="align-top hover:bg-zinc-50/60">
                  <td className="px-4 py-3">
                    <input type="checkbox" aria-label={`Select ${p.name}`} disabled={!canPick}
                      checked={selected.has(p.id)} onChange={() => toggle(p.id)} />
                  </td>
                  <td className="px-4 py-3">
                    <div className="flex items-center gap-1.5 font-medium text-zinc-900">
                      {p.name ?? "Unknown"}
                      {p.linkedin_url && (
                        <a href={p.linkedin_url} target="_blank" rel="noreferrer" title="Open LinkedIn profile"
                          className="text-zinc-400 hover:text-brand-600"><ExternalLink className="h-3.5 w-3.5" /></a>
                      )}
                      {p.contacted_at && (
                        <span title={`Contacted via ${p.contacted_via}`}><CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" /></span>
                      )}
                    </div>
                    <div className="text-xs text-zinc-500">{p.title}</div>
                  </td>
                  <td className="px-4 py-3 text-zinc-700">{p.company}</td>
                  <td className="px-4 py-3 text-zinc-500">{p.location}</td>
                  <td className="px-4 py-3">
                    <EmailCell person={p} busy={inFlight.has(p.id)} error={errors[p.id]}
                      onFind={(force) => find([p.id], force)} />
                  </td>
                  <td className="px-4 py-3 text-right">
                    <Link to={`/people/${p.id}`} className={buttonVariants({ variant: "outline", size: "sm" })}>
                      <PenLine className="h-3.5 w-3.5" /> Draft
                    </Link>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </Card>
    </div>
  );
}
