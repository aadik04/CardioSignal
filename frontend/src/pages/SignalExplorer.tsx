import { Trash2 } from "lucide-react";
import { useMemo, useState } from "react";
import { SpectrogramChart, spectrogramPeak, SpectrumChart } from "../charts/SpectralCharts";
import { methodRole, SERIES } from "../charts/theme";
import { decimationNote, WaveformChart, type WavePanel } from "../charts/WaveformChart";
import { OriginTag } from "../components/ConditionSummary";
import { AddRecordingButton, NoRecording } from "../components/NoRecording";
import { NumberField } from "../components/NumberField";
import { ProcessingHistory } from "../components/ProcessingHistory";
import { SegmentPicker } from "../components/SegmentPicker";
import { Button, Checkbox, Details, DownloadLink, ErrorNotice, Facts, IconButton, Loading, Notice, PageHeader, Panel, Select, Tabs, Warnings } from "../components/ui";
import type { TimeRange } from "../hooks/useRange";
import { useAction, useRequest } from "../hooks/useRequest";
import { useWorkspace } from "../hooks/useWorkspace";
import { api } from "../services/api";
import type { Recording, SignalComponent } from "../types/api";
import { dateTime, number, seconds } from "../utils/format";

type Mode = "waveform" | "amplitude" | "psd" | "spectrogram";
interface Source {
  recording: Recording;
  channel: number;
}
const MAX_SIGNALS = 5;
/** The noisy signal and the two signals that it was made from. */
const PARTS: { component: SignalComponent; label: string; role: string }[] = [
  { component: "observed", label: "Noisy signal", role: SERIES.input },
  { component: "clean", label: "Clean signal", role: SERIES.reference },
  { component: "noise", label: "Added noise", role: SERIES.noise },
];

function sourceLabel({ recording, channel }: Source): string {
  const info = recording.channels[channel];
  return `${recording.name}, ${info?.name ?? channel}${info && info.unit !== "unknown" ? ` (${info.unit})` : ""}`;
}

