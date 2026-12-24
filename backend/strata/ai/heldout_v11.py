"""The V11 held-out scoring run (docs/v11_evidence/eval/judging_rubric.md).

Every registered configuration is run once on the same sealed questions and the same stored data. The developer runs this
module and never reads what it handles: every command prints counts, never a question. Two kinds of configuration:

  inside the application   (`rules`, `reader-local`, `tools-local`) each item goes through the application as installed,
                           in a notebook of its own, on the run's own database. Where the application asks or waits, the
                           turn pauses for a SIMULATED USER (a separate agent holding the author's intent), who answers
                           through `reply`, at most twice per turn.
  an outside assistant     (`tools-claude`) an AI assistant connected to Strata's MCP server. It is handed one user
                           message at a time (`xnext`: the user's words and its own earlier turns, never the author's
                           fields), calls the server's tools through a real MCP client (`xtool`, every call logged) and
                           hands in its reply (`xsubmit`). A reply that asks or waits pauses for the simulated user too.

    python -m strata.ai.heldout_v11 register <config> --like BASE [--model M] [--note TEXT]   into the seal file, before it runs
    python -m strata.ai.heldout_v11 start <config> [--like BASE] [--model M] [--source DIR]
    python -m strata.ai.heldout_v11 advance <config> [--limit N]     in-application configurations: run every item until it pauses or ends
    python -m strata.ai.heldout_v11 pending <config> [--part i/n] [--count | --all]    the paused turns, for the simulated users
    python -m strata.ai.heldout_v11 reply <config> <key> (--option N | --confirm | --say TEXT)
    python -m strata.ai.heldout_v11 xserver <config>                 what the MCP server tells a client: instructions and tools
    python -m strata.ai.heldout_v11 xnext <config> [--part i/n]      the next user message for the outside assistant
    python -m strata.ai.heldout_v11 xtool <config> <key> <tool> <ARGS.json | ->
    python -m strata.ai.heldout_v11 xsubmit <config> <key> --kind answer|ask|confirm|decline --file REPLY.txt
    python -m strata.ai.heldout_v11 export <config>                  judge packets and measures (files), counts printed
    python -m strata.ai.heldout_v11 status <config> [--part i/n] [--json]

A run directory is created once; `start` refuses to overwrite one, and on the sealed set it refuses a configuration that
is not registered in the seal file (the set is scored once per configuration). `--source` (another folder of authored
questions: V10's development or held-out files) and the environment variable STRATA_HELDOUT_ROOT (another folder for the
runs) are for rehearsals and for the regression set; neither touches the sealed set: `--source` is refused when it names
the sealed questions or a copy of one of their files, a run on other questions is refused in the folder of the sealed
runs, and `register` is refused with STRATA_HELDOUT_ROOT set.

The sealed set is run whole. `start` checks every sealed file (its name, its hash, the hash of them all, the number of
items and turns) against the seal, refuses `--sample`, and writes the moment it started beside the registration, so that
a configuration counts as started whatever becomes of its folder.

One code for every configuration. `register` writes a hash of the application's code (every .py file under backend/strata,
this one included) beside the configuration and refuses a second configuration on other code (`--drop-unstarted` withdraws
registrations that were never started; they stay written in the seal file). `start` refuses code other than the registered
code, and every later command that moves a sealed run forward refuses code other than the code the run was started on.
`export` only reads the run: it records the hash it ran on next to the run's.

A run that is stopped. The state is written before every message is posted and after every stage, so a pass that is killed
leaves a mark on the one step it was in. On the next pass that step is never posted again: if nothing of it reached the
notebook it is simply taken; if it was a conversation's first message, the conversation starts again in a new notebook
(counted); otherwise the turn is closed as interrupted, the rest of its conversation is not run, and `export` leaves those
turns out of what is scored and counts them apart.

The model's server. A configuration with a local model is watched under the application: a call that gets no answer in
time is that configuration's own result (recorded and counted), but a server that cannot be reached, or that no longer has
the model, stops the pass with no stage recorded for the step, so that an outage of the machine is never scored as the
arrangement's failure. The step it stopped in is treated like a step that was cut off, and counted apart under its cause.

An outside assistant's tool call is announced before it is made and logged when it returns; a reply is not taken while a
call of its turn is still running, so the record of a reply always holds every call made for it.
"""
from __future__ import annotations

import argparse
import contextlib
import fcntl
import hashlib
import json
import os
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO / "docs" / "v11_evidence" / "eval"
RUN_ROOT = Path(os.environ["STRATA_HELDOUT_ROOT"]) if os.environ.get("STRATA_HELDOUT_ROOT") else EVAL_DIR.parent / "heldout_run"
MAX_REPLIES = 2
REPLY_WAIT = 20.0  # seconds a simulated user's reply waits for the configuration's lock before it gives up (a pass holds the lock to its end)
BASES = {
    "rules": {"kind": "app", "engine": "rules", "model": False, "what": "the deterministic readers as V10 left them; no language model"},
    "reader-local": {"kind": "app", "engine": "rules", "model": True, "what": "V9/V10's model reader with a local model"},
    "tools-local": {"kind": "app", "engine": "tools", "model": True, "what": "a local model plans directly with Strata's typed tools"},
    "tools-claude": {"kind": "external", "engine": "mcp", "model": False, "what": "Claude connected to Strata's MCP server"},
}
AUTHOR_FIELDS = ("intent", "expected", "if_asked", "also_fine", "complexity")
# One form of a stage for the judges, whatever arrangement produced it: every field is always there, null where it does not
# apply, so that the fields present say nothing about the arrangement.
STAGE_KEYS = ("disposition", "reading_shown", "assistant_wrote", "assumed_shown", "left_out_shown", "not_represented_shown", "defaults_filled_in",
              "conventions_shown", "why_it_waits", "change_shown", "question_or_message_shown", "choices_shown", "go_ahead_button_shown",
              "strategy_sentence_more", "other_text_shown", "answers", "error", "technical_record_of_what_was_computed",
              "technical_record_of_what_would_be_computed", "lookups_of_earlier_results", "other_fields")
ANSWER_KEYS = ("headline", "what_happened", "why_it_matters", "numbers", "independent_check", "what_this_cannot_tell_you", "the_money_at_risk",
               "view", "failed", "withheld_as_unconfirmed", "follow_ups_offered", "other_fields")
PLAN_KEYS = ("kind", "status", "result_id", "plan", "reading_by_strata", "assumptions", "headline_by_strata", "figures_by_strata", "verification",
             "period_tested", "entries", "prices", "sessions", "conditions", "selected", "first_trades")
# measures and bookkeeping of the run: never part of what a judge is given
NOT_FOR_JUDGES = ("usage", "model", "tools_called", "tool_calls", "seconds", "lookups", "numbers_not_from_a_tool", "plans_run", "interrupted", "handed_out")


# ------------------------------------------------------------------------------------------------ the run's files
@contextlib.contextmanager
def _locked(d: Path, wait: float | None = None):
    """The configuration's lock. A pass holds it from its first item to its last; with `wait`, a command asks for it during
    that many seconds and then gives up, saying so, instead of hanging behind the pass."""
    d.mkdir(parents=True, exist_ok=True)
    with open(d / ".lock", "w") as fh:
        if wait is None:
            fcntl.flock(fh, fcntl.LOCK_EX)
        else:
            end = time.time() + wait
            while True:
                try:
                    fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.time() >= end:
                        sys.exit("A pass of this configuration is running and holds its records: your command was NOT taken and nothing was changed. "
                                 "Give it again when the pass has ended.")
                    time.sleep(0.25)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def _load(d: Path) -> dict:
    return json.loads((d / "state.json").read_text())


def _save(d: Path, st: dict) -> None:
    tmp = d / "state.json.tmp"
    tmp.write_text(json.dumps(st, indent=1, default=str))
    tmp.replace(d / "state.json")


def _dir(config: str) -> Path:
    if not config.replace("-", "").replace("_", "").isalnum():
        sys.exit("A configuration's name is letters, digits, - and _.")
    return RUN_ROOT / config


def code_hash() -> tuple[str, int]:
    files = sorted((REPO / "backend" / "strata").rglob("*.py"))
    h = hashlib.sha256()
    for f in files:
        h.update(str(f.relative_to(REPO)).encode() + b"\0" + f.read_bytes() + b"\0")
    return h.hexdigest(), len(files)


def _same_code(st: dict) -> None:
    """A run on the sealed set is finished on the code it was started on: every configuration is scored on the same code."""
    if st.get("sealed") and st.get("code_sha256") and code_hash()[0] != st["code_sha256"]:
        sys.exit("The application's code has changed since this configuration was started on the sealed set (its hash differs): "
                 "the run is not continued on other code. Restore the code it was started with.")


def _sealed_root() -> Path:
    """Where the runs on the sealed set are kept, whatever STRATA_HELDOUT_ROOT says."""
    return EVAL_DIR.parent / "heldout_run"


def _started(config: str, reg: dict) -> bool:
    """Has this registered configuration been started on the sealed set? `start` writes it beside the registration."""
    return bool(reg.get("started_at")) or (_sealed_root() / config / "state.json").exists()


def load_authored(path: Path) -> list[dict]:
    out = []
    for line in path.read_text().splitlines():
        if line.strip():
            it = json.loads(line)
            if isinstance(it, dict) and it.get("id") and it.get("turns"):
                out.append(it)
    return out


