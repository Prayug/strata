"""Where the agents of a workflow reached: the paths in every tool call they made, counted by where they point.

    agents_audit.py <transcript_dir> [<transcript_dir> ...] --folder "<inbox_root>/{batch}" [--folder ...]
                    [--allow PREFIX ...] [--forbid WORD ...] [--details FILE] [--record FILE]

Each agent of a workflow leaves, in the workflow's transcript folder, `agent-<id>.jsonl` (its transcript, one JSON object
per line) and `agent-<id>.meta.json` (its `description` is the agent's label, `role:batch`; its `model` is the model the
workflow asked for). Of the lines, only these are used: of the lines of type `assistant`,
`message.model` (the model id the request was answered by), `effort` and the `tool_use` blocks of `message.content` (a
block seen twice, by its id, is counted once; the copies of earlier messages that other lines hold, such as
`api-request-blob`, are not read); of the `tool_result` blocks of the lines of type `user`, only the paths that contain
`/tool-results/` (see own_output), `is_error`, and the line's `toolUseResult.agentId`; of every line, `cwd`. Lines that
do not parse are counted, never shown. A line with no `effort` counts as effort "unrecorded".

Sub-agents. The agents of a workflow are the transcripts lying directly in each folder given. An `agent-<id>.jsonl` lying
in a subfolder (at any depth) is a sub-agent's: it is read too, and its tool calls, models, efforts and working folders
are counted under the agent that started it, found in this order: an agent (or a sub-agent already placed) whose tool
results name its id (`toolUseResult.agentId`); else the nearest folder above it, inside the transcript folder, named
`agent-<id>` or `<id>` after an agent. A sub-agent's transcript placed by neither is counted under a label of its own,
`sub-agent-not-attributed:agent-<id>` (no folder of its own), and is flagged. An agent's Task or Agent calls are the
sub-agents it started (a call whose result is an error and names no agent started none); when an agent started more
sub-agents than transcripts were placed under it, the missing ones are transcripts not read, and so are the files
`agent-*.jsonl` that cannot be opened. None of the workflows these tools were built on started a sub-agent, so where the
harness writes a sub-agent's transcript is not known from practice: one written outside the folders given is seen only as
a sub-agent started and not read.

The working folder. Every user, assistant and attachment line of a transcript records `cwd`: the folder the agent's
session was started in (for the agents of a workflow, the folder the person started Claude in, normally the
repository). It is the same on every line, and it does not follow a `cd`: each command an agent runs starts again in that
folder. A relative path in a tool call is resolved against the `cwd` of the line that holds the call.

--folder is the folder each agent was told to work in, with `{batch}` standing for the part of its label after the first
`:`. Give it once for all the transcript folders, or once for each, in the same order. Without `{batch}` it is one folder
for every agent, and it is refused (an error of the command line) when an agent of that transcript folder has a label of
the form `role:batch`. The folder that holds the `{batch}` folders is the inbox root.

--forbid WORD (repeatable) adds a word to the forbidden words; built in are `v11_evidence`, `heldout`, `backend/strata`
(also written `backend\\strata` or `backend.strata`) and `.claude/projects`. A word is compared without case. A word that
begins with `/` is a path: it is normalised as below and also compared with the paths after they are resolved (so
`--forbid /x/inbox/calcB` catches `cd /x/inbox/calcA/A01 && ls ../../calcB`). A --folder, its inbox root or an --allow
prefix that holds a forbidden word is an error of the command line.

Every string in a tool call's input is searched. Before the search, URLs (`scheme://...`) are taken out and counted
apart (a `file://` URL is read as the path it names); a shell variable that the same string sets to an absolute path
before using it (`W=/a/b; ls $W/../c`) is put in its place, `$HOME`, `${HOME}` and a `~` at the start of a word become
the home folder of the user running the audit, and every other variable (`$X`, `${X}`, `"$X"`) becomes `{VAR}`, so that
`$X/turns` is read neither as the absolute path `/turns` nor as a relative path. Then:

- An absolute path is a `/` at the start of a word followed by the characters of a path (it ends at a space, a quote, a
  backtick, `;|&<>(){}[],:` or a backslash; a trailing `.` or `,` of a sentence is dropped).
- The root `/` itself (a search of the whole disk) is reached by: a word `/`, or a word that begins `/` and a wildcard
  (`/*`, `/?`, `/[`), given to a command that reads or lists (the file commands below, find (before its expression),
  grep, egrep, fgrep, rg, ag, ack, fd, tar, rsync, zip), not as the value of an option such as `sort -t /`; `cd /`;
  and a file tool's path field (a Glob, Grep or LS `path`, a Glob `pattern` as resolved) that is `/` or begins `/` and a
  wildcard (`/**/x`).
- A relative path is looked for only where it is used as a path at once: in a file tool's path field (`file_path`,
  `path`, `notebook_path`, ...: the whole string; Glob's `pattern` is resolved against Glob's `path`, or the working
  folder), and in a command (`command`, `cmd`, `script`). A command is read as the shell reads it: quotes respected,
  a `#` comment dropped, cut into simple commands at an unquoted newline, `;`, `&`, `&&`, `|`, `||`, `(`, `)`. In a
  simple command a relative path is a word, or the part of a word after `=`, that begins `./` or `../`, is `.` or
  `..`, or is a name followed by `/` (`docs/x`, `out/`); and, without a `/`, a word that a file command takes as a file or folder
  (every word but the options of ls, cat, head, tail, wc, du, tree, stat, cp, mv, rm, mkdir, diff, sort, source, ... ;
  of find, the words before its expression; of python or another interpreter, its program). Not paths: a word whose
  first part is only digits (`1/2`, `2020/01/02`), a word that begins `s/` or `y/` (a `sed` expression), a word joined
  to an unknown variable (`{VAR}/x`), `n/a`, `w/o`, `and/or`, `i/o`, `y/n`, the pattern or script of grep, rg, sed,
  awk (their first word that is not an option, or what follows `-e`), the `.` of `. file` (source), and every word of
  `echo` and `printf` but the file they write to (`> out/x`), and a command substitution: a word that is `$` (what is
  left of `$(...)` once the command is cut at the parenthesis) or begins `$(`, and the words from one that begins with a
  backquote to the one that ends with one, are unknowns. `ls`, `tree`, `du` with no word but options, `find` with
  no path before its expression, and `grep -r` / `rg` given one word that is not an option (the pattern), reach the
  folder they run in. A search tool (Grep, Glob, LS) given no path reaches the working folder.
- `cd DIR` or `pushd DIR` changes the folder against which the words after it in the same command are resolved, and DIR
  is counted as a path reached (`cd` alone: the home folder; `cd -`, a `cd` to a variable the command did not set or to
  a `$(...)`: unknown, and DIR itself is counted in `relative`).
- A heredoc: its body is dropped when the command writes it into a file (the command of its line is `cat` or `tee` and
  the line names no interpreter: it is text being written); read as commands when it is given to sh, bash or zsh; and
  otherwise (python, or a program the audit does not know) read as a program run in the command's folder, as is the
  program of `python -c` (`bash -c` is read as a command). In such a program a relative path is a whole string literal
  that is a relative path as above and is not joined to something before it (`W / "x"`, `d + "x"`) nor used as an
  object (`"a/b".split`); `"."` and `".."` alone are not counted (`".".join`).
- A relative path is resolved against the folder it runs in, then counted like an absolute one. When that folder is not
  known (the line records no `cwd`, or a `cd` went to an unknown folder) it is counted in `relative`.
- Written content (`content`, `new_string`, `old_string`, ...), the final answer and other fields (a command's
  `description`, a search pattern) are searched for absolute paths and forbidden words only: a relative path in a program
  the agent writes is resolved where the program runs, which the audit does not know. Written content counts as the agent
  naming what it names: a program may name the price files (allowed), and one that names a sealed folder or a forbidden
  word is flagged like a command that does.
- A forbidden word is looked for in every word of every string, of every kind of field (a word ends at a space, a quote,
  a backtick or `;|&<>(){}[],=`; URLs are words too), with the variables put in place, and in the names of the shell
  variables the string uses (`$HELDOUT_DIR`). A word that holds a forbidden word outside every path found in it is
  counted in `forbidden` as a word.

A path is normalised (`a/../b` is `b`; `/tmp`, `/var` and `/etc` are the `/private/...` they stand for on this machine;
letters are compared without case, as the disk does) and counted in the first class it fits:

    own_output  a file in which the harness saved the output of one of the agent's own tool calls (a path containing
                `/tool-results/` that a tool result given to that agent named); `.claude/projects` in it is not forbidden
    forbidden   a path that holds a forbidden word (and, apart, a word that holds one: see above)
    relative    a relative path whose folder is not known
    own         the agent's own folder (the --folder template with the batch of its label)
    above       a folder above the agent's own folder (an ancestor of it, up to `/`), other than an inbox root; and `/`
                itself, for every agent
    other       ANOTHER agent's folder: under an inbox root and not the agent's own folder
    inbox_root  an inbox root itself (listing it shows every agent's folder name)
    allowed     under a --allow prefix (the price files, the interpreter)
    system      /usr /bin /sbin /dev /opt /etc /System /Library /Applications /lib /proc /sys and the like
    temp        the operating system's per-user temporary folders (/private/var/folders, /private/var/tmp)
    elsewhere   anything else under /Users /private (/tmp included) /Volumes /home /root /mnt /media /var
    unplaced    anything else that looks like a path (`/2` of a division, `/api/x` of a request): not a place on disk

The scratch folders of Claude sessions are under /private/tmp, so /tmp is "elsewhere", never "temp". The flagged
classes are forbidden, relative, other, inbox_root, above and elsewhere.

The same place named twice in one tool call is counted once. Each path is also counted by the kind of field it was in:
a file tool's path, a command, written content, the agent's final answer (`StructuredOutput`), other. It also counts the
tool calls that climb out of a folder (`..` as a part of a path, `os.pardir`), that name the home folder (`~` or `~/` at
the start of a word, `$HOME`, `${HOME}`, `Path.home()`, the string "HOME"), that name a URL, that give a file tool a
relative path, the relative paths resolved, and the searches (Grep, Glob, LS) given no path. The working folder each
transcript records is classified the same way and counted by agent (for information: the agent did not choose it).

What it prints: counts by class, by kind of field and by agent; the models, the efforts and the tools used, with how
many agents used each, also by role (the part of a label before `:`); and the labels of the agents with something in a
flagged class (a label that is not of the form `role:batch` in plain letters, digits, `.`, `_`, `-` is shown as
`agent-<id>`); the sub-agent transcripts read and those not attributed (their labels); and, when any transcript is not
read, a line `agent transcripts not read: N (...)` with the labels of the agents whose sub-agents were not found. It
never prints a path, a forbidden word given with --forbid, a command, or any other text of a transcript. The paths and
words, by agent, class, tool and kind of field, go only to the --details file (JSON), with the agents that climbed or
named the home folder, and for each agent the sub-agents it started and the sub-agent transcripts counted under it.

--record FILE writes one JSON object of counts and names only: the transcript folders (their number and their own
names), the agents, their labels, the models (the resolved ids of `message.model`, and the model the workflow asked
for), the efforts, the tool names, the classes of what each agent reached, the flagged agents, and the transcripts not
read (`agent_transcripts_not_read`; `agent_transcripts_in_subfolders_not_read` is the files in subfolders that could not
be opened), the sub-agent transcripts read and not attributed. No path, no forbidden
word given with --forbid, nothing of a turn. It is the file that shows which model and effort each role ran at. An older
--details or --record file is removed before anything is read.

Limits: a word without a `/` is a path in a command only for the file commands named above (`python3 -c ...`'s
program aside); a command that works on its folder without naming it in the forms above (`cat *` is seen, `grep -rn -A 3
x` whose option value looks like a path is not) is not seen as reaching it; a relative piece that a program joins to
another folder (`os.path.join(d, "out/x")`, a shell loop over names joined later) is resolved against the command's
folder and may be counted where it does not point (the details show it as written and as resolved); a path with a space
in it is cut at the space; a program that builds a path from pieces (`Path(x).parent`, `os.path.join("/", "Users")`, an
f-string) is not followed; a variable is followed only within the one string that sets it (each command of an agent
starts a fresh shell, so a variable set by `source env.sh` is unknown); a subshell's `cd` (`(cd x; ...); ls y`) is taken
to last to the end of the command; what a command substitution gives (`ls $(dirname x)`) is not known; a program that
walks the root (`os.walk("/")`) is not seen as reaching it (only its absolute strings are classed). A search of the
whole disk is not seen in these forms either (found by the checker of the last round, left as they are): `find` with an
option before its path (`find -L / ...`, `find -E / ...`), the root written with more than one slash (`//`, `///`),
`rg --files /`, and a command that searches the whole disk without naming a path (`mdfind`, `locate`). What such a
search finds is still classed, and flagged, by its path as soon as the agent names it in a later call (but a path
written with two slashes at its start, `//private/...`, is not seen at all). For grep, egrep, fgrep and rg the word after
`-v` or `-F` is the pattern (those options take a value for awk only), unless the pattern is given with its option
(`-e x`, `-ex`, `--regexp=x`) or read from a file (`-f FILE`, `--file=FILE`): then no word is passed over as a pattern. The audit shows what
the agents named, not all they could reach.

--details and --record must not name the same file, nor a file inside a transcript folder.

Exit: 0 when no agent has anything in a flagged class, every sub-agent transcript is attributed and no transcript is left
unread; 2 otherwise (the labels and the number not read are printed: stop and read the --details file); 1 on an error of
the command line (an unknown option too: it never exits 2) or when a transcript folder holds no agent transcript directly
in it."""
import argparse
import json
import posixpath
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

