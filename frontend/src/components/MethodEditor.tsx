import { ArrowDown, ArrowUp, Copy, Plus, RotateCcw, Trash2 } from "lucide-react";
import { useState } from "react";
import { useKeys } from "../hooks/useKeys";
import { useWorkspace } from "../hooks/useWorkspace";
import type { MethodConfig, ReferenceConfig, StepConfig } from "../types/api";
import { clone, METHOD_PRESETS, newStep, uniqueLabel } from "../utils/defaults";
import { NumberField } from "./NumberField";
import { ParameterForm } from "./ParameterForm";
import { TechnicalNotes } from "./Technical";
import { Button, Checkbox, Details, IconButton, Notice, Select, TextField } from "./ui";

const REFERENCE_HELP: Record<ReferenceConfig["kind"], string> = {
  sinusoid: "A generated sinusoid at the assumed mains frequency. Two filter taps are enough for it.",
  delayed_input: "The input itself, delayed. Cancels what is predictable from the past: narrow-band interference, but also part of the regular ECG.",
  channel: "A second channel of the same recording. Another ECG lead contains the heartbeat, which would be cancelled too.",
  simulated_sensor: "A simulated sensor that observes the injected noise. Possible only in controlled experiments; it is not evidence of performance without such a sensor.",
};

function ReferenceEditor({ value, optional, onChange }: { value: ReferenceConfig | null; optional: boolean; onChange: (value: ReferenceConfig | null) => void }) {
  const { recording, catalogue } = useWorkspace();
  const facts = value && catalogue?.adaptive_references[value.kind];
  const change = (part: Partial<ReferenceConfig>) => value && onChange({ ...value, ...part });
  return (
    <div className="space-y-3 border-l-2 border-line-strong pl-3">
      <Select
        label="Reference input"
        value={value?.kind ?? "none"}
        options={[
          { value: "none", label: "None" },
          { value: "sinusoid", label: "Mains sinusoid" },
          { value: "delayed_input", label: "Delayed input (line enhancer)" },
          { value: "channel", label: "Another channel" },
          { value: "simulated_sensor", label: "Simulated noise sensor" },
        ]}
        onChange={(kind) => onChange(kind === "none" ? null : { kind: kind as ReferenceConfig["kind"], ...(kind === "channel" ? { channel: 1 } : {}) })}
        help={value ? REFERENCE_HELP[value.kind] : undefined}
      />
      {!value &&
        (optional ? (
          <p className="text-xs text-ink-3">Optional. A reference is examined first and used only if it is related to the input and no heartbeat is found in it.</p>
        ) : (
          <Notice kind="warning">Adaptive filters cannot run without a reference input. No output will be produced.</Notice>
        ))}
      {facts && (
        <Details summary="What this reference assumes">
          <div className="space-y-1.5 text-[13px] text-ink-2">
            <p>{facts.setup}</p>
            <ul className="list-disc space-y-1 pl-4">
              {facts.assumptions.map((item) => (
                <li key={item}>{item}</li>
              ))}
            </ul>
          </div>
        </Details>
      )}
      {value?.kind === "sinusoid" && (
        <NumberField label="Reference frequency" unit="Hz" value={value.frequency_hz ?? 60} minimum={0} exclusiveMinimum onChange={(frequency_hz) => frequency_hz !== null && change({ frequency_hz })} />
      )}
      {value?.kind === "delayed_input" && (
        <NumberField label="Delay" unit="ms" value={value.delay_ms ?? 100} minimum={0} exclusiveMinimum onChange={(delay_ms) => delay_ms !== null && change({ delay_ms })} />
      )}
      {value?.kind === "channel" && (
        <Select
          label="Reference channel"
          value={String(value.channel ?? "")}
          options={[
            ...(recording?.channels.some((channel) => channel.index === value.channel) ? [] : [{ value: String(value.channel ?? ""), label: "Not available in this recording" }]),
            ...(recording?.channels ?? []).map((channel) => ({ value: String(channel.index), label: channel.name })),
          ]}
          onChange={(channel) => change({ channel: Number(channel) })}
        />
      )}
      {value?.kind === "simulated_sensor" && (
        <div className="grid grid-cols-2 gap-3">
          <NumberField label="Sensor noise" unit="x RMS" value={value.sensor_noise_ratio ?? 0.1} minimum={0} maximum={100} onChange={(ratio) => ratio !== null && change({ sensor_noise_ratio: ratio })} />
          <NumberField label="ECG leakage" unit="fraction" value={value.ecg_leakage ?? 0} minimum={0} maximum={10} onChange={(leakage) => leakage !== null && change({ ecg_leakage: leakage })} />
        </div>
      )}
    </div>
  );
}

