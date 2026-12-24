/* A number as it is typed, read one way in every box of the app. "50,000", "$1,250.50" and "1 000" are numbers; a comma in any other place is no part
   of a number here and the box says so. "0,70" was once read as 70, ten times to a hundred times what was meant. */
const GROUPED = /^[+-]?[1-9]\d{0,2}(?:[,\s]\d{3})+(?=\.\d*$|$)/;

/** The number, or null when what is typed is none. */
export function typedNumber(text: string): number | null {
  const t = text.trim().replace(/^([+-]?)\$\s*|\s*\$$/g, "$1").replace(GROUPED, (whole) => whole.replace(/[,\s]/g, ""));
  return /^[+-]?(\d+\.?\d*|\.\d+)$/.test(t) && Number.isFinite(Number(t)) ? Number(t) : null;
}

/** Why what is typed is no number, as a sentence. */
export function noNumber(text: string): string {
  const t = text.trim();
  if (!t) return "it is empty.";
  const comma = /^([+-]?\$?\s*\d+),(\d+)$/.exec(t);
  return comma ? `${t} has a comma where a point belongs. Write ${comma[1]}.${comma[2]}.` : `${t} is not a number.`;
}

export type Typed = { ok: true; value: number } | { ok: false; why: string };
/** A number inside its bounds, or the sentence that says what is wrong with it. */
export function readNumber(text: string, { min, max, whole, above, cents }: { min?: number; max?: number; whole?: boolean; above?: number; cents?: boolean } = {}): Typed {
  const v = typedNumber(text), as = (x: number) => x.toLocaleString("en-US", { maximumFractionDigits: 6 });
  if (v === null) return { ok: false, why: noNumber(text) };
  if (whole && !Number.isInteger(v)) return { ok: false, why: `it must be a whole number, not ${text.trim()}.` };
  if (cents && Math.abs(v * 100 - Math.round(v * 100)) > 1e-6) return { ok: false, why: `it is an amount in whole cents, not ${text.trim()}.` };
  if (above !== undefined && v <= above) return { ok: false, why: `it must be above ${as(above)}.` };
  if (min !== undefined && v < min) return { ok: false, why: `it must be at least ${as(min)}.` };
  if (max !== undefined && v > max) return { ok: false, why: `it can be at most ${as(max)}.` };
  return { ok: true, value: v };
}
export const wholeNumber = (text: string, min?: number, max?: number): Typed => readNumber(text, { min, max, whole: true });

/** Whether what a date field holds is an answer: a day with its whole year, or nothing at all. `half`: some of its parts are written and some are not. */
export const dayTyped = (t: string, half: boolean): boolean => (t === "" ? !half : /^\d{4}-\d{2}-\d{2}$/.test(t) && t >= "1900");
