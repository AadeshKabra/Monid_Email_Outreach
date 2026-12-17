import { Check, ChevronLeft, ChevronRight, Copy, ExternalLink, Mail, Send, Sparkles, Trash2, Wand2 } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router";
import { ApiError, GMAIL_CONNECT_URL, type Draft, type Person } from "@/api/client";
import { useContacted, useCreateDraft, useDeleteDraft, useGmailStatus, useSendDraft, useUpdateDraft } from "@/api/hooks";
import { cn, timeAgo } from "@/lib/utils";
import { Alert, Badge, Button, Card, Dialog, Input, Label, Spinner, Textarea } from "./ui";

type Channel = "email" | "linkedin";
const LINKEDIN_MAX = 300;
const TONES = ["", "Friendly", "Formal", "Casual", "Very brief"];

function gmailUrl(to: string, subject: string, body: string) {
  const q = new URLSearchParams({ view: "cm", fs: "1", to, su: subject, body });
  return `https://mail.google.com/mail/?${q}`;
}

function useCopy() {
  const [copied, setCopied] = useState<string | null>(null);
  return {
    copied,
    copy: async (key: string, text: string) => {
      await navigator.clipboard.writeText(text);
      setCopied(key);
      setTimeout(() => setCopied(null), 1500);
    },
  };
}

function errorText(e: Error) {
  if (e instanceof ApiError && e.code === "llm_limit") return "Claude Code hit its usage limit. Wait a while, then try again.";
  return e.message;
}

/** Instructions form used both for the first draft and for regenerating. */
function GenerateForm({ channel, onGenerate, pending, compact }: {
  channel: Channel; onGenerate: (tone?: string, notes?: string) => void; pending: boolean; compact?: boolean;
}) {
  const [tone, setTone] = useState("");
  const [notes, setNotes] = useState("");
  return (
    <div className="space-y-3">
      <div className="grid gap-3 sm:grid-cols-[10rem_1fr]">
        <div className="space-y-1.5">
          <Label htmlFor={`${channel}-tone`}>Tone</Label>
          <select id={`${channel}-tone`} value={tone} onChange={(e) => setTone(e.target.value)}
            className="h-9 w-full rounded-md border border-zinc-300 bg-white px-2 text-sm">
            {TONES.map((t) => <option key={t} value={t}>{t || "From profile"}</option>)}
          </select>
        </div>
        <div className="space-y-1.5">
          <Label htmlFor={`${channel}-notes`}>Instructions for this message (optional)</Label>
          <Input id={`${channel}-notes`} value={notes} onChange={(e) => setNotes(e.target.value)} maxLength={1000}
            placeholder={channel === "email" ? "e.g. mention I'm in New York next month" : "e.g. say we both studied CS"} />
        </div>
      </div>
      <Button onClick={() => onGenerate(tone || undefined, notes.trim() || undefined)} loading={pending}
        variant={compact ? "outline" : "default"} size={compact ? "sm" : "default"}>
        {compact ? <Wand2 className="h-3.5 w-3.5" /> : <Sparkles className="h-4 w-4" />}
        {pending ? "Writing…" : compact ? "Regenerate" : `Draft ${channel === "email" ? "email" : "LinkedIn note"}`}
      </Button>
    </div>
  );
}