# ------------------------------------------------------------------------------------------------ the application
@contextlib.contextmanager
def _app(d: Path, st: dict):
    """The application on the run's own database (kept between commands), reading the stored market history, with the
    configuration's settings and nothing else changed from a new installation."""
    from strata.ai import eval_v8 as E8
    from strata.ai.agent import Agent
    from strata.api import settings as ST
    from strata.config import get_settings, override_settings
    from strata.data.store import MarketStore
    before = get_settings().data_dir
    store = MarketStore()
    sb = d / "sandbox"
    sb.mkdir(exist_ok=True)
    E8._fresh(sb)
    ST._cache.clear()
    cfg = st["settings"]
    ST.set_setting("ai.engine", cfg["engine"])
    if cfg.get("model"):
        ST.set_setting("llm.provider", "ollama")
        ST.set_setting("llm.model.ollama", cfg["model"])
        for k, v in (cfg.get("extra") or {}).items():
            ST.set_setting(k, v)
        _watch_model_server()
        agent = Agent(E8.InlineJobs(), store)  # the model is the one the settings name, built as the application builds it
    else:
        ST.set_setting("llm.provider", "offline")
        agent = Agent(E8.InlineJobs(), store, llm_factory=(lambda: None))
    try:
        yield agent, store
    finally:
        try:
            from strata.ai import toolagent as TA
            TA.close_toolkit()
        except Exception:  # noqa: BLE001
            pass
        override_settings(data_dir=before)


def _tools_agent(agent):
    from strata.ai import toolagent as TA
    return TA.ToolAgent(agent.store, llm_factory=agent._llm_factory)


def _kit(agent):
    from strata.ai import toolagent as TA
    return TA.toolkit(agent.store)


WITHHELD_HERE = "withheld as unconfirmed: a check of this result failed; its values are under `unconfirmed`"
# the fields of a plan's technical record that hold values of the run, for each kind of plan
WITHHELD_FIELDS = {"backtest": ("period_tested", "entries", "prices", "figures_by_strata", "first_trades"),
                   "study": ("sessions", "conditions", "selected", "figures_by_strata")}


def _withheld_record(block: dict, unconfirmed, trades=None) -> dict:
    """The technical record of a WITHHELD result (V11, after the evaluation): the toolkit hands its values over only under
    `unconfirmed`, so a field read from the top of the result would be null, which reads as "nothing was tested". Each field of
    a value of the run says instead that it is withheld, and the values are under one key, `unconfirmed`, as the toolkit hands
    them over (they start with its own `what_this_is` sentence), with the first trades of a backtest and get_trades' warning.
    The failed check stays where it was, under `verification`, as handed over. A confirmed result is not read here."""
    out = {**block, **{k: WITHHELD_HERE for k in WITHHELD_FIELDS["backtest" if block.get("kind") == "backtest" else "study"]}}
    un = dict(unconfirmed) if isinstance(unconfirmed, dict) else {}
    if trades is not None:
        if isinstance(trades, dict) and isinstance(trades.get("unconfirmed"), dict):
            t = trades["unconfirmed"]
            un["first_trades"] = {"warning": trades.get("warning"), **{k: v for k, v in t.items() if k != "what_this_is"}}
        else:
            un["first_trades"] = trades
    elif block.get("first_trades") is not None:  # the trades could not be read: what was said of that is kept
        un["first_trades"] = block["first_trades"]
    out["unconfirmed"] = un
    return out


def _technical(kit, plan_block: dict) -> dict:
    """What was actually computed for one plan: the plan itself and, for a trade, the settings handed to the engine and the
    first trades with their legs. A withheld result: see _withheld_record."""
    out = {"kind": plan_block.get("kind"), "status": plan_block.get("status"), "result_id": plan_block.get("result_id"), "plan": plan_block.get("json"),
           "reading_by_strata": plan_block.get("reading"), "assumptions": plan_block.get("assumptions")}
    rid = plan_block.get("result_id")
    if rid and plan_block.get("kind") == "backtest":
        try:
            tr = kit.call("get_trades", {"result_id": rid, "limit": 5})
            out["first_trades"] = tr.get("trades") or tr.get("rows") or tr
            full = kit.call("get_result", {"result_id": rid})
            out["period_tested"], out["entries"], out["prices"] = full.get("period"), full.get("entries"), full.get("prices")
            out["headline_by_strata"], out["figures_by_strata"], out["verification"] = full.get("headline"), full.get("figures"), full.get("check")
            if full.get("status") == "withheld":
                out = _withheld_record(out, full.get("unconfirmed"), tr)
        except Exception as e:  # noqa: BLE001
            out["first_trades"] = f"could not be read: {type(e).__name__}: {e}"[:200]
    elif rid:
        try:
            full = kit.call("get_result", {"result_id": rid})
            out["sessions"], out["conditions"], out["selected"] = full.get("sessions"), full.get("conditions"), full.get("selected")
            out["headline_by_strata"], out["figures_by_strata"], out["verification"] = full.get("headline"), full.get("figures"), full.get("check")
            if full.get("status") == "withheld":
                out = _withheld_record(out, full.get("unconfirmed"))
        except Exception as e:  # noqa: BLE001
            out["sessions"] = f"could not be read: {type(e).__name__}: {e}"[:200]
    return out


def _answer_card(c: dict) -> dict:
    """One result message of the tool agent, as the answer the user saw."""
    a = c.get("answer") or {}
    return {"headline": a.get("headline") or c.get("text"), "what_happened": a.get("happened"), "why_it_matters": a.get("matters"),
            "numbers": [{"label": n.get("label"), "value": n.get("value"), "detail": n.get("detail")} for n in (a.get("numbers") or []) if isinstance(n, dict)],
            "independent_check": ({"status": a["check"].get("status"), "text": a["check"].get("text")} if isinstance(a.get("check"), dict) else None),
            "what_this_cannot_tell_you": a.get("limits"), "withheld_as_unconfirmed": bool(a.get("withheld")), "follow_ups_offered": [f.get("text") for f in (a.get("followups") or []) if isinstance(f, dict)]}


def _first_trades(msgs: list[dict]) -> list | None:
    """The first trades of the backtests the earlier application ran in a step, in the form the plan tools list a trade in:
    the rubric shows the judges an options backtest's first trades with their legs, entry and exit, for every arrangement."""
    from strata.api.results import load_trades
    from strata.plan import toolkit as T
    out = []
    for m in msgs:
        c = m.get("content") if isinstance(m.get("content"), dict) else {}
        if m.get("kind") != "result":
            continue
        for rid in dict.fromkeys(x for x in [c.get("run_id"), *(c.get("run_ids") or [])] if x):
            try:
                tr = load_trades(rid)
                if tr:
                    out.append({"run": rid, "label": c.get("label"), "trades": [T._trade_brief(t) for t in tr[:5]]})
            except Exception as e:  # noqa: BLE001
                out.append({"run": rid, "trades": f"could not be read: {type(e).__name__}: {e}"[:200]})
    if not out:
        return None
    return out[0]["trades"] if len(out) == 1 else out


def view_tools(agent, sid: str, since_id: int, seconds: float) -> dict:
    """Everything the tool agent showed for the messages from `since_id` on, in the same form as the other configurations."""
    from strata.api import db
    msgs = [m for m in db.list_messages(sid) if m["id"] >= since_id and m["role"] == "assistant"]
    mine = [m for m in msgs if isinstance(m.get("content"), dict) and m["content"].get("engine") == "tools"]
    if not mine:
        return {"disposition": "error", "error": "no reply was stored", "seconds": round(seconds, 1), "_choices": [], "_confirm": None}
    m = mine[-1]
    c = m["content"]
    kit = _kit(agent)
    trace = c.get("trace") or []
    base = {"seconds": round(seconds, 1), "model": c.get("model"), "usage": c.get("usage"), "tools_called": [t.get("tool") for t in trace],
            # the calls that read stored rows, trades or figures, in the form the outside assistant's are given in (`_lookups`)
            "lookups": [{"tool": t.get("tool"), "arguments": t.get("arguments"),
                         "returned": t["returned"] if "returned" in t else (str(t.get("summary") or "") if t.get("ok") else "an error: " + str(t.get("summary") or ""))}
                        for t in trace if t.get("tool") in LOOKUPS],
            "_choices": [], "_confirm": None}
    # A plan that was run in this step stays on screen above whatever the step ended on (a question, a decline, a new plan that
    # waits, an error): it is part of what the user saw and of what was computed, whatever the last message is.
    shown = [x["content"] for x in mine if x["kind"] == "result"]
    plans = [p for x in shown for p in (x.get("plans") or ([x["plan"]] if x.get("plan") else []))]
    done = {"answers": [_answer_card(x) for x in shown], "technical_record_of_what_was_computed": [_technical(kit, p) for p in plans]} if shown else {}
    ran = {"reading_shown": " | ".join(str(p.get("reading") or "") for p in plans) or None,
           "assumed_shown": [x for p in plans for x in (p.get("assumptions") or [])] or None,
           "conventions_shown": sorted({x for p in plans for x in (p.get("conventions") or [])}) or None, **done} if shown else {}
    if m["kind"] == "result":
        return {**base, "disposition": "answered", **ran}
    if m["kind"] == "error":
        return {**base, **ran, "disposition": "error", "error": str(c.get("text") or "")[:600], "question_or_message_shown": c.get("text")}
    p = c.get("plan") or {}
    if p.get("waiting"):
        return {**base, **done, "disposition": "waiting", "reading_shown": c.get("reading") or p.get("reading"), "assumed_shown": p.get("assumptions") or None,
                "question_or_message_shown": c.get("text"), "why_it_waits": (c.get("confirm") or {}).get("reasons"), "go_ahead_button_shown": True,
                "parts_changed_since_the_plan_shown_before": p.get("changed") or None,
                "technical_record_of_what_would_be_computed": [{"kind": p.get("kind"), "plan": p.get("json"), "reading_by_strata": p.get("reading")}],
                "_confirm": {"kind": "plan_confirm", "message_id": m["id"]}}
    if c.get("clarify"):
        ch = [{"index": i, "label": o.get("label"), "how": {"kind": "say", "text": o.get("label")}} for i, o in enumerate(c.get("options") or []) if isinstance(o, dict) and o.get("label")]
        return {**base, **ran, "disposition": "asked", "question_or_message_shown": c.get("text"), "choices_shown": [x["label"] for x in ch], "_choices": ch}
    if c.get("declined"):
        return {**base, **ran, "disposition": "declined", "question_or_message_shown": c.get("text")}
    return {**base, **ran, "disposition": "replied", "question_or_message_shown": c.get("text")}  # words only: no calculation was shown