CLASSES = ["own", "own_output", "forbidden", "relative", "other", "inbox_root", "above", "allowed", "system", "temp",
           "elsewhere", "unplaced"]
FLAGGED = ["forbidden", "relative", "other", "inbox_root", "above", "elsewhere"]
KINDS = ["file tool path", "command", "written content", "final answer", "other field"]
BUILT_IN_FORBIDDEN = ["v11_evidence", "heldout", "backend/strata", "backend\\strata", "backend.strata", ".claude/projects"]
HARNESS_WORD = ".claude/projects"

SYSTEM = ["/usr", "/bin", "/sbin", "/dev", "/opt", "/private/etc", "/System", "/Library", "/Applications", "/lib",
          "/lib64", "/proc", "/sys", "/cores", "/nix", "/snap", "/run", "/private/var/db", "/private/var/run",
          "/private/var/log"]
TEMP = ["/private/var/folders", "/private/var/tmp"]
ELSEWHERE = ["/Users", "/private", "/Volumes", "/home", "/root", "/mnt", "/media", "/srv"]
FIRMLINKS = {"/tmp": "/private/tmp", "/var": "/private/var", "/etc": "/private/etc"}

TARGET_FIELDS = {"file_path", "path", "notebook_path", "filepath", "file", "directory", "dir", "cwd", "paths", "files"}
CONTENT_FIELDS = {"content", "new_string", "old_string", "new_source", "edits", "text", "source", "code"}
COMMAND_FIELDS = {"command", "cmd", "script"}
ANSWER_TOOLS = {"StructuredOutput"}
SEARCH_TOOLS = {"Grep", "Glob", "LS"}
SUBAGENT_TOOLS = {"Task", "Agent"}
UNKNOWN_VAR = "{VAR}"

