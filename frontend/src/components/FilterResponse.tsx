import { useState } from "react";
import { ResponseChart, type FrequencyScale, type GainScale } from "../charts/SpectralCharts";
import { useRequest } from "../hooks/useRequest";
import { api } from "../services/api";
import type { AvailableResponse, MethodConfig } from "../types/api";
import { number } from "../utils/format";
import { ErrorNotice, Facts, Notice, Panel, Tabs } from "./ui";

/** What a method was designed to be, next to what its response was measured to be. */
export function ResponseFacts({ response, role }: { response: AvailableResponse; role: string }) {
  const measured = response.half_power_hz.map((value) => `${number(value, 4)} Hz`).join(", ");
  return (
    <div className="space-y-3 border-t border-line pt-3">
      <p className="flex items-center gap-2 text-[13px] font-medium">
        <span aria-hidden className="h-0.5 w-4 rounded" style={{ background: `var(--${role})` }} />
        {response.label}
      </p>
      {response.designs.map((design, index) => (
        <div key={index}>
          {response.designs.length > 1 && <p className="mb-1 text-xs text-ink-2">Step {index + 1}: {design.name}</p>}
          <Facts
            items={[
              ["Order", `${design.order} (${design.order_explanation})${design.passes === 2 ? ", applied twice" : ""}`],
              ...design.marks.map((mark): [string, string] => [
                mark.kind === "notch" ? "Notch" : "Cutoff",
                `${number(mark.frequency_hz, 4)} Hz: ${mark.meaning}${mark.level_db === null ? "" : `, ${number(mark.level_db, 3)} dB in this mode`}`,
              ]),
              ...design.promises.map((promise): [string, string] => [promise.label, promise.value]),
            ]}
          />
        </div>
      ))}
      <Facts
        items={[
          ["Measured -3 dB points", measured || "None"],
          ["Highest gain", `${number(response.peak_gain_db, 3)} dB`],
          [
            "Delay from 5 to 15 Hz",
            response.qrs_delay_ms === null
              ? "Not defined"
              : `${number(response.qrs_delay_ms, 3)} ms on average, varies by ${number(response.qrs_delay_variation_ms, 3)} ms`,
          ],
        ]}
      />
    </div>
  );
}

/** Effective frequency response of every method, updated while its parameters change. */
export function FilterResponse({ methods, roles, fs, ready }: {
  methods: MethodConfig[];
  roles: string[];
  fs: number;
  /** Whether the backend can accept the methods. */
  ready: boolean;
}) {
  const [frequency, setFrequency] = useState<FrequencyScale>("linear");
  const [gain, setGain] = useState<GainScale>("full");
  const response = useRequest(ready ? JSON.stringify({ fs, methods }) : null, (signal) => api.response(fs, methods, signal), 250);
  const items = response.data ?? [];
  return (
    <Panel
      title="Frequency response"
      aside={
        <>
          <Tabs label="Magnitude range" value={gain} options={[{ value: "full", label: "Full range" }, { value: "passband", label: "Passband" }]} onChange={setGain} />
          <Tabs label="Frequency axis" value={frequency} options={[{ value: "linear", label: "Linear" }, { value: "log", label: "Logarithmic" }]} onChange={setFrequency} />
        </>
      }
    >
      <div className="space-y-3">
        <ErrorNotice error={response.error} />
        {items.some((item) => item.available) && <ResponseChart responses={items} roles={roles} nyquist={fs / 2} frequency={frequency} gain={gain} loading={response.loading} />}
        {items.map((item) => !item.available && <Notice key={item.label}>{item.label}: {item.reason}</Notice>)}
        <p className="text-xs text-ink-3">
          Effective response of the complete chain at {fs} Hz, up to the Nyquist frequency of {fs / 2} Hz. Dotted vertical lines mark cutoffs, dashed ones notches. A zero-phase IIR filter passes the signal twice, so its gain in dB is doubled and its phase is zero. The delay is the group delay. Values below the shown range are cut off.
        </p>
        {items.map((item, index) => item.available && <ResponseFacts key={item.label} response={item} role={roles[index] ?? "s-6"} />)}
      </div>
    </Panel>
  );
}
