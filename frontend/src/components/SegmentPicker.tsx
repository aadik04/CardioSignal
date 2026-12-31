import { useWorkspace } from "../hooks/useWorkspace";
import { seconds } from "../utils/format";
import { NumberField } from "./NumberField";
import { Select } from "./ui";

/** Channel and time interval of the active recording, shared by every laboratory. */
export function SegmentPicker() {
  const { recording, recordings, selection, setSelection } = useWorkspace();
  if (!recording || !selection) return null;
  const end = selection.end_s ?? recording.duration_s;
  const channel = recording.channels[selection.channel];
  const partners = recordings.filter((item) => item.id !== recording.id && !item.has_ground_truth && !item.is_processed && item.fs === recording.fs && item.n_samples === recording.n_samples);
  const missingPartner = Boolean(selection.paired_reference_id) && !partners.some((item) => item.id === selection.paired_reference_id);
  return (
    <div className="space-y-3">
      <Select
        label="Channel"
        value={String(selection.channel)}
        options={recording.channels.map((channel) => ({
          value: String(channel.index),
          label: `${channel.name}${channel.unit === "unknown" ? "" : ` (${channel.unit})`}`,
        }))}
        onChange={(value) => setSelection({ channel: Number(value) })}
      />
      <div className="grid grid-cols-2 gap-3">
        <NumberField label="Start" unit="s" value={selection.start_s} minimum={0} maximum={end} exclusiveMaximum onChange={(value) => value !== null && setSelection({ start_s: value })} />
        <NumberField label="End" unit="s" value={end} minimum={selection.start_s} exclusiveMinimum maximum={recording.duration_s} onChange={(value) => value !== null && setSelection({ end_s: value })} />
      </div>
      <p className="text-xs text-ink-3">
        {seconds(end - selection.start_s)} of {seconds(recording.duration_s)} selected, at {recording.fs} Hz
      </p>
      {channel !== undefined && channel.missing_samples > 0 && (
        <Select
          label="Missing samples"
          value={selection.missing_policy ?? "reject"}
          options={[
            { value: "reject", label: "Refuse segments with gaps" },
            { value: "interpolate", label: "Interpolate linearly" },
          ]}
          onChange={(missing_policy) => setSelection({ missing_policy })}
          help={`This channel has ${channel.missing_samples.toLocaleString()} missing samples in ${channel.gaps} ${channel.gaps === 1 ? "gap" : "gaps"}. Gaps longer than 50 ms are never filled, and filled values are not measurements.`}
        />
      )}
      {recording.origin === "measured" && !recording.has_ground_truth && !recording.is_processed && (partners.length > 0 || missingPartner) && (
        <Select
          label="Paired clean recording"
          value={selection.paired_reference_id ?? ""}
          options={[{ value: "", label: "None" }, ...(missingPartner ? [{ value: selection.paired_reference_id!, label: "Recording no longer available" }] : []), ...partners.map((item) => ({ value: item.id, label: item.name }))]}
          onChange={(id) => setSelection({ paired_reference_id: id || null })}
          help="Only if the other recording is the same signal before noise was added, sample for sample, such as 118 for 118e06."
        />
      )}
    </div>
  );
}