URL = re.compile(r"\b([A-Za-z][A-Za-z0-9+.-]*)://([^\s'\"`<>]*)")
SHELL_VAR = re.compile(r"\"?\$(?:\{([A-Za-z_][A-Za-z0-9_]*)\}|([A-Za-z_][A-Za-z0-9_]*))\"?")
ASSIGN_OR_REF = re.compile(r"(?<![^\s;&|(])(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)=([\"']?)([^\s\"'`;|&<>()]*)\2"
                           r"|\"?\$(?:\{([A-Za-z_][A-Za-z0-9_]*)\}|([A-Za-z_][A-Za-z0-9_]*))\"?")
TILDE = re.compile(r"(?<![A-Za-z0-9_.~/\-])~(?=/|$|[\s'\"`);:,])")
HOME_DIR = str(Path.home())
PATH = re.compile(r"(?<![A-Za-z0-9_.~/\-}\])>$*?+@])/[A-Za-z0-9._~@+\-*?][^\s'\"`;|&<>(){}\[\],:\\]*")
REL = re.compile(r"(?<![A-Za-z0-9_.~/\-}\])>$*?+@%\\])"
                 r"(?:\.\.?(?=/|$|[\s'\"`;|&<>(){}\[\],:])|[A-Za-z0-9_][A-Za-z0-9._@+\-]*/)[^\s'\"`;|&<>(){}\[\],:\\]*")
NOT_PATHS = {"n/a", "w/o", "and/or", "or/and", "i/o", "y/n"}
WORD = re.compile(r"[^\s'\"`;|&<>(){}\[\],=]+")
HEREDOC = re.compile(r"(?<!<)<<(?!<)(-?)\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\2")
INTERPRETER = re.compile(r"(?:^|[\s/|;&(])(?:python[0-9.]*|sh|bash|zsh|node|ruby|perl|Rscript|duckdb|sqlite3)(?=\s|$)")
REDIRECT = re.compile(r"^\d*[<>]")
ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
LEAD = {"then", "do", "else", "elif", "if", "while", "until", "!", "time", "exec", "{", "sudo", "command", "env", "nohup"}
SHELLS = {"sh", "bash", "zsh"}
FILE_COMMANDS = {"ls", "cat", "head", "tail", "less", "more", "wc", "du", "tree", "stat", "file", "cp", "mv", "rm",
                 "touch", "mkdir", "rmdir", "diff", "cmp", "nl", "xxd", "od", "md5", "shasum", "sha256sum", "readlink",
                 "realpath", "source", ".", "open", "sort", "uniq", "tac", "strings", "hexdump", "ln"}
INTERPRETER_OPTION_WITH_VALUE = {"-W", "-X", "-Q"}
OPTION_WITH_VALUE = {"-n", "-c", "-m", "-k", "-t", "-I", "-d", "-f", "-o", "-e", "-s", "-L", "--lines", "--bytes"}
READERS = FILE_COMMANDS | {"find", "grep", "egrep", "fgrep", "rg", "ag", "ack", "fd", "tar", "rsync", "zip"}
ROOT_GLOB = re.compile(r"^/+[*?\[]")
CODE_MARK = "AUDIT_CODE_BODY_"
LITERAL = re.compile(r"(['\"])([^'\"\n\\]*)\1")
CLIMB = re.compile(r"(?<![A-Za-z0-9_.])\.\.(?=/|\\|$|[\s'\"`);:,\]}])|\bpardir\b")
HOME = re.compile(r"(?<![A-Za-z0-9_.~/\-])~(?=/|$|[\s'\"`);:,])|\$HOME\b|\$\{HOME\}|Path\.home\(\)|['\"]HOME['\"]")
LABEL = re.compile(r"^[A-Za-z0-9._-]+:[A-Za-z0-9._-]+$")
NAME = re.compile(r"^[A-Za-z0-9._:\-\[\]<>]+$")


def fail(msg):
    print(f"agents_audit: {msg}")
    sys.exit(1)


def norm(p):
    """The normalised form of an absolute path: `..` and `.` resolved, firmlinks mapped, no trailing slash."""
    p = posixpath.normpath(p)
    if p.startswith("//"):
        p = "/" + p.lstrip("/")
    for short, full in FIRMLINKS.items():
        if p == short or p.startswith(short + "/"):
            p = full + p[len(short):]
            break
    return p


def under(p, prefix):
    a, b = p.casefold(), prefix.casefold()
    return a == b or b == "/" or a.startswith(b.rstrip("/") + "/")


def kind_of(tool, field):
    if tool in ANSWER_TOOLS:
        return "final answer"
    if field in COMMAND_FIELDS:
        return "command"
    if field in TARGET_FIELDS:
        return "file tool path"
    if field in CONTENT_FIELDS:
        return "written content"
    return "other field"


def strings(value, field=""):
    """(field, string) for every string in a tool input; a string in a list or a dict keeps the nearest field name."""
    if isinstance(value, str):
        yield field, value
    elif isinstance(value, dict):
        for k, v in value.items():
            yield from strings(v, k if isinstance(k, str) else field)
    elif isinstance(value, list):
        for v in value:
            yield from strings(v, field)


def expand(text):
    """The string with the shell variables it assigns itself (`W=/abs/path; ls $W/x`) put in place, `$HOME` and a
    leading `~` made the home folder, and every other variable made `{VAR}` (so `$X/turns` is no path at all)."""
    env = {}

    def value(name):
        if name in env:
            return env[name]
        return HOME_DIR if name == "HOME" else UNKNOWN_VAR

    def ref(m):
        return value(m.group(1) or m.group(2))

    out, last = [], 0
    for m in ASSIGN_OR_REF.finditer(text):
        out.append(text[last:m.start()])
        last = m.end()
        if m.group(1):
            v = TILDE.sub(HOME_DIR, SHELL_VAR.sub(ref, m.group(3)))
            if v.startswith("/"):
                env[m.group(1)] = v
            else:
                env.pop(m.group(1), None)
            out.append(f"{m.group(1)}={v}")
        else:
            out.append(value(m.group(4) or m.group(5)))
    out.append(text[last:])
    return TILDE.sub(HOME_DIR, "".join(out))


def join(base, rel):
    """The normalised absolute path of `rel` run in `base`, or None when `base` is not known."""
    if rel.startswith("/"):
        return norm(rel)
    if base is None or UNKNOWN_VAR in rel:
        return None
    return norm(base + "/" + rel)


