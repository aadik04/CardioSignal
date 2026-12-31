"""The initial quality-aware strategy: explicit rules choose the processing of every segment."""

from __future__ import annotations

import math
from itertools import pairwise
from typing import Any

import numpy as np

from ..adaptive.validity import LARGEST_BEAT_SHARE, examine_reference
from ..core import (
    ALGORITHMS,
    Algorithm,
    AlgorithmDoc,
    EngineError,
    FloatArray,
    InvalidParameterError,
    ParameterSpec,
    ProcessingResult,
)
from ..quality_assessment import measure_windows
from .rules import Condition, Rule, decide
from .segments import Segmentation, segment_signal

#: Below this length the spectral indicators are too coarse to be used.
MINIMUM_SEGMENT_S = 4.0
#: Wavelet details below this frequency are never changed, because the ECG dominates there.
WAVELET_LOWEST_HZ = 10.0

_SEGMENTS, _MAINS, _DRIFT, _BROADBAND, _REPORT, _REFERENCE = (
    "Segments", "Mains rule", "Drift rule", "Broadband rule", "Rules that only report or withhold",
    "Reference input")

Step = tuple[str, dict[str, Any]]


@ALGORITHMS.register
class QualityAwareStrategy(Algorithm):
    id = "quality_aware"
    name = "Quality-aware strategy"
    category = "Quality-aware"
    optional_reference = True
    parameters = (
        ParameterSpec(
            "decision", "Decision", "choice", "rules",
            "rules processes a segment only where the measured quality calls for it. always "
            "applies the same steps everywhere. Only the difference between the two is due to "
            "the quality awareness.", choices=("rules", "always")),
        ParameterSpec(
            "window_s", "Segment length", "float", 8.0,
            "Shortest length over which quality is judged. Longer segments give steadier "
            "indicators but follow changes more slowly.", "s", minimum=MINIMUM_SEGMENT_S,
            maximum=120.0, group=_SEGMENTS),
        ParameterSpec(
            "overlap_s", "Overlap", "float", 2.0,
            "Time over which neighbouring segments fade into each other. At most half of the "
            "segment length.", "s", minimum=0.1, maximum=30.0, group=_SEGMENTS),
        ParameterSpec(
            "mains_action", "If mains is found", "choice", "notch",
            "notch uses a fixed zero-phase notch filter. canceller uses RLS with a generated "
            "sinusoid as reference. report only states the finding.",
            choices=("notch", "canceller", "report"), group=_MAINS),
        ParameterSpec(
            "mains_hz", "Mains frequency", "float", 60.0, "Nominal mains frequency. It is never "
            "guessed.", "Hz", minimum=0.0, exclusive_minimum=True, group=_MAINS),
        ParameterSpec(
            "mains_excess_db", "Peak above surroundings", "float", 16.0,
            "The spectral density at the mains frequency must exceed that of its neighbourhood by "
            "more than this.", "dB", group=_MAINS),
        ParameterSpec(
            "mains_share", "Share of power", "float", 0.003,
            "The band around the mains frequency must hold more than this share of the power. "
            "Otherwise the line is real but negligible.", "", minimum=0.0, maximum=1.0,
            group=_MAINS),
        ParameterSpec(
            "notch_quality", "Notch quality", "float", 30.0,
            "Quality factor of the notch filter.", "", minimum=0.5, maximum=1000.0,
            visible_when={"mains_action": ("notch",)}, group=_MAINS),
        ParameterSpec(
            "drift_action", "If drift is found", "choice", "highpass",
            "highpass uses a zero-phase Butterworth high-pass of order 2 and keeps the usual level "
            "of the signal. report only states the finding.", choices=("highpass", "report"),
            group=_DRIFT),
        ParameterSpec(
            "drift_limit", "Relative drift", "float", 0.9,
            "The SD below 0.5 Hz must exceed this multiple of the SD of the rest.", "",
            minimum=0.0, group=_DRIFT),
        ParameterSpec(
            "highpass_hz", "High-pass cutoff", "float", 0.5, "Cutoff of the high-pass filter.",
            "Hz", minimum=0.0, exclusive_minimum=True,
            visible_when={"drift_action": ("highpass",)}, group=_DRIFT),
        ParameterSpec(
            "broadband_action", "If broadband noise is found", "choice", "lowpass",
            "lowpass uses a zero-phase Butterworth low-pass of order 4. wavelet shrinks the "
            "details of the segment above about 10 Hz, which removes more noise but lowers the R "
            "peak more. report only states the finding.",
            choices=("lowpass", "wavelet", "report"), group=_BROADBAND),
        ParameterSpec(
            "broadband_limit", "Share of power above 40 Hz", "float", 0.013,
            "The share of power above 40 Hz without mains must exceed this.", "", minimum=0.0,
            maximum=1.0, group=_BROADBAND),
        ParameterSpec(
            "lowpass_hz", "Low-pass cutoff", "float", 40.0, "Cutoff of the low-pass filter.",
            "Hz", minimum=0.0, exclusive_minimum=True,
            visible_when={"broadband_action": ("lowpass",)}, group=_BROADBAND),
        ParameterSpec(
            "step_limit", "Abrupt baseline change", "float", 1.4,
            "Above this, abrupt changes are reported. No step is taken, because no filter here "
            "separates them from the ECG.", "", minimum=0.0, group=_REPORT),
        ParameterSpec(
            "flat_limit", "Flat fraction", "float", 0.1,
            "Above this, the segment is left unprocessed: a missing signal cannot be restored.",
            "", minimum=0.0, maximum=1.0, group=_REPORT),
        ParameterSpec(
            "clipped_limit", "Clipped fraction", "float", 0.01,
            "Above this, the segment is left unprocessed: filtering would hide the saturation "
            "without undoing it.", "", minimum=0.0, maximum=1.0, group=_REPORT),
        ParameterSpec(
            "beat_share_limit", "Largest heartbeat share", "float", LARGEST_BEAT_SHARE,
            "A reference is refused if more of its power from 5 to 25 Hz repeats with the "
            "heartbeat.", "", minimum=0.0, maximum=1.0, group=_REFERENCE),
        ParameterSpec(
            "reference_length", "Filter length", "int", 16,
            "Weights of the NLMS canceller that uses the reference.", "taps", minimum=1,
            maximum=512, group=_REFERENCE),
        ParameterSpec(
            "reference_step", "Normalised step size", "float", 0.05,
            "Step size of that canceller.", "", minimum=0.0, exclusive_minimum=True, maximum=2.0,
            exclusive_maximum=True, group=_REFERENCE),
    )
    doc = AlgorithmDoc(
        principle="The signal is divided into overlapping segments. In each one, quality "
                  "indicators are compared with fixed limits, and only the steps whose limit is "
                  "exceeded are applied. Corrections fade in and out where the treatment changes. "
                  "Every decision is stored with its reason.",
        formula=r"y[n] = x[n] + \sum_{j:\,\text{rule holds}} h_j[n]\,(F(x)[n] - x[n]),\qquad "
                r"\sum_j h_j[n] = 1",
        inputs="Uniformly sampled signal of at least 4 s. Optionally a reference input, which is "
               "used only if it passes the examination. The clean signal is never an input.",
        assumptions=(
            "The indicators respond to the noise and not to the ECG. This was checked on "
            "development recordings only.",
            "The quality within one segment is roughly constant.",
            "The mains frequency is stated correctly.",
            "A supplied reference is free of the ECG. The examination finds clear violations, but "
            "misses them in strong noise.",
        ),
        limitations=(
            "The rules and limits are initial engineering choices, not optimal decisions. They "
            "were derived from MIT-BIH recordings and may not suit other leads or devices.",
            "A limit makes the decision abrupt: a segment slightly below it is not processed at "
            "all.",
            "Noise below the limits stays, and noise that no rule describes is not recognised.",
            "Electrode motion is reported but not removed, because it overlaps the ECG in "
            "frequency.",
            "Fading a large drift correction in or out adds a slow change of its own.",
            "A whole segment and its surroundings are needed for every decision, so this is an "
            "offline method.",
        ),
        implementation="Rules and segments are implemented here. All filters are the registered "
                       "algorithms of this program with zero-phase settings. Linear filters and "
                       "cancellers run over the whole signal and are then faded in; wavelet "
                       "shrinkage runs per segment, so that it follows the local noise level.",
    )

    # Steps

    def _steps(self, params: dict[str, Any], fs: float) -> dict[str, Step]:
        """The registered algorithm and its parameters behind each action."""
        level = max(1, math.floor(math.log2(fs / (2 * WAVELET_LOWEST_HZ))))
        available: dict[str, Step] = {
            "notch": ("notch", {"frequency_hz": params["mains_hz"],
                                "quality": params["notch_quality"], "mode": "zero_phase"}),
            "canceller": ("rls", {"length": 2, "forgetting": 0.9995}),
            "highpass": ("butterworth", {"band": "highpass", "low_hz": params["highpass_hz"],
                                         "order": 2, "mode": "zero_phase"}),
            "lowpass": ("butterworth", {"band": "lowpass", "high_hz": params["lowpass_hz"],
                                        "order": 4, "mode": "zero_phase"}),
            "wavelet": ("wavelet", {"wavelet": "sym8", "level": level, "threshold_rule": "sure",
                                    "shrinkage": "soft", "noise_estimate": "global"}),
        }
        chosen = (params["mains_action"], params["drift_action"], params["broadband_action"])
        return {name: available[name] for name in chosen if name != "report"}

    def check(self, params: dict[str, Any], fs: float) -> None:
        if 2 * params["overlap_s"] > params["window_s"]:
            raise InvalidParameterError(
                f"The overlap of {params['overlap_s']:g} s exceeds half of the segment length "
                f"({params['window_s']:g} s).")
        for action, (algorithm_id, settings) in self._steps(params, fs).items():
            algorithm = ALGORITHMS.get(algorithm_id)
            try:
                algorithm.check(algorithm.resolve(settings), fs)
            except EngineError as error:
                raise type(error)(f"Step '{action}' of the strategy: {error}") from None
        if params["mains_action"] == "canceller" and params["mains_hz"] >= fs / 2:
            raise InvalidParameterError(
                f"The mains frequency must be below the Nyquist frequency ({fs / 2:g} Hz).")

    def rules(self, params: dict[str, Any]) -> tuple[Rule, ...]:
        """The rules in the order in which they are applied."""
        def action(name: str) -> str | None:
            return None if params[name] == "report" else params[name]

        mains = f"{params['mains_hz']:g} Hz"
        consequences = {
            "notch": f"notch filter at {mains}, quality {params['notch_quality']:g}, zero-phase",
            "canceller": f"RLS canceller with a generated sinusoid at {mains}",
            "highpass": f"high-pass at {params['highpass_hz']:g} Hz, zero-phase",
            "lowpass": f"low-pass at {params['lowpass_hz']:g} Hz, zero-phase",
            "wavelet": "wavelet shrinkage with the noise level of this segment",
        }
        return (
            Rule("flat", "Signal is missing", (Condition("flat_fraction", params["flat_limit"]),),
                 None, "withheld. No processing can restore it; exclude the segment.", "withhold"),
            Rule("clipped", "Signal is saturated",
                 (Condition("clipped_fraction", params["clipped_limit"]),), None,
                 "withheld. Filtering would only hide the saturation; exclude the segment.",
                 "withhold"),
            Rule("mains", "Narrow line at the mains frequency",
                 (Condition("mains_excess_db", params["mains_excess_db"]),
                  Condition("mains_ratio", params["mains_share"])), action("mains_action"),
                 consequences.get(params["mains_action"],
                                  "reported only. A notch filter or a canceller is suitable.")),
            Rule("drift", "Substantial baseline drift",
                 (Condition("baseline_ratio", params["drift_limit"]),), action("drift_action"),
                 consequences.get(params["drift_action"],
                                  "reported only. A high-pass filter is suitable.")),
            Rule("broadband", "Broadband noise",
                 (Condition("broadband_ratio", params["broadband_limit"]),),
                 action("broadband_action"),
                 consequences.get(params["broadband_action"], "reported only. A low-pass filter "
                                  "or wavelet shrinkage is suitable, at some cost to the QRS "
                                  "complex.")),
            Rule("step", "Abrupt baseline change", (Condition("step_ratio", params["step_limit"]),),
                 None, "reported only. No filter here separates electrode motion from the ECG; a "
                 "reference sensor would be needed."),
        )

    # Processing

    def _apply(self, x, fs, params, reference):
        if x.size < round(MINIMUM_SEGMENT_S * fs):
            raise InvalidParameterError(
                f"The signal lasts {x.size / fs:.3g} s. Quality cannot be judged in less than "
                f"{MINIMUM_SEGMENT_S:g} s.")
        warnings: list[str] = []
        settling = [0]
        signal, reference_record = self._use_reference(x, reference, fs, params, warnings,
                                                       settling)
        length, overlap = round(params["window_s"] * fs), round(params["overlap_s"] * fs)
        segments = segment_signal(x.size, length, min(overlap, length // 2))
        if x.size < length:
            warnings.append(f"The signal is shorter than one segment of {params['window_s']:g} s "
                            "and was judged as a whole.")
        rules = self.rules(params)
        before = measure_windows(signal, fs, segments.bounds, params["mains_hz"])
        decisions = [decide(window.features, rules) for window in before]
        steps = self._steps(params, fs)
        always = params["decision"] == "always"
        applied = [tuple(steps) if always else item.actions for item in decisions]

        current = signal
        for action, step in steps.items():
            active = [action in item for item in applied]
            if any(active):
                current = self._run_step(action, step, current, fs, params, segments, active,
                                         warnings, settling)
        used = {item.feature for rule in rules for item in rule.conditions}
        after = measure_windows(current, fs, segments.bounds, params["mains_hz"])
        records = []
        for index, (start, stop) in enumerate(segments.bounds):
            change = current[start:stop] - x[start:stop]
            records.append({
                "start_s": start / fs, "end_s": stop / fs,
                "findings": list(decisions[index].findings),
                "undecided": list(decisions[index].undecided),
                "actions": list(applied[index]),
                "reasons": (["The same steps are applied everywhere, whatever the rules say."]
                            if always else []) + list(decisions[index].reasons),
                "before": {k: v for k, v in before[index].features.items() if k in used},
                "after": {k: v for k, v in after[index].features.items() if k in used},
                "change_rms": float(np.sqrt(np.mean(change**2))),
            })
        changes = sum(a != b for a, b in pairwise(applied))
        return ProcessingResult(
            current, "offline_block",
            diagnostics={
                "segments": len(records),
                "segment_length_s": (segments.bounds[0][1] - segments.bounds[0][0]) / fs,
                "segments_processed": sum(bool(item) for item in applied),
                "changes_of_treatment": changes,
                "decisions": {
                    "mode": params["decision"], "overlap_s": segments.overlap / fs,
                    "rules": [rule.to_dict() for rule in rules],
                    "segments": records, "reference": reference_record,
                },
            },
            warnings=warnings, delay_samples=0.0,
            transient_samples=min(x.size, max(settling)),
        )

    def _use_reference(self, x, reference, fs, params, warnings, settling):
        """Cancel with the supplied reference if it stands up to examination."""
        if reference is None:
            return x, {"used": False, "examination": None,
                       "reason": "No reference input was supplied, so adaptive cancellation of "
                                 "arbitrary noise is not possible. Only mains interference can be "
                                 "cancelled with a generated reference."}
        examined = examine_reference(x, reference, fs, params["beat_share_limit"])
        record = {"used": False, "examination": examined.to_dict(), "reason": ""}
        if not examined.related:
            record["reason"] = ("Not used, because no relation to the input could be shown. "
                                + examined.findings[0])
        elif examined.contains_heartbeat is not False:
            record["reason"] = ("Not used, because it is not shown to be free of the ECG. "
                                + examined.findings[-1])
        else:
            result = ALGORITHMS.get("nlms").process(
                x, fs, {"length": params["reference_length"],
                        "step_size": params["reference_step"]}, reference)
            settling.append(result.transient_samples)
            record |= {"used": True, "reason": "Used with an NLMS canceller over the whole signal, "
                       "before the rules are applied. It is related to the input, and no relevant "
                       "heartbeat was found in it."}
            return result.output, record
        warnings.append(f"The reference input was {record['reason'][0].lower()}"
                        f"{record['reason'][1:]}")
        return x, record

    def _run_step(
        self, action: str, step: Step, x: FloatArray, fs: float, params: dict[str, Any],
        segments: Segmentation, active: list[bool], warnings: list[str], settling: list[int],
    ) -> FloatArray:
        algorithm, settings = ALGORITHMS.get(step[0]), step[1]

        def run(part: FloatArray, reference: FloatArray | None = None) -> ProcessingResult:
            result = algorithm.process(part, fs, settings, reference)
            for text in result.warnings:
                if text not in warnings:
                    warnings.append(text)
            settling.append(result.transient_samples)
            return result

        if action != "wavelet":
            # A linear filter gives the same result for a segment and for the whole, apart from
            # boundary effects. The canceller must not lose what it has learned.
            sinusoid = None
            if action == "canceller":
                sinusoid = np.sin(2 * np.pi * params["mains_hz"] * np.arange(x.size) / fs)
            processed = run(x, sinusoid).output
            if action == "highpass":
                # The filter also removes the constant offset of the recording. Next to segments
                # that keep it, this would be a jump, so the usual level is restored.
                processed = processed + float(np.median(x - processed))
            return segments.join(x, active, lambda j: processed[slice(*segments.bounds[j])])

        def shrink(index: int) -> FloatArray:
            # Neighbouring samples keep the boundary effects of the transform out of the segment.
            start, stop = segments.bounds[index]
            margin = 16 * 2 ** settings["level"]
            low, high = max(0, start - margin), min(x.size, stop + margin)
            return run(x[low:high]).output[start - low : stop - low]

        return segments.join(x, active, shrink)
