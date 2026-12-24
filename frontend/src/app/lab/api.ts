/* The research lab's routes (backend/strata/api/lab_api.py). Every figure on its pages is the server's (strata.lab). */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";

export const CLASSES = ["Awaiting prospective validation", "Survived historical validation", "Promising but unvalidated", "Exploratory", "Inconclusive", "Rejected"] as const;
export type LabClass = (typeof CLASSES)[number];

export interface Limits { families: number; configurations: number; seconds: number; candidates_per_family: number }
export interface Steps { development: [string, string]; validation: [string, string]; holdout: [string, string] }
export interface Summary {
  families: number; configurations: number; candidates: number; validated: number; holdouts_spent: number; findings: number; investigations: number;
  by_class: Record<string, number>;
  /** the years each step of the test uses, first and last day */
  years?: Steps;
  /** the same for option ideas, which have periods of their own, and how many of the ideas are about options */
  option_years?: Steps; option_ideas?: number;
  /** every family name in the record, and the ones not counted as hypothesis families (a superseded copy, a smoke or probe check) */
  families_recorded?: number; families_not_counted?: { family: string; reason: "superseded" | "no_finding"; rows?: number }[];
  rows?: number; candidates_recorded?: number;
  /** findings files in the record; `findings` counts rows after merging those that record the same configuration and figures */
  findings_recorded?: number;
  investigation_limits?: { defaults: Limits; hard_caps: Limits; max_grid: number };
  /** why nothing can be added to this lab record (a merged program record), or null */
  read_only?: string | null;
  /** contract C-B: what the owner can do about a read-only record, in plain words, or null */
  read_only_help?: string | null;
  /** questions can be asked: into this record, or into the owner's own beside a closed one */
  can_ask?: boolean;
  /** beside a closed record: what the owner's own holds (zeros before anything was asked); its rules and ideas are in the totals above */
  own?: { findings: number; investigations: number; configurations: number };
}

/** contract C-A: the unit of a lab figure: basis points of the amount traded (a share rule) or dollars (an options plan) */
export type LabUnit = "bp" | "usd";
export type ValidationState = "ok" | "refused" | "none";

/** What the server says about a finding in plain words (api/lab_words.py): the name it goes by, its verdict, and each reason. */
export interface Said {
  name: string; verdict: "held" | "promising" | "lead" | "open" | "failed"; verdict_words: string; why: { key: string; short: string; text: string; written: string }[];
  /** the version of the options engine its figures come from, when that engine was corrected afterwards */
  old_engine: string | null;
}

export interface FindingRow extends Partial<Said> {
  /** beside a closed record: asked by the owner (true) or part of the closed record (false) */
  own?: boolean;
  /** every word it can be found by, the record's short codes written out */
  find?: string;
  id: string; class: LabClass; title: string; family: string; team: string | null; investigation: string | null; symbol?: string | null;
  trials_family: number | null; trials_program: number | null; synthetic_data: boolean; holdout: string; reasons?: string[];
  /** a market-neutral pair: the figures of the row are one leg's; the pair's own development figures where the record has them */
  rules?: Record<string, any> | null; one_leg?: boolean; pair_dev_mean_bp?: number | null; pair_dev_trades?: number | null;
  dev_trades: number | null; dev_mean_bp: number | null; dev_ci_bp: [number, number] | null; val_trades: number | null; val_mean_bp: number | null; holdout_mean_bp: number | null;
  /** the server's: validation's mean has the opposite sign of development's (such a row is listed after every row that kept its sign) */
  reversed_in_validation?: boolean;
  /** other findings that record the same configuration on each split with the same class and figures, merged into this row */
  also_recorded_as?: string[];
  /** trials_family / trials_program are the registry's distinct configurations now; these are what the finding recorded when written */
  trials_family_when_written?: number | null; trials_program_when_written?: number | null;
  /** contract C-A: the row's figures in their own unit (dev_mean_bp/val_mean_bp are null for an options row), and validation's state */
  unit?: LabUnit; dev_mean?: number | null; val_mean?: number | null; validation?: ValidationState; validation_reason?: string | null;
}
export interface FindingsResponse { findings: FindingRow[]; total: number; trials_program: number; total_recorded?: number; merged?: number }

