# CLAUDE.md

Instructions for working in the CardioSignal repository. They describe version **0.7.1** (Phases 1 to 6 complete). If this file and the code disagree, the code is right: say so and correct this file.

## 1. Purpose

CardioSignal is a local research environment that measures how signal processing affects the reliability of ECG recordings. It adds noise of known type and level to a clean signal, applies competing methods, and compares each result with the original. Everything that determines a number is stored, so experiments can be repeated and compared bit by bit.

It is an engineering research platform for students and researchers. It is **not** a medical device, has not been clinically validated, and gives no diagnosis or treatment advice. It is also not a healthcare dashboard, a heart-rate app or an AI wrapper.

**The central problem:** filters reduce noise but can also distort the waveform that matters. A visually cleaner ECG is not necessarily a more accurate one. Never equate a smoother waveform with successful denoising.

## 2. Research direction

Long-term direction given by the user: develop and evaluate an **interpretable**, signal-quality-aware ECG denoising framework that adapts its processing strategy to changing noise conditions, and compare its trade-off between noise reduction and waveform preservation with conventional filtering. This is a proposed direction, not an established contribution. Do not assume that it is novel or superior. The platform must be able to show that the hypothesis is wrong.

Working hypothesis, **neither confirmed nor refuted**:

> A signal-quality-aware adaptive ECG denoising framework may improve the trade-off between noise reduction and preservation of important ECG waveform characteristics under varying noise conditions.

- Do not assume that adaptive methods win. The experiments must be able to refute the hypothesis.
- The question and hypothesis are editable in the application (*Overview*, with history). Do not hard-code conclusions about them.
- The built-in `quality_aware` strategy is a **first, rule-based version**: initial engineering rules, not optimal decisions and not the contribution of a paper. Do not extend it into a new method unless the user asks for it.
- Its limits were chosen on the 29 development records in `experiments/mitdb_split.json`. The 14 evaluation records there have been used once. Never tune on them, and say so when they are used again.
- Always compare it with its control (`decision: always`). Report where it loses: [quality_aware_strategy.md](documentation/quality_aware_strategy.md).
- There are no publishable findings yet, and no published result has been reproduced. Output of the example designs is a demonstration of the platform.
- No machine learning is included, and PyTorch is not a dependency. Requirements for introducing it are in [research_roadmap.md](documentation/research_roadmap.md).

## 3. Scientific integrity

These rules take precedence over convenience, speed and appearance.

### Ground truth

- Reconstruction error (SNR, RMSE, PRD, wave shape and so on) exists only with a legitimate clean reference. The kinds are `synthetic_clean`, `original_before_added_noise`, `paired_recording` and `none`. With `none`, return no value and give the reason.
- The output of an algorithm is never ground truth. Processed recordings (`Recording.is_processed`) cannot serve as a reference, and adding noise to them is refused.
- Keep the clean signal, the injected noise and the noisy signal separate. `clean + noise` must equal the noisy signal bit for bit.
- Every result belongs to one of three categories (`EVIDENCE_CATEGORIES` in `evaluation/report.py`), which are never averaged together: synthetic with a known reference; real with controlled added noise; no verified reference. In the second, call the recording a *computational reference*, never noise-free or clinically pristine.
- Never modify an original recording. Signals in a `Recording` are read-only, and every operation creates a new result.

### Standing rules from the user

1. **Synthetic ECG.** Keep the current generator and document its limitations. Every beat has the same shape and there are no arrhythmias. Never treat it as representative of real physiological variability or as clinically validated data. Label it as synthetic.
2. **Noise provenance.** Keep the individual noise components identifiable in every new experiment, storage or export path: type, model version, parameters, timing and strength of each, not only the total.

### Honest results

