# Reproducibility

The aim: every number in a paper can be traced to a stored configuration, computed again and compared bit by bit.

## What determines a result

An experiment is a full factorial design:

$$
\text{recordings}\times(\text{noise conditions}\times\text{seeds}+\text{clean condition})\times\text{methods}
$$

The configuration, the recordings and the software determine all results. Nothing depends on the time, the order of the runs or a global random state.

## What is stored

| For each experiment | For each run |
|---|---|
| Identifier `exp_…`, never reused | Recording, channel, segment |
| Complete configuration | Noise condition and seed |
| Digest of the configuration, without name and description | Method with resolved parameters and algorithm versions |
| Versions of Python, NumPy, SciPy, PyWavelets, WFDB and others | Metrics of input and output, reasons for missing values |
| Digest of the engine's source code, including plugins | Digests of the input and output signals |
| Times and status | Processing time, warnings, error message |

Stored runs and configurations cannot be changed or deleted through the program; the database rejects it. Corrections are made by running a new experiment.

## Repeating an experiment

*Repeat* in the *Experiment Center* runs the same configuration as a new experiment that refers to the original. *Results and Comparisons* then shows how many runs are bit-identical, the largest relative difference and any changes of the environment.

| Outcome | Interpretation |
|---|---|
| All runs identical | Reproduced |
| Tiny relative differences, about $10^{-12}$ | Usually another processor or library version. Rounding differs. |
| Larger differences | The algorithm, a library or the data changed. Look at the listed changes. |

Bit-identical results are to be expected on the same computer with the same versions. They are **not** guaranteed across processors or library versions.

Processing time is a measurement and varies. It is excluded from the comparison.

## Random seeds

A seed is a whole number from 0 to $2^{32}-1$. It goes into NumPy's `PCG64` generator through `SeedSequence`. There is no hidden global state, and nothing is seeded from the clock. *Regenerate with a new seed* in the *Noise Laboratory* only fills in another number, which is then stored like one you typed.

| Seed of | Determines |
|---|---|
| Synthetic ECG | The random part of the RR intervals |
| Noise condition | Every noise component, each through a stream of its own |

A saved noisy recording stores its seed and configuration. To check one, save the same condition again under the same name: the program answers that the recording already exists only if every sample is identical.

## Versions that changed numbers

| Version | Change | To get the earlier numbers |
|---|---|---|
| 0.2.0 | SNR by QRS amplitude uses normal beats only | Not possible |
| 0.3.0 | Electrode-motion events vary in duration (model 1.1.0) | Set *Duration spread* to 0: identical bit for bit |
| 0.3.0 | Synthetic ECG includes the T wave of the beat before the recording (generator 1.1.0). It affects the first 0.2 s, by up to 0.28 mV at 180 beats per minute and below 0.0001 mV at 70. | Not possible. Stored recordings keep their samples. |

Version 0.4.0 changed **no** existing number. The output of 148 configurations of all methods and all earlier metrics were compared with version 0.3.0 and are bit-identical. New are:

- separate components for Chebyshev I, Chebyshev II, elliptic and Bessel filters. The combined component `iir` stays, so that old experiments can be repeated.
- ten metrics: SNR improvement, RMSE at the ends and the shape of the average beat.
- noise provenance in exports, see below.

The other noise models of version 0.3.0 were compared with version 0.2.0 and give identical samples.

## Recreating the software

`requirements.txt` gives the permitted ranges, `requirements.lock.txt` the exact versions of the tested installation:

```
.venv/bin/pip install -r requirements.lock.txt
```

`frontend/package-lock.json` does the same for the interface, which has no influence on numerical results.

## Exports

| Format | Content |
|---|---|
| JSON | Everything: configuration, environment, recordings, metric definitions, runs |
| CSV | One row per run at full precision, for statistics software |
| NPZ | Signals of one run: input, output, reference, noise, each noise component, beats, sampling frequency |
| PDF, SVG, PNG | Figure of one run |

`results.json` and `results.csv` are also written to `experiments/results/<id>/` when an experiment ends.

Read the CSV with pandas:

```python
import pandas as pd

runs = pd.read_csv("results.csv")
completed = runs[runs.status == "completed"]
per_recording = completed.groupby(["noise_label", "method", "recording_id"]).output_qrs_rmse.mean()
```

The grouping by recording matters: seeds are not independent units. See [Evaluation metrics](evaluation_metrics.md).

### Noise provenance

| Column of the CSV | Content |
|---|---|
| `noise_types` | Types present in the run |
| `noise_components` | Type, model version, parameters, timing and strength of every component, as JSON |
| `noise_rms_<type>` | Level of the type in the input |
| `residue_rms_<type>` | What the method leaves of it. Empty for nonlinear methods |
| `distortion_rms` | Error on the noise-free signal. Empty for nonlinear methods |

Runs without added noise leave these columns empty. Experiments run before version 0.4.0 lack the levels, since stored results are never changed. Repeat the experiment to get them.

## Rules for changes

- Increase the `version` of an algorithm whenever its numbers change. The source digest detects forgotten increases but does not say what changed.
- Keep the project under version control, and note the commit with every reported experiment. CardioSignal records the source digest but not a Git commit.
- Back up `experiments/cardiosignal.sqlite3` together with `datasets/`. One is of little use without the other.

## Checklist for a manuscript

- [ ] Experiment identifiers and configuration digests listed
- [ ] JSON and CSV exports archived
- [ ] Repetition performed, result stated
- [ ] Dataset versions and DOIs cited
- [ ] Lock file and source code archived, including plugins
- [ ] Data split and excluded recordings documented
