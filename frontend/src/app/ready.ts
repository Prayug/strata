/* The rows of the first page that open a page of their own, and where a typed question goes that says the same word for word. */
export interface Tested { ref: string; title: string }

export const futuresRow = (root?: string): { question: string; more: string } => root
  ? { question: `Does ${root} go 40 points up before 20 down?`, more: "Set the levels, the times and the costs yourself." }
  : { question: "Load a short sample of NQ and ES, then test levels, breakouts and costs on it.", more: "" };
export const accountRow = (title: string) => `Would “${title}” have passed a prop-firm evaluation?`;
export const accountOf = (t: Tested) => `/account?backtest=${t.ref.replace("result:", "")}`;

const same = (x: string) => x.toLowerCase().replace(/[“”„"«»]/g, "").replace(/[’‘]/g, "'").replace(/\s+/g, " ").trim().replace(/[.?!]+$/, "");

/** The page a typed text asks for when it is one of these rows as it stands; null for anything else, which is a question to be read. */
export function opens(typed: string, tested: Tested[], root?: string): string | null {
  const t = same(typed), row = futuresRow(root);
  if (t === same(`${row.question} ${row.more}`) && (row.more || !root)) return "/futures";
  const one = tested.find((x) => t === same(accountRow(x.title)));
  return one ? accountOf(one) : null;
}