- Never fabricate results, sample data, statistics or citations. Verify a reference before adding it. Show an honest empty state when there is no data.
- Never silently guess, repair or switch. Sampling frequency is never guessed, irregular sampling is refused, missing samples are rejected unless short interior gaps are explicitly interpolated, and the filtering mode never changes by itself.
- Every result states its processing class: `causal`, `offline_zero_phase` or `offline_block`. Never describe an offline method as real-time.
- An adaptive filter needs a reference input. Without one, raise `MissingReferenceError`. Every reference states source, setup and assumptions (`REFERENCE_FACTS`) and is examined (`adaptive/validity.py`). "No heartbeat found" is no proof in strong noise. The `simulated_sensor` reference sees the injected noise, so its results are flagged as privileged and are optimistic.
- Report undefined values as unavailable with a reason, not as 0 or a made-up number. Do not hide warnings about boundaries or numerics.
- Distinguish measured results, theoretical expectations and demonstrations in the text.
- Never replace an exact algorithm by an approximation without saying so.
- The combined quality score is a heuristic: components, end points and weights stay visible, a missing component means no score, and it gets no clinical label. Decisions use single indicators, never the score.
- The beat detector makes errors of its own. Its result on the clean reference (`DETECTOR_ROW`) must stay visible next to beat metrics.
- Do not rank methods automatically or call one universally best. The metrics are not interchangeable.
- Linear methods get an exact split of their error by noise type. Nonlinear and adaptive methods do not, and must not get an estimate instead.

### Statistics

- The **independent source** (person or original recording) is the unit of analysis, not the file. Seeds, segments, noisy copies and NSTDB records of one original are averaged first and do not increase the sample size. `independent_source` in `experiments/design.py` decides.
- Pair only runs with the identical input.
- Claim significance only after a suitable test with its assumptions checked. The built-in Holm correction covers the methods within one condition or all comparisons shown for one metric, never several metrics.
- Records 201 and 202 of MITDB come from one person.

### Conventions that change numbers

| Topic | Convention |
|---|---|
| SNR, default `power` | `10 log10(var(clean) / var(noise))`. A constant offset does not count as signal. |
| SNR, `qrs_amplitude` | Definition used for NSTDB, normal beats only. Several dB different, so always state which one is used. |
| Achieved SNR | Measured on `noisy - clean`, not derived from the gain. Must be within 0.001 dB of the target. |
| Constant offset in metrics | `remove_mean` by default |
| Edge exclusion | 1 s at each end by default, equal for all methods |
| Zero-phase filtering | Forward and backward, so the magnitude applies twice: −3 dB becomes −6 dB |
| Cutoff | Has a different meaning in each filter family. Equal cutoffs are not equal filters. |

## 4. Architecture

```
frontend/          React. Displays results and builds requests. No signal processing.
   |  JSON over HTTP, this computer only
backend/           FastAPI, SQLite. Storage, validation, background execution, export.
   |  Python calls
research_engine/   All mathematics. Knows nothing about HTTP, project storage or databases.
```

Dependencies point downwards only. Details are in [architecture.md](documentation/architecture.md).

### Research engine

| Package | Responsibility |
|---|---|
| `core` | `Algorithm` contract and registry, `ParameterSpec`, `Recording`, `GroundTruth`, errors |
| `data` | Synthetic ECG, CSV and WFDB import, import checks, dataset facts |
| `preprocessing` | Missing samples, resampling |
| `noise_models` | Generators (`models.py`), scaling, injection and SNR check (`mixer.py`) |
| `filtering` | IIR and FIR design, both application modes (`common.py`), response analysis (`response.py`) |
| `wavelets`, `adaptive` | Wavelet denoising; LMS, NLMS, RLS, their reference inputs and the examination of these (`validity.py`) |
| `quality_assessment` | Windowed indicators, user-defined rules, combined score, screening |
| `quality_aware` | Overlapping segments (`segments.py`), rules (`rules.py`), the strategy (`strategy.py`) |
| `evaluation` | Metrics, average-beat shape, beat matching, spectra, statistics |
| `experiments` | Design models (`config.py`), complete settings, sources and review (`design.py`), runner, analysis of stored runs (`analysis.py`), error attribution, noisy and processed recordings, environment capture |
| `visualization` | Display decimation, publication figures of runs and of statistics (`summary_figures.py`) |
| `plugins` | Additional algorithms and noise models, loaded automatically |

Registered components:

- **Algorithms:** `identity` (control), `butterworth`, `chebyshev1`, `chebyshev2`, `elliptic`, `bessel`, `fir`, `notch`, `wavelet`, `lms`, `nlms`, `rls`, `quality_aware`. The combined `iir` is superseded and remains only so that old experiments can be repeated.
- **Noise models:** `baseline_wander`, `powerline`, `emg`, `electrode_motion`, `gaussian`, `recorded`.
- **Evaluation:** 30 metrics and 2 timing values (`TIMING`, kept apart because they do not repeat) in `evaluation/metrics.py`, 19 quality indicators in `quality_assessment/features.py`.

