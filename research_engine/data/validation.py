"""Properties of an imported signal that are permitted but deserve attention.

Defects that make a recording unusable are refused by the loaders. The remarks here do not stop an
import. They are stored with the recording and shown with it.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

from ..core import DataImportError, FloatArray, count, is_constant

#: Below this rate less than 50 Hz of bandwidth remains, too little for the detail of a QRS complex.
LOW_SAMPLING_FREQUENCY_HZ = 100.0
#: ECG recorders sample far below this rate. A higher value is probably a mistake in the unit.
HIGH_SAMPLING_FREQUENCY_HZ = 20_000.0
#: No amplitude in any unit comes near this. Fourth powers of it still fit double precision.
LARGEST_AMPLITUDE = 1e15


def check_amplitudes(x: FloatArray, name: str) -> None:
    """Refuse values that no recorder produces and that would overflow in later calculations."""
    if x.size and float(np.nanmax(np.abs(x), initial=0.0)) > LARGEST_AMPLITUDE:
        raise DataImportError(
            f"{name} contains values above {LARGEST_AMPLITUDE:g}, which cannot be amplitudes. "
            "Check the file for damaged entries or codes for missing values."
        )


def _counts_up(x: FloatArray) -> bool:
    """Whether ``x`` rises in equal steps, as sample numbers and time stamps do."""
    if x.size < 10 or not np.isfinite(x).all() or not (np.diff(x) > 0).all():
        return False
    line = np.linspace(x[0], x[-1], x.size)
    # Printed time stamps are rounded, so they may leave the line by less than one step.
    return float(np.max(np.abs(x - line))) < (x[-1] - x[0]) / (x.size - 1)


def signal_warnings(signals: FloatArray, fs: float, names: Sequence[str]) -> tuple[str, ...]:
    """Remarks on the sampling frequency, missing samples and flat channels."""
    remarks: list[str] = []
    if fs < LOW_SAMPLING_FREQUENCY_HZ:
        remarks.append(
            f"The sampling frequency of {fs:g} Hz is unusually low for an ECG. Content above "
            f"{fs / 2:g} Hz is absent, or folded to lower frequencies if it was not filtered out "
            "before sampling. Check the value."
        )
    if fs > HIGH_SAMPLING_FREQUENCY_HZ:
        remarks.append(f"The sampling frequency of {fs:g} Hz is unusually high for an ECG. Check "
                       "the value and its unit.")
    repeated = [name for name in dict.fromkeys(names) if list(names).count(name) > 1]
    if repeated:
        remarks.append(f"Several channels have the same name ({', '.join(repeated)}). Only their "
                       "order tells them apart.")
    for name, x in zip(names, signals.T, strict=True):
        finite = x[np.isfinite(x)]
        missing = x.size - finite.size
        if missing:
            remarks.append(f"Channel {name}: {count(missing, 'sample')} of {x.size} "
                           f"({100 * missing / x.size:.2g} %) are missing.")
        if finite.size and is_constant(finite):
            remarks.append(f"Channel {name} is constant. It contains no signal.")
        elif _counts_up(x):
            remarks.append(f"Channel {name} rises in equal steps, like sample numbers or time "
                           "stamps. It is probably not a signal.")
    return tuple(remarks)