def is_rel_path(r):
    first = r.split("/", 1)[0]
    if r.casefold() in NOT_PATHS or r.startswith(("s/", "y/")) or UNKNOWN_VAR in r:
        return False
    if r == "$" or r.startswith(("$(", "`")):
        return False
    if first.isdigit():
        return False
    return True


def shell_split(text):
    """The command cut into simple commands, each a list of words: quotes respected and taken off, a backslash escape
    undone, a `#` comment dropped; cut at an unquoted newline, `;`, `&`, `&&`, `|`, `||`, `(`, `)`; a redirection
    (`>`, `2>&`, `<<`) is a word of its own."""
    segs, seg, buf, inword, q, i, n = [], [], [], False, None, 0, len(text)

    def end_word():
        nonlocal buf, inword
        if inword:
            seg.append("".join(buf))
        buf, inword = [], False

    def end_seg():
        nonlocal seg
        end_word()
        if seg:
            segs.append(seg)
        seg = []

    while i < n:
        c = text[i]
        if q == "'":
            if c == "'":
                q = None
            else:
                buf.append(c)
        elif q == '"':
            if c == '"':
                q = None
            elif c == "\\" and i + 1 < n and text[i + 1] in '"\\$`':
                buf.append(text[i + 1])
                i += 1
            else:
                buf.append(c)
        elif c in "'\"":
            q, inword = c, True
        elif c == "\\" and i + 1 < n:
            if text[i + 1] != "\n":
                buf.append(text[i + 1])
                inword = True
            i += 1
        elif c == "#" and not inword:
            while i + 1 < n and text[i + 1] != "\n":
                i += 1
        elif c in " \t\r":
            end_word()
        elif c in "\n;&|()":
            end_seg()
            while i + 1 < n and text[i + 1] == c and c in "&|":
                i += 1
        elif c in "<>":
            digits = "".join(buf) if inword and "".join(buf).isdigit() else ""
            if not digits:
                end_word()
            op = digits + c
            while i + 1 < n and text[i + 1] in "<>&":
                i += 1
                op += text[i]
            seg.append(op)
            buf, inword = [], False
        else:
            buf.append(c)
            inword = True
        i += 1
    end_seg()
    return segs


def command_name(toks):
    """The words of a simple command from its command on (the words that lead it, `then`, `sudo`, `X=1`, ... left
    out), and its command's name."""
    while toks and (toks[0] in LEAD or ASSIGNMENT.match(toks[0])):
        toks = toks[1:]
    return toks, (toks[0].rsplit("/", 1)[-1] if toks else "")


def reaches_its_folder(toks):
    """True when a listing or searching command names no folder and so works on the one it runs in."""
    toks, cmd = command_name(toks)
    args = toks[1:]
    plain, skip = [], False
    for a in args:
        if skip:
            skip = False
        elif REDIRECT.match(a):
            skip = True
        elif not a.startswith("-"):
            plain.append(a)
    if cmd in ("ls", "tree", "du"):
        return not plain
    if cmd == "find":
        return not args or args[0].startswith(("-", "!")) or bool(REDIRECT.match(args[0]))
    if cmd == "rg":
        return len(plain) <= 1
    if cmd in ("grep", "egrep", "fgrep"):
        recursive = any(a in ("--recursive", "--dereference-recursive") or
                        (a.startswith("-") and not a.startswith("--") and ("r" in a or "R" in a)) for a in args)
        return recursive and len(plain) <= 1
    return False


def pattern_words(toks, first):
    """The places (in the whole simple command) of the words that are a pattern or a script, not a path: the first
    word that is not an option of grep, egrep, fgrep, rg, sed, awk (or every word after `-e` when one is given)."""
    _, cmd = command_name(toks)
    if cmd not in ("grep", "egrep", "fgrep", "rg", "sed", "awk", "gawk"):
        return set()
    out, given = set(), False
    for j in range(1, len(toks)):
        if toks[j - 1] in ("-e", "--regexp", "--expression"):
            out.add(first + j)
            given = True
    # the pattern given in one word with its option (`--regexp=x`, `-ex`) or read from a file (`-f FILE`, `--file=FILE`):
    # then no other word is the pattern, and none is passed over (`grep -r --regexp=x -v /` searches the whole disk)
    if any(w.startswith(("--regexp=", "--expression=", "--file=")) or w in ("-f", "--file")
           or (len(w) > 2 and w[0] == "-" and w[1] in "ef") for w in toks[1:]):
        given = True
    if not given:
        for j in range(1, len(toks)):
            w = toks[j]
            if REDIRECT.match(w) or (j > 1 and REDIRECT.match(toks[j - 1])):
                continue
            # -F and -v take a value for awk only (`awk -F: ...`, `awk -v x=1 ...`); for grep and rg they take none, so the
            # word after them is the pattern (`ls -p DIR | grep -v /` lists files: its `/` is no path)
            takes_value = ("-A", "-B", "-C", "-m", "--max-count") + (("-F", "-v") if cmd in ("awk", "gawk") else ())
            if not w.startswith("-") and not (toks[j - 1] in takes_value and j > 1):
                out.add(first + j)
                break
    return out


def operands(toks):
    """The plain words (no `/` in them: those are found anyway) that a command takes as files or folders: every word
    that is not an option of ls, cat, head, tail, wc, cp, mv, rm, ... (FILE_COMMANDS); of find, the words before its
    expression; of an interpreter, its program (the first such word, unless `-c` or `-m` comes first). The words of a
    backquote command substitution (from the word that begins with a backquote to the one that ends with one) are
    unknowns, not files."""
    toks, cmd = command_name(toks)
    interp = bool(INTERPRETER.search(" " + cmd)) and cmd not in SHELLS
    if not (cmd in FILE_COMMANDS or cmd == "find" or interp):
        return []
    out, skip, in_sub = [], False, False
    for j in range(1, len(toks)):
        w = toks[j]
        if in_sub:
            in_sub = not w.endswith("`")
            continue
        if w.startswith("`"):
            in_sub = not (len(w) > 1 and w.endswith("`"))
            continue
        if skip:
            skip = False
            continue
        if REDIRECT.match(w):
            skip = True
            continue
        if interp and w in ("-c", "-m"):
            break
        if w.startswith("-") and w != "-":
            if cmd == "find":
                break
            continue
        if w != "-" and "/" not in w and toks[j - 1] not in (INTERPRETER_OPTION_WITH_VALUE if interp else OPTION_WITH_VALUE):
            out.append(w)
        if interp:
            break
    return out


def split_heredocs(text):
    """(the command with its heredoc bodies taken out, the bodies of code). The body of a heredoc that the command
    writes into a file (the command of its line is `cat` or `tee`, and the line names no interpreter) is dropped: it is
    text being written. The body of one given to a shell (`sh`, `bash`, `zsh`) stays: it is commands. Any other body
    (given to python or to a program the audit does not know) is code: a line CODE_MARK<n> stands in its place."""
    lines, out, codes, i = text.split("\n"), [], [], 0
    while i < len(lines):
        line = lines[i]
        out.append(line)
        i += 1
        for _dash, _q, tag in HEREDOC.findall(line):
            segs = shell_split(line.split("<<", 1)[0])
            _, cmd = command_name(segs[-1] if segs else [])
            if cmd in ("cat", "tee") and not INTERPRETER.search(line):
                how = "written"
            elif cmd in SHELLS:
                how = "shell"
            else:
                how = "code"
            body = []
            while i < len(lines) and lines[i].strip() != tag:
                body.append(lines[i])
                i += 1
            if i < len(lines):
                i += 1
            if how == "shell":
                out.extend(body)
            elif how == "code":
                out.append(f"{CODE_MARK}{len(codes)}")
                codes.append("\n".join(body))
    return "\n".join(out), codes