### Backend

- `api/` holds thin routes under `/api`: `recordings`, `analysis`, `designs`, `experiments` and the system routes. `schemas/` validates, `services/` does the work, `database/store.py` is the only place with SQL.
- Request models reuse the engine's Pydantic models. Do not define a design twice.
- A second import returns the stored recording only if channels, units, annotations and dataset agree too.
- An unexpected exception becomes a 500 with the code `internal_error` and is logged.
- Errors have the form `{"error": {"code", "message"}}`. `EngineError` becomes 422, `NotFoundError` 404, `ConflictError` 409.
- Experiments run one at a time in a background thread, with at most 5000 runs per design. An anticipated failure is stored with its run and the experiment continues. Programming errors must surface.
- Stored runs and experiment definitions are immutable, enforced by SQLite triggers. Do not weaken this.
- Saved designs (`services/designs.py`) can be changed and deleted. They are plans, not results.
- An experiment stores every setting, defaults included (`resolve_design`). A repetition of an older one takes them from its runs (`settings_as_run`).
- The database has schema version 2. `_MIGRATIONS` in `store.py` upgrades older ones at the start and may only add. A newer database is refused. Test a migration on a copy of a real project.
- Signals of runs are stored under `experiments/results/<id>/signals/` unless `store_signals` is off, at most 2 GB per experiment. Without them they are recomputed. Both ways are compared with the stored digest.
- Decisions of quality-aware methods are stored in the step diagnostics under `decisions` and exported as `decisions.csv`.
- Exports must be understandable without the program. A new column needs an explanation in `services/export.py`.
- The API has no login, so it accepts only local hosts and known origins. Keep both checks.

### Frontend

- Routes are in `App.tsx`, pages in `pages/`, shared state in `hooks/useWorkspace.tsx`. All requests go through `services/api.ts`.
- Parameter forms, metric definitions and the *Reference* page are built from `GET /api/catalogue`. Do not hard-code algorithm parameters in forms.
- Simple display arithmetic (axis ranges, number formatting) is fine. Anything scientific belongs in the engine.

### Data on disk

`datasets/{raw,processed,metadata}/`, `experiments/results/`, `experiments/logs/` and `experiments/cardiosignal.sqlite3` hold the user's data and are ignored by Git. `CARDIOSIGNAL_HOME` moves them elsewhere.

## 5. Technology

| Area | Used |
|---|---|
| Engine | Python 3.12 or later, NumPy, SciPy, pandas, PyWavelets, WFDB, scikit-learn, Matplotlib |
| Backend | FastAPI, Pydantic 2, Uvicorn, SQLite through `sqlite3` (no ORM) |
| Frontend | React 19, TypeScript (strict), Vite, Tailwind CSS 4, Plotly, KaTeX, Lucide, Node 20.19 or later |
| Checks | pytest with pytest-xdist, Ruff, Vitest, React Testing Library, `tsc` |

`requirements.txt` holds the allowed ranges, `requirements.lock.txt` the tested versions (Python 3.15.3, macOS arm64). There is no CI, no Python type checker and no ESLint or Prettier. Add no cloud services, and add a dependency only with a clear reason.

## 6. Commands

Run from the repository root.

```bash
# Installation
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
npm --prefix frontend ci
npm --prefix frontend run build

# Application at http://localhost:8765 (serves the built interface)
.venv/bin/python -m uvicorn backend.app.main:app --port 8765

# Interface development at http://localhost:5183 (needs the backend as well)
npm --prefix frontend run dev

# Experiment without the interface
.venv/bin/python experiments/scripts/run_experiment.py experiments/configurations/synthetic_mixed_noise.json

# Checks
.venv/bin/python -m pytest tests -n 4
.venv/bin/python -m pytest backend/tests -n 3
npm --prefix frontend test
npm --prefix frontend run typecheck
.venv/bin/ruff check research_engine backend tests experiments

# Checks with the real MIT-BIH files (folder with nstdb/ and mitdb/)
CARDIOSIGNAL_PHYSIONET=~/data .venv/bin/python -m pytest tests/test_physionet.py backend/tests/test_example.py
```

