/** Sélection façon Finder / Lightroom : clic, Cmd+clic (bascule), Maj+clic (plage). */
export interface SelectionState {
  selected: ReadonlySet<string>;
  anchor: string | null;
}

export function clickSelect(
  state: SelectionState,
  order: readonly string[],
  id: string,
  mods: { toggle: boolean; range: boolean },
): SelectionState {
  if (mods.range && state.anchor && order.includes(state.anchor)) {
    const a = order.indexOf(state.anchor);
    const b = order.indexOf(id);
    const [lo, hi] = a < b ? [a, b] : [b, a];
    const next = new Set(mods.toggle ? state.selected : []);
    order.slice(lo, hi + 1).forEach((x) => next.add(x));
    return { selected: next, anchor: state.anchor };
  }
  if (mods.toggle) {
    const next = new Set(state.selected);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    return { selected: next, anchor: id };
  }
  return { selected: new Set([id]), anchor: id };
}
