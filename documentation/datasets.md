# Datasets

CardioSignal downloads nothing. You obtain a dataset yourself, accept its licence and give the program the path. The originals are read and never written to.

The facts below were read from the PhysioNet project pages on 30 December 2026. Check the pages for changes before publishing.

## MIT-BIH Noise Stress Test Database (NSTDB)

| | |
|---|---|
| Page | https://physionet.org/content/nstdb/1.0.0/ |
| Version, DOI | 1.0.0, 10.13026/C2HS3T |
| Licence | Open Data Commons Attribution License v1.0, open access |
| Size | 67.6 MB |
| Content | 12 half-hour ECG records, 3 half-hour noise records |
| Citation | Moody GB, Muldrow WE, Mark RG. A noise stress test for arrhythmia detectors. Computers in Cardiology 1984; 11:381-384 |

The noise records are `bw` (mostly baseline wander), `em` (electrode motion) and `ma` (muscle artifact). The ECG records are MIT-BIH records 118 and 119 with noise from `em` at 24, 18, 12, 6, 0 and −6 dB, named `118e24` to `119e_6`. Noise starts after 5 minutes and then alternates: 2 minutes noisy, 2 minutes clean.

**Limitations**

- Only two source recordings. Twelve records are not twelve people. For conclusions across people, add the noise records to other recordings instead.
- The stated SNRs use the QRS-amplitude definition. See [Mathematical foundations](mathematical_foundations.md).
- A stated SNR describes the whole record, not your segment. It was set from the first 300 normal beats and the first 5 minutes of `em`. In the first noisy interval (300 to 420 s) of channel MLII, the same definition gives 4 to 5 dB less than stated.
- The noise was recorded with electrodes placed so that the ECG is not visible, so it does not contain the interaction of movement and heartbeat.

## MIT-BIH Arrhythmia Database (MITDB)

| | |
|---|---|
| Page | https://physionet.org/content/mitdb/1.0.0/ |
| Version, DOI | 1.0.0, 10.13026/C2F305 |
| Licence | Open Data Commons Attribution License v1.0, open access |
| Size | 104.3 MB |
| Content | 48 two-channel recordings of about 30 minutes, 47 subjects, 360 Hz, 11 bit over 10 mV |
| Citation | Moody GB, Mark RG. The impact of the MIT-BIH Arrhythmia Database. IEEE Eng in Med and Biol 2001; 20(3):45-50 |

**Limitations**

- The recordings contain noise of their own. As a "clean" reference they penalise a method for removing it. Prefer quiet segments, and say how you chose them.
- Records 201 and 202 come from one person.
- 25 recordings were chosen to include uncommon arrhythmias. Averages do not describe a general population.
- Leads differ between records. Record the channel you use.

PhysioNet also asks users to cite the PhysioNet resource itself; the current wording is on each project page.

## Using a downloaded dataset

1. Download and unpack the database, for example to `~/data/nstdb`. Any place outside the project works.
2. In *Signal Explorer*, choose *Add recording*, then *WFDB folder*, and enter the path.
3. Select the records. State the database, so that it is stored with the recording.

Three example designs in `experiments/configurations/` use these databases:

```
.venv/bin/python experiments/scripts/run_experiment.py experiments/configurations/nstdb_paired.json --data ~/data
```

The others are `mitdb_electrode_motion.json` and `mitdb_noise_types.json`. The folder given with `--data` must contain `nstdb/` and `mitdb/`; the last design needs only the second.

To check your copy, compare it with the file `SHA256SUMS.txt` of the database, and run the tests that read the real files:

```
CARDIOSIGNAL_PHYSIONET=~/data .venv/bin/python -m pytest tests/test_physionet.py
```

### What was checked with the real files

On 30 December 2026, version 1.0.0 of both databases was downloaded. All checksums matched, and all 63 records could be read, with samples that match the checksums in their headers: 360 Hz, 650 000 samples, no missing values, 109 494 beats in MITDB. Both example designs ran without a failed run. These checks concern the software. They are not research results.

The files have properties that the project pages do not mention:

| Property | Consequence |
|---|---|
| The ECG records of NSTDB start 5.12 mV below their originals. The header states a baseline that the samples do not have. | Without effect in the default settings, which remove the mean. With the raw offset convention it dominates the error. |
| After each noisy interval, the record stays at the last level of the noise. The clean intervals of `118e_6` lie up to about 11 mV from the first one. | A segment that spans several intervals contains these steps, and they count as error. Choose a segment within one noisy interval. |
| The noise records `bw`, `em` and `ma` state no gain. | WFDB assumes 200 units per mV. CardioSignal shows their unit as unknown. As recorded noise they are scaled to the SNR you choose, so the unit does not matter. |
| Record 118 has no beats of type `N`, since its normal beats are marked `R` (right bundle branch block). | Select beats by the class "normal", not by the letter `N`. |
| In record 119, the marks of ventricular beats differ by about 30 to 90 ms between NSTDB and MITDB. | Use the annotations of one database throughout. The timing error of these beats depends on the choice. |

### The original as paired reference

NSTDB record `118e06` can be compared with MITDB record `118`. Both recordings must have the same sampling frequency and units, and sample *n* of one must belong to sample *n* of the other. CardioSignal cannot know whether two files belong together. That is your declaration, and it is stored as such. The interface compares the two in blocks of one second and shows the share that is equal apart from a constant level. In the first 5 minutes this must be 100 %, and in a whole NSTDB record about 56 %. If it is not, the pairing or the scaling is wrong, and the results are meaningless.

### Independent recordings

The twelve ECG records of NSTDB were made from **two** recordings, 118 and 119. In statistics they count as two, together with their originals. MITDB 201 and 202 come from one person and count as one. This works for records imported from a dataset folder or uploaded with the database named. Otherwise the *Experiment Center* warns.

## Other sources

Any single-segment WFDB record and any CSV file with uniform sampling can be imported. [Signals and file formats](signal_representation.md) describes what is read, checked and refused. Not supported: multi-segment records (such as those of MIMIC waveforms), records with several sampling frequencies, EDF and DICOM.

## What is stored

| Item | Where |
|---|---|
| Uploaded files, unchanged | `datasets/raw/<id>/`, read-only |
| Path and SHA-256 of files in a folder | metadata; the files stay in place |
| Samples in physical units; for noisy recordings also the clean signal and the noise | `datasets/processed/<id>.npz` |
| Units, channels, comments, source, digests | `datasets/metadata/<id>.json` |

Missing samples stay marked as missing. Changes to a stored recording are detected by its digest, and the recording is then refused. A recording used by an experiment cannot be deleted.

## Privacy and redistribution

- WFDB comments and CSV column names are stored as they are. Remove names and other identifiers first. CardioSignal does not detect them.
- `datasets/` is ignored by Git. Do not publish recordings unless the licence permits it. Publish the configuration and the dataset version instead.
