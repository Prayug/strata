/* Your own clock beside New York's. It changes only how a moment is written on the pages: every window, entry time and figure is
   calculated in the zone the plan names, never in this one. The choice is kept in this browser. */
import { useSyncExternalStore } from "react";

export const MY_ZONES: [string, string][] = [["America/Los_Angeles", "Pacific"], ["America/Denver", "Mountain"], ["America/Chicago", "Chicago"],
  ["America/New_York", "New York"], ["Europe/London", "London"], ["Asia/Tokyo", "Tokyo"], ["UTC", "UTC"]];
const KEY = "strata.futures.myZone", subs = new Set<() => void>();

function read(): string {
  try { return localStorage.getItem(KEY) || Intl.DateTimeFormat().resolvedOptions().timeZone || "America/New_York"; } catch { return "America/New_York"; }
}
export function setMyZone(z: string) {
  try { localStorage.setItem(KEY, z); } catch { /* private mode: the choice lasts this page only */ }
  subs.forEach((f) => f());
}
export const useMyZone = (): string => useSyncExternalStore((f) => { subs.add(f); return () => { subs.delete(f); }; }, read, read);

export const zoneWord = (z: string) => MY_ZONES.find(([k]) => k === z)?.[1] ?? z.split("/").pop()!.replace(/_/g, " ");

/** HH:MM of an ISO instant in `zone` (display only). */
export function zoneClock(iso: string | null | undefined, zone: string): string {
  const d = new Date(iso ?? NaN);
  if (Number.isNaN(d.getTime())) return "—";
  return new Intl.DateTimeFormat("en-GB", { timeZone: zone, hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).format(d);
}
