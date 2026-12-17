import { ArrowLeft, Building2, CheckCircle2, ExternalLink, MapPin } from "lucide-react";
import { Link, useNavigate, useParams } from "react-router";
import { useDrafts, useEnrich, usePerson, useProfile } from "@/api/hooks";
import { DraftPanel } from "@/components/DraftPanel";
import { EmailCell } from "@/components/EmailCell";
import { Alert, Badge, buttonVariants, Card, Spinner } from "@/components/ui";
import { timeAgo } from "@/lib/utils";

export function PersonPage() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const { data: person, isLoading, error } = usePerson(id);
  const { data: drafts = [] } = useDrafts(id);
  const { data: profile } = useProfile();
  const enrich = useEnrich();

  if (isLoading) return <Spinner className="mx-auto mt-20 h-6 w-6" />;
  if (error || !person) return <Alert title="Person not found">{error?.message}</Alert>;

  return (
    <div className="space-y-6">
      <button onClick={() => navigate(-1)} className="inline-flex items-center gap-1 text-sm text-zinc-500 hover:text-zinc-900">
        <ArrowLeft className="h-4 w-4" /> Back
      </button>

      <Card className="p-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="text-2xl font-semibold tracking-tight">{person.name ?? "Unknown"}</h1>
              {person.contacted_at && (
                <Badge tone="green">
                  <CheckCircle2 className="h-3 w-3" /> Contacted via {person.contacted_via} · {timeAgo(person.contacted_at)}
                </Badge>
              )}
            </div>
            <p className="mt-1 text-zinc-600">{person.title}</p>
            <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-sm text-zinc-500">
              {person.company && <span className="flex items-center gap-1"><Building2 className="h-3.5 w-3.5" />{person.company}</span>}
              {person.location && <span className="flex items-center gap-1"><MapPin className="h-3.5 w-3.5" />{person.location}</span>}
            </div>
          </div>
          {person.linkedin_url && (
            <a href={person.linkedin_url} target="_blank" rel="noreferrer" className={buttonVariants({ variant: "outline", size: "sm" })}>
              <ExternalLink className="h-3.5 w-3.5" /> LinkedIn profile
            </a>
          )}
        </div>
        <div className="mt-5 flex items-center gap-3 border-t border-zinc-100 pt-4">
          <span className="text-xs font-medium uppercase tracking-wide text-zinc-400">Work email</span>
          <EmailCell person={person} busy={enrich.isPending} error={enrich.error?.message}
            onFind={(force) => enrich.mutate({ personId: person.id, force })} />
        </div>
      </Card>

      {profile && !profile.configured && (
        <Alert tone="amber" title="Drafts will be generic"
          action={<Link to="/profile" className="shrink-0 text-sm font-medium underline">Edit profile</Link>}>
          Your profile still has TODO lines, so drafts don't know who you are or what you're asking for.
        </Alert>
      )}

      <div className="grid gap-6 lg:grid-cols-2">
        <DraftPanel channel="email" person={person} drafts={drafts.filter((d) => d.channel === "email")} />
        <DraftPanel channel="linkedin" person={person} drafts={drafts.filter((d) => d.channel === "linkedin")} />
      </div>
    </div>
  );
}
