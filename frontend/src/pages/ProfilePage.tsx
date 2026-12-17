import { Check, Save } from "lucide-react";
import { useEffect, useState } from "react";
import { useBlocker } from "react-router";
import { useProfile, useSaveProfile } from "@/api/hooks";
import { GmailCard } from "@/components/GmailCard";
import { Alert, Badge, Button, Card, Spinner, Textarea } from "@/components/ui";

const TIPS = [
  ["Who I am", "One or two sentences. Only facts you're happy to see in every message."],
  ["What I'm asking for", "One small, concrete ask: a 15-minute call, a referral, feedback."],
  ["Why them / what I can offer", "Anything that makes it worth their time."],
  ["Tone", "How you want to sound. Each draft can still override it."],
  ["Sign-off", "Exactly how emails should end: name, links."],
  ["Never say", "Claims or phrases the drafter must avoid."],
];

export function ProfilePage() {
  const { data, isLoading } = useProfile();
  const save = useSaveProfile();
  const [text, setText] = useState("");
  const [savedAt, setSavedAt] = useState<number | null>(null);

  useEffect(() => { if (data) setText(data.text); }, [data?.text]); // eslint-disable-line react-hooks/exhaustive-deps

  const dirty = !!data && text !== data.text;
  // Same rule as the backend: an unfilled line *starts* with TODO.
  const todos = text.split("\n").filter((l) => l.replace(/^[\s\-*]+/, "").startsWith("TODO")).length;
  const blocker = useBlocker(dirty);

  useEffect(() => {
    if (blocker.state === "blocked") {
      if (confirm("You have unsaved profile changes. Leave anyway?")) blocker.proceed();
      else blocker.reset();
    }
  }, [blocker]);

  const onSave = () => save.mutate(text, { onSuccess: () => setSavedAt(Date.now()) });

  if (isLoading) return <Spinner className="mx-auto mt-20 h-6 w-6" />;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Outreach profile</h1>
          <p className="mt-1 text-sm text-zinc-500">The drafter reads this for every message. Specific beats long.</p>
        </div>
        <div className="flex items-center gap-3">
          {todos > 0
            ? <Badge tone="amber">{todos} TODO {todos === 1 ? "line" : "lines"} left</Badge>
            : <Badge tone="green"><Check className="h-3 w-3" /> Ready</Badge>}
          {savedAt && !dirty && <span className="text-xs text-zinc-400">Saved</span>}
          <Button onClick={onSave} disabled={!dirty} loading={save.isPending}>
            <Save className="h-4 w-4" /> Save
          </Button>
        </div>
      </div>

      <GmailCard />

      {save.error && <Alert title="Couldn't save">{save.error.message}</Alert>}

      <div className="grid gap-6 lg:grid-cols-[1fr_18rem]">
        <Card className="p-1">
          <Textarea value={text} onChange={(e) => setText(e.target.value)} spellCheck
            onKeyDown={(e) => { if ((e.ctrlKey || e.metaKey) && e.key === "s") { e.preventDefault(); if (dirty) onSave(); } }}
            className="min-h-[32rem] border-0 font-mono text-[13px] leading-relaxed shadow-none focus:ring-0"
            aria-label="Profile text" />
        </Card>
        <aside className="space-y-4 text-sm">
          <Card className="p-4">
            <p className="font-medium">What goes where</p>
            <dl className="mt-2 space-y-2.5">
              {TIPS.map(([h, t]) => (
                <div key={h}>
                  <dt className="text-xs font-medium text-zinc-700">{h}</dt>
                  <dd className="text-xs text-zinc-500">{t}</dd>
                </div>
              ))}
            </dl>
          </Card>
          <p className="px-1 text-xs text-zinc-500">
            Lines that still start with <code className="rounded bg-zinc-100 px-1">TODO</code> are left out of every prompt,
            so example text never ends up in a message. Saved to <code className="rounded bg-zinc-100 px-1">backend/profile.md</code>. Ctrl+S saves.
          </p>
        </aside>
      </div>
    </div>
  );
}
