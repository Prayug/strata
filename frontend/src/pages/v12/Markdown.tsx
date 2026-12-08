/* Markdown of an answer written by Claude Code, drawn as React elements (no HTML string is ever injected).
   Blocks: paragraphs, headings (# and ## are drawn the size of ###: an answer has no heading larger than that), fenced
   code, ordered and unordered lists (one level of nesting), tables, block quotes and rules. Inline: bold, italic, inline
   code, links (http and https only, opened in a new tab) and bare http(s) addresses.
   A result id of 12 hex characters written in backticks that is one of `results` becomes a link to /r/<id>.
   It is drawn again on every streamed delta, so any prefix of an answer must render without throwing: an unclosed **
   is bold to the end, an unclosed fence is code to the end, a table whose separator line has not arrived yet is text. */
import { Fragment, useMemo, type ReactNode } from "react";
import { Link } from "react-router-dom";

/* ------------------------------------------------------------------------------------------------ blocks */
type ListItem = { text: string; children: { ordered: boolean; start: number; items: string[] } | null };
type Block =
  | { t: "p"; text: string }
  | { t: "h"; level: number; text: string }
  | { t: "code"; lang: string; text: string }
  | { t: "list"; ordered: boolean; start: number; items: ListItem[] }
  | { t: "table"; align: ("left" | "right" | "center" | undefined)[]; head: string[]; rows: string[][] }
  | { t: "quote"; text: string }
  | { t: "hr" };

const FENCE = /^\s{0,3}(`{3,}|~{3,})\s*([\w+-]*)/;
const HEADING = /^\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$/;
const ITEM = /^(\s*)([-*+]|\d{1,9}[.)])\s+(.*)$/;
const RULE = /^\s{0,3}([-*_])(\s*\1){2,}\s*$/;
const SEP_CELL = /^\s*:?-{1,}:?\s*$/;

/** The cells of a table line: split on | that is not escaped (and not inside `code`), outer pipes dropped. */
function cells(line: string): string[] {
  let s = line.trim();
  if (s.startsWith("|")) s = s.slice(1);
  if (s.endsWith("|") && !s.endsWith("\\|")) s = s.slice(0, -1);
  const out: string[] = [];
  let cur = "";
  let code = false;
  for (let i = 0; i < s.length; i++) {
    const c = s[i];
    if (c === "\\" && s[i + 1] === "|") { cur += "|"; i++; continue; }
    if (c === "`") code = !code;
    if (c === "|" && !code) { out.push(cur.trim()); cur = ""; continue; }
    cur += c;
  }
  out.push(cur.trim());
  return out;
}

const isSeparator = (line: string) => {
  if (!line.includes("-")) return false;
  const cs = cells(line);
  return cs.length > 0 && cs.every((c) => SEP_CELL.test(c));
};
const isTableStart = (lines: string[], i: number) => lines[i].includes("|") && i + 1 < lines.length && isSeparator(lines[i + 1]) && cells(lines[i]).length >= 1;

