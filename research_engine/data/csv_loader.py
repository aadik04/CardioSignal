"""CSV import.

Two mistakes would silently corrupt every later result, so both are refused:

* guessing the sampling frequency, and
* guessing whether a time column holds seconds, milliseconds or sample numbers.
"""

from __future__ import annotations

import csv
import io
import json
import re
from dataclasses import dataclass
from typing import Any, Literal

import numpy as np
import pandas as pd

from ..core import (
    DataImportError,
    GroundTruth,
    Origin,
    Recording,
    SamplingError,
    check_sampling_frequency,
    count,
)
from .validation import check_amplitudes, signal_warnings

TimeUnit = Literal["s", "ms", "us"]
_TIME_SCALE: dict[str, float] = {"s": 1.0, "ms": 1e-3, "us": 1e-6}

#: Header names that state a time unit unambiguously.
_TIME_HEADER = re.compile(
    r"^(?:time|t|timestamp)[\s_\-]*[\(\[]?\s*(s|sec|secs|seconds?|ms|msec|milliseconds?|us|microseconds?)"
    r"\s*[\)\]]?$",
    re.IGNORECASE,
)
#: Header names that suggest time without saying which unit.
_TIME_HEADER_BARE = re.compile(r"^(?:time|t|timestamp|elapsed(?:[\s_]time)?)$", re.IGNORECASE)
_UNIT_IN_HEADER = re.compile(r"^(?P<name>.*?)[\s_]*[\(\[](?P<unit>[^\)\]]+)[\)\]]$")

#: Written by the export of synthetic recordings.
_SYNTHETIC_MARK = re.compile(r"^#\s*origin:\s*synthetic\s*$", re.MULTILINE)
#: Written by the export of noisy recordings: all noisy channels, then all clean ones, then noise.
GROUND_TRUTH_MARK = "# layout: noisy, clean, noise"
#: Written by the export of filtered recordings, followed by their history as JSON.
PROCESSING_MARK = "# processing: "
_ORIGIN_MARK = re.compile(r"^#\s*origin:", re.IGNORECASE)
_MAXIMUM_COMMENTS = 200
_MISSING = {"", "nan", "na", "n/a", "null", "none", "-"}


def _normalise_time_unit(text: str) -> TimeUnit:
    lowered = text.lower()
    if lowered.startswith(("ms", "milli")):
        return "ms"
    if lowered.startswith(("us", "micro")):
        return "us"
    return "s"


def _same_unit(a: str, b: str) -> bool:
    """Compare unit names without regard to case and to the two characters for micro."""
    first, second = (text.strip().replace("\u00b5", "u").replace("\u03bc", "u").casefold()
                     for text in (a, b))
    return first == second


def _is_number(cell: str) -> bool:
    try:
        float(cell)
    except ValueError:
        return False
    return True


@dataclass(frozen=True)
class SamplingEstimate:
    """Sampling frequency derived from a time axis, with its uncertainty."""

    fs: float
    #: Decimal resolution of the printed time stamps, in seconds.
    resolution_s: float
    #: Relative uncertainty of ``fs`` caused by that resolution.
    relative_uncertainty: float


def _timestamp_resolution(values: np.ndarray) -> float:
    """Coarsest power of ten of which every value is a multiple (down to 1e-9)."""
    for exponent in range(10):
        scaled = values * 10.0**exponent
        tolerance = 1e-9 * np.maximum(1.0, np.abs(scaled))
        if (np.abs(scaled - np.rint(scaled)) <= tolerance).all():
            return 10.0**-exponent
    return 0.0


def sampling_frequency_from_time(values: np.ndarray, scale: float = 1.0) -> SamplingEstimate:
    """Derive the sampling frequency from a uniformly sampled time axis.

    ``values`` are the time stamps as printed and ``scale`` converts them to seconds. The
    estimate uses the whole span, ``(N - 1) / (t[-1] - t[0])``, so rounding averages out.

    Rounding to a resolution ``q`` moves each stamp by at most ``q / 2``; the two end points
    that define the ideal grid add at most another ``q / 2``. A deviation from that grid above
    ``q`` plus 1 % of the interval is therefore real jitter, a gap or drift, and is rejected:
    every filter and spectrum in the engine assumes uniform sampling.
    """
    if not np.isfinite(values).all():
        raise SamplingError("The time column contains missing values.")
    time_s = values * scale
    steps = np.diff(time_s)
    if steps.size == 0:
        raise SamplingError("At least two time stamps are required.")
    if (steps <= 0).any():
        row = int(np.flatnonzero(steps <= 0)[0]) + 2
        raise SamplingError(f"The time column is not strictly increasing (data row {row}).")
    span = float(time_s[-1] - time_s[0])
    interval = span / steps.size
    resolution = _timestamp_resolution(values) * scale
    grid_error = float(np.max(np.abs(time_s - (time_s[0] + interval * np.arange(time_s.size)))))
    # The step test finds isolated gaps in recordings too long for one to shift the grid much.
    if grid_error > min(resolution + 0.01 * interval, 0.75 * interval) or (
        steps.max() > 1.6 * interval
    ):
        row = int(np.argmax(steps)) + 2
        raise SamplingError(
            f"The time column is not uniformly sampled: intervals range from {steps.min():.6g} s "
            f"to {steps.max():.6g} s (largest at data row {row}). Samples may be missing, or the "
            "time stamps are rounded too coarsely. Resample the data onto a uniform grid first."
        )
    return SamplingEstimate(1.0 / interval, resolution, resolution / span)