function StepEditor({ step, index, count, onChange, onMove, onRemove, categories }: {
  step: StepConfig;
  index: number;
  count: number;
  onChange: (step: StepConfig) => void;
  onMove: (offset: number) => void;
  onRemove: () => void;
  categories?: string[];
}) {
  const { catalogue } = useWorkspace();
  const [explain, setExplain] = useState(false);
  if (!catalogue) return null;
  const info = catalogue.algorithms.find((item) => item.id === step.algorithm);
  // Superseded algorithms are offered only where an old configuration already uses them.
  const options = catalogue.algorithms.filter((item) => item.id === step.algorithm || (item.superseded_by.length === 0 && (!categories || categories.includes(item.category))));
  const changed = info?.parameters.some((spec) => spec.name in step.parameters && step.parameters[spec.name] !== spec.default) ?? false;
  return (
    <li className="space-y-3 rounded border border-line bg-raised p-3">
      <div className="flex items-end gap-0.5">
        <div className="min-w-0 flex-1">
          <Select
            label={count > 1 ? `Step ${index + 1}` : "Algorithm"}
            value={step.algorithm}
            options={options.map((item) => ({ value: item.id, label: item.name }))}
            onChange={(id) => {
              const next = catalogue.algorithms.find((item) => item.id === id);
              if (next) onChange(newStep(next));
            }}
          />
        </div>
        {count > 1 && (
          <>
            <IconButton label={`Move step ${index + 1} up`} disabled={index === 0} onClick={() => onMove(-1)}>
              <ArrowUp size={15} aria-hidden />
            </IconButton>
            <IconButton label={`Move step ${index + 1} down`} disabled={index === count - 1} onClick={() => onMove(1)}>
              <ArrowDown size={15} aria-hidden />
            </IconButton>
            <IconButton label={`Remove step ${index + 1}`} onClick={onRemove}>
              <Trash2 size={15} aria-hidden />
            </IconButton>
          </>
        )}
      </div>
      {info ? (
        <>
          <ParameterForm specs={info.parameters} values={step.parameters} onChange={(parameters) => onChange({ ...step, parameters })} explain={explain} />
          {(info.requires_reference || info.optional_reference) && <ReferenceEditor value={step.reference ?? null} optional={!info.requires_reference} onChange={(reference) => onChange({ ...step, reference })} />}
          {info.parameters.length > 0 && (
            <div className="flex flex-wrap items-center justify-between gap-2">
              <Checkbox label="Explain parameters" checked={explain} onChange={setExplain} />
              <Button variant="quiet" disabled={!changed} onClick={() => onChange({ ...step, parameters: {} })}>
                <RotateCcw size={14} aria-hidden />
                Reset parameters
              </Button>
            </div>
          )}
          <Details summary="Mathematics and limitations">
            <TechnicalNotes doc={info.documentation} version={info.version} />
          </Details>
        </>
      ) : (
        <Notice kind="error">The algorithm "{step.algorithm}" is not installed.</Notice>
      )}
    </li>
  );
}