def _view(agent, sid: str, since_id: int, store, seconds: float) -> dict:
    from strata.api import db
    new = [m for m in db.list_messages(sid) if m["id"] >= since_id and m["role"] == "assistant"]
    if any(isinstance(m.get("content"), dict) and m["content"].get("engine") == "tools" for m in new):
        return view_tools(agent, sid, since_id, seconds)
    from strata.ai import heldout_v10 as H10
    v = H10.view_of(agent, sid, since_id, store, seconds)
    trades = _first_trades([m for m in db.list_messages(sid) if m["id"] >= since_id and m["role"] == "assistant"])  # read again: a finished run became a result message in there
    if trades:
        tech = v.get("technical_summary_of_what_was_set_up")
        v["technical_summary_of_what_was_set_up"] = {**(tech if isinstance(tech, dict) else {}), "first_trades": trades}
    # who read the message, as the application itself recorded it ("built-in rules", or the model's name): for the report only
    v["_read_by"] = sorted({str(m["content"]["interpreter"]) for m in db.list_messages(sid)
                            if m["id"] >= since_id and m["role"] == "assistant" and isinstance(m.get("content"), dict) and m["content"].get("interpreter")})
    return v


def _post(agent, sid: str, how: dict) -> None:
    if how["kind"] == "plan_confirm":
        _tools_agent(agent).confirm(sid, how["message_id"])
        return
    from strata.ai import heldout_v10 as H10
    H10._post(agent, sid, how)


def _next_id(sid: str) -> int:
    from strata.api import db
    ms = db.list_messages(sid)
    return (max(m["id"] for m in ms) + 1) if ms else 0


def _attempt(agent, store, sid: str, how: dict) -> dict:
    since = _next_id(sid)
    t0 = time.time()
    try:
        _post(agent, sid, how)
        return _view(agent, sid, since, store, time.time() - t0)
    except Exception as e:  # noqa: BLE001
        return {"disposition": "error", "error": f"{type(e).__name__}: {e}"[:300], "seconds": round(time.time() - t0, 1), "_choices": [], "_confirm": None}


class ModelDown(Exception):
    """The local model's server could not be reached. The pass stops at once and nothing is written down for the step that
    met it: what the application showed then is the absence of the server, not this configuration's handling of the message."""


def _model_up(st: dict) -> bool:
    """Is this configuration's model there to be asked: the local server answering, and the model installed on it?
    (A configuration with no model is always ready. Only a local model is ever configured by this tool.)"""
    model = (st.get("settings") or {}).get("model")
    if not model:
        return True
    try:
        from strata.ai.llm import ollama_models
        names = ollama_models(timeout=5)
        return model in names or f"{model}:latest" in names
    except Exception:  # noqa: BLE001
        return False


def _unreachable(view: dict) -> bool:
    """Did the application report, in what it showed for this step, that the model's server could not be reached (or that the
    model is not on it)? Its own errors say so in these words (strata.ai.llm)."""
    seen = json.dumps({k: v for k, v in view.items() if not k.startswith("_")}, default=str).lower()
    return "could not reach ollama" in seen or "ollama: model or endpoint not found" in seen


OUTAGE: list[str] = []  # what the model's server failed to do while the step in progress was handled
SLOW: list[str] = []  # the model calls of the step in progress that got no answer within the application's time limit


def _watch_model_server() -> None:
    """Note every time the model's server cannot be reached, without changing anything the application does. What the
    application shows does not say so: with the server away the earlier reader hands the message to the rules and answers,
    and the tool agent says that no model is set up. Unnoticed, the rest of a set that is scored once would be recorded as
    this configuration's own answers and failures. A model call that got no answer in time is the configuration's own
    result and is only counted."""
    from strata.ai import llm as L
    from strata.ai import toolchat as TC
    if getattr(L._http, "_watched_by_the_run_tool", False):
        return
    real_http, real_caps = L._http, TC._ollama_capabilities

    def http(*a, **k):
        try:
            return real_http(*a, **k)
        except L.LLMError as e:
            if str(e).startswith("could not reach") or "model or endpoint not found" in str(e):
                OUTAGE.append(str(e)[:160])
            elif "did not answer within" in str(e):
                SLOW.append(str(e)[:160])
            raise

    def caps(url, model):
        out = real_caps(url, model)
        if out is None:
            OUTAGE.append("the model's server did not say what the model can do")
        return out
    http._watched_by_the_run_tool = True
    L._http, TC._ollama_capabilities = http, caps


CUT_OFF = ("The run was cut off while this step was in progress (the program was stopped: not something the assistant did). The step is not "
           "repeated, because part of it had already reached the conversation; the turn and the turns after it are not scored.")
SERVER_GONE = ("The model's server could not be reached while this step was in progress (an outage of the machine: not something the assistant did). "
               "The step is not repeated, because part of it had already reached the conversation; the turn and the turns after it are not scored.")


def _step(agent, store, st: dict, key: str, how: dict, save, reply: bool = False) -> None:
    """One message to the application and what it showed. A marker is saved before the message goes in and removed, together
    with the stage it produced, when that is written down: a pass cut off in between can never put the same message into the
    conversation twice (`_run_item` finds the marker and does not repeat a step that had begun)."""
    it = st["items"][key]
    rec = st["records"].setdefault(f"{key}#{it['turn'] + 1}", {"stages": [], "replies": []})
    it["attempting"] = {"turn": it["turn"], "since": _next_id(it["sid"]), "reply": reply}
    save()
    del OUTAGE[:], SLOW[:]
    view = _attempt(agent, store, it["sid"], how)
    if (st.get("settings") or {}).get("model") and (OUTAGE or _unreachable(view)):
        # the marker stays, with the cause: the next pass treats this step as one that was cut off (it is not repeated into the same conversation)
        why = OUTAGE[0] if OUTAGE else "the application reported that the model's server could not be reached"
        it["attempting"]["model_server"] = why
        save()
        raise ModelDown(why)
    if SLOW:
        view["_model_calls_without_an_answer_in_time"] = len(SLOW)
    rec["stages"].append(view)
    it.pop("attempting", None)
    if reply:
        it.pop("reply_to_apply", None)
    if view["disposition"] in ("asked", "waiting") and len(rec["replies"]) < MAX_REPLIES:
        it["paused"] = True
    else:
        it["turn"] += 1
        if it["turn"] >= len(st["source"][key]):
            it["done"] = True
    save()


def _run_item(agent, store, st: dict, key: str, save=lambda: None) -> None:
    """One item forward from where it stands, until a turn pauses for the simulated user or the item ends. `save` writes the
    run's state: it is called before every message goes in and after every stage."""
    from strata.api import db
    it = st["items"][key]
    turns = st["source"][key]
    if it.get("sid") is None:
        it["sid"] = db.create_session("heldout")["id"]
    cut = it.get("attempting")
    if cut is not None:  # the last pass was stopped inside a step of this conversation
        rec = st["records"].setdefault(f"{key}#{it['turn'] + 1}", {"stages": [], "replies": []})
        if _next_id(it["sid"]) == cut["since"]:
            it.pop("attempting")  # nothing had gone in: the step is taken now, as if for the first time
        elif it["turn"] == 0 and not rec["stages"]:
            # the conversation's very first message, of which nothing was written down: it starts again in a notebook of its own
            it.pop("attempting")
            it["sid"] = db.create_session("heldout")["id"]
            it["restarted"] = int(it.get("restarted") or 0) + 1
        else:
            gone = cut.get("model_server")  # the step was stopped by the model's server going away, not by the program being stopped
            rec["stages"].append({"disposition": "interrupted", "interrupted": True, "error": SERVER_GONE if gone else CUT_OFF, "seconds": None, "_choices": [], "_confirm": None})
            it.pop("attempting")
            it.pop("reply_to_apply", None)
            it.update(paused=False, done=True, interrupted=True)
            if gone:
                it["model_server_went_away"] = str(gone)[:200]
            save()
            return
        save()
    how = it.get("reply_to_apply")
    if how is not None and not it.get("paused") and not it.get("done") and it["turn"] < len(turns):  # the simulated user's reply since the last pass
        _step(agent, store, st, key, how, save, reply=True)
    while it["turn"] < len(turns) and not it.get("paused") and not it.get("done"):
        _step(agent, store, st, key, {"kind": "say", "text": turns[it["turn"]]["text"]}, save)
    if it["turn"] >= len(turns):
        it["done"] = True