def _empty_line(text: str, rows: list[tuple[int, str]]) -> int | None:
    """Number of the first empty line between the data ``rows``, or ``None``."""
    lines = text.splitlines()
    return next((number for number in range(rows[0][0], rows[-1][0])
                 if not lines[number - 1].strip()), None)


def _decimal_comma_remark(header: bool, delimiter: str, frame: pd.DataFrame) -> list[str]:
    """``0,123`` without a header reads as two channels of whole numbers. Say so."""
    if header or delimiter != "," or frame.shape[1] != 2:
        return []
    whole = frame.apply(lambda column: column.str.strip().str.fullmatch(r"[+-]?\d+")).to_numpy()
    if not whole.all():
        return []
    return ["The file was read as two channels of whole numbers. If the comma is the decimal sign, "
            "this is wrong: use a point instead and import the file again."]


def _history(text: str) -> dict[str, Any]:
    """The processing history of an exported file. Damaged text still marks it as processed."""
    try:
        history = json.loads(text)
    except json.JSONDecodeError:
        history = None
    return history if isinstance(history, dict) else {"unreadable_history": text[:2000]}


def load_csv(
    content: bytes,
    *,
    name: str,
    fs: float | None = None,
    time_unit: TimeUnit | None = None,
    units: str | None = None,
    origin: Origin | None = None,
) -> Recording:
    """Parse CSV ``content`` into a :class:`Recording`.

    The first row may be a header. A column whose header identifies it as time is used to
    derive the sampling frequency; otherwise ``fs`` is mandatory. If both are available
    they must agree within 0.5 %. The first time stamp is kept as ``start_time_s``.

    Lines beginning with ``#`` are comments and are kept as metadata. Three have a meaning, and
    exports of this program carry them: ``# origin: synthetic`` (without it and without
    ``origin`` the recording counts as measured), :data:`GROUND_TRUTH_MARK`, and
    :data:`PROCESSING_MARK`, which keeps a filtered signal from passing as a clean one.
    """
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise DataImportError(
            "The file is not UTF-8 text. If it is a table, save it as CSV with the encoding "
            "UTF-8. Special characters such as µ are the usual cause.") from error
    if "\x00" in text:
        raise DataImportError("The file contains binary data, so it is not a CSV file.")
    if origin is None:
        origin = "synthetic" if _SYNTHETIC_MARK.search(text) else "measured"
    comments = [line.strip() for line in text.splitlines() if line.startswith("#")]
    numbered = [(number, line) for number, line in enumerate(text.splitlines(), start=1)
                if line.strip() and not line.startswith("#")]
    lines = [line for _, line in numbered]
    if not lines:
        raise DataImportError("The file has fewer than two data rows.")
    try:
        dialect: Any = csv.Sniffer().sniff("\n".join(lines[:20]), delimiters=",;\t")
        delimiter = dialect.delimiter
    except csv.Error:
        delimiter = ","
    first = [cell.strip() for cell in next(csv.reader([lines[0]], delimiter=delimiter))]
    has_header = any(not _is_number(cell) and cell.lower() not in _MISSING for cell in first)
    header = first if has_header else [f"channel_{i + 1}" for i in range(len(first))]
    body = lines[1:] if has_header else lines
    if len(body) < 2:
        raise DataImportError("The file has fewer than two data rows.")
    width = len(header)
    for offset, line in enumerate(body):
        found = len(next(csv.reader([line], delimiter=delimiter)))
        if found != width:
            raise DataImportError(
                f"Data row {offset + 1} has {count(found, 'column')} but {width} were expected."
            )
    try:
        frame = pd.read_csv(io.StringIO("\n".join(body)), header=None, sep=delimiter, dtype=str,
                            keep_default_na=False)
    except pd.errors.ParserError:
        frame = None
    if frame is None or frame.shape != (len(body), width):
        raise DataImportError(
            "The table cannot be read, because a quotation mark is not closed on its line. Remove "
            "the quotation marks from the data rows."
        )
    columns: list[np.ndarray] = []
    for index in range(width):
        cells = frame[index].str.strip()
        missing = cells.str.lower().isin(_MISSING)
        values = pd.to_numeric(cells.where(~missing), errors="coerce")
        invalid = values.isna() & ~missing
        if invalid.any():
            row = int(np.flatnonzero(invalid.to_numpy())[0])
            raise DataImportError(
                f"Column '{header[index]}', data row {row + 1}: {cells.iloc[row]!r} is not a "
                "number."
            )
        columns.append(values.to_numpy(dtype=np.float64))

    time_index: int | None = None
    if has_header:
        for index, label in enumerate(header):
            match = _TIME_HEADER.match(label)
            if match:
                stated = _normalise_time_unit(match.group(1))
                if time_unit is not None and time_unit != stated:
                    raise SamplingError(
                        f"The header '{label}' says the time unit is {stated}, but {time_unit} "
                        "was selected. Correct one of them."
                    )
                time_index, time_unit = index, stated
                break
            if _TIME_HEADER_BARE.match(label):
                if time_unit is None:
                    raise SamplingError(
                        f"The column '{label}' looks like time but its unit is not stated. "
                        "Select seconds, milliseconds or microseconds."
                    )
                time_index = index
                break

    provenance: dict[str, Any] = {"operation": "import_csv", "delimiter": delimiter}
    start_time_s: float | None = None
    if time_index is not None:
        assert time_unit is not None
        estimate = sampling_frequency_from_time(columns[time_index], _TIME_SCALE[time_unit])
        derived = estimate.fs
        start_time_s = float(columns[time_index][0]) * _TIME_SCALE[time_unit]
        if fs is not None:
            stated_fs = check_sampling_frequency(fs)
            if abs(stated_fs - derived) > (0.005 + estimate.relative_uncertainty) * derived:
                raise SamplingError(
                    f"The entered sampling frequency ({stated_fs:g} Hz) contradicts the time "
                    f"column ({derived:g} Hz). Correct one of them."
                )
            fs = stated_fs
        else:
            # A whole number inside the rounding uncertainty is preferred to its residue,
            # e.g. 360 instead of 359.997. Outside that uncertainty nothing is altered.
            nearest = float(round(derived))
            within = abs(derived - nearest) <= (estimate.relative_uncertainty + 1e-9) * derived
            fs = nearest if within and nearest > 0 else derived
        provenance |= {
            "fs_source": "time column",
            "time_unit": time_unit,
            "timestamp_resolution_s": estimate.resolution_s,
            "fs_from_time_stamps_hz": derived,
            "fs_relative_uncertainty": estimate.relative_uncertainty,
        }
    elif (empty := _empty_line(text, numbered[-len(body) :])) is not None:
        # With a time column the time stamps reveal a missing sample. Here nothing would.
        raise DataImportError(
            f"Line {empty} is empty. It may stand for a missing sample, and leaving it out would "
            "shift everything after it. Write NaN in that line, or delete it if nothing is missing."
        )
    elif fs is None:
        raise SamplingError(
            "The file has no recognised time column, so the sampling frequency must be entered."
        )
    else:
        provenance |= {"fs_source": "entered by user"}

    keep = [index for index in range(width) if index != time_index]
    if not keep:
        raise DataImportError("The file contains a time column but no signal column.")
    names: list[str] = []
    channel_units: list[str] = []
    for index in keep:
        match = _UNIT_IN_HEADER.match(header[index]) if has_header else None
        label = (match.group("name") if match else header[index]).strip()
        names.append(label or f"channel_{index}")
        stated_unit = match.group("unit").strip() if match else None
        if units and stated_unit and not _same_unit(units, stated_unit):
            raise DataImportError(
                f"The header '{header[index]}' gives the unit {stated_unit}, but {units} was "
                "entered. Correct one of them. CardioSignal does not convert amplitudes."
            )
        channel_units.append(units or stated_unit or "unknown")
        if not np.isfinite(columns[index]).any():
            raise DataImportError(f"Column '{header[index]}' contains no numbers.")
        if np.isinf(columns[index]).any():
            raise DataImportError(f"Column '{header[index]}' contains infinite values.")
        check_amplitudes(columns[index], f"Column '{header[index]}'")
    signals = np.column_stack([columns[index] for index in keep])
    truth: GroundTruth | None = None
    if GROUND_TRUTH_MARK in comments:
        if len(keep) % 3:
            raise DataImportError(
                "The file says that it holds noisy, clean and noise columns, but the number of "
                "signal columns is not a multiple of three."
            )
        size = len(keep) // 3
        truth = GroundTruth(signals[:, size : 2 * size], signals[:, 2 * size :])
        signals, names, channel_units = signals[:, :size], names[:size], channel_units[:size]
    kept = [line[1:].strip() for line in comments
            if line != GROUND_TRUTH_MARK and not _ORIGIN_MARK.match(line)
            and not line.startswith(PROCESSING_MARK)]
    metadata: dict[str, Any] = {}
    for line in comments:
        if line.startswith(PROCESSING_MARK):
            metadata["processing"] = _history(line.removeprefix(PROCESSING_MARK))
    if kept:
        metadata["comments"] = kept[:_MAXIMUM_COMMENTS]
        if len(kept) > _MAXIMUM_COMMENTS:
            metadata["comments_omitted"] = len(kept) - _MAXIMUM_COMMENTS
    fs = float(check_sampling_frequency(fs))
    return Recording(
        name=name,
        signals=signals,
        fs=fs,
        channel_names=tuple(names),
        units=tuple(channel_units),
        origin=origin,
        source_format="csv",
        metadata=metadata,
        provenance=(provenance,),
        ground_truth=truth,
        start_time_s=start_time_s,
        warnings=(*_decimal_comma_remark(has_header, delimiter, frame),
                  *signal_warnings(signals, fs, names)),
    )
