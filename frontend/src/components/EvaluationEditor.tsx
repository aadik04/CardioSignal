import { useWorkspace } from "../hooks/useWorkspace";
import { NumberField } from "./NumberField";
import { Select } from "./ui";

/** Conventions of the evaluation. They apply equally to every method. */
export function EvaluationEditor() {
  const { evaluation, setEvaluation } = useWorkspace();
  return (
    <div className="space-y-3">
      <Select
        label="Constant offset"
        value={evaluation.dc_mode}
        options={[
          { value: "remove_mean", label: "Remove the mean before comparing" },
          { value: "raw", label: "Compare raw values" },
        ]}
        onChange={(dc_mode) => setEvaluation({ ...evaluation, dc_mode })}
        help="High-pass filters remove the offset of the ECG, which carries no physiological information. With raw values that counts as an error."
      />
      <NumberField
        label="Excluded at each end"
        unit="s"
        value={evaluation.edge_exclusion_s}
        minimum={0}
        onChange={(value) => value !== null && setEvaluation({ ...evaluation, edge_exclusion_s: value })}
        help="Keeps filter transients out of the metrics. The same samples are excluded for every method."
      />
      <NumberField
        label="Beat matching tolerance"
        unit="ms"
        value={evaluation.qrs_tolerance_ms}
        minimum={0}
        exclusiveMinimum
        maximum={500}
        onChange={(value) => value !== null && setEvaluation({ ...evaluation, qrs_tolerance_ms: value })}
        help="150 ms is the convention of ANSI/AAMI EC57."
      />
    </div>
  );
}
