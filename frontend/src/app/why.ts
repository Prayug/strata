/** Why a run was refused: the reasons themselves, not only that there are some. */
export function why(e: { message?: string; problems?: { message: string }[] } | null | undefined): string {
  const said = [...new Set((e?.problems ?? []).map((p) => p.message).filter(Boolean))].slice(0, 4);
  return said.length ? said.join(" ") : e?.message || String(e);
}