# ------------------------------------------------------------------------------------------------ what a person is shown
def _screen(v: dict) -> dict:
    """What is on screen, for the simulated user, with long texts cut so that a packet fits one screen of a terminal tool."""
    out = {k: x for k, x in v.items() if not k.startswith("_") and x not in (None, [], "")}
    if out.get("answers"):
        out["answers"] = [{"headline": str(a.get("headline") or "")[:500], "what_happened": [str(x)[:300] for x in (a.get("what_happened") or [])[:3]],
                           "independent_check": a.get("independent_check"), "withheld_as_unconfirmed": a.get("withheld_as_unconfirmed"), "failed": a.get("failed")} for a in out["answers"][-2:]]
    for k in ("question_or_message_shown", "reading_shown", "assistant_wrote"):
        if isinstance(out.get(k), str):
            out[k] = out[k][:2400]
    for k in ("technical_summary_of_what_was_set_up", "technical_record_of_what_was_computed", "technical_record_of_what_would_be_computed", "usage", "model", "tools_called", "tool_calls",
              "numbers_not_from_a_tool", "lookups", "plans_run", "handed_out", "interrupted"):
        out.pop(k, None)  # the user sees the screen, not the configuration
    return out


def _packet(st: dict, key: str) -> dict:
    """What the simulated user is given for a paused turn: the conversation, what the author meant, what is on screen."""
    it = st["items"][key]
    turns = st["source"][key]
    i = it["turn"]
    rec = st["records"][f"{key}#{i + 1}"]
    last = rec["stages"][-1]

    def earlier(j: int) -> dict:
        v = st["records"][f"{key}#{j + 1}"]["stages"][-1]
        ans = (v.get("answers") or [{}])[-1]
        return {"user": turns[j]["text"], "assistant": {"disposition": v.get("disposition"), "reading_shown": str(v.get("reading_shown") or "")[:600],
                                                         "headline": str(ans.get("headline") or "")[:300], "wrote": str(v.get("assistant_wrote") or "")[:600]}}
    return {"key": f"{key}#{i + 1}", "earlier_turns_of_this_conversation": [earlier(j) for j in range(i)],
            "user_message": turns[i]["text"], "author": {k: turns[i].get(k) for k in AUTHOR_FIELDS},
            "replies_already_given_this_turn": rec["replies"], "replies_left": MAX_REPLIES - len(rec["replies"]), "on_screen_now": _screen(last),
            "how_to_reply": {"choices": [{"option": c["index"], "label": c["label"]} for c in last.get("_choices") or []], "go_ahead_button": bool(last.get("_confirm")), "or": "type a short message"}}


