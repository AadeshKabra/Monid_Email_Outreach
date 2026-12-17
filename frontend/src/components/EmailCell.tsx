import { Check, Copy, Mail, RotateCw } from "lucide-react";
import { useState } from "react";
import type { Person } from "@/api/client";
import { Badge, Button, Spinner } from "./ui";

/** The email column: shows the lookup state and the action that fits it. */
export function EmailCell({ person, onFind, busy, error }: {
  person: Person;
  onFind: (force: boolean) => void;
  busy: boolean;
  error?: string;
}) {
  const [copied, setCopied] = useState(false);

  if (person.email_status === "pending" || busy) {
    return (
      <span className="flex items-center gap-2 text-xs text-zinc-500">
        <Spinner /> Looking up… <span className="text-zinc-400">(up to a minute)</span>
      </span>
    );
  }

  if (person.email_status === "found" && person.email) {
    const copy = async () => {
      await navigator.clipboard.writeText(person.email!);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    };
    return (
      <div className="flex items-center gap-2">
        <span className="truncate text-sm text-zinc-800">{person.email}</span>
        <button type="button" onClick={copy} title="Copy email" className="text-zinc-400 hover:text-zinc-700">
          {copied ? <Check className="h-3.5 w-3.5 text-emerald-600" /> : <Copy className="h-3.5 w-3.5" />}
        </button>
        <Badge tone={person.email_verified ? "green" : "amber"}
          title={person.email_verified ? "The source checked this address" : "The source did not check this address; it may bounce"}>
          {person.email_verified ? "verified" : "unverified"}
        </Badge>
      </div>
    );
  }

  const retry = (label: string, tone: string) => (
    <div className="flex items-center gap-2">
      <span className={`text-xs ${tone}`}>{label}</span>
      <Button variant="ghost" size="sm" onClick={() => onFind(true)} title="Look up again (uses 1 of today's lookups)">
        <RotateCw className="h-3.5 w-3.5" /> Retry
      </Button>
    </div>
  );

  if (person.email_status === "not_found") return retry("No email found", "text-zinc-500");
  if (person.email_status === "error") {
    return <div title={person.email_error ?? undefined}>{retry("Lookup failed", "text-red-600")}</div>;
  }

  return (
    <div className="space-y-1">
      <Button variant="subtle" size="sm" onClick={() => onFind(false)} disabled={!person.linkedin_url}
        title={person.linkedin_url ? "Uses 1 of today's email lookups" : "No LinkedIn URL to look up"}>
        <Mail className="h-3.5 w-3.5" /> Find email
      </Button>
      {(error || person.email_error) && <p className="max-w-56 text-xs text-red-600">{error ?? person.email_error}</p>}
    </div>
  );
}
