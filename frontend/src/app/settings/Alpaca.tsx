/* The one free account worth having, connected in three steps. The two keys are saved, then one small request goes to each of its services. */
import { useMutation, useQuery } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { api, queryClient } from "@/lib/api";
import type { Stored } from "./SettingsPage";

export const ALPACA_KEYS = ["ALPACA_API_KEY", "ALPACA_API_SECRET"];
interface Tested { ok: boolean; message: string; stocks?: boolean; options?: boolean }

export function Alpaca({ d, keys, keyRow, saved }: { d: Stored; keys: Record<string, string>; keyRow: (name: string) => ReactNode; saved: () => void }) {
  const access = useQuery({ queryKey: ["alpaca-access"], queryFn: () => api.get<{ verified?: boolean; run_at?: string; summary?: string[] }>("/api/data/access/alpaca"), staleTime: 30_000 });
  const [told, setTold] = useState<Tested | null>(null);
  const connect = useMutation({
    mutationFn: async () => {
      const secrets = Object.fromEntries(ALPACA_KEYS.filter((k) => keys[k]).map((k) => [k, keys[k]]));
      if (Object.keys(secrets).length) queryClient.setQueryData(["settings"], await api.put<Stored>("/api/settings", { settings: {}, secrets }));
      return api.post<Tested>("/api/data/alpaca/test");
    },
    onSuccess: (r) => { setTold(r); saved(); for (const k of ["sources", "coverage"]) void queryClient.invalidateQueries({ queryKey: [k] }); },
    onError: (e) => setTold({ ok: false, message: (e as Error).message }),
  });
  const both = ALPACA_KEYS.every((k) => keys[k] || d.secrets[k]?.set), typed = ALPACA_KEYS.some((k) => keys[k]);
  return (
    <div className="set-alpaca" id="alpaca">
      <h3>Connect a free Alpaca account</h3>
      {access.data?.verified
        ? <p className="note" data-testid="alpaca-measured">Checked with the key stored here on {String(access.data.run_at || "").slice(0, 10)}. {(access.data.summary || []).filter((x) => /matrix|history starts|Stock minute/.test(x)).join(" ")} <Link to="/data?tab=readiness">The whole check</Link></p>
        : <p className="note">It adds one-minute share prices since 2016 and one-minute option trades since early 2024, by Alpaca’s own description. No plan of theirs has past bids and offers. What your account really gives is <Link to="/data?tab=readiness">checked on Data</Link>. Strata only reads prices with it and has no code that can place an order.</p>}
      <ol className="set-list">
        <li>Open an account at <a href="https://alpaca.markets" target="_blank" rel="noreferrer">alpaca.markets</a>. A paper account is enough; no deposit is needed.</li>
        <li>In its dashboard open API Keys and make a key. You get a key ID and a secret.</li>
        <li>Put both here and press Save and test.</li>
      </ol>
      <div className="set-keys">{ALPACA_KEYS.map(keyRow)}</div>
      <p className="set-do">
        <button className="btn2" disabled={connect.isPending || !both} onClick={() => connect.mutate()}>{connect.isPending ? "Asking Alpaca…" : typed ? "Save and test" : "Test connection"}</button>
        {!both && <span className="note">Both the key ID and the secret are needed.</span>}
      </p>
      {told && (
        <p className={told.ok ? "note" : "note warn"} role="status" data-testid="alpaca-result">{told.ok ? "Connected. " : "Not connected. "}{told.message}
          {told.ok && ` Share prices: ${told.stocks ? "yes" : "no"}. Option trades: ${told.options ? "yes" : "no"}. Nothing was downloaded.`}</p>
      )}
    </div>
  );
}