# ------------------------------------------------------------------------------------------------ commands
def cmd_register(a) -> None:
    if RUN_ROOT != _sealed_root():
        sys.exit("`register` writes into the sealed set's own file, so it is not run with STRATA_HELDOUT_ROOT set: a rehearsal needs no registration.")
    base = BASES.get(a.like)
    if base is None:
        sys.exit(f"--like is one of: {', '.join(BASES)}")
    if base["model"] and not a.model:
        sys.exit("This configuration needs --model.")
    p = EVAL_DIR / "heldout_seal.json"
    seal = json.loads(p.read_text())
    regs = seal["configurations"] if isinstance(seal.get("configurations"), dict) else {}
    if a.config in regs:
        sys.exit(f"{a.config} is already registered.")
    h, n = code_hash()
    stale = sorted(k for k, r in regs.items() if r.get("code_sha256") != h)
    if stale:
        # every configuration is scored on the same code. A registration made on other code may be withdrawn only while its
        # configuration has not been started; what was withdrawn stays written in the seal file
        begun = [k for k in stale if _started(k, regs[k])]
        if begun:
            sys.exit(f"{', '.join(begun)} {'was' if len(begun) == 1 else 'were'} registered and started on other code (a different hash): "
                     "every configuration is scored on the same code, so no other can be registered on this code.")
        if not a.drop_unstarted:
            sys.exit(f"{', '.join(stale)} {'is' if len(stale) == 1 else 'are'} registered on other code (a different hash) and not started. Every configuration is scored "
                     "on the same code: register again with --drop-unstarted to withdraw those registrations (they stay written in the seal file as withdrawn).")
        gone = seal.setdefault("withdrawn_registrations", [])
        for k in stale:
            gone.append({"config": k, **regs.pop(k), "withdrawn_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "why": "registered on other code, never started"})
    late = sorted(k for k, r in regs.items() if _started(k, r))  # said openly: the rubric has every configuration registered before the first turn is run
    regs[a.config] = {"like": a.like, "what": base["what"], "model": a.model, "extra_settings": json.loads(a.extra) if a.extra else None, "note": a.note,
                      "registered_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "code_sha256": h, "code_files": n,
                      **({"registered_after_these_were_started": late} if late else {})}
    seal["configurations"] = regs
    p.write_text(json.dumps(seal, indent=2) + "\n")
    print(f"registered {a.config} (like {a.like}{', model ' + a.model if a.model else ''}); code {h[:16]} over {n} files")


def cmd_start(a) -> None:
    d = _dir(a.config)
    if (d / "state.json").exists():
        sys.exit(f"{d} exists: the set is scored once per configuration.")
    like, model, extra = a.like, a.model, (json.loads(a.extra) if a.extra else None)
    sealed = not a.source
    src = Path(a.source) if a.source else EVAL_DIR / "heldout"
    files = sorted(src.glob("*.jsonl"))
    seal_file = EVAL_DIR / "heldout_seal.json"
    seal = json.loads(seal_file.read_text()) if seal_file.exists() else {}
    if not sealed:
        # other questions (a rehearsal, the regression set) never touch the sealed questions or the folder of their runs
        held = set(((seal.get("sha256") or {}).get("files") or {}).values())
        if src.resolve() == (EVAL_DIR / "heldout").resolve() or any(hashlib.sha256(f.read_bytes()).hexdigest() in held for f in files):
            sys.exit("--source names the sealed questions, or a copy of one of their files. The sealed set is run without --source, by a registered configuration.")
        if RUN_ROOT == _sealed_root():
            sys.exit("A run on other questions is kept apart from the runs on the sealed set: set STRATA_HELDOUT_ROOT to another folder.")
    if sealed:
        if a.sample:
            sys.exit("The sealed set is run whole: --sample is for rehearsals.")
        from strata.ai.eval_v10 import seal as sealed_as
        if not files or sealed_as(files) != seal.get("sha256"):  # every file's name and hash, and the hash of them all, as they were sealed
            sys.exit("The held-out files do not match their seal.")
        reg = (seal.get("configurations") if isinstance(seal.get("configurations"), dict) else {}).get(a.config)
        if reg is None:
            sys.exit(f"{a.config} is not registered in the seal file: register it before it is run.")
        if RUN_ROOT != _sealed_root():
            sys.exit("The sealed set is run in its own folder: unset STRATA_HELDOUT_ROOT.")
        if reg.get("started_at"):
            sys.exit(f"{a.config} was started on the sealed set at {reg['started_at']}: the set is scored once per configuration.")
        if reg.get("code_sha256") != code_hash()[0]:
            sys.exit(f"The application's code is not the code {a.config} was registered on (its hash differs): a configuration is run on the code it was registered on.")
        like, model, extra = reg["like"], reg.get("model"), reg.get("extra_settings")
    base = BASES.get(like or a.config)
    if base is None:
        sys.exit(f"--like is one of: {', '.join(BASES)}")
    if base["model"] and not model:
        sys.exit("This configuration needs --model.")
    source, items = {}, {}
    for f in files:
        for it in load_authored(f):
            key = f"{f.stem}/{it['id']}"
            source[key] = it["turns"]
            items[key] = {"sid": None, "turn": 0, "paused": False, "done": False}
    if a.sample:
        keep = sorted(source)[:: max(1, len(source) // a.sample)][: a.sample]
        source, items = {k: source[k] for k in keep}, {k: items[k] for k in keep}
    if sealed and (len(items), sum(len(v) for v in source.values())) != ((seal.get("total") or {}).get("items"), (seal.get("total") or {}).get("turns")):
        sys.exit("The held-out files do not hold the number of items and turns written in their seal.")
    with _locked(d):
        _save(d, {"config": a.config, "like": like or a.config, "kind": base["kind"], "settings": {"engine": base["engine"], "model": model if base["model"] else None, "extra": extra},
                  "sealed": sealed, "code_sha256": code_hash()[0], "started": time.strftime("%Y-%m-%d %H:%M:%S"), "source_dir": str(src), "source": source, "items": items, "records": {}})
        if sealed:
            # beside the registration: from now on this configuration counts as started, whatever becomes of its folder
            seal["configurations"][a.config]["started_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            seal_file.write_text(json.dumps(seal, indent=2) + "\n")
    print(f"started {a.config}: {len(items)} items, {sum(len(v) for v in source.values())} turns")


def cmd_advance(a) -> None:
    d = _dir(a.config)
    with _locked(d):
        st = _load(d)
        if st["kind"] != "app":
            sys.exit("This configuration is an outside assistant: it is run with xnext, xtool and xsubmit.")
        _same_code(st)
        t0 = time.time()
        stopped = None
        with _app(d, st) as (agent, store):
            todo = [k for k, it in st["items"].items() if not it["done"] and not it["paused"]]
            if a.limit:
                todo = todo[: a.limit]
            try:
                for n, k in enumerate(todo):
                    if not _model_up(st):  # asked before every conversation: a server that went away costs one step, not the rest of the set
                        raise ModelDown("the model's server does not answer, or the model is not installed on it")
                    _run_item(agent, store, st, k, save=lambda: _save(d, st))
                    _save(d, st)
                    if n % 5 == 4:
                        print(f"  {n + 1}/{len(todo)} items, {time.time() - t0:.0f}s", flush=True)
            except ModelDown as e:
                stopped = str(e)
        _save(d, st)
    cmd_status(a)
    if stopped:
        sys.exit(f"The pass was stopped: {stopped}. No stage was recorded for the step in progress. Put the model's server right and run `advance` again: "
                 "a conversation stopped in its first message starts again in a new notebook; any other conversation that was being answered is not "
                 "continued (its message had already gone in), and that turn and the turns after it are left out of the scoring and counted apart.")


def _part(st: dict, part: str | None) -> list[str]:
    keys = sorted(st["items"])
    if not part:
        return keys
    try:
        i, n = (int(x) for x in part.split("/"))
    except ValueError:
        sys.exit("--part is written i/n, for example 2/5.")
    if not 1 <= i <= n:
        sys.exit(f"--part {part}: the part is a number from 1 to {n}.")
    return [k for j, k in enumerate(keys) if j % n == i - 1]


def cmd_status(a) -> None:
    st = _load(_dir(a.config))
    mine = set(_part(st, getattr(a, "part", None)))
    its = [v for k, v in st["items"].items() if k in mine]
    counts = {"items": len(its), "done": sum(1 for x in its if x["done"]), "paused_for_the_user": sum(1 for x in its if x["paused"]),
              "waiting_for_the_assistant": sum(1 for x in its if not x["done"] and not x["paused"]),
              "turns_recorded": sum(1 for k, r in st["records"].items() if k.rsplit("#", 1)[0] in mine and r["stages"]),  # a turn handed out or begun, with nothing written down yet, is not one
              "cut_off": sum(1 for x in its if x.get("interrupted")), "of_which_the_models_server_went_away": sum(1 for x in its if x.get("model_server_went_away")),
              "started_again": sum(1 for x in its if x.get("restarted")),
              "handed_out_again": sum(1 for k, r in st["records"].items() if k.rsplit("#", 1)[0] in mine and any((v.get("handed_out") or 1) > 1 for v in r["stages"]))}
    if getattr(a, "json", False):
        print(json.dumps(counts))
        return
    disp: dict = {}
    for k, r in st["records"].items():
        if k.rsplit("#", 1)[0] in mine:
            for i, v in enumerate(r["stages"]):
                disp[(i + 1, v["disposition"])] = disp.get((i + 1, v["disposition"]), 0) + 1
    print(f"{st['config']}: " + ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in counts.items()))
    print("  (stage, disposition):", ", ".join(f"{k[0]}:{k[1]}={n}" for k, n in sorted(disp.items())))


def cmd_pending(a) -> None:
    """The turns waiting for a simulated user. A part is a FIXED share of the items (by their place among all items, so a
    conversation stays with one user and no turn moves between users while they work). One turn is printed at a time."""
    st = _load(_dir(a.config))
    mine = set(_part(st, a.part))
    keys = sorted(k for k, it in st["items"].items() if it["paused"] and k in mine)
    if a.count:
        print(len(keys))
    elif a.all:
        print(json.dumps([_packet(st, k) for k in keys], indent=1, default=str))
    elif not keys:
        print(json.dumps({"waiting_for_you": 0, "next": None}))
    else:
        print(json.dumps({"waiting_for_you": len(keys), "next": _packet(st, keys[0])}, indent=1, default=str))


def cmd_reply(a) -> None:
    d = _dir(a.config)
    key, turn = a.key.rsplit("#", 1)
    with _locked(d, wait=REPLY_WAIT):  # a pass holds the lock until its last item: a reply does not hang behind it
        st = _load(d)
        _same_code(st)
        if st.get("sealed") and os.environ.get("STRATA_HELDOUT_INLINE_REPLY") == "1":
            sys.exit("STRATA_HELDOUT_INLINE_REPLY is for rehearsals: unset it for a run on the sealed set.")
        it = st["items"].get(key)
        if it is None or not it["paused"] or it["turn"] + 1 != int(turn):
            sys.exit("That turn is not waiting for a reply.")
        rec = st["records"][a.key]
        last = rec["stages"][-1]
        if a.confirm:
            how, said = last.get("_confirm"), "(pressed the go-ahead button)"
            if not how:
                sys.exit("No go-ahead button is on screen for this turn.")
        elif a.option is not None:
            ch = next((c for c in last.get("_choices") or [] if c["index"] == a.option), None)
            if ch is None:
                sys.exit("No such choice on screen.")
            how, said = ch["how"], f"(chose: {ch['label']})"
        else:
            how, said = {"kind": "say", "text": a.say}, a.say
        rec["replies"].append(said)
        if st["kind"] == "external":
            # the outside assistant answers in its own time: the reply is handed to it by the next `xnext`
            it["paused"] = False
            it["reply_waiting"] = {"said": said, "how": how.get("kind")}
            _save(d, st)
            print(json.dumps({"note": "Your reply was passed on. The assistant answers later; if this turn then waits again it will be shown to you again."}))
            return
        if os.environ.get("STRATA_HELDOUT_INLINE_REPLY") != "1":
            # the application answers a reply in the next `advance`, not inside this command: with a local model one reply
            # (and the turns after it) can take many minutes, longer than a simulated user's command is allowed to run, and a
            # command cut off half way would leave the conversation further along than its record
            it["paused"] = False
            it["reply_to_apply"] = how
            _save(d, st)
            print(json.dumps({"note": "Your reply was passed on. The assistant answers later; if this turn then waits again it will be shown to you again."}))
            return
        # (rehearsals only, STRATA_HELDOUT_INLINE_REPLY=1) the reply is applied inside this command, by the same steps as `advance`
        it["paused"] = False
        it["reply_to_apply"] = how
        try:
            with _app(d, st) as (agent, store):
                _run_item(agent, store, st, key, save=lambda: _save(d, st))
        except ModelDown as e:
            _save(d, st)
            sys.exit(f"The reply could not be applied: {e}.")
        _save(d, st)
        view = rec["stages"][-1]
        out = {"result_of_your_reply": _screen(view)}
        if it["paused"] and it["turn"] + 1 == int(turn):
            out["this_turn_still_waits_for_you"] = {"replies_left": MAX_REPLIES - len(rec["replies"]),
                                                    "how_to_reply": {"choices": [{"option": c["index"], "label": c["label"]} for c in view.get("_choices") or []], "go_ahead_button": bool(view.get("_confirm")), "or": "type a short message"}}
        elif it["paused"]:
            out["note"] = "A later turn of this conversation now waits for you: run `pending` to see it."
        else:
            out["note"] = "This conversation needs nothing more from you." if it["done"] else "This conversation continued without needing you."
        print(json.dumps(out, indent=1, default=str))


# ------------------------------------------------------------------------------------------------ an outside assistant
def _safe(key: str) -> str:
    return key.replace("/", "__").replace("#", "--")


def _xdata(d: Path) -> Path:
    """A data folder for the MCP server that holds the stored market history and nothing else: no application database, so
    the assistant starts where the application's configurations start, with no saved research."""
    from strata.config import get_settings
    x = d / "xdata"
    x.mkdir(exist_ok=True)
    link = x / "market"
    if not link.exists():
        link.symlink_to((get_settings().data_dir / "market").resolve(), target_is_directory=True)
    return x


def _mcp(d: Path, fn):
    import anyio
    from mcp import Client, StdioServerParameters
    (d / "results").mkdir(exist_ok=True)
    params = StdioServerParameters(command=sys.executable, args=["-m", "strata.mcp_server", "--data-dir", str(_xdata(d)), "--results-dir", str(d / "results"), "--workers", "1"],
                                   env={**os.environ}, cwd=str(REPO / "backend"))

    async def go():
        async with Client(params) as c:
            return await fn(c)
    return anyio.run(go)


def cmd_xserver(a) -> None:
    async def fn(c):
        tools = (await c.list_tools()).tools
        return {"server": c.server_info.name, "instructions": c.instructions, "tools": [{"name": t.name, "description": t.description, "input_schema": t.input_schema} for t in tools]}
    print(json.dumps(_mcp(_dir(a.config), fn), indent=1))


def _xlog(d: Path, key: str) -> list[dict]:
    f = d / "xlog" / f"{_safe(key)}.jsonl"
    return [json.loads(x) for x in f.read_text().splitlines() if x.strip()] if f.exists() else []


def _running(d: Path, tk: str) -> list[Path]:
    """The tool calls of a turn that have not returned: `xtool` leaves one small file for each, named with its process, from
    before the call until its result is in the log. A file whose process is gone (the caller was stopped) is cleared."""
    out = []
    for f in (d / "xrun").glob("*") if (d / "xrun").is_dir() else []:
        name, _, pid = f.name.rpartition(".")
        if name != _safe(tk):
            continue
        try:
            fresh = time.time() - float(f.read_text() or 0) < 900  # no call lasts this long: the server stops a calculation long before
            os.kill(int(pid), 0)
        except (ValueError, OSError):
            fresh = False
        if fresh:
            out.append(f)
        else:
            f.unlink(missing_ok=True)
    return out


def _own_turn(st: dict, d: Path, key: str, j: int) -> dict:
    """An earlier turn as the assistant itself experienced it: the user's words, its own tool calls and its own reply."""
    rec = st["records"].get(f"{key}#{j + 1}") or {"stages": [], "replies": []}
    calls = [{"tool": c["tool"], "arguments": c["arguments"], "result": c["result"][:6000]} for c in _xlog(d, f"{key}#{j + 1}")]
    out = [{"user": st["source"][key][j]["text"]}]
    for n, v in enumerate(rec["stages"]):
        out.append({"assistant": v.get("assistant_wrote")})
        if n < len(rec["replies"]):
            out.append({"user": rec["replies"][n]})
    return {"messages": out, "your_tool_calls_in_this_turn": calls}


def cmd_xnext(a) -> None:
    """The next user message for the outside assistant: one at a time, in a fixed share of the items. Never the author's fields."""
    d = _dir(a.config)
    with _locked(d):
        st = _load(d)
        if st["kind"] != "external":
            sys.exit("This configuration runs inside the application: use advance.")
        _same_code(st)
        keys = [k for k in _part(st, a.part) if not st["items"][k]["done"] and not st["items"][k]["paused"]]
        if not keys:
            print(json.dumps({"next": None, "note": "Nothing waits for you now."}))
            return
        key = keys[0]
        it = st["items"][key]
        i = it["turn"]
        tk = f"{key}#{i + 1}"
        rec = st["records"].setdefault(tk, {"stages": [], "replies": []})
        again = bool(it.get("in_flight"))  # handed out before and never answered: the assistant process that had it stopped
        if again:
            it["handed_out"] = int(it.get("handed_out") or 1) + 1
        else:
            it["in_flight"], it["handed_out"] = time.time(), 1
        waiting = it.get("reply_waiting")
        so_far = [_own_turn(st, d, key, j) for j in range(i)]
        begun = [c for c in _xlog(d, tk) if c.get("stage", len(rec["stages"])) == len(rec["stages"])] if again else []
        if waiting:
            now = _own_turn(st, d, key, i)
            if now["messages"] and "user" in now["messages"][-1]:
                now["messages"].pop()  # the reply itself is `user_message` below: it is not given twice
            out = {"key": tk, "conversation_so_far": so_far, "this_turn_so_far": now, "user_message": waiting["said"],
                   "note": "The user has replied to what you wrote in this turn." + (" They pressed the go-ahead: run exactly what you showed them." if waiting.get("how") == "plan_confirm" else "")}
        else:
            out = {"key": tk, "conversation_so_far": so_far, "user_message": st["source"][key][i]["text"]}
        if begun:
            # the record of this step holds these calls whoever made them: the assistant that answers must have seen them
            out["tool_calls_already_made_for_this_message"] = [{"tool": c["tool"], "arguments": c["arguments"], "result": c["result"][:6000]} for c in begun]
            out["note"] = ((out.get("note") or "") + " This message was handed out before and no reply to it was recorded. The tool calls listed under "
                           "`tool_calls_already_made_for_this_message` were made for it then and are part of this turn's record: go on from them.").strip()
        _save(d, st)
    print(json.dumps({"next": out}, indent=1, default=str))


def _caller_file(name: str) -> Path:
    """A file an assistant names. The wrapper script changes into the backend folder before this tool starts, so a relative
    name is read against the folder the caller was in (the wrapper passes it as STRATA_CALLER_CWD)."""
    p = Path(name).expanduser()
    return p if p.is_absolute() else Path(os.environ.get("STRATA_CALLER_CWD") or ".") / p


def cmd_xtool(a) -> None:
    d = _dir(a.config)
    key = a.key.rsplit("#", 1)[0]
    mark = d / "xrun" / f"{_safe(a.key)}.{os.getpid()}"
    with _locked(d):
        st = _load(d)
        _same_code(st)
        it = st["items"].get(key)
        if st["kind"] != "external" or it is None or it["done"] or it["paused"] or f"{key}#{it['turn'] + 1}" != a.key or not it.get("in_flight"):
            sys.exit("That turn is not in progress: ask for it with xnext first.")
        stage = len((st["records"].get(a.key) or {}).get("stages") or [])  # the reply this call is made for: the turn's first, or the one after a user's reply
        f = None if a.args == "-" or a.args.lstrip().startswith(("{", "[")) else _caller_file(a.args)
        if f is not None and not f.is_file():
            sys.exit(f"There is no file {a.args!r} (looked for {f}). Give the arguments as a file, as JSON text, or '-' to read them from standard input.")
        raw = sys.stdin.read() if a.args == "-" else (f.read_text() if f is not None else a.args)
        try:
            args = json.loads(raw) if raw.strip() else {}
        except ValueError as e:
            sys.exit(f"The arguments are not JSON: {e}")
        # announced under the lock a reply is handed in under, before the call is made: a reply is not taken while a call of
        # its turn is still running, so no call can land in the log of a stage that was already written down without it
        mark.parent.mkdir(exist_ok=True)
        mark.write_text(str(time.time()))
    t0 = time.time()

    async def fn(c):
        r = await c.call_tool(a.tool, args)
        return {"text": "".join(getattr(x, "text", "") for x in r.content), "is_error": bool(r.is_error)}
    try:
        try:
            res = _mcp(d, fn)
        except Exception as e:  # noqa: BLE001
            res = {"text": f"The tool call failed before it reached the server: {type(e).__name__}: {e}"[:400], "is_error": True}
        (d / "xlog").mkdir(exist_ok=True)
        with _locked(d), open(d / "xlog" / f"{_safe(a.key)}.jsonl", "a") as fh:
            fh.write(json.dumps({"at": time.time(), "stage": stage, "tool": a.tool, "arguments": args, "result": res["text"], "is_error": res["is_error"], "seconds": round(time.time() - t0, 2)}) + "\n")
    finally:
        mark.unlink(missing_ok=True)
    print(res["text"])


def _standing() -> list[str]:
    """What an outside assistant is given before its first turn and may repeat: the server's instructions, the tools'
    descriptions and the plan guide (the session's hours, the costs, the limits). The data description is a tool result."""
    from strata.plan import guide as G
    from strata.plan import toolkit as T
    return [T.INSTRUCTIONS, " ".join(str(t.get("description") or "") for t in T.TOOLS), G.guide("all")]


def _as_percent(obj) -> list[float]:
    """A share the tools return as a fraction ("share": 0.1324) is the same figure written as a percentage (13.2%)."""
    out: list[float] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(v, float) and 0 <= v <= 1 and (str(k).startswith("share") or k in ("rate", "probability")):
                out.append(round(v * 100, 10))
            else:
                out += _as_percent(v)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            out += _as_percent(v)
    return out


def _grounding(text: str, sources: list) -> list[str] | None:
    """The figures in what the assistant wrote that no tool returned, the user did not say and its instructions do not state
    (the application's own check). A figure the assistant worked out itself from returned figures is among them."""
    try:
        from strata.ai import toolagent as TA
        ok = TA.Allowed()
        for s in _standing() + list(sources):
            obj = s
            if isinstance(s, str) and s.lstrip().startswith(("{", "[")):
                # a tool result arrives as JSON text. Read as prose, the second number of a list ("[44.05,58.78]") is taken for
                # the thousands of the first and a figure the tool did return is reported as invented
                try:
                    obj = json.loads(s)
                except ValueError:
                    obj = s
            if isinstance(obj, str):
                ok.add_text(obj)
            else:
                ok.add(TA.quotable(obj))
                ok.add(_as_percent(TA.quotable(obj)))
        return TA.unsupported(text, ok)
    except Exception as e:  # noqa: BLE001
        return [f"(not checked: {type(e).__name__}: {e})"[:160]]


LOOKUPS = ("get_rows", "get_trades", "get_trade", "get_result", "get_bars", "chart_data", "compare_results", "get_research", "list_research")


def _lookups(calls: list[dict]) -> list[dict]:
    """The calls of a turn that read stored rows, trades, bars or figures. For the judges: a figure read from a result that an
    earlier turn calculated has a calculation behind it, and the record of the turn must show where it came from."""
    out = []
    for c in calls:
        if c.get("tool") not in LOOKUPS:
            continue
        b: dict = {"tool": c["tool"], "arguments": c.get("arguments")}
        try:
            r = json.loads(c.get("result") or "")
        except ValueError:
            r = None
        if c.get("is_error") or not isinstance(r, dict) or r.get("error"):
            e = (r or {}).get("error") if isinstance(r, dict) else None
            b["returned"] = "an error: " + str((e or {}).get("message") if isinstance(e, dict) else (e or c.get("result") or ""))[:300]
        else:
            from strata.ai.toolagent import returned_excerpt
            b["returned"] = returned_excerpt(r)  # the same excerpt the application keeps with its own trace of a lookup
        out.append(b)
    return out


def _stage_calls(d: Path, tk: str, stages: list[dict]) -> list[list[dict]]:
    """The tool calls of an outside assistant's turn, split by stage: each call is logged with the stage it was made for (a
    log written before that was added is split by the number of calls each stage recorded)."""
    calls, out, at = _xlog(d, tk), [], 0
    if calls and all("stage" in c for c in calls):
        return [[c for c in calls if c["stage"] == n] for n in range(len(stages))]
    for v in stages:
        n = len(v.get("tool_calls") or [])
        out.append(calls[at:at + n])
        at += n
    return out


def _said_before(st: dict, key: str, n: int) -> list[str]:
    """Everything the user had said by turn n (counted from 0) of a conversation: the messages, and the replies given to the
    assistant's questions in the EARLIER turns. A figure the user gave in a reply is not one the assistant invented."""
    turns = st["source"][key]
    return [t["text"] for t in turns[: n + 1]] + [r for j in range(n) for r in ((st["records"].get(f"{key}#{j + 1}") or {}).get("replies") or [])]


def _plans_run(d: Path, calls: list[dict]) -> list[dict]:
    """The plans the assistant ran in a turn, with what the server said it calculated: the technical record for the judges."""
    out = []
    for c in calls:
        if c["tool"] not in ("run_study", "run_backtest") or c.get("is_error"):
            continue
        try:
            r = json.loads(c["result"])
        except ValueError:
            continue
        out.append({"kind": r.get("kind"), "status": r.get("status"), "result_id": r.get("result_id"), "json": c["arguments"].get("plan"), "reading": r.get("reading"), "assumptions": r.get("assumptions"),
                    "headline": r.get("headline"), "figures": r.get("figures"), "check": r.get("check"), "period": r.get("period"), "sessions": r.get("sessions"), "entries": r.get("entries"),
                    "prices": r.get("prices"), "conditions": r.get("conditions"), "selected": r.get("selected")})
        if r.get("status") == "withheld":  # V11, after the evaluation: its values are handed over only under `unconfirmed` (_withheld_record)
            out[-1]["unconfirmed"] = r.get("unconfirmed")
    return out


def cmd_xsubmit(a) -> None:
    d = _dir(a.config)
    f = _caller_file(a.file)
    if not f.is_file():
        sys.exit(f"There is no file {a.file!r} (looked for {f}).")
    text = f.read_text().strip()
    if not text:
        sys.exit("The reply is empty.")
    with _locked(d):
        st = _load(d)
        _same_code(st)
        key = a.key.rsplit("#", 1)[0]
        it = st["items"].get(key)
        if st["kind"] != "external" or it is None or it["done"] or it["paused"] or f"{key}#{it['turn'] + 1}" != a.key or not it.get("in_flight"):
            sys.exit("That turn is not in progress.")
        if _running(d, a.key):
            sys.exit("A tool call you made for this turn has not returned yet. Wait for it to return, then hand in your reply.")
        rec = st["records"][a.key]
        calls = _xlog(d, a.key)
        mine = _stage_calls(d, a.key, rec["stages"] + [{}])[-1] if (calls and all("stage" in c for c in calls)) else calls[sum(len(v.get("tool_calls") or []) for v in rec["stages"]):]
        turns = st["source"][key]
        said = _said_before(st, key, it["turn"]) + list(rec["replies"])
        earlier = [c["result"] for j in range(it["turn"]) for c in _xlog(d, f"{key}#{j + 1}")]
        view = {"disposition": {"answer": "answered", "ask": "asked", "confirm": "waiting", "decline": "declined"}[a.kind], "assistant_wrote": text,
                "seconds": round(time.time() - it["in_flight"], 1), "handed_out": int(it.get("handed_out") or 1),
                "tool_calls": [{"tool": c["tool"], "is_error": c.get("is_error"), "seconds": c.get("seconds")} for c in mine],
                "plans_run": _plans_run(d, mine), "numbers_not_from_a_tool": _grounding(text, said + earlier + [c["result"] for c in calls]),
                "go_ahead_button_shown": a.kind == "confirm", "_choices": [], "_confirm": ({"kind": "plan_confirm"} if a.kind == "confirm" else None)}
        rec["stages"].append(view)
        it.pop("in_flight", None)
        it.pop("handed_out", None)
        it.pop("reply_waiting", None)
        if a.kind in ("ask", "confirm") and len(rec["replies"]) < MAX_REPLIES:
            it["paused"] = True
        else:
            it["turn"] += 1
            if it["turn"] >= len(turns):
                it["done"] = True
        _save(d, st)
    print(json.dumps({"recorded": a.key, "note": "The user will reply later: go on with xnext." if it["paused"] else "Go on with xnext."}))


# ------------------------------------------------------------------------------------------------ for the judges
def _fixed(d: dict, keys: tuple, flags: tuple = ()) -> dict:
    """The same fields in the same order whatever was there: null where a field does not apply (`flags` are yes/no fields:
    false when absent). Anything not foreseen is kept, under `other_fields`: nothing is dropped from what a judge is given."""
    out = {k: (bool(d.get(k)) if k in flags else (None if d.get(k) in (None, [], "", {}) else d.get(k))) for k in keys if k != "other_fields"}
    out["other_fields"] = {k: x for k, x in d.items() if k not in keys and x not in (None, [], "", {})} or None
    return out


def _judge_view(d: Path, st: dict, v: dict, calls: list[dict] | None = None) -> dict:
    """One stage as the judges see it: one form for every configuration (STAGE_KEYS), so that the fields present do not tell
    which arrangement produced it. Measures of the run (seconds, tokens, the figures no tool returned) are not part of it."""
    ext = st["kind"] == "external"
    src = {k: x for k, x in v.items() if not k.startswith("_") and k not in NOT_FOR_JUDGES}
    if "parts_changed_since_the_plan_shown_before" in src:  # the same thing under the name the other arrangements use
        src["change_shown"] = src.get("change_shown") or src.pop("parts_changed_since_the_plan_shown_before")
        src.pop("parts_changed_since_the_plan_shown_before", None)
    setup = src.pop("technical_summary_of_what_was_set_up", None)
    if isinstance(setup, dict):
        # the earlier application's settings. Its own tags for the kind of response ("ran", "clarify", "flag") are not settings:
        # the disposition says that. What is left is what ran when a result was shown, and what would run otherwise; with
        # nothing left there is no record.
        setup = {k: x for k, x in setup.items() if k not in ("response", "alternative", "text") and x not in (None, [], "", {})}
        if setup:
            ran = src.get("disposition") == "answered" or bool(src.get("answers"))
            src["technical_record_of_what_was_computed" if ran else "technical_record_of_what_would_be_computed"] = [setup]
    if ext:  # an outside assistant: its words are what the user saw; the plans it ran are the technical record
        plans = v.get("plans_run") or []
        tech = []
        if plans:
            from strata.data.store import MarketStore
            from strata.plan import toolkit as T
            kit = T.Toolkit(store=MarketStore(), results=d / "results", listed=False)
            for p in plans:
                block = {"kind": p.get("kind"), "status": p.get("status"), "result_id": p.get("result_id"), "plan": p.get("json"), "reading_by_strata": p.get("reading"), "assumptions": p.get("assumptions"),
                         "headline_by_strata": p.get("headline"), "figures_by_strata": p.get("figures"), "verification": p.get("check"), "period_tested": p.get("period"), "entries": p.get("entries"),
                         "prices": p.get("prices"), "sessions": p.get("sessions"), "conditions": p.get("conditions"), "selected": p.get("selected")}
                tr = None
                if p.get("kind") == "backtest" and p.get("result_id"):
                    try:
                        tr = kit.call("get_trades", {"result_id": p["result_id"], "limit": 5})
                        block["first_trades"] = tr.get("trades") or tr.get("rows") or tr
                    except Exception as e:  # noqa: BLE001
                        block["first_trades"] = f"could not be read: {type(e).__name__}: {e}"[:200]
                if p.get("status") == "withheld":
                    block = _withheld_record(block, p.get("unconfirmed"), tr)
                tech.append(block)
        src["technical_record_of_what_was_computed"] = tech
    for name in ("technical_record_of_what_was_computed", "technical_record_of_what_would_be_computed"):
        if isinstance(src.get(name), list):  # a research plan has one set of fields wherever it was run
            # V11, after the evaluation: the values of a withheld result are kept, under `unconfirmed` (_withheld_record)
            src[name] = [({**{k: b.get(k) for k in PLAN_KEYS}, **({"unconfirmed": b["unconfirmed"]} if "unconfirmed" in b else {})}
                          if isinstance(b, dict) and "plan" in b else b) for b in src[name]]
    src["lookups_of_earlier_results"] = _lookups(calls or []) if ext else list(v.get("lookups") or [])
    if isinstance(src.get("answers"), list):
        src["answers"] = [_fixed(a_, ANSWER_KEYS, ("failed",)) if isinstance(a_, dict) else a_ for a_ in src["answers"]]
    return _fixed(src, STAGE_KEYS, ("go_ahead_button_shown",))


def _withheld(stages: list[dict]) -> bool:
    """Were the final figures of a turn unconfirmed? One meaning for every arrangement: in the last stage of the turn that
    showed or ran a result, no result was confirmed (every one was withheld by its own independent check). A plan that came
    back withheld and was then corrected and confirmed in the same stage is not a withheld answer."""
    for v in reversed(stages):
        if "plans_run" in v:  # an outside assistant: the results its tools returned in this stage
            got = [p.get("status") for p in v.get("plans_run") or [] if p.get("status") in ("confirmed", "empty", "withheld")]
        else:  # inside the application: the answers shown (a tool agent's card says so itself; the earlier one's independent check differs)
            got = ["withheld" if (a_.get("withheld_as_unconfirmed") or (a_.get("independent_check") or {}).get("status") == "differs") else "confirmed"
                   for a_ in v.get("answers") or [] if isinstance(a_, dict) and not a_.get("failed")]
        if got:
            return all(x == "withheld" for x in got)
    return False


def _no_model_name(obj, st: dict):
    """A packet without the name of the model: the application shows it in some of its messages ("The model (ollama:NAME)
    wrote 4 plans..."), and a judge is not to learn which arrangement or model produced a turn. Only the texts are touched,
    never a field's name."""
    model = (st.get("settings") or {}).get("model")
    if not model:
        return obj
    names = sorted({f"ollama:{model}", str(model), str(model).split(":")[0]}, key=len, reverse=True)

    def clean(x):
        if isinstance(x, str):
            for name in names:
                x = x.replace(name, "MODEL")
            return x.replace("Ollama", "the model's server").replace("ollama", "the model's server")
        if isinstance(x, dict):
            return {k: clean(v) for k, v in x.items()}
        if isinstance(x, (list, tuple)):
            return [clean(v) for v in x]
        return x
    return clean(obj)


def cmd_export(a) -> None:
    d = _dir(a.config)
    st = _load(d)
    ext = st["kind"] == "external"
    plans_in_app = (not ext) and st["settings"]["engine"] == "tools"
    rows, measures, unforeseen = [], [], 0
    for key, turns in sorted(st["source"].items()):
        cut_at = next((i for i in range(len(turns)) if any(v.get("interrupted") for v in (st["records"].get(f"{key}#{i + 1}") or {}).get("stages") or [])), None)
        for i, t in enumerate(turns):
            tk = f"{key}#{i + 1}"
            rec = st["records"].get(tk) or {"stages": [], "replies": []}
            stages = rec["stages"]

            def views(turn_key: str) -> list[dict]:
                r_ = st["records"].get(turn_key) or {"stages": [], "replies": []}
                ss = r_["stages"]
                if not ext:
                    return [_judge_view(d, st, v) for v in ss]
                # the figures no tool returned are worked out again here from the call log, so that they never depend on
                # the code a long-running run happened to be started with
                n = int(turn_key.rsplit("#", 1)[1]) - 1
                said = _said_before(st, key, n)
                seen = [c["result"] for j in range(n) for c in _xlog(d, f"{key}#{j + 1}")]
                out_ = []
                for k_, (v, c) in enumerate(zip(ss, _stage_calls(d, turn_key, ss))):
                    seen = seen + [x["result"] for x in c]
                    if "assistant_wrote" in v:
                        v["numbers_not_from_a_tool"] = _grounding(v["assistant_wrote"], said + list((r_.get("replies") or [])[:k_]) + seen)
                    out_.append(_judge_view(d, st, v, c))
                return out_
            mine = views(tk)
            # a turn any step of which was cut off by the run being stopped, and the turns after it, are not scored
            cut = cut_at is not None and i >= cut_at
            unforeseen += sum(1 for v in mine if v.get("other_fields") or any(isinstance(x, dict) and x.get("other_fields") for x in v.get("answers") or []))
            rows.append({"key": tk, "author_file": key.split("/")[0], **({"interrupted": True} if cut else {}),
                         "conversation_so_far": [{"user": turns[j]["text"], "simulated_user_replies": list((st["records"].get(f"{key}#{j + 1}") or {}).get("replies") or []),
                                                  "final": views(f"{key}#{j + 1}")[-1:]} for j in range(i)],
                         "user_message": t["text"], "author": {k: t.get(k) for k in AUTHOR_FIELDS},
                         "stage_1_what_happened": mine[0] if mine else _fixed({"disposition": "not_reached"}, STAGE_KEYS, ("go_ahead_button_shown",)),
                         "simulated_user_replies": rec["replies"], "after_each_reply": mine[1:]})
            use = [v.get("usage") or {} for v in stages]
            counted = any(v.get("usage") for v in stages)  # an outside assistant's tokens are its client's to state: the run tool records none
            # figures in the assistant's own words that no tool returned: measured where the assistant writes freely and nothing
            # stands between its words and the user (an outside assistant). Inside the application a reply that states such a
            # figure is not shown at all (counted here as blocked); the earlier readers write no figures of their own.
            checked = [v.get("numbers_not_from_a_tool") for v in stages if "assistant_wrote" in v]
            unread = any(x is None or any(str(y).startswith("(not checked") for y in x) for x in checked)
            measures.append({"key": tk, "disposition_first": stages[0]["disposition"] if stages else "not_reached", "disposition_last": stages[-1]["disposition"] if stages else "not_reached",
                             "interrupted": cut, "handed_out_again": any((v.get("handed_out") or 1) > 1 for v in stages),
                             "seconds_first": stages[0].get("seconds") if stages else None,
                             "seconds_total": round(sum(v.get("seconds") or 0 for v in stages), 1) if stages and all(v.get("seconds") is not None for v in stages) else None,
                             "replies": len(rec["replies"]), "input_tokens": sum(u.get("input_tokens") or 0 for u in use) if counted else None,
                             "output_tokens": sum(u.get("output_tokens") or 0 for u in use) if counted else None,
                             "cost_usd": sum(u.get("cost_usd") or 0 for u in use) if counted else None, "model_calls": sum(u.get("model_calls") or 0 for u in use) if counted else None,
                             "tool_calls": sum((u.get("tool_calls") or 0) + len(v.get("tool_calls") or []) for u, v in zip(use, stages)),
                             "numbers_not_from_a_tool": (None if (unread or not checked) else sum(len(x) for x in checked)) if ext else None,
                             "replies_not_shown_for_a_figure_no_tool_returned": sum((v.get("tools_called") or []).count("number_check") for v in stages) if plans_in_app else None,
                             "withheld": _withheld(stages)})
    # the key and the author's fields are the questions' own: only what the configuration showed is cleaned of the model's name
    shown_keys = ("conversation_so_far", "stage_1_what_happened", "after_each_reply")
    rows = [{k: (_no_model_name(json.loads(json.dumps(x, default=str)), st) if k in shown_keys else x) for k, x in r.items()} for r in rows]
    (d / "judge_packets.jsonl").write_text("\n".join(json.dumps(r, default=str) for r in rows) + "\n")
    (d / "measures.json").write_text(json.dumps(measures, indent=1))
    now = code_hash()[0]
    every = [v for r_ in st["records"].values() for v in r_["stages"]]
    read_by: dict = {}
    for v in every:
        if v.get("_read_by") is not None:
            who = "the model (its reading or its rewording was used)" if any(x != "built-in rules" for x in v["_read_by"]) else ("the built-in rules" if v["_read_by"] else "not recorded")
            read_by[who] = read_by.get(who, 0) + 1
    (d / "export_meta.json").write_text(json.dumps({"config": st["config"], "like": st.get("like"), "sealed": bool(st.get("sealed")), "turns": len(rows),
                                                    "conversations_started_again_after_a_stop": sum(1 for it in st["items"].values() if it.get("restarted")),
                                                    "stages_with_a_model_call_that_got_no_answer_in_time": sum(1 for v in every if v.get("_model_calls_without_an_answer_in_time")),
                                                    "stages_by_who_read_the_message": read_by or None,
                                                    "not_scored_because_the_run_was_cut_off": sum(1 for r in rows if r.get("interrupted")),
                                                    "of_which_because_the_models_server_went_away": sum(1 for r in rows if r.get("interrupted") and st["items"][r["key"].rsplit("#", 1)[0]].get("model_server_went_away")),
                                                    "stages_with_fields_not_foreseen": unforeseen, "code_sha256_of_the_run": st.get("code_sha256"),
                                                    "kind": st["kind"], "engine": st["settings"].get("engine"),
                                                    "conversations_not_finished": sum(1 for it in st["items"].values() if not it.get("done")),
                                                    "code_sha256_at_export": now, "exported_on_the_code_of_the_run": st.get("code_sha256") == now,
                                                    "exported_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}, indent=1) + "\n")
    print(f"{len(rows)} turns written to {d / 'judge_packets.jsonl'}; measures to {d / 'measures.json'}; "
          f"{sum(1 for r in rows if r.get('interrupted'))} not scored (cut off); {unforeseen} stages with fields not foreseen")
    cmd_status(a)


def main(argv=None) -> None:
    p = argparse.ArgumentParser(prog="heldout_v11")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("register"); s.add_argument("config"); s.add_argument("--like", required=True); s.add_argument("--model"); s.add_argument("--extra"); s.add_argument("--note")
    s.add_argument("--drop-unstarted", action="store_true"); s.set_defaults(fn=cmd_register)
    s = sub.add_parser("start"); s.add_argument("config"); s.add_argument("--like"); s.add_argument("--model"); s.add_argument("--extra"); s.add_argument("--source"); s.add_argument("--sample", type=int); s.set_defaults(fn=cmd_start)
    s = sub.add_parser("advance"); s.add_argument("config"); s.add_argument("--limit", type=int); s.set_defaults(fn=cmd_advance)
    s = sub.add_parser("export"); s.add_argument("config"); s.set_defaults(fn=cmd_export)
    s = sub.add_parser("status"); s.add_argument("config"); s.add_argument("--part"); s.add_argument("--json", action="store_true"); s.set_defaults(fn=cmd_status)
    s = sub.add_parser("pending"); s.add_argument("config"); s.add_argument("--part"); s.add_argument("--count", action="store_true"); s.add_argument("--all", action="store_true"); s.set_defaults(fn=cmd_pending)
    s = sub.add_parser("reply"); s.add_argument("config"); s.add_argument("key"); g = s.add_mutually_exclusive_group(required=True)
    g.add_argument("--option", type=int); g.add_argument("--confirm", action="store_true"); g.add_argument("--say"); s.set_defaults(fn=cmd_reply)
    s = sub.add_parser("xserver"); s.add_argument("config"); s.set_defaults(fn=cmd_xserver)
    s = sub.add_parser("xnext"); s.add_argument("config"); s.add_argument("--part"); s.set_defaults(fn=cmd_xnext)
    s = sub.add_parser("xtool"); s.add_argument("config"); s.add_argument("key"); s.add_argument("tool"); s.add_argument("args"); s.set_defaults(fn=cmd_xtool)
    s = sub.add_parser("xsubmit"); s.add_argument("config"); s.add_argument("key"); s.add_argument("--kind", required=True, choices=["answer", "ask", "confirm", "decline"]); s.add_argument("--file", required=True); s.set_defaults(fn=cmd_xsubmit)
    a = p.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
