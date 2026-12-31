# CardioSignal

A local research environment for studying how signal processing affects the reliability of ECG recordings.

> **For research and education only.** CardioSignal is not a medical device and has not been clinically validated. It gives no diagnosis and no treatment advice. Do not use a processed ECG for clinical decisions.

**New here?** Install it, follow *First steps*, then read [Scientific assumptions](documentation/scientific_assumptions.md) and the [research readiness report](documentation/research_readiness.md). The report says which parts are verified and which are not ready for research.

## The problem

ECG recordings made outside ideal conditions contain baseline wander, mains interference, muscle noise and motion artifacts. Filters reduce this noise, but they can also change the waveform that matters: they flatten R peaks, shift the ST segment or add ringing. A cleaner-looking signal is not necessarily a more accurate one.

## The objective

CardioSignal measures this trade-off under controlled conditions. It adds noise of known type and level to a clean signal, applies competing methods and compares each result with the original. Experiments are stored completely and can be repeated bit by bit.

The working hypothesis is that adaptation guided by signal quality *may* improve the trade-off. The platform does not assume that adaptive methods win. It contains a first rule-based strategy and a comparison with its control: in changing noise, the two did not differ clearly in SNR improvement ([details](documentation/quality_aware_strategy.md#measured-results)). The hypothesis is neither confirmed nor refuted.

## Installation

Needed: Python 3.12 or later and Node.js 20.19 or later. Tested with Python 3.15 and Node 20.20 on macOS (Apple silicon).

Run these commands in the project folder. On Windows, replace `.venv/bin/` with `.venv\Scripts\`.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
npm --prefix frontend ci
npm --prefix frontend run build
```

For exactly the tested versions, install `requirements.lock.txt` instead.

## Running

```bash
.venv/bin/python -m uvicorn backend.app.main:app --port 8765
```

Open http://localhost:8765. Everything runs on this computer. Stop with Ctrl+C.

**For work on the interface**, leave the backend running and start the development server in a second terminal. It updates the page at http://localhost:5183 when a file changes:

```bash
npm --prefix frontend run dev
```

After editing Python files, restart the backend. After editing the interface, run the build again to update port 8765.

## First steps

1. *Signal Explorer*, *Add recording*: generate a synthetic ECG or import your own file.
2. *Noise Laboratory*: define noise and its SNR.
3. *Filtering Laboratory*: compare up to six methods, inspect their frequency response and save a filtered copy.
4. *Experiment Center*: run them on several recordings, noise levels and seeds. Save, load, copy and repeat designs.
5. *Results and Comparisons*: tables, charts, statistics, signals and exports, with filters.

[Getting started](documentation/getting_started.md) explains these steps in detail. [Example experiment](documentation/example_experiment.md) shows one complete experiment with its actual output, and [Example workflows](documentation/example_workflows.md) describes four typical tasks.

### Importing data

- **CSV**: one column per channel. The sampling frequency comes from a time column or from you. It is never guessed.
- **WFDB**: upload `.hea`, `.dat` and `.atr` files, or enter the path of a folder with a PhysioNet database.

Nothing is downloaded automatically. [Datasets](documentation/datasets.md) describes the MIT-BIH databases, their licences and limitations.

### Experiments from the command line

```bash
.venv/bin/python experiments/scripts/run_experiment.py experiments/configurations/synthetic_mixed_noise.json
```

| Example design | Data |
|---|---|
| `example_synthetic.json` | Synthetic, works immediately. The documented example |
| `example_mitdb.json` | The same design on ten recordings. Needs MITDB |
| `synthetic_mixed_noise.json` | Synthetic, works immediately |
| `adaptive_mains_cancellation.json` | Synthetic, works immediately |
| `adaptive_changing_noise.json` | Synthetic. LMS, NLMS and RLS with a simulated sensor |
| `quality_aware_synthetic.json` | Synthetic. Strategy, control, fixed, wavelet and adaptive methods |
| `quality_aware_mitdb.json` | The same comparison on 14 held-out recordings. Needs MITDB, about two minutes |
| `quality_aware_segments.json` | Segment length and overlap on 29 development recordings. Needs MITDB |
| `filter_baseline_wander.json`, `filter_powerline.json`, `filter_muscle_noise.json` | Synthetic. Suitable filters for one kind of noise |
| `filter_fir_iir.json`, `filter_causal_zero_phase.json` | Synthetic. Filter families and processing modes |
| `mitdb_noise_types.json` | Needs MITDB |
| `mitdb_electrode_motion.json` | Needs MITDB and NSTDB |
| `nstdb_paired.json` | Needs MITDB and NSTDB |

### If something does not work

| Problem | Remedy |
|---|---|
| *The backend cannot be reached* | Start the backend with the command above and leave its window open |
| The page is empty or old | Run `npm --prefix frontend run build` again and reload |
| Port 8765 is in use | Stop the other copy. The port is fixed, because changes are accepted from this address only |
| *Internal error* | A defect of the program. `experiments/logs/backend.log` has the details |
| A file is refused | The message says what is wrong. [signal_representation.md](documentation/signal_representation.md) lists the accepted formats |

Your data are in `datasets/` and `experiments/`. For a separate project, start the backend with the environment variable `CARDIOSIGNAL_HOME` set to another folder.

## Tests

```bash
.venv/bin/python -m pytest tests -n 4
```
```bash
.venv/bin/python -m pytest backend/tests -n 3
```
```bash
npm --prefix frontend test
```
```bash
.venv/bin/ruff check research_engine backend tests experiments
```

The tests compare the engine with analytical results and with independent calculations. Passing tests show that the software computes what the documentation says. They do **not** show that a method is suitable for a purpose, and they are not a scientific validation of the platform.

## Structure

```
frontend/          React, TypeScript, Vite, Tailwind CSS, Plotly
backend/           FastAPI, SQLite, storage, background execution
research_engine/   All algorithms: NumPy, SciPy, PyWavelets, WFDB
experiments/       Example designs, command-line runner, results, logs
datasets/          Imported recordings (ignored by Git)
documentation/     Technical documentation, also shown in the application
research/          Your questions, literature, methods, figures, manuscript
tests/             Tests of the research engine
```

The engine is independent of the interface and can be used from scripts and notebooks. New algorithms and noise models are single files in `research_engine/plugins/`; the interface adapts by itself.

## Documentation

| Topic | Page |
|---|---|
| First experiment, step by step | [getting_started.md](documentation/getting_started.md) |
| Four typical tasks | [example_workflows.md](documentation/example_workflows.md) |
| Scientific assumptions and their consequences | [scientific_assumptions.md](documentation/scientific_assumptions.md) |
| What is verified and what is not | [research_readiness.md](documentation/research_readiness.md) |
| Signal representation and file formats | [signal_representation.md](documentation/signal_representation.md) |
| Architecture and extension | [architecture.md](documentation/architecture.md) |
| Sampling, spectra, filters, SNR, synthetic ECG | [mathematical_foundations.md](documentation/mathematical_foundations.md) |
| Noise models | [noise_models.md](documentation/noise_models.md) |
| Fixed and wavelet filters | [algorithms.md](documentation/algorithms.md) |
| Adaptive filters | [adaptive_algorithms.md](documentation/adaptive_algorithms.md) |
| Signal quality | [signal_quality.md](documentation/signal_quality.md) |
| Quality-aware strategy and its results | [quality_aware_strategy.md](documentation/quality_aware_strategy.md) |
| Metrics and statistics | [evaluation_metrics.md](documentation/evaluation_metrics.md) |
| Designing a study | [evaluation_protocol.md](documentation/evaluation_protocol.md) |
| Example experiment with output | [example_experiment.md](documentation/example_experiment.md) |
| Datasets | [datasets.md](documentation/datasets.md) |
| Reproducibility | [reproducibility.md](documentation/reproducibility.md) |
| Next research steps | [research_roadmap.md](documentation/research_roadmap.md) |

## Status

| Area | State |
|---|---|
| CSV and WFDB import with checks, synthetic ECG with adjustable waves, visualisation | Implemented |
| Five noise models and recorded noise, verified SNR | Implemented |
| Noisy recordings stored with their clean signal and noise | Implemented |
| Butterworth, Chebyshev I and II, elliptic, Bessel, FIR, notch, wavelet filters, causal and offline | Implemented |
| Frequency response with phase, delay and measured edges | Implemented |
| Filtered recordings stored with their history | Implemented |
| Origin of the error by noise type, for linear methods | Implemented |
| LMS, NLMS, RLS with four kinds of reference, which are examined and recorded | Implemented |
| 30 metrics including the shape of the average beat, processing time | Implemented |
| Statistics by independent source, paired comparisons, three categories of evidence | Implemented |
| 19 signal-quality indicators, user-defined rules, transparent score, screening | Implemented |
| Designs that can be saved, reviewed and exchanged | Implemented |
| Experiments, stored signals, repetition, verification, export as a package | Implemented |
| Tables, bar charts, box plots, courses over SNR, comparison by noise type, filters | Implemented |
| Check with real recordings | Done with NSTDB and MITDB 1.0.0: import, pairing and stated SNRs. See [datasets.md](documentation/datasets.md) |
| Reproduction of a published result | **Not done.** It is stage 2 of the roadmap |
| Quality-aware strategy with explicit rules, a control and a log of decisions | Implemented as a first version. Its limits are engineering choices |
| Audit of the whole platform | Done with version 0.7.0, second search for defects with 0.7.1. See [research_readiness.md](documentation/research_readiness.md) |
| Machine learning | **Not included.** Requirements are in the roadmap |

## Known limitations

- The synthetic ECG has the same shape in every beat and no arrhythmias. Results on it are checks of a method, not evidence about patients.
- On real recordings with added noise, the noise already present counts as signal.
- Beat metrics judge denoiser and beat detector together. The detector's errors on the clean reference are shown for comparison. Only one detector is available.
- Wave shapes are measured on the average beat only. Waves are not delineated, so there are no clinical intervals.
- The quality-aware strategy often misses baseline drift and does not process electrode motion.
- The examination of a reference input misses the ECG in it when the noise is strong.
- For wavelet, adaptive and quality-aware methods, the remaining error cannot be split by noise type. Test each type alone.
- Multi-segment WFDB records, records with several sampling frequencies, EDF and DICOM cannot be imported.
- Experiments run one at a time in one process. A design is limited to 5000 runs and 2 GB of stored signals.
- Stored signals need space: about 150 MB for 1000 runs of 30 s. They can be switched off.
- The program recognises related recordings only for MIT-BIH, NSTDB, its own copies and identical data. State others yourself.
- The beat detector is weak on recordings with many ventricular beats: on MITDB record 208, F1 is 0.85 in segments of 30 s.
- Long recordings need memory: about 1.1 GB while importing a CSV file of 56 MB, and 2.3 GB for filtering one channel of 24 hours.
- The Holm correction does not cover several metrics.
- Bit-identical repetition can be expected on the same computer with the same versions, not across processors.
- The program has no login and is meant for one user on one computer. Do not expose its port to a network.

## Data protection

Recordings stay on this computer and are ignored by Git. Remove personal identifiers before importing; the program does not detect them. PhysioNet databases are subject to their own licences.
