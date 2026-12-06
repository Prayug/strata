# Strata as a tool for AI assistants

Strata can be used by an AI assistant instead of through its own chat box. The assistant understands the request;
Strata does every calculation and says exactly what it calculated. There are two ways in, and both run the same code as
the application:

1. **A local MCP server.** An assistant that speaks the Model Context Protocol (Claude Code, Claude Desktop and others)
   starts Strata as a child process and calls its research tools.
2. **A plan by hand.** Any assistant, including one in a browser tab, can be given Strata's plan guide and asked to write
   a research plan as JSON. Strata checks the plan, shows in plain words what it would calculate, and runs it.

Neither way needs an API key, and neither makes a paid call: Strata does not call a language model in either.

## 1. The MCP server

### Connecting

Claude Code, from a terminal (use the full path of the Python in `backend/.venv`):

```bash
claude mcp add strata -- /full/path/to/strata/backend/.venv/bin/python -m strata.mcp_server
```

Claude Desktop, and any other client configured with a JSON file (for Claude Desktop on a Mac the file is
`~/Library/Application Support/Claude/claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "strata": {
      "command": "/full/path/to/strata/backend/.venv/bin/python",
      "args": ["-m", "strata.mcp_server"]
    }
  }
}
```

The same block in a file named `.mcp.json` at the top of a project makes the server available to Claude Code in that
project only. Claude Code then lists it as "Pending approval" until you approve it once in an interactive session;
a server added with `claude mcp add` needs no such approval, because you added it yourself.

The server needs the `mcp` Python package, which is an optional dependency:

```bash
backend/.venv/bin/pip install -e 'backend[mcp]'
```

To see that it works before connecting anything, this starts the server, connects a real MCP client to it, lists the
tools, runs one study on your data and stops:

```bash
backend/.venv/bin/python -m strata.mcp_server --self-test
```

The study it runs is stored like any other result (two small files in the results folder). To keep it out of your data
folder, give the self-test a folder of its own: `--self-test --results-dir /some/empty/folder`.

### Options

| option | default | meaning |
|---|---|---|
| `--data-dir PATH` | `STRATA_DATA_DIR`, else the repository's `data/` | the Strata data folder to read |
| `--results-dir PATH` | `<data>/plan_results` | the one folder the server writes to |
| `--workers N` | 2 | calculations that can run at the same time (1 to 8) |
| `--memory-mb N` | 4096 | memory limit of one calculation |
| `--study-seconds N` | 60 | time limit of one study |
| `--backtest-seconds N` | 240 | time limit of one backtest |
| `--results-mb N` | 2048 | size limit of the results folder, in MB of 1,048,576 bytes (see Results below) |
| `--wait-seconds N` | 30 | how long a request waits for a free worker before it is refused as busy |

`strata mcp ...` is the same program as `python -m strata.mcp_server ...`.

### In Docker (not tested)

The image built by the repository's `Dockerfile` holds the server (`pip install -e "./backend[ml,mcp]"`). To have a
client start it in a container, give the client this command in place of the Python one above:

```bash
docker run --rm -i --network none -v /full/path/to/strata/data:/app/data strata:latest strata mcp
```

- `-i` keeps standard input open: the client speaks to the server over standard input and output.
- `--network none` gives the container no network at all. The server needs none.
- The data folder is the only thing mounted. The server reads it and writes its results under `plan_results` in it.
- For the research tools the image's start-up script does nothing before the program starts: it prepares no database,
  downloads nothing and prints nothing. It recognises `strata mcp ...` and `strata plan ...` (also with a full path to
  `strata`), and `python -m strata.mcp_server`, `python -m strata.plan`, `python -m strata.cli mcp` and
  `python -m strata.cli plan` (as `python`, `python3` or `python3.N`, also by a full path). Python's own options may
  come before the module, written separately or together as Python reads them: `-B -m strata.plan`,
  `-Bm strata.plan`, `-Bmstrata.plan`, `-W ignore -m strata.plan`, `-X utf8 -m strata.plan`,
  `--check-hash-based-pycs never -m strata.plan`.
- Any other spelling is not recognised, and the database is then prepared first: a command started through a shell
  (`sh -c "strata mcp"`) or through `env`; `strata` with an option before `mcp` (`strata --data-dir /d mcp`) or with
  another subcommand; `python` followed by a script, by `-c`, by `-` or by `--`; a module whose name only starts with
  a tool's (`strata.plans`); `python -m strata.cli serve`. The preparation is something the server does not need,
  and it downloads data unless `STRATA_SKIP_FETCH=1` is set. Whatever it prints goes to standard error, so the script
  still puts nothing on standard output before the server's first message. Use one of the forms above.
- Until changes made after V11's evaluation the script prepared the database, downloaded data and printed on standard
  output for every command, and one line there before the server's first message breaks an MCP connection.

**This has not been tried in a container.** The start-up script is tested with stand-in programs under `sh`, `dash`
and `bash` (`backend/tests/test_v11_entrypoint.py`); the image was not built and no MCP client was connected to a
container, because Docker was not running on the developer's machine when this was written. Run the self-test in the
container before relying on it (its one result goes to a folder that is removed with the container):

```bash
docker run --rm -i --network none -v /full/path/to/strata/data:/app/data strata:latest strata mcp --self-test --results-dir /tmp/selftest
```

### What the assistant gets

Instructions on how to work (read the request, refuse what cannot be calculated, ask one question when a request can
mean two different calculations, read back what was calculated before answering, never state a number a tool did not
return), and fourteen tools:

| tool | what it does |
|---|---|
| `describe_data` | what is stored: instruments, the dates covered by daily bars, one-minute bars and option prices, and what is not stored |
| `plan_guide` | how to write a research plan: every field, the rules, worked examples |
| `check_plan` | checks a plan without running it and returns the reading: what would be calculated, in plain words |
| `run_study` | runs a study (which sessions meet the conditions, and what is measured on them), calculated twice by two independent calculators |
| `run_backtest` | runs an options backtest on recorded option prices, after costs, with every trade audited against the plan |
| `compare_results` | sets 2 to 6 results side by side, with the difference and a significance test where one applies |
| `get_rows` | the sessions behind a study result, one row each, with the values the figures rest on |
| `get_bars` | the recorded prices of one session |
| `chart_data` | the data of the one chart that shows a result best |
| `get_result` | a stored result again |
| `list_research`, `get_research` | what has already been researched in the application: saved strategies, finished backtests and studies, findings |
| `get_trades`, `get_trade` | the trades of a backtest, and one trade in full with its independent recalculation |

A plan is one typed JSON document (`python -m strata.plan schema` prints its JSON Schema). There is no tool per kind of
question and no sentence to match: a request Strata has never seen is answered by composing the plan's parts.

Every result carries a **reading**, the plan written out in plain words by Strata itself, and a **status**:

- `confirmed`: the independent checks agree. For a study, two separately written calculators gave the same result,
  session for session. For a backtest, the two calculators agree on every entry moment, the compiled engine settings read
  back as the plan, and every trade passed an audit written from the plan. The audit reads the stored option prices
  for a sample of at most 200 trades (all of them when there are fewer), and none when the prices are theoretical.
  The result says under `check.coverage` for how many trades prices were read, strikes checked and listed
  expirations checked, and under `check.method` how it was checked.
- `empty`: the checks agree and no session met the conditions (or no trade was opened); the result says so.
- `withheld`: a check failed, and the result is not an answer. Its top level holds only what is free of the run's
  values: what the plan asked (the reading, its parts, the assumptions, the conventions), a headline, the notes that
  state no number, a `check` that names what failed in words (each failed check of a backtest with how many items
  failed it and their share of those checked; for a study, where the two calculations differ and in how many places),
  and what to do next. Every value (counts of sessions or trades, figures, the differences with both
  calculations' values, the details and examples of the failed checks, notes that state a number) is under one key,
  `unconfirmed`, whose first field says that these values are not an answer and are there only to look into the
  failure. `compare_results`, `get_rows` and `chart_data` refuse a withheld result. `get_rows` and `get_bars` also
  have what they return worked out twice, and when the two disagree they answer with an error that says in words
  where the two differ and holds no value of either. `get_trades` and `get_trade` answer for a
  withheld backtest with only the result's id, its status, a warning and what was asked at the top level; the trades,
  their total and everything else are under `unconfirmed`. `get_trade` answers in that same form for a trade number
  the backtest does not have (`"trade": null`), so the number of trades cannot be read outside `unconfirmed`.
- A plan that cannot be calculated is **refused** with the path of the part that is wrong and what to do about it.
  Nothing close to it is run instead.

### What the server can and cannot do

| | |
|---|---|
| Market data | Read only. The server refuses to start on a folder that is not an existing Strata store, so it never creates one. No tool takes a file name, a path, a URL or a command. |
| Saved research | The application's database is opened read-only. |
| Results | Written to one folder only, two small files per result (the result, and a short entry for the list of results), named by an id the server makes itself. A result id is never used as a path. Nothing deletes old results: the same plan on unchanged data replaces its own files, anything else adds two. The folder has a size limit, `--results-mb` (default 2048; 1 MB here is 1,048,576 bytes): when a run starts and the folder's `.json` files already hold that much, `run_study` and `run_backtest` are refused with the size held and the limit, before anything is calculated; results already stored stay readable. The size is looked at when a run starts, so runs already in progress or waiting for a worker still store their results, and the folder can end somewhat above the limit. The refusal names the folder as "the results folder (--results-dir; by default plan_results in the data folder)" and not by its path on the machine. To make room, delete results that are no longer needed from that folder, or start the server with a larger `--results-mb`. |
| Credentials | Every environment variable that looks like a key, token or secret is removed before any part of Strata is loaded; the `.env` file is not read; the lookup of keys stored in the application is switched off. The process holds no provider credential, so no tool result can contain one. |
| Network | None. Nothing downloads, and no language model is called. |
| Brokerage | None. There is no order, account or trading code behind any tool. |
| Time and memory | Each calculation runs in one of a fixed number of worker processes, with a time limit and a memory limit. One that exceeds either is stopped and the tool returns the reason. The memory limit is a check the worker makes on itself five times a second, not a limit set in the operating system, so a very fast allocation can pass it briefly. A request beyond the number of workers waits, then is refused as busy. |
| Size of an answer | Rows, bars and lists are returned a page at a time (at most 500 rows, 400 bars, 50 list entries per call). |

These properties are tested in `backend/tests/test_v11_mcp.py`, `test_v11_toolkit.py` and `test_v11_worker.py`: the
tests plant credentials in the environment and in a `.env` file and look for them in every answer, ask for results by
hostile ids, exceed the time and memory limits, and check which files exist afterwards. Through the server itself the
tests exceed the time limit and run two calculations at once; the memory limit and the busy refusal are tested on the
worker pool the server uses. No test blocks the network: "offline" is a switch the download code obeys.

There is no go-ahead step in the server. The application's notebook can show a plan and wait for the user before it
runs; over MCP the assistant decides when to call `run_study` or `run_backtest`, and `check_plan` is there so that it
can show the reading to its user first.

## 2. A plan by hand

For an assistant that cannot run tools. Three steps:

```bash
backend/.venv/bin/python -m strata.plan guide > guide.txt
```

Give `guide.txt` to the assistant together with your question and ask it for the plan as JSON. Save its answer as
`plan.json`, then:

```bash
backend/.venv/bin/python -m strata.plan check plan.json
```

```bash
backend/.venv/bin/python -m strata.plan run plan.json --question "the question you asked"
```

`check` prints the reading: read it before running, because it is exactly what will be calculated. `run` checks, runs,
verifies and prints the result, and keeps it (`show RESULT_ID` prints it again; the application lists it too).
`-` in place of the file reads the plan from standard input, and `--json` prints the full JSON instead of plain lines.

Exit status: `0` done, `1` the plan was refused (the reasons are printed), `2` the result is withheld as unconfirmed,
`3` the calculation could not be run (time, memory, or a defect).

A withheld result is printed as `WITHHELD` with its headline, the line `verification: withheld, a check did not pass.`
and what failed, in words. Its values follow under a line that says they are unconfirmed values of a result that
failed its checks, and not an answer.

Other commands: `schema` (the plan's JSON Schema), `tools` (the tool definitions and the instructions, as JSON, for
wiring Strata into an agent framework of your own). `strata plan ...` is the same program.

The command-line tool has the same properties as the server: no credential, no network, the market store and the
application's database read-only, one results folder written.
