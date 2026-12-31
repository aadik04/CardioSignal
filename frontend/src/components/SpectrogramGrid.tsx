import { useMemo } from "react";
import { SpectrogramChart, spectrogramPeak } from "../charts/SpectralCharts";
import type { SpectrogramView } from "../types/api";
import { Notice } from "./ui";

/** Spectrograms of signals in the same unit, on one colour scale so that they can be compared. */
export function SpectrogramGrid({ items, unit, loading }: { items: { label: string; view: SpectrogramView }[]; unit: string; loading: boolean }) {
  const peak = useMemo(
    () => items.reduce((top, item) => (item.view.spectrogram ? Math.max(top, spectrogramPeak(item.view.spectrogram)) : top), -Infinity),
    [items],
  );
  return (
    <div className="grid gap-4 xl:grid-cols-2">
      {items.map((item) => (
        <div key={item.label} className="min-w-0">
          <h3 className="mb-1 text-[13px] font-medium">{item.label}</h3>
          {item.view.spectrogram ? (
            <SpectrogramChart data={item.view.spectrogram} unit={unit} height={260} peak={peak} loading={loading} />
          ) : (
            <Notice>{item.view.spectrogram_unavailable}</Notice>
          )}
        </div>
      ))}
      <p className="text-xs text-ink-3 xl:col-span-2">All spectrograms share one colour scale, 80 dB below the strongest value.</p>
    </div>
  );
}