function RecordingDetails({ recording }: { recording: Recording }) {
  const { refreshRecordings } = useWorkspace();
  const { busy, error, run } = useAction();
  const [confirm, setConfirm] = useState(false);
  const metadata = Object.entries(recording.metadata).filter(([name, value]) => name !== "processing" && value !== null && value !== "" && !(Array.isArray(value) && value.length === 0));
  return (
    <Panel title="Recording" aside={<OriginTag origin={recording.origin} />}>
      <div className="space-y-4">
        <Facts
          items={[
            ["Name", recording.name],
            ["Sampling frequency", `${recording.fs} Hz`],
            ["Nyquist frequency", `${recording.nyquist_hz} Hz`],
            ["Duration", seconds(recording.duration_s)],
            ...(recording.start_time_s ? ([["First time stamp", `${recording.start_time_s} s in the source; times here count from the first sample`]] as [string, string][]) : []),
            ["Samples", recording.n_samples.toLocaleString()],
            ["Beat annotations", recording.annotations ? `${recording.annotations.beats.toLocaleString()}, from ${recording.annotations.source}` : "None"],
            ["Source format", recording.is_processed && recording.source_format === "processing" ? "Output of an algorithm" : recording.source_format.replaceAll("_", " ")],
            ["Dataset", recording.dataset ?? "Not stated"],
            ["Added", dateTime(recording.created_at)],
          ]}
        />
        <Warnings items={recording.warnings} />
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className="border-b border-line text-left text-ink-3">
                <th scope="col" className="py-1 pr-2 font-medium">Channel</th>
                <th scope="col" className="px-2 py-1 text-right font-medium">Min</th>
                <th scope="col" className="px-2 py-1 text-right font-medium">Max</th>
                <th scope="col" className="px-2 py-1 font-medium">Unit</th>
                <th scope="col" className="py-1 pl-2 text-right font-medium">Missing</th>
              </tr>
            </thead>
            <tbody>
              {recording.channels.map((channel) => (
                <tr key={channel.index}>
                  <td className="py-1 pr-2">{channel.name}</td>
                  <td className="num px-2 py-1 text-right">{number(channel.minimum, 3)}</td>
                  <td className="num px-2 py-1 text-right">{number(channel.maximum, 3)}</td>
                  <td className="px-2 py-1">{channel.unit}</td>
                  <td className="num py-1 pl-2 text-right">{channel.missing_samples.toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <Details summary="Provenance and metadata">
          <div className="space-y-3 text-xs">
            <ol className="list-decimal space-y-1 pl-4">
              {recording.provenance.map((step, index) => (
                <li key={index} className="[overflow-wrap:anywhere]">
                  {Object.entries(step).map(([name, value]) => `${name}: ${typeof value === "object" ? JSON.stringify(value) : String(value)}`).join("; ")}
                </li>
              ))}
            </ol>
            {metadata.length > 0 && <Facts items={metadata.map(([name, value]) => [name.replaceAll("_", " "), typeof value === "object" ? JSON.stringify(value) : String(value)])} />}
            <Facts
              items={[
                ["Data digest", <span className="num">{recording.digest}</span>],
                ...recording.sources.map((source): [string, React.ReactNode] => ["Source file", <span className="num">{source.path}, SHA-256 {source.sha256}</span>]),
              ]}
            />
          </div>
        </Details>
        <ErrorNotice error={error} />
        {confirm ? (
          <Notice kind="warning">
            <p className="mb-2">Remove {recording.name} from the project? Original files outside the project are not touched.</p>
            <div className="flex gap-2">
              <Button
                variant="danger"
                busy={busy}
                onClick={() =>
                  void run(async () => {
                    await api.deleteRecording(recording.id);
                    await refreshRecordings();
                    setConfirm(false);
                  })
                }
              >
                Remove recording
              </Button>
              <Button variant="quiet" onClick={() => setConfirm(false)}>
                Keep it
              </Button>
            </div>
          </Notice>
        ) : (
          <Button variant="quiet" onClick={() => setConfirm(true)}>
            <Trash2 size={14} aria-hidden />
            Remove recording
          </Button>
        )}
      </div>
    </Panel>
  );
}

/** A noisy recording keeps the colour that noisy signals have in the laboratories. */
function primaryRole(recording: Recording): string {
  return recording.has_ground_truth ? SERIES.input : SERIES.reference;
}

function Compare({ sources, extra, setExtra }: { sources: Source[]; extra: { id: string; channel: number }[]; setExtra: (extra: { id: string; channel: number }[]) => void }) {
  const { recordings } = useWorkspace();
  const shown = new Set(sources.map((source) => `${source.recording.id}/${source.channel}`));
  const options = recordings.flatMap((recording) => recording.channels.map((channel) => ({ value: `${recording.id}/${channel.index}`, label: sourceLabel({ recording, channel: channel.index }) }))).filter((option) => !shown.has(option.value));
  return (
    <Panel title="Compare signals">
      <div className="space-y-3">
        <ul className="space-y-1 text-[13px]">
          {sources.map((source, index) => (
            <li key={index} className="flex min-h-8 items-center gap-2">
              <span aria-hidden className="h-0.5 w-4 shrink-0 rounded" style={{ background: `var(--${index === 0 ? primaryRole(source.recording) : methodRole(index - 1)})` }} />
              <span className="min-w-0 flex-1 truncate" title={sourceLabel(source)}>{sourceLabel(source)}</span>
              {index > 0 && (
                <IconButton label={`Remove ${sourceLabel(source)}`} onClick={() => setExtra(extra.filter((item) => !(item.id === source.recording.id && item.channel === source.channel)))}>
                  <Trash2 size={14} aria-hidden />
                </IconButton>
              )}
            </li>
          ))}
        </ul>
        {options.length > 0 && sources.length < MAX_SIGNALS ? (
          <Select
            label="Add a signal"
            value=""
            options={[{ value: "", label: "Choose a recording and channel" }, ...options]}
            onChange={(value) => {
              const split = value.lastIndexOf("/");
              if (split > 0) setExtra([...extra, { id: value.slice(0, split), channel: Number(value.slice(split + 1)) }]);
            }}
            help="Shown over the same time interval."
          />
        ) : (
          options.length === 0 && <p className="text-xs text-ink-3">Add another recording to compare it with this one.</p>
        )}
      </div>
    </Panel>
  );
}

function SpectrumPanel({ titled, label, children }: { titled: boolean; label: string; children: React.ReactNode }) {
  return (
    <div>
      {titled && <h3 className="mb-1 text-[13px] font-medium">{label}</h3>}
      {children}
    </div>
  );
}

export function SignalExplorer() {
  const { recording, recordings, selection, setSelection } = useWorkspace();
  const [mode, setMode] = useState<Mode>("waveform");
  const [overlay, setOverlay] = useState(false);
  const [showParts, setShowParts] = useState(true);
  const [extra, setExtra] = useState<{ id: string; channel: number }[]>([]);
  const [welch, setWelch] = useState(4);
  const [window, setWindow] = useState(0.5);
  const [view, setView] = useState<{ key: string; range: TimeRange } | null>(null);

  // The chart covers the whole recording and opens on the selected segment.
  const segmentKey = JSON.stringify(selection);
  const segment = useMemo<TimeRange>(() => [selection?.start_s ?? 0, selection?.end_s ?? recording?.duration_s ?? 0], [selection, recording]);
  const full = useMemo<TimeRange>(() => [0, recording?.duration_s ?? 0], [recording]);
  const range = view?.key === segmentKey ? view.range : segment;

  const sources = useMemo<Source[]>(() => {
    if (!recording || !selection) return [];
    const others = extra.flatMap((item) => {
      const found = recordings.find((candidate) => candidate.id === item.id);
      return found && !(found.id === recording.id && item.channel === selection.channel) ? [{ recording: found, channel: item.channel }] : [];
    });
    return [{ recording, channel: selection.channel }, ...others];
  }, [recording, recordings, selection, extra]);
  const role = (index: number) => (index === 0 && recording ? primaryRole(recording) : methodRole(index - 1));
  const inside = (source: Source, start: number) => start < source.recording.duration_s - 2 / source.recording.fs;

  const split = Boolean(recording?.has_ground_truth) && showParts;
  const waveKey = mode === "waveform" && sources.length > 0 ? JSON.stringify([sources.map((source) => [source.recording.id, source.channel]), split, range]) : null;
  const waves = useRequest(
    waveKey,
    (signal) =>
      Promise.all(
        sources
          .flatMap((source, index) => (split && index === 0 ? PARTS : [{ component: "observed" as const, label: null, role: role(index) }]).map((part) => ({ source, part })))
          .filter(({ source }) => inside(source, range[0])).map(async ({ source, part }) => ({
          source,
          part,
          view: await api.signal(source.recording.id, source.channel, part.component, { start_s: range[0], end_s: Math.min(range[1], source.recording.duration_s) }, signal),
        })),
      ),
    120,
  );
  const spectrumKey = mode !== "waveform" && selection ? JSON.stringify([sources.map((source) => [source.recording.id, source.channel]), segment, selection.missing_policy, welch, window]) : null;
  const spectra = useRequest(
    spectrumKey,
    (signal) =>
      Promise.all(
        sources.filter((source) => inside(source, segment[0])).map(async (source) => ({
          source,
          view: await api.spectrum(
            {
              selection: { recording_id: source.recording.id, channel: source.channel, start_s: segment[0], end_s: Math.min(segment[1], source.recording.duration_s), missing_policy: selection?.missing_policy },
              welch_segment_s: welch,
              spectrogram_window_s: window,
              window: "hann",
            },
            signal,
          ),
        })),
      ),
    200,
  );

  const roleOf = (source: Source) => role(sources.findIndex((item) => item.recording.id === source.recording.id && item.channel === source.channel));
  const units = new Set(sources.map((source) => source.recording.channels[source.channel]?.unit));
  // Amplitudes are comparable only in the same known unit. Two uncalibrated signals are not.
  const single = sources.length === 1;
  const unit = units.size === 1 && (single || !units.has("unknown")) ? ([...units][0] ?? "unknown") : null;

  const panels = useMemo<WavePanel[]>(
    () => (waves.data ?? []).map((item) => ({ label: item.part.label ? `${item.part.label}: ${sourceLabel(item.source)}` : sourceLabel(item.source), trace: item.view, role: item.part.role, ownScale: unit === null })),
    // Roles follow the sources, which are part of the request.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [waves.data, unit],
  );
  const lines = useMemo(
    () =>
      (spectra.data ?? []).map((item) => ({
        label: sourceLabel(item.source),
        f: mode === "amplitude" ? item.view.amplitude.f : item.view.psd.f,
        values: mode === "amplitude" ? item.view.amplitude.a : item.view.psd.p,
        role: roleOf(item.source),
        unit: item.source.recording.channels[item.source.channel]?.unit ?? "unknown",
      })),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [spectra.data, mode],
  );
  const highlight = useMemo<TimeRange | null>(() => (range[0] >= segment[0] && range[1] <= segment[1] ? null : segment), [range, segment]);

  if (!recording || !selection)
    return (
      <>
        <PageHeader title="Signal Explorer" lead="Inspect recordings in time and frequency, and choose the segment that the laboratories use." />
        <NoRecording />
      </>
    );
  const maximumFrequency = Math.max(...sources.map((source) => source.recording.fs / 2));
  const first = waves.data?.[0]?.view;
  const hidden = sources.filter((source) => !inside(source, (mode === "waveform" ? range : segment)[0])).length;
  // Signals without a common unit get a chart each, so that no shared axis suggests a comparison.
  const charts = unit === null ? lines.map((line) => [line]) : [lines];
  const peak = (spectra.data ?? []).reduce((top, item) => (item.view.spectrogram ? Math.max(top, spectrogramPeak(item.view.spectrogram)) : top), -Infinity);
  const separate = "The units differ or are unknown, so every signal has its own scale. Do not compare their heights.";

  return (
    <>
      <PageHeader title="Signal Explorer" lead="Inspect recordings in time and frequency, and choose the segment that the laboratories use." actions={<AddRecordingButton />} />
      <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_340px]">
        <div className="min-w-0 space-y-4">
          <Panel
            title={
              <Tabs
                label="Display"
                value={mode}
                options={[
                  { value: "waveform", label: "Waveform" },
                  { value: "amplitude", label: "Amplitude spectrum" },
                  { value: "psd", label: "Power spectral density" },
                  { value: "spectrogram", label: "Spectrogram" },
                ]}
                onChange={setMode}
              />
            }
            aside={
              mode === "waveform" ? (
                <div className="flex flex-wrap gap-4">
                  {recording.has_ground_truth && <Checkbox label="Clean signal and noise" checked={showParts} onChange={setShowParts} />}
                  {panels.length > 1 && unit !== null && <Checkbox label="Overlay" checked={overlay} onChange={setOverlay} />}
                </div>
              ) : null
            }
          >
            <div className="space-y-3">
              <ErrorNotice error={waves.error ?? spectra.error} />
              {hidden > 0 && <Notice>{hidden === 1 ? "One signal is" : `${hidden} signals are`} shorter than this interval and not shown.</Notice>}
              {mode === "waveform" &&
                (panels.length > 0 ? (
                  <>
                    <WaveformChart
                      panels={panels}
                      unit={unit}
                      segment={full}
                      range={range}
                      onRange={(next) => setView({ key: segmentKey, range: next ?? full })}
                      loading={waves.loading}
                      beats={first?.beats_s}
                      overlay={overlay && unit !== null && panels.length > 1}
                      panelHeight={panels.length === 1 ? 300 : 160}
                      highlight={highlight}
                    />
                    <div className="flex flex-wrap items-center justify-between gap-3">
                      <p className="max-w-[80ch] text-xs text-ink-3">{panels.length > 1 && (unit === null ? `${separate} ` : "All signals share one amplitude scale. ")}{decimationNote(first) ?? "Every sample is shown."} Drag to zoom, double-click for the whole recording.</p>
                      <div className="flex flex-wrap gap-2">
                        <Button disabled={range[0] === segment[0] && range[1] === segment[1]} onClick={() => setSelection({ start_s: Number(range[0].toFixed(4)), end_s: Number(Math.min(range[1], full[1]).toFixed(4)) })}>
                          Use visible range as segment
                        </Button>
                        <Button variant="quiet" disabled={range[0] === full[0] && range[1] === full[1]} onClick={() => setView({ key: segmentKey, range: full })}>
                          Show whole recording
                        </Button>
                      </div>
                    </div>
                    {first && (
                      <Facts
                        items={[
                          ["Visible range", `${seconds(range[0])} to ${seconds(range[1])}`],
                          ["Minimum and maximum", <span className="num">{number(first.statistics.minimum)} to {number(first.statistics.maximum)} {first.unit}</span>],
                          ["Mean and SD", <span className="num">{number(first.statistics.mean)}, {number(first.statistics.sd)} {first.unit}</span>],
                          ["Missing samples", first.statistics.missing_samples.toLocaleString()],
                        ]}
                      />
                    )}
                  </>
                ) : (
                  waves.loading && <Loading>Reading signal</Loading>
                ))}
              {mode !== "waveform" && !spectra.data && spectra.loading && <Loading>Computing spectra</Loading>}
              {mode === "amplitude" && lines.length > 0 && (
                <>
                  {charts.map((group) => (
                    <SpectrumPanel key={group[0]!.label} titled={charts.length > 1} label={group[0]!.label}>
                      <SpectrumChart lines={group} yTitle={group[0]!.unit === "unknown" ? "Amplitude (unit unknown)" : `Amplitude (${group[0]!.unit})`} log={false} maximumFrequency={maximumFrequency} loading={spectra.loading} height={charts.length > 1 ? 260 : 400} />
                    </SpectrumPanel>
                  ))}
                  <p className="text-xs text-ink-3">{unit === null && `${separate} `}Single FFT of the segment with a Hann window. A sinusoid of amplitude A at a bin centre appears with height A.</p>
                </>
              )}
              {mode === "psd" && lines.length > 0 && (
                <>
                  {charts.map((group) => (
                    <SpectrumPanel key={group[0]!.label} titled={charts.length > 1} label={group[0]!.label}>
                      <SpectrumChart lines={group} yTitle={group[0]!.unit === "unknown" ? "PSD (1/Hz)" : `PSD (${group[0]!.unit}\u00b2/Hz)`} maximumFrequency={maximumFrequency} loading={spectra.loading} height={charts.length > 1 ? 260 : 400} />
                    </SpectrumPanel>
                  ))}
                  {unit === null && <p className="text-xs text-ink-3">{separate}</p>}
                  <div className="flex flex-wrap items-end gap-4">
                    <div className="w-44">
                      <NumberField label="Welch segment" unit="s" value={welch} minimum={0} exclusiveMinimum maximum={600} onChange={(value) => value !== null && setWelch(value)} />
                    </div>
                    <p className="text-xs text-ink-3">
                      Resolution {number(Number(spectra.data?.[0]?.view.psd.settings.resolution_hz), 3)} Hz. Longer segments resolve finer detail but average less.
                    </p>
                  </div>
                </>
              )}
              {mode === "spectrogram" && (
                <>
                  {spectra.data?.map((item) => (
                    <div key={`${item.source.recording.id}/${item.source.channel}`}>
                      <h3 className="mb-1 text-[13px] font-medium">{sourceLabel(item.source)}</h3>
                      {item.view.spectrogram ? (
                        <SpectrogramChart data={item.view.spectrogram} unit={item.source.recording.channels[item.source.channel]?.unit ?? "unknown"} peak={unit === null ? undefined : peak} loading={spectra.loading} />
                      ) : (
                        <Notice>{item.view.spectrogram_unavailable}</Notice>
                      )}
                    </div>
                  ))}
                  <div className="flex flex-wrap items-end gap-4">
                    <div className="w-44">
                      <NumberField label="Window length" unit="s" value={window} minimum={0} exclusiveMinimum maximum={60} onChange={(value) => value !== null && setWindow(value)} />
                    </div>
                    <p className="text-xs text-ink-3">{single ? "Colour covers 80 dB below the strongest value." : unit === null ? separate : "All spectrograms share one colour scale, 80 dB below the strongest value."} Short windows locate events in time, long windows separate frequencies.</p>
                  </div>
                </>
              )}
            </div>
          </Panel>
          {recording.is_processed && <ProcessingHistory recording={recording} />}
        </div>
        <div className="min-w-0 space-y-4">
          <Panel title="Segment for the laboratories">
            <div className="space-y-3">
              <SegmentPicker />
              <DownloadLink href={api.segmentUrl(recording.id, segment[0], segment[1])}>Export segment as CSV</DownloadLink>
              {recording.has_ground_truth && <p className="text-xs text-ink-3">The file also holds the clean signal and the noise, and imports again with them.</p>}
            </div>
          </Panel>
          <Compare sources={sources} extra={extra} setExtra={setExtra} />
          <RecordingDetails key={recording.id} recording={recording} />
        </div>
      </div>
    </>
  );
}
