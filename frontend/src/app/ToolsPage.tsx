/* Every specialist page, by what you would be doing, each with one line on what it is for. */
import { Link } from "react-router-dom";
import { TOOLS } from "./nav";

export default function ToolsPage() {
  return (
    <div className="pg" data-testid="tools">
      <h1 className="pg-h">All tools</h1>
      <p className="pg-sub">You rarely need these: a question on the first page picks the right calculation by itself. They are here for when you want to set every detail by hand.</p>
      {TOOLS.map((g) => (
        <section key={g.id} className="tools-group" data-testid={`tools-${g.id}`}>
          <h2>{g.label}</h2>
          <p>{g.what}</p>
          <ul>
            {g.items.map((p) => (
              <li key={p.to}><Link to={p.to} data-testid={`tool-${p.to.slice(1)}`}><b>{p.label}</b><span>{p.what}</span><kbd style={{ color: "var(--faint)", font: "11px var(--font-mono)" }}>g {p.key}</kbd></Link></li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}
