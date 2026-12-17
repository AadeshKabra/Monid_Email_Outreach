import { CheckCircle2, Mail } from "lucide-react";
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router";
import { GMAIL_CONNECT_URL } from "@/api/client";
import { useDisconnectGmail, useGmailStatus } from "@/api/hooks";
import { Alert, Button, buttonVariants, Card, Spinner } from "./ui";

/** Connect / show / disconnect the Gmail account used for sending. Also reports the OAuth result. */
export function GmailCard() {
  const { data: st, isLoading, refetch } = useGmailStatus();
  const disconnect = useDisconnectGmail();
  const [params, setParams] = useSearchParams();
  const [notice, setNotice] = useState<{ ok: boolean; text: string } | null>(null);

  // The OAuth callback lands on /profile?gmail=connected or ?gmail_error=...
  useEffect(() => {
    const ok = params.get("gmail");
    const err = params.get("gmail_error");
    if (!ok && !err) return;
    setNotice(ok ? { ok: true, text: "Gmail connected." } : { ok: false, text: err! });
    refetch();
    const next = new URLSearchParams(params);
    next.delete("gmail");
    next.delete("gmail_error");
    setParams(next, { replace: true });
  }, [params, setParams, refetch]);

  return (
    <Card className="p-5">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="flex gap-3">
          <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-red-50 text-red-600">
            <Mail className="h-4 w-4" />
          </span>
          <div>
            <p className="font-medium">Send with Gmail</p>
            {isLoading || !st ? <Spinner /> : !st.configured ? (
              <p className="text-sm text-zinc-500">
                Not set up. Add <code className="rounded bg-zinc-100 px-1">GOOGLE_CLIENT_ID</code> and{" "}
                <code className="rounded bg-zinc-100 px-1">GOOGLE_CLIENT_SECRET</code> to <code className="rounded bg-zinc-100 px-1">backend/.env</code>,
                with redirect URI <code className="rounded bg-zinc-100 px-1">{st.redirect_uri}</code>, then restart the backend.
                Steps are in the README under "Gmail sending setup".
              </p>
            ) : st.connected ? (
              <p className="flex flex-wrap items-center gap-x-2 text-sm text-zinc-600">
                <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" />
                Connected as <span className="font-medium text-zinc-900">{st.email ?? "your account"}</span>
                <span className="text-zinc-400">· {st.sent_today} of {st.daily_limit} sent today</span>
              </p>
            ) : (
              <p className="text-sm text-zinc-500">
                Connect your Gmail to send drafts from the app. The app only asks to <em>send</em> mail; it can't read your inbox.
              </p>
            )}
          </div>
        </div>
        {st?.configured && (st.connected ? (
          <Button variant="outline" size="sm" loading={disconnect.isPending} onClick={() => disconnect.mutate()}>
            Disconnect
          </Button>
        ) : (
          <a href={GMAIL_CONNECT_URL} className={buttonVariants({ size: "sm" })}>Connect Gmail</a>
        ))}
      </div>
      {notice && (
        <div className="mt-4">
          <Alert tone={notice.ok ? "brand" : "red"} title={notice.ok ? "Done" : "Couldn't connect Gmail"}
            action={<button className="text-xs underline" onClick={() => setNotice(null)}>Dismiss</button>}>
            {notice.text}
          </Alert>
        </div>
      )}
    </Card>
  );
}
