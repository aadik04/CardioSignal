r"""Measured properties of a reference input, computed without any ground truth.

An adaptive canceller needs a reference that is related to the interference and free of the ECG.
Neither can be proved from two noisy signals. Two measurements reveal the common faults:

* **Relation.** If no frequency shows more coherence than chance allows, there is nothing that the
  filter could cancel. For ``K`` independent segments, unrelated signals exceed the coherence
  :math:`c` at one frequency with probability :math:`(1-c)^{K-1}`. The bound used here holds for
  all frequencies together.
* **Heartbeats.** The reference is averaged in step with the beats of the input. What remains is
  locked to the heartbeat. Random content leaves ``1/B`` of its power after ``B`` beats, which is
  subtracted.

The second test fails in one direction. In strong noise the beats of the input are not found, and
noise hides the ECG in the reference. A low share is then no evidence that the ECG is absent. On 29
MIT-BIH records with white noise added, a reference holding the whole ECG was recognised in 29 at an
SNR of 12 dB, 24 at 6 dB, 16 at 0 dB and none at -6 dB.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any

import numpy as np
from scipy import signal as sps

from ..core import FloatArray, is_constant
from ..evaluation.qrs import detect_qrs

#: Length of the segments from which the coherence is estimated.
COHERENCE_SEGMENT_S = 4.0
#: Probability that two unrelated signals are called related at any frequency.
FALSE_RELATION_PROBABILITY = 0.01
#: Heartbeats are looked for where the QRS complex has most of its power.
BEAT_BAND_HZ = (5.0, 25.0)
#: Below this share of its power inside that band, a reference cannot carry a relevant QRS.
SMALLEST_BAND_SHARE = 1e-3
MINIMUM_BEATS = 20
#: Heartbeat share above which a reference is reported to contain the ECG.
LARGEST_BEAT_SHARE = 0.2


@dataclass(frozen=True)
class ReferenceExamination:
    """What the two signals reveal about a reference. ``None`` means that it is not known."""

    #: Whether any frequency is more coherent than chance allows.
    related: bool | None
    largest_coherence: float | None
    largest_coherence_hz: float | None
    chance_coherence: float | None
    #: Share of the reference power from 5 to 25 Hz that repeats with the heartbeat.
    beat_share: float | None
    beats_used: int
    contains_heartbeat: bool | None
    findings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self) | {"findings": list(self.findings)}


def examine_reference(
    primary: FloatArray, reference: FloatArray, fs: float,
    largest_beat_share: float = LARGEST_BEAT_SHARE,
) -> ReferenceExamination:
    """Measure relation and heartbeat content of ``reference``. Neither array is modified."""
    if is_constant(reference) or is_constant(primary):
        which = "reference" if is_constant(reference) else "input"
        return ReferenceExamination(
            False, None, None, None, None, 0, None,
            (f"The {which} is constant, so the two cannot be related.",))
    findings: list[str] = []
    related, peak, peak_hz, chance = _relation(primary, reference, fs)
    if related is None:
        findings.append(
            "The relation between reference and input cannot be tested. That needs at least "
            f"{3 * COHERENCE_SEGMENT_S:g} s in which both signals vary at some frequency from "
            "0.5 Hz upwards.")
    elif related:
        findings.append(f"Related to the input: coherence {peak:.2f} at {peak_hz:.1f} Hz, where "
                        f"chance allows {chance:.2f}.")
    else:
        findings.append("No frequency shows more coherence with the input than chance allows "
                        f"({chance:.2f}). There may be nothing that the filter can cancel.")
    share, beats, reason = _beat_share(primary, reference, fs)
    contains: bool | None = None
    if share is None:
        findings.append(reason)
    else:
        contains = share > largest_beat_share
        text = (f"{100 * share:.0f} % of the reference power from {BEAT_BAND_HZ[0]:g} to "
                f"{BEAT_BAND_HZ[1]:g} Hz repeats with the {beats} detected beats")
        findings.append(text + (
            ". The reference seems to contain the ECG, which would be cancelled too. In strong "
            "noise, false detections can cause the same impression." if contains else
            f", which is below the limit of {100 * largest_beat_share:.0f} %. In strong noise, "
            "this does not prove that the ECG is absent."))
    return ReferenceExamination(related, peak, peak_hz, chance, share, beats, contains,
                                tuple(findings))


def _relation(
    x: FloatArray, u: FloatArray, fs: float
) -> tuple[bool | None, float | None, float | None, float | None]:
    size = round(COHERENCE_SEGMENT_S * fs)
    count = 1 + (x.size - size) // (size - size // 2) if x.size >= size else 0
    if count < 5:
        return None, None, None, None
    # Undefined where a signal has no power at all. Those frequencies are left out below.
    with np.errstate(divide="ignore", invalid="ignore"):
        f, cxy = sps.coherence(x, u, fs, window="hann", nperseg=size, noverlap=size // 2)
    # Half-overlapping Hann segments share 1/36 of their information.
    independent = count / (1 + (count - 1) / count / 18)
    # The first bins mostly show leakage from the slow drift that both signals may have.
    usable = (f >= 0.5) & np.isfinite(cxy)
    if not usable.any():
        return None, None, None, None
    chance = 1 - (FALSE_RELATION_PROBABILITY / usable.sum()) ** (1 / (independent - 1))
    best = int(np.argmax(np.where(usable, cxy, -1.0)))
    peak = float(cxy[best])
    return bool(peak > chance), peak, float(f[best]), float(chance)


def _beat_share(x: FloatArray, u: FloatArray, fs: float) -> tuple[float | None, int, str]:
    low, high = BEAT_BAND_HZ
    if high >= 0.45 * fs:
        return None, 0, "The sampling frequency is too low to look for heartbeats."
    before, after = round(0.1 * fs), round(0.15 * fs)
    if u.size <= 27:  # the padding of the filter below
        return None, 0, ("The segment is too short to test whether the reference contains the "
                         "ECG.")
    sos = sps.butter(2, (low, high), btype="bandpass", fs=fs, output="sos")
    band = sps.sosfiltfilt(sos, u)
    if float(np.var(band)) < SMALLEST_BAND_SHARE * float(np.var(u)):
        return 0.0, 0, ""
    beats = detect_qrs(x, fs)
    beats = beats[(beats >= before) & (beats + after < u.size)]
    if beats.size < MINIMUM_BEATS:
        return None, int(beats.size), (
            f"Only {beats.size} beats were detected in the input. At least {MINIMUM_BEATS} are "
            "needed to test whether the reference contains the ECG.")
    epochs = band[beats[:, np.newaxis] + np.arange(-before, after + 1)]
    total = float(np.mean(epochs**2))
    if total == 0 or not math.isfinite(total):
        return 0.0, int(beats.size), ""
    share = float(np.mean(np.mean(epochs, axis=0) ** 2)) / total
    chance = 1 / beats.size
    return max(0.0, (share - chance) / (1 - chance)), int(beats.size), ""
