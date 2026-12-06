"""What the question authors and the outside-assistant agents did with their tools, read from the agents' own transcripts.

    agents_named.py authors <workflow transcript dir>
    agents_named.py assistants <workflow transcript dir> [<dir> ...]

The transcripts are the desktop application's files and are not in the repository, so this cannot be run again from the
repository alone. Read-only. It prints classes, program names, function names and file names, never a question, a reply or a
folder of this machine.

What it reads of a shell command. The text of a here-document is taken out of the command and classed by the program it is
fed to: fed to an interpreter (python, a shell, node, perl, ruby) it is code and is read as code; fed to anything else (cat
writing a file, the run tool) it is text being written, and is left out. The command without its here-documents is split
into simple commands (at a new line, ";", "&", "|", brackets and command substitutions, outside quotes), and the first word
of each, after assignments, is the program it runs. Python text (a here-document fed to python, or the text after
"python -c") is parsed, and every function it calls is listed by name, with the mode of every open().

authors: for each agent, its tool calls by name; the file each Write call created (name only); each shell command with
whether it ran or the application refused it (the result of that call is an error that says "denied"), the programs it runs,
the functions its Python calls, the modes of its open() calls and the names of the .jsonl files it names; the web searches.
"Calls that read or list a file" counts the Read, Grep, Glob, NotebookRead and LS calls and, in the shell commands that ran,
every program of READERS, every open() whose mode does not create or write, and every function of LISTERS.

assistants: for the agents whose label begins "assistant", every tool call, classed by the absolute paths it names (in the
command and in the code it runs): the run tool's wrapper, the scratch folder the agent was given (the one its instruction, the
first message of its transcript, names), a saved copy of one of its own long
tool outputs (the application keeps such a copy and names it to the agent in the tool result; a call that changes into the
folder of those copies is classed by the files it opens there by name), another scratch folder than the one it was given, a
path of the repository, any other absolute path. Also printed: how many agents were given each scratch folder, and in how many
folders two agents were at work at the same time (by the times of their first and last records); the programs run; the here-documents by the program they are fed to; the
functions the Python calls; where each command stands when it names a file by a relative name (the folder of its first cd,
or none); the words that follow the run tool's wrapper in the commands as written (the four of an outside assistant are xserver,
xnext, xtool and xsubmit; a command in a loop runs more than once, so these are not the numbers of calls made, which the run
tool's own log holds); and the calls that hold a wider reach (WIDE).

Limits. A program started in a way this does not follow (through eval, xargs, a variable that holds a command) is listed by
that word only. A file named through a variable is classed by the variable's text only where the same command assigns it.
The splitting is not a shell's: a command it cannot split (unbalanced quotes) is counted and read by patterns only.
A scratch folder is not one agent's alone (the count is printed), and this does not show whether an agent read a file that an
earlier agent of the same folder had left there. Text that a command writes to a file (a here-document fed to cat) is left
out as text even when a later word of the same command runs that file as a program. Not followed either: text piped from one
program into an interpreter; a pattern with * or ? after a folder's name; a folder's name that the command puts together; a
list of words given to subprocess other than the run tool's; a path spelled otherwise than the instruction gave it (another
letter case, "/./"); and, for the authors, a file fed to a program with "<", a script file run by an interpreter, and reading
through a library (pandas, numpy, sqlite3, shutil, git)."""
import ast, collections, glob, json, os, re, sys, warnings

ABS = re.compile(r"(?<![\w.~])(/(?:Users|private|tmp|var|etc|opt|usr|Library|Applications|System|Volumes|home|bin|dev)[^\s'\"`;|&<>)(]*)")
HERE = re.compile(r"<<-?[ \t]*(['\"]?)(\w+)\1[^\n]*\n(.*?)\n[ \t]*\2\b", re.S)
SCRATCH = re.compile(r"/sealed/scratch/([\w.-]+)")
RUN_TOOL = ("xserver", "xnext", "xtool", "xsubmit", "register", "start", "advance", "status", "pending", "reply", "export")
INTERPRETERS = ("python", "python3", "sh", "bash", "zsh", "node", "perl", "ruby", "osascript")
READERS = ("cat", "head", "tail", "less", "more", "grep", "egrep", "fgrep", "rg", "sed", "awk", "ls", "find", "tree", "du", "wc", "cp", "mv",
           "diff", "cmp", "jq", "xxd", "od", "strings", "file", "stat", "source", ".", "open", "nl", "sort", "uniq", "cut", "tr", "tee")
