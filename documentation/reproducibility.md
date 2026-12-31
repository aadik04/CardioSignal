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
| Complete configuration, with every default written out | Noise condition and seed, target and achieved SNR |
| Digest of the configuration, without name and description | Method with resolved parameters and algorithm versions |
| Versions of Python, NumPy, SciPy, PyWavelets, WFDB and others | Metrics of input and output, reasons for missing values |
| Digest of the engine's source code, including plugins | Digests of the input and output signals |
| Primary metric and category of evidence | Input, reference, noise and output signals, unless switched off |
| Times and status | Processing time, warnings, error message |

Stored runs and configurations cannot be changed or deleted through the program; the database rejects it. Corrections are made by running a new experiment.

## Designs

A design is the plan of an experiment. In the *Experiment Center* you can save it, load it, copy it, change it and write it to a file. *Use as new design* fills the form from a finished experiment. Changing a design never affects experiments that were made with it.

A design file names its recordings by content. In another project, synthetic recordings are generated again and checked against their digest. Measured recordings must be imported there first, because the file holds no samples. If a project holds the same samples more than once, for example with a corrected unit, the file also states units and number of beats to tell them apart.

Before an experiment starts, the *Experiment Center* reviews the design. A *problem* means that runs or the primary metric will fail. A *caution* limits what the results can show, for example too few independent recordings.

## Repeating an experiment

*Repeat* in the *Experiment Center* runs the same configuration as a new experiment that refers to the original. The list of experiments then shows how many runs are bit-identical, the largest relative difference and any changes of the environment.

| Outcome | Interpretation |
|---|---|
| All runs identical | Reproduced |
| Tiny relative differences, about $10^{-12}$ | Usually another processor or library version. Rounding differs. |
| Larger differences | The algorithm, a library or the data changed. Look at the listed changes. |

Bit-identical results are to be expected on the same computer with the same versions. They are **not** guaranteed across processors or library versions.

Processing time is a measurement and varies. It is excluded from the comparison.

Experiments store all settings. Those from before version 0.5.0 stored only the settings that were given, but each run lists the ones it used, and a repetition takes them from there. A changed default therefore does not affect a repetition. A changed algorithm does.

## Sources of nondeterminism

These were examined in the audit of version 0.7.0:

| Source | Effect |
|---|---|
| Processing time | A measurement. It differs in every run and is left out of comparisons. |
| Identifiers and time stamps | New for every recording and experiment. They do not enter a calculation, but identifiers of recordings enter the digest of the configuration. |
| Processor and versions of the libraries | Can change the last digits. The environment is stored, and *Repeat* lists what changed. |
| Number of threads, hash seed, process | No effect found. Eight methods with five noise types gave identical bits with one and with several threads, in separate processes, and in a second installation. |
| Order of runs, cancelled or interrupted experiments | No effect. Every run depends only on its own settings. |
| Repeated package export | The files inside are identical for the same version. |

Repetition on another type of processor has not been tried.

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
| 0.7.1 | Wavelet denoising with *hard* shrinkage and the rule *SURE* or *BayesShrink* sets a coefficient that equals the threshold to zero, as its formula says (algorithm 1.0.1). Before, one coefficient per level could stay, even where BayesShrink removes the whole level. | Not possible |
| 0.3.0 | Synthetic ECG includes the T wave of the beat before the recording (generator 1.1.0). It affects the first 0.2 s, by up to 0.28 mV at 180 beats per minute and below 0.0001 mV at 70. | Not possible. Stored recordings keep their samples. |

Version 0.4.0 changed **no** existing number. The output of 148 configurations of all methods and all earlier metrics were compared with version 0.3.0 and are bit-identical. New are:

- separate components for Chebyshev I, Chebyshev II, elliptic and Bessel filters. The combined component `iir` stays, so that old experiments can be repeated.
- ten metrics: SNR improvement, RMSE at the ends and the shape of the average beat.
- noise provenance in exports, see below.

Version 0.5.0 changed **no** signal and no metric of a run. An experiment of 390 runs made with version 0.4.0 was repeated, and all runs were bit-identical. Changed are:

| Change in 0.5.0 | Effect |
|---|---|
| Statistics count independent sources instead of files | Smaller $n$ if several files come from one recording, as in NSTDB |
| Pairs are formed run by run | Different mean differences if one of the two methods failed in some runs |
| Every method runs once before it is timed | The first processing time no longer contains one-time costs |

