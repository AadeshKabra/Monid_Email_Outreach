import { Search as SearchIcon } from "lucide-react";
import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router";
import type { SearchCreate } from "@/api/client";
import { useCreateSearch, useUsage } from "@/api/hooks";
import { Alert, Button, Card, Input, Label, Segmented, Textarea } from "./ui";

type Kind = "linkedin" | "description";
const FILTERS = [
  { key: "title", label: "Job title", placeholder: "Head of Growth" },
  { key: "company", label: "Company", placeholder: "Full company name" },
  { key: "location", label: "Location", placeholder: "New York" },
  { key: "keywords", label: "Keywords", placeholder: "fintech series A" },
] as const;

export function SearchForm({ initial }: { initial?: Partial<SearchCreate> }) {
  const navigate = useNavigate();
  const create = useCreateSearch();
  const { data: usage } = useUsage();
  const [kind, setKind] = useState<Kind>((initial?.kind as Kind) ?? "linkedin");
  const [description, setDescription] = useState(initial?.description ?? "");
  const [filters, setFilters] = useState<Record<string, string>>({
    title: initial?.title ?? "", company: initial?.company ?? "",
    location: initial?.location ?? "", keywords: initial?.keywords ?? "",
  });
  const [limit, setLimit] = useState(initial?.limit ?? 10);

  const tool = kind === "linkedin" ? usage?.tools.linkedin_search : usage?.tools.description_search;
  const outOfQuota = tool !== undefined && tool.remaining <= 0;
  const canSubmit = kind === "description"
    ? description.trim().length >= 3
    : Object.values(filters).some((v) => v.trim());

  function submit(e: FormEvent) {
    e.preventDefault();
    const body: SearchCreate = kind === "description"
      ? { kind, description: description.trim(), limit }
      : { kind, limit, ...Object.fromEntries(Object.entries(filters).filter(([, v]) => v.trim()).map(([k, v]) => [k, v.trim()])) };
    create.mutate(body, { onSuccess: (r) => navigate(`/searches/${r.search.id}`) });
  }

  return (
    <Card className="p-6">
      <form onSubmit={submit} className="space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <Segmented value={kind} onChange={setKind} options={[
            { value: "linkedin", label: "LinkedIn filters" },
            { value: "description", label: "Describe in words" },
          ]} />
          <p className="text-xs text-zinc-500">
            {kind === "linkedin" ? "Fast (~15 s). Every filter narrows the results." : "Slower (~1 min). Best for broad descriptions, not one known person."}
          </p>
        </div>

        {kind === "description" ? (
          <div className="space-y-1.5">
            <Label htmlFor="description">Who are you looking for?</Label>
            <Textarea id="description" value={description} onChange={(e) => setDescription(e.target.value)}
              placeholder="HR directors at manufacturing companies in Ohio" maxLength={500} />
          </div>
        ) : (
          <div className="grid gap-4 sm:grid-cols-2">
            {FILTERS.map((f) => (
              <div key={f.key} className="space-y-1.5">
                <Label htmlFor={f.key}>{f.label}</Label>
                <Input id={f.key} value={filters[f.key]} placeholder={f.placeholder}
                  onChange={(e) => setFilters({ ...filters, [f.key]: e.target.value })} />
              </div>
            ))}
          </div>
        )}

        <div className="flex flex-wrap items-end justify-between gap-4">
          <div className="space-y-1.5">
            <Label htmlFor="limit">Max people</Label>
            <select id="limit" value={limit} onChange={(e) => setLimit(Number(e.target.value))}
              className="h-9 rounded-md border border-zinc-300 bg-white px-2 text-sm">
              {[3, 5, 10].map((n) => <option key={n} value={n}>{n}</option>)}
            </select>
          </div>
          <div className="flex items-center gap-3">
            {tool && <span className="text-xs text-zinc-500">{tool.remaining} of {tool.limit} searches left today</span>}
            <Button type="submit" loading={create.isPending} disabled={!canSubmit || outOfQuota}>
              <SearchIcon className="h-4 w-4" /> Search
            </Button>
          </div>
        </div>

        {create.error && <Alert title="Couldn't start the search">{create.error.message}</Alert>}
        {outOfQuota && <Alert tone="amber" title="Daily limit reached">This search type resets at midnight UTC.</Alert>}
      </form>
    </Card>
  );
}
