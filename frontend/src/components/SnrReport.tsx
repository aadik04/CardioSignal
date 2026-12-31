import type { ConditionView } from "../types/api";
import { fixed, number } from "../utils/format";
import { Facts } from "./ui";

const DEFINITION = { power: "signal variance / noise variance", qrs_amplitude: "QRS amplitude, as in NSTDB" };
const SCOPE = { segment: "whole segment", active: "only where noise is present" };

/** Requested SNR next to the SNR that the engine measured on the finished signal. */
export function SnrReport({ condition }: { condition: ConditionView }) {
  const { noise } = condition;
  if (!noise) return null;
  const { check, achieved } = noise;
  const power = achieved.power_snr_db;
  if (!check)
    return (
      <Facts
        items={[
          ["Target SNR", noise.stored ? "See the recording's metadata" : "None, amplitudes were set"],
          ["Achieved SNR", power === null || power === undefined ? "Undefined, because the clean signal or the noise is constant" : <span className="num">{number(power)} dB</span>],
          ["Definition", `${DEFINITION.power}, ${SCOPE.segment}`],
        ]}
      />
    );
  return (
    <Facts
      items={[
        ["Target SNR", <span className="num">{check.target_db} dB</span>],
        ["Achieved SNR", <span className="num">{fixed(check.measured_db, 4)} dB</span>],
        ["Difference", <span className="num">{Math.abs(check.deviation_db) < 1e-6 ? "below 0.000001 dB" : `${number(check.deviation_db, 2)} dB`}</span>],
        ["Definition", `${DEFINITION[check.definition]}, ${SCOPE[check.scope]}`],
        ["Measured on", "Noisy signal minus clean signal"],
      ]}
    />
  );
}
