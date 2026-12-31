import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError } from "../services/api";

/** Sent on `window` whenever a connection check succeeds. */
export const BACKEND_FOUND = "cardiosignal:backend-found";

export interface RequestState<T> {
  data: T | null;
  error: ApiError | null;
  loading: boolean;
  reload: () => void;
}

export function toApiError(error: unknown): ApiError {
  if (error instanceof ApiError) return error;
  return new ApiError(error instanceof Error ? error.message : String(error), "unknown", 0);
}

/**
 * Run a request whenever `key` changes and drop answers that are no longer wanted.
 *
 * `key` is a serialised description of the request; `null` means that nothing is requested. While
 * a new answer is loading the previous one stays available, so charts do not flicker. After an
 * error the previous answer is removed: it would not belong to the settings on screen.
 */
export function useRequest<T>(
  key: string | null,
  run: (signal: AbortSignal) => Promise<T>,
  delay = 0,
): RequestState<T> {
  const [state, setState] = useState<{ data: T | null; error: ApiError | null; loading: boolean }>({
    data: null,
    error: null,
    loading: key !== null,
  });
  const [version, setVersion] = useState(0);
  const latest = useRef(run);
  latest.current = run;

  useEffect(() => {
    if (key === null) {
      setState({ data: null, error: null, loading: false });
      return;
    }
    const controller = new AbortController();
    setState((previous) => ({ ...previous, loading: true }));
    const timer = window.setTimeout(() => {
      latest
        .current(controller.signal)
        .then((data) => {
          if (!controller.signal.aborted) setState({ data, error: null, loading: false });
        })
        .catch((error: unknown) => {
          if (!controller.signal.aborted) setState({ data: null, error: toApiError(error), loading: false });
        });
    }, delay);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [key, version, delay]);

  const reload = useCallback(() => setVersion((value) => value + 1), []);
  // A page that lost the backend must not keep its error once the backend is back.
  const lost = state.error?.code === "offline";
  useEffect(() => {
    if (!lost) return;
    window.addEventListener(BACKEND_FOUND, reload);
    return () => window.removeEventListener(BACKEND_FOUND, reload);
  }, [lost, reload]);
  return { ...state, reload };
}

/** State for an action started by the user, such as an import. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const run = useCallback(async <T,>(action: () => Promise<T>): Promise<T | undefined> => {
    setBusy(true);
    setError(null);
    try {
      return await action();
    } catch (caught) {
      setError(toApiError(caught));
      return undefined;
    } finally {
      setBusy(false);
    }
  }, []);
  return { busy, error, run, clear: useCallback(() => setError(null), []) };
}
