import { Link } from "react-router-dom";
import { useWorkspace, type NoiseBlock } from "../hooks/useWorkspace";
import type { NoiseConfig } from "../types/api";
import { NumberField } from "./NumberField";
import { Checkbox } from "./ui";

/** One line that describes a noise condition. */
export function describeNoise(noise: NoiseConfig, names: Record<string, string>): string {
  const parts = noise.components.map((item) => names[item.type] ?? item.type).join(" + ");
  const level = noise.level_mode === "snr" ? `${noise.target_snr_db} dB SNR${noise.snr_definition === "qrs_amplitude" ? " (QRS amplitude)" : ""}` : "fixed amplitudes";
  return `${parts}, ${level}`;
}

const BLOCKED: Record<NoiseBlock, string> = {
  stored: "Not available, because noise was already added to this recording. Its clean signal is the reference.",
  paired: "Not available with a paired clean recording, because this recording already contains the noise.",
  processed: "Not available for the output of an algorithm, because it is not a clean signal. Choose the original recording.",
};

/** Noise condition of the laboratories, with the two settings that change most often. */
export function NoiseSummary() {
  const { noise, setNoise, noiseEnabled, setNoiseEnabled, seed, setSeed, noiseBlocked, catalogue } = useWorkspace();
  const blocked = noiseBlocked && BLOCKED[noiseBlocked];
  const names = Object.fromEntries((catalogue?.noise_models ?? []).map((item) => [item.id, item.name]));
  return (
    <div className="space-y-3">
      <Checkbox label="Add controlled noise" checked={noiseEnabled} disabled={blocked !== null} onChange={setNoiseEnabled} help={blocked ?? (noiseEnabled ? undefined : "The recording is processed as it is.")} />
      {noiseEnabled && (
        <>
          <p className="text-[13px] text-ink-2">
            {describeNoise(noise, names)}.{" "}
            <Link to="/noise" className="text-accent hover:underline">
              Edit components
            </Link>
          </p>
          <div className="grid grid-cols-2 gap-3">
            {noise.level_mode === "snr" && (
              <NumberField label="Target SNR" unit="dB" value={noise.target_snr_db} minimum={-60} maximum={120} onChange={(value) => value !== null && setNoise({ ...noise, target_snr_db: value })} />
            )}
            <NumberField label="Random seed" integer minimum={0} maximum={2 ** 32 - 1} value={seed} onChange={(value) => value !== null && setSeed(value)} />
          </div>
        </>
      )}
    </div>
  );
}