function parseBlocks(src: string): Block[] {
  const lines = src.replace(/\r\n?/g, "\n").split("\n");
  const out: Block[] = [];
  let i = 0;
  const blank = (s: string | undefined) => s === undefined || s.trim() === "";
  const startsBlock = (k: number) => {
    const l = lines[k];
    return FENCE.test(l) || HEADING.test(l) || RULE.test(l) || /^\s{0,3}>/.test(l) || ITEM.test(l) || isTableStart(lines, k);
  };
  while (i < lines.length) {
    const line = lines[i];
    if (blank(line)) { i++; continue; }

    const fence = FENCE.exec(line);
    if (fence) {
      const mark = fence[1];
      const isClose = (l: string) => {
        const t = l.trim();
        return t.length >= mark.length && [...t].every((x) => x === mark[0]);
      };
      const body: string[] = [];
      i++;
      while (i < lines.length && !isClose(lines[i])) body.push(lines[i++]);
      i++; // the closing fence (or past the end while it is still being written)
      out.push({ t: "code", lang: fence[2] || "", text: body.join("\n") });
      continue;
    }
    const h = HEADING.exec(line);
    if (h) { out.push({ t: "h", level: h[1].length, text: h[2] }); i++; continue; }
    if (RULE.test(line)) { out.push({ t: "hr" }); i++; continue; }

    if (isTableStart(lines, i)) {
      const head = cells(lines[i]);
      const align = cells(lines[i + 1]).map((c) => {
        const l = c.startsWith(":"), r = c.endsWith(":");
        return l && r ? "center" : r ? "right" : l ? "left" : undefined;
      }) as ("left" | "right" | "center" | undefined)[];
      i += 2;
      const rows: string[][] = [];
      while (i < lines.length && !blank(lines[i]) && lines[i].includes("|")) rows.push(cells(lines[i++]));
      out.push({ t: "table", align, head, rows });
      continue;
    }

    if (/^\s{0,3}>/.test(line)) {
      const body: string[] = [];
      while (i < lines.length && /^\s{0,3}>/.test(lines[i])) body.push(lines[i++].replace(/^\s{0,3}>\s?/, ""));
      out.push({ t: "quote", text: body.join("\n") });
      continue;
    }

    const it = ITEM.exec(line);
    if (it) {
      const baseIndent = it[1].length;
      const ordered = /\d/.test(it[2]);
      const items: ListItem[] = [];
      while (i < lines.length) {
        const l = lines[i];
        if (blank(l)) {
          // a blank line ends the list unless the next line is another item of it (a "loose" list) or indented under it
          const next = lines[i + 1];
          const m = next !== undefined ? ITEM.exec(next) : null;
          if (m && (m[1].length > baseIndent || /\d/.test(m[2]) === ordered)) { i++; continue; }
          if (next !== undefined && /^\s{2,}\S/.test(next) && items.length) { i++; continue; }
          break;
        }
        const m = ITEM.exec(l);
        if (m && m[1].length <= baseIndent + 1) {
          if (/\d/.test(m[2]) !== ordered) break; // a list of the other kind starts
          items.push({ text: m[3], children: null });
          i++;
          continue;
        }
        if (m && items.length) {
          // one level of nesting: deeper items all go to the nested list of the last item
          const last = items[items.length - 1];
          const o = /\d/.test(m[2]);
          if (!last.children) last.children = { ordered: o, start: o ? parseInt(m[2], 10) || 1 : 1, items: [] };
          last.children.items.push(m[3]);
          i++;
          continue;
        }
        if (/^\s+\S/.test(l) && items.length) {
          // a continuation line of the last item (or of its last nested item)
          const last = items[items.length - 1];
          if (last.children && last.children.items.length) last.children.items[last.children.items.length - 1] += " " + l.trim();
          else last.text += " " + l.trim();
          i++;
          continue;
        }
        if (!m && items.length && !startsBlock(i)) {
          // a lazy continuation line directly under an item
          items[items.length - 1].text += " " + l.trim();
          i++;
          continue;
        }
        break;
      }
      out.push({ t: "list", ordered, start: ordered ? parseInt(it[2], 10) || 1 : 1, items });
      continue;
    }

    const body: string[] = [line];
    i++;
    while (i < lines.length && !blank(lines[i]) && !startsBlock(i)) body.push(lines[i++]);
    out.push({ t: "p", text: body.join("\n") });
  }
  return out;
}

