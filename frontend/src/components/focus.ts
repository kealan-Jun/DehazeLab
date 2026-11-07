/** Keep keyboard navigation inside a visible mobile modal panel. */
export function containTab(
  event: KeyboardEvent,
  container: HTMLElement | null,
) {
  if (event.key !== "Tab" || !container) return;
  const controls = [
    ...container.querySelectorAll<HTMLElement>(
      "button:not([disabled]),a[href],input:not([disabled]),select:not([disabled]),summary",
    ),
  ].filter((element) => element.getClientRects().length > 0);
  const first = controls[0],
    last = controls.at(-1);
  if (!first || !last) return;
  if (event.shiftKey && document.activeElement === first) {
    event.preventDefault();
    last.focus();
  } else if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault();
    first.focus();
  }
}