LISTERS = ("os.listdir", "os.walk", "os.scandir", "glob.glob", "glob.iglob", "os.popen", "os.system", "subprocess.run", "subprocess.check_output",
           "subprocess.Popen", "subprocess.call", "exec", "eval", "__import__")
KEYWORDS = ("if", "then", "else", "elif", "fi", "for", "do", "done", "while", "until", "case", "esac", "in", "{", "}", "!", "time", "function")
WIDE = (("..", r"(?<![\w.])\.\.(?:/|\s|$)"), ("~", r"(?<![\w.])~"), ("$HOME", r"\$\{?HOME\b"), ("$TMPDIR", r"\$\{?TMPDIR\b"), ("find", r"(?<![\w.-])find\s"),
        ("locate or mdfind", r"(?<![\w.-])(?:locate|mdfind)\s"), ("ls", r"(?<![\w.-])ls(?:\s|$)"), ("tree, du or rg", r"(?<![\w.-])(?:tree|du|rg)\s"),
        ("recursive grep", r"grep(?:\s+-{1,2}[\w=-]+)*\s+(?:-\w*[rR]\w*|--(?:dereference-)?recursive)\b"),
        ("a listing in Python", r"\b(?:os\.(?:listdir|walk|scandir)|glob\.i?glob|\.iterdir\(|\.rglob\(|\.glob\()"))


def calls(path):
    """(kind, block) for every tool call and tool result of a transcript, in order."""
    for line in open(path, encoding="utf-8"):
        try:
            r = json.loads(line)
        except ValueError:
            continue
        c = (r.get("message") or {}).get("content")
        for b in c if isinstance(c, list) else []:
            if isinstance(b, dict) and b.get("type") in ("tool_use", "tool_result"):
                yield b["type"], b


def given(path):
    """The scratch folders the agent's instruction (its first message) names, and the times of its first and last records."""
    named, times = None, []
    for line in open(path, encoding="utf-8"):
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if r.get("timestamp"):
            times.append(r["timestamp"])
        if named is None:
            c = (r.get("message") or {}).get("content")
            text = c if isinstance(c, str) else " ".join(b.get("text") or "" for b in c or [] if isinstance(b, dict))
            named = sorted(set(SCRATCH.findall(text)))
    return named or [], min(times, default=""), max(times, default="")


def labels(d):
    out = {}
    for line in open(os.path.join(d, "journal.jsonl"), encoding="utf-8"):
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if r.get("type") == "started":
            out[r["agentId"]] = r.get("label", "?")
    return out


def split(text):
    """The simple commands of a shell text, each a list of words. Quotes are kept on the words. None when the quotes do not balance."""
    out, word, words, q, i = [], "", [], None, 0

    def end_word():
        nonlocal word
        if word:
            words.append(word)
        word = ""

    def end_cmd():
        nonlocal words
        end_word()
        if words:
            out.append(words)
        words = []

    while i < len(text):
        c = text[i]
        if q:
            word += c
            if c == "\\" and q == '"' and i + 1 < len(text):
                word += text[i + 1]
                i += 1
            elif c == q:
                q = None
        elif c in "'\"":
            q = c
            word += c
        elif c == "\\" and i + 1 < len(text):
            if text[i + 1] != "\n":
                word += text[i + 1]
            i += 1
        elif c == "&" and (word.endswith((">", "<")) or text[i + 1:i + 2] == ">"):
            word += c  # ">&", "<&" and "&>" belong to a redirection
        elif c in "\n;&|()`":
            end_cmd()
        elif c in " \t\r":
            end_word()
        else:
            word += c
        i += 1
    if q:
        return None
    end_cmd()
    return out


def bare(word):
    return word[1:-1] if len(word) > 1 and word[0] == word[-1] and word[0] in "'\"" else word


