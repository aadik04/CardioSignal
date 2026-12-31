import { useState } from "react";

export type TimeRange = [number, number];

/** Visible part of the time axis. It returns to the full range when `key` changes. */
export function useRange(key: string) {
  const [state, setState] = useState<{ key: string; range: TimeRange | null }>({ key, range: null });
  const range = state.key === key ? state.range : null;
  return [range, (next: TimeRange | null) => setState({ key, range: next })] as const;
}
