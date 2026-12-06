export const meta = {
  name: 'strata-v11-third-review-of-the-last-corrections',
  description: 'Independent check of the volatility answer as it stands after the last correction, each finding checked by a second agent',
  phases: [
    { title: 'Review', detail: 'one reviewer per part' },
    { title: 'Check', detail: 'a second agent tries to refute each reviewer\'s findings' },
  ],
}

const S = '<scratch>'
const R = '<repository>'
const T = S + '/v11/posteval/tail'

const RULES = `
Rules for this task (all of them matter):
- You are reviewing. Change nothing in ${R}. Write only inside your own folder (given below); create it if needed.
- Do not open: ${R}/docs/v11_evidence, ${R}/.env, ~/.claude, ${S}/v11/posteval/round2, ${S}/v11/posteval/round3,
  ${S}/v11/posteval/final_review, ${S}/v11/posteval/repair_review, or the other reviewer's folder. Under ${T} open only
  ${T}/pre3, ${T}/tail3.diff, ${T}/pre, ${T}/tail_all_reasoning.diff and your own folder (no other folder or script there). Do not open
  ${R}/backend/strata/plan/recheck.py, ${R}/backend/strata/plan/study.py, ${R}/backend/strata/plan/audit.py or
  ${R}/backend/strata/research/reference_options.py: they are not part of this change.
- Python: ${R}/backend/.venv/bin/python -B, with PYTHONDONTWRITEBYTECODE=1 STRATA_INSTANCE_GUARD=0 STRATA_NO_DOTENV=1
  STRATA_OFFLINE=1 and NUMBA_CACHE_DIR set to a folder inside your own folder. Run tests from ${R}/backend as
  "-m pytest -p no:warnings -q -o addopts= -p no:cacheprovider <files>". Never start a server, never run
  "python -m strata.mcp_server", never run anything that writes into ${R}/data. No network. No new packages.
- To see what a test holds, copy ${R}/backend/strata and ${R}/backend/tests into your own folder, undo ONE change in the copy,
  and run the test there with PYTHONPATH set to the copy (print strata.__file__ to be sure which code ran). Remove the copy
  afterwards. Never undo anything in ${R} itself.
- The stored market history, if you need it, is read-only at STRATA_DATA_DIR=${S}/v11/posteval/data (a throw-away
  database beside a link to the history). Give every run its own results folder inside your folder.
- Report only what you reproduced. For every finding give the exact command or script and what it printed. If you could not
  reproduce a suspicion, list it under "suspicions_not_reproduced", not as a finding.
- Severity words: wrong_result (a figure or a decision is wrong), fails_open (a limit or a check can be passed),
  false_statement (a sentence shown to a user, a model or a reader of the code says something untrue), test_gap (a change no
  test holds), minor.
- Say for each finding whether these last corrections introduced it ("by_these_changes") or it was there in the tree before them
  ("before_these_changes"): the tree before is at ${T}/pre3 (same layout as the repository), the diff is ${T}/tail3.diff.
`

const FINDINGS = {
  type: 'object',
  properties: {
    changes_examined: { type: 'array', items: { type: 'object', properties: {
      change: { type: 'string' }, does_what_it_says: { type: 'boolean' }, held_by_a_test: { type: 'boolean' }, how_checked: { type: 'string' } },
      required: ['change', 'does_what_it_says', 'held_by_a_test', 'how_checked'] } },
    findings: { type: 'array', items: { type: 'object', properties: {
      id: { type: 'string' }, title: { type: 'string' },
      severity: { type: 'string', enum: ['wrong_result', 'fails_open', 'false_statement', 'test_gap', 'minor'] },
      introduced: { type: 'string', enum: ['by_these_changes', 'before_these_changes'] },
      file: { type: 'string' }, what_is_wrong: { type: 'string' }, reproduction: { type: 'string' }, smallest_correction: { type: 'string' } },
      required: ['id', 'title', 'severity', 'introduced', 'file', 'what_is_wrong', 'reproduction', 'smallest_correction'] } },
    suspicions_not_reproduced: { type: 'array', items: { type: 'string' } },
    tests_run: { type: 'array', items: { type: 'string' } },
    forbidden_files_opened: { type: 'array', items: { type: 'string' } },
    files_written_outside_own_folder: { type: 'array', items: { type: 'string' } },
  },
  required: ['changes_examined', 'findings', 'suspicions_not_reproduced', 'tests_run', 'forbidden_files_opened', 'files_written_outside_own_folder'],
}

