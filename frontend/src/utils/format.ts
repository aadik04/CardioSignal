/** Significant digits for display; exports always carry full precision. */
export function number(value: number | null | undefined, digits = 4): string {
  if (value === null || value === undefined) return "–";
  if (value === 0) return "0";
  const size = Math.abs(value);
  if (size < 1e-3 || size >= 1e6) return value.toExponential(Math.max(0, digits - 1));
  const decimals = Math.max(0, digits - 1 - Math.floor(Math.log10(size)));
  return value.toFixed(Math.min(decimals, 6));
}

/** A fixed number of decimals. A value that rounds to zero carries no sign. */
export function fixed(value: number, decimals: number): string {
  const text = value.toFixed(decimals);
  return Number(text) === 0 ? text.replace("-", "") : text;
}

/** Time to the millisecond, so that a segment is never described less exactly than it was set. */
export function seconds(value: number): string {
  const total = Number(value.toFixed(3));
  if (total < 120) return `${total} s`;
  const minutes = Math.floor(total / 60);
  return `${minutes} min ${Number((total - 60 * minutes).toFixed(3))} s`;
}

export function milliseconds(value: number | null): string {
  return value === null ? "–" : `${number(value * 1000, 3)} ms`;
}

/** Size on disk in decimal units, as file managers show it. */
export function fileSize(bytes: number): string {
  if (bytes < 1e6) return `${Math.ceil(bytes / 1e3)} kB`;
  return bytes < 1e9 ? `${number(bytes / 1e6, 3)} MB` : `${number(bytes / 1e9, 3)} GB`;
}

/** Conventional p-value notation. */
export function pValue(value: number | null): string {
  if (value === null) return "–";
  return value < 0.001 ? "< 0.001" : value.toFixed(3);
}

export function dateTime(iso: string): string {
  return new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

/** Replace the placeholder "signal" by the actual amplitude unit. */
export function unitLabel(unit: string, signalUnit: string): string {
  return unit === "signal" ? signalUnit : unit;
}

export function amplitudeLabel(unit: string): string {
  return unit === "unknown" ? "Amplitude (unit unknown)" : `Amplitude (${unit})`;
}

export const PROCESSING_CLASS: Record<string, { short: string; long: string }> = {
  causal: { short: "Causal", long: "Uses present and past samples only. Could run in real time." },
  offline_zero_phase: {
    short: "Offline, zero phase",
    long: "Uses future samples. Not a model of a real-time system.",
  },
  offline_block: {
    short: "Offline, block",
    long: "Transforms the whole segment at once. Not a model of a real-time system.",
  },
};

/** Readable text for a diagnostic value of any shape. */
export function describe(value: unknown): string {
  if (typeof value === "number") return Number.isInteger(value) ? String(value) : number(value);
  if (Array.isArray(value)) {
    const shown = value.slice(0, 12).map(describe).join(", ");
    return value.length > 12 ? `${shown}, … (${value.length} values)` : shown;
  }
  if (typeof value === "object" && value !== null)
    return Object.entries(value).map(([name, item]) => `${name}: ${describe(item)}`).join(", ");
  return value === null ? "automatic" : String(value);
}