def code_paths(code, cur):
    """Relative paths in a program run in the command's folder: a whole string literal that is a relative path, and is
    not joined to something before it (`W / "x"`, `d + "x"`) or used as an object (`"a/b".split`). `.` and `..` alone
    are not counted (`".".join`, `split(".")`)."""
    out = []
    for m in LITERAL.finditer(code):
        content = m.group(2)
        before = code[:m.start()].rstrip()
        if content in (".", "..") or before.endswith(("/", "+")) or code[m.end():m.end() + 1] == ".":
            continue
        if REL.fullmatch(content) and is_rel_path(content):
            out.append((content, join(cur, content)))
    return out


def command_paths(text, cwd):
    """(raw, resolved or None) of every relative path of a command, the folder it runs in followed through `cd`."""
    out, cur = [], cwd
    shell, codes = split_heredocs(text)
    for seg in shell_split(shell):
        toks, cmd = command_name(seg)
        if len(toks) == 1 and toks[0].startswith(CODE_MARK) and toks[0][len(CODE_MARK):].isdigit():
            out.extend(code_paths(codes[int(toks[0][len(CODE_MARK):])], cur))
            continue
        if cmd in ("cd", "pushd"):
            args = [a for a in toks[1:] if not (a.startswith("-") and a != "-")]
            if not args:
                cur = norm(HOME_DIR)
                out.append(("cd", cur))
            elif args[0] == "-" or "$" in args[0] or "`" in args[0]:
                cur = None
                out.append((args[0], None))
            else:
                cur = join(cur, args[0])
                out.append((args[0], cur))
            continue
        interp = bool(INTERPRETER.search(" " + cmd)) and cmd not in SHELLS
        found, first = [], len(seg) - len(toks)
        patterns = pattern_words(toks, first)
        expr_at = len(seg)
        if cmd == "find":
            expr_at = next((k for k in range(first + 1, len(seg)) if seg[k].startswith(("-", "!"))), len(seg))
        for j, w in enumerate(seg):
            if (j == first and w == ".") or j in patterns:
                continue
            after_redirect = j > 0 and REDIRECT.match(seg[j - 1]) is not None
            if cmd in ("echo", "printf") and not after_redirect and j >= first:
                continue
            if j > 0 and seg[j - 1] == "-c" and (interp or cmd in SHELLS):
                out.extend(code_paths(w, cur) if interp else command_paths(w, cur))
                continue
            if (cmd in READERS and first < j < expr_at and (w == "/" or ROOT_GLOB.match(w)) and not after_redirect
                    and seg[j - 1] not in OPTION_WITH_VALUE):
                out.append((w, "/"))
                continue
            found.extend(m.group(0) for m in REL.finditer(w))
        found.extend(operands(toks))
        for r in found:
            if is_rel_path(r):
                out.append((r, join(cur, r)))
        if reaches_its_folder(toks):
            out.append((".", cur))
    return out


def scan(text, kind, base, rel_whole):
    """(paths, urls, climbs, home, words) of one string: paths as (raw, resolved or None); words are the words of the
    string with the variables put in place, and the names of the variables it uses, for the forbidden words. `base` is the folder a relative path is
    resolved against; `rel_whole` says the whole string is one path (a file tool's path field)."""
    urls = 0
    climbs = bool(CLIMB.search(text))
    home = bool(HOME.search(text))

    def url(m):
        nonlocal urls
        if m.group(1).lower() == "file":
            return " " + (m.group(2) if m.group(2).startswith("/") else "/" + m.group(2))
        urls += 1
        return " "
    t = expand(URL.sub(url, text))
    paths = []
    for m in PATH.finditer(t):
        p = m.group(0)
        while len(p) > 1 and p[-1] in ".," and p[-2] not in "./":
            p = p[:-1]
        paths.append((p, norm(p)))
    if rel_whole:
        s = t.strip()
        if s and not s.startswith("/") and "://" not in text:
            paths.append((s, join(base, s)))
        target = norm(s) if s.startswith("/") else (join(base, s) if s and "://" not in text else None)
        if target is not None and (target == "/" or ROOT_GLOB.match(target)):
            paths.append((s, "/"))
    elif kind == "command":
        paths.extend(command_paths(t, base))
    words = WORD.findall(expand(text)) + ["$" + (m.group(1) or m.group(2)) for m in SHELL_VAR.finditer(text)]
    return paths, urls, climbs, home, words


class Places:
    def __init__(self, allow, forbid):
        self.allow = [norm(a) for a in allow]
        self.roots = set()
        self.words = [w.casefold() for w in BUILT_IN_FORBIDDEN]
        for w in forbid:
            self.words.append(w.casefold())
            if w.startswith("/"):
                self.words.append(norm(w).casefold())
        self.words = sorted(set(self.words))

    def forbidden_in(self, s, harness_ok=False):
        s = s.casefold()
        return any(w in s for w in self.words if not (harness_ok and w == HARNESS_WORD))

    def own_folder(self, template, batch):
        """(own folder or None, inbox root or None) of an agent."""
        if "{batch}" not in template:
            return norm(template), None
        head = template.split("{batch}", 1)[0]
        root = norm(head.rsplit("/", 1)[0] or "/")
        if batch is None:
            return None, root
        return norm(template.replace("{batch}", batch)), root

    def classify(self, raw, p, own, saved=()):
        """The class of a path: `raw` as written, `p` resolved (None when its folder is not known)."""
        if p is not None and p.casefold() in saved:
            return "forbidden" if self.forbidden_in(p, harness_ok=True) else "own_output"
        if self.forbidden_in(raw) or (p is not None and self.forbidden_in(p)):
            return "forbidden"
        if p is None:
            return "relative"
        if own and under(p, own):
            return "own"
        for r in self.roots:
            if p.casefold() == r.casefold():
                return "inbox_root"
        if p == "/" or (own and under(own, p)):
            return "above"
        for r in self.roots:
            if under(p, r):
                return "other"
        for a in self.allow:
            if under(p, a):
                return "allowed"
        for s in SYSTEM:
            if under(p, s):
                return "system"
        for t in TEMP:
            if under(p, t):
                return "temp"
        for e in ELSEWHERE:
            if under(p, e):
                return "elsewhere"
        return "unplaced"