/* ------------------------------------------------------------------------------------------------ inline */
const SAFE_URL = /^https?:\/\/[^\s<>"']+$/i;
const RESULT_ID = /^[0-9a-f]{12}$/;

interface Ctx { results: Set<string>; key: number }
const k = (c: Ctx) => c.key++;

function ExternalLink({ href, children }: { href: string; children: ReactNode }) {
  return <a className="v12-md-a" href={href} target="_blank" rel="noopener noreferrer">{children}</a>;
}

/** Finds the closing delimiter `d` from `from`, not escaped; for * and _ the character before it must not be a space. */
function closing(s: string, d: string, from: number): number {
  let j = from;
  while (j < s.length) {
    const p = s.indexOf(d, j);
    if (p < 0) return -1;
    if (s[p - 1] === "\\") { j = p + 1; continue; }
    if (d.length === 1 && (s[p - 1] === " " || p === from)) { j = p + 1; continue; }
    if (d.length === 1 && s[p + 1] === d) { j = p + 2; continue; } // part of a ** run, not a single *
    if (d === "_" && /\w/.test(s[p + 1] ?? "")) { j = p + 1; continue; }
    return p;
  }
  return -1;
}

/** Inline Markdown to React nodes. Never throws on unfinished text. */
function inline(s: string, c: Ctx): ReactNode[] {
  const out: ReactNode[] = [];
  let buf = "";
  const flush = () => { if (buf) { out.push(buf); buf = ""; } };
  let i = 0;
  while (i < s.length) {
    const ch = s[i];
    // an escaped character is itself
    if (ch === "\\" && i + 1 < s.length && /[\\`*_{}\[\]()#+\-.!|>~]/.test(s[i + 1])) { buf += s[i + 1]; i += 2; continue; }
    // a soft line break is a space; two trailing spaces (or a backslash) make a hard one
    if (ch === "\n") {
      if (/ {2,}$/.test(buf)) { buf = buf.replace(/ +$/, ""); flush(); out.push(<br key={k(c)} />); }
      else { buf = buf.replace(/ +$/, "") + " "; }
      i++;
      continue;
    }
    if (ch === "`") {
      let n = 1;
      while (s[i + n] === "`") n++;
      const tick = "`".repeat(n);
      const end = s.indexOf(tick, i + n);
      if (end < 0) { buf += s.slice(i, i + n); i += n; continue; } // unclosed: the backticks are text (they may be closed by the next delta)
      const code = s.slice(i + n, end).replace(/\n/g, " ");
      const inner = code.length > 2 && code.startsWith(" ") && code.endsWith(" ") ? code.slice(1, -1) : code;
      flush();
      if (RESULT_ID.test(inner) && c.results.has(inner)) out.push(<Link key={k(c)} className="v12-md-rid" to={`/r/${inner}`} data-testid="md-result-link"><code>{inner}</code></Link>);
      else out.push(<code key={k(c)} className="v12-md-code">{inner}</code>);
      i = end + n;
      continue;
    }
    if ((ch === "*" || ch === "_") && s[i + 1] === ch) {
      const d = ch + ch;
      if (ch === "_" && /\w/.test(s[i - 1] ?? "")) { buf += d; i += 2; continue; }
      const end = closing(s, d, i + 2);
      if (s[i + 2] === " " || s[i + 2] === undefined) { buf += d; i += 2; continue; }
      flush();
      if (end < 0) {
        // unclosed (still being written): bold to the end of the text
        out.push(<strong key={k(c)}>{inline(s.slice(i + 2), c)}</strong>);
        return out;
      }
      out.push(<strong key={k(c)}>{inline(s.slice(i + 2, end), c)}</strong>);
      i = end + 2;
      continue;
    }
    if (ch === "*" || ch === "_") {
      const opens = s[i + 1] !== undefined && s[i + 1] !== " " && s[i + 1] !== ch && !(ch === "_" && /\w/.test(s[i - 1] ?? ""));
      const end = opens ? closing(s, ch, i + 1) : -1;
      if (end < 0) { buf += ch; i++; continue; } // a lone * or _ (a product, a name with an underscore) is text
      flush();
      out.push(<em key={k(c)}>{inline(s.slice(i + 1, end), c)}</em>);
      i = end + 1;
      continue;
    }
    if (ch === "[") {
      // [text](url): find the matching ] and a (url) right after it
      let depth = 0, j = i;
      for (; j < s.length; j++) {
        if (s[j] === "\\") { j++; continue; }
        if (s[j] === "[") depth++;
        else if (s[j] === "]" && --depth === 0) break;
      }
      if (j < s.length && s[j + 1] === "(") {
        // the matching ")" (an address may hold balanced brackets of its own)
        let close = -1;
        for (let p = j + 2, d = 1; p < s.length; p++) {
          if (s[p] === "\\") { p++; continue; }
          if (s[p] === "(") d++;
          else if (s[p] === ")" && --d === 0) { close = p; break; }
        }
        if (close > 0) {
          const target = s.slice(j + 2, close).trim().split(/\s+/)[0] ?? "";
          const label = s.slice(i + 1, j);
          flush();
          const rid = /^\/r\/([0-9a-f]{12})$/.exec(target);
          if (SAFE_URL.test(target)) out.push(<ExternalLink key={k(c)} href={target}>{inline(label, c)}</ExternalLink>);
          else if (rid && c.results.has(rid[1])) out.push(<Link key={k(c)} className="v12-md-a" to={target}>{inline(label, c)}</Link>);
          else out.push(<Fragment key={k(c)}>{inline(label, c)}</Fragment>); // any other address is not followed: the words stay
          i = close + 1;
          continue;
        }
      }
      buf += ch;
      i++;
      continue;
    }
    if ((ch === "h" || ch === "H") && /^https?:\/\//i.test(s.slice(i, i + 8)) && !/\w/.test(s[i - 1] ?? "")) {
      const m = /^https?:\/\/[^\s<>"'`]+/i.exec(s.slice(i));
      if (m) {
        let url = m[0];
        while (/[.,;:!?)\]]$/.test(url) && !(url.endsWith(")") && url.includes("("))) url = url.slice(0, -1);
        if (SAFE_URL.test(url) && url.length > 8) {
          flush();
          out.push(<ExternalLink key={k(c)} href={url}>{url}</ExternalLink>);
          i += url.length;
          continue;
        }
      }
    }
    buf += ch;
    i++;
  }
  flush();
  return out;
}

/* ------------------------------------------------------------------------------------------------ the component */
function render(blocks: Block[], c: Ctx): ReactNode[] {
  return blocks.map((b, bi) => {
    switch (b.t) {
      case "p": return <p key={bi}>{inline(b.text, c)}</p>;
      case "h": {
        const lvl = Math.max(3, Math.min(6, b.level));
        const Tag = (lvl === 3 ? "h3" : lvl === 4 ? "h4" : "h5") as "h3" | "h4" | "h5";
        return <Tag key={bi}>{inline(b.text, c)}</Tag>;
      }
      case "code": return <pre key={bi} className="v12-md-pre"><code>{b.text}</code></pre>;
      case "hr": return <hr key={bi} />;
      case "quote": return <blockquote key={bi}>{render(parseBlocks(b.text), c)}</blockquote>;
      case "list": {
        const items = b.items.map((it, ii) => (
          <li key={ii}>
            {inline(it.text, c)}
            {it.children && (it.children.ordered
              ? <ol start={it.children.start !== 1 ? it.children.start : undefined}>{it.children.items.map((x, xi) => <li key={xi}>{inline(x, c)}</li>)}</ol>
              : <ul>{it.children.items.map((x, xi) => <li key={xi}>{inline(x, c)}</li>)}</ul>)}
          </li>
        ));
        return b.ordered ? <ol key={bi} start={b.start !== 1 ? b.start : undefined}>{items}</ol> : <ul key={bi}>{items}</ul>;
      }
      case "table": {
        const width = Math.max(b.head.length, ...b.rows.map((r) => r.length));
        const pad = (r: string[]) => Array.from({ length: width }, (_, j) => r[j] ?? "");
        return (
          <div key={bi} className="v12-tbox v12-md-table">
            <table className="v12-table">
              <thead><tr>{pad(b.head).map((h, j) => <th key={j} style={{ textAlign: b.align[j] }}>{inline(h, c)}</th>)}</tr></thead>
              <tbody>{b.rows.map((r, ri) => <tr key={ri}>{pad(r).map((x, j) => <td key={j} style={{ textAlign: b.align[j] }}>{inline(x, c)}</td>)}</tr>)}</tbody>
            </table>
          </div>
        );
      }
    }
  });
}

export default function Markdown({ text, results }: { text: string; results?: string[] }) {
  const body = useMemo(() => {
    const c: Ctx = { results: new Set((results ?? []).map((x) => x.toLowerCase())), key: 0 };
    try {
      return render(parseBlocks(text || ""), c);
    } catch {
      // never expected; an answer must still be readable whatever its shape
      return [<p key="raw" style={{ whiteSpace: "pre-wrap" }}>{text}</p>];
    }
  }, [text, results]);
  return <div className="v12-md" data-testid="markdown">{body}</div>;
}

export { Markdown };