def unquoted(word):
    """A quoted word as the program receives it: inside double quotes the shell takes the backslash off a quote, a backslash, "$" and "`"."""
    if len(word) > 1 and word[0] == word[-1] == '"':
        return re.sub(r"\\([\"\\$`])", r"\1", word[1:-1])
    return bare(word)


def program(words):
    """(the program a simple command runs, the words after it), after assignments and shell keywords; (None, []) when it only assigns."""
    skip = False
    for n, w in enumerate(words):
        if skip:  # the target of a redirection written apart from it
            skip = False
            continue
        if w in ("for", "select", "case"):  # a loop's header: its body is the simple commands that follow
            return None, []
        if re.match(r"^(?:\d*|&)[<>]", w):
            skip = bool(re.match(r"^(?:\d*|&)(?:>>?|<)$", w))
            continue
        if re.match(r"^[A-Za-z_]\w*=", w) or w in KEYWORDS:
            continue
        return bare(w), words[n + 1:]
    return None, []


def assigned(cmds):
    """The variables a command assigns to a constant, by name."""
    out = {}
    for words in cmds or []:
        for w in words:
            m = re.match(r"^([A-Za-z_]\w*)=(.*)$", w)
            if not m:
                break
            out[m.group(1)] = bare(m.group(2))
    return out


def resolved(word, names):
    """A word with the variables the same command assigned written out."""
    return re.sub(r"\$\{?([A-Za-z_]\w*)\}?", lambda m: names.get(m.group(1), m.group(0)), word)


def name_of(prog):
    """A program's name as printed: never a folder of this machine."""
    if prog.endswith("/tools/ho11"):
        return "(the run tool's wrapper)"
    if prog.startswith("$"):
        return "(a variable)"
    return os.path.basename(prog) if "/" in prog else prog


