/* V12.1: signing in to Claude Code again, from the page that says it is not signed in (the home page, a conversation whose
   turn failed for it, the Status page). Shown only when the server says it can open the sign-in here (sign_in_here):
   "Sign in to Claude" asks the server to open Claude Code's own sign-in in a window of its own (POST /api/ask/sign-in;
   Strata sees nothing of what is typed there), and the quiet "Check again" reads the status again at once. The status is
   also read again by itself when the window gets the focus back (useAskStatus). */
import { useState } from "react";
import { toast } from "sonner";
import { checkClaudeAgain, useSignInClaude, type AskStatus } from "./api";

export function SignInClaude({ status, always = false }: { status: AskStatus | undefined; always?: boolean }) {
  const sign = useSignInClaude();
  const [checking, setChecking] = useState(false);
  const here = !!status?.sign_in_here;
  if (!here && !always) return null;
  const check = async () => {
    setChecking(true);
    try {
      const s = await checkClaudeAgain();
      if (s.claude_code?.ready && s.claude_code.signed_in) toast.success("Claude Code is signed in.");
      else toast.message([s.claude_code?.problem, s.claude_code?.what_to_do].filter(Boolean).join(" ") || "Claude Code is still not ready.");
    } catch (e: any) {
      toast.error(e?.message ?? String(e));
    } finally {
      setChecking(false);
    }
  };
  return (
    <span className="mt-2 flex flex-wrap items-baseline gap-x-5 gap-y-1" data-testid="sign-in-actions">
      {here && (
        <button className="v12-action" disabled={sign.isPending} data-testid="sign-in-claude"
          onClick={() => sign.mutate(undefined, {
            onSuccess: (r) => (r?.opened ? toast.success(r.message) : toast.error(r?.message || "The sign-in window could not be opened.")),
            onError: (e: any) => toast.error(e?.message ?? String(e)),
          })}>
          {sign.isPending ? "Opening…" : "Sign in to Claude"}
        </button>
      )}
      <button className="v12-quiet" onClick={check} disabled={checking} data-testid="check-claude-again">{checking ? "Checking…" : "Check again"}</button>
    </span>
  );
}
