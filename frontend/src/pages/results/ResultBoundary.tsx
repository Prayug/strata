/* The last line of defence of a result page: when drawing it throws, the page says what failed and links the raw stored
   record instead of going blank or showing the router's developer error. The cause is still fixed where it happens (a page
   must handle every state the server can send); this only keeps a person from being stranded when one is missed. */
import { Component, type ErrorInfo, type ReactNode } from "react";

type Props = { id: string; raw: string; back?: { href: string; label: string }; children: ReactNode };

export class ResultBoundary extends Component<Props, { error: Error | null }> {
  state: { error: Error | null } = { error: null };

  static getDerivedStateFromError(error: Error) {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error(`result page ${this.props.id} failed to draw`, error, info.componentStack);
  }

  componentDidUpdate(prev: { id: string }) {
    if (prev.id !== this.props.id && this.state.error) this.setState({ error: null }); // another result: try again
  }

  render() {
    const { error } = this.state;
    if (!error) return this.props.children;
    return (
      <div role="alert" data-testid="result-failed" style={{ padding: "16px 20px", maxWidth: 760, lineHeight: 1.5 }}>
        <p style={{ fontWeight: 600, margin: "0 0 6px" }}>This page could not show result {this.props.id}.</p>
        <p style={{ margin: "0 0 6px" }}>
          The stored record has a shape this page did not expect, so nothing from it is shown here rather than something
          that might be wrong. The record itself is unchanged.
        </p>
        <p style={{ margin: "0 0 6px", fontFamily: "ui-monospace, monospace", fontSize: 12, opacity: 0.8 }}>What failed: {error.message}</p>
        <p style={{ margin: 0 }}>
          <a href={this.props.raw} target="_blank" rel="noreferrer" style={{ textDecoration: "underline" }}>Open the raw stored record</a>
          {" · "}
          <a href={this.props.back?.href ?? "/results"} style={{ textDecoration: "underline" }}>{this.props.back?.label ?? "Back to the list of runs"}</a>
        </p>
      </div>
    );
  }
}
