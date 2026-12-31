import { useState } from "react";
import { api } from "../services/api";
import type { MethodConfig, NoiseConfig } from "../types/api";
import { validLabels } from "../utils/defaults";
import type { ResultTab } from "../components/PreviewResults";
import { useRange } from "./useRange";
import { useRequest } from "./useRequest";
import { useWorkspace } from "./useWorkspace";

/** Apply methods to the active segment under the active noise condition. Nothing is stored. */
export function usePreview(methods: MethodConfig[], noise: NoiseConfig | null) {
  const { selection, seed, evaluation } = useWorkspace();
  const [range, setRange] = useRange(JSON.stringify(selection));
  const [tab, setTab] = useState<ResultTab>("waveforms");
  const body = selection && {
    selection,
    noise,
    seed,
    methods,
    evaluation,
    view: { start_s: range?.[0] ?? null, end_s: range?.[1] ?? null, spectrograms: tab === "spectrograms" },
  };
  const request = useRequest(body && validLabels(methods) ? JSON.stringify(body) : null, (signal) => api.preview(body!, signal), 250);
  return { ...request, range, setRange, tab, setTab };
}
