/* Names for a narrow column. Variants of one question are called alike for the two lines there is room for, and differ only after that. For those the middle, which they
   have in common, is left out ("SPY: Same-day ATM call after … 09:35 to 15:08"), so that they can be told apart. */
const SEEN = 46;   // the characters two lines of the sidebar hold

const sameUntil = (a: string, b: string) => { let i = 0; while (i < a.length && a[i] === b[i]) i++; return i; };

export function apart(titles: readonly string[]): string[] {
  return titles.map((t) => {
    const like = t.length <= SEEN ? [] : titles.filter((u) => u !== t && u.slice(0, SEEN) === t.slice(0, SEEN));
    if (!like.length) return t;
    const differs = Math.max(...like.map((u) => sameUntil(t, u))), part = t.lastIndexOf(", ", differs - 1);   // from the one most like it; told from the part of the name it is in
    const end = t.slice(part > 0 ? part + 2 : t.lastIndexOf(" ", differs - 1) + 1);
    return `${t.slice(0, Math.max(14, SEEN - end.length - 2)).replace(/[ ,:]*\S*$/, "")} … ${end}`;
  });
}