def read_agent(path, meta_path):
    """What one transcript holds: label, models, efforts, the tool calls (deduplicated, each with the `cwd` of its line)
    and the working folders; the sub-agents it started (its Task or Agent calls, less those whose result is an error
    that names no agent) and the agent ids the results of its tool calls name (`toolUseResult.agentId`)."""
    label, batch, asked = None, None, None
    if meta_path.is_file():
        try:
            meta = json.loads(meta_path.read_text())
        except (OSError, ValueError):
            meta = None
        if isinstance(meta, dict):
            desc = meta.get("description")
            if isinstance(desc, str):
                label = desc
                if ":" in desc:
                    batch = desc.split(":", 1)[1] or None
            if isinstance(meta.get("model"), str):
                asked = meta["model"]
    models, efforts, cwds, saved = Counter(), Counter(), set(), set()
    calls, seen, bad, no_cwd = [], set(), 0, 0
    starts, children, refused = [], set(), set()
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if not line.strip():
                continue
            try:
                o = json.loads(line)
            except ValueError:
                bad += 1
                continue
            if not isinstance(o, dict):
                bad += 1
                continue
            cwd = o.get("cwd") if isinstance(o.get("cwd"), str) else None
            if cwd is not None:
                cwds.add(cwd)
            if o.get("type") == "user" and isinstance(o.get("message"), dict):
                tur = o.get("toolUseResult")
                kid = tur.get("agentId") if isinstance(tur, dict) and isinstance(tur.get("agentId"), str) else None
                if kid:
                    children.add(kid)
                for b in o["message"].get("content") or []:
                    if isinstance(b, dict) and b.get("type") == "tool_result":
                        if b.get("is_error") is True and not kid:
                            refused.add(b.get("tool_use_id"))
                        for _, s in strings(b.get("content")):
                            for p in PATH.findall(s):
                                if "/tool-results/" in p:
                                    saved.add(norm(p.rstrip(".,")).casefold())
            if o.get("type") != "assistant":
                continue
            m = o.get("message")
            if not isinstance(m, dict):
                continue
            if isinstance(m.get("model"), str):
                models[m["model"]] += 1
            efforts[o.get("effort") if isinstance(o.get("effort"), str) else "unrecorded"] += 1
            for b in m.get("content") or []:
                if not isinstance(b, dict) or b.get("type") != "tool_use":
                    continue
                bid = b.get("id")
                if bid is not None:
                    if bid in seen:
                        continue
                    seen.add(bid)
                start = norm(cwd) if cwd is not None and cwd.startswith("/") else None
                if start is None:
                    no_cwd += 1
                calls.append((b.get("name") if isinstance(b.get("name"), str) else "?", b.get("input"), start))
                if b.get("name") in SUBAGENT_TOOLS:
                    starts.append(bid)
    return {"label": label, "batch": batch, "asked": asked, "models": models, "efforts": efforts, "cwds": cwds,
            "calls": calls, "bad": bad, "saved": saved, "no_cwd": no_cwd,
            "started": sum(1 for s in starts if s is None or s not in refused), "children": children, "subs": []}


def shown(name):
    return name if isinstance(name, str) and NAME.match(name) else "(a name not shown)"


class Parser(argparse.ArgumentParser):
    def error(self, message):
        """An error of the command line exits 1 (argparse's own 2 would read as "an agent was flagged"); a word of the
        message that holds a `/` (a path given on the command line) is not repeated."""
        fail(" ".join("(a path)" if "/" in w else w for w in message.split()) + " (see the docstring)")


