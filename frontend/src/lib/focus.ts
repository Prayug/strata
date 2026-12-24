/* Keyboard focus helpers for dialogs (the day sheet, the trade sheet, the command palette).
   Users r2 B4: with a sheet open, Tab went on to the page behind it (six Tabs and Enter followed a hidden top-bar link to /futures),
   because a dialog drawn at the end of <body> has nothing after it and the browser goes round to the top of the document. */

/** How a page scrolls to something by itself: gliding, or at once for somebody who has asked the Mac for less motion. */
export const gently = (): ScrollBehavior => (window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth");

const FOCUSABLE = [
  "a[href]", "button:not([disabled])", "input:not([disabled]):not([type=hidden])", "select:not([disabled])", "textarea:not([disabled])",
  "summary", "[tabindex]:not([tabindex='-1'])", "[contenteditable='true']",
].join(",");

/** The elements inside `root` that Tab stops at, in order (hidden ones left out). */
export function tabbable(root: HTMLElement): HTMLElement[] {
  return Array.from(root.querySelectorAll<HTMLElement>(FOCUSABLE)).filter((el) => el.getClientRects().length > 0 && !el.closest("[inert]"));
}

/** Call from a keydown handler: keeps Tab and Shift+Tab inside `root` (from the last stop to the first and back). Returns true
    when it moved the focus itself. Focus that is outside `root` (or on the dialog itself) is brought to the first stop. */
export function trapTab(root: HTMLElement | null, e: KeyboardEvent): boolean {
  if (!root || e.key !== "Tab") return false;
  const stops = tabbable(root);
  if (!stops.length) {
    e.preventDefault();
    root.focus();
    return true;
  }
  const first = stops[0];
  const last = stops[stops.length - 1];
  const at = document.activeElement as HTMLElement | null;
  const inside = !!at && root.contains(at) && stops.includes(at);
  if (!inside) {
    e.preventDefault();
    (e.shiftKey ? last : first).focus();
    return true;
  }
  if (e.shiftKey && at === first) {
    e.preventDefault();
    last.focus();
    return true;
  }
  if (!e.shiftKey && at === last) {
    e.preventDefault();
    first.focus();
    return true;
  }
  return false;
}