/** Editor for one method: a label and a chain of algorithms. */
export function MethodEditor({ value, onChange, categories, taken = [] }: {
  value: MethodConfig;
  onChange: (value: MethodConfig) => void;
  /** Restrict the offered algorithms, for pages about one family. */
  categories?: string[];
  /** Labels used by other methods. */
  taken?: string[];
}) {
  const { catalogue } = useWorkspace();
  const rows = useKeys(value.steps.length);
  const setSteps = (steps: StepConfig[]) => onChange({ ...value, steps });
  const duplicate = taken.some((label) => label.trim() === value.label.trim());
  return (
    <div className="space-y-3">
      <TextField label="Label" value={value.label} onChange={(label) => onChange({ ...value, label })} />
      {(duplicate || value.label.trim() === "") && <Notice kind="error">{duplicate ? "Another method has this label." : "A method needs a label."}</Notice>}
      <ol className="space-y-3">
        {value.steps.map((step, index) => (
          <StepEditor
            key={rows.keys[index]}
            step={step}
            index={index}
            count={value.steps.length}
            categories={categories}
            onChange={(next) => setSteps(value.steps.map((item, i) => (i === index ? next : item)))}
            onRemove={() => (rows.remove(index), setSteps(value.steps.filter((_, i) => i !== index)))}
            onMove={(offset) => {
              const steps = [...value.steps];
              const [moved] = steps.splice(index, 1);
              if (moved) steps.splice(index + offset, 0, moved);
              rows.move(index, index + offset);
              setSteps(steps);
            }}
          />
        ))}
      </ol>
      {value.steps.length < 8 && catalogue && (
        <button
          type="button"
          className="inline-flex items-center gap-1.5 text-[13px] text-accent hover:underline"
          onClick={() => {
            const allowed = catalogue.algorithms.filter((item) => !categories || categories.includes(item.category));
            const next = allowed.find((item) => item.id === "notch") ?? allowed[0];
            if (next) setSteps([...value.steps, newStep(next)]);
          }}
        >
          <Plus size={14} aria-hidden />
          Add a step after this
        </button>
      )}
    </div>
  );
}

/** List of methods with one open for editing. */
export function MethodList({ methods, onChange, maximum, categories, roles }: {
  methods: MethodConfig[];
  onChange: (methods: MethodConfig[]) => void;
  maximum: number;
  categories?: string[];
  roles?: string[];
}) {
  const { catalogue } = useWorkspace();
  const [open, setOpen] = useState(0);
  const rows = useKeys(methods.length);
  const presets = METHOD_PRESETS.filter(
    (preset) => !categories || preset.steps.every((step) => categories.includes(catalogue?.algorithms.find((item) => item.id === step.algorithm)?.category ?? "")),
  );
  const current = Math.min(open, methods.length - 1);
  const labels = methods.map((method) => method.label);
  const add = (method: MethodConfig) => {
    onChange([...methods, { ...clone(method), label: uniqueLabel(method.label, labels) }]);
    setOpen(methods.length);
  };
  const remove = (index: number) => {
    rows.remove(index);
    // The open method stays open when one above it goes.
    if (index < current) setOpen(current - 1);
    else setOpen(current);
    onChange(methods.filter((_, i) => i !== index));
  };
  return (
    <div className="space-y-3">
      <ul className="space-y-1">
        {methods.map((method, index) => (
          <li key={rows.keys[index]} className={`flex items-center rounded border ${index === current ? "border-accent/60 bg-accent-soft" : "border-line"}`}>
            <button type="button" aria-pressed={index === current} onClick={() => setOpen(index)} className="flex min-h-8 min-w-0 flex-1 items-center gap-2 px-2.5 text-left text-[13px]">
              {roles && <span aria-hidden className="h-0.5 w-4 shrink-0 rounded" style={{ background: `var(--${roles[index]})` }} />}
              <span className="truncate">{method.label || "Unnamed method"}</span>
            </button>
            <IconButton label={`Duplicate ${method.label}`} disabled={methods.length >= maximum} onClick={() => add(method)}>
              <Copy size={14} aria-hidden />
            </IconButton>
            <IconButton label={`Remove ${method.label}`} disabled={methods.length === 1} onClick={() => remove(index)}>
              <Trash2 size={14} aria-hidden />
            </IconButton>
          </li>
        ))}
      </ul>
      {methods.length < maximum && (
        <Select
          label="Add a method"
          value=""
          options={[{ value: "", label: "Choose a starting point" }, ...presets.map((preset) => ({ value: preset.label, label: preset.label }))]}
          onChange={(label) => {
            const preset = METHOD_PRESETS.find((item) => item.label === label);
            if (preset) add(preset);
          }}
        />
      )}
      {methods[current] && (
        <div className="border-t border-line pt-3">
          <MethodEditor
            key={rows.keys[current]}
            value={methods[current]}
            categories={categories}
            taken={labels.filter((_, index) => index !== current)}
            onChange={(next) => onChange(methods.map((item, index) => (index === current ? next : item)))}
          />
        </div>
      )}
    </div>
  );
}
