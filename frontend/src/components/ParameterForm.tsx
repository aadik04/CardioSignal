import type { ParameterSpec, Parameters } from "../types/api";
import { NumberField } from "./NumberField";
import { Button, Checkbox, Details, Select } from "./ui";

/** Whether a parameter has an effect given the current values of the others. */
export function isVisible(spec: ParameterSpec, specs: ParameterSpec[], values: Parameters): boolean {
  return Object.entries(spec.visible_when).every(([name, allowed]) => {
    const other = specs.find((item) => item.name === name);
    return allowed.includes(values[name] ?? other?.default ?? null);
  });
}

interface FormProps {
  specs: ParameterSpec[];
  values: Parameters;
  onChange: (values: Parameters) => void;
  explain?: boolean;
}

/** Form generated from the specification that the engine publishes. Named groups are folded. */
export function ParameterForm(props: FormProps) {
  const { specs, values, onChange } = props;
  if (specs.length === 0) return <p className="text-[13px] text-ink-3">No parameters.</p>;
  const groups = [...new Set(specs.map((spec) => spec.group))].filter(Boolean);
  return (
    <div className="space-y-3">
      <Fields {...props} group="" />
      {groups.map((group) => {
        const changed = specs.filter((spec) => spec.group === group && spec.name in values && values[spec.name] !== spec.default);
        return (
          <Details key={group} summary={changed.length > 0 ? `${group} (${changed.length} changed)` : group}>
            <div className="space-y-3">
              <Fields {...props} group={group} />
              {changed.length > 0 && (
                <Button variant="quiet" onClick={() => onChange(Object.fromEntries(Object.entries(values).filter(([name]) => !changed.some((spec) => spec.name === name))))}>
                  Restore defaults
                </Button>
              )}
            </div>
          </Details>
        );
      })}
    </div>
  );
}

function Fields({ specs, values, onChange, explain = false, group }: FormProps & { group: string }) {
  return (
    <div className="grid grid-cols-2 items-end gap-x-3 gap-y-3">
      {specs
        .filter((spec) => spec.group === group && isVisible(spec, specs, values))
        .map((spec) => {
          const value = spec.name in values ? values[spec.name]! : spec.default;
          const update = (next: Parameters[string]) => onChange({ ...values, [spec.name]: next });
          const help = explain ? spec.description : undefined;
          return (
            <div key={spec.name} title={spec.description} className={explain ? "col-span-2" : ""}>
              {spec.kind === "choice" ? (
                <Select
                  label={spec.label}
                  value={String(value)}
                  options={spec.choices.map((choice) => ({ value: choice, label: choice.replaceAll("_", " ") }))}
                  onChange={update}
                  help={help}
                />
              ) : spec.kind === "bool" ? (
                <div className="flex h-full items-end pb-1.5">
                  <Checkbox label={spec.label} checked={value === true} onChange={update} help={help} />
                </div>
              ) : (
                <NumberField
                  label={spec.label}
                  unit={spec.unit}
                  value={value as number | null}
                  onChange={update}
                  help={help}
                  integer={spec.kind === "int"}
                  nullable={spec.nullable}
                  emptyText={spec.nullable ? "automatic" : undefined}
                  minimum={spec.minimum}
                  maximum={spec.maximum}
                  exclusiveMinimum={spec.exclusive_minimum}
                  exclusiveMaximum={spec.exclusive_maximum}
                />
              )}
            </div>
          );
        })}
    </div>
  );
}
