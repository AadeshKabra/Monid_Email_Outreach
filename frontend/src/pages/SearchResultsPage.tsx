import { ArrowLeft, RotateCw } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import type { SearchCreate } from "@/api/client";
import { useCreateSearch, useSearch } from "@/api/hooks";
import { ResultsTable } from "@/components/ResultsTable";
import { Alert, Badge, Button, Card, Spinner } from "@/components/ui";
import { describeSearch } from "@/lib/utils";

function useElapsed(since: string | undefined, active: boolean) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    if (!active) return;
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, [active]);
  return since ? Math.max(0, Math.round((now - new Date(since).getTime()) / 1000)) : 0;
}

export function SearchResultsPage() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const { data: search, error, isLoading } = useSearch(id);
  const rerun = useCreateSearch();
  const active = search?.status === "queued" || search?.status === "running";
  const elapsed = useElapsed(search?.created_at, active);

  if (isLoading) return <Spinner className="mx-auto mt-20 h-6 w-6" />;
  if (error || !search) return <Alert title="Search not found">{error?.message}</Alert>;

  const again = () =>
    rerun.mutate({ kind: search.kind, ...search.params } as SearchCreate,
      { onSuccess: (r) => navigate(`/searches/${r.search.id}`) });

  return (
    <div className="space-y-6">
      <div>
        <Link to="/" className="inline-flex items-center gap-1 text-sm text-zinc-500 hover:text-zinc-900">
          <ArrowLeft className="h-4 w-4" /> New search
        </Link>
        <div className="mt-3 flex flex-wrap items-center gap-3">
          <h1 className="text-xl font-semibold tracking-tight">{describeSearch(search.kind, search.params)}</h1>
          <Badge tone={search.kind === "linkedin" ? "brand" : "neutral"}>
            {search.kind === "linkedin" ? "LinkedIn filters" : "Described"}
          </Badge>
        </div>
      </div>

      {active && (
        <Card className="flex items-center gap-4 p-6">
          <Spinner className="h-6 w-6 text-brand-500" />
          <div>
            <p className="font-medium">{search.status === "queued" ? "Waiting for a free slot…" : "Searching…"} <span className="tabular-nums text-zinc-400">{elapsed}s</span></p>
            <p className="text-sm text-zinc-500">
              {search.kind === "linkedin" ? "LinkedIn searches usually take 10–20 seconds." : "Described searches usually take about a minute."} You can leave this page; results are saved.
            </p>
          </div>
        </Card>
      )}

      {search.status === "failed" && (
        <Alert title="The search failed" action={
          <Button variant="outline" size="sm" onClick={again} loading={rerun.isPending}>
            <RotateCw className="h-3.5 w-3.5" /> Try again
          </Button>}>
          {search.error ?? search.job?.error ?? "Unknown error"}
        </Alert>
      )}

      {search.status === "done" && (search.people.length ? (
        <ResultsTable people={search.people} searchId={search.id} />
      ) : (
        <Alert tone="amber" title="No one matched">Try fewer filters, or drop the keywords first.</Alert>
      ))}
    </div>
  );
}
