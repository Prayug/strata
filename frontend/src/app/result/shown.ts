/* The rows a filtered list shows, as the address of a file with just those. */

/** 3, 4, 5, 9 -> "3-5,9" */
export function runs(xs: number[]): string {
  const s = [...new Set(xs)].sort((a, b) => a - b), out: string[] = [];
  for (let i = 0; i < s.length; i++) {
    const from = s[i];
    while (s[i + 1] === s[i] + 1) i++;
    out.push(from === s[i] ? String(from) : `${from}-${s[i]}`);
  }
  return out.join(",");
}

/** Null when there is nothing to choose: every row is shown, or none, or so many that no address holds them (the file of all rows has them). */
export function shownFile(id: string, file: "trades" | "sessions", shown: (string | number)[], all: number, more: Record<string, string> = {}): string | null {
  if (!shown.length || shown.length >= all || shown.length > 5000) return null;
  const only = typeof shown[0] === "number" ? runs(shown as number[]) : shown.join(",");
  return `/api/lib/results/${id}/${file}.csv?${Object.entries(more).map(([k, v]) => `${k}=${encodeURIComponent(v)}&`).join("")}only=${only}`;
}