const VERDICTS = {
  type: 'object',
  properties: {
    verdicts: { type: 'array', items: { type: 'object', properties: {
      id: { type: 'string' }, real: { type: 'boolean' }, severity_agreed: { type: 'boolean' }, introduced_agreed: { type: 'boolean' },
      what_i_ran: { type: 'string' }, what_it_printed: { type: 'string' }, comment: { type: 'string' } },
      required: ['id', 'real', 'severity_agreed', 'introduced_agreed', 'what_i_ran', 'what_it_printed', 'comment'] } },
    forbidden_files_opened: { type: 'array', items: { type: 'string' } },
    files_written_outside_own_folder: { type: 'array', items: { type: 'string' } },
  },
  required: ['verdicts', 'forbidden_files_opened', 'files_written_outside_own_folder'],
}

const PARTS = args.parts

function reviewPrompt(p) {
  return `You are reviewing a small set of changes to a Python application (Strata, a market research tool; repository at ${R}).
The changes were made by the developer to correct what two reviews of the developer's previous corrections had found, and nobody else has looked at the last of them. Your job is to find
what is wrong with them: a case they get wrong, a statement that is untrue, something they broke, a change no test holds.
Assume there is something to find, and do not report that they are fine unless you tried hard to break them.

Your part: ${p.title}

What each change in your part is meant to do (the developer's words; check them, do not trust them):
${p.changes.map((c, i) => `  ${i + 1}. ${c}`).join('\n')}

The files of your part: ${p.files.join(', ')}
The tree before these changes: ${T}/pre3   The diff: ${T}/tail3.diff   The tree after: ${R}
Your own folder: ${T}/review3/${p.key}

What to look at in particular:
${p.look.map(c => `  - ${c}`).join('\n')}
${RULES}
Return the structured report. "changes_examined" has one entry per numbered change above.`
}

function checkPrompt(p, rep) {
  return `A reviewer examined a small set of changes to a Python application (Strata; repository at ${R}) and reported the findings
below. Your job is to try to REFUTE each one: run it yourself, with your own script, and say whether it is real. A finding you
cannot reproduce is not real. Also say whether you agree with its severity and with whether the changes introduced it (the tree
before the changes is at ${T}/pre3, the diff is ${T}/tail3.diff, the tree after is ${R}).

The part reviewed: ${p.title}
The files: ${p.files.join(', ')}
Your own folder: ${T}/review3/${p.key}_check   (do not open ${T}/review3/${p.key} or any other reviewer's folder)

The findings:
${JSON.stringify(rep.findings, null, 1)}
${RULES}
Return one verdict per finding id.`
}

phase('Review')
const out = await pipeline(
  PARTS,
  p => agent(reviewPrompt(p), { label: `review:${p.key}`, phase: 'Review', schema: FINDINGS, model: 'opus' }),
  (rep, p) => {
    if (!rep) return null
    if (!rep.findings.length) return { key: p.key, report: rep, check: { verdicts: [], forbidden_files_opened: [], files_written_outside_own_folder: [] } }
    return agent(checkPrompt(p, rep), { label: `check:${p.key}`, phase: 'Check', schema: VERDICTS, model: 'opus' })
      .then(v => ({ key: p.key, report: rep, check: v }))
  }
)
return out
