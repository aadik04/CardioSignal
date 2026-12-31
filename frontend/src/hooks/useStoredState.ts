import { useEffect, useState } from "react";

/** React state that survives a page reload. Falls back to memory if storage is unavailable. */
export function useStoredState<T>(key: string, initial: T, valid: (value: unknown) => value is T) {
  const [value, setValue] = useState<T>(() => {
    try {
      const stored = localStorage.getItem(`cardiosignal.${key}`);
      if (stored !== null) {
        const parsed: unknown = JSON.parse(stored);
        if (valid(parsed)) return parsed;
      }
    } catch {
      // Unreadable or blocked storage: start from the initial value.
    }
    return initial;
  });
  useEffect(() => {
    try {
      localStorage.setItem(`cardiosignal.${key}`, JSON.stringify(value));
    } catch {
      // Not saved. The application keeps working for this visit.
    }
  }, [key, value]);
  return [value, setValue] as const;
}