- Restart the backend after changing Python files. Run the build after changing the interface, otherwise port 8765 shows the old one.
- Both ports are fixed, because the backend accepts changes only from these origins. If a port is taken, do not stop a program you did not start.
- **Do trial runs in a separate project.** Set `CARDIOSIGNAL_HOME` to a temporary folder for manual tests and example designs. Otherwise they end up in the user's project, where experiments cannot be deleted.

## 7. Coding standards

### General

- Inspect the existing code first, reuse it, and close gaps instead of rewriting. Do not restructure working components.
- Use library implementations where they exist (SciPy, PyWavelets, WFDB). Write mathematics yourself only where no suitable one exists, as for the adaptive filters.
- Write names, comments, messages and documentation in plain English. Comments explain why, not what.
- Error messages are written for the researcher: what was wrong and what would be valid.

### Python

- Line length 100, Ruff rules from `pyproject.toml`, `from __future__ import annotations`, type hints on public interfaces. Overrides of a typed base-class method (`_apply`, `check`, `generate`) and small private helpers may omit them, as the existing code does.
- Raise the `EngineError` subclasses from `core/errors.py` for anticipated failures. Never swallow others.
- Pydantic configuration models use `extra="forbid"`, and unknown parameters are errors. A misspelt name must never fall back to a default.
- Randomness comes only from an explicit seed through `np.random.default_rng`. No global random state and no seeding from the clock. Each noise component has its own stream, derived from the seed and its position.
- Check frequencies against Nyquist. Use second-order sections for IIR filters.

### TypeScript

- `strict` and `noUncheckedIndexedAccess` are on. Do not use `any`.
- `types/api.ts` mirrors the JSON of the backend by hand. When a response changes, update it together with `backend/app/schemas/responses.py` and the fixtures in `src/test/backend.ts`.
- Reuse `components/ui.tsx`. Use the colour roles from `styles.css` and `charts/theme.ts`, never raw colours. Dark (default) and light theme must both work.
- Every axis has a label and a unit. Do not scale plots so that signals look comparable when they are not.
- Keep the look of a scientific instrument: no decoration, glow, gradients or marketing language.

### Adding an algorithm or noise model

1. Copy `research_engine/plugins/_template.py` to a name without a leading underscore, or extend the matching built-in package.
2. Declare `id`, `name`, `category`, `version`, `parameters` and a complete `doc` (principle, formula, inputs, assumptions, limitations, implementation, references).
3. Implement `_apply` and return the true processing class. Set `linear = True` only if superposition holds, boundaries included.
4. Implement `frequency_response` only if the method is linear and time-invariant.
5. Add tests with independently known results.

Noise models differ: subclass `NoiseModel` from `noise_models/models.py`, declare the same attributes except `category`, implement `generate` and use `@register_noise_model`. The API and the interface pick up new components by themselves.

### Changes that affect stored experiments

- The example designs give the same bits in versions 0.7.0 and 0.7.1. Compare them again after a change to the engine.
- Raise the `version` of an algorithm or noise model whenever its numbers change, and record it in [reproducibility.md](documentation/reproducibility.md).
- **Changing a default changes numbers too.** Stored experiments are safe since 0.5.0, but design files such as those in `experiments/configurations/` hold only the parameters that were given.
- The digest of a design must not change for existing content. Leave new fields out of it while they are unset, as `ExperimentConfig.digest` does.
- `documentation/example_experiment.md` prints actual output. `backend/tests/test_example.py` computes it again. If numbers change on purpose, generate the tables anew and never edit them by hand.
- Do not rename or remove algorithm ids, parameter names or configuration fields. Replace a component through `superseded_by`, as was done for `iir`.
- The platform version is stored in `research_engine/__init__.py`, `pyproject.toml`, `frontend/package.json` and `frontend/package-lock.json`. Keep them equal.

## 8. Testing

