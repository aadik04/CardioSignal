import type { Config, Data, Layout, PlotlyHTMLElement, PlotRelayoutEvent } from "plotly.js";
import { useEffect, useRef, useState } from "react";
import { Loading, Notice } from "../components/ui";

export type Range = [number, number];

const CONFIG: Partial<Config> = {
  displaylogo: false,
  showTips: false,
  doubleClick: "autosize",
  modeBarButtons: [["zoom2d", "pan2d", "zoomIn2d", "zoomOut2d", "toImage"]],
  toImageButtonOptions: { format: "svg", filename: "cardiosignal" },
};

/**
 * Thin React wrapper around Plotly.
 *
 * Plotly is loaded on first use because it is by far the largest dependency. `onRange` reports a
 * zoom on the horizontal axis, or `null` when the full range is requested.
 */
export function Plot({
  data,
  layout,
  height,
  label,
  loading = false,
  onRange,
}: {
  data: Data[];
  layout: Partial<Layout>;
  height: number;
  label: string;
  loading?: boolean;
  onRange?: (range: Range | null) => void;
}) {
  const element = useRef<HTMLDivElement>(null);
  const rangeHandler = useRef(onRange);
  rangeHandler.current = onRange;
  const [ready, setReady] = useState(false);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let active = true;
    import("plotly.js-dist-min")
      .then(async (module) => {
        // The bundle is CommonJS; depending on the bundler it arrives as default or namespace.
        const Plotly = ((module as { default?: unknown }).default ?? module) as typeof module;
        const node = element.current;
        if (!active || !node) return;
        const first = !node.dataset.ready;
        // On a narrow screen the toolbar would cover the legend; dragging still zooms.
        const displayModeBar = node.clientWidth < 480 ? false : ("hover" as const);
        await Plotly.react(node, data, { ...layout, height, autosize: true }, { ...CONFIG, displayModeBar, responsive: false });
        if (first && active) {
          node.dataset.ready = "true";
          (node as unknown as PlotlyHTMLElement).on("plotly_relayout", (event: PlotRelayoutEvent) => {
            const values = event as Record<string, unknown>;
            if (values["xaxis.autorange"]) rangeHandler.current?.(null);
            const low = values["xaxis.range[0]"];
            const high = values["xaxis.range[1]"];
            if (typeof low === "number" && typeof high === "number") rangeHandler.current?.([low, high]);
          });
          setReady(true);
        }
      })
      .catch(() => active && setFailed(true));
    return () => {
      active = false;
    };
  }, [data, layout, height]);

  useEffect(() => {
    const node = element.current;
    if (!node) return;
    let width = 0;
    const observer = new ResizeObserver(([entry]) => {
      const next = Math.round(entry?.contentRect.width ?? 0);
      if (next === width || next === 0 || !node.dataset.ready) return;
      width = next;
      void import("plotly.js-dist-min").then((module) => {
        const Plotly = ((module as { default?: unknown }).default ?? module) as typeof module;
        if (node.isConnected) void Plotly.Plots.resize(node);
      });
    });
    observer.observe(node);
    return () => {
      observer.disconnect();
      void import("plotly.js-dist-min").then((module) => {
        const Plotly = ((module as { default?: unknown }).default ?? module) as typeof module;
        if (node.dataset.ready && !node.isConnected) Plotly.purge(node);
      });
    };
  }, []);

  if (failed) return <Notice kind="error">The chart library could not be loaded. Reload the page.</Notice>;
  return (
    <figure aria-label={label} style={{ minHeight: height }} className={`transition-opacity ${loading ? "opacity-50" : ""}`}>
      {!ready && <Loading>Preparing chart</Loading>}
      <div ref={element} />
    </figure>
  );
}