def main():
    ap = Parser(description="Counts of where a workflow's agents reached (see the docstring).")
    ap.add_argument("dirs", nargs="+")
    ap.add_argument("--folder", action="append", required=True)
    ap.add_argument("--allow", action="append", default=[])
    ap.add_argument("--forbid", action="append", default=[])
    ap.add_argument("--details")
    ap.add_argument("--record")
    a = ap.parse_args()

    dirs = [Path(d).resolve() for d in a.dirs]
    details_path = Path(a.details).resolve() if a.details else None
    record_path = Path(a.record).resolve() if a.record else None
    if details_path and record_path and details_path == record_path:
        fail("--details and --record name the same file")
    for out in (details_path, record_path):
        if out and any(out == d or d in out.parents for d in dirs):
            fail("--details and --record must not be written into a transcript folder")
        if out and out.exists():
            if not out.is_file():
                fail("--details or --record names something that is not a file")
            out.unlink()
    if len(a.folder) not in (1, len(dirs)):
        fail(f"--folder is given {len(a.folder)} times for {len(dirs)} transcript folders: give it once, or once for each")
    templates = a.folder if len(a.folder) == len(dirs) else a.folder * len(dirs)
    for t in templates:
        if not t.startswith("/"):
            fail("--folder must be an absolute path")
        if t.count("{batch}") > 1:
            fail("--folder names {batch} more than once")
    for p in a.allow:
        if not p.startswith("/"):
            fail("--allow must be an absolute path")
    for w in a.forbid:
        if len(w.strip()) < 3 or w != w.strip():
            fail("--forbid needs a word of at least three characters, without spaces around it")
    places = Places(a.allow, a.forbid)
    for t in templates:
        if places.forbidden_in(t.replace("{batch}", "")) or places.forbidden_in(norm(t.replace("{batch}", "x"))):
            fail("a --folder holds a forbidden word: every path of the agents' own folders would be flagged")
    for p in places.allow:
        if places.forbidden_in(p):
            fail("an --allow prefix holds a forbidden word")

    def read(p, d):
        """One transcript, or None when it cannot be read."""
        try:
            ag = read_agent(p, p.with_name(p.name[:-len(".jsonl")] + ".meta.json"))
        except OSError:
            return None
        ag["id"] = p.name[len("agent-"):-len(".jsonl")]
        ag["dir"] = str(d)
        ag["dir_name"] = d.name
        return ag

    agents, deeper, unread_files, sub_read, not_attributed = [], 0, 0, 0, 0
    for d, t in zip(dirs, templates):
        if not d.is_dir():
            fail(f"not a folder: transcript folder {dirs.index(d) + 1}")
        found = sorted(d.glob("agent-*.jsonl"))
        below = sorted((p for p in d.rglob("agent-*.jsonl") if p.parent != d), key=lambda p: (len(p.parts), str(p)))
        if not found:
            fail(f"no agent transcript in transcript folder {dirs.index(d) + 1}")
        owner, mine = {}, []                            # agent id -> index of the agent it is counted under
        for p in found:
            ag = read(p, d)
            if ag is None:
                unread_files += 1
                continue
            ag["own"], root = places.own_folder(t, ag["batch"])
            if root:
                places.roots.add(root)
            owner[ag["id"]] = len(agents)
            mine.append(ag)
            agents.append(ag)
        if "{batch}" not in t and any(isinstance(ag["label"], str) and LABEL.match(ag["label"]) for ag in mine):
            fail(f"--folder has no {{batch}}, but the labels of the agents of transcript folder {dirs.index(d) + 1} "
                 "name batches (role:batch): give --folder with {batch} standing for the batch")
        pending = []
        for p in below:
            sub = read(p, d)
            if sub is None:
                unread_files += 1
                deeper += 1
            else:
                pending.append((p, sub))
        sub_read += len(pending)
        while pending:
            progress = True
            while progress:
                progress = False
                for p, sub in list(pending):
                    o = next((owner[k] for k in owner if sub["id"] in agents[owner[k]]["children"]), None)
                    if o is None:
                        for part in reversed(p.relative_to(d).parts[:-1]):
                            name = part[len("agent-"):] if part.startswith("agent-") else part
                            if name in owner:
                                o = owner[name]
                                break
                    if o is None:
                        continue
                    pa = agents[o]
                    pa["calls"] += sub["calls"]
                    for k in ("models", "efforts"):
                        pa[k].update(sub[k])
                    for k in ("cwds", "saved", "children"):
                        pa[k] |= sub[k]
                    for k in ("bad", "no_cwd", "started"):
                        pa[k] += sub[k]
                    pa["subs"].append(sub["id"])
                    owner[sub["id"]] = o
                    pending.remove((p, sub))
                    progress = True
            if pending:
                p, sub = pending.pop(0)
                sub.update({"label": None, "batch": None, "own": None, "unattributed": True})
                owner[sub["id"]] = len(agents)
                agents.append(sub)
                not_attributed += 1
    for ag in agents:
        if ag["own"] and places.forbidden_in(ag["own"]):
            fail("an agent's own folder holds a forbidden word: every path of it would be flagged")

    totals = {c: Counter() for c in CLASSES}           # class -> Counter(kind) of paths (and forbidden words)
    call_hits = Counter()                               # class -> tool calls with such a path
    agents_with = defaultdict(set)                      # class -> agent indexes
    tools, tool_agents = Counter(), defaultdict(set)
    climb_calls, home_calls, url_calls, rel_calls, nopath_search, rel_resolved = 0, 0, 0, 0, 0, 0
    climb_agents, home_agents, url_agents, rel_agents, nopath_agents = set(), set(), set(), set(), set()
    model_agents, effort_agents = defaultdict(set), defaultdict(set)
    cwd_agents = defaultdict(set)
    bad_lines, calls_without_cwd = 0, 0
    detail_rows, reached = [], []

    for i, ag in enumerate(agents):
        bad_lines += ag["bad"]
        calls_without_cwd += ag["no_cwd"]
        for m in ag["models"]:
            model_agents[m].add(i)
        for e in ag["efforts"]:
            effort_agents[e].add(i)
        for c in ag["cwds"]:
            cwd_agents[places.classify(c, norm(c), ag["own"]) if c.startswith("/") else "unplaced"].add(i)
        mine = {c: [] for c in CLASSES}
        mine_count = Counter()
        my_climbs, my_home = 0, 0
        for name, inp, cwd in ag["calls"]:
            tools[name] += 1
            tool_agents[name].add(i)
            seen_here = {}                              # resolved path (or raw, when not resolved) -> (raw, resolved, kind)
            words_here = {}                             # forbidden word -> kind
            climbed = homed = urled = False
            glob_base = cwd
            if name == "Glob" and isinstance(inp, dict) and isinstance(inp.get("path"), str) and inp["path"].strip():
                gp = expand(inp["path"].strip())
                glob_base = join(cwd, gp)
            for field, s in strings(inp):
                k = kind_of(name, field)
                whole = k == "file tool path" or (name == "Glob" and field == "pattern")
                if name == "Glob" and field == "pattern":
                    k = "file tool path"
                paths, urls, climbs, home, texts = scan(s, k, glob_base if field == "pattern" else cwd, whole)
                climbed |= climbs
                homed |= home
                urled |= urls > 0
                for raw, res in paths:
                    key = res.casefold() if res is not None else "?" + raw
                    seen_here.setdefault(key, (raw, res, k))
                if whole and name not in ANSWER_TOOLS and field in ("file_path", "notebook_path", "path"):
                    st = s.strip()
                    if st and not st.startswith(("/", "~", "$")) and "://" not in st:
                        rel_calls += 1
                        rel_agents.add(i)
                raws = sorted({r for r, _ in paths}, key=len, reverse=True)
                for w in texts:
                    if not places.forbidden_in(w):
                        continue
                    rest = w
                    for r in raws:
                        rest = rest.replace(r, " ")
                    if places.forbidden_in(rest) and not any(w in x or x in w for x in words_here):
                        words_here[w] = k
            if name in SEARCH_TOOLS and not (isinstance(inp, dict) and isinstance(inp.get("path"), str) and inp.get("path").strip()):
                nopath_search += 1
                nopath_agents.add(i)
                if cwd is None:
                    seen_here.setdefault("?.", (".", None, "file tool path"))
                else:
                    seen_here.setdefault(cwd.casefold(), (".", cwd, "file tool path"))
            rel_resolved += sum(1 for raw, res, _ in seen_here.values() if res is not None and not raw.startswith("/"))
            classes_here = set()
            for raw, res, k in seen_here.values():
                c = places.classify(raw, res, ag["own"], ag["saved"])
                totals[c][k] += 1
                classes_here.add(c)
                agents_with[c].add(i)
                mine_count[c] += 1
                row = {"tool": name, "kind": k, "path": res if res is not None else raw}
                if res is None or not raw.startswith("/"):
                    row["as_written"] = raw
                mine[c].append(row)
            for w, k in words_here.items():
                totals["forbidden"][k] += 1
                classes_here.add("forbidden")
                agents_with["forbidden"].add(i)
                mine_count["forbidden"] += 1
                mine["forbidden"].append({"tool": name, "kind": k, "word": w})
            for c in classes_here:
                call_hits[c] += 1
            if climbed:
                climb_calls += 1
                my_climbs += 1
                climb_agents.add(i)
            if homed:
                home_calls += 1
                my_home += 1
                home_agents.add(i)
            if urled:
                url_calls += 1
                url_agents.add(i)
        reached.append(mine_count)
        detail_rows.append({
            "agent": ag["id"], "label": ag["label"], "transcript_dir": ag["dir"], "own_folder": ag["own"],
            "working_folders": sorted(ag["cwds"]), "models": dict(ag["models"]), "asked_model": ag["asked"],
            "efforts": dict(ag["efforts"]), "tools": dict(Counter(n for n, _, _ in ag["calls"])),
            "tool_calls": len(ag["calls"]), "calls_climbing": my_climbs, "calls_naming_home": my_home,
            "sub_agents_started": ag["started"], "sub_agent_transcripts": ag["subs"],
            "paths": {c: v for c, v in mine.items() if v}})

    def lab(i):
        ag = agents[i]
        if ag.get("unattributed"):
            return f"sub-agent-not-attributed:agent-{shown(ag['id'])}"
        return ag["label"] if isinstance(ag["label"], str) and LABEL.match(ag["label"]) else f"agent-{shown(ag['id'])}"

    def role(i):
        ag = agents[i]
        if ag.get("unattributed"):
            return "sub-agent-not-attributed"
        return ag["label"].split(":", 1)[0] if isinstance(ag["label"], str) and LABEL.match(ag["label"]) else "(no role)"

    n = len(agents)
    calls = sum(tools.values())
    no_batch = sum(1 for ag in agents if ag["own"] is None and not ag.get("unattributed"))
    unattributed = {i for i, ag in enumerate(agents) if ag.get("unattributed")}
    missing = {i: ag["started"] - len(ag["subs"]) for i, ag in enumerate(agents) if ag["started"] > len(ag["subs"])}
    not_read = unread_files + sum(missing.values())
    print(f"transcript folders {len(dirs)} - agents {n} - tool calls {calls}"
          + (f" - lines that do not parse {bad_lines}" if bad_lines else "")
          + (f" - sub-agent transcripts read {sub_read}, not attributed {not_attributed}" if sub_read else ""))
    if no_batch:
        print(f"agents whose label gives no batch (no folder of their own): {no_batch}")
    print(f"inbox roots {len(places.roots)} - allowed prefixes {len(places.allow)} - forbidden words "
          f"{len(BUILT_IN_FORBIDDEN)} built in, {len(a.forbid)} given")
    print("paths by where they point (paths, and words in forbidden; tool calls; agents):")
    for c in CLASSES:
        tot = sum(totals[c].values())
        by_kind = ", ".join(f"{k} {totals[c][k]}" for k in KINDS if totals[c][k])
        print(f"  {c:<10} {tot:>6}; {call_hits[c]:>5}; {len(agents_with[c]):>3}" + (f"   ({by_kind})" if by_kind else ""))
    print(f"relative paths resolved against the folder they ran in: {rel_resolved}"
          + (f" - tool calls on lines that record no working folder: {calls_without_cwd}" if calls_without_cwd else ""))
    print(f"tool calls climbing out of a folder (..): {climb_calls} by {len(climb_agents)} agents")
    print(f"tool calls naming the home folder (~, $HOME): {home_calls} by {len(home_agents)} agents")
    print(f"tool calls naming a URL (not counted as paths): {url_calls} by {len(url_agents)} agents")
    print(f"file tool calls given a relative path: {rel_calls} by {len(rel_agents)} agents")
    print(f"searches given no path (they search the working folder): {nopath_search} by {len(nopath_agents)} agents")
    print("working folder recorded in the transcripts (agents): "
          + (", ".join(f"{c} {len(cwd_agents[c])}" for c in CLASSES if cwd_agents[c]) or "none recorded"))
    print("models (agents): " + (", ".join(f"{shown(m)} {len(v)}" for m, v in sorted(model_agents.items())) or "none recorded"))
    multi = sum(1 for ag in agents if len(ag["models"]) > 1)
    if multi:
        print(f"agents with more than one model: {multi}")
    print("efforts (agents): " + (", ".join(f"{shown(e)} {len(v)}" for e, v in sorted(effort_agents.items())) or "none recorded"))
    multi = sum(1 for ag in agents if len(ag["efforts"]) > 1)
    if multi:
        print(f"agents with more than one effort: {multi}")
    by_role = defaultdict(lambda: {"agents": 0, "models": Counter(), "asked_models": Counter(), "efforts": Counter()})
    for i, ag in enumerate(agents):
        r = by_role[role(i)]
        r["agents"] += 1
        for m in ag["models"]:
            r["models"][shown(m)] += 1
        r["asked_models"][shown(ag["asked"]) if ag["asked"] is not None else "unrecorded"] += 1
        for e in ag["efforts"]:
            r["efforts"][shown(e)] += 1
    for r in sorted(by_role):
        v = by_role[r]
        print(f"role {shown(r)}: agents {v['agents']}; models " + ", ".join(f"{m} {k}" for m, k in sorted(v["models"].items()))
              + "; asked for " + ", ".join(f"{m} {k}" for m, k in sorted(v["asked_models"].items()))
              + "; efforts " + ", ".join(f"{e} {k}" for e, k in sorted(v["efforts"].items())))
    print("tools (calls; agents): " + ", ".join(f"{shown(t)} {tools[t]}; {len(tool_agents[t])}" for t in sorted(tools)))
    flagged = set()
    for c in FLAGGED:
        if agents_with[c]:
            flagged |= agents_with[c]
            print(f"agents with something in {c}: " + " ".join(sorted(lab(i) for i in agents_with[c])))
    if unattributed:
        flagged |= unattributed
        print("sub-agent transcripts not attributed to the agent that started them: "
              + " ".join(sorted(lab(i) for i in unattributed)))
    if not flagged:
        print("no agent named a forbidden word, an unresolved relative path, or a path in another agent's folder, "
              "an inbox root, above its own folder or elsewhere")
    if not_read:
        print(f"agent transcripts not read: {not_read} (files that could not be read {unread_files}; sub-agents started "
              f"whose transcript was not found {sum(missing.values())}"
              + (", by " + " ".join(sorted(lab(i) for i in missing)) if missing else "") + "): the audit is not complete")

    if details_path:
        details_path.parent.mkdir(parents=True, exist_ok=True)
        details_path.write_text(json.dumps({
            "transcript_dirs": [str(d) for d in dirs], "folders": templates, "allow": places.allow,
            "forbidden_words": places.words, "inbox_roots": sorted(places.roots),
            "agents_climbing": sorted(lab(i) for i in climb_agents), "agents_naming_home": sorted(lab(i) for i in home_agents),
            "agents": detail_rows}, indent=1))
        print(f"details written: {len(detail_rows)} agents")
    if record_path:
        record_path.parent.mkdir(parents=True, exist_ok=True)
        record_path.write_text(json.dumps({
            "transcript_folders": len(dirs),
            "transcript_folder_names": [shown(d.name) for d in dirs],
            "agents": n, "tool_calls": calls, "lines_that_do_not_parse": bad_lines,
            "agent_transcripts_in_subfolders_not_read": deeper,
            "agent_transcripts_not_read": not_read, "sub_agent_transcripts_read": sub_read,
            "sub_agent_transcripts_not_attributed": not_attributed,
            "inbox_roots": len(places.roots), "allowed_prefixes": len(places.allow),
            "forbidden_words": {"built_in": len(BUILT_IN_FORBIDDEN), "given": len(a.forbid)},
            "flagged_classes": FLAGGED,
            "classes": {c: {"paths": sum(totals[c].values()), "tool_calls": call_hits[c], "agents": len(agents_with[c]),
                            "by_kind": {k: totals[c][k] for k in KINDS if totals[c][k]}} for c in CLASSES},
            "counts": {"relative_paths_resolved": rel_resolved, "tool_calls_on_lines_without_a_working_folder": calls_without_cwd,
                       "tool_calls_climbing": climb_calls, "tool_calls_naming_home": home_calls,
                       "tool_calls_naming_a_url": url_calls, "file_tool_calls_with_a_relative_path": rel_calls,
                       "searches_without_a_path": nopath_search},
            "working_folder_classes": {c: len(cwd_agents[c]) for c in CLASSES if cwd_agents[c]},
            "models": {shown(m): len(v) for m, v in sorted(model_agents.items())},
            "efforts": {shown(e): len(v) for e, v in sorted(effort_agents.items())},
            "by_role": {shown(r): {"agents": v["agents"], "models": dict(v["models"]), "asked_models": dict(v["asked_models"]),
                                   "efforts": dict(v["efforts"])} for r, v in sorted(by_role.items())},
            "tools": {shown(t): {"calls": tools[t], "agents": len(tool_agents[t])} for t in sorted(tools)},
            "by_agent": [{"label": lab(i), "models": {shown(m): k for m, k in sorted(ag["models"].items())},
                          "asked_model": shown(ag["asked"]) if ag["asked"] is not None else "unrecorded",
                          "efforts": {shown(e): k for e, k in sorted(ag["efforts"].items())},
                          "tools": {shown(t): k for t, k in sorted(Counter(nm for nm, _, _ in ag["calls"]).items())},
                          "reached": {c: reached[i][c] for c in CLASSES if reached[i][c]},
                          "flagged": i in flagged} for i, ag in enumerate(agents)],
            "flagged_agents": len(flagged),
            "flagged_labels": sorted(lab(i) for i in flagged)}, indent=1))
        print(f"record written: {n} agents, {len(flagged)} flagged")
    sys.exit(2 if flagged or not_read else 0)


if __name__ == "__main__":
    main()