- Every change to behaviour needs tests, and every algorithm needs tests against independent expectations: analytical results, the defining equation or a trusted library. A test must not repeat the formula of the implementation.
- Prefer signals with known answers: sinusoids, impulses, steps, constant signals, noise of known variance. Cover short, empty, constant and non-finite signals, invalid parameters and frequencies above Nyquist.
- Include reproducibility (same seed, bit-identical result) and check that inputs stay unchanged.
- `tests/` covers the engine, `backend/tests/` the API with a temporary project, and the `*.test.ts` and `*.test.tsx` files in `frontend/src/` the interface with a fake backend. Plotly is mocked, so chart appearance must be checked in the browser.
- `RuntimeWarning` counts as an error in pytest. Fix the cause instead of filtering it.
- The real-data tests are skipped unless `CARDIOSIGNAL_PHYSIONET` is set. Report them as skipped, not as passed.
- `tests/test_audit.py` holds the independent calculations of the Phase 6 audit. Expected values there come from definitions in plain NumPy. Do not replace them by SciPy or engine calls.
- Never weaken, skip or delete a test to make the suite pass. Report only tests that were run, with their real outcome.
- Passing tests show that the software computes what it documents. They do **not** validate it scientifically or clinically.

Before calling work finished, run all checks of section 6, build the interface, and try the changed workflow in the running application.

## 9. Documentation

- Pages in `documentation/` also appear in the application. Update them in the same change as the code.
- A new page must be added to `_ORDER` in `backend/app/services/documentation.py`. `backend/tests/test_documentation.py` checks the order, relative links and formulas. `$$` must stand on a line of its own.
- Numbers in the text, such as test results, the count of metrics or defaults, must be checked against the code.
- `research/` belongs to the user's study: question, literature, protocol, manuscript. Its files are templates. Do not fill in answers or results.

## 10. Data and privacy

- Do not download datasets without permission, bypass access restrictions or redistribute data. NSTDB and MITDB 1.0.0 have been obtained and checked; anything else needs a new permission.
- Never write to a source dataset. Never commit recordings, results or the database.
- Recordings stay on this computer. Send nothing to outside services, and avoid personal identifiers.
- Facts, licences and pitfalls of the databases are in [datasets.md](documentation/datasets.md). Read it before using NSTDB, whose noisy records contain level shifts and use the QRS-amplitude SNR.

## 11. Development roadmap

The user gives a detailed brief for each phase. **Do not begin a phase before its brief arrives, and do not run ahead into the next.** All six phases are complete. Wait for instructions before starting anything new.

| Phase | Scope | State |
|---|---|---|
| 1. Foundation | Architecture, frontend and backend setup, documentation, environment | Complete |
| 2. Signals and noise | Import, synthetic ECG, visualisation, noise models, injection at a verified SNR | Complete (0.3.0) |
| 3. Conventional filtering | Filter families, causal and zero-phase modes, frequency response, metrics, shape of the average beat, error by noise type, processing history | Complete (0.4.0) |
| 4. Experiments | Experiment management, comparison of algorithms, statistics, export | Complete (0.5.0) |
| 5. Adaptive processing and quality | Adaptive filters with examined references, quality indicators and score, rule-based quality-aware strategy with a control | Complete (0.6.0) |
| 6. Consolidation | End-to-end testing, fixes, final documentation, preparation for independent research | Complete (0.7.0). Result: [research_readiness.md](documentation/research_readiness.md) |

These are phases of the *software*. The stages of the *research* are in [research_roadmap.md](documentation/research_roadmap.md).

Known gaps: no published result has been reproduced; the oracle control of the quality-aware strategy is not built; its drift rule misses most moderate drift; waves are not delineated in single beats, so there are no clinical intervals; there is only one beat detector; multiple comparisons are not corrected across metrics; multi-segment WFDB, EDF and DICOM files cannot be imported.

## 12. Working with the user

- At the beginning of a phase, inspect the project, the documentation and the Git state, look for code to reuse, name scientific uncertainties and present a short plan **before** the first change. Test parts before joining them. Never overwrite uncommitted changes you did not make.
- **The user commits.** Do not commit, push or offer to.
- Make ordinary engineering decisions, document them and continue. Stop and explain when a scientific assumption or ambiguity could materially affect correctness.
- Finish a phase with a report: what was implemented, files changed, assumptions, tests run with actual results, known bugs and limitations, what is incomplete, and what must be resolved before the next phase. Check real behaviour, not only mocked tests.
