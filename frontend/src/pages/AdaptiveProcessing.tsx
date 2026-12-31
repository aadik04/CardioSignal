import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { methodRole } from "../charts/theme";
import { EvaluationEditor } from "../components/EvaluationEditor";
import { LabLayout } from "../components/LabLayout";
import { MethodList } from "../components/MethodEditor";
import { NoRecording } from "../components/NoRecording";
import { NoiseSummary } from "../components/NoiseSummary";
import { PreviewResults, rolesFor } from "../components/PreviewResults";
import { SegmentPicker } from "../components/SegmentPicker";
import { Formula } from "../components/Technical";
import { Button, Details, ErrorNotice, Loading, Notice, PageHeader, Panel } from "../components/ui";
import { usePreview } from "../hooks/usePreview";
import { useStoredState } from "../hooks/useStoredState";
import { isMethods, useWorkspace } from "../hooks/useWorkspace";
import type { MethodConfig } from "../types/api";
import { clone, METHOD_PRESETS, uniqueLabel } from "../utils/defaults";
import { MAX_PREVIEW, validLabels } from "./FilteringLab";

const ADAPTIVE = ["Adaptive"];
const INITIAL = METHOD_PRESETS.filter((preset) => preset.label.endsWith("mains canceller"));

function Principle() {
  return (
    <div className="max-w-[80ch] space-y-3 text-[13px] text-ink-2">
      <p>
        An adaptive canceller needs two inputs: the noisy ECG <Formula tex="d[n]" /> and a reference <Formula tex="u[n]" /> that is related to the interference but not to the heartbeat. The filter shapes the reference until it matches the interference, and the remainder is the output.
      </p>
      <div className="text-ink">
        <Formula block tex="y[n] = \mathbf w_n^{\mathsf T}\mathbf u_n, \qquad e[n] = d[n] - y[n]" />
      </div>
      <p>
        If the reference also contains the ECG, part of the ECG is cancelled. If it is unrelated to the interference, nothing useful is removed and the output gets noisier. Without a reference there is no error signal to learn from, so the filter is not run.
      </p>
    </div>
  );
}

export function AdaptiveProcessing() {
  const { recording, methods: shared, setMethods: setShared, noise, noiseEnabled } = useWorkspace();
  const [methods, setMethods] = useStoredState<MethodConfig[]>("adaptiveMethods", clone(INITIAL), isMethods);
  const [added, setAdded] = useState<string | null>(null);
  const preview = usePreview(methods, noiseEnabled ? noise : null);
  const key = methods.map((method) => method.label).join("\n");
  const roles = useMemo(() => rolesFor(key.split("\n")), [key]);
  const room = MAX_PREVIEW - shared.length;
  return (
    <>
      <PageHeader
        title="Adaptive Processing"
        lead="LMS, normalised LMS and RLS filters that learn from a reference input. Whether they beat fixed filters is an open question for your experiments."
        actions={
          <Button
            disabled={room < methods.length || !validLabels(methods)}
            title={room < methods.length ? "The Filtering Laboratory holds at most six methods." : undefined}
            onClick={() => {
              const labels = shared.map((method) => method.label);
              const copies = methods.map((method) => {
                const label = uniqueLabel(method.label, labels);
                labels.push(label);
                return { ...clone(method), label };
              });
              setShared([...shared, ...copies]);
              setAdded(copies.map((method) => method.label).join(", "));
            }}
          >
            Add to comparison
          </Button>
        }
      />
      {added && (
        <div className="mb-4">
          <Notice>
            Added to the Filtering Laboratory: {added}.{" "}
            <Link to="/filtering" className="text-accent hover:underline">
              Compare with fixed filters
            </Link>
          </Notice>
        </div>
      )}
      {!recording ? (
        <NoRecording />
      ) : (
        <LabLayout
          controls={
            <>
              <Panel title="Adaptive filters">
                <MethodList methods={methods} onChange={setMethods} maximum={4} categories={ADAPTIVE} roles={methods.map((_, index) => methodRole(index))} />
              </Panel>
              <Panel title="Input">
                <div className="space-y-4">
                  <SegmentPicker />
                  <NoiseSummary />
                </div>
              </Panel>
              <Panel>
                <Details summary="Evaluation conventions">
                  <EvaluationEditor />
                </Details>
              </Panel>
            </>
          }
        >
          <Panel>
            <Details summary="How an adaptive canceller works">
              <Principle />
            </Details>
          </Panel>
          {!validLabels(methods) && <Notice kind="warning">Every method needs its own label.</Notice>}
          <ErrorNotice error={preview.error} />
          {preview.data ? (
            <PreviewResults preview={preview.data} loading={preview.loading} range={preview.range} onRange={preview.setRange} tab={preview.tab} onTab={preview.setTab} roles={roles} />
          ) : (
            preview.loading && <Loading>Adapting filters</Loading>
          )}
        </LabLayout>
      )}
    </>
  );
}