export interface SplitFigures {
  split: "development" | "validation" | "holdout"; evaluation: string; trades: number | null; sessions: number | null; first: string | null; last: string | null;
  /** "protocol_split": no session calendar is stored with the record, so first/last are the bounds of the protocol's split */
  period_basis?: "sessions" | "protocol_split" | null;
  mean_bp: number | null; ci_bp: [number | null, number | null] | null; p_one_sided: number | null;
  excess_mean_bp: number | null; excess_ci_bp: [number | null, number | null] | null; excess_p: number | null;
  placebo: { p: number | null; mean_bp: number | null; range_95: [number, number] | null; draws: number | null } | null;
  mean_bp_2x: number | null; mean_bp_4x: number | null; mean_bp_optimistic: number | null; win_rate: number | null; profit_factor: number | null;
  max_drawdown_bp: number | null; worst_day_bp: number | null; exits: Record<string, number> | null; time: string | null; data_fingerprint: string | null;
  /** contract C-A: the same figures in their own unit. An options split (usd) has the backtest's own per-trade interval and two-sided
   * t-test p (`p_value`), its worst TRADE (`worst_kind`), and no drift, placebo or cost-stress figures (null) */
  unit?: LabUnit; mean?: number | null; ci?: [number | null, number | null] | null; p_value?: number | null; p_kind?: "one_sided_bootstrap" | "two_sided_t";
  mean_2x?: number | null; mean_4x?: number | null; excess_mean?: number | null; excess_ci?: [number | null, number | null] | null;
  worst?: number | null; worst_kind?: "day" | "trade"; max_drawdown?: number | null; net_total?: number | null; headline?: string | null;
}
export interface Heatmap { x: string; y: string | null; x_values: unknown[]; y_values: unknown[]; z: (number | null)[][]; metric: string; marked?: unknown; fixed?: Record<string, unknown> }
export interface Cumulative { split: string; evaluation: string; sessions: number; x: (string | number)[]; x_kind: "date" | "session_index"; y_bp: number[] | null; unit?: LabUnit; y?: number[] }
export interface FindingFull {
  record: Record<string, any>;
  said?: Said;
  splits: SplitFigures[];
  charts: { per_year: { year: string; split: string; trades: number | null; mean_bp: number | null }[]; cumulative: Cumulative[]; heatmap: Heatmap | null;
            heatmap_missing?: "options" | "single_configuration" | "custom_not_in_grid" | "not_in_grid" | "custom_layout" | "layout" | "no_rules" | null;
            stability_now?: { stable: boolean | null; share_positive?: number; neighbours?: number; missing?: number; own_over_median?: number | null; own_mean_bp?: number | null; neighbour_median_bp?: number | null; reason?: string } | null;
            cost_stress: Record<string, number | boolean | null> | null };
  holdout: { available: boolean; confirm: string | null; status: string | null; candidate?: string | null; /** why it is closed, when the record itself knows */ why?: string | null };
  /** the server's: validation's mean has the opposite sign of development's */
  reversed_in_validation?: boolean;
  unit?: LabUnit; validation?: ValidationState; validation_reason?: string | null; read_only?: string | null; own?: boolean;
  /** whether "Run it again" can run here, and why not ("read_only": nothing is run or recorded on a read-only record) */
  rerun?: { available: boolean; reason: "read_only" | "options" | "no_evaluation" | null; detail: string | null };
  /** how the list shows it: its own row, or merged into another finding's row */
  listed?: { row: string | null; merged_into: string | null; also_recorded_as: string[] };
  search?: { family_now: number | null; program_now: number; family_when_written: number | null; program_when_written: number | null;
             /** the family-wise test over the family's development rows as the registry holds them now (the same source as family_now) */
             family_wise_now?: { spa_p: number | null; rc_p: number | null; own_p: number | null; trials: number | null; level: number; configurations: number; error?: string | null } | null };
  pair?: { one_leg: true; pair: string | null; leg_ids: string[] | null; mean_bp_2x: number | null; mean_bp_4x: number | null;
           development: { trades: number | null; mean_bp: number | null; ci: [number, number] | null; p: number | null; win: number | null; worst_day_bp: number | null; max_dd_bp: number | null } | null;
           placebo: { p: number | null; mean_bp: number | null; range_95: [number, number] | null } | null } | null;
}

