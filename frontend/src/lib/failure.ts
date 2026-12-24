/* Why a job ended without a result, as a page says it. The stored text begins with the program's name for the failure and, for a job, ends with the
   list of places in the code it passed through: those stay in the record and in Strata's log, never on a page. */
export function plainFailure(text: string | null | undefined): string {
  const said = String(text ?? "").split(/\n?Traceback \(most recent call last\):/)[0].trim().replace(/^(?:[A-Za-z_]+\.)*[A-Z][A-Za-z_]*(?:Error|Exception|Unavailable|Refused|Interrupt|Exit|Timeout|Warning|Readings|Archive|Failure|Failed): */, "")
    .replace(/ \((?:[a-z0-9_-]+\/){2,}[^()\s]*\)/gi, "").trim();
  return said || "It stopped for a reason that was not recorded in words.";
}
