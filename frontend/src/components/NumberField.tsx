import { useEffect, useState } from "react";
import { Field } from "./ui";

export interface NumberFieldProps {
  label: string;
  value: number | null;
  onChange: (value: number | null) => void;
  unit?: string;
  help?: string;
  integer?: boolean;
  nullable?: boolean;
  /** Shown while the field is empty and empty is allowed. */
  emptyText?: string;
  minimum?: number | null;
  maximum?: number | null;
  exclusiveMinimum?: boolean;
  exclusiveMaximum?: boolean;
}

/** Decimal notation. `Number` alone would also read "0x10" as 16. */
export const DECIMAL = /^[+-]?(\d+\.?\d*|\.\d+)(e[+-]?\d+)?$/i;

/** Explain why `text` is not acceptable, or return `null`. */
export function numberProblem(text: string, props: Omit<NumberFieldProps, "label" | "value" | "onChange">): string | null {
  const trimmed = text.trim();
  if (trimmed === "") return props.nullable ? null : "Enter a number.";
  const value = DECIMAL.test(trimmed) ? Number(trimmed) : Number.NaN;
  if (!Number.isFinite(value)) return "Enter a number, with a point as decimal separator.";
  if (props.integer && !Number.isInteger(value)) return "Enter a whole number.";
  const { minimum, maximum } = props;
  if (minimum !== null && minimum !== undefined) {
    if (props.exclusiveMinimum ? value <= minimum : value < minimum)
      return `Must be ${props.exclusiveMinimum ? "greater than" : "at least"} ${minimum}.`;
  }
  if (maximum !== null && maximum !== undefined) {
    if (props.exclusiveMaximum ? value >= maximum : value > maximum)
      return `Must be ${props.exclusiveMaximum ? "less than" : "at most"} ${maximum}.`;
  }
  return null;
}

/**
 * Numeric input that never passes on an invalid value.
 *
 * Text that is not valid stays visible with an explanation, while the last valid value remains in
 * use. Silent clamping would run a computation with a number the researcher did not enter.
 */
export function NumberField(props: NumberFieldProps) {
  const { label, value, onChange, unit, help, emptyText } = props;
  const [text, setText] = useState(value === null ? "" : String(value));
  useEffect(() => {
    setText((current) => {
      const same = current.trim() === "" ? value === null : Number(current) === value;
      return same ? current : value === null ? "" : String(value);
    });
  }, [value]);
  const problem = numberProblem(text, props);
  return (
    <Field label={label} unit={unit} help={help} error={problem ? `${problem} Still using ${value ?? "the default"}.` : null}>
      {(ids) => (
        <input
          {...ids}
          type="text"
          inputMode="decimal"
          autoComplete="off"
          className="field num"
          placeholder={emptyText}
          value={text}
          onChange={(event) => {
            const next = event.target.value;
            setText(next);
            if (numberProblem(next, props) === null) onChange(next.trim() === "" ? null : Number(next));
          }}
        />
      )}
    </Field>
  );
}