export interface InvestigationRow {
  own?: boolean;
  id: string; title: string; question: string; symbols: string[]; started: string; configurations_used: number; seconds_used: number; concluded: boolean;
  classes: Record<string, string> | null; synthetic: boolean; holdouts: number; families: number; candidates: number; findings: string[];
  /** from the registry: every recorded evaluation (what the budget counts) and the distinct configurations among them */
  evaluations?: number; configurations?: number;
  /** the reason it was refused (nothing could be evaluated), or null */
  refused?: string | null;
}
/** How an idea ended: the server's key (backend/strata/api/lab_words.py VERDICT). */
export type Verdict = "held" | "promising" | "lead" | "open" | "failed";
export interface InvestigationFull {
  id: string; question: string; title: string; symbols: string[]; started: string; synthetic: boolean; data_fingerprint: string;
  limits: Limits; budget: Record<string, number>; evaluated?: { evaluations: number; configurations: number };
  families: { name: string; family: string; verdict: Verdict | null; verdict_words: string; hypothesis: string; mechanism: string; refutation: string; base: Record<string, any> | null; axes: Record<string, unknown[]> | null; configurations: number; valid: number; invalid: number;
              positive_after_costs: number; family_p: Record<string, any> | number | null; regions: any; stable_configurations: number | null; centre: Record<string, any> | null; seconds: number }[];
  candidates: { name: string; candidate: string; development_id: string; validation_id: string | null; stable: boolean | null }[];
  conclusion: { summary: string; findings: string[]; classes: Record<string, string>; time: string } | null;
  holdouts: { finding: string; candidate: string; evaluation: string; class: string; time: string }[];
  record: Record<string, any>;
  /** refused: its reason, and each family's pre-registration recorded with the refusal (users r2 A16) */
  refused?: { reason: string | null; time: string | null; families: { name: string; hypothesis: string; mechanism: string; refutation: string; base: unknown; grid: unknown; reason: string; time: string }[] } | null;
  read_only?: string | null;
}

/** One evaluation's rerun as the page reports it: `result` when it ran, `error` when it could not be run (a refusal or a failed request,
 * which is not a failed reproduction). */
export interface RerunOutcome { id: string; result?: Rerun; error?: string }
export interface Rerun {
  rerun_of: string; new_id: string; seconds: number; same_data: boolean; same_code: boolean; figures: Record<string, [unknown, unknown]>;
  vectors_identical: boolean; figures_identical: boolean; reproduced: boolean;
}
export interface HoldoutResult { finding: string; candidate: string; holdout: Record<string, any>; class_before: string; class: string; reasons: string[] }

const K = ["v13-lab"] as const;
export const useSummary = () => useQuery({ queryKey: [...K, "summary"], queryFn: () => api.get<Summary>("/api/lab/summary"), retry: false, staleTime: 15_000 });
export const useFindings = () => useQuery({ queryKey: [...K, "findings"], queryFn: () => api.get<FindingsResponse>("/api/lab/findings?limit=1000"), retry: false, staleTime: 15_000 });
export const useFinding = (id: string) =>
  useQuery({ queryKey: [...K, "finding", id], queryFn: () => api.get<FindingFull>(`/api/lab/findings/${encodeURIComponent(id)}`), enabled: !!id, retry: false, staleTime: 60_000 });
export const useInvestigations = () => useQuery({ queryKey: [...K, "investigations"], queryFn: () => api.get<{ investigations: InvestigationRow[] }>("/api/lab/investigations"), retry: false });
export const useInvestigation = (id: string) =>
  useQuery({ queryKey: [...K, "investigation", id], queryFn: () => api.get<InvestigationFull>(`/api/lab/investigations/${encodeURIComponent(id)}`), enabled: !!id, retry: false });

/** Evaluates each recorded split again, one after the other (each rerun is itself recorded in the registry). */
export function useRerun() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (ids: string[]) => {
      const out: RerunOutcome[] = [];
      for (const id of ids) {
        try { out.push({ id, result: await api.post<Rerun>(`/api/lab/rerun/${encodeURIComponent(id)}`) }); }
        catch (e: any) { out.push({ id, error: e?.message ?? String(e) }); }
      }
      return out;
    },
    onSettled: () => { qc.invalidateQueries({ queryKey: [...K, "summary"] }); },
  });
}

export function useSpendHoldout(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (confirm: string) => api.post<HoldoutResult>(`/api/lab/findings/${encodeURIComponent(id)}/holdout`, { confirm }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: [...K] }); },
  });
}

/** Where a lab id has its page, for `/r/<id>` (users r1 A12: the assistant's lab links pointed there and read "There is no saved
 * result"). Asks the lab's /api/lab/page-of route only when `enabled` (the result route already answered 404): a finding, an
 * investigation, or an evaluation (the finding that records it) gives its /discover address; anything else gives null. */
export function useLabPageOf(id: string | undefined, enabled: boolean) {
  return useQuery({
    queryKey: [...K, "page-of", id], enabled: enabled && !!id, retry: false, staleTime: 60_000,
    queryFn: () => api.get<{ page: string }>(`/api/lab/page-of/${encodeURIComponent(id!)}`).then((x) => x.page, () => null),
  });
}
