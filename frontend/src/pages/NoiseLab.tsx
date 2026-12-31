import { Dices, Save } from "lucide-react";
import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { SERIES } from "../charts/theme";
import { SpectrumChart } from "../charts/SpectralCharts";
import { decimationNote, WaveformChart, type WavePanel } from "../charts/WaveformChart";
import { ConditionSummary } from "../components/ConditionSummary";
import { LabLayout } from "../components/LabLayout";
import { NoRecording } from "../components/NoRecording";
import { NoiseEditor } from "../components/NoiseEditor";
import { NumberField } from "../components/NumberField";
import { isVisible } from "../components/ParameterForm";
import { SegmentPicker } from "../components/SegmentPicker";
import { SnrReport } from "../components/SnrReport";
import { SpectrogramGrid } from "../components/SpectrogramGrid";
import { Button, Checkbox, ErrorNotice, Loading, Notice, PageHeader, Panel, Tabs, TextField } from "../components/ui";
import { usePreview } from "../hooks/usePreview";
import { useAction } from "../hooks/useRequest";
import { useWorkspace, type NoiseBlock } from "../hooks/useWorkspace";
import { api } from "../services/api";
import type { ConditionView, NoiseDetails, Parameters, Recording, SpectrogramView } from "../types/api";
import { number, seconds } from "../utils/format";

const NONE: never[] = [];

type View = "waveforms" | "spectra" | "spectrograms";

/** A seed that is short enough to be read out and typed again. */
export function newSeed(previous: number): number {
  const next = 1 + Math.floor(Math.random() * 999_999);
  return next === previous ? next + 1 : next;
}

