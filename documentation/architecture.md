# Architecture

## Layers

```
frontend/            React and TypeScript. Displays results and builds requests.
      |  JSON over HTTP on this computer
backend/             FastAPI. Storage, validation, background execution, export.
      |  Python calls
research_engine/     NumPy, SciPy, PyWavelets, WFDB. All mathematics.
```

Dependencies point downwards only. The engine knows nothing about HTTP, files or databases, so it can be used from a notebook or script:

```python
from research_engine.core import ALGORITHMS
from research_engine import components  # registers the built-in algorithms and plugins

result = ALGORITHMS.get("butterworth").process(x, fs=360, params={"high_hz": 40})
result.output, result.warnings, result.diagnostics
```

The frontend contains no signal processing. It receives display data and exact metric values from the backend.

## Research engine

| Package | Responsibility |
|---|---|
| `core` | Signals, recordings, parameter specifications, algorithm interface, errors |
| `data` | Synthetic ECG, CSV and WFDB import, checks of imported signals, dataset facts |
| `preprocessing` | Missing samples, resampling |
| `noise_models` | Noise generators, mixing at a controlled SNR and its verification |
| `filtering`, `wavelets`, `adaptive` | Denoising algorithms |
| `quality_assessment` | Windowed quality indicators, combined score, screening |
| `quality_aware` | Segments, rules and the strategy that chooses the processing by quality |
| `evaluation` | Metrics, shape of the average beat, beat matching, spectra, statistics |
| `experiments` | Declarative designs, their review and execution, analysis of finished experiments, origin of errors, noisy and filtered recordings |
| `visualization` | Display decimation and publication figures |
| `plugins` | Your own algorithms and noise models |

### The algorithm contract

An algorithm declares its identifier, version, parameters and documentation, and implements one method. The base class validates the input, copies it, measures the time and rejects non-finite output. Every result states its **processing class**:

| Class | Meaning |
|---|---|
| `causal` | Uses present and past samples only. Could run in real time. |
| `offline_zero_phase` | Uses future samples to avoid phase distortion. |
| `offline_block` | Transforms the whole segment at once. |

A chain is as non-causal as its least causal step.

### Adding an algorithm

Copy `research_engine/plugins/_template.py`, remove the leading underscore and restart the backend. The API publishes the parameters, and the interface builds the form from them. No other file changes. The same holds for noise models. A plugin that cannot be imported stops the program, because a silently missing method would be worse.

### Filters

| Concern | Module in `filtering` |
|---|---|
| Design of each family | `iir.py`, `fir.py` |
| Parameter checks, application in both modes | `common.py` |
| Frequency response, phase, delay, measured edges | `response.py` |

Evaluation and metadata do not belong to the filters. They are in `evaluation` and `experiments`, so a new filter gets them without further work. A filter that declares itself `linear` also gets the split of its error by noise type. The declaration is checked: if the parts do not add up, the split is refused.

### Experiments

| Concern | Module in `experiments` |
|---|---|
| What a design consists of, and its digest | `config.py` |
| Complete settings, independent sources, review before the run | `design.py` |
| Execution, timing, beat detection on the reference | `runner.py` |
| Error by noise type | `attribution.py` |
| Grouping, statistics and comparison tables | `analysis.py` |

`analysis.py` works on the stored run documents, not on the database. The same analysis can therefore be made from an exported `results.json`.

## Backend

| Part | Responsibility |
|---|---|
| `api/` | Routes: recordings, analysis, designs, experiments, system |
| `schemas/` | Validation of requests, and of the answers about recordings, spectra, previews, designs and summaries |
| `services/` | Recordings, designs, experiments, stored signals, exports, project text, presentation |
| `database/` | SQLite with triggers that make results immutable |

Experiments run one at a time in a background thread. Expected failures, such as a cutoff above the Nyquist frequency of one recording, are stored with that run and the experiment continues. If the program stops during an experiment, the experiment is marked *interrupted* at the next start. The interactive API reference is at `http://localhost:8765/docs` while the backend runs. That page loads its viewer from a public content network; nothing else in CardioSignal contacts the internet.

### Storage

| Location | Content |
|---|---|
| `datasets/raw/` | Uploaded files, unchanged and read-only |
| `datasets/processed/` | Samples in physical units, as NPZ. For noisy recordings also the clean signal, the noise and its components |
| `datasets/metadata/` | Description, provenance and SHA-256 digests, as JSON |
| `experiments/cardiosignal.sqlite3` | Recordings, saved designs, experiments, runs, project text |
| `experiments/results/<id>/` | `design.json`, `results.csv` and `results.json`, written once |
| `experiments/results/<id>/signals/` | Input, reference, noise and output of every run, unless the design switches this off |
| `experiments/logs/` | Backend log |

Set the environment variable `CARDIOSIGNAL_HOME` to keep these folders somewhere else. Git ignores all of them, since recordings may be personal or may not be redistributed.

The signals of runs are stored in full precision. Runs with the same input share one input file. A stored signal is compared with its digest when it is read. Without stored signals, or for experiments from before version 0.5.0, they are recomputed from the configuration and compared with the digest in the same way. The interface says whether the result was exact. One experiment may store at most 2 GB before compression.

The database has a version. An older one is upgraded when the program starts. An upgrade only adds tables and never changes stored experiments or runs. A database from a newer program is refused.

### Security

The API has no login, so it accepts only local host names and rejects changes from other web origins. WFDB headers can name arbitrary files; such names are checked before anything is opened. Do not expose the port to a network.

## Frontend

React, TypeScript in strict mode, Vite, Tailwind CSS and Plotly. The catalogue of the backend drives all parameter forms, metric definitions and the *Reference* page, so the interface cannot drift from the engine. The workspace (recording, segment, noise, methods, evaluation conventions) is shared by all pages and kept in the browser.

Long signals are reduced for display to the minimum and maximum of each group of samples. Every plotted point is a real sample, peaks are never lost, and computations always use all samples.

## Decisions

| Decision | Reason |
|---|---|
| Library implementations wherever they exist | SciPy and PyWavelets are better tested than a rewrite would be |
| Adaptive filters written here | SciPy has none, and the recursions are short enough to verify against theory |
| Pydantic models inside the engine | One definition of a design for scripts, API and storage |
| A noisy recording carries its clean signal and noise | A noisy synthetic signal could otherwise pass for its own clean reference |
| The SNR is measured on the result, not taken from the gain | A check that uses the formula it checks would prove nothing |
| SQLite and files, no services | Everything runs on one computer and can be copied as a folder |
| One component for each filter family | The cutoff has another meaning in each, which one shared form would hide |
| Filtered recordings never serve as reference | The output of an algorithm is not the truth |
| No error split for nonlinear methods | It does not exist, and an estimate would look like a measurement |
| Saved designs can be changed, experiments cannot | A design is a plan, an experiment is a record |
| An experiment stores every setting, including defaults | A later change of a default cannot change a repetition |
| Statistics count independent sources, not files | Twelve NSTDB records are two recordings with different noise levels |
| Metrics never ranked automatically | They measure different things; see [Evaluation metrics](evaluation_metrics.md) |