Version 0.6.0 changed **no** existing algorithm, noise model or metric. Experiments made with version 0.1.0 (405 runs) and 0.4.0 (15 runs) were repeated, and all runs were bit-identical. The printed tables of version 0.5.0 are reproduced. New are:

- the algorithm `quality_aware`, version 1.0.0, and six quality indicators.
- two metrics, the RMSE with and without added noise present. They exist only if the noise fills a part of the evaluation window.
- a longer record of every reference input: source, setup, assumptions and examination.
- `decisions.csv` in the package.

Version 0.7.0 changed **no** number of a completed run. Experiments made with versions 0.1.0 (405 runs) and 0.5.0 (684 runs) were repeated, and all runs were bit-identical. Some settings that used to run or crash are now refused with an explanation:

| Refused or reported since 0.7.0 | Before |
|---|---|
| FIR designs that amplify some frequencies more than 10 times are refused, above 1.1 times a warning is given. This concerns band-stop filters with a lower edge that the order cannot resolve. | Ran, with a warning about the transition width only |
| Cutoffs so close to 0 Hz that the pole rounds to an integrator are refused | Internal error |
| Beat metrics at 40 Hz sampling or less are unavailable, with the reason | Internal error |
| An adaptive filter whose estimate exceeds the input more than 10 times gives a warning | No warning below a factor of a million |
| Kurtosis and skewness of a window that varies only by rounding are unavailable | A meaningless number |

Version 0.7.1 corrected defects that a second, longer search found. Apart from the wavelet setting in the table above, it changed **no** number of a completed run: the 7,268 runs of all 16 example designs are bit-identical in versions 0.7.0 and 0.7.1, and so are the repetitions of 1,089 runs made with versions 0.1.0 and 0.5.0. Refused or reported since then:

| Refused or reported since 0.7.1 | Before |
|---|---|
| Recursive filters whose rounding errors exceed 0.1 % of the output are refused, above $10^{-6}$ a warning is given | Ran, with a wrong waveform in extreme cases |
| CSV files with an empty line between samples and no time column, or with an open quotation mark | Rows disappeared without notice |
| Names of experiments, methods and conditions that consist of blanks | Accepted |
| Unknown noise condition in a request for statistics | An empty result |
| Relation of an adaptive reference that cannot be tested, because a signal has no power | Reported as *not related* |

The digest of a configuration is unchanged for designs without a primary metric and a stated source, if they state the same settings. Since defaults are now written out, a new run of an old design usually has a new digest.

The digest of a configuration contains the identifiers of the recordings, which every project assigns itself. It can be compared **within one project** only. To compare experiments of two projects, use the design files and the digests of the input and output signals, which every row of the run table contains.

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
| CSV | One row per run at full precision, for statistics software. Also the statistics, the paired comparisons and the comparison table |
| NPZ | Signals of one run: input, output, reference, noise, each noise component, beats, sampling frequency |
| PDF, SVG, PNG | Figure of one run, and figures of the statistics |
| Design file | The complete design, for this or another project |
| Package | All of the above in one ZIP file, see below |

`design.json`, `results.json` and `results.csv` are also written to `experiments/results/<id>/` when an experiment ends.

### The package

It is meant to be understood without CardioSignal:

| File | Content |
|---|---|
| `README.md` | What was done, conventions, limits of the evidence |
| `design.json` | The design with all settings |
| `results.json` | Everything stored, with the reason for every missing value |
| `runs.csv`, `summary.csv`, `comparisons.csv` | Runs, statistics, paired comparisons |
| `decisions.csv` | Only with a quality-aware method: every segment with findings, steps, reasons and indicators |
| `columns.csv` | Meaning and unit of every column |
| `figures/` | Figures of the primary metric |
| `signals/` | Optional. Input and output of every run in full precision |

A package with signals contains the recordings, or parts of them. Check the licence of the data before you pass it on.

Read the CSV with pandas:

```python
import pandas as pd

runs = pd.read_csv("results.csv")
completed = runs[runs.status == "completed"]
per_source = completed.groupby(["noise_label", "method", "independent_source"]).output_qrs_rmse.mean()
```

The grouping by independent source matters: seeds, segments and noisy copies of one recording are not independent units. In exports from before version 0.5.0, use `recording_id`. See [Evaluation metrics](evaluation_metrics.md).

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
- [ ] Package archived
- [ ] Repetition performed, result stated
- [ ] Dataset versions and DOIs cited
- [ ] Lock file and source code archived, including plugins
- [ ] Data split and excluded recordings documented
