"""Facts about supported public datasets.

Nothing here downloads data. The values were read from the PhysioNet project pages on
2026-12-30; ``None`` marks facts those pages do not state.
"""

from __future__ import annotations

import re
from typing import Any

DATASETS: tuple[dict[str, Any], ...] = (
    {
        "id": "nstdb",
        "name": "MIT-BIH Noise Stress Test Database",
        "version": "1.0.0",
        "url": "https://physionet.org/content/nstdb/1.0.0/",
        "doi": "10.13026/C2HS3T",
        "licence": "Open Data Commons Attribution License v1.0",
        "access": "Open access",
        "size_mb": 67.6,
        "contents": "12 half-hour ECG records and 3 half-hour noise records",
        "records": ["118e24", "118e18", "118e12", "118e06", "118e00", "118e_6",
                    "119e24", "119e18", "119e12", "119e06", "119e00", "119e_6",
                    "bw", "em", "ma"],
        "citation": "Moody GB, Muldrow WE, Mark RG. A noise stress test for arrhythmia "
                    "detectors. Computers in Cardiology 1984; 11:381-384.",
        "notes": [
            "The ECG records are MIT-BIH Arrhythmia records 118 and 119 with electrode-motion "
            "noise from record em added. Only two source recordings are represented, so results "
            "cannot be generalised across people.",
            "Noise begins after the first 5 minutes and then alternates between 2-minute noisy "
            "and 2-minute clean intervals.",
            "The stated SNRs (24 to -6 dB) use the definition of the WFDB nst program, which is "
            "based on QRS amplitude and not on signal variance.",
            "bw, em and ma contain predominantly baseline wander, electrode-motion artifact and "
            "muscle artifact. They can be imported here and used as recorded noise sources.",
        ],
    },
    {
        "id": "mitdb",
        "name": "MIT-BIH Arrhythmia Database",
        "version": "1.0.0",
        "url": "https://physionet.org/content/mitdb/1.0.0/",
        "doi": "10.13026/C2F305",
        "licence": "Open Data Commons Attribution License v1.0",
        "access": "Open access",
        "size_mb": 104.3,
        "contents": "48 two-channel recordings of about 30 minutes from 47 subjects at 360 Hz",
        "records": None,
        "citation": "Moody GB, Mark RG. The impact of the MIT-BIH Arrhythmia Database. IEEE Eng "
                    "in Med and Biol 2001; 20(3):45-50.",
        "notes": [
            "The recordings are not noise-free. Using one as the clean reference penalises a "
            "filter for removing noise that was already present.",
            "Records 201 and 202 come from the same subject and must stay in the same partition.",
            "25 recordings were selected to include uncommon arrhythmias, so pooled results do "
            "not represent a general population.",
            "Lead configurations differ between records.",
        ],
    },
)


def original_record(dataset: str | None, record: str) -> str | None:
    """The original recording or person behind a record of a known database, or ``None``.

    The noisy records of NSTDB are made from two records of MITDB, and MITDB records 201 and 202
    come from one person. Counting such records as independent would be pseudo-replication.
    """
    if dataset == "nstdb":
        match = re.fullmatch(r"(118|119)e(?:\d\d|_6)", record)
        return f"mitdb {match[1]}" if match else None
    if dataset == "mitdb" and re.fullmatch(r"\d{3}", record):
        return "mitdb 201 and 202" if record in ("201", "202") else f"mitdb {record}"
    return None


def stated_noise_level(dataset: str | None, record: str) -> float | None:
    """SNR in dB that the name of a noisy NSTDB record states, by its QRS-amplitude definition."""
    match = re.fullmatch(r"(?:118|119)e(\d\d|_6)", record) if dataset == "nstdb" else None
    return float(match[1].replace("_", "-")) if match else None