function SendDialog({ open, onClose, person, from, subject, body, onSend, pending, error }: {
  open: boolean; onClose: () => void; person: Person; from: string | null | undefined;
  subject: string; body: string; onSend: () => void; pending: boolean; error: Error | null;
}) {
  return (
    <Dialog open={open} onClose={pending ? () => {} : onClose} title="Send this email?"
      footer={<>
        <Button variant="outline" onClick={onClose} disabled={pending}>Cancel</Button>
        <Button onClick={onSend} loading={pending}><Send className="h-4 w-4" /> Send now</Button>
      </>}>
      <dl className="grid grid-cols-[4.5rem_1fr] gap-x-3 gap-y-1.5 text-sm">
        <dt className="text-zinc-500">From</dt><dd className="font-medium">{from ?? "your Gmail"}</dd>
        <dt className="text-zinc-500">To</dt>
        <dd className="font-medium">
          {person.name} &lt;{person.email}&gt;
          {!person.email_verified && <Badge tone="amber" className="ml-2">unverified</Badge>}
        </dd>
        <dt className="text-zinc-500">Subject</dt><dd>{subject}</dd>
      </dl>
      <pre className="mt-3 max-h-56 overflow-y-auto whitespace-pre-wrap rounded-md bg-zinc-50 p-3 font-sans text-sm text-zinc-700">{body}</pre>
      {!person.email_verified && (
        <p className="mt-3 text-xs text-amber-700">
          This address wasn't verified by the source and may bounce. Bounces can hurt your Gmail account's sending reputation.
        </p>
      )}
      <p className="mt-2 text-xs text-zinc-500">It goes out immediately from your Gmail and can't be unsent. A copy appears in your Sent folder.</p>
      {error && (
        <div className="mt-3">
          <Alert title="Not sent">
            {error.message}
            {error instanceof ApiError && error.code === "gmail_reauth" && (
              <> <a href={GMAIL_CONNECT_URL} className="font-medium underline">Reconnect Gmail</a></>
            )}
          </Alert>
        </div>
      )}
    </Dialog>
  );
}

