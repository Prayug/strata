import { int } from "@/pages/v12/format";
import { shownFile } from "./shown";

/** Beside the count of a filtered list: the rows it shows, as a file. The file's name says how many of all it holds. */
export function ShownCsv({ id, file, shown, all, more }: { id: string; file: "trades" | "sessions"; shown: (string | number)[]; all: number; more?: Record<string, string> }) {
  const href = shownFile(id, file, shown, all, more);
  return href && <a className="lnk quiet" href={href} download data-testid="shown-csv">{shown.length === 1 ? "This one as CSV" : `These ${int(shown.length)} as CSV`}</a>;
}
