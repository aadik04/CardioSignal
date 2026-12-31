"""Import of WFDB records (PhysioNet format) through the ``wfdb`` package."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import numpy as np
import wfdb

from ..core import Annotations, DataImportError, Recording
from .validation import check_amplitudes, signal_warnings

_SAFE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]*$")


def is_safe_name(name: str) -> bool:
    """Whether ``name`` is a plain file name that cannot address another directory."""
    return bool(_SAFE_NAME.match(name)) and ".." not in name


def signal_specifications(header_path: Path) -> list[list[str]]:
    """Fields of every signal line of a header, after checking the header itself.

    A header can name any path. The names are checked before ``wfdb`` opens them, so a
    crafted header cannot make the application read files outside the record directory.
    """
    try:
        text = header_path.read_text(encoding="utf-8", errors="strict")
    except (OSError, UnicodeDecodeError) as error:
        raise DataImportError(f"The header {header_path.name} cannot be read as text.") from error
    lines = [line for line in text.splitlines() if line.strip() and not line.startswith("#")]
    if not lines:
        raise DataImportError(f"The header {header_path.name} is empty.")
    fields = lines[0].split()
    if "/" in fields[0]:
        raise DataImportError("Multi-segment WFDB records are not supported yet.")
    if len(fields) < 2 or not re.fullmatch(r"[0-9]+", fields[1]):
        raise DataImportError(f"The header {header_path.name} has an invalid record line.")
    n_signals = int(fields[1])
    if n_signals == 0:
        raise DataImportError("The record declares no signals.")
    if len(lines) < 1 + n_signals:
        raise DataImportError("The header declares more signals than it describes.")
    if len(fields) < 3:
        # WFDB defines a 250 Hz default here. Applying it would be a silent assumption.
        raise DataImportError(
            f"The header {header_path.name} does not state a sampling frequency."
        )
    specifications = [line.split() for line in lines[1 : 1 + n_signals]]
    for name, *_ in specifications:
        if not is_safe_name(name):
            raise DataImportError(f"The header refers to a disallowed file name: {name!r}.")
    return specifications


def record_files(directory: Path, record_name: str) -> list[Path]:
    """Header, signal files and annotations of a record that was read successfully.

    The signal files have the names that the header gives, which need not be that of the record.
    """
    names = {fields[0] for fields in signal_specifications(directory / f"{record_name}.hea")}
    names |= {path.name for path in directory.glob(f"{record_name}.*") if path.is_file()}
    return [directory / name for name in sorted(names)]


def _checksum_warnings(base: str, names: list[str]) -> list[str]:
    """Compare every channel with the checksum in its header line, where there is one.

    WFDB defines it as the sum of all stored sample values modulo 2^16. The ``wfdb`` package reads
    it but does not verify it.
    """
    record = wfdb.read_record(base, layout="uniform", kind="digital", signal_alignment="raw")
    remarks = []
    for index, channel in enumerate(record.metadata.channels):
        stated = channel.storage.checksum
        if stated is None:
            continue
        total = int(np.sum(np.asarray(record.signals.values[:, index], dtype=np.int64)))
        if (total - int(stated)) % 2**16:
            remarks.append(
                f"Channel {names[index]}: the samples do not match the checksum in the header. The "
                "signal file may be damaged, or the header was edited."
            )
    return remarks


def list_records(directory: Path) -> list[str]:
    """Names of the single-segment records found directly inside ``directory``."""
    if not directory.is_dir():
        raise DataImportError(f"{directory} is not a directory.")
    return sorted(path.stem for path in directory.glob("*.hea") if is_safe_name(path.name))


def load_wfdb(directory: Path, record_name: str, *, annotator: str | None = "atr") -> Recording:
    """Read ``record_name`` from ``directory`` in physical units.

    Invalid samples stay NaN. ``annotator`` is optional: a record without that file loads
    with no annotations rather than failing. What the header leaves out, and samples that do not
    match its checksums, are reported in ``Recording.warnings``.
    """
    if not is_safe_name(record_name):
        raise DataImportError(f"Invalid record name: {record_name!r}.")
    header_path = directory / f"{record_name}.hea"
    if not header_path.is_file():
        raise DataImportError(f"The header file {record_name}.hea is missing.")
    specifications = signal_specifications(header_path)
    for name in sorted({fields[0] for fields in specifications}):
        if not (directory / name).is_file():
            raise DataImportError(f"The signal file {name} named by the header is missing.")
        if (directory / name).stat().st_size == 0:
            raise DataImportError(f"The signal file {name} is empty.")
    base = str(directory / record_name)
    try:
        record = wfdb.read_record(base, layout="uniform", kind="physical")
    except Exception as error:  # wfdb raises many unrelated types on malformed input
        raise DataImportError(f"WFDB could not read {record_name}: {error}") from error
    info = record.metadata
    if any(channel.storage.samples_per_frame != 1 for channel in info.channels):
        raise DataImportError(
            f"{record_name} stores several samples per frame. Reading it on a common time base "
            "would average samples without notice, so multi-frequency records are not supported."
        )

    annotations: Annotations | None = None
    if annotator and (directory / f"{record_name}.{annotator}").is_file():
        try:
            ann = wfdb.read_annotations(base, annotator=annotator)
        except Exception as error:
            raise DataImportError(
                f"The annotation file {record_name}.{annotator} is malformed: {error}"
            ) from error
        annotations = Annotations(
            samples=np.asarray(ann.sample, dtype=np.int64),
            symbols=tuple(ann.symbol),
            source=f"{record_name}.{annotator}",
        )
    names, remarks = [], []
    for index, channel in enumerate(info.channels):
        name = channel.logical.name
        if not name:
            name = f"channel_{index + 1}"
            remarks.append(f"The header does not name channel {index + 1}.")
        names.append(str(name))
    # A header may leave the gain out. WFDB then converts with 200 units per mV, but the result is
    # not a calibrated voltage, so it must not be labelled as one.
    without_gain = [not channel.logical.adc_gain for channel in info.channels]
    uncalibrated = [name for name, missing in zip(names, without_gain, strict=True) if missing]
    provenance: dict[str, Any] = {
        "operation": "import_wfdb", "fs_source": "header", "annotator": annotator}
    if uncalibrated:
        provenance |= {"uncalibrated_channels": uncalibrated, "assumed_units_per_mv": 200}
        remarks.append(f"The header gives no gain for {', '.join(uncalibrated)}. The values are "
                       "proportional to the voltage, but their unit is unknown.")
    # The gain may come without a unit. The WFDB format then defines millivolts.
    assumed = [name for name, missing, fields in zip(names, without_gain, specifications,
                                                     strict=True)
               if not missing and "/" not in fields[2]]
    if assumed:
        # Usual, for instance in the whole MIT-BIH Arrhythmia Database, so it is not a warning.
        provenance |= {"units_by_format_default": assumed}
    try:
        remarks += _checksum_warnings(base, names)
    except Exception as error:
        raise DataImportError(f"WFDB could not read {record_name}: {error}") from error
    metadata = {
        "record_name": info.record_name,
        "comments": list(info.comments),
        "adc_gain": [channel.logical.adc_gain for channel in info.channels],
        "baseline": [channel.logical.baseline for channel in info.channels],
        "storage_format": [channel.storage.format for channel in info.channels],
        "base_time": str(info.base_time) if info.base_time else None,
        "base_date": str(info.base_date) if info.base_date else None,
    }
    signals = np.asarray(record.signals.values, dtype=np.float64)
    check_amplitudes(signals, f"Record {record_name}")
    return Recording(
        name=record_name,
        signals=signals,
        fs=float(info.fs),
        channel_names=tuple(names),
        units=tuple(str(channel.logical.units) if channel.logical.adc_gain else "unknown"
                    for channel in info.channels),
        origin="measured",
        source_format="wfdb",
        annotations=annotations,
        metadata=metadata,
        provenance=(provenance,),
        start_time_s=0.0,
        warnings=(*remarks, *signal_warnings(signals, float(info.fs), names)),
    )