function NoiseResults({ condition, loading, range, onRange, view, onView }: {
  condition: ConditionView;
  loading: boolean;
  range: [number, number] | null;
  onRange: (range: [number, number] | null) => void;
  view: View;
  onView: (view: View) => void;
}) {
  const { catalogue } = useWorkspace();
  const [parts, setParts] = useState(true);
  // Leave out parameters without effect, such as the frequency of a sinusoid that was not chosen.
  const applicable = (item: NoiseDetails) => {
    const specs = catalogue?.noise_models.find((model) => model.id === item.type)?.parameters ?? [];
    return Object.entries(item.parameters).filter(([name]) => {
      const spec = specs.find((candidate) => candidate.name === name);
      return !spec || isVisible(spec, specs, item.parameters as Parameters);
    });
  };
  const several = (condition.noise?.components.length ?? 0) > 1;
  const panels = useMemo<WavePanel[]>(() => {
    const { noise, reference } = condition;
    const components = noise && noise.components.length > 1 && parts ? noise.components : [];
    return [
      ...(reference ? [{ label: "Clean reference", trace: reference, role: SERIES.reference }] : []),
      ...components.flatMap((item, index) => (item.waveform ? [{ label: `Noise ${index + 1}: ${item.name}`, trace: item.waveform, role: SERIES.noise }] : [])),
      ...(noise ? [{ label: components.length > 0 ? "Total noise" : "Noise", trace: noise.waveform, role: SERIES.noise }] : []),
      { label: noise ? "Clean plus noise" : "Signal", trace: condition.signal, role: SERIES.input },
    ];
  }, [condition, parts]);
  const lines = useMemo(() => {
    const { noise } = condition;
    return [
      ...(condition.reference_psd ? [{ label: "Clean reference", f: condition.reference_psd.f, values: condition.reference_psd.p, role: SERIES.reference }] : []),
      ...(noise ? [{ label: "Noise", f: noise.psd.f, values: noise.psd.p, role: SERIES.noise }] : []),
      { label: "Clean plus noise", f: condition.signal_psd.f, values: condition.signal_psd.p, role: SERIES.input },
    ];
  }, [condition]);
  const spectrograms = useMemo(
    () =>
      (
        [
          ["Clean reference", condition.reference_spectrogram],
          ["Noise", condition.noise_spectrogram],
          ["Clean plus noise", condition.signal_spectrogram],
        ] as [string, SpectrogramView | null | undefined][]
      ).flatMap(([label, item]) => (item ? [{ label, view: item }] : [])),
    [condition],
  );
  return (
    <>
      <Panel>
        <ConditionSummary condition={condition} />
      </Panel>
      {condition.noise && (
        <Panel title="Signal-to-noise ratio">
          <SnrReport condition={condition} />
        </Panel>
      )}
      <Panel
        title={
          <Tabs
            label="View"
            value={view}
            options={[
              { value: "waveforms", label: "Waveforms" },
              { value: "spectra", label: "Power spectral density" },
              { value: "spectrograms", label: "Spectrograms" },
            ]}
            onChange={onView}
          />
        }
        aside={view === "waveforms" && several ? <Checkbox label="Show each component" checked={parts} onChange={setParts} /> : null}
      >
        {view === "waveforms" && (
          <>
            <WaveformChart panels={panels} unit={condition.unit} segment={condition.segment_s} range={range} onRange={onRange} loading={loading} beats={condition.beats_s} panelHeight={panels.length > 4 ? 110 : 150} />
            <p className="mt-2 text-xs text-ink-3">All panels share one amplitude scale. {decimationNote(condition.signal) ?? "Every sample is shown."} Drag to zoom, double-click to return to the whole segment.</p>
          </>
        )}
        {view === "spectra" && (
          <>
            <SpectrumChart lines={lines} yTitle={condition.unit === "unknown" ? "PSD (1/Hz)" : `PSD (${condition.unit}\u00b2/Hz)`} maximumFrequency={condition.fs / 2} loading={loading} height={380} />
            <p className="mt-2 text-xs text-ink-3">Welch estimate over the whole segment, up to the Nyquist frequency of {condition.fs / 2} Hz.</p>
          </>
        )}
        {view === "spectrograms" && (spectrograms.length > 0 ? <SpectrogramGrid items={spectrograms} unit={condition.unit} loading={loading} /> : <Loading>Computing spectrograms</Loading>)}
      </Panel>
      {condition.noise && (
        <Panel title={condition.noise.stored ? "Stored noise" : "Generated components"} flush>
          <div className="overflow-x-auto">
            <table className="w-full text-[13px]">
              <thead>
                <tr className="border-b border-line text-left text-xs text-ink-2">
                  <th scope="col" className="py-2 pr-3 pl-4 font-medium">Component</th>
                  <th scope="col" className="px-3 py-2 font-medium">Interval in segment</th>
                  <th scope="col" className="px-3 py-2 text-right font-medium">RMS ({condition.unit})</th>
                  <th scope="col" className="px-3 py-2 text-right font-medium">Peak ({condition.unit})</th>
                  <th scope="col" className="py-2 pr-4 pl-3 font-medium">Parameters used</th>
                </tr>
              </thead>
              <tbody>
                {condition.noise.components.map((item, index) => (
                  <tr key={index} className="border-b border-line/60 last:border-b-0">
                    <td className="py-1.5 pr-3 pl-4">{item.name}</td>
                    <td className="px-3 py-1.5 whitespace-nowrap">{seconds(item.onset_s)} to {seconds(item.end_s)}</td>
                    <td className="num px-3 py-1.5 text-right">{number(item.rms_amplitude)}</td>
                    <td className="num px-3 py-1.5 text-right">{number(item.peak_amplitude)}</td>
                    <td className="num py-1.5 pr-4 pl-3 text-xs text-ink-2">
                      {applicable(item).map(([name, value]) => `${name}=${String(value)}`).join(", ")}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
      )}
    </>
  );
}

/** Keep the clean signal, the noise and their sum as a recording that every page can use. */
function SaveNoisy({ ready }: { ready: boolean }) {
  const { selection, noise, seed, refreshRecordings, selectRecording } = useWorkspace();
  const { busy, error, run } = useAction();
  const navigate = useNavigate();
  const [name, setName] = useState("");
  const key = JSON.stringify([selection, noise, seed]);
  const [saved, setSaved] = useState<{ key: string; recording: Recording } | null>(null);
  if (!selection) return null;
  const current = saved?.key === key ? saved.recording : null;
  return (
    <Panel title="Save noisy recording">
      <div className="space-y-3">
        <TextField label="Name (optional)" value={name} onChange={setName} />
        <Button
          busy={busy}
          disabled={!ready}
          onClick={() =>
            void run(async () => {
              const recording = await api.createNoisy({ selection, noise, seed, name: name.trim() || null });
              await refreshRecordings();
              setSaved({ key, recording });
            })
          }
        >
          <Save size={14} aria-hidden />
          Save to project
        </Button>
        <p className="text-xs text-ink-3">Stores the clean signal, the noise and the noisy signal separately, with the seed and all settings. The original recording is not changed.</p>
        <ErrorNotice error={error} />
        {current && (
          <Notice>
            <p className="mb-2">{current.already_existed ? `This noisy recording already exists as ${current.name}.` : `Saved as ${current.name}.`}</p>
            <Button
              onClick={() => {
                selectRecording(current);
                void navigate("/signals");
              }}
            >
              Open in Signal Explorer
            </Button>
          </Notice>
        )}
      </div>
    </Panel>
  );
}

const BLOCKED: Record<NoiseBlock, string> = {
  stored: "Noise was already added to this recording. It is shown here with its stored clean signal and noise. Choose the original recording to make another noisy version.",
  paired: "This recording already contains the noise that its paired clean recording lacks. Remove the pairing to add other noise.",
  processed: "This recording is the output of an algorithm. With added noise it would serve as the clean reference, which it is not. Choose the original recording.",
};

export function NoiseLab() {
  const { recording, selection, noise, setNoise, noiseBlocked: blocked, seed, setSeed } = useWorkspace();
  const preview = usePreview(NONE, blocked ? null : noise);
  const [view, setView] = useState<View>("waveforms");
  const unit = recording?.channels[selection?.channel ?? 0]?.unit;
  return (
    <>
      <PageHeader title="Noise Laboratory" lead="Add mathematically defined noise to a recording at a controlled level. The original signal is kept as the reference." />
      {!recording ? (
        <NoRecording />
      ) : (
        <LabLayout
          controls={
            <>
              <Panel title="Segment">
                <SegmentPicker />
              </Panel>
              {blocked ? (
                <Panel title="Noise condition">
                  <Notice>{BLOCKED[blocked]}</Notice>
                </Panel>
              ) : (
                <>
                  <Panel title="Noise condition">
                    <div className="space-y-4">
                      <TextField label="Label" value={noise.label} onChange={(label) => setNoise({ ...noise, label })} help="Identifies this condition in experiments." />
                      <div className="space-y-2">
                        <NumberField label="Random seed" integer minimum={0} maximum={2 ** 32 - 1} value={seed} onChange={(value) => value !== null && setSeed(value)} help="The same seed gives the same noise waveform at every level." />
                        <Button onClick={() => setSeed(newSeed(seed))}>
                          <Dices size={14} aria-hidden />
                          Regenerate with a new seed
                        </Button>
                      </div>
                      <NoiseEditor value={noise} onChange={setNoise} unit={unit === "unknown" ? undefined : unit} />
                    </div>
                  </Panel>
                  <SaveNoisy ready={preview.data !== null && preview.error === null && !preview.loading} />
                </>
              )}
            </>
          }
        >
          <ErrorNotice error={preview.error} />
          {preview.data ? (
            <NoiseResults
              condition={preview.data.condition}
              loading={preview.loading}
              range={preview.range}
              onRange={preview.setRange}
              view={view}
              onView={(next) => {
                setView(next);
                preview.setTab(next);
              }}
            />
          ) : (
            preview.loading && <Loading>Generating noise</Loading>
          )}
        </LabLayout>
      )}
    </>
  );
}
