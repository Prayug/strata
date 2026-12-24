/* A sentence of the server, printed so that no line ends between a minus sign and its amount ("before −$20,206 to −" / "$4,542"). */
import { Fragment } from "react";

export function Said({ text }: { text: string }) {
  return <>{text.split(/(−\$?\d[\d,.]*%?)/).map((x, i) => (i % 2 ? <span key={i} className="nb">{x}</span> : <Fragment key={i}>{x}</Fragment>))}</>;
}