export function DraftPanel({ channel, person, drafts }: { channel: Channel; person: Person; drafts: Draft[] }) {
  const { data: gmail } = useGmailStatus();
  const send = useSendDraft(person.id);
  const [sendOpen, setSendOpen] = useState(false);
  const create = useCreateDraft(person.id);
  const update = useUpdateDraft(person.id);
  const remove = useDeleteDraft(person.id);
  const contacted = useContacted(person.id);
  const { copied, copy } = useCopy();

  const [index, setIndex] = useState(0); // 0 = newest
  const draft = drafts[Math.min(index, drafts.length - 1)];
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [showRegen, setShowRegen] = useState(false);

  // Load the selected version into the editor when it changes.
  useEffect(() => {
    setSubject(draft?.subject ?? "");
    setBody(draft?.body ?? "");
  }, [draft?.id, draft?.updated_at]); // eslint-disable-line react-hooks/exhaustive-deps

  const sentVersion = !!draft?.sent_at;
  const dirty = !!draft && !sentVersion &&
    (body !== draft.body || (channel === "email" && subject !== (draft.subject ?? "")));
  const canGmailSend = channel === "email" && !!gmail?.connected && !!person.email;
  const atSendLimit = !!gmail && gmail.sent_today >= gmail.daily_limit;
  const tooLong = channel === "linkedin" && body.length > LINKEDIN_MAX;
  const title = channel === "email" ? "Email" : "LinkedIn note";
  const sentHere = person.contacted_via === channel;

  const generate = (tone?: string, notes?: string) =>
    create.mutate({ channel, tone, notes }, { onSuccess: () => { setIndex(0); setShowRegen(false); } });

  /** Save edits first so what you send matches what is stored. */
  const saveIfDirty = async () => {
    if (dirty && draft) await update.mutateAsync({ id: draft.id, body, ...(channel === "email" ? { subject } : {}) });
  };

  return (
    <Card className="flex flex-col">
      <div className="flex items-center justify-between gap-2 border-b border-zinc-100 px-5 py-3">
        <div className="flex items-center gap-2">
          {channel === "email" ? <Mail className="h-4 w-4 text-zinc-400" /> : <Send className="h-4 w-4 text-zinc-400" />}
          <h2 className="font-semibold">{title}</h2>
          {sentHere && <Badge tone="green"><Check className="h-3 w-3" /> sent</Badge>}
        </div>
        {drafts.length > 1 && (
          <div className="flex items-center gap-1 text-xs text-zinc-500">
            <button className="rounded p-1 hover:bg-zinc-100 disabled:opacity-30" disabled={index >= drafts.length - 1}
              onClick={() => setIndex(index + 1)} aria-label="Older version"><ChevronLeft className="h-4 w-4" /></button>
            <span className="tabular-nums">v{drafts.length - index} of {drafts.length}</span>
            <button className="rounded p-1 hover:bg-zinc-100 disabled:opacity-30" disabled={index === 0}
              onClick={() => setIndex(index - 1)} aria-label="Newer version"><ChevronRight className="h-4 w-4" /></button>
          </div>
        )}
      </div>

      <div className="flex-1 space-y-4 p-5">
        {create.error && <Alert title="Couldn't write the draft">{errorText(create.error)}</Alert>}

        {!draft ? (
          create.isPending ? (
            <div className="flex items-center gap-3 py-10 text-sm text-zinc-500">
              <Spinner className="h-5 w-5 text-brand-500" /> Writing your {title.toLowerCase()}… usually 5–20 seconds.
            </div>
          ) : (
            <>
              {channel === "email" && person.email_status !== "found" && (
                <p className="text-xs text-amber-700">No email address yet. You can still draft one and find the address later.</p>
              )}
              <GenerateForm channel={channel} onGenerate={generate} pending={create.isPending} />
            </>
          )
        ) : (
          <>
            {sentVersion && (
              <Alert tone="brand" title={`Sent to ${draft.sent_to} via Gmail · ${timeAgo(draft.sent_at!)}`}
                action={draft.gmail_thread_id && (
                  <a href={`https://mail.google.com/mail/u/0/#all/${draft.gmail_thread_id}`} target="_blank" rel="noreferrer"
                    className="shrink-0 text-xs font-medium underline">View in Gmail</a>
                )}>
                This version is locked as a record. Regenerate to write a follow-up.
              </Alert>
            )}
            {channel === "email" && (
              <div className="space-y-1.5">
                <Label htmlFor="subject">Subject</Label>
                <Input id="subject" value={subject} readOnly={sentVersion} onChange={(e) => setSubject(e.target.value)} />
              </div>
            )}
            <div className="space-y-1.5">
              <div className="flex items-center justify-between">
                <Label htmlFor={`${channel}-body`}>{channel === "email" ? "Body" : "Note"}</Label>
                <span className={cn("text-xs tabular-nums", tooLong ? "font-medium text-red-600" : "text-zinc-400")}>
                  {channel === "linkedin" ? `${body.length} / ${LINKEDIN_MAX}` : `${body.trim().split(/\s+/).filter(Boolean).length} words`}
                </span>
              </div>
              <Textarea id={`${channel}-body`} value={body} readOnly={sentVersion} onChange={(e) => setBody(e.target.value)}
                className={cn("font-[inherit] leading-relaxed", channel === "email" ? "min-h-64" : "min-h-32",
                  tooLong && "border-red-400 focus:ring-red-400")} />
              <div className="flex items-center justify-between text-xs text-zinc-400">
                <span>
                  {draft.edited ? "Edited" : "Generated"} {timeAgo(draft.updated_at)}
                  {draft.tone && ` · ${draft.tone}`}{draft.notes && ` · “${draft.notes}”`}
                </span>
                <div className="flex items-center gap-1">
                  {dirty && (
                    <Button size="sm" variant="ghost" loading={update.isPending}
                      onClick={() => update.mutate({ id: draft.id, body, ...(channel === "email" ? { subject } : {}) })}>
                      Save edits
                    </Button>
                  )}
                  {!sentVersion && (
                    <Button size="icon" variant="ghost" title="Delete this version" loading={remove.isPending}
                      onClick={() => { if (confirm("Delete this version?")) remove.mutate(draft.id, { onSuccess: () => setIndex(0) }); }}>
                      <Trash2 className="h-3.5 w-3.5" />
                    </Button>
                  )}
                </div>
              </div>
            </div>

            {/* Send actions */}
            <div className="flex flex-wrap gap-2">
              {channel === "email" ? (
                <>
                  {canGmailSend && !sentVersion && (
                    <Button size="sm" disabled={atSendLimit || !subject.trim() || !body.trim()}
                      title={atSendLimit ? "Today's send limit is reached" : `Send from ${gmail?.email ?? "your Gmail"}`}
                      onClick={() => { send.reset(); setSendOpen(true); }}>
                      <Send className="h-3.5 w-3.5" /> Send via Gmail…
                    </Button>
                  )}
                  <Button variant="outline" size="sm" onClick={async () => { await saveIfDirty(); copy("body", body); }}>
                    {copied === "body" ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />} Copy body
                  </Button>
                  {!sentVersion && (
                    <Button size="sm" variant={canGmailSend ? "outline" : "default"} disabled={!person.email}
                      title={person.email ? `Opens a Gmail compose window to ${person.email}` : "Find their email first"}
                      onClick={async () => { await saveIfDirty(); window.open(gmailUrl(person.email!, subject, body), "_blank", "noopener"); }}>
                      <ExternalLink className="h-3.5 w-3.5" /> {canGmailSend ? "Edit in Gmail" : "Open in Gmail"}
                    </Button>
                  )}
                  {person.email && !sentVersion && !canGmailSend && (
                    <a className="self-center text-xs text-zinc-500 hover:underline"
                      href={`mailto:${person.email}?${new URLSearchParams({ subject, body }).toString().replace(/\+/g, "%20")}`}>
                      or default mail app
                    </a>
                  )}
                </>
              ) : (
                <>
                  <Button variant="outline" size="sm" onClick={async () => { await saveIfDirty(); copy("note", body); }}>
                    {copied === "note" ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />} Copy note
                  </Button>
                  <Button size="sm" disabled={!person.linkedin_url || tooLong}
                    title={tooLong ? "Shorten the note to 300 characters first" : "Copies the note, then opens their profile: click Connect → Add a note → paste"}
                    onClick={async () => {
                      await saveIfDirty();
                      await copy("note", body);
                      window.open(person.linkedin_url!, "_blank", "noopener");
                    }}>
                    <ExternalLink className="h-3.5 w-3.5" /> Copy & open LinkedIn
                  </Button>
                </>
              )}
              {!sentVersion && (
                <Button variant={sentHere ? "subtle" : "ghost"} size="sm" loading={contacted.isPending}
                  onClick={() => contacted.mutate(sentHere ? null : channel)}>
                  <Check className="h-3.5 w-3.5" /> {sentHere ? "Marked as sent (undo)" : "Mark as sent"}
                </Button>
              )}
            </div>
            {channel === "email" && gmail?.configured && !gmail.connected && person.email && !sentVersion && (
              <p className="text-xs text-zinc-500">
                <Link to="/profile" className="font-medium text-brand-600 hover:underline">Connect Gmail</Link> to send straight from here.
              </p>
            )}
            {channel === "email" && draft && person.email && (
              <SendDialog open={sendOpen} onClose={() => setSendOpen(false)} person={person} from={gmail?.email}
                subject={subject} body={body} pending={send.isPending} error={send.error}
                onSend={async () => {
                  try {
                    await saveIfDirty();
                    await send.mutateAsync(draft.id);
                    setSendOpen(false);
                  } catch {
                    /* shown in the dialog */
                  }
                }} />
            )}

            <div className="border-t border-zinc-100 pt-3">
              {showRegen ? (
                <GenerateForm channel={channel} onGenerate={generate} pending={create.isPending} compact />
              ) : (
                <button className="text-xs font-medium text-brand-600 hover:underline" onClick={() => setShowRegen(true)}>
                  Regenerate with different instructions…
                </button>
              )}
            </div>
          </>
        )}
      </div>
    </Card>
  );
}
