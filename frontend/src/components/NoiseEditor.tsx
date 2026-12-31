import { Plus, Trash2 } from "lucide-react";
import { useKeys } from "../hooks/useKeys";
import { useWorkspace } from "../hooks/useWorkspace";
import type { NoiseComponent, NoiseConfig } from "../types/api";
import { newComponent } from "../utils/defaults";
import { NumberField } from "./NumberField";
import { ParameterForm } from "./ParameterForm";
import { TechnicalNotes } from "./Technical";
import { Button, Details, IconButton, Select } from "./ui";

/** Editor for a noise condition. `unit` is the amplitude unit of the signal, if it is known. */
export function NoiseEditor({ value, onChange, unit }: { value: NoiseConfig; onChange: (value: NoiseConfig) => void; unit?: string }) {
  const { catalogue, recordings } = useWorkspace();
  const rows = useKeys(value.components.length);
  if (!catalogue) return null;
  const change = (part: Partial<NoiseConfig>) => onChange({ ...value, ...part });
  const setComponent = (index: number, part: Partial<NoiseComponent>) =>
    change({ components: value.components.map((item, i) => (i === index ? { ...item, ...part } : item)) });
  const snr = value.level_mode === "snr";

  return (
    <div className="space-y-4">
      <div className="space-y-3">
        <Select
          label="Level set by"
          value={value.level_mode}
          options={[
            { value: "snr", label: "Signal-to-noise ratio of the mixture" },
            { value: "amplitude", label: "RMS amplitude of each component" },
          ]}
          onChange={(level_mode) => change({ level_mode })}
        />
        {snr && (
          <>
            <NumberField label="Target SNR" unit="dB" value={value.target_snr_db} minimum={-60} maximum={120} onChange={(target) => target !== null && change({ target_snr_db: target })} />
            <Select
              label="SNR definition"
              value={value.snr_definition}
              options={[
                { value: "power", label: "Signal variance / noise variance" },
                { value: "qrs_amplitude", label: "QRS amplitude (as in NSTDB)" },
              ]}
              onChange={(snr_definition) => change({ snr_definition })}
              help="The two definitions give different numbers for the same mixture, often by 8 dB or more."
            />
            <Select
              label="SNR measured over"
              value={value.snr_scope}
              options={[
                { value: "segment", label: "The whole segment" },
                { value: "active", label: "Only where noise is present" },
              ]}
              onChange={(snr_scope) => change({ snr_scope })}
            />
          </>
        )}
      </div>

      <ol className="space-y-3">
        {value.components.map((component, index) => {
          const model = catalogue.noise_models.find((item) => item.id === component.type);
          return (
            <li key={rows.keys[index]} className="space-y-3 rounded border border-line bg-raised p-3">
              <div className="flex items-end gap-1">
                <div className="min-w-0 flex-1">
                  <Select
                    label={`Component ${index + 1}`}
                    value={component.type}
                    options={catalogue.noise_models.map((item) => ({ value: item.id, label: item.name }))}
                    onChange={(type) => setComponent(index, { type, parameters: type === "recorded" ? { recording_id: "" } : {} })}
                  />
                </div>
                <IconButton label={`Remove component ${index + 1}`} disabled={value.components.length === 1} onClick={() => (rows.remove(index), change({ components: value.components.filter((_, i) => i !== index) }))}>
                  <Trash2 size={15} aria-hidden />
                </IconButton>
              </div>
              {component.type === "recorded" && (
                <Select
                  label="Noise recording"
                  value={String(component.parameters.recording_id ?? "")}
                  options={[
                    ...(recordings.some((item) => item.id === component.parameters.recording_id)
                      ? []
                      : [{ value: String(component.parameters.recording_id ?? ""), label: component.parameters.recording_id ? "Recording no longer available" : "Choose a recording" }]),
                    ...recordings.map((item) => ({ value: item.id, label: item.name })),
                  ]}
                  onChange={(recording_id) => setComponent(index, { parameters: { ...component.parameters, recording_id } })}
                  help="Must contain noise only, for example NSTDB em, ma or bw."
                />
              )}
              {model && <ParameterForm specs={model.parameters} values={component.parameters} onChange={(parameters) => setComponent(index, { parameters })} />}
              <div className="grid grid-cols-3 gap-3">
                {snr ? (
                  <NumberField label="Power share" value={component.weight} minimum={0} exclusiveMinimum onChange={(weight) => weight !== null && setComponent(index, { weight })} />
                ) : (
                  <NumberField label={component.type === "gaussian" ? "SD" : "RMS"} unit={unit} value={component.rms_amplitude} minimum={0} exclusiveMinimum onChange={(rms) => rms !== null && setComponent(index, { rms_amplitude: rms })} />
                )}
                <NumberField label="Onset" unit="s" value={component.onset_s} minimum={0} onChange={(onset) => onset !== null && setComponent(index, { onset_s: onset })} />
                <NumberField label="Duration" unit="s" value={component.duration_s} nullable emptyText="to end" minimum={0} exclusiveMinimum onChange={(duration_s) => setComponent(index, { duration_s })} />
              </div>
              {model && (
                <Details summary="Model and assumptions">
                  <TechnicalNotes doc={model.documentation} version={model.version} />
                </Details>
              )}
            </li>
          );
        })}
      </ol>
      <Button onClick={() => change({ components: [...value.components, newComponent("gaussian")] })} disabled={value.components.length >= 12}>
        <Plus size={14} aria-hidden />
        Add noise component
      </Button>
    </div>
  );
}
