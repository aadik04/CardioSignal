"""Properties of an imported signal that are permitted but deserve attention.

Defects that make a recording unusable are refused by the loaders. The remarks here do not stop an
import. They are stored with the recording and shown with it.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

from ..core import FloatArray, count, is_constant

#: Below this rate less than 50 Hz of bandwidth remains, too little for the detail of a QRS complex.
LOW_SAMPLING_FREQUENCY_HZ = 100.0


def signal_warnings(signals: FloatArray, fs: float, names: Sequence[str]) -> tuple[str, ...]:
    """Remarks on the sampling frequency, missing samples and flat channels."""
    remarks: list[str] = []
    if fs < LOW_SAMPLING_FREQUENCY_HZ:
        remarks.append(
            f"The sampling frequency of {fs:g} Hz is unusually low for an ECG. Content above "
            f"{fs / 2:g} Hz is absent, or folded to lower frequencies if it was not filtered out "
            "before sampling. Check the value."
        )
    for name, x in zip(names, signals.T, strict=True):
        finite = x[np.isfinite(x)]
        missing = x.size - finite.size
        if missing:
            remarks.append(f"Channel {name}: {count(missing, 'sample')} of {x.size} "
                           f"({100 * missing / x.size:.2g} %) are missing.")
        if finite.size and is_constant(finite):
            remarks.append(f"Channel {name} is constant. It contains no signal.")
    return tuple(remarks)