def dotted(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        inner = dotted(node.value)
        return (inner if inner in ("os", "os.path", "sys", "json", "re", "glob", "subprocess", "pathlib", "shutil", "io", "collections", "math", "statistics",
                                   "datetime", "itertools", "csv", "textwrap") else "(a value)") + "." + node.attr
    return "(a value)"


def python_text(code, called, modes, unparsed, given=None):
    """List what a Python text calls. Returns the number of calls that read or list (an open() that does not create or write, a LISTERS function)."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            tree = ast.parse(code)
    except (SyntaxError, ValueError):
        unparsed.append(1)
        n = len(re.findall(r"\bopen\(", code))
        modes["(not parsed)"] += n
        return n
    reads = 0
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name = dotted(node.func)
        called[name] += 1
        if name in LISTERS or name.endswith((".read_text", ".read_bytes", ".iterdir", ".rglob", ".glob")):
            reads += 1
        if name == "open" or name.endswith(".open"):
            mode = node.args[1] if len(node.args) > 1 else next((k.value for k in node.keywords if k.arg == "mode"), None)
            m = "r (none given)" if mode is None else mode.value if isinstance(mode, ast.Constant) and isinstance(mode.value, str) else "(not a constant)"
            modes[m] += 1
            if given is not None:
                first = node.args[0] if node.args else None
                given["a name written out" if isinstance(first, ast.Constant) and isinstance(first.value, str) else "a variable or an expression"] += 1
            if not any(ch in m for ch in "xwa") or m == "(not a constant)":
                reads += 1
    return reads


class Shell:
    """What one shell command runs: programs, here-documents, Python."""

    def __init__(self):
        self.programs, self.fed, self.called, self.modes = collections.Counter(), collections.Counter(), collections.Counter(), collections.Counter()
        self.given = collections.Counter()
        self.unparsed, self.unsplit, self.reads, self.code = [], 0, 0, ""

    def read(self, cmd, depth=0):
        """Returns the command without the here-documents that are text; adds to self.code every text that is run as code."""
        fed_code = []

        def take(m):
            before = cmd[:m.start()].rsplit("\n", 1)[-1]
            cmds = split(before) or [[]]
            prog, _ = program(cmds[-1] if cmds else [])
            prog = name_of(prog) if prog else "(nothing)"
            self.fed[prog] += 1
            if prog in INTERPRETERS:
                fed_code.append((prog, m.group(3)))
            return " "
        text = HERE.sub(take, cmd)
        for prog, body in fed_code:
            self.code += "\n" + body
            if prog.startswith("python"):
                self.reads += python_text(body, self.called, self.modes, self.unparsed, self.given)
            elif depth < 3:
                self.read(body, depth + 1)
        cmds = split(text)
        if cmds is None:
            self.unsplit += 1
            return text
        names = assigned(cmds)
        for inner in re.findall(r"\$\(([^()]*)\)", text):  # a command substitution inside double quotes is not split above
            for words in split(inner) or []:
                self._one(words, depth, names)
        for words in cmds:
            self._one(words, depth, names)
        return text

    def _one(self, words, depth, names):
        prog, rest = program(words)
        if prog is None:
            return
        prog, rest = resolved(prog, names), [resolved(bare(w), names) if n == 0 else w for n, w in enumerate(rest)]
        name = name_of(prog)
        self.programs[name] += 1
        if name in READERS:
            self.reads += 1
        if name in INTERPRETERS and "-c" in rest and rest.index("-c") + 1 < len(rest):
            code = unquoted(rest[rest.index("-c") + 1])  # it is part of the command's text already, so it is not added to self.code
            if name.startswith("python"):
                self.reads += python_text(code, self.called, self.modes, self.unparsed, self.given)
            elif depth < 3:
                self.read(code, depth + 1)
        elif name in ("zsh", "bash", "sh") and rest and not bare(rest[0]).endswith("/tools/ho11"):
            self.programs["(a shell given a script that is not the run tool's wrapper)"] += 1


def authors(d):
    lab = labels(d)
    for f in sorted(glob.glob(os.path.join(d, "agent-*.jsonl"))):
        aid = os.path.basename(f)[len("agent-"):-len(".jsonl")]
        names, written, reads, searches, shells, pending = collections.Counter(), [], 0, 0, [], {}
        for kind, b in calls(f):
            if kind == "tool_result":
                if b.get("tool_use_id") in pending:
                    said = json.dumps(b.get("content"))
                    pending.pop(b["tool_use_id"])["refused"] = bool(b.get("is_error")) and "denied" in said
                continue
            name = b.get("name")
            names[name] += 1
            inp = b.get("input") or {}
            if name == "Write":
                written.append(os.path.basename(inp.get("file_path") or "?"))
            elif name == "WebSearch":
                searches += 1
            elif name == "Bash":
                sh = Shell()
                sh.read(inp.get("command") or "")
                one = {"sh": sh, "refused": None, "files": sorted({os.path.basename(m) for m in re.findall(r"[\"'](/[^\"']+\.jsonl)[\"']", inp.get("command") or "")})}
                shells.append(one)
                pending[b.get("id")] = one
            elif name in ("Read", "Grep", "Glob", "NotebookRead", "LS"):
                reads += 1
        print(f"{lab.get(aid, '?')}: tool calls {dict(names)}; files created by a Write call {written}; web searches {searches}")
        for one in shells:
            sh = one["sh"]
            ran = "REFUSED by the application, so it did nothing" if one["refused"] else "ran" if one["refused"] is False else "NO RESULT ON RECORD"
            if not one["refused"]:
                reads += sh.reads
            print(f"    a shell command ({ran}): programs {dict(sh.programs)}; here-documents fed to {dict(sh.fed)}; its Python calls {dict(sorted(sh.called.items()))}; "
                  f"open() by mode {dict(sh.modes)}; Python not parsed {len(sh.unparsed)}; not split {sh.unsplit}; .jsonl files it names {one['files']}")
        print(f"    calls that read or list a file: {reads}")


def assistants(dirs):
    n, tools, classes, wide, own_out, not_own = 0, collections.Counter(), collections.Counter(), collections.Counter(), 0, 0
    run_tool, from_python, stands, total = collections.Counter(), collections.Counter(), collections.Counter(), Shell()
    given_n, spans, straight = collections.Counter(), collections.defaultdict(list), 0
    for d in dirs:
        lab = labels(d)
        for f in sorted(glob.glob(os.path.join(d, "agent-*.jsonl"))):
            aid = os.path.basename(f)[len("agent-"):-len(".jsonl")]
            if not lab.get(aid, "").startswith("assistant"):
                continue
            n += 1
            named, t0, t1 = given(f)
            given_n[len(named)] += 1
            own = named[0] if len(named) == 1 else None  # the scratch folder it was given
            if own:
                spans[own].append((t0, t1))
            told, todo = "", []
            for kind, b in calls(f):
                if kind == "tool_result":
                    told += json.dumps(b.get("content"))
                    continue
                tools[b.get("name")] += 1
                inp = b.get("input") or {}
                if b.get("name") == "Read":
                    text, shell = inp.get("file_path") or "", ""
                elif b.get("name") == "Bash":
                    one = Shell()
                    shell = one.read(inp.get("command") or "")
                    straight += len(re.findall(r"\bcat\s*>>?\s*\S+\s*<<", inp.get("command") or ""))
                    text = shell + "\n" + one.code  # the command without the text it writes, and the code it runs
                    for k in ("programs", "fed", "called", "modes", "given"):
                        getattr(total, k).update(getattr(one, k))
                    total.unparsed += one.unparsed
                    total.unsplit += one.unsplit
                else:
                    continue
                if not text:
                    continue
                todo.append((b.get("name"), text, shell, told))
            for name, text, shell, told_then in todo:
                kinds = set()
                for p in ABS.findall(text):
                    m = SCRATCH.search(p)
                    if m:
                        kinds.add("the scratch folder it was given" if m.group(1) == own else "ANOTHER SCRATCH FOLDER THAN THE ONE IT WAS GIVEN")
                    elif "/tool-results" in p:
                        # a file of that folder named in full, or the folder itself (a cd) and files opened there by name
                        saved = [os.path.basename(p)] if os.path.basename(p) else re.findall(r"open\(\s*[\"']([^\"'/]+)[\"']", text)
                        if not saved:
                            kinds.add("THE FOLDER OF SAVED TOOL OUTPUTS, NO FILE NAMED"); not_own += 1
                        for one in saved:
                            if one in told_then:
                                kinds.add("a saved copy of one of its own tool outputs"); own_out += 1
                            else:
                                kinds.add("A SAVED TOOL OUTPUT NOT ITS OWN"); not_own += 1
                    elif p.endswith("/tools/ho11"):
                        kinds.add("the run tool's wrapper")
                    elif p.startswith("/dev/"):
                        kinds.add("/dev/null" if p == "/dev/null" else "ANOTHER DEVICE: " + p[:40])
                    elif re.search(r"/strata(/|$)", p):
                        kinds.add("A PATH OF THE REPOSITORY: " + p.split("/strata", 1)[1][:60])
                    elif p in ("/private/tmp", "/tmp"):
                        kinds.add("the system's temporary folder itself, as the place of a cd")
                    else:
                        kinds.add("ANOTHER PATH")
                for k in kinds or {"no absolute path"}:
                    classes[(name, k)] += 1
                for word, pat in WIDE:
                    if re.search(pat, text):
                        wide[word] += 1
                if name != "Bash":
                    continue
                # where the command stands when it names a file by a relative name: the folder of its first cd, or none
                # (a relative name: the target of a redirection, a word given to a program of READERS that is written like a
                # file's name, a word given to an interpreter or to the run tool that ends like one, or a name written out in a Python open())
                cmds = split(shell) or []
                names = assigned(cmds)
                cds, rel = [], []
                for words in cmds:
                    prog, rest = program(words)
                    words = [resolved(bare(w), names) for w in words]
                    rest = [resolved(bare(w), names) for w in rest]
                    if prog == "cd":
                        cds.append(rest[0] if rest else "")
                    for i, w in enumerate(words):
                        m = re.match(r"^(?:\d*|&)(?:>>?|<)(.*)$", w)
                        target = (m.group(1) or (words[i + 1] if i + 1 < len(words) else "")) if m else ""
                        if target and not target.startswith(("/", "&", "$")):
                            rel.append(target)
                    if prog and name_of(prog) in READERS:
                        rel += [w for w in rest if re.match(r"^[\w.-]*[A-Za-z_][\w./-]*$", w) and not w.startswith("-")]
                    elif prog and name_of(prog) in INTERPRETERS:  # a script, or the run tool's arguments: those that end like a file's name
                        rel += [w for w in rest if re.match(r"^[\w./-]+\.[A-Za-z]{1,5}$", w) and not w.startswith(("-", "/"))]
                rel += re.findall(r"open\(\s*[\"']([^\"'/$]+)[\"']", text)
                if rel:
                    first = cds[0] if cds else ""
                    m = SCRATCH.search(first)
                    stands["the scratch folder it was given" if m and m.group(1) == own else "the folder of its saved tool outputs" if "/tool-results" in first
                           else "the system's temporary folder" if first in ("/private/tmp", "/tmp") else "ANOTHER FOLDER" if first else "NO cd: THE SESSION'S FOLDER"] += 1
                if "ho11" in text:  # the word that follows the wrapper, or a variable that may hold it
                    for m in re.finditer(r"(\S*ho11|\$\{?[A-Za-z_]\w*\}?)[\"']?[ \t]+([A-Za-z]\w*)", shell):
                        if m.group(2) in RUN_TOOL:
                            run_tool[m.group(2)] += 1
                        elif m.group(1).endswith("ho11"):
                            run_tool["ANOTHER WORD AFTER THE WRAPPER: " + m.group(2)] += 1
                    for m in re.finditer(r"ho11[\"']\s*,\s*[\"']([A-Za-z]\w*)", text):  # the wrapper run from Python, as a list of words
                        from_python[m.group(1) if m.group(1) in RUN_TOOL else "ANOTHER WORD AFTER THE WRAPPER: " + m.group(1)] += 1
    print(f"assistant agents: {n}; tool calls by name: {dict(tools)}")
    shared = sum(1 for v in spans.values() if any(b[0] < a[1] for a, b in zip(sorted(v), sorted(v)[1:])))
    print(f"scratch folders: agents by how many folders their instruction names {dict(sorted(given_n.items()))}; {len(spans)} folders for "
          f"{sum(len(v) for v in spans.values())} agents; folders by how many agents were given them "
          f"{dict(sorted(collections.Counter(len(v) for v in spans.values()).items()))}; folders in which two agents were at work at the same "
          f"time (by the times of their first and last records): {shared}")
    print("tool calls by the absolute paths they name, in the command and in the code it runs (a call can name more than one kind):")
    for (name, k), c in sorted(classes.items(), key=lambda x: (-x[1], x[0])):
        print(f"  {c:5d}  {name}: {k}")
    print(f"saved outputs opened: {own_out} mentions, each a file named to that agent in an earlier tool result of its own; not its own, or not named: {not_own}")
    print("the run tool's commands as written in the commands (not the number of calls made: a command in a loop runs more than once), "
          "by the word that follows its wrapper (of " + ", ".join(RUN_TOOL) + "):", dict(run_tool))
    print("the same where Python runs the wrapper (a list of words given to subprocess.run):", dict(from_python) or "none")
    print("programs the shell commands run (the first word of each simple command, here-documents taken out):")
    print("   ", dict(sorted(total.programs.items(), key=lambda x: (-x[1], x[0]))))
    print("here-documents by the program they are fed to (fed to an interpreter they are read as code, otherwise left out as text being written):")
    print("   ", dict(sorted(total.fed.items(), key=lambda x: (-x[1], x[0]))))
    print(f"commands of the form that writes a here-document straight to a file (cat > file <<): {straight}")
    print(f"functions called by the Python these commands run (python -c and here-documents fed to python; texts not parsed: {len(total.unparsed)}):")
    print("   ", dict(sorted(total.called.items(), key=lambda x: (-x[1], x[0]))))
    print("open() calls of that Python by mode:", dict(total.modes), "and by what names the file:", dict(total.given))
    print("commands that name a file by a relative name, by where the command stands (the folder of its first cd):")
    print("   ", dict(sorted(stands.items(), key=lambda x: (-x[1], x[0]))) or "none")
    print(f"commands that could not be split into simple commands: {total.unsplit}")
    print("calls holding a wider reach (" + ", ".join(w for w, _ in WIDE) + "):", dict(wide) or "none")


if __name__ == "__main__":
    if len(sys.argv) < 3 or sys.argv[1] not in ("authors", "assistants"):
        sys.exit(__doc__)
    authors(sys.argv[2]) if sys.argv[1] == "authors" else assistants(sys.argv[2:])
