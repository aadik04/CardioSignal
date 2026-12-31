import { useMemo } from "react";
import { Link } from "react-router-dom";
import { methodRole } from "../charts/theme";
import { EvaluationEditor } from "../components/EvaluationEditor";
import { FilterResponse } from "../components/FilterResponse";
import { LabLayout } from "../components/LabLayout";
import { MethodList } from "../components/MethodEditor";
import { NoRecording } from "../components/NoRecording";
import { NoiseSummary } from "../components/NoiseSummary";
import { PreviewResults, rolesFor } from "../components/PreviewResults";
import { SaveResult } from "../components/SaveResult";
import { SegmentPicker } from "../components/SegmentPicker";
import { Details, ErrorNotice, Loading, Notice, PageHeader, Panel } from "../components/ui";
import { usePreview } from "../hooks/usePreview";
import { useWorkspace } from "../hooks/useWorkspace";
import type { MethodConfig } from "../types/api";

/** The preview endpoint accepts six methods; experiments may have more. */
export const MAX_PREVIEW = 6;

/** Methods that can be sent to the backend: labels must be present and distinct. */
export function validLabels(methods: MethodConfig[]): boolean {
  const labels = methods.map((method) => method.label.trim());
  return labels.every(Boolean) && new Set(labels).size === labels.length;
}

export function FilteringLab() {
  const { recording, methods, setMethods, noise, noiseEnabled } = useWorkspace();
  const shown = methods.slice(0, MAX_PREVIEW);
  const preview = usePreview(shown, noiseEnabled ? noise : null);
  const valid = validLabels(methods);
  const labels = methods.map((method) => method.label);
  const key = labels.join("\n");
  const roles = useMemo(() => rolesFor(key.split("\n")), [key]);
  const roleList = methods.map((_, index) => methodRole(index));
  return (
    <>
      <PageHeader
        title="Filtering Laboratory"
        lead="Apply up to six methods to the same signal and compare what they remove and what they distort. Every change is applied at once. Nothing is stored until you save it."
        actions={
          <Link to="/experiments" className="inline-flex min-h-8 items-center text-[13px] text-accent hover:underline">
            Use these methods in an experiment
          </Link>
        }
      />
      {!recording ? (
        <NoRecording />
      ) : (
        <LabLayout
          controls={
            <>
              <Panel title="Methods">
                <MethodList methods={methods} onChange={setMethods} maximum={MAX_PREVIEW} roles={roleList} />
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
              <SaveResult methods={shown} ready={valid && preview.data !== null && !preview.loading && !preview.error} />
            </>
          }
        >
          {methods.length > MAX_PREVIEW && <Notice>The first {MAX_PREVIEW} of {methods.length} methods are shown. An experiment runs all of them.</Notice>}
          {!valid && <Notice kind="warning">Every method needs its own label.</Notice>}
          <ErrorNotice error={preview.error} />
          {preview.data ? (
            <PreviewResults preview={preview.data} loading={preview.loading} range={preview.range} onRange={preview.setRange} tab={preview.tab} onTab={preview.setTab} roles={roles} />
          ) : (
            preview.loading && <Loading>Applying methods</Loading>
          )}
          <FilterResponse methods={shown} roles={roleList} fs={recording.fs} />
        </LabLayout>
      )}
    </>
  );
}
