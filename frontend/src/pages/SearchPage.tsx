import { ChevronRight } from "lucide-react";
import { Link } from "react-router";
import { useProfile, useSearches } from "@/api/hooks";
import { SearchForm } from "@/components/SearchForm";
import { Alert, Badge, Card, Spinner } from "@/components/ui";
import { describeSearch, timeAgo } from "@/lib/utils";

const STATUS_TONE = { done: "green", failed: "red", running: "brand", queued: "neutral" } as const;

export function SearchPage() {
  const { data: profile } = useProfile();
  const { data: searches, isLoading } = useSearches();

  return (
    <div className="space-y-8">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Find people</h1>
        <p className="mt-1 text-sm text-zinc-500">Search, pick who you want, find their email, then draft a message.</p>
      </div>

      {profile && !profile.configured && (
        <Alert tone="amber" title="Your outreach profile still has TODO lines"
          action={<Link to="/profile" className="shrink-0 text-sm font-medium underline">Edit profile</Link>}>
          Drafts will be generic until you say who you are and what you're asking for.
        </Alert>
      )}

      <SearchForm />

      <section>
        <h2 className="mb-3 text-sm font-semibold text-zinc-700">Recent searches</h2>
        {isLoading ? <Spinner /> : !searches?.length ? (
          <p className="text-sm text-zinc-500">No searches yet.</p>
        ) : (
          <Card className="divide-y divide-zinc-100">
            {searches.map((s) => (
              <Link key={s.id} to={`/searches/${s.id}`}
                className="flex items-center gap-4 px-4 py-3 text-sm hover:bg-zinc-50">
                <Badge tone={s.kind === "linkedin" ? "brand" : "neutral"}>{s.kind === "linkedin" ? "LinkedIn" : "Described"}</Badge>
                <span className="min-w-0 flex-1 truncate text-zinc-800">{describeSearch(s.kind, s.params)}</span>
                <Badge tone={STATUS_TONE[s.status as keyof typeof STATUS_TONE] ?? "neutral"}>
                  {s.status === "done" ? `${s.result_count} people` : s.status}
                </Badge>
                <span className="w-20 text-right text-xs text-zinc-400">{timeAgo(s.created_at)}</span>
                <ChevronRight className="h-4 w-4 text-zinc-300" />
              </Link>
            ))}
          </Card>
        )}
      </section>
    </div>
  );
}
