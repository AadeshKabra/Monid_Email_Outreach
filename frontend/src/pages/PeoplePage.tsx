import { CheckCircle2, ChevronLeft, ChevronRight, ExternalLink, FileText, Search as SearchIcon } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import type { Person } from "@/api/client";
import { usePeople, usePeopleStats, type PeopleFilter } from "@/api/hooks";
import { Badge, Button, Card, Input, Segmented, Spinner } from "@/components/ui";
import { timeAgo } from "@/lib/utils";

const PAGE_SIZE = 25;
const FILTERS: { value: PeopleFilter; label: string }[] = [
  { value: "all", label: "All" },
  { value: "has_email", label: "Has email" },
  { value: "not_contacted", label: "Not contacted" },
  { value: "contacted", label: "Contacted" },
];

function EmailStatus({ p }: { p: Person }) {
  if (p.email_status === "found") return <span className="truncate text-zinc-700">{p.email}</span>;
  if (p.email_status === "pending") return <span className="flex items-center gap-1.5 text-xs text-zinc-500"><Spinner className="h-3 w-3" /> looking up</span>;
  if (p.email_status === "not_found") return <span className="text-xs text-zinc-400">none found</span>;
  if (p.email_status === "error") return <span className="text-xs text-red-600">lookup failed</span>;
  return <span className="text-xs text-zinc-400">not looked up</span>;
}

function Stat({ label, value }: { label: string; value?: number }) {
  return (
    <Card className="px-4 py-3">
      <p className="text-xs text-zinc-500">{label}</p>
      <p className="mt-0.5 text-2xl font-semibold tabular-nums">{value ?? "–"}</p>
    </Card>
  );
}

export function PeoplePage() {
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const filter = (params.get("filter") as PeopleFilter) || "all";
  const page = Number(params.get("page") || 0);
  const [q, setQ] = useState(params.get("q") ?? "");

  // Debounce the search box into the URL (so the view survives reloads and Back).
  useEffect(() => {
    const t = setTimeout(() => {
      if ((params.get("q") ?? "") !== q) update({ q, page: "0" });
    }, 300);
    return () => clearTimeout(t);
  }, [q]); // eslint-disable-line react-hooks/exhaustive-deps

  /** Functional update: always starts from the current URL, never a stale render's copy. */
  function update(changes: Record<string, string>) {
    setParams((prev) => {
      const next = new URLSearchParams(prev);
      for (const [k, v] of Object.entries(changes)) {
        if (v && !(k === "page" && v === "0") && !(k === "filter" && v === "all")) next.set(k, v);
        else next.delete(k);
      }
      return next;
    }, { replace: true });
  }

  const { data, isLoading, isFetching } = usePeople(params.get("q") ?? "", filter, page, PAGE_SIZE);
  const { data: stats } = usePeopleStats();
  const pages = data ? Math.max(1, Math.ceil(data.total / PAGE_SIZE)) : 1;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">People</h1>
        <p className="mt-1 text-sm text-zinc-500">Everyone you've found, across all searches.</p>
      </div>

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Stat label="People found" value={stats?.total} />
        <Stat label="With an email" value={stats?.with_email} />
        <Stat label="With drafts" value={stats?.with_drafts} />
        <Stat label="Contacted" value={stats?.contacted} />
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <div className="relative w-full max-w-xs">
          <SearchIcon className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-zinc-400" />
          <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Name, company, title or email"
            className="pl-8" aria-label="Filter people" />
        </div>
        <Segmented value={filter} onChange={(v) => update({ filter: v, page: "0" })} options={FILTERS} />
        {isFetching && !isLoading && <Spinner />}
      </div>

      {isLoading ? <Spinner className="mx-auto h-6 w-6" /> : !data?.items.length ? (
        <Card className="p-10 text-center text-sm text-zinc-500">
          {data?.total === 0 && !params.get("q") && filter === "all"
            ? <>No one yet. <Link to="/" className="font-medium text-brand-600 hover:underline">Run a search</Link> to find people.</>
            : "No one matches this filter."}
        </Card>
      ) : (
        <>
          <Card className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-zinc-200 bg-zinc-50 text-xs font-medium text-zinc-500">
                <tr>
                  <th className="px-4 py-2.5">Person</th>
                  <th className="px-4 py-2.5">Company</th>
                  <th className="px-4 py-2.5">Email</th>
                  <th className="px-4 py-2.5">Drafts</th>
                  <th className="px-4 py-2.5">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-zinc-100">
                {data.items.map((p) => (
                  <tr key={p.id} onClick={() => navigate(`/people/${p.id}`)}
                    className="cursor-pointer align-top hover:bg-zinc-50">
                    <td className="px-4 py-3">
                      <div className="flex items-center gap-1.5 font-medium text-zinc-900">
                        <Link to={`/people/${p.id}`} onClick={(e) => e.stopPropagation()} className="hover:underline">
                          {p.name ?? "Unknown"}
                        </Link>
                        {p.linkedin_url && (
                          <a href={p.linkedin_url} target="_blank" rel="noreferrer" onClick={(e) => e.stopPropagation()}
                            title="Open LinkedIn profile" className="text-zinc-400 hover:text-brand-600">
                            <ExternalLink className="h-3.5 w-3.5" />
                          </a>
                        )}
                      </div>
                      <div className="text-xs text-zinc-500">{p.title}</div>
                    </td>
                    <td className="px-4 py-3 text-zinc-700">{p.company}</td>
                    <td className="max-w-56 px-4 py-3"><EmailStatus p={p} /></td>
                    <td className="px-4 py-3">
                      {p.draft_count ? (
                        <span className="flex items-center gap-1 text-zinc-600"><FileText className="h-3.5 w-3.5" />{p.draft_count}</span>
                      ) : <span className="text-zinc-300">–</span>}
                    </td>
                    <td className="px-4 py-3">
                      {p.contacted_at ? (
                        <Badge tone="green"><CheckCircle2 className="h-3 w-3" />{p.contacted_via} · {timeAgo(p.contacted_at)}</Badge>
                      ) : <span className="text-xs text-zinc-400">not contacted</span>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Card>
          <div className="flex items-center justify-between text-sm text-zinc-500">
            <span>{data.total} {data.total === 1 ? "person" : "people"}</span>
            {pages > 1 && (
              <div className="flex items-center gap-2">
                <Button variant="outline" size="sm" disabled={page === 0} onClick={() => update({ page: String(page - 1) })}>
                  <ChevronLeft className="h-3.5 w-3.5" /> Prev
                </Button>
                <span className="tabular-nums">{page + 1} / {pages}</span>
                <Button variant="outline" size="sm" disabled={page >= pages - 1} onClick={() => update({ page: String(page + 1) })}>
                  Next <ChevronRight className="h-3.5 w-3.5" />
                </Button>
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );
}
