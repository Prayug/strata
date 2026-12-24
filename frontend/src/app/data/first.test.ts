import assert from "node:assert/strict";
import { test } from "node:test";
import { difference, type Trade } from "./first";

const t = (entry: string, exit: string | null, reason: string, pnl: number, strike: number, paid: number, got: number | null): Trade =>
  ({ entry_time: `2026-05-18T${entry}:00`, exit_time: exit && `2026-05-18T${exit}:00`, exit_reason: reason, pnl, legs: [{ right: "C", strike, entry_price: paid, exit_price: got }] });

test("two calculations that differ on a day are set beside each other, with what each did", () => {
  assert.equal(difference({ date: "2025-06-26", agree: false, engine: t("09:32", "10:39", "underlying_target", 281.7, 378, 1.16, 3.99), reference: t("09:32", "10:36", "underlying_target", 255.7, 378, 1.16, 3.73) }),
    "Both bought the 378 call at 09:32 for $1.16. Strata sold it at 10:39 for $3.99 and made $281.70; the second calculation sold it at 10:36 for $3.73 and made $255.70.");
  assert.equal(difference({ date: "2026-05-18", agree: false, engine: t("09:31", "16:00", "time_exit", -216.65, 472, 2.16, 0), reference: t("09:32", null, "open", -122.65, 475, 1.22, null) }),
    "Strata bought the 472 call at 09:31 for $2.16, held it to the close, where it was worth nothing, and lost $216.65. The second calculation bought the 475 call at 09:32 for $1.22, held it to the close, where it was worth nothing, and lost $122.65.");
});
