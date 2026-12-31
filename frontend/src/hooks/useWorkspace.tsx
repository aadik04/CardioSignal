import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api } from "../services/api";
import type {
  Catalogue,
  EvaluationConfig,
  Experiment,
  Health,
  MethodConfig,
  NoiseConfig,
  Project,
  Recording,
  Selection,
} from "../types/api";
import { clone, DEFAULT_EVALUATION, DEFAULT_NOISE, METHOD_PRESETS } from "../utils/defaults";
import { BACKEND_FOUND } from "./useRequest";
import { useStoredState } from "./useStoredState";

/** Long recordings open with this much signal; the interval can be changed anywhere. */
const INITIAL_INTERVAL_S = 30;

/** Why no noise can be added: it is there already, or the signal is no clean original. */
export type NoiseBlock = "stored" | "paired" | "processed";

export interface Workspace {
  health: Health | null;
  online: boolean | null;
  catalogue: Catalogue | null;
  project: Project | null;
  setProject: (project: Project) => void;
  recordings: Recording[];
  refreshRecordings: () => Promise<void>;
  /** The dialog belongs to the frame of the application. Pages change while it is open. */
  importOpen: boolean;
  setImportOpen: (open: boolean) => void;
  experiments: Experiment[];
  refreshExperiments: () => Promise<void>;
  recording: Recording | null;
  selection: Selection | null;
  selectRecording: (recording: Recording) => void;
  setSelection: (change: Partial<Selection>) => void;
  noise: NoiseConfig;
  setNoise: (noise: NoiseConfig) => void;
  /** Whether controlled noise is added. Never if `noiseBlocked` gives a reason against it. */
  noiseEnabled: boolean;
  noiseBlocked: NoiseBlock | null;
  setNoiseEnabled: (enabled: boolean) => void;
  seed: number;
  setSeed: (seed: number) => void;
  methods: MethodConfig[];
  setMethods: (methods: MethodConfig[]) => void;
  evaluation: EvaluationConfig;
  setEvaluation: (evaluation: EvaluationConfig) => void;
}

export const WorkspaceContext = createContext<Workspace | null>(null);

export function useWorkspace(): Workspace {
  const value = useContext(WorkspaceContext);
  if (!value) throw new Error("useWorkspace must be used inside WorkspaceProvider");
  return value;
}

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}
const isSelection = (value: unknown): value is Selection | null =>
  value === null || (isObject(value) && typeof value.recording_id === "string" && typeof value.channel === "number");
const isNoise = (value: unknown): value is NoiseConfig =>
  isObject(value) && Array.isArray(value.components) && value.components.length > 0 && typeof value.level_mode === "string";
export const isMethods = (value: unknown): value is MethodConfig[] =>
  Array.isArray(value) && value.length > 0 && value.every((item) => isObject(item) && Array.isArray(item.steps));
const isEvaluation = (value: unknown): value is EvaluationConfig =>
  isObject(value) && typeof value.edge_exclusion_s === "number" && typeof value.dc_mode === "string";
const isBoolean = (value: unknown): value is boolean => typeof value === "boolean";
const isSeed = (value: unknown): value is number => Number.isInteger(value) && (value as number) >= 0;

export function initialSelection(recording: Recording): Selection {
  return {
    recording_id: recording.id,
    channel: 0,
    start_s: 0,
    end_s: Math.min(recording.duration_s, INITIAL_INTERVAL_S),
  };
}

export function WorkspaceProvider({ children }: { children: ReactNode }) {
  const [health, setHealth] = useState<Health | null>(null);
  const [online, setOnline] = useState<boolean | null>(null);
  const [catalogue, setCatalogue] = useState<Catalogue | null>(null);
  const [project, setProject] = useState<Project | null>(null);
  const [recordings, setRecordings] = useState<Recording[]>([]);
  const [recordingsLoaded, setRecordingsLoaded] = useState(false);
  const [importOpen, setImportOpen] = useState(false);
  const [experiments, setExperiments] = useState<Experiment[]>([]);
  const [stored, setStored] = useStoredState<Selection | null>("selection", null, isSelection);
  const [noise, setNoise] = useStoredState<NoiseConfig>("noise", clone(DEFAULT_NOISE), isNoise);
  const [noiseWanted, setNoiseEnabled] = useStoredState<boolean>("noiseEnabled", true, isBoolean);
  const [seed, setSeed] = useStoredState<number>("seed", 1, isSeed);
  const [methods, setMethods] = useStoredState<MethodConfig[]>("methods", [clone(METHOD_PRESETS[1]!)], isMethods);
  const [evaluation, setEvaluation] = useStoredState<EvaluationConfig>("evaluation", DEFAULT_EVALUATION, isEvaluation);

  const refreshRecordings = useCallback(async () => {
    setRecordings(await api.recordings());
    setRecordingsLoaded(true);
  }, []);
  const refreshExperiments = useCallback(async () => setExperiments(await api.experiments()), []);

  // Connection check. When the backend comes back, everything is loaded again.
  useEffect(() => {
    let active = true;
    const check = () =>
      api
        .health()
        .then((result) => {
          if (!active) return;
          setHealth(result);
          setOnline(true);
          // Sent every time: a request can also fail between two checks.
          window.dispatchEvent(new Event(BACKEND_FOUND));
        })
        .catch(() => active && setOnline(false));
    void check();
    const timer = window.setInterval(check, 10_000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, []);

  useEffect(() => {
    if (!online) return;
    void Promise.all([
      api.catalogue().then(setCatalogue),
      api.project().then(setProject),
      refreshRecordings(),
      refreshExperiments(),
    ]).catch(() => setOnline(false));
  }, [online, refreshRecordings, refreshExperiments]);

  // Follow running experiments; stay quiet when there is nothing to follow.
  const busy = experiments.some((item) => item.status === "running" || item.status === "queued");
  useEffect(() => {
    if (!busy) return;
    const timer = window.setInterval(() => void refreshExperiments().catch(() => undefined), 700);
    return () => window.clearInterval(timer);
  }, [busy, refreshExperiments]);

  const recording = useMemo(
    () => recordings.find((item) => item.id === stored?.recording_id) ?? null,
    [recordings, stored],
  );

  // A stored selection may refer to a recording that has been deleted.
  useEffect(() => {
    if (!recordingsLoaded || recording) return;
    const first = recordings[0];
    if (first) setStored(initialSelection(first));
    else if (stored) setStored(null);
  }, [recordingsLoaded, recording, recordings, stored, setStored]);

  const noiseBlocked: NoiseBlock | null = recording?.has_ground_truth ? "stored" : recording?.is_processed ? "processed" : stored?.paired_reference_id ? "paired" : null;

  const value: Workspace = {
    health,
    online,
    catalogue,
    project,
    setProject,
    recordings,
    refreshRecordings,
    importOpen,
    setImportOpen,
    experiments,
    refreshExperiments,
    recording,
    selection: recording ? stored : null,
    selectRecording: (item) => setStored(initialSelection(item)),
    setSelection: (change) => setStored((previous) => (previous ? { ...previous, ...change } : previous)),
    noise,
    setNoise,
    noiseEnabled: noiseWanted && noiseBlocked === null,
    noiseBlocked,
    setNoiseEnabled,
    seed,
    setSeed,
    methods,
    setMethods,
    evaluation,
    setEvaluation,
  };
  return <WorkspaceContext.Provider value={value}>{children}</WorkspaceContext.Provider>;
}
